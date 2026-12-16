#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""a64_syscall_gate_test.py —— A64 内部系统调用号闸的回归判据（task-96 第 1 步）

## 为什么需要它

`--target arm64` 在 CLI 里只把 **arch** 轴设成 A64，target 轴仍是 ELF
（`tgt=1`）。于是所有 `_cur_target() == 1` 的内建 ELF 分支对 A64 同样生效，
它们统一走 `_elf_syscall*` —— 而里面的编号是 **x86-64** 的，A64 发射器会把
同号原样写进 x8：`nanosleep(35)` 在 AArch64 上是 `unlinkat`、`socket(41)` 是
`pivot_root`。结果是"编得过、跑得错、不崩也不报告"（见 `docs/reports/A64-EXEC-SWEEP.md`）。

本测试钉住**安全闸**的现状（v5.62 A64-3b 之后）：

* **网络 socket 族已分叉**（A64-3a，task-116）：`tcp_*`/`udp_*` 的阻塞路径在
  A64 上必须**能编**（三端执行判据在 `tests/a64_net_test.py` 与
  `run_a64_gates.sh` 第 11 级）；
* **poll / epoll / eventfd / timerfd 已分叉**（A64-3b）：`poll→ppoll` 的
  timespec 布局、`epoll_wait→epoll_pwait` 的 6 参、`struct epoll_event`
  12/4→16/8 都在编译期按 `_cur_arch()` 分叉后，A64 必须**能编**；
  三端执行判据在 `tests/a64_epoll_test.py`（`run_a64_gates.sh` 第 12 级）
  与 `tests/a64_net_test.py` 的 poll 正控。
* 闸（`_a64_syscall_gate`）本身保留：一旦将来新增内建未登记 `_a64_sysno`，
  仍然是**编译期点名拒绝**，不做「编过但跑错」。当前所有 ELF 内建号都已
  映射，所以没有用户可触发的拒绝路径（本测试不再有该负控）。

同时钉住两条**不许误伤**的边界：

1. x86-64 ELF / PE 目标照旧能编（闸只看 `_cur_arch() == ARCH_A64`）；
2. 用户内建 `syscall(n, …)` 是语言给的**裸号**（02-language §内建表），
   不经过 `_elf_syscall*`，A64 上必须照旧能编 —— 闸不能把它一起拒掉；
3. 时间 / 睡眠 / 让出 / 文件 I/O 这一批（已按 AArch64 号分叉）必须照旧能编。

## 用法

    python3 tests/a64_syscall_gate_test.py --qlmc build/qlmc.exe
    python3 tests/a64_syscall_gate_test.py --qlmc /tmp/a64sys/qlmc.exe

退出码：0 = 全 PASS；1 = 有 FAIL；2 = 环境错误（缺 qlmc / 缺 wine）。
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

NET_FIXTURE = "tests/t61_udp.qma"

# 探针：A64 上必须**保持可编**的两类（时间/文件 IO 已分叉；裸 syscall 是语言语义）
PROBE_TIME = """// a64 gate probe: 时间/睡眠/让出（A64 已分叉，不许被闸误伤）
fn main() {
    let t = wall_ms()
    sleep_ms(1)
    thread_yield()
    print(t > 0)
}
"""
PROBE_RAW = """// a64 gate probe: 用户裸 syscall（语言定义就是裸号，不经过内部闸）
fn main() {
    print(syscall(172, 0, 0, 0, 0, 0, 0))     // AArch64 getpid
}
"""
# A64-3b：这三族仍必须被闸点名拒绝（x86-64 ELF 上它们都是好内建）
PROBE_POLL = """// a64 gate probe: poll 族（AArch64 只有 ppoll，timeout 是 timespec）
fn main() {
    let p = str_ptr("x")
    let n = tcp_send_n_to(1, p, 1, 10)
    print(n)
}
"""
PROBE_EPOLL = """// a64 gate probe: epoll（AArch64 struct epoll_event 16B / data@+8）
fn main() {
    let e = epoll_create1(0)
    print(e)
}
"""


def _argv(qlmc):
    if os.name == "nt":
        return [qlmc]
    wine = shutil.which("wine")
    if wine is None:
        raise SystemExit("FAIL：Linux 上需要 wine 才能跑 qlmc 的 PE 产物")
    return [wine, qlmc]


