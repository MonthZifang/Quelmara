#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""a64_epoll_test.py —— A64-3b 的 epoll / eventfd / timerfd 三端判据

## 判据

内嵌夹具源码（运行时写进 `build/a64_epoll/a64_epoll.qma`）用**同一个 qlmc** 编两份：

    --target elf     x86-64 ELF，本机直接跑
    --target arm64   AArch64 ELF，qemu-aarch64 跑

要求两端 **stdout 逐字节相同 + 退出码相同**（stderr 也比）。夹具里的事件
循环**不依赖外部 client**（只用 eventfd / timerfd 自唤醒），所以判据不掺
环境时序。

这个夹具专钉两处「不能只换号」的 ABI 差异（夹具源码见本文件末尾 `FIXTURE_SRC`）：

1. `struct epoll_event` 布局 x86-64 12B/`data@+4` vs AArch64 16B/`data@+8`；
2. `epoll_wait`(4 参) vs `epoll_pwait`(6 参，sigmask=NULL / sigsetsize=8)。

**两条事件同轮返回**是核心断言：步长错一位时第 2 条事件的 events/data
会读成垃圾（只测一条事件发现不了）。

## 负控（`--no-gates` 可关）

epoll 族是 **Linux 专有**：`--target win` 必须在编译期点名诊断（rc=2）并
**不产生产物**，不是「未定义函数」也不是静默编过（`_lower_epoll_elf` 的约定）。

## A64 容器层

与 `a64_net_test.py` / `a64_mem_test.py` 同一口径：产物必须是 ELFCLASS64 /
e_machine=183 / e_entry≠0，否则 qemu 会静默 rc=1（见 F64-ELF-TEST-FIX-REPORT）。

## 用法

    python3 tests/a64_epoll_test.py --qlmc build/qlmc.exe       # PE qlmc 走 wine
    python3 tests/a64_epoll_test.py --qlmc /tmp/ep/qlmc_new     # ELF qlmc 直接跑
    python3 tests/a64_epoll_test.py --qlmc ... --no-qemu        # 只到编译/容器/负控
    python3 tests/a64_epoll_test.py --qlmc ... --keep           # 保留 build/a64_epoll

## 为什么夹具源码内嵌而不是放 tests/*.qma

