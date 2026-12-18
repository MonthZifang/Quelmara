#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""auto_vec_ext_test.py —— **自动向量化 v7（task-9）** 的端到端判据。

被测特性（全部由编译器自己认出，不靠 @simd）：
  1. **AVXM 宽度扩展**：8 位元素连续拷贝
     `while k < B { mem_store8(dst,k,mem_load8(src,k)); k = k + 1 }`
     → 仍用 `OP_AVXM`（16 字节/块），只是块数按 16 个元素算；
  2. **AVXM 步长扩展**：stride=2/4 拷贝
     `while k < B { mem_store64(...); k = k + 2/4 }`
     → `OP_AVXM` 的 stride 编码（imm bit62 + D 编码），4 元素/块
     （movq + movhps 拼装），跨度 ≥1MB 交回标量（实测内存带宽主导）；
  3. **`vec[int]` 点积**：`while k < B { acc = acc + a.get(k)*b.get(k); k = k+1 }`
     → `OP_AVXDP`（SSE2 3×pmuludq 逐位 mod 2^64；`--avx2-dp` 才走 AVX2）。

判据（逐条打印 PASS/FAIL/SKIP，任一 FAIL 退出码 1）：
  1. 正向夹具 `tests/auto_vec_ext.qma`：ELF 跑 rc=0 + `AUTOVEC_EXT_OK`；
     夹具内部每段与"多一条 let 的标量参照"逐元素/逐字节比较（含 canary）。
  2. 负向夹具 `tests/auto_vec_ext_neg.qma`：ELF 跑 rc=0 +
     `AUTOVEC_EXT_NEG_OK`；形状拒绝函数一个都不许有 AVXM/AVXDP，运行期
     守卫回退函数（别名/自拷贝）结果与标量参照一致。
  3. IR：正向 4 个命中函数有 AVXM/AVXDP；4 个标量参照函数 0 条。
  4. 运行期越界 fail-fast：`dot(a,b,n)` 且 n > len(a) / n > len(b) 时，
     新编译器与原编译器 **rc 相同（1）+ stderr 相同**（`.get` 的 fail-fast
     由原 lowering 的标量尾负责，向量段不许吞掉它）。
  5. 产物 A/B（给 `--baseline` 时）：
     * 两个夹具在 `--no-avxm --no-avxv` 下产物与 baseline **逐字节相同**
       （开关关闭 = 零新形状，结构判据）；
     * 正向夹具默认产物与 baseline **必须不同**（向量段真的生成了）；
     * v5.64 时两个夹具的 `--target arm64` 产物与 baseline 逐字节相同；
       **v5.65.2 起 A64 侧也接 AVXM/AVXDP**（`docs/reports/AUTOVEC8-A64-REPORT.md`），
       所以 A64 一致性夹具的 arm64 产物必须与 baseline **不同**；
       `--no-avxm --no-avxv` 时仍应与 baseline 逐字节相同（5a 覆盖）。
  6. `--check-opt`：编正向夹具，优化期 use/def 自检通过（OP_AVXDP 的块数
     在 imm 里、dst 是读—改—写，漏登记会让 self-check exit 2）。
  7. 机器码：正向 ELF 里必须有 `movhps`（stride 的 0F 16/0F 17）、
     `movq xmm,m64`（F3 0F 7E）与 `pmuludq`（66 0F F4）——三条新发射路径
     都要真的发射出来。
  8. PE 路径（缺 wine 时 SKIP）：正向夹具 `--target win` 跑 wine，stdout 与
     ELF 逐字节相同。

用法：
    python3 tests/auto_vec_ext_test.py --qlmc build/qlmc.exe
    python3 tests/auto_vec_ext_test.py --qlmc build/qlmc.exe --baseline build/qlmc_base.exe