def build(runner, src, target, out):
    env = dict(os.environ)
    env["WINEDEBUG"] = "-all"
    r = subprocess.run(runner + ["build", src, "--target", target, "-o", out],
                       cwd=ROOT, capture_output=True, text=True,
                       timeout=600, env=env)
    diag = (r.stderr or "") + (r.stdout or "")
    return r.returncode, diag, os.path.isfile(out) and os.path.getsize(out) > 0


def main():
    ap = argparse.ArgumentParser(description="A64 内部系统调用号闸回归")
    ap.add_argument("--qlmc", default=os.path.join(ROOT, "build", "qlmc.exe"))
    args = ap.parse_args()

    qlmc = os.path.abspath(args.qlmc)
    if not os.path.isfile(qlmc):
        print(f"FAIL：找不到 qlmc {qlmc}", file=sys.stderr)
        return 2
    runner = _argv(qlmc)

    work = tempfile.mkdtemp(prefix="a64gate_")
    probe_time = os.path.join(work, "probe_time.qma")
    probe_raw = os.path.join(work, "probe_raw.qma")
    with open(probe_time, "w", encoding="utf-8") as f:
        f.write(PROBE_TIME)
    with open(probe_raw, "w", encoding="utf-8") as f:
        f.write(PROBE_RAW)

    checks = []

    def check(tag, cond, detail=""):
        checks.append((tag, bool(cond), detail))
        print(f"[{'PASS' if cond else 'FAIL'}] {tag}" + (f"  {detail}" if detail and not cond else ""))

    # 1) 网络 socket 族（A64-3a）：A64 必须能编出产物（执行级判据在 a64_net）
    rc, diag, has = build(runner, NET_FIXTURE, "arm64", os.path.join(work, "net.a64"))
    check("A64 网络 socket 族可编（A64-3a）", rc == 0 and has,
          f"rc={rc} " + (diag.strip().splitlines()[0] if diag.strip() else ""))

    # 2) x86-64 两目标照旧可编（闸不许误伤）
    rc, diag, has = build(runner, NET_FIXTURE, "elf", os.path.join(work, "net.elf"))
    check("x86-64 ELF 网络夹具 rc=0", rc == 0 and has, f"rc={rc}")
    rc, diag, has = build(runner, NET_FIXTURE, "pe", os.path.join(work, "net.exe"))
    check("x86-64 PE 网络夹具 rc=0", rc == 0 and has, f"rc={rc}")

    # 2b) A64-3b：poll / epoll 族已在 `_a64_sysno` 里分叉 → A64 必须能编出产物
    #     （执行判据在 tests/a64_epoll_test.py 与 tests/a64_net_test.py 的正控）
    for tag, probe_src, name in (
            ("poll", PROBE_POLL, "probe_poll"),
            ("epoll", PROBE_EPOLL, "probe_epoll")):
        src = os.path.join(work, name + ".qma")
        with open(src, "w", encoding="utf-8") as f:
            f.write(probe_src)
        rc, diag, has = build(runner, src, "elf", os.path.join(work, name + ".elf"))
        check(f"x86-64 ELF {tag} 探针可编", rc == 0 and has, f"rc={rc}")
        out = os.path.join(work, name + ".a64")
        rc, diag, has = build(runner, src, "arm64", out)
        check(f"A64 {tag} 族可编（A64-3b 已分叉）", rc == 0 and has,
              f"rc={rc} " + (diag.strip().splitlines()[0] if diag.strip() else ""))

    # 3) 时间/睡眠/让出：已分叉，A64 必须照旧可编
    rc, diag, has = build(runner, probe_time, "arm64", os.path.join(work, "time.a64"))
    check("A64 时间/睡眠/让出仍可编", rc == 0 and has,
          diag.strip().splitlines()[0] if diag.strip() else f"rc={rc}")

    # 4) 用户裸 syscall：语言语义，A64 必须照旧可编
    rc, diag, has = build(runner, probe_raw, "arm64", os.path.join(work, "raw.a64"))
    check("A64 用户裸 syscall 仍可编", rc == 0 and has,
          diag.strip().splitlines()[0] if diag.strip() else f"rc={rc}")

    shutil.rmtree(work, ignore_errors=True)
    npass = sum(1 for _, ok, _ in checks if ok)
    nfail = len(checks) - npass
    print(f"\nPASS={npass} FAIL={nfail} SKIP=0")
    return 0 if nfail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
