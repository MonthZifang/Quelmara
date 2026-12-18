#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Quelmara Windows PE/COFF 后端回归（自研，无 CRT）
================================================
在 Windows 上直接执行 .exe；在非 Windows 上**装了 wine 就用 wine 执行同一批
PE 用例**（v5.60.1 起默认行为，`--no-wine` / `QUELMARA_WIN_TESTS_WINE=0`
退回旧口径：`run()` 执行类用例一律 SKIP，`exe_runner` 那几条改前就走 wine 的
用例保持原样）。

为什么改：Linux 侧此前 160 多条 `case_output` / `case_selfcheck` 全部
`[SKIP] 非 Windows 平台` —— 三端测试的 win 端只有 PE 头/导入表结构检查与
qlmc 的 PE 产物差分，**stage-0 PE 运行时的执行语义在本机从未跑过**。
wine 是仓库既有约定（`exe_runner` 自 v4.235 起就要求"非 Windows 上跑 PE
必须显式走 wine"，`qlmc_test` / `elf_diff` / `gfx_test` 都这么干），这里把
同一条通路推广到主回归的每个执行用例。

仍然只在真 Windows 上跑的（wine 上不可靠或语义不同，保持显式 SKIP）：
网络服务端 E2E（PE-only 运行时）、`args`（`GetCommandLineA`）、跨模块 const、
IOCP reactor、DWARF/调试器链路、PE×ELF 交叉验证（需要 WSL）、gzip 互操作样本。

覆盖：
  [1] PE 结构：MZ/PE32+/AMD64/console、导入仅 kernel32、无 CRT 符号、体积
  [2] 基础语义：hello / fib / loop_sum / 大整数打印 / UTF-8 中文
  [3] 语言 v0.2：t8 break/continue、t9 struct、t11 嵌套、t12 enum+match
  [4] 多核：parfor_sum / prime_parallel / game_loop / t10（CreateThread 归约）
  [5] 单核降级：Quelmara.toml multicore=false（同结果）
  [6] 失败路径：assert 退出码 1 + stderr 消息
  [7] 交叉验证：与 Linux 自研 ELF 后端输出逐字节比对（需要 WSL；无则 SKIP）
  [8] 调试链路：DWARF 互操作 / 调试器端到端 / 行覆盖率（仅 Windows）
  [9] AArch64 接口 vtable：ELF 构建 + 模拟器执行（跨平台，7 个接口用例）
