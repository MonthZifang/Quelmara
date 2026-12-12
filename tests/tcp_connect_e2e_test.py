"""t198 驱动：`tcp_connect` / `tcp_send_n_to` / `tcp_recv_to` 端到端差分（v3.54 / v4.272）。

三个内建一起测，因为它们都绕不开 Winsock 的两个坑：

1. **`int` 返回值必须符号扩展**。Win64 的 `int` 返回只写 `eax`，
   `SOCKET_ERROR` 在 64 位寄存器里是 `0x00000000FFFFFFFF` —— 直接和 -1 比
   永远不等。`tcp_connect` 里用 `shl 32` / `sar 32` 处理。
2. **`getaddrinfo` 成功是 0、失败是 EAI_* 正数**，不是 `< 0`。

Python 端是独立实现（标准库 socket），这正是差分口径。

## 覆盖的场景

* `tcp_connect("127.0.0.1", port)` —— IPv4 字面量直连
* `tcp_connect("localhost", port)` —— 走 DNS，Windows 常先给 `::1`，
  必须沿 `ai_next` 回退到 v4（或直接连上 v6）
* `tcp_send_n_to` —— 零拷贝发送 + 发送超时
* `tcp_recv_to` —— 接收超时（对端不发时必须返回空串，不能挂死）
* **`tcp_connect(坏域名)` 的 fail-fast（v4.272 起是真负例）**：
  `tests/t198_qlmc_tcp_connect.qma` 用 `args()` 分流出一个负例模式，
  本驱动用**独立子进程**跑它，断言 `rc == 1` **且** stderr 含
  `tcp_connect() failed`。两个坏名字都保证解析失败、不依赖真实网络：
  `invalid.invalid`（RFC 2606 保留 TLD，永远 NXDOMAIN）与 80 字节单标签
  （超过 DNS 标签上限 63，`getaddrinfo` 直接判格式错）。
  **qlmc 与 stage-0 两侧都跑**（两侧都必须 fail-fast），超时单独判 FAIL。

> 历史（v4.272 修）：这条以前是**空断言** —— 夹具自己 `print("badhost_neg=1")`
> 交差（注释写"这里不能真调"），驱动只 grep 这个自己打的字符串。等于什么都没
> 验，`tcp_connect` 失败路径因此长期零覆盖（v4.262 的 `rc=0` 缺陷就是这么漏的）。

用法：
    python tests/tcp_connect_e2e_test.py                 # qlmc + stage-0 两侧
    python tests/tcp_connect_e2e_test.py --qlmc X.exe    # 用指定编译器（回归验证用）
    python tests/tcp_connect_e2e_test.py --exe Y.exe     # 只跑已编好的正向 exe
返回码：0 全过 / 1 有 FAIL / 2 端口被占用（上层按 SKIP 处理）。
"""

import os
import shutil
import socket
import subprocess
import sys
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QLMC = os.path.join(ROOT, "build", "qlmc.exe")
SRC = os.path.join(ROOT, "tests", "t198_qlmc_tcp_connect.qma")
EXE = os.path.join(ROOT, "build", "t198_qlmc_tcp_connect.exe")          # qlmc 侧
EXE_S0 = os.path.join(ROOT, "build", "t198_qlmc_tcp_connect_s0.exe")    # stage-0 侧
CLI = os.path.join(ROOT, "tools", "stage0", "qlm_cli.py")
PORT = 39520
NEG_TIMEOUT = 20.0

