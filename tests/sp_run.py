#!/usr/bin/env python3
"""sp_run.py —— 统一的**有界**子进程执行器（wine 管道/逃逸孙进程/无界等待守卫）

为什么有这个模块
================
仓库里反复出现的「挂死」坑有两类，根都在标准库 `subprocess.run`：

1. **没给 timeout 的调用是无界的**。`tests/qlmc_test.py` 有 100 处
   `subprocess.run`，本模块落地前 **89 处没有 `timeout=`**。任何一次 wine 调用
   卡住（wineserver 争用、PE 进程死锁、管道写端未关）都会让 887 条差分门禁
   永久等待——v5.65.0 发布门禁的 75.8 min 现场（`WIN-SUITE-V565.md` §1）就是
   这一类；v5.65.1 门禁本次被并发拖到 49 min。
2. **给了 timeout 也只 kill 直接子进程**。wine 会派生 wineserver / wineloader /
   服务进程，应用自己还会 CreateThread / 系统调用派生；直接子进程被 SIGKILL
   后，这些**孙进程可能仍持有 stdout/stderr 的写端**。收尸路径若再等管道 EOF
   就是无界等待（本模块用「二次限时收尾 + 放弃读管道」把它变成有界）。

接口
====
`run(cmd, *, timeout=None, check=False, capture_output=False, input=None, **kw)`
与 `subprocess.run` **同签名、同语义**（返回 `subprocess.CompletedProcess`，
`capture_output` / `text` / `encoding` / `errors` / `cwd` / `env` / `check` 全部
照常），区别只有超时与收尸路径：

* 非 Windows：`start_new_session=True` 起独立进程组；超时先
  `os.killpg(pgid, SIGKILL)` 杀**整组**，再 `communicate(timeout=drain)` 限时收尾；
  仍拿不到 EOF（孙进程 setsid 逃逸并持有管道）就关管道、不再读，返回
  `returncode=124` 且 `result.timed_out = True`，stderr 追加
  `sp_run: TIMEOUT ...` 标记（text 模式给 `str`，bytes 模式给 `bytes`）。
* Windows：`taskkill /F /T /PID` 杀进程树后限时收尾（仓库测试实际跑在
  Linux+wine 上，这条分支只保证不挂死、不保证 wine 语义）。

默认值（环境变量可覆盖）：

* `QLMC_SP_TIMEOUT`：单次调用默认超时秒数，默认 **600**（恒为 2 的幂外的大值，
  正常调用远小于它；只有真挂死才触发）。
* `QLMC_SP_DRAIN`：超时杀组后等待管道 EOF 的秒数，默认 **5**。

边界（诚实说明）
================
* **`setsid` 逃逸到新会话的孙进程**：超时后除 `killpg` 外，本模块会在
  Linux（有 `/proc`）上按「stdout/stderr 管道 inode」精确清扫仍持有**本次**
  管道的逃逸进程（`/proc/<pid>/fd/* -> pipe:[<ino>]`，最多 3 轮有界重扫）。
  每个调用自己 `Popen` 出的管道独占 inode，因此不会命中其它并发调用、
  `wineserver` 或无关进程，也不依赖环境变量（清空 env 的逃逸进程同样能杀）。
  **不持有本次管道的逃逸进程不杀**——它不会阻塞管道 EOF，不是挂死来源；
  非 Linux/无 `/proc` 环境跳过该清扫，仅保证「不再被管道拖住」。
* 超时是**受控 FAIL**（方向安全）：调用方拿到的 rc=124 会在差分/断言处变成
  测试失败，不会静默假绿。
* 判据/断言/输出格式一律不改；只增加异常路径的有界收敛。
"""
import os
import signal
import subprocess
import sys
import time

__all__ = ["run", "TIMEOUT", "DRAIN", "TIMEOUT_RC"]

#: 超时收敛时合成的返回码（与 `timeout(1)` 一致）
TIMEOUT_RC = 124


def _env_float(name, default):
    raw = os.environ.get(name)
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    return value if value > 0 else default


#: 单次调用默认超时（秒）
TIMEOUT = _env_float("QLMC_SP_TIMEOUT", 600.0)
#: 超时杀组后等待管道 EOF 的二次窗口（秒）
DRAIN = _env_float("QLMC_SP_DRAIN", 5.0)


