#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""auto_vec_test.py —— **自动向量化 v1/v2/v3**（SSE2 int64 归约 + 点积 +
vec[int] 运行期上界归约）的端到端判据。

被测特性：编译器自己认出
    for i in LO..HI { acc = acc + a[i] }          // a 是局部/形参 [N]int
    for i in LO..HI { acc = acc + a[i] * k }      // k 是整型字面量
    for i in LO..HI { acc = acc + a[i] * b[i] }   // v2：两个字面量界 [N]int 点积
    while k < B { acc = acc + v.get(k)  k = k + 1 }   // v3：B 是运行期变量
（不依赖 `@simd`），在 x86-64 PE/ELF 上生成 SSE2 `movdqu`+`paddq` 的
8 元素/轮主循环 + 4 元素单块 + 尾部标量；点积另外用 `pshufd`×2 + `pmuludq`×3
把每个 64×64 产品拆成 32×32（SSE2 没有 64 位整数乘法），Mach-O 一字不发；
**v5.62 起 A64 也向量化**（NEON `add v?.2d` / 见 `tests/auto_vec_a64_test.py`）。

判据（逐条都有实测输出，不是"编过就算"）：
  1. 正向夹具 `tests/auto_vec_sum.qma` / `auto_vec_mul.qma` / `auto_vec_xmm.qma` /
     `auto_vec_dot.qma` 编出的 ELF 运行 rc=0、以 `AUTOVEC_*_OK` 收尾；夹具里每段都与
     "变量上界"的标量参照逐位比较（assert）。
  2. IR 层：`qlmc irdump` 里这些函数必须出现 `AVXV`（归约块）或 `AVXD`（点积块）；
     负向夹具 `auto_vec_nomatch.qma` 的函数一个都不许有。
  3. 机器码层：正向产物的 .text 里必须能找到 SSE2 编码
     （`F3 0F 6F` movdqu 装载 / `0F D4` paddq / `0F 7F` movdqu 存储；
     点积夹具还要有 `0F F4` pmuludq 与 `0F 70` pshufd）。
  4. **非匹配产物逐字节不变**：给了 `--baseline`（改动前的 qlmc）时，
     `auto_vec_nomatch.qma` 与 3 个既有夹具的 ELF 产物 sha256 必须与
     baseline 完全相同。
  5. **stdout 与标量版逐字节相同**：给了 `--baseline` 时，正向夹具的
     stdout 必须与 baseline 编译产物逐字节相同（夹具自身也内建了标量参照）。
  6. 性能：`auto_vec_perf.qma` 同一个二进制里"向量段 vs 变量上界标量段"
     取 5 轮最小值，要求 `TS/TV >= 1.5`；给 baseline 时还要求
     `baseline_TV / new_TV >= 1.5`（同源、同编译参数）。
     `auto_vec_dot.qma` 同口径：**默认构建（带越界检查）**要求 `TS/TV >= 1.5`；
     另外用 `--no-bounds-check` 再测一次比值（纯 SIMD 增益，打印 + 低阈值回归守卫）——
     点积的 SSE2 64 位乘法每对元素要 3 条 `pmuludq`，p0 吞吐把天花板压在
     1.5 拍/元素（`docs/reports/AUTOVEC2-REPORT.md` §3 有端口论证与实测）。
     注意：v3 的 baseline 是 v3 改动前、**已含 v2** 的编译器，所以 baseline
     含 `AVXD` 时"点积对标 baseline"改成"无退化"（≥0.9×）；不含 `AVXD`
     （pre-v2 baseline）时保持原来的 `>= 1.5×`。探测见 §4 的 `base_has_avxd`。
  7. PE 路径：正向夹具编 `--target win` 跑 wine，stdout 与 ELF 逐字节相同
     （缺 wine 时按项目惯例 SKIP，不算 PASS）。
  8. `--check-opt` 编一次正向夹具：`OP_AVXV` 的读—改—写计数必须与
     `_opt_mark` 自检一致（否则优化期 self-check 会 exit 2）。

v3（`tests/auto_vec_vec.qma`，`OP_AVXW`）在同一套判据上再加五条：
  9. IR 层：17 个正向函数必须出现 `AVXW`，14 个负向函数一个都不许有；
  10. 机器码层：v3 产物的 .text 里必须有 `movdqu` 装载 / `paddq` / `movdqu` 存储；
  11. 产物 A/B：非匹配夹具/既有夹具与 baseline 逐字节相同；v3 夹具**必须**
      与 baseline 不同（向量段真的生成了）；点积夹具在 baseline 含 v2 时
      必须**逐字节相同**（v2 路径零改动），baseline 不含 v2 时必须不同；
      `--target arm64` 也生成 NEON 向量段（v5.62 起；A64 产物与 baseline 不同 +
      qemu 执行与 ELF stdout 相同）；
  12. 运行期 fail-fast A/B：`./elf neg` / `over` / `overfrom` 三种越界形态
      在新旧编译器产物上的 rc 与 stderr 必须逐字节相同（"同文"判据）；
  13. 性能：v3 夹具 `./elf bench` 的 `TS/TV >= 1.5`（同源标量段 = 只多一条
      `zz = zz` 的三语句循环，编译器不向量化它）。

用法：
    python3 tests/auto_vec_test.py                      # 用 build/qlmc.exe
    python3 tests/auto_vec_test.py --qlmc build/qlmc.exe --baseline /path/old_qlmc.exe
    python3 tests/auto_vec_test.py --no-perf            # 跳过性能段