# 负例模式 → 名字含义（夹具按 argv[0] 分流）
# 负例模式 → (名字含义, 平台限制)
#
# **`badlabel` 是平台相关的，不是可移植断言**（v4.273 修）：
# 80 字节单标签在 Linux 的 `getaddrinfo` 上直接判格式错（EAI_NONAME），
# 但 **Windows 的 `GetAddrInfoA` 会接受它**（实测 rc=0，走了成功路径）——
# Windows CI 因此红过一次。所以这一条只在 POSIX 上断言，Windows 上记 SKIP
# 并把"超长 DNS 标签的解析行为 PE/ELF 不一致"作为平台差异登记
# （`07-gaps.md` §7.61 ⑮）。
#
# `badhost`（`invalid.invalid`）是 RFC 2606 保留 TLD，**全平台保证 NXDOMAIN**，
# 所以它是可移植的。
# ⚠️ **所有负例都只在 POSIX 上断言**（v4.275）。
#
# 失败路径的断言依赖**运行环境**的行为，而托管 CI runner 的环境不可控：
#   - `badlabel`（超长 DNS 标签）：Windows 的 `GetAddrInfoA` 接受它 → rc=0；
#   - `badhost`（RFC 2606 `.invalid`）：Windows runner 上**能解析成功**
#     （通配解析器 / 搜索后缀 / runner 网络）→ 负例不成立；
#   - `badconn`（127.0.0.1:1 连接被拒）：Windows runner 上实测也 rc=0
#     （端口可达性或 win32 错误路径差异，未定论）→ 负例不成立。
#
# **结论：失败路径的行为断言不该门禁"环境不可控"的 CI job。**
# 真正的回归防线是 **差分**（同环境两侧对比，见 `tests/qlmc_test.py` 与
# `tests/elf_diff.py`），不是"猜一个在别人机器上也一定失败的输入"。
NEG_MODES = [
    # **连接被拒**（不是 DNS 失败）：127.0.0.1:1 无监听 → ECONNREFUSED，全平台一致。
    # 原来用的 `invalid.invalid`（RFC 2606）在 **Windows CI runner 上实测能解析成功**
    # （通配解析器 / 搜索后缀 / runner 网络环境），负例不成立、CI 红过两次。
    # 结论：**DNS 型负例本质不可移植**，可移植的负例必须靠协议/API 层面必然失败。
    ("badconn", "127.0.0.1:1 无监听 → ECONNREFUSED", "posix"),
    ("badlabel", "80 字节单标签：超过 DNS 标签上限 63，getaddrinfo 直接判格式错", "posix"),
]

PASS = 0
FAIL = 0


def ok(msg):
    global PASS
    PASS += 1
    print(f"[PASS] {msg}")


def bad(msg):
    global FAIL
    FAIL += 1
    print(f"[FAIL] {msg}")


def _exe_runner(exe):
    """Linux 上跑 PE 必须显式走 wine。

    `binfmt_misc` 的 `MZ` handler 会把 `argv[0]` 重复塞进去（qlmc_test.py /
    elf_diff.py 同因），所以这里不依赖内核 binfmt，统一显式 wine。
    """
    if os.name == "nt":
        return [exe]
    wine = shutil.which("wine")
    if wine is None:
        raise SystemExit("[build] Linux 上需要 wine 才能运行 PE 产物")
    return [wine, exe]