def _timeout_text(seconds):
    return "sp_run: TIMEOUT after %ss: process group killed, pipes dropped\n" % (
        ("%g" % seconds),)


def _finish(args, rc, out, err, timed_out, text_mode, seconds,
            encoding=None, errors=None):
    """组装 CompletedProcess；text 模式下把超时标记写进 stderr。"""
    # 超时异常里携带的 partial 输出在标准库实现中恒为 **bytes**（即使 text=True），
    # 这里按调用方模式归一，保证调用方拿到的类型与 subprocess.run 一致。
    if text_mode:
        codec = encoding or "utf-8"
        if isinstance(out, bytes):
            out = out.decode(codec, errors or "replace")
        if isinstance(err, bytes):
            err = err.decode(codec, errors or "replace")
    else:
        codec = encoding or "utf-8"
        if isinstance(out, str):
            out = out.encode(codec, errors or "replace")
        if isinstance(err, str):
            err = err.encode(codec, errors or "replace")
    if timed_out:
        # 管道被放弃读取时可能是 None：归一到空串/空字节，调用方照常能切片/解码。
        if out is None:
            out = "" if text_mode else b""
        marker = _timeout_text(seconds)
        if text_mode:
            err = (err or "") + marker
        else:
            err = (err or b"") + marker.encode("utf-8", "replace")
    result = subprocess.CompletedProcess(args, rc, out, err)
    result.timed_out = timed_out
    # v5.67（DEFECTS-ROUND3 D3）：把**本次调用的超时值**一起带出去。
    # 修前超时项只能报"运行超时"，看不出是 60 s 还是 600 s 的预算被吃满 ——
    # `tests/qlmc_test.py` 的 `timed_out_msg()` 直接引用它。
    result.timeout_s = seconds
    return result


def _kill_group(proc):
    """SIGKILL 整个进程组；进程已退出/无权限时退回 kill 直接子进程。"""
    if os.name == "nt":
        try:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                           capture_output=True, timeout=10)
        except Exception:
            pass
        try:
            proc.kill()
        except Exception:
            pass
        return
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        try:
            proc.kill()
        except Exception:
            pass


def _close_pipes(proc):
    for stream in (proc.stdout, proc.stderr, proc.stdin):
        if stream is not None:
            try:
                stream.close()
            except Exception:
                pass


#: 逃逸管道持有者清扫的有界重扫轮数（防 fork 竞态；每轮后 sleep 0.05s）
_ESCAPED_KILL_ROUNDS = 3


def _pipe_inodes(proc):
    """本次子进程 stdout/stderr 管道的 inode 集合。

    读端 fd 的 `st_ino` 与 `/proc/<pid>/fd/*` 的 `pipe:[<ino>]` 是同一个 inode
    （已实测；见 SPRUN-GUARD2-REPORT）。stdin 不进集合：读端被孙进程持有不会
    阻塞我们等 EOF。
    """
    inodes = set()
    for stream in (proc.stdout, proc.stderr):
        if stream is None:
            continue
        try:
            inodes.add(os.fstat(stream.fileno()).st_ino)
        except (OSError, ValueError):
            pass
    return inodes


def _pids_holding_pipes(inodes):
    """扫 `/proc/<pid>/fd/*`，返回 fd 指向 `inodes` 的进程号（不含自身）。"""
    if not inodes or not os.path.isdir("/proc"):
        return []
    me = os.getpid()
    hits = []
    try:
        names = os.listdir("/proc")
    except OSError:
        return hits
    for name in names:
        if not name.isdigit():
            continue
        pid = int(name)
        if pid == me:
            continue
        fddir = "/proc/%s/fd" % name
        try:
            fds = os.listdir(fddir)
        except OSError:
            continue
        for fd in fds:
            try:
                target = os.readlink(fddir + "/" + fd)
            except OSError:
                continue
            if target.startswith("pipe:[") and target.endswith("]"):
                try:
                    ino = int(target[6:-1])
                except ValueError:
                    continue
                if ino in inodes:
                    hits.append(pid)
                    break
    return hits