Linux 上 qlmc 是 PE，必须显式走 wine（与 tests/bootstrap_test.py 同因）。
"""
import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILD = os.path.join(ROOT, "build", "auto_vec")
DEFAULT_QLMC = os.path.join(ROOT, "build", "qlmc.exe")
ENV = dict(os.environ, WINEDEBUG="-all")
ELFMAG = b"\x7fELF"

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
    """Linux 上跑 qlmc 产出的 PE / qlmc 本身都要显式 wine。"""
    if os.name == "nt":
        return [exe]
    wine = shutil.which("wine")
    if wine is None:
        return None
    return [wine, exe]


def run(cmd, timeout=600):
    return subprocess.run(cmd, cwd=ROOT, capture_output=True, timeout=timeout)


def build(compiler, src, out, target="elf", extra=None):
    """返回 (ok, stdout, stderr)。产物不存在时 ok=False。"""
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


def run_product(exe, args=None, timeout=300):
    """跑产物：**.elf 直接跑**（本机原生），`.exe` 走 wine。

    `exe_runner` 是给 qlmc/PE 用的；拿它跑 ELF 会让 wine 去执行一个
    非 PE 文件（rc=1、stderr 空）—— 首版测试脚本就是这么把自己搞红的。
    """
    if exe.endswith(".exe"):
        runner = exe_runner(exe)
        if runner is None:
            return None
        cmd = runner
    else:
        cmd = [exe]
    try:
        return subprocess.run(cmd + (args or []), cwd=ROOT,
                              capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None


def irdump(compiler, src, fn, target=None):
    runner = exe_runner(compiler)
    if runner is None:
        return None
    cmd = runner + ["irdump", src, fn]
    if target:
        cmd += ["--target", target]
    r = run(cmd)
    if r.returncode != 0:
        return None
    return r.stdout.decode("utf-8", "replace")


def parse_tv_ts(r):
    """从产物 stdout 里解析 `TV` / `TS`（值各在下一行）；失败返回 (None, None)。

    口径与 `auto_vec_perf.qma` / `auto_vec_dot.qma` 的 `bench` 分支一致：
    不带参数运行时**不打**这两行，所以 stdout 的稳定部分（校验和）可以拿去做
    逐字节差分。
    """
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


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def has_sse_bytes(path):
    """粗判：产物里有没有 SSE2 的 movdqu 装载 / paddq / movdqu 存储 / 点积编码。

    不反汇编（capstone 是可选依赖）：只按操作码字节找。
      movdqu xmm, [m128] = F3 0F 6F
      paddq  xmm, xmm   = 66 0F D4
      movdqu [m128], xmm = F3 0F 7F
      pmuludq xmm, xmm/m128 = 66 0F F4     （v2 点积）
      pshufd xmm, xmm/m128, imm8 = 66 0F 70 （v2 点积取高 32 位）
    中间可能夹一个 REX 前缀（0x40-0x4F），所以用正则允许 0 或 1 个。
    """
    with open(path, "rb") as f:
        d = f.read()
    pats = {
        "movdqu_load": re.compile(b"\xf3[\x40-\x4f]?\x0f\x6f"),
        "paddq": re.compile(b"\x66[\x40-\x4f]?\x0f\xd4"),
        "movdqu_store": re.compile(b"\xf3[\x40-\x4f]?\x0f\x7f"),
        "pmuludq": re.compile(b"\x66[\x40-\x4f]?\x0f\xf4"),
        "pshufd": re.compile(b"\x66[\x40-\x4f]?\x0f\x70"),
    }
    return {k: (p.search(d) is not None) for k, p in pats.items()}


def has_neon_a64(path):
    """粗判 AArch64 产物里的 NEON 编码（v5.62 自动向量化 v4）。

    只按 4 字节对齐取指令字，不反汇编：
      ldr qN,[xM,#imm]        = 3DC00000 家族（imm12 在 21:10）
      add vD.2d,vN.2d,vM.2d   = 4EE08400 家族
      addp dD,vN.2d           = 5EF1B800 家族（Rn/Rd 变化）
    """
    with open(path, "rb") as f:
        d = f.read()
    ldr_q = add_2d = addp = 0
    for i in range(0, len(d) - 3, 4):
        w = int.from_bytes(d[i:i + 4], "little")
        if (w & 0xFFC00000) == 0x3DC00000:
            ldr_q += 1
        elif (w & 0xFFE0FC00) == 0x4EE08400:
            add_2d += 1
        elif (w & 0xFFFFFC00) == 0x5EF1B800:
            addp += 1
    return ldr_q > 0 and add_2d > 0 and addp > 0


def qemu_bin():
    return shutil.which("qemu-aarch64") or shutil.which("qemu-aarch64-static")


def check_positive(compiler, name, src, extra=None):
    print(f"== 正向 {name} ==")
    elf = os.path.join(BUILD, f"{name}.elf")
    oks, so, se = build(compiler, src, elf, "elf", extra)
    if not oks:
        bad(f"{name}: 构建失败 {se[-300:]!r}")
        return None
    os.chmod(elf, 0o755)
    r = run_product(elf)
    if r is None:
        bad(f"{name}: 无法运行（wine 缺失或超时）")
        return None
    out = r.stdout.decode("utf-8", "replace")
    marker = "AUTOVEC_" + name.split("_")[-1].upper() + "_OK"
    if r.returncode != 0:
        bad(f"{name}: rc={r.returncode} stderr={r.stderr[-200:]!r}")
        return None
    if marker not in out:
        bad(f"{name}: 缺少收尾标记 {marker}（stdout={out[:200]!r}）")
        return None
    ok(f"{name}: rc=0，标量参照全等（{marker}）")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--qlmc", default=os.environ.get("QLMC", DEFAULT_QLMC))
    ap.add_argument("--baseline", default=os.environ.get("QLMC_BASELINE", ""),
                    help="改动前的 qlmc（做 A/B：产物字节 + stdout + 性能）")
    ap.add_argument("--no-perf", action="store_true")
    ap.add_argument("--perf-min-ratio", type=float, default=1.5)
    args = ap.parse_args()

    print("auto_vec_test：自动向量化 v1/v2（SSE2 int64 归约 + 点积）")
    print("  qlmc     = " + args.qlmc)
    print("  baseline = " + (args.baseline or "（未给，A/B 项 SKIP）"))
    if not os.path.exists(args.qlmc):
        print("SKIP：找不到 qlmc（" + args.qlmc + "）。先构建 build/qlmc.exe。")
        return 0
    if exe_runner(args.qlmc) is None:
        print("SKIP：Linux 上需要 wine 才能跑 qlmc 的 PE。")
        return 0
    if args.baseline and not os.path.exists(args.baseline):
        print("SKIP：--baseline 不存在：" + args.baseline)
        return 0
    os.makedirs(BUILD, exist_ok=True)

    src_sum = "tests/auto_vec_sum.qma"
    src_mul = "tests/auto_vec_mul.qma"
    src_xmm = "tests/auto_vec_xmm.qma"
    src_nm = "tests/auto_vec_nomatch.qma"
    src_perf = "tests/auto_vec_perf.qma"
    src_dot = "tests/auto_vec_dot.qma"
    src_vv = "tests/auto_vec_vec.qma"

    # ---- 1) 正向夹具：结果正确 + 标量参照全等 ----
    out_sum = check_positive(args.qlmc, "auto_vec_sum", src_sum)
    out_mul = check_positive(args.qlmc, "auto_vec_mul", src_mul)
    out_xmm = check_positive(args.qlmc, "auto_vec_xmm", src_xmm)
    out_dot = check_positive(args.qlmc, "auto_vec_dot", src_dot)
    out_vv = check_positive(args.qlmc, "auto_vec_vec", src_vv)

    # ---- 2) IR 层：AVXV/AVXD 出现 / 不出现 ----
    print("== IR 层：AVXV/AVXD 出现（正向）/ 不出现（负向）==")
    fn_checks = [
        (src_sum, "sum_full"), (src_sum, "sum_range"), (src_sum, "sum_small"),
        (src_sum, "sum_odd"), (src_sum, "sum_twice"), (src_sum, "sum_param"),
        (src_sum, "spill_acc"),
        (src_mul, "k1"), (src_mul, "k3"), (src_mul, "knegbig"), (src_mul, "kleft"),
        (src_mul, "ktail"),
        (src_xmm, "keep_xmm"),
    ]
    for src, fn in fn_checks:
        txt = irdump(args.qlmc, src, fn)
        if txt is None:
            bad(f"irdump {fn} 失败")
        elif "AVXV" not in txt:
            bad(f"IR：{fn} 没有 AVXV（自动向量化没命中）")
        else:
            ok(f"IR {fn}：有 AVXV")
    # v2 点积：这些函数必须出现 `AVXD`（归约的 `AVXV` 在点积段不出现）。
    dot_checks = [
        "dot_full", "dot_range", "dot_small", "dot_odd", "dot_twice",
        "dot_mixed_len", "dot_seed", "dot_swap", "dot_local", "spill_dot",
        "perf_vec",
    ]
    for fn in dot_checks:
        txt = irdump(args.qlmc, src_dot, fn)
        if txt is None:
            bad(f"irdump {fn} 失败")
        elif "AVXD" not in txt:
            bad(f"IR：{fn} 没有 AVXD（点积自动向量化没命中）")
        elif "AVXV" in txt:
            bad(f"IR：{fn} 里出现了归约块 AVXV（点积只该发 AVXD）")
        else:
            ok(f"IR {fn}：有 AVXD")
    txt = irdump(args.qlmc, src_dot, "perf_scalar")
    if txt is None:
        bad("irdump perf_scalar 失败")
    elif "AVXD" in txt or "AVXV" in txt:
        bad("IR：perf_scalar（变量上界）被向量化了 —— 标量参照必须保持标量")
    else:
        ok("IR perf_scalar：无 AVXD（变量上界的标量参照）")
    # v3：vec[int] 运行期上界归约 —— 正向必须出现 `AVXW`（且**不**出现 AVXV/AVXD）
    vv_ok = [
        "sum_all", "sum_from", "sum_empty", "sum_twice", "sum_nested",
        "sum_seed", "sum_counter", "sum_local", "sum_neg_start",
        "sum_beyond", "sum_beyond_from", "sum_param_acc", "sum_neg_bound",
        "sum_half", "sum_spill", "keep_xmm_vec", "bench_vec",
    ]
    for fn in vv_ok:
        txt = irdump(args.qlmc, src_vv, fn)
        if txt is None:
            bad(f"irdump {fn} 失败")
        elif "AVXW" not in txt:
            bad(f"IR：{fn} 没有 AVXW（vec[int] 运行期上界归约没命中）")
        elif "AVXV" in txt or "AVXD" in txt:
            bad(f"IR：{fn} 里出现了 AVXV/AVXD（这条形状只该发 AVXW）")
        else:
            ok(f"IR {fn}：有 AVXW")
    # 同源标量版（三语句循环）必须保持标量：不许出现任何向量块
    vv_scalar = [
        "sum_all_scalar", "sum_from_scalar", "sum_empty_scalar",
        "sum_twice_scalar", "sum_nested_scalar", "sum_seed_scalar",
        "sum_counter_scalar", "sum_local_scalar", "sum_param_acc_scalar",
        "sum_neg_bound_scalar", "sum_half_scalar", "sum_spill_scalar",
        "bench_scalar",
    ]
    for fn in vv_scalar:
        txt = irdump(args.qlmc, src_vv, fn)
        if txt is None:
            bad(f"irdump {fn} 失败")
        elif "AVXW" in txt or "AVXV" in txt or "AVXD" in txt:
            bad(f"IR：{fn} 是三语句标量参照，却被向量化了")
        else:
            ok(f"IR {fn}：无向量块（同源标量参照）")
    # v3 负向：这些形状一个都不许命中
    vv_nm = [
        "neg_three_stmts", "neg_write_vec", "neg_alias_acc_bound",
        "neg_alias_k_bound", "neg_reversed", "neg_sub", "neg_mul",
        "neg_const_index", "neg_le", "neg_ne", "neg_step2",
        "neg_two_vecs", "neg_f64", "neg_i32",
    ]
    vv_nm_ok = True
    for fn in vv_nm:
        txt = irdump(args.qlmc, src_vv, fn)
        if txt is None:
            bad(f"irdump {fn} 失败")
            vv_nm_ok = False
        elif "AVXW" in txt:
            bad(f"IR：{fn} 命中了 vec 归约（v3 负向夹具）")
            vv_nm_ok = False
    if vv_nm_ok:
        ok(f"IR：{len(vv_nm)} 个 v3 非匹配形状全都没有 AVXW")
    nm_ok = True
    nm_fns = ("var_bound", "span3", "two_stmts", "reversed", "sub",
              "via_vec", "via_while", "not_loop_var",
              "dot_var_bound", "dot_three", "dot_offset", "dot_two_index",
              "dot_over_bound", "dot_narrow", "dot_floats", "dot_via_vec",
              "dot_store", "store_in_body",
              "narrow", "floats", "var_factor", "over_bound")
    for fn in nm_fns:
        txt = irdump(args.qlmc, src_nm, fn)
        if txt is None:
            bad(f"irdump {fn} 失败")
            nm_ok = False
        elif "AVXV" in txt or "AVXD" in txt:
            bad(f"IR：{fn} 命中了自动向量化（负向夹具）")
            nm_ok = False
    if nm_ok:
        ok(f"IR：{len(nm_fns)} 个非匹配形状全都没有 AVXV/AVXD")

    # ---- 3) 机器码层：SSE2 编码 ----
    print("== 机器码层（ELF 字节）==")
    elf_sum = os.path.join(BUILD, "auto_vec_sum.elf")
    if os.path.exists(elf_sum):
        got = has_sse_bytes(elf_sum)
        for k in ("movdqu_load", "paddq", "movdqu_store"):
            if got[k]:
                ok(f"ELF 里有 {k}")
            else:
                bad(f"ELF 里找不到 {k}")
    # v2 点积：`pmuludq` / `pshufd` 必须在点积产物的主循环里出现
    elf_dot = os.path.join(BUILD, "auto_vec_dot.elf")
    if os.path.exists(elf_dot):
        gotd = has_sse_bytes(elf_dot)
        for k in ("pmuludq", "pshufd", "paddq", "movdqu_load"):
            if gotd[k]:
                ok(f"点积 ELF 里有 {k}")
            else:
                bad(f"点积 ELF 里找不到 {k}")
    # v3：vec[int] 运行期上界归约的产物必须有 SSE2 的 8 元素/轮主循环
    elf_vv = os.path.join(BUILD, "auto_vec_vec.elf")
    if os.path.exists(elf_vv):
        gotv = has_sse_bytes(elf_vv)
        for k in ("movdqu_load", "paddq", "movdqu_store"):
            if gotv[k]:
                ok(f"v3 ELF 里有 {k}")
            else:
                bad(f"v3 ELF 里找不到 {k}")

    # ---- 4) 非匹配产物逐字节不变（需要 baseline）----
    print("== 非匹配产物逐字节不变（baseline A/B）==")
    # v5.59：v3 的 baseline 是"v3 改动前"的编译器（master f00a341），它已经
    # 含 v2 点积（AVXD）。点积的两条 baseline 判据必须按 baseline 的实际能力
    # 分口气：含 v2 → "v2 路径零改动 = 产物/性能无变化"；不含 v2 → 原来的
    # "必须不同 / ≥1.5×"。否则拿一个正确的 pre-v3 baseline 跑，会误报两点红。
    base_has_avxd = False
    base_has_avxw = False
    if not args.baseline:
        skip("未给 --baseline，非匹配产物字节不变一项未验证")
    else:
        nm_new = os.path.join(BUILD, "auto_vec_nomatch.elf")
        nm_base = os.path.join(BUILD, "auto_vec_nomatch_base.elf")
        okn, _, sen = build(args.qlmc, src_nm, nm_new)
        okb, _, seb = build(args.baseline, src_nm, nm_base)
        if not (okn and okb):
            bad(f"nomatch A/B 构建失败 new={okn} base={okb} {sen[-120:]!r} {seb[-120:]!r}")
        elif sha256(nm_new) == sha256(nm_base):
            ok("非匹配夹具：新旧编译器的 ELF 产物 sha256 相同")
        else:
            bad("非匹配夹具：新旧编译器的 ELF 产物不同（自动向量化泄漏到非匹配形状）")
        # 既有夹具也抽 3 个做同样 A/B（覆盖"别人的代码"）
        for rel in ("tests/selfhost/s1_basics.qma", "tests/selfhost/s4_agg.qma",
                    "tests/selfhost/s6_vec.qma"):
            nm = os.path.basename(rel)[:-4] + "_ab"
            a = os.path.join(BUILD, nm + "_new.elf")
            b = os.path.join(BUILD, nm + "_base.elf")
            oka, _, _ = build(args.qlmc, rel, a)
            okb2, _, _ = build(args.baseline, rel, b)
            if not (oka and okb2):
                bad(f"{rel}: A/B 构建失败")
            elif sha256(a) == sha256(b):
                ok(f"{rel}: 产物逐字节相同")
            else:
                bad(f"{rel}: 产物不同（非匹配代码被改动）")
        # 反向证据：点积夹具**必须**与标量版产物不同（向量段确实发出去了；
        # 只比 stdout 的话，"两边都没向量化"也能绿）—— 这是 baseline 不含 v2
        # 时的口径；v3 的 baseline 已含 v2 时改成"相同"，见下面的分支。
        #
        # v5.59 口径修正：v3 的 baseline（v3 改动前的 master f00a341）**已经
        # 含 v2 点积**，AVXD 在 baseline 里也存在；此时"与 baseline 不同"
        # 不再是"v2 生成了"的证据，正确判据是"v2 路径零改动 → 产物逐字节
        # 相同"。v2 仍然生效由上面的 IR（AVXD）与机器码（pmuludq/pshufd）检查、
        # 以及同源性能段（点积向量段/标量段 ≥1.5×）承担。
        _btxt = irdump(args.baseline, src_dot, "dot_full")
        base_has_avxd = _btxt is not None and "AVXD" in _btxt
        d_new = os.path.join(BUILD, "auto_vec_dot_ab_new.elf")
        d_base = os.path.join(BUILD, "auto_vec_dot_ab_base.elf")
        okd, _, _ = build(args.qlmc, src_dot, d_new)
        okd2, _, _ = build(args.baseline, src_dot, d_base)
        if not (okd and okd2):
            bad("auto_vec_dot: A/B 构建失败")
        elif base_has_avxd and sha256(d_new) == sha256(d_base):
            ok("点积夹具：baseline 已含 v2（AVXD）→ 产物逐字节相同（v2 路径零改动）")
        elif base_has_avxd and sha256(d_new) != sha256(d_base):
            bad("点积夹具：baseline 已含 v2，产物却不同 —— v2 路径被本次改动影响")
        elif sha256(d_new) != sha256(d_base):
            ok("点积夹具：新编译器产物与标量版不同（向量段确实生成）")
        else:
            bad("点积夹具：新旧产物逐字节相同 —— 向量段根本没生成")

        # ---- v3：vec[int] 运行期上界归约 ----
        # 正向夹具**必须**与 baseline 不同（向量段真的生成了）；stdout 必须相同。
        vv_new = os.path.join(BUILD, "auto_vec_vec_ab_new.elf")
        vv_base = os.path.join(BUILD, "auto_vec_vec_ab_base.elf")
        okv1, _, sev1 = build(args.qlmc, src_vv, vv_new)
        okv2, _, sev2 = build(args.baseline, src_vv, vv_base)
        _btxt_vv = irdump(args.baseline, src_vv, "sum_all")
        base_has_avxw = _btxt_vv is not None and "AVXW" in _btxt_vv
        if not (okv1 and okv2):
            bad(f"auto_vec_vec: A/B 构建失败 {sev1[-120:]!r} {sev2[-120:]!r}")
        elif sha256(vv_new) != sha256(vv_base):
            ok("v3 夹具：新编译器产物与 baseline 不同（AVXW 向量段确实生成）")
        elif base_has_avxw:
            ok("v3 夹具：baseline 已含 v3（AVXW）→ 产物逐字节相同（v3 路径零改动）")
        else:
            bad("v3 夹具：新旧产物逐字节相同 —— 向量段根本没生成")
        # A64 产物逐字节不变：入口 `_cur_arch() != ARCH_X64` 短路，A64 后端见不到
        # AVXW。**必须用 A64 可编译的最小源码**（主夹具带 xmm_load/mem_alloc/
        # now_ns/args，A64 后端按设计拒绝 SIMD 内建，见 docs/reports/A64-REPORT.md）。
        a64_src = os.path.join(BUILD, "auto_vec_vec_a64src.qma")
        with open(a64_src, "w", encoding="utf-8") as f:
            f.write(
                "module auto_vec_vec_a64src\n"
                "\n"
                "fn sum_v(v: vec[int], n: int) -> int {\n"
                "    let mut acc = 0\n"
                "    let mut k = 0\n"
                "    while k < n {\n"
                "        acc = acc + v.get(k)\n"
                "        k = k + 1\n"
                "    }\n"
                "    return acc\n"
                "}\n"
                "\n"
                "fn main() {\n"
                "    let v = vec[int].new(16)\n"
                "    let mut i = 0\n"
                "    while i < 16 {\n"
                "        v.push(i * 3 - 7)\n"
                "        i = i + 1\n"
                "    }\n"
                "    print(sum_v(v, 16))\n"
                "}\n")
        vv_a64n = os.path.join(BUILD, "auto_vec_vec_a64_new")
        vv_a64b = os.path.join(BUILD, "auto_vec_vec_a64_base")
        okv3, _, sev3 = build(args.qlmc, a64_src, vv_a64n, "arm64")
        okv4, _, sev4 = build(args.baseline, a64_src, vv_a64b, "arm64")
        if not (okv3 and okv4):
            bad(f"v3 a64src: A/B 构建失败 {sev3[-200:]!r} {sev4[-200:]!r}")
        elif sha256(vv_a64n) == sha256(vv_a64b):
            if has_neon_a64(vv_a64b):
                ok("v3 形状 arm64 A/B 逐字节相同（baseline 已含 A64 NEON）")
            else:
                bad("v3 形状 arm64 产物相同 —— A64 未生成 OP_AVXW 向量段")
        elif not has_neon_a64(vv_a64n):
            bad("v3 形状 arm64 产物不同但找不到 NEON 编码（ldr q/add v.2d/addp）")
        else:
            ok("v3 形状 arm64 产物与 baseline 不同（A64 生成 NEON 向量段）")
            # v5.62：执行级 —— A64(qemu) stdout 必须与 x86 ELF 逐字节相同
            a64_elf = os.path.join(BUILD, "auto_vec_vec_a64src.elf")
            oke, _, _ = build(args.qlmc, a64_src, a64_elf, "elf")
            qemu = qemu_bin()
            if not oke:
                bad("v3 a64src: ELF 构建失败")
            elif qemu is None:
                skip("v3 a64src: 无 qemu-aarch64，A64 执行级跳过")
            else:
                os.chmod(a64_elf, 0o755)
                os.chmod(vv_a64n, 0o755)
                r_elf = run_product(a64_elf)
                try:
                    r_q = subprocess.run([qemu, vv_a64n], cwd=ROOT,
                                         capture_output=True, timeout=120)
                except subprocess.TimeoutExpired:
                    r_q = None
                if r_elf is None or r_elf.returncode != 0:
                    bad("v3 a64src: ELF 运行失败")
                elif r_q is None or r_q.returncode != 0:
                    bad(f"v3 a64src: qemu 运行失败 rc={None if r_q is None else r_q.returncode}")
                elif r_q.stdout != r_elf.stdout:
                    bad("v3 a64src: A64(qemu) stdout 与 ELF 不同")
                else:
                    ok(f"v3 a64src: A64(qemu) stdout 与 ELF 逐字节相同"
                       f"（{len(r_elf.stdout)} 字节）")
        # 运行期 fail-fast：三种越界形态的 rc + stderr 必须与 baseline 逐字节相同
        if okv1 and okv2:
            for _p in (vv_new, vv_base):
                try:
                    os.chmod(_p, 0o755)
                except OSError:
                    pass
            for mode in ("neg", "over", "overfrom"):
                rn = run_product(vv_new, [mode])
                rb = run_product(vv_base, [mode])
                if rn is None or rb is None:
                    bad(f"v3 fail-fast[{mode}]：运行失败")
                elif rn.returncode != 1 or rb.returncode != 1:
                    bad(f"v3 fail-fast[{mode}]：期望 rc=1，实得 {rn.returncode}/{rb.returncode}"
                        f"（stderr={rn.stderr[-160:]!r}）")
                elif rn.stderr != rb.stderr:
                    bad(f"v3 fail-fast[{mode}]：stderr 与 baseline 不同\n"
                        f"      new={rn.stderr!r}\n      base={rb.stderr!r}")
                elif rn.stdout != rb.stdout:
                    bad(f"v3 fail-fast[{mode}]：stdout 与 baseline 不同")
                else:
                    ok(f"v3 fail-fast[{mode}]：rc=1 + stderr 与 baseline 逐字节相同"
                       f"（{rn.stderr.decode('utf-8', 'replace').strip()[:48]}）")

    # ---- 5) stdout 与标量版逐字节相同（需要 baseline）----
    print("== stdout 与标量版逐字节相同（baseline A/B）==")
    if not args.baseline:
        skip("未给 --baseline，stdout 逐字节比较未验证")
    else:
        for name, src, extra in (("auto_vec_sum", src_sum, None),
                                 ("auto_vec_mul", src_mul, None),
                                 ("auto_vec_xmm", src_xmm, None),
                                 ("auto_vec_dot", src_dot, None),
                                 ("auto_vec_vec", src_vv, None)):
            e_new = os.path.join(BUILD, name + "_snew.elf")
            e_base = os.path.join(BUILD, name + "_sbase.elf")
            okn, _, _ = build(args.qlmc, src, e_new, "elf", extra)
            okb, _, _ = build(args.baseline, src, e_base, "elf", extra)
            if not (okn and okb):
                bad(f"{name}: stdout A/B 构建失败")
                continue
            os.chmod(e_new, 0o755)
            os.chmod(e_base, 0o755)
            rn = run_product(e_new)
            rb = run_product(e_base)
            if rn is None or rb is None:
                bad(f"{name}: stdout A/B 运行失败")
            elif rn.returncode != 0 or rb.returncode != 0:
                bad(f"{name}: stdout A/B rc 非 0（{rn.returncode}/{rb.returncode}）")
            elif rn.stdout == rb.stdout:
                ok(f"{name}: stdout 与标量版逐字节相同（{len(rn.stdout)} 字节）")
            else:
                bad(f"{name}: stdout 与标量版不同")

    # ---- 6) 性能 ----
    print("== 性能（同进程 now_ns，5 轮取最小）==")
    if args.no_perf:
        skip("--no-perf：跳过性能段")
    else:
        e_new = os.path.join(BUILD, "auto_vec_perf.elf")
        okp, _, sep = build(args.qlmc, src_perf, e_new, "elf", ["--no-bounds-check"])
        if not okp:
            bad(f"perf 构建失败 {sep[-200:]!r}")
        else:
            os.chmod(e_new, 0o755)
            r = run_product(e_new, ["bench"])
            tv = ts = None
            if r is not None and r.returncode == 0:
                lines = r.stdout.decode("utf-8", "replace").splitlines()
                for i, ln in enumerate(lines):
                    if ln == "TV" and i + 1 < len(lines):
                        tv = int(lines[i + 1])
                    if ln == "TS" and i + 1 < len(lines):
                        ts = int(lines[i + 1])
            if tv is None or ts is None or tv <= 0:
                bad(f"perf 运行/解析失败（rc={None if r is None else r.returncode}）")
            else:
                ratio = ts / tv
                if ratio >= args.perf_min_ratio:
                    ok(f"向量段/标量段 = {ratio:.2f}x（TV={tv} TS={ts} ns，阈值 {args.perf_min_ratio}x）")
                else:
                    bad(f"向量段只比标量段快 {ratio:.2f}x（< {args.perf_min_ratio}x）："
                        f"TV={tv} TS={ts} ns")
                if args.baseline:
                    e_base = os.path.join(BUILD, "auto_vec_perf_base.elf")
                    okb, _, _ = build(args.baseline, src_perf, e_base, "elf",
                                      ["--no-bounds-check"])
                    if not okb:
                        bad("perf baseline 构建失败")
                    else:
                        os.chmod(e_base, 0o755)
                        rb = run_product(e_base, ["bench"])
                        tb = None
                        if rb is not None and rb.returncode == 0:
                            bl = rb.stdout.decode("utf-8", "replace").splitlines()
                            for i, ln in enumerate(bl):
                                if ln == "TV" and i + 1 < len(bl):
                                    tb = int(bl[i + 1])
                        if tb is None or tb <= 0:
                            bad("perf baseline 运行/解析失败")
                        else:
                            # v5.58 口径修正：`--baseline` 现在的语义是"改动前的编译器"，
                            # 而 master（v5.58）**已经带自动向量化 v1** —— 归约段在
                            # baseline 里也是 `AVXV`，所以这里不能再要求 ≥1.5×
                            # （那是 v1 任务里"baseline 还是标量"时的判据）。
                            # 归约形状本版一行未改，正确的判据是**不许退化**：
                            # 新 TV 不超过 baseline TV 的 1.10×（含测量抖动）。
                            # 点积的"对标 baseline ≥1.5×"由下面的 v2 段承担。
                            ratio2 = tb / tv
                            if ratio2 >= 0.9:
                                ok(f"归约段对标改动前编译器无退化：{ratio2:.2f}x"
                                   f"（base TV={tb} ns，new TV={tv} ns；baseline 已含 v1）")
                            else:
                                bad(f"归约段比改动前编译器慢了 {ratio2:.2f}x"
                                    f"（< 0.9x）：base TV={tb} new TV={tv}")
                else:
                    skip("未给 --baseline：与改动前编译器的性能 A/B 未验证")

        # ---- v2 点积 ----
        # 判据口径：**默认构建（带越界检查）**。点积的向量段同时省掉了两个
        # 数组的逐元素越界检查（LO..HI 是编译期字面量、`HI <= 两个数组长度`
        # 已证），这是可证的收益；纯 SIMD 增益（`--no-bounds-check`）另有
        # 硬件天花板：每对元素 3 条 `pmuludq` 打满 p0 = 1.5 拍/元素
        # （docs/reports/AUTOVEC2-REPORT.md §3 有端口论证与实测），这里只当回归守卫。
        dot_de = os.path.join(BUILD, "auto_vec_dot_perf.elf")
        okdp, _, sedp = build(args.qlmc, src_dot, dot_de)
        if not okdp:
            bad(f"dot perf 构建失败 {sedp[-200:]!r}")
        else:
            os.chmod(dot_de, 0o755)
            tv, ts = parse_tv_ts(run_product(dot_de, ["bench"]))
            if tv is None or ts is None or tv <= 0:
                bad("dot perf 运行/解析失败")
            else:
                dratio = ts / tv
                if dratio >= args.perf_min_ratio:
                    ok(f"点积（默认构建）向量段/标量段 = {dratio:.2f}x"
                       f"（TV={tv} TS={ts} ns，阈值 {args.perf_min_ratio}x）")
                else:
                    bad(f"点积（默认构建）只快 {dratio:.2f}x（< {args.perf_min_ratio}x）："
                        f"TV={tv} TS={ts} ns")
                # 纯 SIMD（关掉越界检查）：只做回归守卫，阈值 1.2x。
                dot_ne = os.path.join(BUILD, "auto_vec_dot_nobc.elf")
                oknb, _, senb = build(args.qlmc, src_dot, dot_ne, "elf",
                                      ["--no-bounds-check"])
                if not oknb:
                    bad(f"dot perf（--no-bounds-check）构建失败 {senb[-200:]!r}")
                else:
                    os.chmod(dot_ne, 0o755)
                    tv2, ts2 = parse_tv_ts(run_product(dot_ne, ["bench"]))
                    if tv2 is None or ts2 is None or tv2 <= 0:
                        bad("dot perf（--no-bounds-check）运行/解析失败")
                    elif ts2 / tv2 >= 1.2:
                        ok(f"点积（--no-bounds-check，纯 SIMD）= {ts2 / tv2:.2f}x"
                           f"（TV={tv2} TS={ts2} ns；天花板 ≈1.5x，见报告 §3）")
                    else:
                        bad(f"点积（--no-bounds-check）只有 {ts2 / tv2:.2f}x（< 1.2x 回归守卫）")
                if args.baseline:
                    dot_be = os.path.join(BUILD, "auto_vec_dot_perf_base.elf")
                    okdb, _, _ = build(args.baseline, src_dot, dot_be)
                    if not okdb:
                        bad("dot perf baseline 构建失败")
                    else:
                        os.chmod(dot_be, 0o755)
                        tb, _tbs = parse_tv_ts(run_product(dot_be, ["bench"]))
                        if tb is None or tb <= 0:
                            bad("dot perf baseline 运行/解析失败")
                        else:
                            ratio2 = tb / tv
                            if base_has_avxd:
                                # baseline 已含 v2：点积段两侧都向量化，正确
                                # 判据是"无退化"（v2 路径零改动的性能侧证据）。
                                if ratio2 >= 0.9:
                                    ok(f"点积对标改动前编译器无退化：{ratio2:.2f}x"
                                       f"（base TV={tb} ns，new TV={tv} ns；baseline 已含 v2）")
                                else:
                                    bad(f"点积比改动前编译器慢了 {ratio2:.2f}x"
                                        f"（< 0.9x）：base TV={tb} new TV={tv}")
                            elif ratio2 >= args.perf_min_ratio:
                                ok(f"点积对标改动前编译器：{ratio2:.2f}x"
                                   f"（base TV={tb} ns，new TV={tv} ns）")
                            else:
                                bad(f"点积只比改动前编译器快 {ratio2:.2f}x"
                                    f"（< {args.perf_min_ratio}x）：base TV={tb} new TV={tv}")
                else:
                    skip("未给 --baseline：点积与改动前编译器的性能 A/B 未验证")

        # ---- v3：vec[int] 运行期上界归约（默认构建，带越界检查）----
        #
        # 向量段每 8 个元素只做一次运行期守卫（`min(B-k, len(v)-k)`），
        # 标量段每元素一次 `movdqu/paddq` 之外还要 2 条越界 `cmp/jcc` —— 
        # 这就是向量段 ≥1.5× 的来源。同源标量参照是"三语句"循环（多一条
        # `zz = zz`），编译器不向量化它。
        print("---- v3：vec[int] 运行期上界归约 ----")
        e_vv = os.path.join(BUILD, "auto_vec_vec_perf.elf")
        okv, _, sev = build(args.qlmc, src_vv, e_vv)
        if not okv:
            bad(f"v3 perf 构建失败 {sev[-200:]!r}")
        else:
            os.chmod(e_vv, 0o755)
            tv, ts = parse_tv_ts(run_product(e_vv, ["bench"]))
            if tv is None or ts is None or tv <= 0:
                bad("v3 perf 运行/解析失败")
            else:
                vratio = ts / tv
                if vratio >= args.perf_min_ratio:
                    ok(f"v3 向量段/同源标量段 = {vratio:.2f}x"
                       f"（TV={tv} TS={ts} ns，阈值 {args.perf_min_ratio}x）")
                else:
                    bad(f"v3 向量段只比同源标量段快 {vratio:.2f}x"
                        f"（< {args.perf_min_ratio}x）：TV={tv} TS={ts} ns")
            if args.baseline:
                if base_has_avxw:
                    skip("v3 对标改动前编译器：baseline 已含 AVXW，"
                         "没有标量对照（同源向量段/标量段判据见上）")
                else:
                    e_vvb = os.path.join(BUILD, "auto_vec_vec_perf_base.elf")
                    okvb, _, _ = build(args.baseline, src_vv, e_vvb)
                    if not okvb:
                        bad("v3 perf baseline 构建失败")
                    else:
                        os.chmod(e_vvb, 0o755)
                        tb, _tbs = parse_tv_ts(run_product(e_vvb, ["bench"]))
                        if tb is None or tb <= 0:
                            bad("v3 perf baseline 运行/解析失败")
                        else:
                            # baseline 的向量段是纯标量（两条语句也会被它标量化），
                            # 所以这里比的是"新向量段 vs 旧标量段"。
                            ratio3 = tb / tv
                            if ratio3 >= args.perf_min_ratio:
                                ok(f"v3 对标改动前编译器：{ratio3:.2f}x"
                                   f"（base TV={tb} ns，new TV={tv} ns）")
                            else:
                                bad(f"v3 只比改动前编译器快 {ratio3:.2f}x"
                                    f"（< {args.perf_min_ratio}x）：base TV={tb} new TV={tv}")
            else:
                skip("未给 --baseline：v3 与改动前编译器的性能 A/B 未验证")

    # ---- 7) PE 路径 ----
    print("== PE 路径（--target win，wine）==")
    e_win = os.path.join(BUILD, "auto_vec_sum.exe")
    okw, _, sew = build(args.qlmc, src_sum, e_win, "win")
    if not okw:
        bad(f"PE 构建失败 {sew[-200:]!r}")
    else:
        rw = run_product(e_win)
        elf_out = out_sum
        if rw is None:
            skip("wine 不可用，PE 运行段跳过")
        elif rw.returncode != 0:
            bad(f"PE 运行 rc={rw.returncode}")
        elif elf_out is not None and rw.stdout.decode("utf-8", "replace") == elf_out:
            ok("PE stdout 与 ELF 逐字节相同")
        else:
            bad("PE stdout 与 ELF 不同")
    # 点积的 PE 半边：单靠 SSE2 编码，PE 也必须与 ELF 逐字节同输出
    e_wdot = os.path.join(BUILD, "auto_vec_dot.exe")
    okwd, _, sew2 = build(args.qlmc, src_dot, e_wdot, "win")
    if not okwd:
        bad(f"点积 PE 构建失败 {sew2[-200:]!r}")
    else:
        rwd = run_product(e_wdot)
        if rwd is None:
            skip("wine 不可用，点积 PE 运行段跳过")
        elif rwd.returncode != 0:
            bad(f"点积 PE 运行 rc={rwd.returncode}")
        elif out_dot is not None and rwd.stdout.decode("utf-8", "replace") == out_dot:
            ok("点积 PE stdout 与 ELF 逐字节相同")
        else:
            bad("点积 PE stdout 与 ELF 不同")
    # v3 的 PE 半边：PE 后端同样走 `OP_AVXW`，输出必须与 ELF 逐字节相同
    e_wvv = os.path.join(BUILD, "auto_vec_vec.exe")
    okwv, _, sewv = build(args.qlmc, src_vv, e_wvv, "win")
    if not okwv:
        bad(f"v3 PE 构建失败 {sewv[-200:]!r}")
    else:
        rwv = run_product(e_wvv)
        if rwv is None:
            skip("wine 不可用，v3 PE 运行段跳过")
        elif rwv.returncode != 0:
            bad(f"v3 PE 运行 rc={rwv.returncode} stderr={rwv.stderr[-160:]!r}")
        elif out_vv is not None and rwv.stdout.decode("utf-8", "replace") == out_vv:
            ok("v3 PE stdout 与 ELF 逐字节相同")
        else:
            bad("v3 PE stdout 与 ELF 不同")

    # ---- 8) --check-opt：OP_AVXV/OP_AVXD 的 use[] 计数自检 ----
    print("== --check-opt（优化期 use[] 自检）==")
    e_co = os.path.join(BUILD, "auto_vec_perf_co.elf")
    okc, _, sec = build(args.qlmc, src_perf, e_co, "elf", ["--check-opt"])
    if not okc:
        bad(f"--check-opt 构建失败：{sec[-300:]!r}")
    else:
        ok("--check-opt 构建通过（OP_AVXV 的读—改—写计数与 _opt_mark 一致）")
    e_cod = os.path.join(BUILD, "auto_vec_dot_co.elf")
    okcd, _, secd = build(args.qlmc, src_dot, e_cod, "elf", ["--check-opt"])
    if not okcd:
        bad(f"点积 --check-opt 构建失败：{secd[-300:]!r}")
    else:
        ok("点积 --check-opt 构建通过（OP_AVXD 的读—改—写计数与 _opt_mark 一致）")
    e_cov = os.path.join(BUILD, "auto_vec_vec_co.elf")
    okcv, _, secv = build(args.qlmc, src_vv, e_cov, "elf", ["--check-opt"])
    if not okcv:
        bad(f"v3 --check-opt 构建失败：{secv[-300:]!r}")
    else:
        ok("v3 --check-opt 构建通过（OP_AVXW 的读—改—写计数与 _opt_mark 一致）")

    print("-" * 56)
    print(f"auto_vec_test: PASS={PASS} FAIL={FAIL} SKIP={SKIP}")
    if FAIL:
        for m in FAILS:
            print("  - " + m)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
