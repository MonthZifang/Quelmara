#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tstart_teardown_test.py —— PE 线程退出期回收的统计判据（v5.66）

缺陷：`DEFECT-LEDGER-V563.md` §2.3 / `DEFECT-R2-VULN.md` §7 的「转 task」项 ——
`tests/selfhost/s67_thread_elf.qma` 去掉末尾 `sleep_ms(30)` 后，PE/wine 产物
约 1% 概率在**退出路径** SIGSEGV（stdout 每次正确，崩在最后一行之后）。

修法（qlmc `bootstrap/qlmc/qlmc.qma`）：`thread_start` 在 PE 上登记
「句柄 + 参数块」记录；线程入口包装在用户函数返回后写 `块[+24]=1`；进程入口
在 `call main` 之后遍历记录，对 `[+24]==1`（正在 teardown）的线程
`WaitForSingleObject(INFINITE)` 等它真正终止再退出；`[+24]==0` 的长活线程
不等（保持 main 返回即杀线程）。

判据（本脚本，不手写数字）：
  1. 缺陷形状源码（本脚本内联：4 个 thread_start 线程各写独占槽，主线程
     轮询到结果后**不等 join 直接返回** —— 就是 s67 去掉收尾 sleep 的形状）
     编译成 PE 后连续
     `--runs` 次（默认 200，缺陷判据用 2000）：**全部 rc=0**；
  2. `tests/tstart_longrun.qma`（长活线程 + main 返回）：进程必须在
     `--timeout` 秒内自己退出，rc=0，stdout 逐字节等于期望。
  3. 修前/修后对照可加 `--baseline-qlmc`：同一源码用旧编译器跑同一批，
     修前编译器应能复现非 0 rc（不强制，只打印分布）。

用法：
  python3 tests/tstart_teardown_test.py                    # 200 次
  python3 tests/tstart_teardown_test.py --runs 2000        # 缺陷判据
  python3 tests/tstart_teardown_test.py --qlmc build/qlmc.exe --runs 2000
  python3 tests/tstart_teardown_test.py --baseline-qlmc /path/old_qlmc.exe

注意：**起跑前确认没有其它 wine 重负载**（其它门禁/并行压力测试）。wine 在
高并发启动 wineserver 时偶发"编译进程 180 s 卡住"（本轮实测一次：三个 wine
重任务并发时 `wine qlmc build` 卡死）—— 那是环境假红，不是判据本身。

退出码：0 = 全过；1 = 有非 0 rc / 长活线程挂死 / 编译失败。
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WIN = os.name == "nt"
RUN_ENV = dict(os.environ) if WIN else dict(os.environ, WINEDEBUG="-all")
# 非 Windows 上跑 PE 必须显式 wine（与 qlmc_test / elf_diff 同口径）。
WINER = [] if WIN else ["wine"]

# 缺陷形状（内联而不放 tests/*.qma：它不是差分夹具 —— stage-0 没有 v5.66
# 的回收协议，同一形状在 stage-0 产物上仍有 ~1% 的退出期崩溃概率，放进
# qlmc_test 的 CASES 差分档会把既有缺陷变成随机红）。
CRASH_SRC = r"""import std.core

fn worker(argp: int) -> int {
    let idx = mem_load64(argp, 0)
    mem_store64(argp, 1, idx * 7 + 1)
    return 0
}

fn main() {
    let n = 4
    let buf = vec[int].new(0)
    let mut i = 0
    while i < 2 * n {
        buf.push(-1)
        i = i + 1
    }
    let base = mem_load64(buf, 0)
    let mut k = 0
    while k < n {
        mem_store64(base, 2 * k, k)
        k = k + 1
    }
    let mut j = 0
    while j < n {
        thread_start(worker, base + 16 * j)
        j = j + 1
    }
    let mut sp = 0
    let mut got = 0
    while sp < 400000 {
        got = 0
        let mut a = 0
        while a < n {
            if mem_load64(base, 2 * a + 1) == a * 7 + 1 {
                got = got + 1
            }
            a = a + 1
        }
        if got == n {
            sp = 400000
        } else {
            sp = sp + 1
            thread_yield()
        }
    }
    print("tstart-exit got=" + got.to_str())
}
"""


def _exe_runner(exe):
    return [exe] if WIN else WINER + [exe]


def build(qlmc, src, out):
    cmd = WINER + [qlmc, "build", src, "--target", "win", "-o", out]
    # **不要 capture_output**：wine 的 wineserver/winedevice 子进程会继承
    # stdout/stderr 管道，父进程退出后它们仍持有写端 → communicate() 等不到
    # EOF，subprocess 的超时也救不回来（实测卡 180 s）。rc 与产物存在性足够。
    try:
        r = subprocess.run(cmd, cwd=ROOT, env=RUN_ENV,
                           stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=180)
    except subprocess.TimeoutExpired:
        print(f"[FAIL] 编译 180 s 超时（wine 卡住？先确认没有其它 wine 重负载）："
              f"{' '.join(cmd)}")
        return False
    if r.returncode != 0 or not os.path.isfile(out):
        print(f"[FAIL] 编译失败（rc={r.returncode}）：{' '.join(cmd)}")
        return False
    return True


