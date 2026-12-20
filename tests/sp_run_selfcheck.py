#!/usr/bin/env python3
"""sp_run_selfcheck.py —— `tests/sp_run.py` 的自检（判据：有界、语义等价、无残留）

用法：
  python3 tests/sp_run_selfcheck.py          # 全部检查，末行 SELFTEST: PASS/FAIL
  python3 tests/sp_run_selfcheck.py -v       # 额外打印每条证据命令

检查项（对应任务验收）：
  A. 语义等价：text/bytes 两种模式、rc 透传、check=True 抛 CalledProcessError、
     input=、stdout 不进管道。全部与 `subprocess.run` 结果逐字段比较。
  B. 同组孙进程持有管道：改前（裸 `subprocess.run` 无 timeout）在 8 s 硬上限内
     挂死（外层 rc=124）；改后 sp_run 在 timeout 内返回 rc=124 且 `timed_out`。
  C. 逃逸孙进程（setsid，管道写端被带到新会话）：sp_run 在
     `timeout + QLMC_SP_DRAIN` 有界窗口内返回 rc=124，不阻塞在 EOF；且
     （v5.66 起）sp_run 按「本次管道 inode」清扫持有者 → 逃逸孙进程被杀、无残留。
  D. 残留检查：B 的同组孙进程必须已被整组 SIGKILL 收掉（pgrep 无命中）。
  E. 负向：与本次管道无关的独立进程、以及并发 sp_run 调用的子进程，在超时
     清理后必须仍存活（管道 inode 匹配不会误杀）。
  F. 边界：逃逸且**不持本次管道**的孙进程不在清扫范围（不误杀；可复跑证明
     这条边界是有意为之，而不是漏杀）。
"""
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sp_run  # noqa: E402

VERBOSE = "-v" in sys.argv[1:]
failures = []


def check(name, condition, detail=""):
    if VERBOSE or not condition:
        print("%-58s %s %s" % (name, "PASS" if condition else "FAIL", detail))
    else:
        print("%-58s PASS" % name)
    if not condition:
        failures.append("%s %s" % (name, detail))


# 子进程脚本：派生一个持有 stdout/stderr 管道的孙进程后**立刻退出**。
#   mode=ingroup —— 普通 Popen，孙进程留在同一进程组（应被 killpg 收掉）
#   mode=escaped —— setsid 新会话，孙进程逃出进程组（管道写端跟着逃逸）
_SPAWN = r"""
import subprocess, sys
mode, marker = sys.argv[1], sys.argv[2]
cmd = ["sh", "-c", "sleep 30  # " + marker]
if mode == "escaped":
    subprocess.Popen(["setsid"] + cmd, stdin=subprocess.DEVNULL)
else:
    subprocess.Popen(cmd)
print("spawned", flush=True)
"""


def _spawn_cmd(mode, marker):
    return [sys.executable, "-c", _SPAWN, mode, marker]


def _pgrep(marker):
    try:
        r = subprocess.run(["pgrep", "-f", marker], capture_output=True, text=True,
                           timeout=10)
        return r.returncode == 0
    except Exception:
        return False


def _cleanup(marker):
    try:
        subprocess.run(["pkill", "-f", marker], capture_output=True, timeout=10)
    except Exception:
        pass


def part_a_semantics():
    # text 模式
    r = sp_run.run([sys.executable, "-c", "print('hi'); raise SystemExit(3)"],
                   capture_output=True, text=True)
    ref = subprocess.run([sys.executable, "-c", "print('hi'); raise SystemExit(3)"],
                         capture_output=True, text=True)
    check("A1 text 模式 stdout/rc/stderr 与 subprocess.run 全等",
          (r.stdout, r.stderr, r.returncode) ==
          (ref.stdout, ref.stderr, ref.returncode),
          repr((r.stdout, r.stderr, r.returncode)))
    check("A2 正常路径 timed_out=False", r.timed_out is False, repr(r.timed_out))

    # bytes 模式
    rb = sp_run.run([sys.executable, "-c", "print('hi')"], capture_output=True)
    refb = subprocess.run([sys.executable, "-c", "print('hi')"],
                          capture_output=True)
    check("A3 bytes 模式 stdout 为 bytes 且全等",
          rb.timed_out is False and
          rb.stdout == refb.stdout and isinstance(rb.stdout, bytes),
          repr(rb.stdout))

    # check=True
    try:
        sp_run.run([sys.executable, "-c", "raise SystemExit(7)"],
                   capture_output=True, text=True, check=True)
        check("A4 check=True 非零退出抛 CalledProcessError", False, "未抛出")
    except subprocess.CalledProcessError as exc:
        check("A4 check=True 非零退出抛 CalledProcessError",
              exc.returncode == 7, repr(exc.returncode))

    # input=
    ri = sp_run.run([sys.executable, "-c",
                     "import sys; sys.stdout.write(sys.stdin.read().upper())"],
                    input="abc", capture_output=True, text=True)
    check("A5 input= 转发 + 文本大写结果",
          ri.timed_out is False and ri.stdout == "ABC",
          repr((ri.stdout, ri.timed_out)))

    # 不捕获输出（stdout 继承/重定向到 DEVNULL）
    rn = sp_run.run([sys.executable, "-c", "pass"], stdout=subprocess.DEVNULL)
    check("A6 不捕获时 stdout=None 且 rc=0",
          rn.timed_out is False and
          rn.stdout is None and rn.returncode == 0,
          repr((rn.stdout, rn.returncode, rn.timed_out)))


