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
* **不保证**杀掉 `setsid` 逃逸到新会话的孙进程（那已不在进程组里）；本模块
  保证的是「不再被它的管道拖住」——这正是挂死的直接原因。逃逸进程由
  `wineserver -k` / 系统清理，`tests/sp_run_selfcheck.py` 有残留检查项。
* 超时是**受控 FAIL**（方向安全）：调用方拿到的 rc=124 会在差分/断言处变成
  测试失败，不会静默假绿。
* 判据/断言/输出格式一律不改；只增加异常路径的有界收敛。
"""
import os
import signal
import subprocess
import sys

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
    try:
        out, err = proc.communicate(input, timeout=timeout)
        return _checked(_finish(proc.args, proc.returncode, out, err, False,
                                text_mode, timeout, kwargs.get("encoding"),
                                kwargs.get("errors")), check)
    except subprocess.TimeoutExpired as exc:
        first_out = getattr(exc, "output", None)
        first_err = getattr(exc, "stderr", None)
        _kill_group(proc)
        try:
            out, err = proc.communicate(timeout=DRAIN)
            rc = TIMEOUT_RC
        except subprocess.TimeoutExpired:
            # 孙进程带着管道逃逸：放弃读取，等直接子进程收尸（有界）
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