def tally(exe, runs, timeout=20):
    """跑 runs 次，返回 {rc: 次数}。非 0 的跑不满也不算失败（如实记录）。"""
    hist = {}
    for i in range(runs):
        try:
            r = subprocess.run(_exe_runner(exe), env=RUN_ENV,
                               stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=timeout)
            rc = r.returncode
        except subprocess.TimeoutExpired:
            rc = "TIMEOUT"
        hist[rc] = hist.get(rc, 0) + 1
        if (i + 1) % 500 == 0:
            print(f"    … {i + 1}/{runs} {hist}")
    return hist


def run_longrun(exe, timeout):
    """长活线程夹具：把 stdout 写文件（不用管道，避免 wine 子进程继承写端挂死）。"""
    out_f = tempfile.NamedTemporaryFile(prefix="tstart_long_", suffix=".out",
                                        delete=False)
    out_f.close()
    t0 = time.time()
    with open(out_f.name, "wb") as fh:
        try:
            r = subprocess.run(_exe_runner(exe), env=RUN_ENV, stdout=fh,
                               stderr=subprocess.DEVNULL, timeout=timeout)
        except subprocess.TimeoutExpired:
            return None, time.time() - t0
    try:
        with open(out_f.name, "rb") as fh:
            r.stdout = fh.read()
    except OSError:
        r.stdout = b""
    return r, time.time() - t0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--qlmc", default=os.path.join(ROOT, "build", "qlmc.exe"))
    ap.add_argument("--baseline-qlmc", default=None,
                    help="旧编译器：同源码跑同一批，打印 rc 分布作修前对照")
    ap.add_argument("--runs", type=int, default=200)
    ap.add_argument("--timeout", type=float, default=10.0,
                    help="长活线程夹具的进程退出超时（秒）")
    a = ap.parse_args()

    if not os.path.isfile(a.qlmc):
        print(f"[FAIL] 找不到编译器 {a.qlmc}")
        return 1
    if not WIN and shutil.which("wine") is None:
        print("[SKIP] 非 Windows 且没有 wine —— 无法执行 PE 产物")
        return 0

    td = tempfile.mkdtemp(prefix="tstart_teardown_")
    src_exit = os.path.join(td, "tstart_exit.qma")
    with open(src_exit, "w", encoding="utf-8") as f:
        f.write(CRASH_SRC)
    src_long = os.path.join(ROOT, "tests", "tstart_longrun.qma")
    bad = 0

    # ---- 1) 缺陷形状：main 不等 join 直接返回 ----
    print(f"=== [1] tstart_exit × {a.runs}（qlmc={a.qlmc}）===")
    exe = os.path.join(td, "tstart_exit.exe")
    if not build(a.qlmc, src_exit, exe):
        return 1
    t0 = time.time()
    hist = tally(exe, a.runs)
    print(f"    rc 分布：{hist}（{time.time() - t0:.1f}s）")
    if set(hist) != {0}:
        print("[FAIL] 退出期出现非 0 rc —— 线程 teardown 回收没生效")
        bad += 1
    else:
        print(f"[PASS] {a.runs} 次全部 rc=0")

    # ---- 2) 长活线程不得阻塞退出 ----
    print("=== [2] tstart_longrun：main 返回 + 长活线程必须能退出 ===")
    exe2 = os.path.join(td, "tstart_longrun.exe")
    if not build(a.qlmc, src_long, exe2):
        return 1
    r, dt = run_longrun(exe2, a.timeout)
    if r is None:
        print(f"[FAIL] {a.timeout}s 内没退出 —— 入口把长活线程也等了（挂死）")
        bad += 1
    else:
        out = (r.stdout or b"").decode("utf-8", "replace").replace("\r\n", "\n")
        want = "tstart-longrun started\ntstart-longrun bye\n"
        print(f"    rc={r.returncode} 用时 {dt:.2f}s stdout={out!r}")
        if r.returncode != 0 or out != want:
            print(f"[FAIL] 期望 rc=0 且 stdout={want!r}")
            bad += 1
        else:
            print("[PASS] 进程正常退出、stdout 一致")

    # ---- 3) 修前对照（可选，只打印分布，不算失败）----
    if a.baseline_qlmc:
        print(f"=== [3] 修前对照 baseline={a.baseline_qlmc} × {a.runs} ===")
        exe3 = os.path.join(td, "tstart_exit_base.exe")
        if build(a.baseline_qlmc, src_exit, exe3):
            hist3 = tally(exe3, a.runs)
            print(f"    旧编译器 rc 分布：{hist3}（非 0 = 缺陷复现）")
        else:
            print("    [SKIP] 旧编译器编不过这份源码（不同基线）")

    print("=== 结论 ===")
    if bad:
        print(f"FAIL：{bad} 项")
        return 1
    print("PASS：退出期回收 + 长活线程不挂死")
    return 0


if __name__ == "__main__":
    sys.exit(main())