def part_b_ingroup():
    marker = "SPRUN_MARKER_INGROUP_%d" % os.getpid()
    _cleanup(marker)
    # 改前：内层用裸 subprocess.run(..., capture_output=True) 无 timeout ——
    # 直接子进程派生持有管道的孙进程后退出，communicate() 等 EOF 永久阻塞；
    # 由外层 `timeout 8` 兜底，必须观察到挂死（rc=124）。
    inner = r"""
import subprocess, sys
marker = sys.argv[1]
code = ("import subprocess;"
        "subprocess.Popen(['sh','-c','sleep 30  # " + marker + "']);"
        "print('spawned', flush=True)")
subprocess.run([sys.executable, "-c", code], capture_output=True)  # 无 timeout
"""
    fd, inner_path = tempfile.mkstemp(prefix="sprun_oldhang_", suffix=".py")
    with os.fdopen(fd, "w") as fh:
        fh.write(inner)
    t0 = time.time()
    old = subprocess.run(["timeout", "8", sys.executable, inner_path, marker],
                         capture_output=True, text=True)
    old_elapsed = time.time() - t0
    check("B1 改前：裸 subprocess.run 无 timeout 被 8 s 硬上限杀掉（即挂死）",
          old.returncode == 124, "rc=%r elapsed=%.2fs" % (old.returncode, old_elapsed))
    os.unlink(inner_path)
    _cleanup(marker)

    # 改后：sp_run 有界返回
    t0 = time.time()
    r = sp_run.run(_spawn_cmd("ingroup", marker), capture_output=True,
                   text=True, timeout=2.0)
    new_elapsed = time.time() - t0
    check("B2 改后：sp_run 在 timeout 内返回 rc=124 且 timed_out=True",
          r.returncode == 124 and r.timed_out is True,
          "rc=%r timed_out=%r elapsed=%.2fs" % (r.returncode, r.timed_out,
                                                new_elapsed))
    check("B3 改后：收敛时间有界（≤ timeout + drain + 3 s）",
          new_elapsed <= 2.0 + sp_run.DRAIN + 3.0, "elapsed=%.2fs" % new_elapsed)
    time.sleep(0.3)
    check("B4 同组孙进程已被整组 SIGKILL（无残留）", not _pgrep(marker))
    _cleanup(marker)


def part_c_escaped():
    marker = "SPRUN_MARKER_ESCAPED_%d" % os.getpid()
    _cleanup(marker)
    t0 = time.time()
    r = sp_run.run(_spawn_cmd("escaped", marker), capture_output=True,
                   text=True, timeout=1.0)
    elapsed = time.time() - t0
    check("C1 逃逸孙进程持管道：sp_run 仍有界返回 rc=124",
          r.returncode == 124 and r.timed_out is True,
          "rc=%r elapsed=%.2fs" % (r.returncode, elapsed))
    check("C2 收敛窗口 ≤ timeout + drain + 3 s（未卡 EOF）",
          elapsed <= 1.0 + sp_run.DRAIN + 3.0, "elapsed=%.2fs" % elapsed)
    check("C3 超时标记写入 stderr", "sp_run: TIMEOUT" in (r.stderr or ""),
          repr((r.stderr or "")[:80]))
    check("C5 放弃读管道时 stdout 归一到空串（调用方可安全切片/解码）",
          r.stdout is not None and isinstance(r.stdout, str), repr(r.stdout))
    time.sleep(0.3)
    leaked = _pgrep(marker)
    check("C4 逃逸孙进程已被 sp_run 清扫（按管道 inode SIGKILL，pgrep 无命中）",
          leaked is False, "was_leaked_before=%r" % (leaked,))
    _cleanup(marker)  # 若实现回退，自检不留下泄漏进程


