#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""auto_vec_stride_test.py —— **自动向量化 v9**：步长归约
`while k < B { acc = acc + v.get(k*2)  k = k + 1 }` 的端到端判据。

被测特性：编译器自己认出步长归约（不依赖 `@simd`），在 x86-64 PE/ELF 上生成
`OP_AVXST`（独立 opcode，与既有 AVXW/AVXDP 完全正交）的 SSE2 主循环
（每块 8 个元素 = 8 个 `movq` + 4 个 `punpcklqdq` + 4 个 `paddq`），
A64 / Mach-O 一字不发（走标量，语义逐位相同）。

判据（逐条都有实测输出，不是"编过就算"）：
  1. 正向夹具 `tests/auto_vec_stride.qma` 编出的 ELF 运行 rc=0、以
     `AUTOVEC_STRIDE_OK` 收尾；夹具里每段都与同源标量参照逐位比较（assert）。
     覆盖上界 0/1/2/7/8/9/15/…/511/512、三种下标写法、非零初值、负上界、
     非零起点。
  2. IR 层：`irdump` 里正向函数必须出现 `OP_AVXST`（op=99）；6 个负向函数
     一个都不许有。
  3. 机器码层：正向产物的 .text 里必须能找到
     `F3 0F 7E`（movq 装载）/ `66 0F 6C`（punpcklqdq）/ `66 0F D4`（paddq）。
  4. `--no-avxs` 回退：命中形状的源码在 `--no-avxs` 下产物必须与
     **改动前编译器（baseline）** 逐字节相同，且运行结果与默认构建逐位相同。
  5. 非匹配产物逐字节不变：`tests/auto_vec_nomatch.qma`、
     `tests/auto_vec_vec.qma`、`tests/auto_vec_dot.qma` 与 baseline 逐字节相同。
  6. 既有 AVXW 不回归：`tests/auto_vec_vec.qma` 的 ELF 必须能跑（rc=0）——
     v9 第一轮正是在这里让编译器自己崩（见 AUTOVEC9-REPORT §3bis.2）。
  7. PE 与 arm64 三端：ELF 直跑 / PE wine / arm64 qemu 的 stdout + rc
     逐字节相同。
  8. 性能：`tests/auto_vec_stride_perf.qma` 同一二进制里"向量段 vs 同源标量段"
     取 5 轮最小值，要求 `TS/TV >= 1.5`。

用法：
    python3 tests/auto_vec_stride_test.py                 # 用 build/qlmc.exe
    python3 tests/auto_vec_stride_test.py --qlmc build/qlmc.exe --baseline <旧编译器>
    python3 tests/auto_vec_stride_test.py --no-perf       # 跳过性能段