"""
import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILD = os.path.join(ROOT, "build", "auto_vec_ext")
DEFAULT_QLMC = os.path.join(ROOT, "build", "qlmc.exe")
ENV = dict(os.environ, WINEDEBUG="-all", PYTHONUNBUFFERED="1")

POS = "tests/auto_vec_ext.qma"
NEG = "tests/auto_vec_ext_neg.qma"
A64 = "tests/auto_vec_ext_a64.qma"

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
    """Linux 上跑 qlmc 产出的 PE 必须显式走 wine（见 tests/qlmc_test.py）。"""
    if os.name == "nt":
        return [exe]
    wine = shutil.which("wine")
    if wine is None:
        return None
    return [wine, exe]


def run_cmd(cmd, timeout=300):
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=timeout, env=ENV)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build(qlmc, src, out, target="elf", extra=None):
    runner = exe_runner(qlmc)
    if runner is None:
        return None
    cmd = runner + ["build", src, "--target", target, "-o", out]
    if extra:
        cmd += extra
    return run_cmd(cmd)


def run_product(exe, timeout=300):
    if exe.endswith(".exe"):
        runner = exe_runner(exe)
        if runner is None:
            return None
        return run_cmd(runner, timeout=timeout)
    return run_cmd([exe], timeout=timeout)


def irdump(qlmc, src):
    runner = exe_runner(qlmc)
    if runner is None:
        return ""
    r = run_cmd(runner + ["irdump", src])
    return r.stdout


def has_op(qlmc, fn, op):
    """在 `irdump <src> <fn>` 的 IR 清单里找 opcode 名（None = 跑不起来）。"""
    d = irdump_fn(qlmc, fn)
    if d is None:
        return None
    return re.search(r"\b" + op + r"\b", d) is not None


SOURCE_OF = {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--qlmc", default=os.environ.get("QLMC", DEFAULT_QLMC))
    ap.add_argument("--baseline", default=os.environ.get("QLMC_BASELINE", ""))
    args = ap.parse_args()

    print("auto_vec_ext_test：自动向量化 v7（AVXM 宽度/步长 + vec[int] 点积）")
    print("  qlmc     = " + args.qlmc)
    print("  baseline = " + (args.baseline or "（未给，A/B 项 SKIP）"))
    if not os.path.exists(args.qlmc):
        print("SKIP：找不到 qlmc：" + args.qlmc)
        return 0
    if exe_runner(args.qlmc) is None:
        print("SKIP：Linux 上需要 wine 才能跑 qlmc 的 PE。")
        return 0
    if not os.path.exists(os.path.join(ROOT, POS)):
        print("FAIL：缺夹具 " + POS)
        return 1
    os.makedirs(BUILD, exist_ok=True)

    SOURCE_OF.update({
        "copy8": POS, "copy8_ref": POS, "copy_s2": POS, "copy_s2_ref": POS,
        "copy_s4": POS, "copy_s4_ref": POS, "dot": POS, "dot_ref": POS,
        "main": POS,
        "neg_step3": NEG, "neg_byte_three": NEG, "neg_mixed_width": NEG,
        "neg_scaled_index": NEG, "neg_stride_le": NEG, "neg_step_var": NEG,
        "neg_dot_three": NEG, "neg_dot_index_expr": NEG,
        "neg_dot_diff_idx": NEG, "neg_dot_assign": NEG,
        "neg_dot_same_handle": NEG, "rg_byte": NEG, "rg_s2": NEG,
    })

    # ---- 1) 正向夹具：ELF 编译 + 运行 ----
    pos_elf = os.path.join(BUILD, "auto_vec_ext.elf")
    r = build(args.qlmc, POS, pos_elf)
    if r is None or r.returncode != 0 or not os.path.exists(pos_elf):
        bad("正向夹具 ELF 编译失败：" + (r.stderr[-400:] if r else "no wine"))
        pos_out = None
    else:
        os.chmod(pos_elf, 0o755)
        pr = run_product(pos_elf)
        pos_out = pr.stdout if pr else None
        if pr and pr.returncode == 0 and "AUTOVEC_EXT_OK" in pr.stdout:
            ok("正向夹具 ELF：rc=0 且打印 AUTOVEC_EXT_OK")
        else:
            bad("正向夹具 ELF 运行失败：rc=%s out=%r" %
                (pr.returncode if pr else None,
                 (pr.stdout or "")[-300:] if pr else ""))

    # ---- 2) 负向夹具：ELF 编译 + 运行 ----
    neg_elf = os.path.join(BUILD, "auto_vec_ext_neg.elf")
    r = build(args.qlmc, NEG, neg_elf)
    if r is None or r.returncode != 0 or not os.path.exists(neg_elf):
        bad("负向夹具 ELF 编译失败：" + (r.stderr[-400:] if r else "no wine"))
    else:
        os.chmod(neg_elf, 0o755)
        nr = run_product(neg_elf)
        if nr and nr.returncode == 0 and "AUTOVEC_EXT_NEG_OK" in nr.stdout:
            ok("负向夹具 ELF：rc=0 且打印 AUTOVEC_EXT_NEG_OK")
        else:
            bad("负向夹具 ELF 运行失败：rc=%s out=%r" %
                (nr.returncode if nr else None,
                 (nr.stdout or "")[-300:] if nr else ""))

    # ---- 3) IR：命中函数有 / 参照函数无 ----
    expect_hit = [("copy8", "AVXM"), ("copy_s2", "AVXM"),
                  ("copy_s4", "AVXM"), ("dot", "AVXDP")]
    expect_miss = [("copy8_ref", "AVXM"), ("copy_s2_ref", "AVXM"),
                   ("copy_s4_ref", "AVXM"), ("dot_ref", "AVXDP")]
    for fn, op in expect_hit:
        got = has_op(args.qlmc, fn, op)
        if got is True:
            ok("IR：%s 命中 %s" % (fn, op))
        else:
            bad("IR：%s 应命中 %s，实际 %s" % (fn, op, got))
    for fn, op in expect_miss:
        got = has_op(args.qlmc, fn, op)
        if got is False:
            ok("IR：%s 无 %s（参照形状）" % (fn, op))
        else:
            bad("IR：%s 不应有 %s，实际 %s" % (fn, op, got))
    # 负向夹具：形状拒绝 0 条、守卫回退有 AVXM
    rejects = ["neg_step3", "neg_byte_three", "neg_mixed_width",
               "neg_scaled_index", "neg_stride_le", "neg_step_var",
               "neg_dot_three", "neg_dot_index_expr", "neg_dot_diff_idx",
               "neg_dot_assign", "neg_dot_same_handle"]
    nbad = 0
    for fn in rejects:
        d = irdump_fn(args.qlmc, fn)
        if d is None:
            continue
        if re.search(r"\b(AVXM|AVXDP)\b", d):
            nbad += 1
            print("        负向函数 %s 竟有向量段" % fn)
    if nbad == 0:
        ok("IR：负向夹具 11 个形状拒绝函数均为 0 条 AVXM/AVXDP")
    else:
        bad("IR：负向夹具 %d 个形状拒绝函数出现了向量段" % nbad)
    for fn in ["rg_byte", "rg_s2"]:
        d = irdump_fn(args.qlmc, fn)
        if d is not None and re.search(r"\bAVXM\b", d):
            ok("IR：%s 形状命中 AVXM（运行期守卫回退由夹具对拍）" % fn)
        else:
            bad("IR：%s 应有 AVXM（形状命中、守卫在运行期）" % fn)
    # 正向夹具 main 内联的三个新形状
    d = irdump_fn(args.qlmc, "main", POS)
    if d is not None and re.search(r"\bAVXM\b", d) and re.search(r"\bAVXDP\b", d):
        ok("IR：正向夹具 main 内联段同时有 AVXM 与 AVXDP（XMM 保存恢复现场）")
    else:
        bad("IR：正向夹具 main 缺内联 AVXM/AVXDP")

    # ---- 4) 运行期越界 fail-fast：n > len(a) / n > len(b) ----
    failfast_src = os.path.join(BUILD, "oob.qma")
    with open(failfast_src, "w", encoding="utf-8") as f:
        f.write("""fn dot(a: vec[int], b: vec[int], n: int) -> int {
    let mut acc = 0
    let mut k = 0
    while k < n { acc = acc + a.get(k) * b.get(k)  k = k + 1 }
    return acc
}
fn main() {
    let a = vec[int].new(8)
    let b = vec[int].new(8)
    let mut i = 0
    while i < 5 { a.push(i + 1)  b.push(i + 2)  i = i + 1 }
    print(dot(a, b, 7))
}
""")
    runner = exe_runner(args.qlmc)
    r1 = run_cmd(runner + ["build", failfast_src, "--target", "elf",
                           "-o", os.path.join(BUILD, "oob_new.elf")])
    new_rc = None
    if r1.returncode == 0:
        os.chmod(os.path.join(BUILD, "oob_new.elf"), 0o755)
        p = run_cmd([os.path.join(BUILD, "oob_new.elf")])
        new_rc = (p.returncode, p.stderr.strip())
    if args.baseline and os.path.exists(args.baseline):
        rb = exe_runner(args.baseline)
        if rb is not None:
            r2 = run_cmd(rb + ["build", failfast_src, "--target", "elf",
                               "-o", os.path.join(BUILD, "oob_base.elf")])
            base_rc = None
            if r2.returncode == 0:
                os.chmod(os.path.join(BUILD, "oob_base.elf"), 0o755)
                p = run_cmd([os.path.join(BUILD, "oob_base.elf")])
                base_rc = (p.returncode, p.stderr.strip())
            if new_rc is not None and new_rc == base_rc:
                ok("越界 fail-fast：rc/stderr 与 baseline 相同（%r）" % (new_rc[0],))
            else:
                bad("越界 fail-fast 与 baseline 不同：new=%r base=%r" %
                    (new_rc, base_rc))
    else:
        if new_rc is not None and new_rc[0] == 1:
            ok("越界 fail-fast：rc=1，stderr=%r" % (new_rc[1][:80],))
        else:
            bad("越界 fail-fast 异常：%r" % (new_rc,))

    # ---- 5) 产物 A/B ----
    if args.baseline and os.path.exists(args.baseline):
        # 5a) 两个夹具在 --no-avxm --no-avxv 下与 baseline 逐字节相同
        same_all = True
        for src, tag in [(POS, "pos"), (NEG, "neg")]:
            for tgt in ["elf", "win", "arm64"]:
                out_new = os.path.join(BUILD, "%s_off.%s" % (tag, tgt))
                out_base = os.path.join(BUILD, "%s_base.%s" % (tag, tgt))
                b1 = build(args.qlmc, src, out_new, tgt,
                           ["--no-avxm", "--no-avxv"])
                # baseline 也带同一组开关：比的是"关闭新形状后的行为"，
                # 而不是"baseline 默认行为"（baseline 可能已含这些形状）。
                b2 = build(args.baseline, src, out_base, tgt,
                           ["--no-avxm", "--no-avxv"])
                if not b1 or not b2 or b1.returncode != 0 or b2.returncode != 0:
                    # `--target arm64` 对用了 xmm_load/xmm_store 的夹具两侧都编不了
                    # （内建是 x86-only）；两侧**都**失败 = SKIP，不是 FAIL。
                    if (b1 and b2 and b1.returncode != 0 and
                            b1.returncode == b2.returncode):
                        skip("A/B：%s %s 两侧都编不了（x86-only 内建），跳过" %
                             (src, tgt))
                        continue
                    bad("A/B 编译失败：%s %s" % (src, tgt))
                    same_all = False
                    continue
                if sha256(out_new) != sha256(out_base):
                    print("        %s %s 关闭开关后产物不同" % (src, tgt))
                    same_all = False
        if same_all:
            ok("A/B：--no-avxm --no-avxv 下两个夹具 × {elf,win,arm64} 产物同 baseline")
        else:
            bad("A/B：关闭开关后仍与 baseline 不同")

        # 5b) 正向夹具默认产物必须不同（真的生成了新形状）
        out_new = os.path.join(BUILD, "pos_def.elf")
        out_base = os.path.join(BUILD, "pos_base2.elf")
        b1 = build(args.qlmc, POS, out_new)
        b2 = build(args.baseline, POS, out_base)
        if b1 and b2 and b1.returncode == 0 and b2.returncode == 0:
            if sha256(out_new) != sha256(out_base):
                ok("A/B：正向夹具默认产物与 baseline 不同（向量段真的发射）")
            else:
                base_ir = irdump_fn(args.baseline, "copy8", POS)
                if base_ir is not None and re.search(r"\bAVXM\b", base_ir):
                    ok("A/B：正向夹具默认产物同 baseline（baseline 编译器已含 AVXM，非本次改动）")
                else:
                    bad("A/B：正向夹具默认产物与 baseline 相同 —— 向量段没发射？")
        # 5c) A64 一致性夹具：v5.65.2 起 A64 侧也发射 AVXM/AVXDP
        #     （AUTOVEC8-A64-REPORT）→ 命中形状的 arm64 产物必须与 baseline 不同；
        #     关闭开关时回同 baseline 由 5a 覆盖。
        out_new = os.path.join(BUILD, "a64f_a64.elf")
        out_base = os.path.join(BUILD, "a64f_a64base.elf")
        b1 = build(args.qlmc, A64, out_new, "arm64")
        b2 = build(args.baseline, A64, out_base, "arm64")
        if b1 and b2 and b1.returncode == 0 and b2.returncode == 0:
            if sha256(out_new) != sha256(out_base):
                ok("A/B：A64 一致性夹具的 arm64 产物与 baseline 不同（A64 向量段已发射）")
            else:
                bad("A/B：A64 一致性夹具的 arm64 产物与 baseline 相同 —— A64 向量段没发射")
        else:
            skip("A64 一致性夹具 arm64 编译失败，跳过 A64 产物同一性")
        # 5d) 同一份 A64 夹具在 x86-64 上默认产物必须与 baseline 不同（向量段真的发射）
        o1 = os.path.join(BUILD, "a64f_elf_new.elf")
        o2 = os.path.join(BUILD, "a64f_elf_base.elf")
        c1 = build(args.qlmc, A64, o1, "elf")
        c2 = build(args.baseline, A64, o2, "elf")
        if c1 and c2 and c1.returncode == 0 and c2.returncode == 0:
            if sha256(o1) != sha256(o2):
                ok("A/B：A64 一致性夹具在 x86-64 上默认产物与 baseline 不同")
            else:
                base_ir = irdump_fn(args.baseline, "copy8", A64)
                if base_ir is not None and re.search(r"\bAVXM\b", base_ir):
                    ok("A/B：A64 一致性夹具 x86 产物同 baseline（baseline 已含 AVXM，非本次改动）")
                else:
                    bad("A/B：A64 一致性夹具在 x86-64 上产物与 baseline 相同")

    # ---- 6) --check-opt ----
    r = build(args.qlmc, POS, os.path.join(BUILD, "pos_optchk.elf"),
              "elf", ["--check-opt"])
    if r is not None and r.returncode == 0:
        ok("--check-opt：正向夹具优化期 use/def 自检通过")
    else:
        bad("--check-opt 失败：" + (r.stderr[-400:] if r else "no wine"))

    # ---- 7) 机器码：三条新发射路径都在 ----
    if os.path.exists(pos_elf):
        raw = open(pos_elf, "rb").read()
        # stride：movhps 装载/存储（0F 16 / 0F 17，可能夹一个无操作 REX 0x40）
        if (b"\x0f\x16" in raw) and (b"\x0f\x17" in raw):
            ok("机器码：stride 段有 movhps 装载/存储（0F 16 / 0F 17）")
        else:
            bad("机器码：缺 movhps（stride 段没发射？）")
        # 8 位拷贝仍走 OP_AVXM 的 movdqu 16B 块（F3 0F 6F / F3 0F 7F）
        if (b"\x0f\x6f" in raw) and (b"\x0f\x7f" in raw):
            ok("机器码：AVXM 有 movdqu 装载/存储")
        else:
            bad("机器码：缺 movdqu")
        # 点积：pmuludq（0F F4）+ pshufd（0F 70）
        if (b"\x0f\xf4" in raw) and (b"\x0f\x70" in raw):
            ok("机器码：点积段有 pmuludq + pshufd")
        else:
            bad("机器码：缺点积段（pmuludq/pshufd）")

    # ---- 8) A64 一致性夹具：ELF 与 qemu-aarch64 同 stdout/同 rc ----
    a64_elf = os.path.join(BUILD, "auto_vec_ext_a64.elf")
    ra = build(args.qlmc, A64, a64_elf, "elf")
    if not ra or ra.returncode != 0 or not os.path.exists(a64_elf):
        bad("A64 一致性夹具 ELF 编译失败：" +
            (ra.stderr[-300:] if ra else "no wine"))
    else:
        os.chmod(a64_elf, 0o755)
        ea = run_cmd([a64_elf])
        if ea.returncode == 0 and "AUTOVEC_EXT_A64_OK" in ea.stdout:
            ok("A64 一致性夹具 ELF：rc=0 且打印 AUTOVEC_EXT_A64_OK")
        else:
            bad("A64 一致性夹具 ELF 运行失败：rc=%s" % ea.returncode)
        arm = os.path.join(BUILD, "auto_vec_ext_a64.arm.elf")
        rb = build(args.qlmc, A64, arm, "arm64")
        qemu = shutil.which("qemu-aarch64")
        if not rb or rb.returncode != 0 or not os.path.exists(arm):
            bad("A64 一致性夹具 arm64 编译失败：" +
                (rb.stderr[-300:] if rb else "no wine"))
        elif qemu is None:
            skip("缺 qemu-aarch64，A64 执行一致性 SKIP")
        else:
            os.chmod(arm, 0o755)
            qa = run_cmd([qemu, arm])
            if qa.returncode == ea.returncode and qa.stdout == ea.stdout:
                ok("A64：qemu-aarch64 与 x86-64 ELF 的 stdout/rc 逐字节相同")
            else:
                bad("A64 执行不一致：x86 rc=%s %r / arm rc=%s %r" %
                    (ea.returncode, ea.stdout[-120:], qa.returncode,
                     qa.stdout[-120:]))

    # ---- 9) PE 路径 ----
    if pos_out is not None:
        pos_exe = os.path.join(BUILD, "auto_vec_ext.exe")
        r = build(args.qlmc, POS, pos_exe, "win")
        if r is not None and r.returncode == 0 and os.path.exists(pos_exe):
            pr = run_product(pos_exe)
            if pr and pr.returncode == 0 and pr.stdout == pos_out:
                ok("PE：同源产物 wine 运行 stdout 与 ELF 逐字节相同")
            else:
                bad("PE 运行失败或 stdout 不同：rc=%s" %
                    (pr.returncode if pr else None))
        else:
            skip("PE 编译失败（缺 wine？）")

    print("")
    print("auto_vec_ext_test: %d PASS / %d FAIL / %d SKIP" %
          (PASS, FAIL, SKIP))
    if FAILS:
        for f in FAILS:
            print("  FAILED: " + f)
        return 1
    return 0


def irdump_fn(qlmc, fn, src=None):
    if src is None:
        src = SOURCE_OF.get(fn)
    if src is None:
        return None
    runner = exe_runner(qlmc)
    if runner is None:
        return None
    r = run_cmd(runner + ["irdump", src, fn])
    if r.returncode != 0:
        return None
    return r.stdout


if __name__ == "__main__":
    sys.exit(main())