def part_e_no_collateral_kill():
    """负向：超时清理只按本次管道 inode 匹配，不得误杀无关/并发进程。"""
    unrelated = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(30)"],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, env=dict(os.environ))
    marker = "SPRUN_MARKER_NEG_%d" % os.getpid()
    _cleanup(marker)
    concurrent = {}

    def _other_call():
        concurrent["r"] = sp_run.run(
            [sys.executable, "-c", "import time; time.sleep(2.0)"],
            capture_output=True, text=True, timeout=10.0)

    worker = threading.Thread(target=_other_call)
    worker.start()
    time.sleep(0.25)
    r = sp_run.run(_spawn_cmd("escaped", marker), capture_output=True,
                   text=True, timeout=1.0)
    worker.join(8.0)
    time.sleep(0.3)
    try:
        check("E1 超时调用本身仍按预期收敛（rc=124）",
              r.returncode == 124 and r.timed_out is True,
              "rc=%r timed_out=%r" % (r.returncode, r.timed_out))
        check("E2 无关的独立进程未被误杀（仍存活）",
              unrelated.poll() is None and unrelated.returncode is None,
              "rc=%r" % (unrelated.poll(),))
        other = concurrent.get("r")
        check("E3 并发 sp_run 调用的子进程未被误杀（rc=0 完成）",
              other is not None and other.returncode == 0,
              "rc=%r" % (None if other is None else other.returncode,))
    finally:
        try:
            unrelated.kill()
            unrelated.wait(timeout=5)
        except Exception:
            pass
        _cleanup(marker)


def part_d_timeout_marker_bytes():
    marker = "SPRUN_MARKER_BYTES_%d" % os.getpid()
    _cleanup(marker)
    r = sp_run.run(_spawn_cmd("ingroup", marker), capture_output=True, timeout=1.0)
    check("D1 bytes 模式下超时标记是 bytes",
          r.timed_out is True and isinstance(r.stderr, bytes)
          and b"sp_run: TIMEOUT" in r.stderr, repr((r.stderr or b"")[:60]))
    check("D2 bytes 模式下 stdout 归一到空字节",
          r.stdout is not None and isinstance(r.stdout, bytes), repr(r.stdout))
    _cleanup(marker)


def part_f_escaped_without_pipe():
    """边界（可复跑）：逃逸且**不持本次管道**的孙进程不在清扫范围。

    这类进程不会阻塞管道 EOF，不是挂死来源；程序自己 daemonize 的后台进程
    语义上也不该被测试执行器顺手杀掉。本检查把「不误杀」钉成判据。
    """
    marker = "SPRUN_MARKER_NOPIPE_%d" % os.getpid()
    _cleanup(marker)
    code = (
        "import subprocess,sys,time;"
        "subprocess.Popen(['setsid','sh','-c','sleep 30 # " + marker + "'],"
        "stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,"
        "stderr=subprocess.DEVNULL);"
        "time.sleep(30)"
    )
    r = sp_run.run([sys.executable, "-c", code], capture_output=True,
                   text=True, timeout=1.0)
    time.sleep(0.3)
    survived = _pgrep(marker)
    try:
        check("F1 逃逸且不持本次管道的孙进程不在清扫范围（边界，非挂死来源）",
              r.returncode == 124 and r.timed_out is True and survived is True,
              "rc=%r survived=%r" % (r.returncode, survived))
    finally:
        _cleanup(marker)


def main():
    if shutil.which("pgrep") is None or shutil.which("timeout") is None:
        print("SELFTEST: SKIP（缺 pgrep/timeout 工具）")
        return 0
    print("sp_run selfcheck: TIMEOUT=%gs DRAIN=%gs" % (sp_run.TIMEOUT, sp_run.DRAIN))
    part_a_semantics()
    part_b_ingroup()
    part_c_escaped()
    part_d_timeout_marker_bytes()
    part_e_no_collateral_kill()
    part_f_escaped_without_pipe()
    if failures:
        print("\nSELFTEST: FAIL（%d 项）" % len(failures))
        for f in failures:
            print("  - " + f)
        return 1
    print("\nSELFTEST: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