def _kill_escaped_pipe_holders(inodes):
    """SIGKILL 仍持有本次 stdout/stderr 管道的进程（含 setsid 逃逸孙进程）。

    只按管道 inode 匹配：不按环境变量、不按名字，因此不会误杀无关进程。
    返回被 kill 的 pid 列表（仅供自检/诊断）。非 Linux/无 /proc 时返回 []。
    """
    killed = []
    if not inodes or not os.path.isdir("/proc"):
        return killed
    for _ in range(_ESCAPED_KILL_ROUNDS):
        pids = _pids_holding_pipes(inodes)
        if not pids:
            break
        for pid in pids:
            try:
                os.kill(pid, signal.SIGKILL)
                killed.append(pid)
            except OSError:
                pass
        time.sleep(0.05)
    return killed


def run(cmd, *, timeout=None, check=False, capture_output=False, input=None,
        **kwargs):
    """`subprocess.run` 的有界版本；语义等价，收尸路径有界。

    参数与 `subprocess.run` 相同（见模块文档）。`timeout=None` 用模块默认
    `TIMEOUT`（不是无限）。
    """
    if timeout is None:
        timeout = TIMEOUT
    if capture_output:
        kwargs.setdefault("stdout", subprocess.PIPE)
        kwargs.setdefault("stderr", subprocess.PIPE)
    if input is not None:
        kwargs.setdefault("stdin", subprocess.PIPE)

    text_mode = bool(kwargs.get("text") or kwargs.get("encoding")
                     or kwargs.get("errors")
                     or kwargs.get("universal_newlines"))

    if os.name == "nt":  # 仓库测试实际不在 Windows 上跑；保证有界即可
        wkw = dict(kwargs)
        if input is not None:
            wkw.pop("stdin", None)  # 标准库 run(input=...) 会自己设 stdin=PIPE
        try:
            result = subprocess.run(cmd, timeout=timeout, check=False,
                                    input=input, **wkw)
            return _checked(result, check)
        except subprocess.TimeoutExpired:
            args = cmd if isinstance(cmd, (list, tuple)) else [cmd]
            return _checked(_finish(args, TIMEOUT_RC, None, None, True,
                                    text_mode, timeout,
                                    kwargs.get("encoding"),
                                    kwargs.get("errors")), check)

    # POSIX：独立进程组 + 整组 SIGKILL + 二次限时收尾
    kwargs.pop("start_new_session", None)
    proc = subprocess.Popen(cmd, start_new_session=True, **kwargs)
    inodes = _pipe_inodes(proc)
    try:
        out, err = proc.communicate(input, timeout=timeout)
        return _checked(_finish(proc.args, proc.returncode, out, err, False,
                                text_mode, timeout, kwargs.get("encoding"),
                                kwargs.get("errors")), check)
    except subprocess.TimeoutExpired as exc:
        first_out = getattr(exc, "output", None)
        first_err = getattr(exc, "stderr", None)
        _kill_group(proc)
        # setsid 逃逸出进程组的孙进程：按「仍持有本次管道」精确清扫（v5.66）
        _kill_escaped_pipe_holders(inodes)
        try:
            out, err = proc.communicate(timeout=DRAIN)
            rc = TIMEOUT_RC
        except subprocess.TimeoutExpired:
            # 孙进程带着管道逃逸：再扫一轮并按 inode 清扫，然后放弃读取、等直接子进程收尸（有界）
            _kill_escaped_pipe_holders(inodes)
            _close_pipes(proc)
            try:
                proc.wait(timeout=DRAIN)
            except subprocess.TimeoutExpired:
                pass
            out, err = first_out, first_err
            rc = TIMEOUT_RC
        return _checked(_finish(proc.args, rc, out, err, True, text_mode,
                                timeout, kwargs.get("encoding"),
                                kwargs.get("errors")), check)
    finally:
        if proc.poll() is None:  # 极小概率：收尸后仍有残留状态
            _kill_group(proc)
        _close_pipes(proc)


def _checked(result, check):
    if check and result.returncode:
        raise subprocess.CalledProcessError(result.returncode, result.args,
                                            output=result.stdout,
                                            stderr=result.stderr)
    return result


if __name__ == "__main__":  # 冒烟：python3 tests/sp_run.py -- echo hi
    argv = sys.argv[1:]
    if argv and argv[0] == "--":
        argv = argv[1:]
    r = run(argv or ["/bin/echo", "sp_run ok"], capture_output=True, text=True)
    sys.stdout.write(r.stdout or "")
    sys.stderr.write(r.stderr or "")
    raise SystemExit(r.returncode)