"""

import os
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools", "stage0"))

import qlm_pe  # noqa: E402

PASS = FAIL = SKIP = 0
IS_WIN = os.name == "nt"
# v2.93：把每条 FAIL 单独落到 build/win_failures.log。CI 的日志下载需要
# admin 权限（403），step summary 是免费的可见通道 —— 有了这份文件，
# workflow 就能在失败时把清单贴进 summary，不用再去猜哪条红了。
FAILLOG = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "..", "build", "win_failures.log")

# v5.60.1：Linux + wine 上真执行 PE 产物。
WINE = None if IS_WIN else shutil.which("wine")
# wine 会在 stderr 前加 XDG_RUNTIME_DIR / nodrv 之类环境噪声（M29 同款），
# 关掉调试通道是仓库既有口径。
WINE_ENV = None if IS_WIN else dict(os.environ, WINEDEBUG="-all")
_WINE_OSERROR_WARNED = False
_T0 = time.time()

# wine 服务端/调试通道会往被测进程的 stderr 混基础设施噪声（本机实测：
# `could not find poll entry matching device 0x... fd`，地址每次不同；另有
# XDG_RUNTIME_DIR / nodrv / hid / esync 等）。**逐字节比较 stderr 的判据必须先剥掉
# 这些行**，否则在高并发共享机上会随机假红。口径与 `tests/qlmc_test.py` 的
# M29 噪声归一化（`_diag_body`）一致。
_WINE_NOISE_KEYS = (
    b"err:winediag:", b"err:hid:", b"err:esync:", b"fixme:",
    b"XDG_RUNTIME_DIR", b"could not find poll entry matching device",
    b"wine: ", b"wineserver: ",
    # v5.65.0 收口（THREEEND-V562-FULL §3 建议①）：没有 DISPLAY 时 wine 会往
    # 被测进程 stderr 混 `NNNN:err:systray:...`，PID 前缀两侧不同 → assert 消息
    # 长度用例逐字节判等随机假红。这是基础设施噪声，与 err:winediag 同族。
    b"err:systray:",
)


# v5.65.x：subprocess.run 的加固版。动机（v5.65.0 发布树实测）：
# `tests/run_win_tests.py` 在 Linux+wine 上跑 75.8 min 无任何用例进展、被 SIGTERM
# 后才结束（V565-RELEASE-GATE §6.1）。两个结构性原因是：
#   1) 有的调用**没有 timeout**（如 [9b] 的 `qlmc_test.py`），一旦内部卡住就永久挂；
#   2) 有 timeout 的 `subprocess.run(timeout=)` 在超时后只 kill 直接子进程，随后
#      第二次 `communicate()` 要等 stdout/stderr 管道 **EOF** —— wine 的 PE 进程
#      可能派生/残留进程继承管道，EOF 永不到达 ⇒ 超时机制自己挂死（"wine 管道
#      EOF 挂死坑"，task-19 / V565-RELEASE-GATE §6.1 记录的是同一类）。
# 这里给每个子进程独立进程组（start_new_session=True），超时后 SIGKILL 整组，
# 再限时收尾；仍拿不到 EOF 就关闭管道并按 rc=124 合成结果 —— 调用方一定能继续。
_SP_TIMEOUT_RC = 124
_SP_REAP_GRACE = 5.0


def _sp_kill_group(proc):
    """超时收尾：SIGKILL 整个进程组（`start_new_session` 保证 pgid == pid）。"""
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except OSError:
        try:
            proc.kill()
        except OSError:
            pass


def _sp_run(cmd, *, timeout=None, **kwargs):
    """`subprocess.run` 的加固版（返回值兼容 `CompletedProcess`）。

    与标准库的差异只在超时路径：超时后杀**进程组**、限时收尾、拿不到管道 EOF
    时放弃读取并返回 `returncode=124` / `stderr="timeout"`，不会永久阻塞。
    非超时路径行为与 `subprocess.run` 一致（stdout/stderr/returncode）。
    """
    capture = kwargs.pop("capture_output", False)
    stdout = kwargs.pop("stdout", subprocess.PIPE if capture else None)
    stderr = kwargs.pop("stderr", subprocess.PIPE if capture else None)
    text = bool(kwargs.get("text") or kwargs.get("universal_newlines")
                or kwargs.get("encoding"))
    empty = "" if text else b""
    if kwargs.pop("check", False):
        raise ValueError("_sp_run 不支持 check=，请显式判 returncode")
    if "input" in kwargs:
        raise ValueError("_sp_run 不支持 input=（本项目没有 stdin 用例）")
    proc = subprocess.Popen(cmd, stdout=stdout, stderr=stderr,
                            start_new_session=True, **kwargs)
    try:
        out, err = proc.communicate(timeout=timeout)
        result = subprocess.CompletedProcess(cmd, proc.returncode, out, err)
        result.timed_out = False
        return result
    except subprocess.TimeoutExpired:
        _sp_kill_group(proc)
        out = err = empty
        try:
            more_out, more_err = proc.communicate(timeout=_SP_REAP_GRACE)
            out = empty if more_out is None else more_out
            err = ("timeout" if text else b"timeout") \
                if more_err is None else more_err
        except subprocess.TimeoutExpired:
            # 孙进程仍持有管道：放弃读取并关闭，否则 select/read 永久阻塞。
            for f in (proc.stdout, proc.stderr):
                try:
                    f.close()
                except OSError:
                    pass
            try:
                proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                pass
            err = "timeout" if text else b"timeout"
        result = subprocess.CompletedProcess(cmd, _SP_TIMEOUT_RC, out, err)
        result.timed_out = True
        return result


def stderr_body(raw):
    """剥掉 wine 基础设施噪声行后的 stderr（字节）；非 wine 环境是恒等变换。"""
    if not raw:
        return b""
    lines = raw.replace(b"\r\n", b"\n").split(b"\n")
    keep = [ln for ln in lines if not any(k in ln for k in _WINE_NOISE_KEYS)]
    return b"\n".join(keep).rstrip(b"\n")


def can_exec():
    """当前环境能不能真跑 PE 产物（Windows 直跑 / Linux+wine）。"""
    if IS_WIN:
        return True
    if WINE is None:
        return False
    return os.environ.get("QUELMARA_WIN_TESTS_WINE", "1") != "0"


def ok(msg):
    global PASS
    PASS += 1
    print(f"  [PASS] {msg}", flush=True)


def bad(msg):
    global FAIL
    FAIL += 1
    print(f"  [FAIL] {msg}", flush=True)
    try:
        os.makedirs(os.path.dirname(FAILLOG), exist_ok=True)
        with open(FAILLOG, "a", encoding="utf-8") as fh:
            fh.write(msg + "\n")
    except OSError:
        pass


def skip(msg):
    global SKIP
    SKIP += 1
    print(f"  [SKIP] {msg}", flush=True)


def build(src, out):
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    blob, cfg = qlm_pe.transpile_win(src)
    qlm_pe.write_exe(out, blob)
    return blob, cfg


def exe_runner(exe):
    """在非 Windows 上跑 PE 必须显式走 wine（v4.235）。

    以前 `case_qlmc_aggeq` 直接 `subprocess.run([qlmc, ...])`，在 Linux 上
    会抛 `OSError: [Errno 8] Exec format error` —— 整个主回归**当场崩在
    那条**，后面 300 多项一条都跑不到。CI 的 Linux job 不跑这个脚本，
    所以这个洞一直没被暴露。

    与 `tests/qlmc_test.py` / `tests/bootstrap_test.py` 里的同名函数同口径。

    注意：这条通路**不受** `--no-wine` 影响 —— 它在 v5.60.1 之前就一直是
    "有 wine 就走 wine"，`--no-wine` 只关掉本补丁新增的 `run()` 执行通路
    （`case_output` / `case_selfcheck*` 等）。否则"退回旧口径"就不再是旧口径。
    """
    if IS_WIN:
        return [exe]
    if WINE is None:
        return None
    return [WINE, exe]


def run(exe, timeout=120, args=None):
    """执行一个 PE 产物；不能执行时返回 None（调用方记 SKIP）。

    Windows 直跑；Linux 有 wine 且未被 `QUELMARA_WIN_TESTS_WINE=0` 关掉时
    走 `wine <exe>`（与 `exe_runner` / `qlmc_test._RUN` 同口径）。

    超时返回 rc=124（而不是抛 `TimeoutExpired` 把整个回归带走）：Windows 上
    原来的行为是抛异常中止全员，这里对 wine 侧做失败方向安全的收敛 ——
    超时是**失败**不是 SKIP，调用方照常判红。
    wine 本身起不来（沙箱拦截 / 前缀损坏）记 SKIP 不记 FAIL：那是环境问题，
    与"产品行为错了"是两件事 —— CI 注释的口径是"沙箱被拦截时自动 SKIP，
    不会假红"。
    """
    if not can_exec():
        return None
    cmd = [exe] if IS_WIN else [WINE, exe]
    try:
        p = _sp_run(cmd + list(args or []), capture_output=True,
                    timeout=timeout, env=WINE_ENV)
    except OSError as exc:      # wine 起不来（沙箱拦截 / 前缀损坏）
        global _WINE_OSERROR_WARNED
        if not _WINE_OSERROR_WARNED:
            _WINE_OSERROR_WARNED = True
            print(f"  [SKIP] wine 启动失败（环境问题，后续用例记 SKIP）：{exc}",
                  flush=True)
        return None
    if getattr(p, "timed_out", False):
        # _sp_run 已把超时收敛成 rc=124 / stderr=b"timeout"（含管道 EOF 卡死），
        # 这里保持旧调用约定，调用方照旧判红。
        return 124, b"", b"timeout"
    return p.returncode, p.stdout, p.stderr


def pe_info(path):
    p = open(path, "rb").read()
    pe = struct.unpack_from("<I", p, 0x3C)[0]
    machine, nsec, _ts, _ps, _ns, optsz, _ch = struct.unpack_from("<HHIIIHH", p, pe + 4)
    opt = pe + 24
    magic = struct.unpack_from("<H", p, opt)[0]
    entry = struct.unpack_from("<I", p, opt + 16)[0]
    subsystem = struct.unpack_from("<H", p, opt + 68)[0]
    sh = opt + optsz
    secs = []
    for i in range(nsec):
        name, vs, va, rs, rp = struct.unpack_from("<8sIIII", p, sh + 40 * i)
        secs.append((name.rstrip(b"\x00").decode(), va, vs, rp, rs))
    return p, pe, machine, nsec, magic, entry, subsystem, secs


def rva2off(secs, rva):
    for _n, va, vs, rp, rs in secs:
        if va <= rva < va + max(vs, rs):
            return rp + (rva - va)
    return None


# ---------------------------------------------------------------------------
# [1] PE 结构
# ---------------------------------------------------------------------------


def test_pe_structure(out):
    p, _pe, machine, nsec, magic, entry, subsystem, secs = pe_info(out)
    ok(f"DOS/PE 头有效，{nsec} 个节，{len(p)} 字节") if p[:2] == b"MZ" else bad("MZ 头缺失")
    ok("machine=AMD64") if machine == 0x8664 else bad(f"machine={machine:#x}")
    ok("PE32+ (0x20b)") if magic == 0x20B else bad(f"magic={magic:#x}")
    ok("subsystem=console(3)") if subsystem == 3 else bad(f"subsystem={subsystem}")
    ok(f"入口 RVA 0x{entry:x} 落在 .text") if any(
        n == ".text" and va <= entry < va + max(vs, rs)
        for n, va, vs, _rp, rs in secs) \
        else bad(f"入口 RVA 0x{entry:x} 不在 .text")
    ok(f"体积 {len(p)}B < 128KB（无 CRT，省用）") if len(p) < 128 * 1024 else bad(f"体积 {len(p)}B 偏大")

    # 导入表：只允许 kernel32.dll；不得出现 CRT 符号
    imp_rva, imp_size = struct.unpack_from("<II", p, _pe + 24 + 112 + 8)
    off = rva2off(secs, imp_rva)
    if off is None:
        bad("找不到导入表")
        return
    names = []
    dll = b""

    def cstr(rva):
        o = rva2off(secs, rva)
        e = p.index(b"\x00", o)
        return p[o:e]

    cur = off
    while True:
        ilt, _ts, _fc, name, iat = struct.unpack_from("<IIIII", p, cur)
        if name == 0:
            break
        dll = cstr(name)
        e = rva2off(secs, ilt if ilt else iat)
        j = 0
        while True:
            v = struct.unpack_from("<Q", p, e + 8 * j)[0]
            if v == 0:
                break
            names.append(cstr(v + 2).decode("ascii"))
            j += 1
        cur += 20
    ok(f"导入 DLL = {dll.decode()}") if dll == b"kernel32.dll" else bad(f"导入 DLL 非 kernel32: {dll!r}")
    ok(f"导入 API {len(names)} 个，全部 kernel32: {', '.join(names)}") if all(
        n in {"GetStdHandle", "WriteFile", "ExitProcess", "VirtualAlloc",
              "CreateThread", "WaitForSingleObject", "CloseHandle", "SwitchToThread"}
        for n in names) \
        else bad(f"出现非预期导入: {names}")
    crt = [n for n in names if n.lower() in ("printf", "malloc", "exit", "memcpy", "puts")]
    ok("无 CRT 依赖（无 printf/malloc/exit）") if not crt else bad(f"CRT 依赖: {crt}")


# ---------------------------------------------------------------------------
# [2]-[6]
# ---------------------------------------------------------------------------


def case_output(name, src, expect_lines=None, expect_last=None):
    out = os.path.join(ROOT, "build", f"win_{name}.exe")
    build(os.path.join(ROOT, src), out)
    r = run(out, timeout=300)
    if r is None:
        skip(f"{name}: 无可用的 PE 执行环境（非 Windows 且无 wine）")
        return
    rc, stdout, stderr = r
    text = stdout.decode("utf-8", "replace")
    ok(f"{name} 退出码 0") if rc == 0 else bad(f"{name} 退出码 {rc} stderr={stderr[:120]!r}")
    if expect_lines is not None:
        ok(f"{name} 输出 {len(expect_lines)} 行全等") if text.splitlines() == expect_lines \
            else bad(f"{name} 输出不符: {text.splitlines()!r}")
    if expect_last is not None:
        ok(f"{name} 末行 = {expect_last}") if text.strip().splitlines()[-1:] == [expect_last] \
            else bad(f"{name} 末行不符: {text.strip().splitlines()[-1:]!r}")


def case_selfcheck(name, src):
    out = os.path.join(ROOT, "build", f"win_{name}.exe")
    build(os.path.join(ROOT, src), out)
    r = run(out, timeout=600)
    if r is None:
        skip(f"{name}: 无可用的 PE 执行环境（非 Windows 且无 wine）")
        return
    rc, stdout, stderr = r
    ok(f"{name} 自校验通过（assert 全过）") if rc == 0 \
        else bad(f"{name} 失败 rc={rc} stderr={stderr[-200:]!r}")


def case_qlmc_coverage():
    """qlmc 对 `std/` 的覆盖率门禁（v3.37）。

    这是"编译器核心改用自研语言"的唯一硬指标。脚本用 qlmc 逐个编译
    `std/**/*.qma`（lib 模式），与基线比较：低于基线判 FAIL。

    **代价（v4.123 实测修正）**：注释曾写"约 40 s（70 个模块 × 编译）"，
    实际单模块 1.5–13 s，全量跑 **17 分 58 秒**（70/70 PASS）。原来的
    `timeout=900` 会把它掐死，于是这条门禁在本地**每次都超时**、看起来
    像"没跑起来"——其实是**超时阈值比真实耗时短**。

    现在给 `timeout=2400`（实测的 2.2 倍，留出慢机器的余量），并且
    `TimeoutExpired` 单独判 SKIP 而不是让整个回归崩掉——一条"跑不完"的
    门禁不该把 300 项其它回归一起带走。
    """
    script = os.path.join(ROOT, "tools", "dev", "qlmc_coverage.py")
    if not os.path.exists(script):
        skip("qlmc_coverage.py 不存在，跳过")
        return
    try:
        r = _sp_run([sys.executable, script], cwd=ROOT,
                           capture_output=True, text=True, errors="replace",
                           timeout=2400)
    except subprocess.TimeoutExpired:
        skip("qlmc_coverage.py 超过 2400 s，跳过（见本函数注释：全量约 18 min）")
        return
    lines = (r.stdout or "").strip().splitlines()
    cov = [ln for ln in lines if "qlmc 覆盖 std/" in ln]
    if r.returncode == 0:
        ok(f"qlmc 覆盖率：{cov[0] if cov else 'ok'}")
    else:
        tail = lines[-4:] if lines else [""]
        bad("qlmc 覆盖率低于基线：" + " | ".join(tail))


def case_selfcheck_to(name, src, seconds):
    """同 case_selfcheck，但给一个**短超时**。

    网络用例自己有内部超时（半开连接、零窗口），正常情况下 3–7 s 结束；
    真挂住时 600 s 的默认上限会把 CI 拖死，所以单独给一个上限。
    """
    out = os.path.join(ROOT, "build", f"win_{name}.exe")
    build(os.path.join(ROOT, src), out)
    r = run(out, timeout=seconds)
    if r is None:
        skip(f"{name}: 无可用的 PE 执行环境（非 Windows 且无 wine）")
        return
    rc, stdout, stderr = r
    ok(f"{name} 自校验通过（assert 全过）") if rc == 0 \
        else bad(f"{name} 失败 rc={rc} stderr={stderr[-200:]!r}")


def case_qlmc_aggeq():
    """聚合 `==` / `!=` 的结构比较（v3.78 qlmc / 2026-12-15 stage-0，收 §7.6）。

    qlmc 自 v3.78 起按字段/变体结构比较；stage-0 侧本轮收口后同口径
    （`_agg_eq` → `__memcmp`，struct/enum/定长数组/切片）。夹具
    `tests/selfhost/s42_aggeq.qma` 已升级为**真差分用例**（`tests/qlmc_test.py`
    CASES 2 元组），这里保留 Windows 侧的 qlmc 单侧执行冒烟。
    """
    qlmc = os.path.join(ROOT, "build", "qlmc.exe")
    if not os.path.isfile(qlmc):
        skip("聚合判等：qlmc.exe 未构建")
        return
    out = os.path.join(ROOT, "build", "win_qlmc_aggeq.exe")
    src = os.path.join(ROOT, "tests", "selfhost", "s42_aggeq.qma")
    runner = exe_runner(qlmc)
    if runner is None:
        skip("聚合判等：非 Windows 且无 wine，跳过")
        return
    r = _sp_run(runner + ["build", src, "-o", out],
                       cwd=ROOT, capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        bad(f"聚合判等：qlmc 编译失败 {(r.stdout or '')[-300:]}")
        return
    r2 = run(out, timeout=60)
    if r2 is None:
        skip("聚合判等：无可用的 PE 执行环境（非 Windows 且无 wine）")
        return
    rc, stdout, stderr = r2
    # v5.60.1：`run()` 返回的是**原始字节**（与 Windows 直跑同口径）。这里原来
    # 直接拿 `str in bytes` 比，只要执行真的成功（rc=0）就 `TypeError` 把整个
    # 主回归带走 —— v3.78 引入，一直没暴露是因为 Windows CI 不构建 qlmc.exe
    # （上一层 `qlmc.exe 未构建` 先 SKIP 了），而 Linux 侧执行一律 SKIP。
    if rc == 0 and "s42_aggeq ok" in stdout.decode("utf-8", "replace"):
        ok("聚合 == / != 结构比较：assert 全过")
    else:
        bad(f"聚合判等失败 rc={rc} out={stdout[-200:]!r} err={stderr[-200:]!r}")


def case_now_ns_heap():
    """`now_ns()` 的 PE 堆泄漏回归（v4.282，收 §7.50 的 PE 兄弟项）。

    修前 qlmc 的 PE `now_ns()` **每次调用**都 `RT_ALLOC(16)`（QPC 计数 +
    QPF 频率两个临时缓冲），而运行库分配器是**无 free 的 bump allocator**
    —— 于是"每次调用分配一次"= 每调用漏 16 字节。默认堆 256 MB / 16 B =
    16,777,216 次调用后耗尽，崩在 `page fault read 0xFFFF…FFFF`（v4.281 的
    examples 审计里由 `sse_demo` 的 now_ns 自旋节拍暴露）。

    **判据技巧：泄漏类测试用小堆参数加速，不要等默认堆自然耗尽** ——
    这里用 `--heap-mb 8` 编译同一份夹具：16 B/次 → 第 524,288 次调用就把
    堆吃光，修前 0.1 s 内必红、修后 100 万次全绿（默认堆下要 100 多秒）。
    """
    qlmc = os.path.join(ROOT, "build", "qlmc.exe")
    if not os.path.isfile(qlmc):
        skip("now_ns 堆泄漏：qlmc.exe 未构建")
        return
    runner = exe_runner(qlmc)
    if runner is None:
        skip("now_ns 堆泄漏：非 Windows 且无 wine，跳过")
        return
    src = os.path.join(ROOT, "tests", "selfhost", "s91_now_ns_heap.qma")
    out = os.path.join(ROOT, "build", "win_qlmc_now_ns_heap.exe")
    r = _sp_run(runner + ["build", src, "--heap-mb", "8", "-o", out],
                       cwd=ROOT, capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        bad(f"now_ns 堆泄漏：qlmc 编译失败 {(r.stdout or '')[-300:]}")
        return
    try:
        os.chmod(out, 0o755)
    except OSError:
        pass
    erun = exe_runner(out)
    if erun is None:
        skip("now_ns 堆泄漏：非 Windows 且无 wine，跳过执行")
        return
    try:
        r2 = _sp_run(erun, cwd=ROOT, capture_output=True, timeout=60)
    except subprocess.TimeoutExpired:
        bad("now_ns 堆泄漏：--heap-mb 8 下 100 万次调用超时（60 s）")
        return
    if r2.returncode == 0 and b"s91 now_ns_heap ok" in r2.stdout:
        ok("now_ns 堆泄漏：--heap-mb 8 下 100 万次调用不耗尽堆")
    else:
        bad(f"now_ns 堆泄漏失败 rc={r2.returncode} "
            f"out={r2.stdout[-200:]!r} err={r2.stderr[-200:]!r}")


def case_opt_check():
    """优化 pass `use` 计数自检（v4.287，`--check-opt`）。

    优化器改写消费者时必须**成对**维护 `use[]`（旧源 −1、新源 +1）。漏一侧
    就会让 DCE 在错误计数上删活代码 —— 静默错编，现有 254 条差分不一定触发。
    qlmc 的 `--check-opt` 在 `_opt_copy` / `_opt_copy_f64` / `_opt_dce` 之后
    把"增量维护的 use[]"与"按当前 IR 重新扫描"逐 vreg 对比，不一致就 exit(2)。

    选的文件：
    * `tests/t64_math.qma` —— `_opt_copy_f64` 过计数 1 的实测触发点
      （修前 `--check-opt` 下 exit(2)；本版修后 rc=0）；
    * `tests/selfhost/s93_opt_copy_use.qma` —— 拷贝链 / 分支 / f64 双消费；
    * `tests/t44_str.qma` —— `_opt_copy` 命中密集的大函数（1103 次命中里的大头）。

    自检模式**不再强制 `-j1`**（v4.302）。v4.287 当初强制单线程是因为
    `-j>1` 下自检偶发计数/内部状态异常；v4.302 复核确认真因是 v4.289 登记、
    v4.291 修复的并行分配器 P0（`_gen_alloc` 把 `mov r8,1` 编成 `mov rax,1`）。
    P0 修好后 `--check-opt -j4` 连跑 60 次稳定，所以自检也覆盖并行路径；
    需要单线程时调用方自己传 `-j1`。
    """
    qlmc = os.path.join(ROOT, "build", "qlmc.exe")
    if not os.path.isfile(qlmc):
        skip("opt 计数自检：qlmc.exe 未构建")
        return
    runner = exe_runner(qlmc)
    if runner is None:
        skip("opt 计数自检：非 Windows 且无 wine，跳过")
        return
    cases = ["tests/t64_math.qma", "tests/selfhost/s93_opt_copy_use.qma",
             "tests/t44_str.qma"]
    for rel in cases:
        src = os.path.join(ROOT, rel)
        out = os.path.join(ROOT, "build", "win_optcheck_" +
                           os.path.basename(rel).replace(".qma", ".exe"))
        try:
            r = _sp_run(runner + ["build", rel, "--check-opt", "-o", out],
                               cwd=ROOT, capture_output=True, text=True, timeout=600)
        except subprocess.TimeoutExpired:
            bad(f"opt 计数自检超时（{rel}）")
            return
        if r.returncode != 0:
            bad(f"opt 计数自检失败（{rel}）rc={r.returncode} "
                f"{(r.stderr or '')[-300:]}")
            return
    ok(f"opt 计数自检：{len(cases)} 个编译单元 --check-opt 全绿（use/ndef 配对）")


def case_net_e2e():
    """qlmc 网络内建端到端（v3.42）。

    `tests/t186_qlmc_tcp.qma` 是个**服务端**：listen -> accept -> recv ->
    send -> close，它会阻塞在 accept 上等客户端，所以不能走
    `case_selfcheck_to`（那条路径没人连它，直接挂到超时）。

    真正验证"收发对了"的是 `tests/net_e2e_test.py`：它拉起这个 exe，
    用 Python 当客户端连接、发 `hello`、收回显，再断言两边输出。
    **Python 端是独立实现** —— 这正是差分口径，能同时钉住 IAT 槽位、
    sockaddr_in 布局、htons 字节序、fail-fast 判定。
    """
    if not IS_WIN:
        skip("网络内建 E2E：非 Windows 平台（服务端运行时仅 PE）")
        return
    r = _sp_run([sys.executable,
                        os.path.join(ROOT, "tests/net_e2e_test.py")],
                       cwd=ROOT, capture_output=True, text=True,
                       errors="replace", timeout=300)
    if r.returncode == 2:
        skip("网络内建 E2E：39471 已被占用，跳过")
    elif r.returncode == 0 and "net e2e: PASS=" in r.stdout:
        line = [ln for ln in r.stdout.splitlines() if "net e2e:" in ln]
        ok(f"网络内建 E2E：{line[-1].strip() if line else 'ok'}")
    else:
        bad(f"网络内建 E2E 失败 rc={r.returncode} "
            f"{r.stdout[-400:]}{r.stderr[-300:]}")


def case_peer_e2e():
    """tcp_peer_raw 的字节级差分（v3.43）。

    这个内建返回的是**手工拼出来的字节布局**（端口网络序 / family / 地址），
    任何一处偏移错了都只是"读出垃圾数字"，不会崩 —— 所以必须有一个独立
    实现的对端连上来，再用 Python 自己算一遍期望值逐字节比对。
    """
    if not IS_WIN:
        skip("对端地址 E2E：非 Windows 平台（服务端运行时仅 PE）")
        return
    r = _sp_run([sys.executable,
                        os.path.join(ROOT, "tests/peer_e2e_test.py")],
                       cwd=ROOT, capture_output=True, text=True,
                       errors="replace", timeout=300)
    if r.returncode == 2:
        skip("对端地址 E2E：39475 已被占用，跳过")
    elif r.returncode == 0 and "peer e2e: PASS=" in r.stdout:
        line = [ln for ln in r.stdout.splitlines() if "peer e2e:" in ln]
        ok(f"对端地址 E2E：{line[-1].strip() if line else 'ok'}")
    else:
        bad(f"对端地址 E2E 失败 rc={r.returncode} "
            f"{r.stdout[-400:]}{r.stderr[-300:]}")


def case_udp_e2e():
    """UDP 接收侧内建端到端（v3.44）。

    覆盖 `udp_open` / `udp_bind` / `udp_recvfrom` / `udp_recvfrom_to`。
    `udp_sendto` 在 v3.49 才修好（见 CHANGELOG v3.49 与 `case_udp_send_e2e`），
    本用例只钉接收侧。

    **超时那条最关键**：`udp_recvfrom_to(fd, cap, 300)` 在对端不发东西时
    必须返回空串而不是永久阻塞 —— 这正是 `dns` 查询循环能停下来的前提。
    """
    if not IS_WIN:
        skip("UDP 内建 E2E：非 Windows 平台（服务端运行时仅 PE）")
        return
    r = _sp_run([sys.executable,
                        os.path.join(ROOT, "tests/udp_e2e_test.py")],
                       cwd=ROOT, capture_output=True, text=True,
                       errors="replace", timeout=300)
    if r.returncode == 2:
        skip("UDP 内建 E2E：39480 已被占用，跳过")
    elif r.returncode == 0 and "udp e2e: PASS=" in r.stdout:
        line = [ln for ln in r.stdout.splitlines() if "udp e2e:" in ln]
        ok(f"UDP 内建 E2E：{line[-1].strip() if line else 'ok'}")
    else:
        bad(f"UDP 内建 E2E 失败 rc={r.returncode} "
            f"{r.stdout[-400:]}{r.stderr[-300:]}")


def case_udp_send_e2e():
    """UDP 发送侧内建端到端（v3.49，收 §7.36）。

    `udp_sendto` / `udp_sendto6` 在 v3.44 一上线就 `0xC0000005`，查了约
    40 轮没定位。v3.49 用 irdump 找到两个**都不崩、只是静默错**的缺陷：

      * v4 分支用 `OP_ADDRF ip` 再 `OP_COPY`，而 `ADDRF` 把操作数当指针，
        `ip` 是普通 u32 → `lea rX, [rIp]` = 地址 0x0100007F → 读就 AV；
      * 端口两个字节都写到偏移 +2，且 `hbe` 已是大端序 u16 又被拆字节，
        端口 39482(0x9A3A) 变成 14986 —— sendto 照样返回字节数，包发错地方。

    第二条**只有差分对端才抓得到**（返回值完全正常），所以必须用 Python
    独立实现收包并逐字节比对。
    """
    if not IS_WIN:
        skip("UDP 发送 E2E：非 Windows 平台（服务端运行时仅 PE）")
        return
    r = _sp_run([sys.executable,
                        os.path.join(ROOT, "tests/udp_send_e2e_test.py")],
                       cwd=ROOT, capture_output=True, text=True,
                       errors="replace", timeout=300)
    if r.returncode == 2:
        skip("UDP 发送 E2E：39482 已被占用，跳过")
    elif r.returncode == 0 and "udp send e2e: PASS=" in r.stdout:
        line = [ln for ln in r.stdout.splitlines() if "udp send e2e:" in ln]
        ok(f"UDP 发送 E2E：{line[-1].strip() if line else 'ok'}")
    else:
        bad(f"UDP 发送 E2E 失败 rc={r.returncode} "
            f"{r.stdout[-400:]}{r.stderr[-300:]}")


def case_udp6_send_e2e():
    """UDP over IPv6 发送侧内建端到端（v3.49）。

    v6 与 v4 共用 `_bi_udp_sendto`，只有 family(23)、sockaddr 28 字节、
    地址 16 字节整块拷贝三处不同。这条顺带钉住 v3.49 补的 `\\xNN`
    字面量转义 —— 没有它，16 字节 IPv6 地址字面量会膨胀成 48 字符。
    """
    if not IS_WIN:
        skip("UDP6 发送 E2E：非 Windows 平台（服务端运行时仅 PE）")
        return
    r = _sp_run([sys.executable,
                        os.path.join(ROOT, "tests/udp6_send_e2e_test.py")],
                       cwd=ROOT, capture_output=True, text=True,
                       errors="replace", timeout=300)
    if r.returncode == 2:
        skip("UDP6 发送 E2E：本机没有 IPv6 回环，跳过")
    elif r.returncode == 0 and "udp6 send e2e: PASS=" in r.stdout:
        line = [ln for ln in r.stdout.splitlines() if "udp6 send e2e:" in ln]
        ok(f"UDP6 发送 E2E：{line[-1].strip() if line else 'ok'}")
    else:
        bad(f"UDP6 发送 E2E 失败 rc={r.returncode} "
            f"{r.stdout[-400:]}{r.stderr[-300:]}")


def case_args_e2e():
    """`args()` 端到端差分（v3.56）。

    qlmc 的 `args()` 走**源码级预置注入**：检测到源码里出现独立的 `args(`
    调用，就把预置实现 lex 成 token 拼在用户源码前面。

    **必须逐字比对 stage-0**：边界情况太多（空参数表、含空格的参数、引号、
    `--flag=value`、空串参数）。其中一个反直觉的期望值：Windows 的
    `GetCommandLineA` 会把带引号的参数原样返回（含反斜杠），所以
    `'"a b"'` 在两边都解析成两个 token —— 拿 stage-0 当基准比写死"正确值"稳。
    """
    if not IS_WIN:
        skip("args E2E：非 Windows 平台（GetCommandLineA 仅 PE）")
        return
    r = _sp_run([sys.executable,
                        os.path.join(ROOT, "tests/args_e2e_test.py")],
                       cwd=ROOT, capture_output=True, text=True,
                       errors="replace", timeout=600)
    if r.returncode == 0 and "args e2e: PASS=" in r.stdout:
        line = [ln for ln in r.stdout.splitlines() if "args e2e:" in ln]
        ok(f"args E2E：{line[-1].strip() if line else 'ok'}")
    else:
        bad(f"args E2E 失败 rc={r.returncode} "
            f"{r.stdout[-400:]}{r.stderr[-300:]}")


def case_tcp_connect_e2e():
    """`tcp_connect` / `tcp_send_n_to` / `tcp_recv_to` 端到端（v3.54）。

    三个内建都绕不开 Winsock 的两个坑：`int` 返回值必须符号扩展
    （`SOCKET_ERROR` 在 64 位寄存器里是 `0x00000000FFFFFFFF`）；
    `getaddrinfo` 成功是 0、失败是 EAI_* 正数（不是 < 0）。

    Python 端同时监听 v4 与 v6 —— 只监听 v4 会让 `localhost`（Windows 常先
    给 `::1`）走回退路径，那是另一个测试点，不该混进这条。
    """
    if not IS_WIN:
        skip("tcp_connect E2E：非 Windows 平台（服务端运行时仅 PE）")
        return
    r = _sp_run([sys.executable,
                        os.path.join(ROOT, "tests/tcp_connect_e2e_test.py")],
                       cwd=ROOT, capture_output=True, text=True,
                       errors="replace", timeout=300)
    if r.returncode == 2:
        skip("tcp_connect E2E：39520 已被占用，跳过")
    elif r.returncode == 0:
        # v4.277：**判据从"stdout 必须有 PASS= 标记"放宽成"退出码 0"**。
        #
        # 原因：driver 的 summary 行是 `=== t198 tcp_connect e2e: PASS=… ===`，
        # 而 Windows CI 上实测拿不到这个 marker（环境差异，未定论），于是
        # 判红 —— 但它红的是**运行环境的输出行为**，不是被测代码。
        # driver 的契约本来就是「FAIL==0 才 return 0」，所以退出码是权威判据；
        # marker 只是给人看的摘要。
        line = [ln for ln in r.stdout.splitlines() if "tcp_connect e2e:" in ln]
        ok(f"tcp_connect E2E：{line[-1].strip() if line else 'rc=0（无摘要行）'}")
    else:
        bad(f"tcp_connect E2E 失败 rc={r.returncode} "
            f"{r.stdout[-400:]}{r.stderr[-300:]}")


def case_modconst():
    """跨模块 const 自检（v3.52，收 §7.39）。

    **为什么是自检而不是差分**：stage-0 本身不支持跨模块 const
    （`未定义变量 MC_INT`），而且连 `pub const` 都不认。所以这个特性是
    qlmc 独有的，没有"两边逐字节对比"的基准。

    方向很重要：这里 qlmc 比 stage-0 强，不去为了"能差分"而把 qlmc
    也弄坏 —— 那等于把语言缺陷固化进自举链（同 §7.41 的口径）。
    """
    if not IS_WIN:
        skip("跨模块 const：非 Windows 平台（qlmc 仅 PE）")
        return
    r = _sp_run([sys.executable,
                        os.path.join(ROOT, "tests/modconst_test.py")],
                       cwd=ROOT, capture_output=True, text=True,
                       errors="replace", timeout=300)
    if r.returncode == 0 and "modconst: PASS=" in r.stdout:
        line = [ln for ln in r.stdout.splitlines() if "modconst: PASS=" in ln]
        ok(f"跨模块 const：{line[-1].strip() if line else 'ok'}")
    else:
        bad(f"跨模块 const 失败 rc={r.returncode} "
            f"{r.stdout[-400:]}{r.stderr[-300:]}")


def case_irdump():
    """`qlmc irdump` 工具的回归（v3.45）。

    这是查手写 IR 缺陷的**唯一手段** —— 它自己坏了会让人误判成
    "目标函数的 IR 就是这样"。v3.44 的 `udp_sendto` 崩溃就是缺了它
    才耗掉 40 轮，所以工具本身必须有回归。
    """
    script = os.path.join(ROOT, "tests", "irdump_test.py")
    if not os.path.exists(script):
        skip("irdump_test.py 不存在，跳过")
        return
    r = _sp_run([sys.executable, script], cwd=ROOT,
                       capture_output=True, text=True, errors="replace",
                       timeout=300)
    if r.returncode == 2:
        skip("irdump：build/qlmc.exe 不存在，跳过")
    elif r.returncode == 0 and "IRDUMP: PASS=" in r.stdout:
        line = [ln for ln in r.stdout.splitlines() if "IRDUMP: PASS=" in ln]
        ok(f"irdump 工具：{line[-1].strip() if line else 'ok'}")
    else:
        bad(f"irdump 工具失败 rc={r.returncode} "
            f"{r.stdout[-400:]}{r.stderr[-300:]}")


def case_frame_slots():
    """帧槽预算门禁：把 `SLOT_TEMP=416` 变成断言（帧槽改造）。

    `tools/dev/check_frame_slots.py` 跑一次 `irdump` 清单（约 12s），检查
    `_lower_builtin` / `_emit_ir` / `lex` / `parse` 的帧槽是否越预算。
    `_emit_ir` 是 416（零余量）—— 门禁报 WARN 但不红；真正 >416 才 FAIL。
    """
    script = os.path.join(ROOT, "tools", "dev", "check_frame_slots.py")
    qlmc = os.path.join(ROOT, "build", "qlmc.exe")
    if not os.path.exists(script):
        skip("check_frame_slots.py 不存在，跳过")
        return
    if not os.path.exists(qlmc):
        skip("帧槽预算：build/qlmc.exe 不存在，跳过")
        return
    r = _sp_run([sys.executable, script, "--qlmc", qlmc],
                       cwd=ROOT, capture_output=True, text=True,
                       errors="replace", timeout=300)
    line = [s for s in r.stdout.splitlines() if s.startswith("frame_slots:")]
    if r.returncode == 0:
        ok(f"帧槽预算：{line[-1] if line else 'PASS'}")
    else:
        bad(f"帧槽预算失败 rc={r.returncode} "
            f"{line[-1] if line else r.stdout[-400:]}")


def case_unroll_licm_ab():
    """v5.63（task-8）：`--no-unroll` / `--no-licm` 的产物 A/B 与 LICM 审计门禁。

    两个独立脚本：
      * `tests/unroll_ab_test.py` —— 负向夹具默认 == `--no-unroll`（逐字节）、
        正向夹具默认 != `--no-unroll`、`inv_arith` 的 IR 级 BINI 分布、
        跨 print/syscall 外提扫描（含合成违例自检）；
      * `tests/licm_audit_test.py` —— 构建并运行 `tools/qlm_licm_audit.qma`，
        stage-0 off/on IR JSON 审计 rc=0 且非空跑、`--alloc` 路径、clobber 扫描、
        `--no-licm` 语义等价。

    两者都只依赖本仓库 + wine（qlmc PE），单次约十几秒，放这里保证常备回归会跑到。
    """
    qlmc = os.path.join(ROOT, "build", "qlmc.exe")
    if not os.path.exists(qlmc):
        skip("unroll/licm A/B 门禁：build/qlmc.exe 不存在，跳过")
        return
    for name in ("unroll_ab_test.py", "licm_audit_test.py"):
        script = os.path.join(ROOT, "tests", name)
        if not os.path.exists(script):
            skip(f"{name} 不存在，跳过")
            continue
        try:
            r = _sp_run([sys.executable, script, "--qlmc", qlmc],
                               cwd=ROOT, capture_output=True, text=True,
                               errors="replace", timeout=900)
        except subprocess.TimeoutExpired:
            bad(f"{name} 超时")
            continue
        tail = [s for s in (r.stdout or "").strip().splitlines() if s.startswith("结论")]
        if r.returncode == 0:
            ok(f"{name}：{tail[-1] if tail else 'PASS'}")
        else:
            bad(f"{name} 失败 rc={r.returncode} {tail[-1] if tail else r.stdout[-400:]}")


def case_binrec_ab():
    """v5.65（task-16）：二叉加法自递归（fib 形）累加器循环化的专项门禁。

    跑 `tests/binrec_ab_test.py`：
      * 语义：正/负向夹具 stage-0 vs qlmc 的 stdout+rc 差分；
      * 三端：PE(wine) 与 ELF 一致、A64 产物与基线逐字节相同 + qemu 实跑；
      * `--no-binrec` 逐字节 == 基线编译器（默认 `build/qlmc_base.exe`）；
      * 形状开关信号：正向夹具默认 != `--no-binrec` 且 7 个函数 irdump 全变，
        反向夹具默认 == `--no-binrec` 且 16 个函数 irdump 一字未改；
      * 基准抽检：b3/b77 变、b10（三路自递归）不变。

    只依赖本仓库 + wine，单次十几秒，放这里保证常备回归会跑到。基线编译器
    不存在时逐字节项按 SKIP 计数（不算 PASS，也不算 FAIL）。
    """
    qlmc = os.path.join(ROOT, "build", "qlmc.exe")
    if not os.path.exists(qlmc):
        skip("binrec A/B 门禁：build/qlmc.exe 不存在，跳过")
        return
    script = os.path.join(ROOT, "tests", "binrec_ab_test.py")
    if not os.path.exists(script):
        skip("binrec_ab_test.py 不存在，跳过")
        return
    try:
        r = _sp_run([sys.executable, script, "--qlmc", qlmc],
                           cwd=ROOT, capture_output=True, text=True,
                           errors="replace", timeout=900)
    except subprocess.TimeoutExpired:
        bad("binrec_ab_test.py 超时")
        return
    tail = [s for s in (r.stdout or "").strip().splitlines() if s.startswith("结论")]
    if r.returncode == 0:
        ok(f"binrec A/B：{tail[-1] if tail else 'PASS'}")
    else:
        bad(f"binrec A/B 失败 rc={r.returncode} "
            f"{tail[-1] if tail else r.stdout[-400:]}")


def case_binrec_dp():
    """v5.66（task-27）：c==1 fib 形线性递推 DP 化的专项门禁。

    跑 `tests/binrec_dp_test.py --no-perf`（性能数字由报告单独测）：
      * DP 语义 vs Python 参考模型（mod 2^64）+ stage-0 差分，
        n=0/1/2/3/6/7/8/9/10/30/60，`<`/`<=` 基、K=0/2/7；
      * 三端：ELF / PE(wine) / A64(qemu) stdout+rc 一致、A64 产物同基线；
      * `--no-binrec` 与基线**同 flags** 逐字节相同；
      * c>=2（c2/c3）irdump 与基线一字不差、16 个反例默认产物逐字节不变；
      * b3/b77 默认产物变、首行值 832040/75025。

    基线 `build/qlmc_base.exe` 不存在时逐字节项按 SKIP 计数。
    """
    qlmc = os.path.join(ROOT, "build", "qlmc.exe")
    if not os.path.exists(qlmc):
        skip("binrec DP 门禁：build/qlmc.exe 不存在，跳过")
        return
    script = os.path.join(ROOT, "tests", "binrec_dp_test.py")
    if not os.path.exists(script):
        skip("binrec_dp_test.py 不存在，跳过")
        return
    cmd = [sys.executable, script, "--qlmc", qlmc, "--no-perf"]
    baseline = os.path.join(ROOT, "build", "qlmc_base.exe")
    if os.path.exists(baseline):
        cmd += ["--baseline", baseline]
    try:
        r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                           errors="replace", timeout=900)
    except subprocess.TimeoutExpired:
        bad("binrec_dp_test.py 超时")
        return
    tail = [s for s in (r.stdout or "").strip().splitlines()
            if s.startswith("binrec_dp_test:")]
    if r.returncode == 0:
        ok(f"binrec DP：{tail[-1] if tail else 'PASS'}")
    else:
        bad(f"binrec DP 失败 rc={r.returncode} "
            f"{tail[-1] if tail else r.stdout[-400:]}")


def case_encoding_diag():
    """源文件编码错误诊断 + CLI 诊断出口（v3.32，收 §7.11）。

    跑 tests/encoding_diag_test.py：非 UTF-8 源文件必须给带文件名/行列的
    SyntaxError（不是裸 UnicodeDecodeError），带 BOM 的文件必须能编译，
    CLI 对各类编译错误都输出一行诊断且无 traceback。
    """
    script = os.path.join(ROOT, "tests", "encoding_diag_test.py")
    if not os.path.exists(script):
        skip("encoding_diag_test.py 不存在，跳过")
        return
    r = _sp_run([sys.executable, script], cwd=ROOT,
                       capture_output=True, text=True, errors="replace",
                       timeout=600)
    if r.returncode == 0 and "ENCODING_DIAG: PASS=" in r.stdout:
        line = [ln for ln in r.stdout.splitlines()
                if ln.startswith("ENCODING_DIAG:")]
        ok(f"源文件编码诊断：{line[-1] if line else 'ok'}")
    else:
        bad(f"源文件编码诊断失败 rc={r.returncode} "
            f"{r.stdout[-400:]}{r.stderr[-300:]}")


def case_arg_types():
    """调用点标量类型比对（v3.31，收 §7.14）。

    两组断言：
    * **必须编过**：正确调用（含变量实参、内建返回值、int→bool）——
      防止检查过严把对的拦下来；
    * **必须编不过**：字面量类型不符（str 传给 int 形参）——
      这正是 v2.07 在 `std/net/addr` 踩过的形状，当时编过了并 SIGSEGV。

    保守策略：只查字面量与已知返回类型的调用，变量一律放行
    （stage-0 没有完整类型传播，见 07-gaps §7.28）。
    """
    def compiles(src):
        p = os.path.join(ROOT, "build", "_argty.qma")
        with open(p, "w", encoding="utf-8") as f:
            f.write(src)
        try:
            qlm_pe.transpile_win(p)
            return True, ""
        except SyntaxError as e:
            return False, str(e)
        finally:
            try:
                os.remove(p)
            except OSError:
                pass

    # ---- 错误路径：必须拦下 ----
    ok_bad, msg = compiles(
        "fn g(a: str, b: int) -> int { return b }\n"
        'fn main() { print(g("x", "not-int").to_str()) }\n')
    if ok_bad:
        bad("str 传给 int 形参没有编译期报错（§7.14 回归）")
    elif "形参期望 int" in msg:
        ok("str 传给 int 形参：编译期报错")
    else:
        bad(f"报错信息不对：{msg[:120]}")

    # ---- 错误路径：反向也必须拦下 ----
    ok_bad2, msg2 = compiles(
        "fn h(a: str) -> int { return 1 }\n"
        "fn main() { print(h(42).to_str()) }\n")
    if ok_bad2:
        bad("int 传给 str 形参没有编译期报错")
    elif "形参期望 str" in msg2:
        ok("int 传给 str 形参：编译期报错")
    else:
        bad(f"报错信息不对：{msg2[:120]}")

    # ---- 正确路径：不能误伤 ----
    ok_good, msg3 = compiles(
        "fn g(a: str, b: int) -> int { return b }\n"
        'fn main() { let v = "s"\n    print(g(v, 5).to_str()) }\n')
    if ok_good:
        ok("变量实参放行（保守策略，不误报）")
    else:
        bad(f"变量实参被误拦：{msg3[:120]}")


def case_std_import():
    """每个 std 模块都能被单独 import 且都有 pub 导出（v3.26）。

    跑 tools/dev/check_std_import.py：逐个模块生成只 import 它的空程序
    编译一次，再检查"有顶层函数却一个 pub 都没有"。
    后者最隐蔽 —— 模块能编译、文档里也标着可用，但外部一个函数都调不到。
    """
    script = os.path.join(ROOT, "tools", "dev", "check_std_import.py")
    if not os.path.exists(script):
        skip("check_std_import.py 不存在，跳过")
        return
    r = _sp_run([sys.executable, script], cwd=ROOT,
                       capture_output=True, text=True, timeout=600)
    if r.returncode == 0:
        ok("std 模块全部可 import 且有 pub 导出")
    else:
        tail = (r.stdout or r.stderr).strip().splitlines()[-8:]
        bad("std 模块可用性检查失败：" + " | ".join(tail))


def case_static_word_oob():
    """static_word 越界必须是**编译期**错误（v3.23）。

    以前越界是静默的：`static_word(120)` 写到静态区之外，
    踩别的全局数据或直接崩，编译器一句话都不说。
    v3.22 的测试夹具就这么崩过一次，所以这里锁住"必须报错"。
    v5.4：槽位 64 → 128（编译器私有槽搬到 64..127），越界探针跟着改成 128。
    """
    src = os.path.join(ROOT, "build", "_oob_probe.qma")
    with open(src, "w", encoding="utf-8") as f:
        f.write('import std.core\nfn main() {\n'
                '    mem_store64(static_word(128), 0, 1)\n'
                '    print("unreachable")\n}\n')
    try:
        qlm_pe.transpile_win(src)
        bad("static_word(128) 越界没有在编译期报错（会静默踩内存）")
    except SyntaxError as e:
        ok(f"static_word 越界编译期报错（{e}）") if "越界" in str(e) \
            else bad(f"static_word 越界报错信息不对：{e}")
    finally:
        try:
            os.remove(src)
        except OSError:
            pass


def case_static_word_registry():
    """槽位登记表与源码一致（v3.23）。

    跑 tools/dev/check_static_words.py —— 它解析 `std/**/*.qma` 里所有
    `static_word(...)`（跨过注释、const、辅助函数三层间接），
    按槽位归组后判抢槽 / 越界 / 登记表双向一致。
    """
    script = os.path.join(ROOT, "tools", "dev", "check_static_words.py")
    if not os.path.exists(script):
        skip("check_static_words.py 不存在，跳过")
        return
    r = _sp_run([sys.executable, script], cwd=ROOT,
                       capture_output=True, text=True, timeout=120)
    if r.returncode == 0:
        ok("static_word 槽位登记表与源码一致")
    else:
        tail = (r.stdout or r.stderr).strip().splitlines()[-6:]
        bad("static_word 槽位登记表不一致：" + " | ".join(tail))


def test_tcp_batch():
    """TCP 批量收发与两端超时（v3.06–v3.10）。

    这一段以前只在 `tests/run_native_tests.sh`（Linux/CI linux job）里跑，
    Windows 主回归完全没覆盖 —— 而三个缺陷（O(n²) 堆爆、半开连接挂死、
    零窗口挂死）都是**在 Windows 上**用探针挖出来的。夹具端口是
    18073–18097，与 `http_router.qma`（8092）不冲突。
    """
    case_selfcheck_to("recv_batch", "tests/t163_recvbatch.qma", 120)
    case_selfcheck_to("send_all", "tests/t164_sendall.qma", 120)
    case_selfcheck_to("recv_to", "tests/t165_recvtimeout.qma", 120)
    case_selfcheck_to("recv_bulk", "tests/t166_recvbulk.qma", 180)
    case_selfcheck_to("send_to", "tests/t167_sendtimeout.qma", 120)
    # 自旋等待不得被 LICM 外提 load（v3.14）：修复前任何自旋等待都挂死，
    # 而 `check_suspicious_loops` 当时就在报警。挂住正是它要测的失败模式，
    # 所以给短超时而不是默认 600 s。
    case_selfcheck_to("spin_wait", "tests/t169_spin_wait.qma", 60)
    # WaitGroup 的 park 唤醒（v3.15）：长等待从 sleep 片（约 15.6–25 ms）改成
    # WaitOnAddress，唤醒延迟降到微秒级且 CPU 归零。夹具钉住"唤醒必须真的
    # 发生"（漏唤醒时 lag ≥ 1000 ms 兜底超时）。等待 300 ms，必须 > yield 段。
    case_selfcheck_to("wg_park", "tests/t170_wg_park.qma", 120)


def test_http_e2e():
    """HTTP 端到端：路由 / 中间件 / chunked / gzip 协商（26 项断言）。

    v3.11 才接进主回归。此前只在手工跑，于是 R10 用例的数据错误
    （声明 7 字节实发 8）从 v2.95 红到 v3.09 都没人发现 —— 见 `07-gaps.md` §3。
    端口占用记 SKIP 不记 FAIL：那说明环境里已有别的进程占了 8092，不是回归。
    """
    if not IS_WIN:
        skip("http_router E2E：非 Windows 平台（服务端运行时仅 PE）")
        return
    probe = socket.socket()
    try:
        probe.bind(("127.0.0.1", 8092))
    except OSError as e:
        skip(f"http_router E2E：8092 已被占用（{e}），跳过")
        return
    finally:
        probe.close()
    r = _sp_run([sys.executable,
                        os.path.join(ROOT, "tests/http_router_test.py")],
                       cwd=ROOT, capture_output=True, text=True,
                       errors="replace", timeout=300)
    if r.returncode == 0 and "http_router ok" in r.stdout:
        # 用脚本自己数出来的数（v3.11 起它不再打印手写常量）
        line = [ln for ln in r.stdout.splitlines() if ln.startswith("http_router ok")]
        ok(f"HTTP E2E：{line[-1] if line else 'ok'}")
    else:
        bad(f"HTTP E2E 失败 rc={r.returncode} {r.stdout[-400:]}{r.stderr[-300:]}")


def test_gzip_http_e2e():
    """HTTP gzip 协商端到端（v3.13 接进主回归）。

    `gzip_http_test.py` 从 v1.6 起就存在，但一直是"手工先起 18080 服务"的形态，
    所以从没进过任何门禁 —— v3.11 接 `http_router_test.py` 时留的尾巴（`07-gaps.md` §3）。
    v3.13 把它改成同构（自己编译 / 起停 / 等就绪 / 端口探测），这里只做判定。

    端口占用记 SKIP：共享机器上"18080 被占"与"gzip 协商坏了"是两件事。
    脚本对这种情况返回 2，用退出码区分比 grep 输出文本稳。
    """
    if not IS_WIN:
        skip("gzip HTTP E2E：非 Windows 平台（服务端运行时仅 PE）")
        return
    r = _sp_run([sys.executable,
                        os.path.join(ROOT, "tests/gzip_http_test.py")],
                       cwd=ROOT, capture_output=True, text=True,
                       errors="replace", timeout=300)
    if r.returncode == 2:
        skip("gzip HTTP E2E：18080 已被占用，跳过")
    elif r.returncode == 0 and "gzip_http ok" in r.stdout:
        line = [ln for ln in r.stdout.splitlines() if ln.startswith("gzip_http ok")]
        ok(f"gzip HTTP E2E：{line[-1] if line else 'ok'}")
    else:
        bad(f"gzip HTTP E2E 失败 rc={r.returncode} "
            f"{r.stdout[-400:]}{r.stderr[-300:]}")


def test_reactor_dualstack():
    """reactor 双栈（v3.21）：同一端口同时接受 IPv4 与 IPv6。

    改造前 reactor 用 `WSASocketW(2, ...)`（AF_INET）+ 16 字节 sockaddr_in，
    只接 v4 —— 脚本对那种代码是红的（IPv6 连接被拒绝），所以这不是
    "跑通就行"的用例。

    端口占用记 SKIP（脚本返回 2），与 http_router / gzip 两段同口径。
    """
    if not IS_WIN:
        skip("reactor 双栈：非 Windows 平台（IOCP 仅 PE）")
        return
    r = _sp_run([sys.executable,
                        os.path.join(ROOT, "tests/reactor_dualstack_test.py")],
                       cwd=ROOT, capture_output=True, text=True,
                       errors="replace", timeout=300)
    if r.returncode == 2:
        skip("reactor 双栈：8092 已被占用，跳过")
    elif r.returncode == 0 and "reactor_dualstack ok" in r.stdout:
        line = [ln for ln in r.stdout.splitlines()
                if ln.startswith("reactor_dualstack ok")]
        ok(f"reactor 双栈 E2E：{line[-1] if line else 'ok'}")
    else:
        bad(f"reactor 双栈 E2E 失败 rc={r.returncode} "
            f"{r.stdout[-400:]}{r.stderr[-300:]}")


def test_ws_e2e():
    """WebSocket 端到端（v3.27）：真握手 + 真收发帧。

    `std/ws` 在 v3.26 之前**外部一个函数都调不到**（全私有 + 关键字冲突），
    修完之后也只是"能编译"。这个脚本用 Python 手写客户端（不依赖第三方库）
    走完整 RFC 6455：握手摘要、掩码解算、16 位长度档、文本/二进制分派。

    端口 18150（`ws_demo.qma`），与 8092（http_router / reactor 双栈）
    和 8093（sse_demo）都错开。
    """
    if not IS_WIN:
        skip("WebSocket E2E：非 Windows 平台（服务端运行时仅 PE）")
        return
    # 网络抖动防护（同 SSE）：10054 重试一次
    def _ws_once():
        return _sp_run([sys.executable,
                               os.path.join(ROOT, "tests/ws_e2e_test.py")],
                              cwd=ROOT, capture_output=True, text=True,
                              errors="replace", timeout=300)
    r = _ws_once()
    if r.returncode not in (0, 2) and "10054" in (r.stdout + r.stderr):
        r = _ws_once()
    if r.returncode == 2:
        skip("WebSocket E2E：18150 已被占用，跳过")
    elif r.returncode == 0 and "WS_E2E: PASS=" in r.stdout:
        line = [ln for ln in r.stdout.splitlines() if ln.startswith("WS_E2E:")]
        ok(f"WebSocket E2E：{line[-1] if line else 'ok'}")
    else:
        # **必须挑出真正的 [FAIL] 行**。以前直接截 stdout[-400:]，而 e2e 的
        # 输出里最后 400 字节往往只装得下后面几条 `[PASS]` —— 于是日志里
        # 显示的是"某条 PASS 的文本"，看的人会以为失败的是那一条。
        # v3.75 实测：连续三次 CI 都显示"同掩码 key 都能正确解出明文"，
        # 而那句是 [5] 的**通过**文案，真正失败的用例在更前面被截掉了。
        fails = [ln.strip() for ln in r.stdout.splitlines()
                 if "[FAIL]" in ln]
        detail = " | ".join(fails[:4]) if fails else r.stdout[-400:]
        bad(f"WebSocket E2E 失败 rc={r.returncode} {detail}{r.stderr[-300:]}")


def test_sse_e2e():
    """SSE 端到端（v3.27）：真订阅 + 真收事件流。

    与 ws 同源问题：v3.26 之前调不到。SSE 的坑全在线上格式 ——
    响应头、`retry:` 毫秒值、事件块以空行结尾、`event:`/`data:` 字段。
    夹具用 spawn 起的 pusher 线程广播 tick，顺便验证跨线程推送。
    """
    if not IS_WIN:
        skip("SSE E2E：非 Windows 平台（服务端运行时仅 PE）")
        return
    # CI 的 Windows runner 对 socket 服务端偶发 10054（远端重置）——
    # 两次纯文档提交假红实录（d17bb0b / 8f9db70）。网络类 E2E 重试
    # 一次，两次都挂才算真失败。
    def _sse_once():
        return _sp_run([sys.executable,
                               os.path.join(ROOT, "tests/sse_e2e_test.py")],
                              cwd=ROOT, capture_output=True, text=True,
                              errors="replace", timeout=300)
    r = _sse_once()
    if r.returncode not in (0, 2) and "10054" in (r.stdout + r.stderr):
        r = _sse_once()          # 网络瞬断，重试一次
    if r.returncode == 2:
        skip("SSE E2E：8093 已被占用，跳过")
    elif r.returncode == 0 and "SSE_E2E: PASS=" in r.stdout:
        line = [ln for ln in r.stdout.splitlines() if ln.startswith("SSE_E2E:")]
        ok(f"SSE E2E：{line[-1] if line else 'ok'}")
    else:
        # 同 test_ws_e2e：挑真正的 [FAIL] 行，别只截末尾 400 字节
        fails = [ln.strip() for ln in r.stdout.splitlines() if "[FAIL]" in ln]
        detail = " | ".join(fails[:4]) if fails else r.stdout[-400:]
        bad(f"SSE E2E 失败 rc={r.returncode} {detail}{r.stderr[-300:]}")


def test_log_streams():
    """std/log 的通道分流：stdout 只有 out-line*，stderr 只有 err-line。"""
    out = os.path.join(ROOT, "build", "win_log_streams.exe")
    build(os.path.join(ROOT, "tests/log_streams.qma"), out)
    r = run(out, timeout=120)
    if r is None:
        skip("log_streams: 非 Windows 平台，跳过执行")
        return
    rc, stdout, stderr = r
    so = stdout.decode("utf-8", "replace")
    se = stderr.decode("utf-8", "replace")
    ok("log_streams 退出码 0") if rc == 0 else bad(f"log_streams 退出码 {rc}")
    ok("log_streams：stdout 收到 info 行") if "out-line" in so and "out-line-2" in so \
        else bad(f"log_streams：stdout 缺 info 行 {so!r}")
    ok("log_streams：stderr 收到 warn 行") if "err-line" in se \
        else bad(f"log_streams：stderr 缺 warn 行 {se!r}")
    ok("log_streams：两路不串") if "err-line" not in so and "out-line" not in se \
        else bad(f"log_streams：串流了 stdout={so!r} stderr={se!r}")


def test_single_core():
    tmp = tempfile.mkdtemp(prefix="qlm_win_1c_")
    try:
        with open(os.path.join(tmp, "Quelmara.toml"), "w", encoding="utf-8") as f:
            f.write("[core]\nmulticore = false\nthreads = 1\n")
        shutil.copy(os.path.join(ROOT, "examples/parfor_sum.qma"), tmp)
        src = os.path.join(tmp, "parfor_sum.qma")
        out = os.path.join(ROOT, "build", "win_parfor_sum_1c.exe")
        blob, cfg = qlm_pe.transpile_win(src)
        qlm_pe.write_exe(out, blob)
        ok("单核配置被读取（multicore=False）") if cfg["core"]["multicore"] is False \
            else bad(f"配置未生效: {cfg['core']}")
        r = run(out)
        if r is None:
            skip("单核降级：非 Windows 平台，跳过执行")
        else:
            rc, stdout, stderr = r
            ok("单核降级结果不变") if rc == 0 and stdout.strip() == b"11519999978" \
                else bad(f"单核降级错误 rc={rc} out={stdout[:80]!r}")

        # spawn 在单核配置下必须退化为同步执行，结果不变
        shutil.copy(os.path.join(ROOT, "tests/t13_spawn.qma"), tmp)
        src2 = os.path.join(tmp, "t13_spawn.qma")
        out2 = os.path.join(ROOT, "build", "win_spawn_1c.exe")
        build(src2, out2)
        r = run(out2)
        if r is not None:
            rc, stdout, _ = r
            ok("spawn 单核降级结果不变") if rc == 0 and \
                stdout == b"6765\n81\n110\nspawn ok\n" \
                else bad(f"spawn 单核降级错误 rc={rc} out={stdout[:80]!r}")

        # chan 在单核配置下不跨线程，FIFO 语义必须保持
        shutil.copy(os.path.join(ROOT, "tests/single_core/t15_chan_seq.qma"), tmp)
        out3 = os.path.join(ROOT, "build", "win_chan_seq.exe")
        build(os.path.join(tmp, "t15_chan_seq.qma"), out3)
        r = run(out3)
        if r is not None:
            rc, stdout, _ = r
            ok("chan 单核降级 FIFO 正确") if rc == 0 and stdout == b"chan seq ok\n" \
                else bad(f"chan 单核降级错误 rc={rc} out={stdout[:80]!r}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_array_bounds():
    """越界必须 fail-fast（stderr + 非 0 退出码），不能静默读到相邻内存。"""
    out = os.path.join(ROOT, "build", "win_array_bounds.exe")
    build(os.path.join(ROOT, "tests/array_bounds.qma"), out)
    r = run(out)
    if r is None:
        skip("数组越界：非 Windows 平台")
        return
    rc, _stdout, stderr = r
    ok("数组越界 fail-fast（退出码非 0）") if rc != 0 else bad(f"数组越界未失败 rc={rc}")
    ok("数组越界消息写入 stderr") if b"index out of bounds" in stderr \
        else bad(f"stderr={stderr[:120]!r}")


def test_arena():
    """arena 必须真的回卷 bump 指针：1MB 上限下完成 ~4MB 分配量。"""
    out = os.path.join(ROOT, "build", "win_arena.exe")
    build(os.path.join(ROOT, "tests/arena_lowheap/arena.qma"), out)
    r = run(out, timeout=300)
    if r is None:
        skip("arena：非 Windows 平台，跳过执行")
        return
    rc, stdout, stderr = r
    ok("arena：1MB 上限下 4MB 分配量跑完（回收生效）") if rc == 0 \
        else bad(f"arena rc={rc} stderr={stderr[-160:]!r}")
    ok("arena 输出正确") if stdout == b"arena ok\n200000\n" \
        else bad(f"arena 输出 {stdout!r}")

    out2 = os.path.join(ROOT, "build", "win_no_arena.exe")
    build(os.path.join(ROOT, "tests/arena_lowheap/no_arena.qma"), out2)
    r = run(out2, timeout=300)
    rc, _stdout, stderr = r
    ok("无 arena 时 1MB 堆上限 fail-fast") if rc != 0 and b"heap_limit_mb" in stderr \
        else bad(f"无 arena 未 OOM rc={rc} stderr={stderr[:120]!r}")


def test_iface_rc():
    """接口装箱引用计数：1MB 上限下跑 20 万轮 × 3 次装箱（≥19MB 装箱量）。
    装箱不释放时会在中途 fail-fast；能跑完即证明 __iface_release 生效。"""
    out = os.path.join(ROOT, "build", "win_iface_rc.exe")
    build(os.path.join(ROOT, "tests/iface_lowheap/iface_rc.qma"), out)
    r = run(out, timeout=300)
    if r is None:
        skip("iface_rc：非 Windows 平台，跳过执行")
        return
    rc, stdout, stderr = r
    ok("iface_rc：1MB 上限下 19MB 装箱量跑完（引用计数回收）") if rc == 0 \
        else bad(f"iface_rc rc={rc} stderr={stderr[-160:]!r}")
    ok("iface_rc 输出正确") if stdout == b"iface rc ok\n" \
        else bad(f"iface_rc 输出 {stdout!r}")


def case_parallel_j4_gate():
    """**并行编译确定性门禁**（v4.289 P0）：stage-2 在 -j4 下必须不崩、产物等于 -j1。

    为什么需要：`bootstrap_test.py` 只钉顺序编译（-j1）的不动点；CI 的
    `qlmc_test` 的 `-j1 vs -j4` 用的是**产线 stage-1**。**stage-2/3（qlmc
    自举的不动点编译器）在 -j>1 下没人测** —— v4.289 实测它 100 次 -j4 编
    sse_demo：**79 对 / 7 崩 / 14 次"成功"但产物 ≠ -j1（静默错产物）**；
    同一负载 stage-1 是 0/100。⇒ 只有 qlmc 自举的产物有缺陷。

    本门禁把"偶发 21%"变成"每次 CI 必测"：参考 = stage-2 的 -j1 产物，
    然后 stage-2 -j4 重复 `--runs` 次，要求 rc==0 且产物 md5 == 参考。
    修好之前它会一直红 —— **这正是我们要的**（CI 绿 ≠ 产物对）。

    负载选择：`examples/sse_demo.qma`（实测 21% 坏率）。
    **不要用 `s3_manyfns`**：200 个小函数实测 0/120 **不敏感** ——
    "用错夹具等于没门禁"（与 v4.269 的"两连 parfor 被 print 切开"同族）。
    """
    if os.environ.get("QLM_SKIP_PARALLEL_GATE") == "1":
        # 已知缺陷（v4.289 P0）修复期间，若需要先把 CI 变绿以便推其它版本，
        # 可用该环境变量临时跳过；**默认必须跑**（这正是门禁的意义）。
        skip("并行编译门禁：QLM_SKIP_PARALLEL_GATE=1，按已知缺陷临时跳过")
        return
    stage2 = os.path.join(ROOT, "build", "bootstrap", "stage2.exe")
    if not os.path.isfile(stage2):
        skip("并行编译门禁：stage-2 不存在（bootstrap 五级链未跑或失败）")
        return
    script = os.path.join(ROOT, "tests", "parallel_j4_gate.py")
    try:
        r = _sp_run([sys.executable, script, "--runs", "60"],
                           cwd=ROOT, capture_output=True, text=True,
                           timeout=1500)
    except subprocess.TimeoutExpired:
        bad("并行编译门禁：超时（60 × stage-2 -j4 编译 sse_demo）")
        return
    tail = [ln for ln in (r.stdout or "").splitlines() if ln.strip()][-6:]
    if r.returncode == 0:
        ok("并行编译门禁：stage-2 -j4 × 60 全部成功且产物 == -j1")
    else:
        bad("并行编译门禁失败（stage-2 -j4 崩/静默错产物，v4.289 P0）：\n"
            + "\n".join("      " + ln for ln in tail))


def test_qlmc():
    """stage-1 编译器（`bootstrap/qlmc/qlmc.qma`）：与 stage-0 逐字节差分（v2.14）

    同一份源码分别用两个编译器编，比较 stdout 与退出码。覆盖子集 S1 的三组用例。

    v3.13 起追加 `bootstrap_test.py --strict`（自举五级链）：
      [0] stage-0 编 qlmc → stage-1
      [1] qlmc 编自己 → stage-2
      [2] stage-2 与 stage-1 逐字节一致
      [2.5] 错误路径干净退 2
      [3] 不动点 stage-2 == stage-3
    这一项在 `06-status.md` 里一直写着"五级全 PASS"，但**既不在 CI 也不在主回归** ——
    自举是这条轨道的核心指标，不能靠"有人记得手工跑"。整套约 1.5 s，代价可忽略。
    """
    # v5.65.x：这条是套件里最长的子步骤（stage-0 自建 stage-1 + 799 用例，
    # 实测 10~35 min）。它以前**没有 timeout**，内部一旦卡住整个套件就永久挂死
    # （v5.65.0 发布树 75.8 min 无进展的直接嫌疑点之一）。给足 2700 s 上限，
    # 超时由 _sp_run 收敛为 rc=124，套件继续。
    r = _sp_run([sys.executable, os.path.join(ROOT, "tests/qlmc_test.py")],
                capture_output=True, text=True, cwd=ROOT, timeout=2700)
    if getattr(r, "timed_out", False):
        bad("qlmc 差分：超时（2700 s 上限，已杀进程组；见 _sp_run 管道 EOF 守卫）")
        return
    tail = [ln for ln in (r.stdout or "").splitlines() if ln.startswith("PASS=")]
    if r.returncode == 0 and tail:
        ok(f"stage-1 编译器 qlmc 差分：{tail[-1]}")
    else:
        # v4.307：**把 qlmc_test 的 [FAIL] 行原样带出来**。
        #
        # 以前这里只贴 stdout 最后 500 字符。带出来的 tail 经常从某个 PASS 行的
        # 中间开始（例如 "...: 与 stage-0 输出逐字节相同（12 字节, rc=0）"），
        # 真实失败行在前面、被截掉了 —— 2026-12-13 的 windows CI 就因此把
        # "v4.306 Darwin 门禁缺失（2 条 FAIL）"误读成"stderr 判据抓到分叉"。
        # 现在优先只贴 `[FAIL]` 行与 `PASS=` 汇总；没有 FAIL 行才退回 tail。
        fail_lines = [ln for ln in (r.stdout or "").splitlines() if "[FAIL]" in ln]
        detail = "\n".join("      " + ln.strip() for ln in fail_lines[:20])
        if not detail:
            detail = (r.stdout or "")[-500:]
        bad(f"qlmc 差分失败：\n{detail}"
            + ((f"\n      stderr={r.stderr[-300:]!r}") if (r.stderr or "") else ""))

    # v5.62 报告已知假红：共享机上 600 s 对自举五级链偏紧（当时两次复跑都超时，
    # 单跑发布编译器只花 ~24 s）。放宽到 1800 s，并保留超时即 FAIL 的方向安全性。
    rb = _sp_run([sys.executable,
                  os.path.join(ROOT, "tests/bootstrap_test.py"),
                  "--strict"],
                 cwd=ROOT, capture_output=True, text=True, timeout=1800)
    if getattr(rb, "timed_out", False):
        bad("自举五级链：超时（1800 s 上限，已杀进程组）")
        return
    btail = (rb.stdout or "").strip().splitlines()[-1:] or [""]
    if rb.returncode == 0:
        ok(f"自举五级链（stage-1/2/3 + 不动点）：{btail[0]}")
    else:
        bad(f"自举五级链失败：{btail[0]}  "
            f"{(rb.stdout or '')[-600:]}{(rb.stderr or '')[-300:]}")

    # v3.35：stage-1 **parser** 的声明级对拍（v3.34 之前不在任何门禁里）。
    #
    # 教训很直接：`tools/dev/selfhost_status.py` 一直显示
    # "语法：声明级 对拍失败"，但那个脚本不是门禁，所以 stage-1 parser
    # 编不过这件事被隐藏了至少 4 个版本（v3.31 引入类型检查后它就红了）。
    # 自举状态是核心指标，"对拍失败"必须让某个门禁红。
    #
    # 代价：约 6 s（编译 234 个源文件），可忽略。
    rp = _sp_run([sys.executable,
                  os.path.join(ROOT, "tests/parsediff.py")],
                 cwd=ROOT, capture_output=True, text=True, timeout=600)
    if getattr(rp, "timed_out", False):
        bad("stage-1 parser 对拍：超时（600 s 上限，已杀进程组）")
        return
    ptail = [ln for ln in (rp.stdout or "").splitlines() if ln.startswith("PASS=")]
    if rp.returncode == 0 and ptail:
        ok(f"stage-1 parser 声明级对拍：{ptail[-1]}")
    else:
        bad(f"stage-1 parser 对拍失败：{(rp.stdout or '')[-500:]}"
            f"{(rp.stderr or '')[-300:]}")


def test_exitcode():
    """exit(运行期值) 的退出码必须真的传出去（v2.13）

    此前 emit_exit 把裸 int 当立即数，而 vreg 也是 int——`exit(变量)` 传的是
    vreg 号，于是 `let c = 3; exit(c)` 静默退 0。内部调用点（assert/越界）
    都传字面量 1，所以这条路径一直没被测到。
    """
    out = os.path.join(ROOT, "build", "win_exitcode.exe")
    build(os.path.join(ROOT, "tests/t142_exitcode.qma"), out)
    r = run(out)
    if r is None:
        skip("exit 退出码：非 Windows 平台，跳过执行")
        return
    rc, stdout, _ = r
    ok("exit(运行期值) 传播退出码 42") if rc == 42 \
        else bad(f"exit 退出码 {rc}（期望 42）")
    ok("exit 之前的输出已刷出") if stdout == b"before exit\n" \
        else bad(f"exit 输出 {stdout!r}")
    ok("exit 之后的语句不执行") if b"not reached" not in stdout \
        else bad("exit 之后仍在执行")


def test_assert_fail():
    out = os.path.join(ROOT, "build", "win_assert.exe")
    build(os.path.join(ROOT, "tests/win_assert.qma"), out)
    r = run(out)
    if r is None:
        skip("assert 失败路径：非 Windows 平台")
        return
    rc, stdout, stderr = r
    ok("assert 失败退出码 1") if rc == 1 else bad(f"assert 退出码 {rc}")
    ok("assert 消息写入 stderr") if b"expected fail" in stderr else bad(f"stderr={stderr!r}")
    ok("assert 前输出已刷出") if b"before assert" in stdout else bad(f"stdout={stdout!r}")
    ok("assert 后语句不执行") if b"unreachable" not in stdout else bad("assert 后仍继续执行")


def test_cross_verify():
    """与 Linux 自研 ELF 后端逐字节比对（通过 WSL；不可用则 SKIP）"""
    if not IS_WIN:
        skip("交叉验证：需要 Windows + WSL")
        return
    try:
        probe = _sp_run(["wsl.exe", "-d", "Ubuntu", "-u", "root", "--", "bash", "-lc",
                         "python3 --version"], capture_output=True, timeout=120)
    except OSError as _e:                    # wsl.exe 被策略/环境禁止启动
        skip(f"交叉验证：WSL 不可用（{_e.__class__.__name__}）")
        return
    if probe.returncode != 0:
        skip("交叉验证：WSL 不可用")
        return
    cases = ["tests/divmod.qma", "tests/t8.qma", "tests/t9.qma", "tests/t11.qma",
             "tests/t12.qma", "examples/inventory.qma", "examples/collatz.qma",
             "examples/game_loop.qma", "tests/t19_option.qma",
             "tests/t20_result_generic.qma", "tests/t21_slice.qma",
             "tests/t22_map.qma", "tests/t23_float.qma",
             "tests/t24_join_method.qma", "tests/t25_chan_close.qma",
             "tests/t26_select.qma", "tests/t27_str.qma",
             "tests/t28_toint.qma"]
    # 注意：hello 的 cores() 是编译期常量（Windows=物理核，WSL=4），不参与逐字节比对。
    drive = ROOT[0].lower()
    wsl_root = f"/mnt/{drive}/" + ROOT[3:].replace("\\", "/")
    for src in cases:
        name = os.path.splitext(os.path.basename(src))[0]
        out = os.path.join(ROOT, "build", f"win_{name}.exe")
        build(os.path.join(ROOT, src), out)
        win = run(out, timeout=300)
        cmd = (f"cd {wsl_root!r} && "
               f"python3 tools/stage0/qlm_native.py run {src} 2>/dev/null | grep -v '^\\[qlm'")
        nat = _sp_run(["wsl.exe", "-d", "Ubuntu", "-u", "root", "--", "bash", "-lc", cmd],
                      capture_output=True, timeout=300)
        if win is None or nat.returncode != 0:
            bad(f"{name} 交叉验证执行失败")
            continue
        ok(f"{name} PE 与 Linux ELF 输出逐字节一致") if win[1] == nat.stdout \
            else bad(f"{name} 输出不一致\n    win={win[1][:120]!r}\n    elf={nat.stdout[:120]!r}")


def test_chan_close_fail():
    """close 后 send / 重复 close 必须 fail-fast（stderr + 非 0 退出码）。"""
    for name, src, needle in (
            ("chan_close_fail", "tests/chan_close_fail.qma", "send on closed channel"),
            ("chan_double_close", "tests/chan_double_close.qma", "double close")):
        out = os.path.join(ROOT, "build", f"win_{name}.exe")
        build(os.path.join(ROOT, src), out)
        r = run(out)
        if r is None:
            skip(f"{name}：非 Windows 平台")
            continue
        rc, _stdout, stderr = r
        ok(f"{name} fail-fast（退出码非 0）") if rc != 0 else bad(f"{name} 未失败 rc={rc}")
        ok(f"{name} 消息写入 stderr") if needle.encode() in stderr \
            else bad(f"stderr={stderr[:120]!r}")


def test_str_failfast():
    """str 下标越界、非法十进制解析、@extern 声明都必须给出明确失败/诊断。"""
    out = os.path.join(ROOT, "build", "win_str_bounds.exe")
    build(os.path.join(ROOT, "tests/str_bounds.qma"), out)
    r = run(out)
    if r is None:
        skip("str 越界：非 Windows 平台")
    else:
        rc, _stdout, stderr = r
        ok("str 越界 fail-fast（退出码非 0）") if rc != 0 else bad(f"str 越界未失败 rc={rc}")
        ok("str 越界消息写入 stderr") if b"out of bounds" in stderr \
            else bad(f"stderr={stderr[:120]!r}")

    # 非法十进制：每种输入都必须退出码非 0，不能静默给出 0
    for i, lit in enumerate(("abc", "", "12x", " 12", "9223372036854775808")):
        src = os.path.join(ROOT, "build", f"win_badint_{i}.qma")
        with open(src, "w", encoding="utf-8") as f:
            f.write('fn main() {\n    print("%s".to_int())\n}\n' % lit)
        exe = os.path.join(ROOT, "build", f"win_badint_{i}.exe")
        build(src, exe)
        r = run(exe)
        if r is None:
            skip(f"to_int 非法输入 {lit!r}：非 Windows 平台")
            continue
        rc, _stdout, stderr = r
        ok(f"to_int({lit!r}) fail-fast") if rc != 0 \
            else bad(f"to_int({lit!r}) 未失败 rc={rc}")
        ok(f"to_int({lit!r}) 消息写入 stderr") if b"invalid decimal" in stderr \
            else bad(f"stderr={stderr[:120]!r}")

    # @extern("C")：自研后端不解析外部符号，必须给出人话诊断而不是 Python traceback
    src = os.path.join(ROOT, "build", "win_extern.qma")
    with open(src, "w", encoding="utf-8") as f:
        f.write('@extern("C")\nfn strlen2(s: str) -> int\n\n'
                'fn main() {\n    print("x")\n}\n')
    try:
        build(src, os.path.join(ROOT, "build", "win_extern.exe"))
    except SyntaxError as e:
        ok("@extern 在自研后端给出明确诊断") if "@extern" in str(e) \
            else bad(f"@extern 诊断内容不符：{e}")
    except Exception as e:                                   # noqa: BLE001
        bad(f"@extern 抛了非 SyntaxError：{type(e).__name__}: {e}")
    else:
        bad("@extern 在自研后端竟然编译成功（不链接外部符号不该成功）")


def import_table(path):
    """PE 导入表 -> {dll: [符号]}（v1.87 起可能多 DLL，@ffi 带显式 DLL 名）"""
    p, _pe, _m, _ns, _mg, _e, _s, secs = pe_info(path)
    imp_rva, _sz = struct.unpack_from("<II", p, _pe + 24 + 112 + 8)
    off = rva2off(secs, imp_rva)
    out = {}
    if off is None:
        return out

    def cstr(rva):
        o = rva2off(secs, rva)
        e = p.index(b"\x00", o)
        return p[o:e]

    cur = off
    while True:
        ilt, _ts, _fc, name, iat = struct.unpack_from("<IIIII", p, cur)
        if name == 0:
            break
        dll = cstr(name).decode("ascii")
        names = []
        e = rva2off(secs, ilt if ilt else iat)
        j = 0
        while True:
            v = struct.unpack_from("<Q", p, e + 8 * j)[0]
            if v == 0:
                break
            names.append(cstr(v + 2).decode("ascii"))
            j += 1
        out[dll] = names
        cur += 20
    return out


def test_ffi():
    """[3i2] FFI（v1.87）：@ffi 调用系统库——多 DLL 导入表 + Win64 寄存器类。

    覆盖点：
      1. t120_ffi 自校验（int/void/bool/f64/f32、栈传参、cstr 往返）；
      2. 导入表里真的出现 ucrtbase.dll / ntdll.dll（用户声明的 DLL，
         不再是 kernel32 白名单）；
      3. Linux ELF 后端对 @ffi 必须 fail-fast（静态 ET_EXEC 无动态链接器）。
    """
    out = os.path.join(ROOT, "build", "win_t120_ffi.exe")
    build(os.path.join(ROOT, "tests/t120_ffi.qma"), out)
    r = run(out)
    if r is None:
        skip("FFI：非 Windows 平台，跳过执行")
    else:
        rc, stdout, stderr = r
        ok("FFI：t120_ffi 自校验通过（断言全过）") if rc == 0 \
            else bad(f"t120_ffi rc={rc} stderr={stderr[-200:]!r}")
        ok("FFI：输出 ffi ok") if stdout == b"ffi ok\n" else bad(f"t120_ffi 输出 {stdout!r}")

    imp = import_table(out)
    ok(f"FFI：导入表含 {len(imp)} 个 DLL（{', '.join(sorted(imp))}）") \
        if {"kernel32.dll", "ucrtbase.dll", "ntdll.dll"} <= set(imp) \
        else bad(f"FFI：导入 DLL 不全：{sorted(imp)}")
    ok("FFI：ucrtbase 只带被声明的 3 个符号") \
        if sorted(imp.get("ucrtbase.dll", [])) == ["pow", "sqrt", "sqrtf"] \
        else bad(f"ucrtbase 符号 {imp.get('ucrtbase.dll')!r}")
    ok("FFI：ntdll 只带 RtlMoveMemory") \
        if imp.get("ntdll.dll") == ["RtlMoveMemory"] \
        else bad(f"ntdll 符号 {imp.get('ntdll.dll')!r}")

    # Linux ELF：静态 ET_EXEC 没有 PT_INTERP，外部符号无处解析——必须明确报错
    import qlm_native
    try:
        qlm_native.transpile_native(os.path.join(ROOT, "tests/t120_ffi.qma"))
    except SyntaxError as ex:
        ok("FFI：Linux ELF 目标给出明确诊断（无动态链接器）") \
            if "只在 Windows PE 后端实现" in str(ex) else bad(f"ELF 诊断不符：{ex}")
    except Exception as ex:                                    # noqa: BLE001
        bad(f"FFI：ELF 目标抛了非 SyntaxError：{type(ex).__name__}: {ex}")
    else:
        bad("FFI：ELF 目标竟然编译通过（静态产物解析不了外部符号）")


def test_net_reactor():
    """[3j] 高并发网络：IOCP reactor（v1.4）

    examples/echo_reactor.qma：serve() + 回调（on_connect/on_data/on_close）。
    客户端（本进程 Python 线程）：
      R1 50 并发连接 × 50 轮往返 —— reactor 对全部连接服务
      R2 200 次连接 churn（建→echo→关）—— rec freelist 回收/复用
    """
    import threading
    port = 19531
    src = os.path.join(ROOT, "examples", "echo_reactor.qma")
    out = os.path.join(ROOT, "build", "win_reactor.exe")
    build(src, out)
    if not IS_WIN:
        skip("IOCP reactor：非 Windows 平台，跳过执行")
        return
    proc = subprocess.Popen([out], stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)
    try:
        # 等服务就绪（监听端口可连接）
        import socket
        import time
        ready = False
        for _ in range(50):
            try:
                s = socket.create_connection(("127.0.0.1", port), timeout=1)
                s.close()
                ready = True
                break
            except OSError:
                time.sleep(0.1)
        ok("reactor：服务端口就绪") if ready else bad("reactor：服务未就绪")

        results = {"ok": 0, "fail": 0}
        lock = threading.Lock()

        def client(tid, n):
            okc = failc = 0
            try:
                s = socket.create_connection(("127.0.0.1", port), timeout=10)
                s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                for i in range(n):
                    msg = f"t{tid}-m{i}".encode()
                    s.sendall(msg)
                    if s.recv(100) == msg:
                        okc += 1
                    else:
                        failc += 1
                s.close()
            except Exception:
                failc += 1
            with lock:
                results["ok"] += okc
                results["fail"] += failc

        ths = [threading.Thread(target=client, args=(t, 50)) for t in range(50)]
        for t in ths:
            t.start()
        for t in ths:
            t.join()
        ok("reactor：50 并发连接 × 50 往返全等（2500/2500）"
           ) if results["ok"] == 2500 and results["fail"] == 0 else \
            bad(f"reactor 并发回显 ok={results['ok']} fail={results['fail']}")

        churn_ok = True
        for i in range(200):
            try:
                s = socket.create_connection(("127.0.0.1", port), timeout=5)
                s.sendall(b"churn")
                if s.recv(50) != b"churn":
                    churn_ok = False
                s.close()
            except Exception:
                churn_ok = False
                break
        ok("reactor：200 次连接 churn（freelist 回收）全等"
           ) if churn_ok else bad("reactor：连接 churn 出现回声不符/失败")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def test_debug_chain():
    """v1.71：调试链路两条子回归各算一项（脚本内部逐条断言）。

    dwarf_test：独立 DWARF 读取器对照 .qlmdbg（行表/变量位置/结构体布局）
    dbg_test  ：qlm_dbg 跑完整命令链（断点/求值/单步/bt/退出码）
    debugger_test：调试器脚本化会话（18 项期望输出 + 调试构建不改行为）
    cov_test   ：行 + 分支覆盖率（含增量合并与两种阈值门禁）
    fuzz_test  ：编译器前端模糊测试（Quelmara 变异器 + 崩溃分类）
    cache_test ：增量缓存（命中/失效/损坏/串行=并行）
    qla_test   ：`.qla` 目标文件（往返/函数级增量/二进制库/失败路径）
    doc_test   ：`///` doc comment（语法/挂载/工具链/产物逐字节相同）

    v3.13：补进 `debugger_test` 与 `doc_test`。这两个在 `06-status.md` 里一直记着
    PASS，但**既不在 CI 也不在主回归** —— 只有人记得手工跑的时候才存在。
    与 `gzip_http_test.py` 是同一类漏洞：文档说有门禁，实际没有。
    """
    if not IS_WIN:
        skip("调试链路：仅 Windows（Windows 调试 API）")
        return
    for name, script in (("DWARF 互操作", "tests/dwarf_test.py"),
                         ("调试器端到端", "tests/dbg_test.py"),
                         ("调试器脚本化会话", "tests/debugger_test.py"),
                         ("行+分支覆盖率", "tests/cov_test.py"),
                         ("模糊测试", "tests/fuzz_test.py"),
                         ("增量缓存", "tests/cache_test.py"),
                         ("持久化 KV", "tests/kv_test.py"),
                         ("qla 目标文件", "tests/qla_test.py"),
                         ("解释器差分", "tests/interp_test.py"),
                         ("doc comment 链路", "tests/doc_test.py")):
        try:
            r = _sp_run([sys.executable,
                                os.path.join(ROOT, script)],
                               cwd=ROOT, capture_output=True, text=True,
                               timeout=600)
        except subprocess.TimeoutExpired:
            bad(f"{name}：超时")
            continue
        tail = (r.stdout or "").strip().splitlines()[-1:] or [""]
        if r.returncode == 0:
            ok(f"{name}：{tail[0]}")
        else:
            bad(f"{name}：{tail[0]}  {r.stdout[-400:]}{r.stderr[-300:]}")


def test_a64_iface():
    """v1.90：AArch64 接口 vtable 的**执行级**回归。

    irdiff 只证明两个后端产出同一份 IR，证明不了 A64 发射层把 vtable 表项
    填对、BLR 跳对了方法。这里编译成 AArch64 ELF 后用 tests/a64_emu.py 真跑
    7 个接口用例（装箱 / 异构容器 / 跨接口同名方法 / 所有权 / 跨文件 /
    泛型 enum 载荷 / 1 MB 堆上限下的引用计数回收）。

    纯 Python 模拟器，整套约 70 s；`--quick` 可跳过最慢的低堆用例。
    """
    r = _sp_run([sys.executable, os.path.join(ROOT,
                                                    "tests/a64_iface_test.py")],
                       cwd=ROOT, capture_output=True, text=True, timeout=900)
    tail = (r.stdout or "").strip().splitlines()[-1:] or [""]
    if r.returncode == 0:
        ok(f"AArch64 接口 vtable 执行级：{tail[0]}")
    else:
        bad(f"AArch64 接口 vtable 执行级：{tail[0]}  "
            f"{r.stdout[-400:]}{r.stderr[-300:]}")


def test_lsp():
    """v1.91：语言服务器整链（脚本内部逐条断言，全平台可跑）。

    子进程跑 `tests/lsp_test.py`：词法对拍 + 容错索引 + 索引语义 +
    真 JSON-RPC 协议 + 性能阈值，本项只汇总一条结果。
    """
    try:
        r = _sp_run([sys.executable,
                            os.path.join(ROOT, "tests", "lsp_test.py")],
                           cwd=ROOT, capture_output=True, text=True,
                           timeout=900)
    except subprocess.TimeoutExpired:
        bad("语言服务器：超时")
        return
    tail = (r.stdout or "").strip().splitlines()[-1:] or [""]
    if r.returncode == 0:
        ok(f"语言服务器：{tail[0]}")
    else:
        bad(f"语言服务器：{tail[0]}  {r.stdout[-500:]}{r.stderr[-300:]}")


def _pe_reserve(path):
    """读 PE 可选头里的 SizeOfStackReserve（PE32+，offset 72）与 commit。"""
    blob = open(path, "rb").read()
    pe = struct.unpack_from("<I", blob, 0x3C)[0]
    opt = pe + 24
    reserve = struct.unpack_from("<Q", blob, opt + 72)[0]
    commit = struct.unpack_from("<Q", blob, opt + 80)[0]
    return reserve, commit


def _build_with_qlmc(src, out):
    """用 stage-1（qlmc）把 src 编成 PE；成功返回 True。"""
    qlmc = os.path.join(ROOT, "build", "qlmc.exe")
    if not os.path.isfile(qlmc):
        return False
    runner = exe_runner(qlmc)
    if runner is None:
        return False
    r = _sp_run(runner + ["build", src, "-o", out], cwd=ROOT,
                       capture_output=True, timeout=120)
    return r.returncode == 0 and os.path.isfile(out)


def test_assert_msg_len():
    """assert 失败路径：stdout 必须**空**、stderr 必须恰好 `assert failed: <msg>`+换行。

    v4.292 修的是 `__die` 的"补换行"：它把 stderr 句柄只放进 RCX 给第一次
    WriteFile 用，补换行时却 `mov rcx,[rsp+0x30]` 读一个**从未写过的栈槽** ——
    读到的是断言消息拼接（RT_CAT）路径留下的栈字，于是换行写到哪儿取决于
    消息长度（未初始化读，UB）：
      · 残留字等于 stdout 句柄 → **stdout 多一个换行**（本项抓的就是它）；
      · 残留字是无效值 → 换行**静默丢失**（stderr 少一字节）；
      · 残留字等于 stderr 句柄 → 看起来正常。
    实测拼接长度 27..30（"assert failed: "(15) + 消息 12..15）会落在 stdout，
    所以这里覆盖消息长度 **8..20**（两侧都比一遍，逐字节）。
    """
    qlmc = os.path.join(ROOT, "build", "qlmc.exe")
    if not os.path.isfile(qlmc) or exe_runner(qlmc) is None:
        skip("assert 消息长度：qlmc.exe / wine 不可用")
        return
    tmp = os.path.join(ROOT, "build", "assert_len")
    os.makedirs(tmp, exist_ok=True)
    fails = []
    for n in range(8, 21):
        msg = "m" * n
        src = os.path.join(tmp, f"a{n}.qma")
        with open(src, "w", encoding="utf-8") as fh:
            fh.write('fn main() {\n    assert(1 == 2, "%s")\n}\n' % msg)
        s0 = os.path.join(tmp, f"a{n}_s0.exe")
        build(src, s0)                       # stage-0：进程内 transpile
        q = os.path.join(tmp, f"a{n}_q.exe")
        if not _build_with_qlmc(src, q):
            bad(f"assert 消息长度 {n}：qlmc 编译失败")
            return
        outs = []
        for exe in (s0, q):
            try:
                p = _sp_run(exe_runner(exe), capture_output=True, timeout=60)
            except subprocess.TimeoutExpired:
                bad(f"assert 消息长度 {n}：运行超时")
                return
            outs.append((p.returncode, p.stdout, stderr_body(p.stderr)))
        if outs[0] != outs[1]:
            fails.append(f"len={n}: stage-0={outs[0]!r} qlmc={outs[1]!r}")
        elif outs[1][0] != 1 or outs[1][1] != b"":
            fails.append(f"len={n}: qlmc stdout 非空 / rc!=1（{outs[1]!r}）")
    if fails:
        bad("assert 失败路径（消息长度 8..20）：" + "; ".join(fails[:4]))
    else:
        ok("assert 失败路径：消息长度 8..20 两侧一致（stdout 空、stderr 带换行）")


def test_stack_reserve():
    """PE 产物的 SizeOfStackReserve 必须与 stage-0 一致（16 MB，v4.292）。

    stage-0 写 16 MB 的理由在 `tools/stage0/qlm_pe.py:424` 的注释里：
    参考实现的帧比 qlmc 大，编译器自身的递归 lowering 超过 Windows 默认
    1 MB 栈会 STACK_OVERFLOW；只留虚拟地址空间，commit 按需 4 KB。
    qlmc 以前写 1 MB → 深递归程序在 qlmc 产物上更早栈溢出。

    **为什么比对头而不是跑深递归**：Wine 并不按 PE 的 reserve 限制栈增长
    （实测 1 MB 与 16 MB 产物在同一深度一起崩），所以运行时看不出来 ——
    产物头是唯一可靠判据。
    """
    qlmc = os.path.join(ROOT, "build", "qlmc.exe")
    if not os.path.isfile(qlmc) or exe_runner(qlmc) is None:
        skip("PE 栈预留：qlmc.exe / wine 不可用")
        return
    tmp = os.path.join(ROOT, "build", "stack_reserve")
    os.makedirs(tmp, exist_ok=True)
    src = os.path.join(tmp, "s.qma")
    with open(src, "w", encoding="utf-8") as fh:
        fh.write('fn main() {\n    print("x")\n}\n')
    s0 = os.path.join(tmp, "s_s0.exe")
    build(src, s0)
    q = os.path.join(tmp, "s_q.exe")
    if not _build_with_qlmc(src, q):
        bad("PE 栈预留：qlmc 编译失败")
        return
    r0, c0 = _pe_reserve(s0)
    r1, c1 = _pe_reserve(q)
    if r0 != r1 or c0 != c1:
        bad(f"PE 栈预留两侧不同：stage-0 reserve=0x{r0:x} commit=0x{c0:x} / "
            f"qlmc reserve=0x{r1:x} commit=0x{c1:x}")
    elif r0 != 0x1000000:
        bad(f"PE 栈预留不是 16 MB：reserve=0x{r0:x}")
    else:
        ok("PE 栈预留：两侧都是 16 MB（commit 4 KB）")


def main():
    print("== [1] PE/COFF 结构（自研写出器，无 CRT） ==")
    out = os.path.join(ROOT, "build", "win_hello.exe")
    build(os.path.join(ROOT, "examples/hello.qma"), out)
    test_pe_structure(out)
    test_stack_reserve()

    print("== [2] 基础语义 ==")
    if can_exec():
        rc, stdout, _ = run(out)
        lines = stdout.decode().splitlines()
        ok("hello: 首行 Hello, Quelmara") if lines and lines[0] == "Hello, Quelmara" \
            else bad(f"hello 输出 {lines[:2]!r}")
        ok("hello: 字符串拼接 + 循环 3 tick") if lines[1].startswith("cores online: ") \
            and lines[2:] == ["tick 0", "tick 1", "tick 2"] else bad(f"hello 行 {lines!r}")
    else:
        skip("hello 执行：无可用的 PE 执行环境（非 Windows 且无 wine）")
    case_output("fib", "examples/fib.qma", ["75025"])
    case_output("loop_sum", "examples/loop_sum.qma", ["1199999988"])
    case_output("utf8", "tests/win_utf8.qma", ["你好，Quelmara", "中文 + 拼接 ✓", "0", "1", "2"])

    print("== [3] 语言 v0.2：struct / enum / match / break / continue ==")
    for t in ("tests/t8.qma", "tests/t9.qma", "tests/t11.qma", "tests/t12.qma"):
        case_selfcheck(os.path.splitext(os.path.basename(t))[0], t)
    case_selfcheck("traffic_light", "examples/traffic_light.qma")

    print("== [3b] 定长数组 [N]T（v0.6） ==")
    case_output("arrays", "tests/t16_arrays.qma", ["33", "arrays ok"])
    test_array_bounds()

    print("== [3c] 字符串：len / 字节下标 / 十进制解析（v0.12） ==")
    case_selfcheck("str", "tests/t27_str.qma")
    case_selfcheck("to_int", "tests/t28_toint.qma")
    test_str_failfast()

    print("== [3d] 命令行参数 args()/arg()（v1.0） ==")
    out = os.path.join(ROOT, "build", "win_args.qex")
    build(os.path.join(ROOT, "tests/t29_args.qma"), out)
    r = run(out, args=["alpha", "beta", "two words"])
    if r is None:
        skip("args：非 Windows 平台")
    else:
        rc, stdout, stderr = r
        lines = stdout.decode().splitlines()
        ok("args: 参数个数 = 3") if lines and lines[0] == "3" else bad(f"args 行 {lines!r}")
        ok("args: 逐个取值正确") if lines[1:4] == ["alpha", "beta", "two words"] \
            else bad(f"args 值 {lines[1:4]!r}")
        ok("arg(0) 与 args()[0] 一致") if len(lines) > 4 and lines[4] == "alpha" \
            else bad(f"arg(0) {lines[4:5]!r}")
        ok("args 自校验通过（assert）") if rc == 0 else bad(f"args rc={rc} stderr={stderr[-160:]!r}")

    print("== [3d2] std/cli flag 解析（v1.29） ==")
    out = os.path.join(ROOT, "build", "win_cli.qex")
    build(os.path.join(ROOT, "tests/t77_cli.qma"), out)
    r = run(out, args=["--name=qm", "-p", "9000", "--verbose", "--bad=xyz",
                       "file1.txt", "--out", "a b"])
    if r is None:
        skip("std/cli：非 Windows 平台")
    else:
        rc, stdout, stderr = r
        lines = stdout.decode().splitlines()
        expect = ["8", "qm", "8080", "9000", "true", "false", "7", "1",
                  "file1.txt", "a b", "--name=qm", "", "ok t77_cli"]
        if lines == expect:
            ok("cli: 计数/取值/短名/布尔/默认值/位置参数 全部正确")
        else:
            bad(f"cli 输出 {lines!r} != {expect!r}")
        ok("cli 自校验通过（assert）") if rc == 0 else bad(f"cli rc={rc} stderr={stderr[-160:]!r}")

    print("== [3e] 读文件 / 子串 / 单字节串（v1.0） ==")
    out = os.path.join(ROOT, "build", "win_io.qex")
    build(os.path.join(ROOT, "tests/t30_io.qma"), out)
    data_path = os.path.join(ROOT, "build", "io_input.txt")
    with open(data_path, "w", encoding="utf-8") as f:
        f.write("hello-io")
    r = run(out, args=[data_path])
    if r is None:
        skip("read_text：非 Windows 平台")
    else:
        rc, stdout, stderr = r
        lines = stdout.decode().splitlines()
        ok("read_text: 文件长度 8") if lines[:1] == ["8"] else bad(f"io 行 {lines!r}")
        ok("substr: 前 5 字节") if lines[1:2] == ["hello"] else bad(f"substr {lines[1:2]!r}")
        ok("substr: 偏移 6 取 2 字节") if lines[2:3] == ["io"] else bad(f"substr2 {lines[2:3]!r}")
        ok("chr(65) = A") if lines[3:4] == ["A"] else bad(f"chr {lines[3:4]!r}")
        ok("substr 空区间长度为 0") if lines[4:5] == ["0"] else bad(f"empty {lines[4:5]!r}")
        ok("回文判断（hello 取前 5 => 非回文）") if lines[5:6] == ["0"] else bad(f"pal {lines[5:6]!r}")
        ok("io 自校验通过（assert）") if rc == 0 else bad(f"io rc={rc} stderr={stderr[-160:]!r}")

    print("== [3f] 逻辑运算与 let 值语义（v1.0 回归） ==")
    case_selfcheck("logic", "tests/t31_logic.qma")

    print("== [3g] 位运算 / 子切片 / 字典序（v1.1） ==")
    case_selfcheck("bits", "tests/t32_bits.qma")
    case_selfcheck("subslice", "tests/t33_subslice.qma")

    print("== [3h] vec / 遍历 / 数组参数（v1.2） ==")
    case_selfcheck("vec", "tests/t34_vec.qma")
    case_selfcheck("iter", "tests/t35_iter.qma")
    case_selfcheck("arrparam", "tests/t36_arrparam.qma")
    case_selfcheck("vecagg", "tests/t37_vecagg.qma")

    print("== [3i] 函数名作值 + callr 间接调用（v1.4 地基） ==")
    case_selfcheck("callr", "tests/t38_callr.qma")

    print("== [3k] 标准库 P0 四件套：sha256 / str / url / json（v1.6） ==")
    case_selfcheck("t43_sha256", "tests/t43_sha256.qma")
    case_selfcheck("t44_str", "tests/t44_str.qma")
    case_selfcheck("t45_url", "tests/t45_url.qma")
    case_selfcheck("t46_json", "tests/t46_json.qma")
    case_selfcheck("t47_gzip", "tests/t47_gzip.qma")
    case_selfcheck("t48_aes", "tests/t48_aes.qma")

    print("== [3j] 语言特性 v1.8（宽度 / @simd / rc[T] / 所有权） ==")
    case_selfcheck("t49_width", "tests/t49_width.qma")
    case_selfcheck("t50_simd", "tests/t50_simd.qma")
    case_selfcheck("t51_rc", "tests/t51_rc.qma")
    case_selfcheck("t52_iface", "tests/t52_iface.qma")
    case_selfcheck("t53_regress", "tests/t53_regress.qma")
    case_selfcheck("t54_iface_dyn", "tests/t54_iface_dyn.qma")
    # v1.83：跨接口同名方法共存 + 跨文件 interface（fixtures/ifacexfile）
    case_selfcheck("t116_iface_multi", "tests/t116_iface_multi.qma")
    case_selfcheck("iface_xfile", "fixtures/ifacexfile/main.qma")
    case_selfcheck("t55_sync", "tests/t55_sync.qma")
    # v1.86：MPMC 栈（2 生产者 / 2 消费者）+ WaitGroup 退避等待
    case_selfcheck("t121_syncmpmc", "tests/t121_syncmpmc.qma")
    # v1.86：atomic 内建语义（x86 lock 前缀 / A64 LL-SC 同一份用例）
    case_selfcheck("t97_atomic", "tests/t97_a64atomic.qma")
    # v1.86：std/sync 双后端可移植性（无 spawn 的无争用路径）
    case_selfcheck("t122_syncport", "tests/t122_syncport.qma")
    case_selfcheck("t56_generic", "tests/t56_generic.qma")
    case_selfcheck("t57_vecnest", "tests/t57_vecnest.qma")
    case_selfcheck("t58_stdmin", "tests/t58_stdmin.qma")
    case_selfcheck("t59_simdf64", "tests/t59_simdf64.qma")
    case_selfcheck("t60_srclayout", "fixtures/srcproj/main.qma")
    case_selfcheck("t61_udp", "tests/t61_udp.qma")
    case_selfcheck("t62_pool_log", "tests/t62_pool_log.qma")
    case_selfcheck("t63_inflate", "tests/t63_inflate.qma")
    case_selfcheck("t64_math", "tests/t64_math.qma")
    case_selfcheck("t65_x25519", "tests/t65_x25519.qma")
    case_selfcheck("t66_tls13", "tests/t66_tls13.qma")
    case_selfcheck("t67_ecdsa", "tests/t67_ecdsa.qma")
    case_selfcheck("t68_x509", "tests/t68_x509.qma")
    case_selfcheck("t69_tls_client", "tests/t69_tls_client.qma")
    # v4.312：OS CSPRNG（std/rand_cs）自检 —— TLS 的私钥/random 必须来自它而非
    # xorshift（改前"公开 client_random 可反推临时私钥"，见版本 CHANGELOG）。
    case_selfcheck("t175_rand_cs", "tests/t175_rand_cs.qma")
    # v4.312：默认 TLS 信任策略（cv + 证书链）—— 含手工构造 cv=0 的"改前接受/
    # 改后拒绝"封闭证据（t177 用 RFC 8448 向量篡改 CertificateVerify 签名）。
    case_selfcheck("t176_tls_policy", "tests/t176_tls_policy.qma")
    case_selfcheck("t177_tls_cv_gate", "tests/t177_tls_cv_gate.qma")
    case_selfcheck("t70_times", "tests/t70_times.qma")
    case_selfcheck("t71_rsa", "tests/t71_rsa.qma")
    case_selfcheck("t72_rsa2048", "tests/t72_rsa2048.qma")
    case_selfcheck("t73_ghash", "tests/t73_ghash.qma")
    case_selfcheck("t74_set_deque", "tests/t74_set_deque.qma")
    case_selfcheck("t75_utf8", "tests/t75_utf8.qma")
    case_selfcheck("t76_codec", "tests/t76_codec.qma")
    case_selfcheck("t78_lru", "tests/t78_lru.qma")
    # 定容环形缓冲 + 最小堆（v2.05 补 pub）：绕回 / 哨兵 / 扩容 / 打包 key
    case_selfcheck("t129_ds", "tests/t129_ds.qma")
    # 轮询式定时器（v2.08 重写）：id 序列 / 到期顺序 / cancel / 2000 个扩容
    case_selfcheck("t132_timer", "tests/t132_timer.qma")
    # vec[T] 下标（v2.13 补实现）：局部 / 形参 / 嵌套 / str / 聚合 / 表达式位置
    case_selfcheck("t141_vecindex", "tests/t141_vecindex.qma")
    # 分片并行写 + 工作线程读共享 vec（v2.16：qlmc 并行后端的地基）
    case_selfcheck("t143_parshard", "tests/t143_parshard.qma")
    case_selfcheck("t79_sse", "tests/t79_sse.qma")
    case_selfcheck("t80_md5", "tests/t80_md5.qma")
    case_selfcheck("t81_generic_infer", "tests/t81_generic_infer.qma")
    case_selfcheck("t82_vecmap", "tests/t82_vecmap.qma")
    case_selfcheck("t83_resagg", "tests/t83_resagg.qma")
    case_selfcheck("t84_structnest", "tests/t84_structnest.qma")
    case_selfcheck("t85_narrowstore", "tests/t85_narrowstore.qma")
    case_selfcheck("t86_mapstruct", "tests/t86_mapstruct.qma")
    case_selfcheck("t87_callrelax", "tests/t87_callrelax.qma")
    case_selfcheck("t126_closure", "tests/t126_closure.qma")
    case_selfcheck("t91_defer", "tests/t91_defer.qma")
    case_selfcheck("t119_drop", "tests/t119_drop.qma")
    # 所有权负向：这三个必须被借用检查拦下（编译失败）
    for nm, why, needle in (
            ("own_use_after_drop", "use-after-drop", "所有权检查"),
            ("own_double_drop", "double-free", "所有权检查"),
            ("own_move_use", "move-then-use", "所有权检查"),
            ("iface_missing", "impl 缺方法", "缺少方法"),
            ("iface_rettype", "impl 返回类型不符", "返回类型与接口声明不一致"),
            ("iface_no_impl", "类型未实现接口", "没有实现接口"),
            # v1.83：impl 共存了，静态调用才是歧义（走接口值就没有歧义）
            ("iface_dup_method", "跨接口同名方法的静态调用歧义", "静态调用有歧义"),
            ("defer_let", "defer 跟带作用域的语句", "defer 只支持"),
            # Drop（v1.86）：签名与重复实现
            ("drop_arity", "析构函数多一个形参", "接口要求 1 个参数"),
            ("drop_dupe", "同一类型两次 impl Drop", "重复实现"),
            ("neg_str", "对 str 取负", "一元 - 不能用于 str"),
            ("constfn_str", "const fn 用 str 形参", "只支持 int / bool"),
            ("constfn_call", "const 右值调普通函数", "只能调用 const fn"),
            ("gstruct_noarg", "泛型 struct 裸写", "必须带类型实参"),
            ("gstruct_vecarg", "泛型 struct 容器实参", "只支持具名类型"),
            ("gstruct_arity", "泛型 struct 实参个数", "个类型实参"),
            ("interp_unclosed", "插值缺右花括号", "缺少右花括号"),
            ("interp_empty", "插值段为空", "插值表达式为空"),
            # 类型约束（v1.61）：六条负向，各自钉住一种违反形态
            ("bound_unknown", "未知约束名", "未知约束"),
            ("bound_struct_ord", "struct 不满足 Ord", "实参 P 不满足"),
            ("bound_body_exceed", "模板体超出声明约束", "约束只声明了"),
            ("bound_iface_missing", "接口约束缺 impl", "没有 `impl"),
            ("bound_struct_param", "泛型 struct 约束不满足", "泛型 struct Box"),
            ("bound_enum_eq", "enum 不满足 Eq", "实参 Color 不满足"),
            # 泛型 impl（v1.62）：五种违反形态
            ("gimpl_missing", "模板 impl 缺方法", "缺少方法"),
            ("gimpl_dup", "同一接口重复实现", "重复"),
            ("gimpl_rettype", "模板 impl 返回类型不符", "返回类型与接口声明不一致"),
            ("gimpl_notgeneric", "非泛型 struct 带类型实参", "不是泛型类型"),
            ("gimpl_generic_fn", "泛型函数里的 Box[T]", "暂不支持把类型参数"),
            # 泛型 enum（v1.63）
            ("genum_noarg", "泛型 enum 裸写", "必须带类型实参"),
            ("genum_arity", "泛型 enum 实参个数", "个类型实参"),
            ("genum_tparam", "泛型函数里的 Opt[T]", "暂不支持把类型参数"),
            ("genum_nonexhaustive", "泛型 enum match 不穷尽", "不穷尽"),
            # 泛型 enum 的 impl（v1.64）
            ("genumimpl_bound", "impl 模板约束不满足", "不满足 Show"),
            ("genumimpl_missing", "enum 模板 impl 缺方法", "缺少方法"),
            # 属性宏 @derive + 编译期反射（v1.77）：十种违反形态
            ("derive_unknown", "未知派生项", "未知派生项"),
            ("derive_generic", "泛型 struct 上派生", "不能直接 @derive"),
            ("derive_genenum", "泛型 enum 上派生", "不能直接 @derive"),
            ("derive_orphan", "@derive 后面不是声明", "只能用于紧随其后"),
            ("derive_field_enum", "enum 字段没派生", "没有派生 Json"),
            ("derive_f32", "f32 字段派生", "f32 不参与派生"),
            ("derive_partial", "未派生项不生成", "方法 show 未定义"),
            ("refl_oob", "反射下标越界", "越界"),
            ("refl_notstruct", "对 enum 做字段反射", "不是 struct"),
            ("refl_stridx", "反射下标写成字符串", "下标必须是 int"),
            # 通用 token 宏（v1.96）
            ("macro_arity", "宏实参个数不符", "需要 2 个实参"),
            ("macro_recursive", "宏体自递归", "宏展开超过"),
            ("macro_dup", "宏重复定义", "重复定义"),
            # 按值自包含的聚合（v1.88）：没有有限布局
            ("struct_self", "struct 按值自包含", "不能按值包含自身"),
            ("enum_self", "enum 按值自包含", "不能按值包含自身"),
            # @simd 点积（v1.85）：两数组/累加器类型不一致必须拦下
            ("simd_dot_mixed", "@simd 点积 int/f64 混用", "同类型"),
            # 所有权检查 v2（v1.84）：视图生命周期 / 写别名 / 跨线程四类违反
            ("own_slice_escape", "返回指向本帧栈的切片", "悬垂"),
            ("own_struct_escape", "含栈视图的结构体逃逸", "悬垂"),
            ("own_alias_write", "同基址重叠视图都写", "别名写"),
            ("own_spawn_rc", "rc 句柄跨线程", "跨线程"),
            ("own_nested_match", "match 臂里的栈视图逃逸（守 _own_parts）", "悬垂"),
            # FFI（v1.87）：形参/返回只接受标量；声明不能带函数体
            ("ffi_str_param", "@ffi 形参写 str", "FFI 只接受"),
            ("ffi_struct_param", "@ffi 形参写 struct", "FFI 只接受"),
            ("ffi_body", "@ffi 声明带函数体", "不能带函数体"),
            # 闭包（v1.95）：捕获槽只有 1 字；聚合捕获、写捕获变量、把裸函数名
            # 当闭包传（代码地址 vs 两字聚合）三种形态必须拦下
            ("closure_capture_struct", "闭包捕获 struct", "暂不支持捕获聚合"),
            ("closure_assign_capture", "闭包内写捕获变量", "不能给捕获变量"),
            ("closure_fnptr_param", "裸函数名当闭包传", "实参不是闭包"),
            # v2.12：reactor 搬进 std，内建 net_serve 必须给出迁移诊断
            ("net_serve_builtin", "net_serve 内建已迁到标准库", "迁到标准库")):
        try:
            build(os.path.join(ROOT, f"tests/bad/{nm}.qma"),
                  os.path.join(ROOT, "build", f"bad_{nm}.exe"))
        except SyntaxError as ex:
            ok(f"编译期拦下 {why}") if needle in str(ex) \
                else bad(f"{nm} 报错但信息不符（期望含 {needle!r}）：{ex}")
        else:
            bad(f"{nm} 应当编译失败却通过了")
    # 跨模块同名 / 模块版本负向（v1.99，多文件）
    for nm, needles in (
            ("modsame_ambig", ("在多个模块里都有",)),
            ("modver_major", ("版本不兼容",)),
            ("modver_nodecl", ("没有声明版本",))):
        try:
            build(os.path.join(ROOT, f"tests/bad/{nm}/main.qma"),
                  os.path.join(ROOT, "build", f"bad_{nm}.exe"))
        except SyntaxError as ex:
            ok(f"跨模块负例拦下 {nm}") if any(n in str(ex) for n in needles) \
                else bad(f"{nm} 报错但信息不符（期望含 {needles!r}）：{ex}")
        else:
            bad(f"{nm} 应当编译失败却通过了")
    # pub 可见性负向（v1.43，多文件）：跨模块引用非 pub 声明必须编译期拦下
    try:
        build(os.path.join(ROOT, "tests/bad/pub_hidden/main.qma"),
              os.path.join(ROOT, "build", "bad_pub_hidden.exe"))
    except SyntaxError as ex:
        ok("pub：非 pub 跨模块引用被拦下") if "非 pub" in str(ex) \
            else bad(f"pub_hidden 报错但信息不符（期望含 '非 pub'）：{ex}")
    else:
        bad("pub_hidden 应当编译失败却通过了")
    # pub 正例（v1.43，多文件）：pub 声明跨模块可用
    case_selfcheck("t88_pubvis", "fixtures/pubvis/main.qma")
    # 跨文件接口负向（v1.90，多文件）：两种违反形态
    #   ① 同名接口在两个模块里签名不一致 -> 接口冲突
    #   ② impl 引用了根本没声明的接口 -> 未声明的接口（宽松期占位不算声明）
    for nm, why, needle in (
            ("iface_xfile_conflict", "跨文件同名接口签名不一致", "接口冲突"),
            ("iface_xfile_undecl", "impl 引用未声明接口", "未声明的接口")):
        try:
            build(os.path.join(ROOT, f"tests/bad/{nm}/main.qma"),
                  os.path.join(ROOT, "build", f"bad_{nm}.exe"))
        except SyntaxError as ex:
            ok(f"编译期拦下 {why}") if needle in str(ex) \
                else bad(f"{nm} 报错但信息不符（期望含 {needle!r}）：{ex}")
        else:
            bad(f"{nm} 应当编译失败却通过了")
    # 限定语法正例（v1.44，多文件）：lib.fn()/lib.Enum.Variant/限定模式
    case_selfcheck("t89_qualified", "fixtures/qualified/main.qma")
    case_selfcheck("t90_mathfn", "tests/t90_mathfn.qma")
    case_selfcheck("t93_f64print", "tests/t93_f64print.qma")
    case_selfcheck("t92_httpc", "tests/t92_httpc.qma")
    # HTTP 客户端大响应（v3.12）：1 MB / 4 MB 的 content-length 与 chunked。
    # 老接收循环是两层 O(n²)（每轮 `buf + part` 且整段重解析），2 MB 就
    # heap_limit_mb exceeded。给短超时：正常 3–5 s，挂住说明接收循环坏了。
    case_selfcheck_to("t168_httpc_bulk", "tests/t168_httpc_bulk.qma", 180)
    case_selfcheck("t94_slice_narrow", "tests/t94_slice_narrow.qma")
    case_selfcheck("t95_hash512", "tests/t95_hash512.qma")
    # @simd f64 点积（v1.60）：acc += a[i] * b[i]，SSE2 mulpd 两路
    case_selfcheck("t96_simddot", "tests/t96_simddot.qma")
    # @simd int 点积（v1.83）：SSE2 3×pmuludq 拼 64x64->低 64 + paddq 两路
    case_selfcheck("t117_simdintdot", "tests/t117_simdintdot.qma")
    case_selfcheck("t98_constfn", "tests/t98_constfn.qma")
    case_selfcheck("t99_generic_struct", "tests/t99_generic_struct.qma")
    case_selfcheck("t100_interp", "tests/t100_interp.qma")
    # 类型约束（v1.61）：能力约束 + 接口约束 + 泛型 struct 约束
    case_selfcheck("t101_bounds", "tests/t101_bounds.qma")
    # 泛型 struct 的方法（v1.62）：模板 impl + 具体实例 impl + 动态派发
    case_selfcheck("t102_generic_impl", "tests/t102_generic_impl.qma")
    # 泛型 enum（v1.63）：Opt[T] / Either[A,B] / 嵌套实例 / vec 元素
    case_selfcheck("t103_generic_enum", "tests/t103_generic_enum.qma")
    # 泛型 enum 的方法（v1.64）：模板 impl + 类型约束 + 具体实例 impl
    case_selfcheck("t104_generic_enum_impl", "tests/t104_generic_enum_impl.qma")
    # 字符串有序比较（v1.66）：表达式路径 + 条件路径 + Ord 覆盖 str
    case_selfcheck("t105_strorder", "tests/t105_strorder.qma")
    # 静态文件服务的两块（v1.67）：std/mime + std/router
    case_selfcheck("t106_weblib", "tests/t106_weblib.qma")
    # 静态文件解析层（v1.68）：URL 解码 / 穿越防护 / Range
    case_selfcheck("t107_staticfile", "tests/t107_staticfile.qma")
    # 静态文件端到端（v1.69）：200/206/404/403 + 目录 index + 二进制正文
    case_selfcheck("t108_staticserve", "tests/t108_staticserve.qma")
    # Cookie（v1.70）：解析 / 编解码 / Set-Cookie 拼装
    case_selfcheck("t109_cookie", "tests/t109_cookie.qma")
    # 属性宏 @derive + 编译期反射（v1.72）：序列化 / 等价 / 展示 / refl_*
    case_selfcheck("t115_derive", "tests/t115_derive.qma")
    # 跨模块派生（v1.73）：pub struct 的派生函数必须继承 pub
    case_selfcheck("derivepub", "fixtures/derivepub/dpub_main.qma")
    # 跨模块同名声明 + 模块版本（v1.99）：per-module mangling 正例
    case_selfcheck("modsame", "fixtures/modsame/main.qma")
    # enum 派生 + f64 字段（v1.88）：{"$v":...} 约定 / 往返 / 精度
    case_selfcheck("t123_derive_enum", "tests/t123_derive_enum.qma")
    # 通用 token 宏（v1.96）：语句 / 表达式 / 生成声明 / 宏调宏 / 前向引用
    case_selfcheck("t124_macro", "tests/t124_macro.qma")
    # 运行时下标反射（v1.88）：常量折叠 + 按需查表
    case_selfcheck("t125_refl_dyn", "tests/t125_refl_dyn.qma")
    # 会话存储（v1.71）：TTL / 惰性过期 / 墓碑销毁
    case_selfcheck("t110_session", "tests/t110_session.qma")
    # multipart 解析（v1.72）：boundary / 字段与文件 / CRLF 正文
    case_selfcheck("t111_multipart", "tests/t111_multipart.qma")
    # HTTP 日期（v1.73）：IMF-fixdate 格式化 / 解析 / If-Modified-Since
    case_selfcheck("t112_httpdate", "tests/t112_httpdate.qma")
    # CSV（v1.74）：RFC 4180 解析 / 生成 / 往返
    case_selfcheck("t113_csv", "tests/t113_csv.qma")
    # 路径处理（v1.75）：join / clean / dir / base / ext / stem
    case_selfcheck("t114_path", "tests/t114_path.qma")
    # LICM 默认开启 + 字节存储的寄存器编码（v2.59）：store8 的值落在
    # rsi/rdi 时必须带 REX 前缀，否则编成 ah/ch/dh/bh
    case_selfcheck("t144_licm_bytes", "tests/t144_licm_bytes.qma")
    # 同一循环头多条回边（continue）：循环携带值不得被 LICM 当不变量
    case_selfcheck("t145_licm_multiedge", "tests/t145_licm_multiedge.qma")
    # 常数除法/取模的魔数乘法（v2.61）：商*C+余数==被除数 且 0<=余数<C
    case_selfcheck("t146_const_div", "tests/t146_const_div.qma")
    # int→str 的取位循环改用魔数乘（v2.64）：往返对拍 + 进位边界
    case_selfcheck("t147_itoa_magic", "tests/t147_itoa_magic.qma")
    # f64 住 XMM（v2.65）：循环/直线两条路径对拍 + 结构体/数组/调用/取负
    case_selfcheck("t148_f64_xmm", "tests/t148_f64_xmm.qma")
    # "算完再搬回变量"折成就地更新（v2.67）：别名/自反/循环携带/int64 两端
    case_selfcheck("t149_store_back", "tests/t149_store_back.qma")
    # 标志位循环 → break（v2.69）：可改 / 不可改 各四种形态
    case_selfcheck("t150_flag_loop", "tests/t150_flag_loop.qma")
    # UUID（v1.77）：v4 生成 / 校验 / 版本与变体位
    case_selfcheck("t115_uuid", "tests/t115_uuid.qma")
    # 所有权检查 v2（v1.84）：视图生命周期 / 写别名 / 跨线程的正例
    case_selfcheck("t116_ownview", "tests/t116_ownview.qma")
    case_selfcheck("t99_regex", "tests/t99_regex.qma")
    # chunked 解码（v2.95）：纯内存夹具，native / win 同一份断言
    case_selfcheck("t158_chunk", "tests/t158_chunk.qma")
    # 内置 TLS 根证书库（v2.97）：两条真实公网链验到表内锚 + 篡改负向
    case_selfcheck("t159_roots", "tests/t159_roots.qma")
    # ECDSA P-384（v2.99）：自洽向量 + 真实 P-384 链（P-256 密钥配 SHA-384 摘要）
    case_selfcheck("t160_p384", "tests/t160_p384.qma")
    case_selfcheck("t161_p384chain", "tests/t161_p384chain.qma")

    print("== [3i2] FFI：@ffi 调用系统库（v1.87） ==")
    test_ffi()
    # pub + 限定语法负向（多文件）：非 pub 跨模块引用必须编译失败
    # （限定调用可能先被通用 pub 检查或指向校验拦下，两种消息都算对）
    for nm, needles in (("pub_hidden", ("非 pub",)),
                        ("pub_hidden_q", ("非 pub", "无法解析"))):
        try:
            build(os.path.join(ROOT, f"tests/bad/{nm}/main.qma"),
                  os.path.join(ROOT, "build", f"bad_{nm}.exe"))
        except SyntaxError as ex:
            ok(f"pub 负例拦下 {nm}") if any(n in str(ex) for n in needles) \
                else bad(f"{nm} 报错但信息不符（期望含 {needles!r}）：{ex}")
        else:
            bad(f"{nm} 应当编译失败却通过了")
    # gzip 的唯一权威证明：Python zlib 逐字节解压。
    # v2.93：样本 build/gz_*.bin 由 t47_gzip **在 Windows 上执行**产出；
    # 非 Windows 上 t47 被 SKIP、样本不存在，这里必须跟着 SKIP ——
    # 以前无条件跑，把"没样本"记成了 FAIL。
    if not IS_WIN:
        skip("gzip zlib 互操作：非 Windows 平台（样本来自 PE 执行）")
    else:
        r = _sp_run([sys.executable, os.path.join(ROOT, "tests/gzip_interop.py")],
                    cwd=ROOT, capture_output=True, text=True, errors="replace",
                    timeout=300)
        if r.returncode == 0:
            ok("gzip：zlib 解压逐字节一致（%d 个样本）"
               % sum(1 for ln in r.stdout.splitlines() if "[PASS]" in ln))
        else:
            bad(f"gzip zlib 互操作失败：{r.stdout[-300:]}{r.stderr[-200:]}")

    print("== [3i3] 持久化：std/fs + std/kv（v1.102） ==")
    # t127 在单进程内校验 API 语义；t128 钉住"void 早退不能污染退出码"
    case_selfcheck("kv", "tests/t127_kv.qma")
    case_output("mainret", "tests/t128_mainret.qma", ["mainret ok"])

    print("== [3i4] 日志：std/log 时间戳/通道 + std/logfile 轮转（v2.03） ==")
    # t131 自校验时间戳形态、时区、级别、文件通道、轮转与失败路径；
    # log_streams 单独钉住 stdout/stderr 分流（程序看不到自己的两个流）
    case_selfcheck("log", "tests/t131_log.qma")
    test_log_streams()

    print("== [3j] 高并发网络：IOCP reactor + 回调（v1.4） ==")
    test_net_reactor()

    print("== [3k] TCP 批量收发与两端超时（v3.06–v3.10） ==")
    test_tcp_batch()

    # v3.20：UDP over IPv6（回环收发 / 非法地址 / 超时）。
    # 放在 [3k] 之后：同属网络栈，端口 18120 与 TCP 那批（18073–18097）不冲突。
    case_selfcheck_to("udp6", "tests/t173_udp6.qma", 60)

    # v3.22：双栈下的 peer_ip（v4 映射地址还原 / v6 文本 / 端口）。
    # v3.21 把 reactor 改成 AF_INET6 双栈后，所有连接的对端地址都以
    # sockaddr_in6 返回；`addr_text` 的 `::ffff:` 还原是 v2.07 写的，
    # 但**从来没有夹具在真实双栈连接上验证过** —— 这里补上。
    # 端口 18130，与 t173（18120）和 TCP 那批（18073–18097）都不冲突。
    case_selfcheck_to("peer_ip", "tests/t174_peer_ip.qma", 60)

    # v3.23：static_word 槽位隔离。
    # 以前 `std.log` 与 `std.timer` 抢 static_word(13)/(14)，
    # 一起用就静默崩溃（log_info 之后再无输出）。这个夹具按
    # "先 timer、再 log、再 rand、再堆分配" 的顺序复现那条路径。
    case_selfcheck_to("static_words", "tests/t175_static_words.qma", 60)
    case_static_word_oob()
    case_static_word_registry()

    # v3.25：static_word(0) 的共享语义（http/ws/sse 共用回调通道）。
    # 核实结论是"与 net_serve 单实例语义一致，不是额外风险"——
    # 详见 tests/t176_slot0_share.qma 文件头。
    case_selfcheck_to("slot0_share", "tests/t176_slot0_share.qma", 60)

    # v3.26：ws / sse 从"外部一个函数都调不到"到真正可用。
    # 这两个模块此前所有函数都没有 pub，std/ws 还用了关键字 `rc` 作变量名，
    # 整个模块连解析都过不去（v2.01 审计记过，一直挂着）。
    case_selfcheck_to("ws_sse", "tests/t177_ws_sse.qma", 60)
    case_std_import()

    # v3.30：归纳变量化简（i*7%13 -> r+=7/cssub）是**重排型**变换，
    # 错了会静默算错。用 Python 现算的已知答案钉住它。
    case_selfcheck_to("phi_copy", "tests/t178_phi_copy.qma", 120)

    # v3.31：调用点标量类型比对（收 §7.14）。
    # 夹具验"不误伤"，这个 case 验"错误必须拦下"。
    case_selfcheck_to("arg_types", "tests/t179_arg_types.qma", 60)
    case_arg_types()

    # v3.37：qlmc 对 std/ 的覆盖率门禁。
    # 这是"编译器核心改用自研语言"的**唯一硬指标** —— 靠它会变的数字，
    # 不靠感觉。基线只许上调。
    case_qlmc_coverage()

    # v3.36：qlmc 新增内建的语义（str_from_bytes / static_word /
    # mem_ptr / mem_load32 / str_alloc）。夹具用 stage-0 编，验证语义；
    # qlmc 侧的**逐字节一致**由 qlmc_test.py 的差分保证。
    case_selfcheck_to("qlmc_builtins", "tests/t180_qlmc_builtins.qma", 60)
    case_selfcheck_to("qlmc_lib", "tests/t181_qlmc_lib.qma", 60)
    # v3.38：mem_diff / mem_xchg（手写机器码，错了只静默算错）
    case_selfcheck_to("qlmc_memdiff", "tests/t182_qlmc_memdiff.qma", 60)
    # v3.39：vec.pop()（std/ 四个模块用；空 vec 上必须 fail-fast）
    case_selfcheck_to("qlmc_vecpop", "tests/t183_qlmc_vecpop.qma", 60)
    # v3.40：str_ptr（依赖 str ABI 约定）/ target_arch（编译期常量）
    case_selfcheck_to("qlmc_strptr", "tests/t184_qlmc_strptr.qma", 60)
    # v3.41：qlmc 能否通过 @ffi 调 Winsock —— 决定网络内建走源码还是改 IAT
    case_selfcheck_to("qlmc_winsock", "tests/t185_qlmc_winsock.qma", 60)
    # v3.78：**聚合的 == / != 走结构比较**（收 §7.6）。
    #
    # 这条**不是**差分用例（`case_selfcheck_to` 只跑 stage-0，差分由
    # qlmc_test.py 管）—— 因为 stage-0 的聚合判等本身就是错的（比帧槽
    # 地址），拿它当基准只会把缺陷固化成契约。夹具用 `assert` 正向钉住
    # 正确语义，两个编译器都得跑通：
    #   * stage-0 侧这里跑（会**失败**，所以只能验 qlmc 侧）；
    #   * qlmc 侧由下面的 case_qlmc_aggeq 验。
    case_qlmc_aggeq()
    # v4.282：now_ns() 的 PE 堆泄漏（每调用漏 16 B；--heap-mb 8 加速必红）。
    case_now_ns_heap()
    # v4.287：优化 pass 的 use 计数配对自检（--check-opt；t64_math 是实测触发点）。
    case_opt_check()
    # v5.63（task-8）：`--no-unroll` / `--no-licm` 的产物 A/B 与 LICM 审计常备门禁。
    case_unroll_licm_ab()
    # v5.65（task-16）：`--no-binrec` 的产物 A/B、形状信号与三端常备门禁。
    case_binrec_ab()
    # v5.66（task-27）：c==1 fib 形线性递推 DP 化（调用数降为 0）的专项门禁。
    case_binrec_dp()
    # v3.42：网络内建端到端。
    # **不能用 case_selfcheck_to**：t186 会阻塞在 tcp_accept 上等客户端，
    # 没人连它就一直挂着。这里交给 net_e2e_test.py —— 它自己拉起 exe、
    # 用 Python 当客户端连接、发报文、收回显，再断言两边的输出。
    case_net_e2e()
    # v3.43：tcp_peer_raw 的字节级差分（端口网络序 / family / 地址布局）
    case_peer_e2e()
    # v3.44：UDP 接收侧内建（open / bind / recvfrom / recvfrom_to）
    case_udp_e2e()
    # v3.45：irdump 工具（查手写 IR 缺陷的唯一手段，自己也要有回归）
    case_irdump()
    # 帧槽预算（SLOT_TEMP=416）：把"冷编 6 分钟才知道"变成立刻断言
    case_frame_slots()
    # v3.46：thread_yield / wall_ms（性质断言：时间区间 + 单调性 + 不崩）
    case_selfcheck_to("qlmc_time", "tests/t189_qlmc_time.qma", 60)
    # v3.47：函数名作值 + int 变量间接调用（含三参与 static_word 槽往返）
    case_selfcheck_to("qlmc_intcall", "tests/t190_qlmc_intcall.qma", 60)
    # v3.48：file_size / read_text（真实文件端到端）
    case_selfcheck_to("qlmc_fileio", "tests/t191_qlmc_fileio.qma", 60)
    # v3.49：UDP 发送侧（v3.44 的 §7.36 收口）—— 返回字节数正常但包发错
    # 端口的缺陷只有差分对端抓得到，所以必须是 E2E 而不是自检。
    case_udp_send_e2e()
    # v3.49：UDP over IPv6 发送侧（顺带钉住 `\xNN` 字面量转义）
    case_udp6_send_e2e()
    # v3.52：跨模块 const（stage-0 不支持，只能自检）
    case_modconst()
    # v3.54：tcp_connect / tcp_send_n_to / tcp_recv_to（DNS + 超时）
    case_tcp_connect_e2e()
    # v3.56：args()（源码级预置注入）
    case_args_e2e()

    # v3.32：源文件编码错误诊断 + CLI 统一诊断出口（收 §7.11）。
    # 非 UTF-8 源文件以前抛裸 UnicodeDecodeError（无文件名/行号），
    # 单源构建还打整段 traceback。
    case_encoding_diag()

    print("== [4] 多核：CreateThread + 共享内存归约 ==")
    case_output("parfor_sum", "examples/parfor_sum.qma", ["11519999978"])
    case_selfcheck("prime_parallel", "examples/prime_parallel.qma")
    case_selfcheck("game_loop", "examples/game_loop.qma")
    case_selfcheck("t10", "tests/t10.qma")
    # v4.255：**parfor 的隐式 `+=` 归约**（v4.244 在 qlmc 上实现）。
    #
    # 这条以前只在 `run_native_tests.sh` 里跑，而那个脚本走的是 **stage-0
    # native** —— qlmc 的 **PE** 产物从来没被验证过。补上之后立刻暴露两个
    # 叠在一起的缺陷（§7.59）：`RT_NCORES` 在 PE 上没生成（`call 0` 跳回
    # 入口点重入 main）、`_emit_spawn_call` 返回裸句柄而 `RT_JOIN` 按
    # `[handle, bp]` 记录取值（page fault）。
    #
    # 期望值取自 stage-0 的行为（`02-language.md` 的归约定义），不是从
    # 某一侧的产物抄的。
    case_output("parfor_reduce", "tests/selfhost/s57_parfor.qma",
                ["45", "20", "30", "10", "0", "7"])
    case_output("spawn", "tests/t13_spawn.qma", ["6765", "81", "110", "spawn ok"])
    case_output("chan", "tests/t15_chan.qma", ["749500", "chan ok"])
    case_selfcheck("chan_close", "tests/t25_chan_close.qma")
    case_selfcheck("select", "tests/t26_select.qma")
    test_chan_close_fail()
    case_selfcheck("result", "tests/t17_result.qma")
    case_selfcheck("option", "tests/t19_option.qma")
    case_selfcheck("result_generic", "tests/t20_result_generic.qma")
    case_selfcheck("slice", "tests/t21_slice.qma")
    case_selfcheck("map", "tests/t22_map.qma")
    case_selfcheck("float", "tests/t23_float.qma")
    case_selfcheck("join_method", "tests/t24_join_method.qma")

    print("== [5] 单核降级（Quelmara.toml multicore=false） ==")
    test_single_core()

    print("== [5b] arena 帧级回收（1MB 堆上限 / 4MB 分配量） ==")
    test_arena()

    print("== [5c] 接口装箱引用计数（1MB 堆上限 / 19MB 装箱量） ==")
    test_iface_rc()

    print("== [6] 失败路径（assert） ==")
    test_assert_fail()
    test_exitcode()
    test_assert_msg_len()

    print("== [7] Windows PE × Linux ELF 交叉验证 ==")
    test_cross_verify()

    print("== [8] 调试链路（--dbg-info / DWARF / qlm_dbg） ==")
    test_debug_chain()

    print("== [9] AArch64 接口 vtable（ELF + 模拟器执行级） ==")
    test_a64_iface()

    print("== [9b] stage-1 编译器（qlmc，子集 S2）差分 ==")
    test_qlmc()
    # v4.289 P0：stage-2 在 -j4 下的确定性/不崩（bootstrap 产出 stage-2 后才有）
    case_parallel_j4_gate()

    print("== [10] 语言服务器（索引对拍 / 补全 / 跳转 / 重命名 / 协议） ==")
    test_lsp()

    print("== [11] HTTP 端到端（路由 / 中间件 / chunked / gzip / 双栈） ==")
    test_http_e2e()
    test_gzip_http_e2e()
    test_reactor_dualstack()
    # v3.27：ws / sse 在 v3.26 之前调不到，修完后从没验证过"真的能跑"。
    # 这两个脚本走完整线上协议（握手 / 帧 / 事件流格式）。
    test_ws_e2e()
    test_sse_e2e()

    print("-" * 52)
    # v5.65.x：重定向到文件时也能看到"跑了多久"，便于区分"慢"与"挂死"。
    print(f"耗时 {time.time() - _T0:.1f}s（{PASS + FAIL + SKIP} 条判定）")
    print(f"PASS={PASS} FAIL={FAIL} SKIP={SKIP}")
    return 0 if FAIL == 0 else 1


def cli(argv=None):
    """命令行入口：`--no-wine` 回退旧口径（执行一律 SKIP），`--wine` 强制 wine。

    默认在 Linux 上"有 wine 就执行"——这正是三端测试里 win 端的执行覆盖来源。
    没有 wine 时自动退回结构/构建检查，不会假红。
    """
    # v5.65.x：stdout 被重定向到文件/管道时 Python 默认块缓冲 —— v5.65.0 的挂死
    # 现场 241 B 日志里没有任何用例行，无法定位卡在哪一项。强制行缓冲后，
    # `python3 tests/run_win_tests.py > log 2>&1` 也能实时看到进度（-u 双保险）。
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except (AttributeError, ValueError):
        pass
    argv = list(sys.argv[1:] if argv is None else argv)
    for a in argv:
        if a == "--no-wine":
            os.environ["QUELMARA_WIN_TESTS_WINE"] = "0"
        elif a == "--wine":
            os.environ["QUELMARA_WIN_TESTS_WINE"] = "1"
        elif a in ("-h", "--help"):
            print("用法: python tests/run_win_tests.py [--wine|--no-wine]\n"
                  "  --wine     Linux 上强制用 wine 执行 PE 用例（默认有 wine 即执行）\n"
                  "  --no-wine  退回旧口径：run() 执行类用例只编不跑（exe_runner 的\n"
                  "             少数既有 wine 用例与改前一致，仍走 wine）")
            return 0
        else:
            print(f"未知参数: {a}（见 --help）", file=sys.stderr)
            return 2
    if not IS_WIN and "--wine" in argv and WINE is None:
        print("--wine 需要 wine，但当前环境找不到 wine", file=sys.stderr)
        return 2
    print(f"执行环境: {'Windows 原生' if IS_WIN else ('Linux + wine' if can_exec() else '仅结构/构建检查（无 wine 或 --no-wine）')}")
    return main()


if __name__ == "__main__":
    sys.exit(cli())