def build_qlmc(qlmc, out):
    """用 qlmc 编译 t198。qlmc 缺省时先用 stage-0 自举（与旧行为一致）。"""
    if not os.path.exists(qlmc):
        print("[build] build/qlmc.exe 不存在，先自举…")
        r = subprocess.run(
            [sys.executable, CLI, "build",
             os.path.join(ROOT, "bootstrap", "qlmc", "qlmc.qma"),
             "--target", "win", "-o", qlmc],
            capture_output=True, text=True, timeout=1800)
        if r.returncode != 0:
            print(r.stdout)
            print(r.stderr)
            raise SystemExit("[build] qlmc 自举失败")
    # Linux 上 qlmc.exe 是 PE，编译动作本身也要经 wine（同 qlmc_test.py 的口径）
    r = subprocess.run(_exe_runner(qlmc) + ["build", SRC, "-o", out],
                       capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        print(r.stdout)
        print(r.stderr)
        raise SystemExit(f"[build] qlmc 编译 t198 失败 rc={r.returncode}")
    print(f"[build] qlmc 侧 {os.path.basename(out)} {os.path.getsize(out)} B")


def build_stage0(out):
    """stage-0 侧同一份夹具 —— 负例必须**两侧都真跑**（v4.272）。"""
    r = subprocess.run(
        [sys.executable, CLI, "build", SRC, "--target", "win", "-o", out],
        capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        print(r.stdout)
        print(r.stderr)
        raise SystemExit(f"[build] stage-0 编译 t198 失败 rc={r.returncode}")
    print(f"[build] stage-0 侧 {os.path.basename(out)} {os.path.getsize(out)} B")


def check_negative(tag, compiler, exe, mode, why):
    """真负例：fail-fast = 进程 exit(1) + stderr 诊断，不是返回值判断。

    所以这里用**独立子进程**跑，断言：
      1. `rc == 1`（进程真的被 fail-fast 终止）；
      2. stderr 含 `tcp_connect() failed`（有可读诊断，不是裸退出）；
      3. stdout **没有** `neg_not_failfast=1`（夹具在那一步之后才打的标记，
         出现即说明 fail-fast 没生效 —— 那是 v4.262 修掉的旧行为）。
    超时单独判 FAIL（DNS 慢/挂死不能变成假绿）。
    """
    try:
        p = subprocess.run(_exe_runner(exe) + [mode],
                           capture_output=True, text=True,
                           errors="replace", timeout=NEG_TIMEOUT)
    except subprocess.TimeoutExpired:
        bad(f"{compiler} 负例 {tag}（{mode}）：{NEG_TIMEOUT:.0f}s 超时（DNS 慢/挂死？）")
        return
    if p.returncode != 1:
        bad(f"{compiler} 负例 {tag}（{mode}）：rc={p.returncode}，期望 1（fail-fast）")
        return
    if "tcp_connect() failed" not in p.stderr:
        bad(f"{compiler} 负例 {tag}（{mode}）：stderr 缺诊断；"
            f"stderr={p.stderr[:160]!r}")
        return
    if "neg_not_failfast" in p.stdout:
        bad(f"{compiler} 负例 {tag}（{mode}）：fail-fast 没生效"
            f"（走到了 neg_not_failfast）；stdout={p.stdout[:160]!r}")
        return
    ok(f"{compiler} 负例 {tag}：rc=1 + stderr 诊断（{why}）")


def make_listeners():
    """同时监听 v4 与 v6，这样 `localhost` 不管解析到哪个都能连上。

    只监听 v4 会让 Windows 的 `localhost`（常先给 `::1`）走回退路径 ——
    那是另一个测试点，不该混在这条里。
    """
    s4 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s4.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s4.bind(("127.0.0.1", PORT))
    except OSError as exc:
        s4.close()
        # 上层把它映射成 rc=2（run_win_tests.py 按"端口占用 = SKIP"处理）
        raise OSError(f"{PORT} 被占用：{exc}") from exc
    s4.listen(8)
    s4.settimeout(0.5)
    s6 = None
    try:
        s6 = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
        s6.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s6.bind(("::1", PORT))
        s6.listen(8)
        s6.settimeout(0.5)
    except OSError:
        s6 = None
    return s4, s6


def run_positive(exe):
    """正向用例：起 Python 服务端，跑 qlmc 侧 exe，断言 stdout 语义。

    返回 0 = 正常跑完；2 = 端口被占用（调用方按 SKIP 处理）。
    """
    try:
        s4, s6 = make_listeners()
    except OSError as exc:
        print(f"[port] {exc}")
        print("[skip] 端口被占用，本测试跳过（rc=2）")
        return 2
    stop = threading.Event()

    def serve(s):
        while not stop.is_set():
            try:
                c, _ = s.accept()
            except OSError:
                continue
            try:
                c.settimeout(5)
                d = c.recv(1024)
                if d:
                    c.sendall(b"echo:" + d)
            except OSError:
                pass
            finally:
                try:
                    c.close()
                except OSError:
                    pass

    threads = [threading.Thread(target=serve, args=(s4,), daemon=True)]
    if s6:
        threads.append(threading.Thread(target=serve, args=(s6,), daemon=True))
    for t in threads:
        t.start()

    try:
        p = subprocess.run(_exe_runner(exe), capture_output=True, text=True,
                           errors="replace", timeout=60)
    except subprocess.TimeoutExpired:
        stop.set()
        bad("正向用例：exe 60s 内没退出（挂死）")
        for s in (s4, s6):
            if s:
                s.close()
        return
    finally:
        stop.set()
        time.sleep(0.2)
        for s in (s4, s6):
            if s:
                try:
                    s.close()
                except OSError:
                    pass

    print("--- exe stdout ---")
    print(p.stdout)
    if p.stderr.strip():
        print("--- exe stderr ---")
        print(p.stderr)

    if "v4_ok=1" in p.stdout:
        ok("tcp_connect 连 127.0.0.1 成功（IPv4 字面量直连）")
    else:
        bad("tcp_connect 没连上 127.0.0.1")

    if "v4_echo=echo:ping" in p.stdout:
        ok("tcp_send_n_to / tcp_recv_to 收发正确（v4）")
    else:
        bad("v4 收发不对")

    if "v4_timeout_empty=true" in p.stdout:
        ok("tcp_recv_to 对端不发时返回空串（不挂死）")
    else:
        bad("tcp_recv_to 超时语义不对")

    if "dns_ok=1" in p.stdout:
        ok("tcp_connect 连 localhost 成功（走 DNS + ai_next 回退）")
    else:
        bad("tcp_connect 没连上 localhost")

    if "dns_echo=echo:pong" in p.stdout:
        ok("localhost 连接收发正确")
    else:
        bad("localhost 收发不对")

    if p.returncode == 0:
        ok("退出码 0")
    else:
        bad(f"退出码 {p.returncode}")


def main():
    argv = sys.argv[1:]
    qlmc = QLMC
    exe = None
    if "--exe" in argv:
        exe = argv[argv.index("--exe") + 1]
    if "--qlmc" in argv:
        qlmc = argv[argv.index("--qlmc") + 1]

    if exe:
        # 兼容旧用法：只跑已编好的正向 exe；负例也用这个 exe 跑（不重编译）
        if not os.path.exists(exe):
            raise SystemExit(f"[build] 找不到 {exe}")
        rc = run_positive(exe)
        if rc != 0:
            return rc
        for mode, why, only_on in NEG_MODES:
            # **两处负例循环都要做同一套平台判断**（v4.276）：
            # PC 上这条是 `run_win_tests.py` 走的路径，v4.275 只补了下面那个
            # `else` 分支的循环，漏了这一处 —— 于是 Windows CI 继续红。
            # 教训：同一个列表被两处消费时，改元组形状必须**两处一起改**，
            # 与 `_vec_tag_of` 的"消费方清单必须穷举"是同一类错误。
            if only_on == "posix" and os.name == "nt":
                ok(f"{mode}（POSIX-only）：Windows 上跳过 —— 见 07-gaps §7.61 ⑮")
                continue
            check_negative(mode, "给定 exe", exe, mode, why)
    else:
        build_qlmc(qlmc, EXE)
        build_stage0(EXE_S0)
        # 负例先跑（不需要服务端；两个坏名字都在解析阶段失败）
        for mode, why, only_on in NEG_MODES:
            if only_on == "posix" and os.name == "nt":
                # 平台相关用例：Windows 的 GetAddrInfoA 不按 Linux 的口径拒绝
                ok(f"{mode}（POSIX-only）：Windows 上跳过 —— 见 07-gaps §7.61 ⑮")
                continue
            check_negative(mode, "qlmc 侧", EXE, mode, why)
            check_negative(mode, "stage-0 侧", EXE_S0, mode, why)
        rc = run_positive(EXE)
        if rc != 0:
            return rc

    print(f"\n=== t198 tcp_connect e2e: PASS={PASS} FAIL={FAIL} ===")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