`tools/dev/check_cases.py --strict --max-gap 108` 把「有 fn main 但没进 CASES」的
根 tests/*.qma 记为缺口（棘轮 108，a64net 的三个夹具已经把它顶满）。本夹具是
**ELF-only**（epoll 在 PE 上是编译期诊断），既不满足 CASES 2 元组（要 stage-0/qlmc
双端 WIN 编过），也不满足 3 元组（要求 stage-0 编得过 WIN），登记不进去。
为不放宽棘轮，沿用 `tests/a64_syscall_gate_test.py` 的探针先例：源码随测试脚本走，
运行时写到 build/ 下再编（build/ 已 gitignore）。

退出码：0 = 全 PASS（允许显式 SKIP）/ 1 = 有 FAIL / 2 = 环境错误。
"""
import argparse
import os
import shutil
import struct
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILD = os.path.join(ROOT, "build", "a64_epoll")

FIXTURE = "build/a64_epoll/a64_epoll.qma"
FIXTURE_SRC = r"""// a64_epoll.qma —— A64-3b：epoll / eventfd / timerfd 的三端判据
//
// AArch64 与 x86-64 在两个地方**不能只换号**，本夹具专钉这两处：
//
// 1. `struct epoll_event` 布局：x86-64 是 packed 12B（events u32 @+0、
//    data u64 @+4）；AArch64 是 16B（data @+8）。**两条事件同轮返回**时，
//    步长错一位就会把第 2 条的 events/data 读成垃圾 —— 只测一条事件
//    永远发现不了这个坑。
// 2. `epoll_wait`：AArch64 只有 `epoll_pwait`（6 参，末尾 sigmask=NULL /
//    sigsetsize=8）。参数错位通常表现为恒超时或 EFAULT，这里用「事件必须
//    在同轮返回」区分「真收到」和「静默超时」。
//
// 另钉三条语义边界（两端必须一致）：
//   * `epoll_wait` 没有事件时超时返回 **0**（不是 -1）；
//   * 无效 fd 的 `epoll_ctl` 返回 **-EBADF = -9**（负数就是 -errno）；
//   * eventfd 初值 / 累加 / 读走语义；timerfd 到期计数 >= 1。
//
// 判据（tests/a64_epoll_test.py）：同一 qlmc 编 `--target elf`（本机直接跑）
// 与 `--target arm64`（qemu-aarch64），stdout/stderr/rc 逐字节相同。
import std.core

fn _two_events(ep: int) {
    // 4 事件 × 16B == 64B（x86-64 只用前 48B）；**按 A64 步长分配**，
    // 这样 12/16 两种布局都不会越界（多分配无妨）。
    let buf = mem_alloc(64)
    let a = eventfd_new(0, 0)
    let b = eventfd_new(0, 0)
    assert(a >= 0, "eventfd_new a")
    assert(b >= 0, "eventfd_new b")
    assert(epoll_ctl(ep, 1, a, 1, 111) == 0, "epoll_ctl a")
    assert(epoll_ctl(ep, 1, b, 1, 222) == 0, "epoll_ctl b")
    assert(eventfd_post(a, 1) == 8, "eventfd_post a")
    assert(eventfd_post(b, 1) == 8, "eventfd_post b")
    let n = epoll_wait(ep, buf, 4, 2000)
    print("n2=" + n.to_str())
    assert(n == 2, "两条事件必须同轮返回")
    let mut k = 0
    let mut ga = 0
    let mut gb = 0
    while k < n {
        let e = epoll_ev_events(buf, k)
        let d = epoll_ev_data(buf, k)
        assert((e & 1) == 1, "每条事件都有 EPOLLIN")
        if d == 111 { ga = ga + 1 }
        if d == 222 { gb = gb + 1 }
        k = k + 1
    }
    assert(ga == 1, "data=111 恰好一条")
    assert(gb == 1, "data=222 恰好一条")
    print("data=111/222 ok")
    assert(eventfd_read(a) == 1, "eventfd_read a")
    assert(eventfd_read(b) == 1, "eventfd_read b")
    // 全读走之后必须超时返回 0（不是 -1，也不许空转）
    print("timeout=" + epoll_wait(ep, buf, 4, 30).to_str())
}

fn _timer(ep: int) {
    let buf = mem_alloc(64)
    let tfd = timerfd_new(1, 0)             // CLOCK_MONOTONIC
    assert(tfd >= 0, "timerfd_new")
    assert(epoll_ctl(ep, 1, tfd, 1, 333) == 0, "epoll_ctl timerfd")
    assert(timerfd_settime(tfd, 0, 0, 20) == 0, "timerfd_settime 20ms")
    let n = epoll_wait(ep, buf, 4, 2000)
    print("timer-n=" + n.to_str())
    assert(n == 1, "timerfd 到点必须报可读")
    assert(epoll_ev_data(buf, 0) == 333, "timerfd data")
    // timerfd 的过期计数必须读走（8 字节），否则水平触发会再次报
    assert(eventfd_read(tfd) >= 1, "timerfd 过期计数 >= 1")
    print("timer-ok=" + epoll_wait(ep, buf, 4, 30).to_str())
}

fn _bad_fd(ep: int) {
    // 无效 fd：返回 -EBADF = -9（负数就是 -errno，不 fail-fast）
    let r = epoll_ctl(ep, 1, 999999, 1, 0)
    print("bad=" + r.to_str())
    assert(r == 0 - 9, "epoll_ctl 无效 fd 必须 -EBADF")
}

fn main() {
    let ep = epoll_create1(0)
    print("ep>=0=" + (ep >= 0).to_str())
    assert(ep >= 0, "epoll_create1")
    _two_events(ep)
    _timer(ep)
    _bad_fd(ep)
    let efd = eventfd_new(7, 0)             // 初值 7
    assert(eventfd_read(efd) == 7, "eventfd 初值")
    assert(eventfd_post(efd, 5) == 8, "eventfd_post 5")
    assert(eventfd_read(efd) == 5, "eventfd 累加值")
    print("eventfd=ok")
    print("a64-epoll-ok")
}
"""
EM_AARCH64 = 183


def _is_elf(path):
    try:
        with open(path, "rb") as f:
            return f.read(4) == b"\x7fELF"
    except OSError:
        return False


def tool_cmd(path):
    """可执行文件 → argv 前缀：.py → python、ELF → 直接跑、其余 → wine。"""
    path = os.path.abspath(path)
    if path.endswith(".py"):
        return [sys.executable, path]
    if os.name == "nt" or _is_elf(path):
        return [path]
    wine = shutil.which("wine")
    if not wine:
        raise SystemExit(f"[setup] {path} 不是 ELF，且本机没有 wine")
    return [wine, path]


def run(cmd, timeout=120, cwd=ROOT):
    env = dict(os.environ, WINEDEBUG="-all")
    try:
        return subprocess.run(cmd, cwd=cwd, capture_output=True, timeout=timeout,
                              env=env)
    except subprocess.TimeoutExpired:
        class _R:
            returncode = -9
            stdout = b""
            stderr = b"TIMEOUT"

        return _R()


def check_a64_elf(data):
    """容器层：AArch64 ELF64、e_machine=183、可执行入口。"""
    if len(data) < 0x40:
        return False, f"产物只有 {len(data)} 字节"
    if data[:4] != b"\x7fELF" or data[4] != 2 or data[5] != 1:
        return False, "不是 ELFCLASS64/ELFDATA2LSB"
    e_type, e_machine = struct.unpack_from("<HH", data, 0x10)
    if e_machine != EM_AARCH64:
        return False, f"e_machine={e_machine}（期望 {EM_AARCH64}）"
    e_entry = struct.unpack_from("<Q", data, 0x18)[0]
    if e_entry == 0:
        return False, "e_entry=0"
    return True, f"e_type={e_type} e_machine={e_machine} e_entry={e_entry:#x}"


class Ledger:
    def __init__(self):
        self.ok = 0
        self.bad = 0
        self.skip = 0
        self.fail_names = []

    def record(self, name, ok, detail=""):
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}"
              + (f" —— {detail}" if detail else ""))
        if ok:
            self.ok += 1
        else:
            self.bad += 1
            self.fail_names.append(name)
        return ok

    def skip_(self, name, why):
        print(f"  [SKIP] {name} —— {why}")
        self.skip += 1


def build_one(qcmd, src, target, out):
    cmd = qcmd + ["build", src, "--target", target, "-o", out]
    if os.path.exists(out):
        os.remove(out)
    return run(cmd), cmd


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--qlmc", default=os.path.join(ROOT, "build", "qlmc.exe"),
                    help="qlmc 可执行文件（PE 走 wine，ELF 直接跑）")
    ap.add_argument("--qemu", default="qemu-aarch64")
    ap.add_argument("--no-qemu", action="store_true",
                    help="只到编译/容器/负控层（CI 没有 qemu 时用）")
    ap.add_argument("--no-gates", action="store_true", help="跳过 win 负控")
    ap.add_argument("--keep", action="store_true", help="保留 build/a64_epoll 产物")
    args = ap.parse_args()

    qlmc = os.path.abspath(args.qlmc)
    if not os.path.isfile(qlmc):
        print(f"[setup] 找不到 qlmc：{qlmc}", file=sys.stderr)
        return 2
    qcmd = tool_cmd(qlmc)
    qemu = shutil.which(args.qemu)
    if qemu is None and not args.no_qemu:
        print(f"[setup] 找不到 {args.qemu}（可用 --no-qemu 只跑编译层）",
              file=sys.stderr)
        return 2
    print(f"[setup] qlmc = {' '.join(qcmd)}")
    print(f"[setup] qemu = {qemu}")
    if not args.keep:
        shutil.rmtree(BUILD, ignore_errors=True)
    os.makedirs(BUILD, exist_ok=True)
    led = Ledger()

    src = os.path.join(ROOT, FIXTURE)
    with open(src, "w", encoding="utf-8") as f:
        f.write(FIXTURE_SRC)
    print(f"[setup] 内嵌夹具已写入 {FIXTURE}（{len(FIXTURE_SRC)} 字符）")

    print(f"== epoll（{FIXTURE}） ==")
    outs = {}
    rc = {}
    for target, suffix in (("elf", ".x86_64.elf"), ("arm64", ".aarch64.elf")):
        out = os.path.join(BUILD, "epoll" + suffix)
        r, c = build_one(qcmd, src, target, out)
        print("  $ " + " ".join(c))
        rc[target] = r
        outs[target] = out
        led.record(f"epoll: {target} 编译", r.returncode == 0,
                   f"rc={r.returncode}"
                   + ("" if r.returncode == 0 else f" {r.stderr[-300:]!r}"))

    if rc["elf"].returncode != 0 or rc["arm64"].returncode != 0:
        print("\n汇总：编译层已红，后续执行判据无法进行")
        return 1

    data = open(outs["arm64"], "rb").read()
    okc, detail = check_a64_elf(data)
    led.record("epoll: A64 容器", okc, detail)
    for p in outs.values():
        try:
            os.chmod(p, 0o755)
        except OSError:
            pass

    if args.no_qemu:
        led.skip_("epoll: 双端执行对拍", "--no-qemu")
    else:
        got = {
            "elf": run(tool_cmd(outs["elf"]), timeout=120),
            "arm64": run([qemu, outs["arm64"]], timeout=120),
        }
        base = got["elf"]
        cur = got["arm64"]
        detail = (f"elf rc={base.returncode} {len(base.stdout)}B / "
                  f"arm64 rc={cur.returncode} {len(cur.stdout)}B")
        same_out = cur.stdout == base.stdout
        same_err = cur.stderr == base.stderr
        same_rc = cur.returncode == base.returncode
        if not same_out:
            detail += f"\n       elf={base.stdout!r}\n       arm64={cur.stdout!r}"
        led.record("epoll: arm64 stdout 逐字节", same_out, detail)
        led.record("epoll: arm64 stderr 逐字节", same_err,
                   "" if same_err else f"elf={base.stderr!r} arm64={cur.stderr!r}")
        led.record("epoll: arm64 退出码一致", same_rc, detail)
        if not same_out:
            led.record("epoll: 双端输出含 a64-epoll-ok",
                       b"a64-epoll-ok" in base.stdout and b"a64-epoll-ok" in cur.stdout,
                       "输出已分叉，见上一行")

    if not args.no_gates:
        print(f"== 负控（{FIXTURE} --target win 必须编译期拒绝） ==")
        win_out = os.path.join(BUILD, "epoll.win.exe")
        r, c = build_one(qcmd, src, "win", win_out)
        print("  $ " + " ".join(c))
        err = r.stderr.decode("utf-8", "replace")
        led.record("gate: win rc=2", r.returncode == 2, f"rc={r.returncode}")
        led.record("gate: 诊断点名 epoll/eventfd/timerfd",
                   "epoll/eventfd/timerfd" in err,
                   err.strip().splitlines()[0] if err.strip() else "（空 stderr）")
        led.record("gate: 诊断点名 Linux", "Linux" in err, "stderr 含 Linux")
        led.record("gate: 不产生产物", not os.path.exists(win_out),
                   "产物" + ("存在（危险）" if os.path.exists(win_out) else "未生成"))

    if not args.keep:
        pass  # 产物留在 build/（已被 .gitignore），便于失败时取证
    print(f"\n汇总：PASS={led.ok} FAIL={led.bad} SKIP={led.skip}")
    if led.bad:
        print("失败项：" + ", ".join(led.fail_names))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