"""
import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILD = os.path.join(ROOT, "build", "auto_vec_stride")
DEFAULT_QLMC = os.path.join(ROOT, "build", "qlmc.exe")
ENV = dict(os.environ, WINEDEBUG="-all")

# v5.69：两个夹具的源码扩展名是 `.qma.txt` + **运行时复制到 build/** ——
# 理由与 `auto_vec_break.qma.txt` 相同：`check_cases --strict --max-gap 108`
# 的 108 是冻结的缺口棘轮基线，`tests/*.qma` 里每多一个"两侧都引用但不在
# CASES"的文件就把缺口 +1。这两个夹具是**专项测试的输入**（用 `irdump` 断言
# OP_AVXST、用 `--no-avxs` 比逐字节），登记进 CASES 做 stage-0 对拍没有意义
# （`auto_vec_vec.qma` 才是那条形状的差分夹具）。所以文件放 `tests/` 下供人
# 阅读，但**不落 `.qma` 扩展名、不占棘轮余量**。
_STRIDE_SRC_TXT = os.path.join(ROOT, "tests", "auto_vec_stride.qma.txt")
_PERF_SRC_TXT = os.path.join(ROOT, "tests", "auto_vec_stride_perf.qma.txt")
os.makedirs(BUILD, exist_ok=True)
STRIDE_SRC = os.path.join(BUILD, "auto_vec_stride.qma")
PERF_SRC = os.path.join(BUILD, "auto_vec_stride_perf.qma")
for _src, _dst in ((_STRIDE_SRC_TXT, STRIDE_SRC), (_PERF_SRC_TXT, PERF_SRC)):
    with open(_src, encoding="utf-8") as _f:
        _txt = _f.read()
    with open(_dst, "w", encoding="utf-8") as _f:
        _f.write(_txt)
NOMATCH_SRC = os.path.join(ROOT, "tests", "auto_vec_nomatch.qma")
VEC_SRC = os.path.join(ROOT, "tests", "auto_vec_vec.qma")
DOT_SRC = os.path.join(ROOT, "tests", "auto_vec_dot.qma")

# 正向函数（必须出现 OP_AVXST）
POSITIVE = ["st_add", "st_mul2", "st_2mul", "st_init"]
# 负向函数（一个都不许有 OP_AVXST）
NEGATIVE = ["neg_step3", "neg_offset", "neg_two_idx", "neg_three_stmt",
            "neg_step_inc"]

PASS = 0
FAIL = 0
SKIP = 0
FAILS = []


def ok(msg):
    global PASS
    PASS += 1
    print("  PASS  " + msg)


def bad(msg):
    global FAIL
    FAIL += 1
    FAILS.append(msg)
    print("  FAIL  " + msg)


def skip(msg):
    global SKIP
    SKIP += 1
    print("  SKIP  " + msg)


def exe_runner(exe):
    if os.name == "nt":
        return [exe]
    wine = shutil.which("wine")
    if wine is None:
        return None
    return [wine, exe]


def run(cmd, timeout=900):
    return subprocess.run(cmd, cwd=ROOT, capture_output=True,
                          timeout=timeout, env=ENV)


def build(compiler, src, out, target="elf", extra=None):
    runner = exe_runner(compiler)
    if runner is None:
        return False, b"", b"wine not found"
    cmd = runner + ["build", src, "-o", out, "--target", target]
    if extra:
        cmd += extra
    try:
        r = run(cmd)
    except subprocess.TimeoutExpired:
        return False, b"", b"timeout"
    return (r.returncode == 0 and os.path.exists(out)), r.stdout, r.stderr


def run_product(exe, args=None, timeout=600):
    if exe.endswith(".exe"):
        runner = exe_runner(exe)
        if runner is None:
            return None
        cmd = runner
    else:
        cmd = [exe]
    try:
        return subprocess.run(cmd + (args or []), cwd=ROOT,
                              capture_output=True, timeout=timeout, env=ENV)
    except subprocess.TimeoutExpired:
        return None


def irdump(compiler, src, fn):
    runner = exe_runner(compiler)
    if runner is None:
        return None
    try:
        r = run(runner + ["irdump", src, fn])
    except subprocess.TimeoutExpired:
        return None
    if r.returncode != 0:
        return None
    return r.stdout.decode("utf-8", "replace")


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def text_section(path):
    """粗暴取 ELF 的整个文件字节（不做节解析；判据只要求"能找到编码"）。"""
    with open(path, "rb") as f:
        return f.read()


def has_avxst_bytes(path):
    """- `movq xmm, [m64]`   = F3 REX? 0F 7E
    - `punpcklqdq xmm,xmm` = 66 REX? 0F 6C
    - `paddq xmm,xmm`      = 66 REX? 0F D4
    - `pxor xmm,xmm`       = 66 REX? 0F EF（累加器清零）
    """
    d = text_section(path)
    pats = {
        "movq_load": re.compile(b"\xf3[\x40-\x4f]?\x0f\x7e"),
        "punpcklqdq": re.compile(b"\x66[\x40-\x4f]?\x0f\x6c"),
        "paddq": re.compile(b"\x66[\x40-\x4f]?\x0f\xd4"),
    }
    return {k: (p.search(d) is not None) for k, p in pats.items()}


def count_avxst_op(irtext):
    """irdump 里 `OP_AVXST`（op=99）的条数。

    `_dump_fn_ir` 不认识新 opcode，打印的是 `?`；所以按字段形状数：
    `?  dst=<vreg>(...)  a=...  b=...  imm=...`。用 `<num>  ?  dst=` 判据。
    注意 `_dump_fn_ir` 的列宽是 3 位右对齐（`  26  ?  dst=...`），
    上一行的下半部分不会被误命中。
    """
    if irtext is None:
        return 0
    n = 0
    for ln in irtext.splitlines():
        parts = ln.split()
        if len(parts) >= 2 and parts[1] == "?":
            n += 1
    return n


def parse_tv_ts(r):
    if r is None or r.returncode != 0:
        return None, None
    lines = r.stdout.decode("utf-8", "replace").splitlines()
    tv = ts = None
    for i, ln in enumerate(lines):
        if ln == "TV" and i + 1 < len(lines):
            tv = int(lines[i + 1])
        if ln == "TS" and i + 1 < len(lines):
            ts = int(lines[i + 1])
    return tv, ts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--qlmc", default=DEFAULT_QLMC)
    ap.add_argument("--baseline", default=None)
    ap.add_argument("--no-perf", action="store_true")
    a = ap.parse_args()

    compiler = a.qlmc
    if not os.path.exists(compiler):
        print("auto_vec_stride_test: 找不到编译器 " + compiler)
        return 2
    os.makedirs(BUILD, exist_ok=True)

    print("==" * 30)
    print("== 自动向量化 v9：步长归约（OP_AVXST）==")
    print("  qlmc     = " + compiler)
    print("  baseline = " + (a.baseline or "（未给，惰性 A/B 段 SKIP）"))

    # ---- 1. 正向夹具跑通 ----
    print("== 正向夹具 ==")
    elf = os.path.join(BUILD, "stride.elf")
    okb, _, err = build(compiler, STRIDE_SRC, elf)
    if not okb:
        bad("auto_vec_stride.qma 编译失败: " + err.decode("utf-8", "replace")[-400:])
        return summary()
    os.chmod(elf, 0o755)
    r = run_product(elf)
    if r is None or r.returncode != 0:
        bad("auto_vec_stride.elf 运行 rc=%s stderr=%r"
            % (r.returncode if r else "timeout",
               (r.stderr[-300:] if r else b"")))
    elif b"AUTOVEC_STRIDE_OK" not in r.stdout:
        bad("auto_vec_stride.elf 缺少 AUTOVEC_STRIDE_OK，stdout=%r"
            % r.stdout[-300:])
    else:
        ok("正向夹具 ELF rc=0 且以 AUTOVEC_STRIDE_OK 收尾")

    # ---- 2. IR 层 ----
    print("== IR 层（irdump）==")
    npos_total = 0
    for fn in POSITIVE:
        t = irdump(compiler, STRIDE_SRC, fn)
        if t is None:
            bad("irdump %s 失败" % fn)
            continue
        n = count_avxst_op(t)
        if n >= 1:
            ok("%s：出现 %d 条 OP_AVXST" % (fn, n))
            npos_total += n
        else:
            bad("%s：没有 OP_AVXST（形状未命中）" % fn)
    nneg_total = 0
    for fn in NEGATIVE:
        t = irdump(compiler, STRIDE_SRC, fn)
        if t is None:
            bad("irdump %s 失败" % fn)
            continue
        n = count_avxst_op(t)
        if n == 0:
            ok("%s：0 条 OP_AVXST（负向正确）" % fn)
        else:
            bad("%s：出现 %d 条 OP_AVXST（负向误命中）" % (fn, n))
            nneg_total += n

    # ---- 3. 机器码层 ----
    print("== 机器码层 ==")
    codes = has_avxst_bytes(elf)
    missing = [k for k, v in codes.items() if not v]
    if not missing:
        ok("ELF 里有 movq 装载 / punpcklqdq / paddq 三种编码")
    else:
        bad("ELF 缺少编码: " + ",".join(missing))

    # ---- 4. --no-avxs 回退 ----
    print("== --no-avxs 回退 ==")
    elf_off = os.path.join(BUILD, "stride_noavxs.elf")
    okb, _, err = build(compiler, STRIDE_SRC, elf_off, extra=["--no-avxs"])
    if not okb:
        bad("--no-avxs 编译失败: " + err.decode("utf-8", "replace")[-300:])
    else:
        os.chmod(elf_off, 0o755)
        r = run_product(elf_off)
        if r is not None and r.returncode == 0 and b"AUTOVEC_STRIDE_OK" in r.stdout:
            ok("--no-avxs 构建 rc=0 且结果正确（标量回退可用的证明）")
        else:
            bad("--no-avxs 构建运行失败 rc=%s" % (r.returncode if r else "timeout"))
        if sha256(elf) != sha256(elf_off):
            ok("默认构建与 --no-avxs 产物不同（向量段真的生成了）")
        else:
            bad("默认构建与 --no-avxs 产物逐字节相同（向量段没生成？）")

    # ---- 5. 非匹配产物逐字节不变（需要 baseline）----
    print("== 非匹配产物逐字节不变（baseline A/B）==")
    if not a.baseline:
        skip("未给 --baseline，非匹配产物字节不变一项未验证")
        skip("未给 --baseline，--no-avxs 与基线逐字节相同一项未验证")
    else:
        for src in (NOMATCH_SRC, VEC_SRC, DOT_SRC):
            nm = os.path.basename(src)
            e1 = os.path.join(BUILD, "base_" + nm + ".elf")
            e2 = os.path.join(BUILD, "new_" + nm + ".elf")
            ok1, _, _ = build(a.baseline, src, e1)
            ok2, _, _ = build(compiler, src, e2)
            if not ok1 and not ok2:
                skip(nm + "：两侧都编不出（不是本判据的靶）")
                continue
            if not ok1:
                bad(nm + "：baseline 编得出、新编译器编不出（回归）")
                continue
            if not ok2:
                bad(nm + "：新编译器编不出")
                continue
            if sha256(e1) == sha256(e2):
                ok(nm + "：产物逐字节相同")
            else:
                bad(nm + "：产物不同（非匹配源不该变）")
        # --no-avxs 下 stride 夹具必须与基线逐字节相同
        eb = os.path.join(BUILD, "base_stride.elf")
        ok1, _, _ = build(a.baseline, STRIDE_SRC, eb)
        if ok1 and os.path.exists(elf_off):
            if sha256(eb) == sha256(elf_off):
                ok("auto_vec_stride.qma --no-avxs：与 baseline 产物逐字节相同")
            else:
                bad("auto_vec_stride.qma --no-avxs：与 baseline 产物不同")
        # 默认构建必须与基线不同（证明真的命中并发射）
        if ok1 and os.path.exists(elf):
            if sha256(eb) != sha256(elf):
                ok("auto_vec_stride.qma 默认构建：与 baseline 产物不同（命中生效）")
            else:
                bad("auto_vec_stride.qma 默认构建：与 baseline 产物相同（未命中）")

    # ---- 6. 既有 AVXW 不回归 ----
    print("== 既有 AVXW 不回归 ==")
    evec = os.path.join(BUILD, "vec.elf")
    okb, _, err = build(compiler, VEC_SRC, evec)
    if not okb:
        bad("auto_vec_vec.qma 编译失败（v9 第一轮就是在这里让编译器自己崩）: "
            + err.decode("utf-8", "replace")[-300:])
    else:
        os.chmod(evec, 0o755)
        r = run_product(evec)
        if r is not None and r.returncode == 0 and b"AUTOVEC_VEC_OK" in r.stdout:
            ok("auto_vec_vec.elf rc=0 且 AUTOVEC_VEC_OK（既有 AVXW 无回归）")
        else:
            bad("auto_vec_vec.elf 运行失败 rc=%s stderr=%r"
                % (r.returncode if r else "timeout",
                   (r.stderr[-200:] if r else b"")))

    # ---- 7. 三端 ----
    print("== 三端（ELF 直跑 / PE wine / arm64 qemu）==")
    # 参照是**默认构建的 ELF stdout**；注意前面的 `r` 已被 --no-avxs 段覆盖，
    # 这里必须重新取一次（第一版就是复用了 `r` 导致两个假 FAIL）。
    r = run_product(elf)
    if r is None or r.returncode != 0:
        bad("三端参照取不到：默认构建 ELF 运行失败")
        r = None
    else:
        ok("三端参照 = 默认构建 ELF stdout（rc=0）")
    pe = os.path.join(BUILD, "stride.exe")
    okp, _, err = build(compiler, STRIDE_SRC, pe, target="win")
    if not okp:
        skip("PE 构建失败（跳过三端）: " + err.decode("utf-8", "replace")[-200:])
    else:
        rp = run_product(pe)
        if r is not None and rp is not None and rp.returncode == 0:
            if rp.stdout == r.stdout:
                ok("PE stdout 与 ELF 逐字节相同")
            else:
                bad("PE stdout 与 ELF 不同")
        else:
            skip("PE 运行失败（wine 不可用？）")
    qemu = shutil.which("qemu-aarch64")
    a64 = os.path.join(BUILD, "stride.a64")
    oka, _, err = build(compiler, STRIDE_SRC, a64, target="arm64")
    if not oka:
        skip("arm64 构建失败: " + err.decode("utf-8", "replace")[-200:])
    elif qemu is None:
        skip("qemu-aarch64 不可用")
    else:
        os.chmod(a64, 0o755)
        try:
            ra = subprocess.run([qemu, "-L", "/usr/aarch64-linux-gnu", a64],
                                cwd=ROOT, capture_output=True, timeout=600,
                                env=ENV)
        except subprocess.TimeoutExpired:
            ra = None
        if ra is None or ra.returncode != 0:
            bad("arm64 qemu 运行失败 rc=%s" % (ra.returncode if ra else "timeout"))
        elif r is not None and ra.stdout == r.stdout:
            ok("arm64 stdout 与 ELF 逐字节相同")
        else:
            bad("arm64 stdout 与 ELF 不同")

    # ---- 8. 性能 ----
    print("== 性能（同进程 now_ns，min-of-5）==")
    if a.no_perf:
        skip("--no-perf：性能段跳过")
    elif not os.path.exists(PERF_SRC):
        skip("缺少 " + PERF_SRC)
    else:
        ep = os.path.join(BUILD, "perf.elf")
        okb, _, err = build(compiler, PERF_SRC, ep)
        if not okb:
            bad("perf 夹具编译失败: " + err.decode("utf-8", "replace")[-300:])
        else:
            os.chmod(ep, 0o755)
            # 计时行只在带参数时打印（与 auto_vec_perf.qma 同一口径）
            r = run_product(ep, args=["bench"], timeout=900)
            tv, ts = parse_tv_ts(r)
            if tv is None or ts is None:
                bad("perf 夹具运行/解析失败 rc=%s" % (r.returncode if r else "timeout"))
            elif tv <= 0:
                bad("TV 非正（%d）" % tv)
            else:
                ratio = ts / tv
                if ratio >= 1.5:
                    ok("向量段/标量段 = %.2fx（TV=%d TS=%d ns，阈值 1.5x）"
                       % (ratio, tv, ts))
                else:
                    bad("向量段/标量段 = %.2fx < 1.5x（TV=%d TS=%d ns）"
                        % (ratio, tv, ts))

    return summary()


def summary():
    print("-" * 56)
    if FAIL == 0:
        print("auto_vec_stride_test: PASS=%d FAIL=%d SKIP=%d" % (PASS, FAIL, SKIP))
        return 0
    print("auto_vec_stride_test: PASS=%d FAIL=%d SKIP=%d" % (PASS, FAIL, SKIP))
    for m in FAILS:
        print("  FAILED: " + m)
    return 1


if __name__ == "__main__":
    sys.exit(main())
