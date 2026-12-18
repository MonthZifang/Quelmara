#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""auto_vec_a64_test.py —— **自动向量化 v4**：AArch64/NEON 判据（task-118）

被测特性（v5.62 起，`bootstrap/qlmc/qlmc.qma`）：
  * `OP_AVXV`（字面量界定长 `[N]int` 归约）在 A64 上发射 NEON
    8 元素/轮主循环（`ldr q17` + `add v16.2d,v16.2d,v17.2d` ×4）+
    `cnt%8==4` 余块 + `addp d16,v16.2d` 横向求和；
  * `OP_AVXW`（`while k < B { acc += v.get(k)  k += 1 }`，B 运行期）在 A64 上
    用同一个 NEON 主循环，块数从 vreg 读（守卫已在 lowering 期算好）；
  * `OP_AVXD`（int64 点积）在 A64 上发射 **4 对/轮展开标量**——NEON 没有
    64×64→64 向量乘（`umull` 只做 32×32→64），32 位拆项每 2 元素要 ~15 条
    ＞标量，故如实选择展开标量（报告 §未覆盖边界说明取舍）。
  * **v8（v5.65.2）新接**：`OP_AVXM`（连续 8B / 8 位元素 / stride=2,4 拷贝）
    在 A64 上发射 `ldr q/str q` 16 B 主循环或 4 qword/块；`OP_AVXDP`
    （`vec[int]` 运行期上界点积）在 A64 上发射 4 对/轮展开标量。
    对应 `docs/reports/AUTOVEC8-A64-REPORT.md`。

判据（逐条真实输出，不假绿）：
  1. IR：arm64 target 的 irdump 里 `sum_full`/`mul_full`/`dot_full`/vec 归约
     分别出现 `AVXV`/`AVXD`/`AVXW`；非匹配夹具一个都不许有；
  2. 机器码：A64 产物里必须找到 NEON 编码（`ldr q`=3DC00000 家族、
     `add v?.2d`=4EE08400 家族、`addp d?,v?.2d`=5EF1B800 家族、
     `eor v?.16b`=6E201C00 家族）；点积产物里必须有 `mul x`=9B007C00 家族；
  3. 执行级：同一夹具 `--target elf`（x86-64 原生）与 `--target arm64`
     （qemu-aarch64）的 stdout/rc **逐字节相同**，夹具内建"向量段 vs 变量上界
     标量段"的 assert；多种 span（4/5/8/9/12/13/16/17/28/29/30/31/32/33）
     与 vec 运行期上界（0..1/7/8/9/12/16/17/37，非零起点、空循环）全过；
  4. 失败方向：非匹配形状（变量上界 for、减法归约、三条语句的 while）
     A64 产物与 baseline 逐字节相同、IR 无 AVX*；
  5. 运行期 fail-fast：负起点 / B>len(v) / k0>0 且 B>len(v) 三种越界形态，
     x86 ELF 与 A64(qemu) 的 rc=1 + stderr/stdout 逐字节相同（与 baseline
     A64 产物也同文）；
  6. x86-64 回归：正例夹具的 ELF/PE 产物与 baseline 逐字节相同（本改动只在
     A64 分支），A64 正例产物与 baseline 不同（NEON 段确实生成）；
  7. 缺 qemu-aarch64 时执行级判据 SKIP（写明原因），编译/IR/机器码判据照跑。
  8. v8 判据：`av8_copy` 的 `copy_vec/copy8/stride2/stride4` 在 arm64 IR 里
     必须出现 `AVXM`、产物必须有 `ldr q`+`str q`、重叠区间回退与哨兵不变；
     `av8_dot` 的 `dot_vec` 必须出现 `AVXDP`、产物 `mul` ≥ 4；
     两夹具 x86 ELF/PE 产物同 baseline，A64 产物与 baseline 不同，
     `--no-avxm --no-avxv` 时 A64 产物逐字节回同 baseline。

用法：
    python3 tests/auto_vec_a64_test.py --qlmc build/qlmc.exe \
        --baseline build/qlmc_base.exe
    python3 tests/auto_vec_a64_test.py --no-qemu          # 只做静态判据

退出码：0 = 无 FAIL（允许 SKIP）；1 = 有 FAIL。
"""
import argparse
import hashlib
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILD = os.path.join(ROOT, "build", "auto_vec_a64")
DEFAULT_QLMC = os.path.join(ROOT, "build", "qlmc.exe")
ENV = dict(os.environ, WINEDEBUG="-all")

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
    return subprocess.run(cmd, cwd=ROOT, capture_output=True, timeout=timeout,
                          env=ENV)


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


def run_native(exe):
    try:
        os.chmod(exe, 0o755)
    except OSError:
        pass
    try:
        return subprocess.run([exe], cwd=ROOT, capture_output=True, timeout=300,
                              env=ENV)
    except subprocess.TimeoutExpired:
        return None


def qemu_bin():
    return shutil.which("qemu-aarch64") or shutil.which("qemu-aarch64-static")


def run_a64(exe):
    qemu = qemu_bin()
    if qemu is None:
        return None
    try:
        os.chmod(exe, 0o755)
    except OSError:
        pass
    try:
        return subprocess.run([qemu, exe], cwd=ROOT, capture_output=True,
                              timeout=300, env=ENV)
    except subprocess.TimeoutExpired:
        return None


def irdump_text(compiler, src, fn, target="arm64"):
    runner = exe_runner(compiler)
    if runner is None:
        return None
    try:
        r = run(runner + ["irdump", src, fn, "--target", target], timeout=300)
    except subprocess.TimeoutExpired:
        return None
    if r.returncode != 0:
        return None
    return r.stdout.decode("utf-8", "replace")


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def a64_words(path):
    """按 4 字节对齐取指令字（A64 定长；ELF 代码在文件里 4 字节对齐）。"""
    with open(path, "rb") as f:
        d = f.read()
    return [int.from_bytes(d[i:i + 4], "little") for i in range(0, len(d) - 3, 4)]


def a64_neon_counts(path):
    """数 A64 产物里的 NEON / 点积指令家族（编码见 docs/reports/AUTOVEC4-REPORT.md）。"""
    c = {"ldr_q": 0, "str_q": 0, "add_2d": 0, "addp": 0, "eor_q": 0, "mul": 0}
    for w in a64_words(path):
        if (w & 0xFFC00000) == 0x3DC00000:
            c["ldr_q"] += 1
        elif (w & 0xFFC00000) == 0x3D800000:
            c["str_q"] += 1
        elif (w & 0xFFE0FC00) == 0x4EE08400:
            c["add_2d"] += 1
        elif (w & 0xFFFFFC00) == 0x5EF1B800:
            c["addp"] += 1
        elif (w & 0xFFE0FC00) == 0x6E201C00:
            c["eor_q"] += 1
        elif (w & 0xFFE0FC00) == 0x9B007C00:
            c["mul"] += 1
    return c


# ---------------------------------------------------------------------------
# 夹具源码（内嵌；生成到 build/ 目录，不新增 tests/*.qma，避免动 check_cases
# 的 105/108 棘轮。所有 assert 的参照值都由标量路径/实测常数给出。）
# ---------------------------------------------------------------------------

SUM_SRC = r'''
module av4_sum

fn sum_full(a: [16]int) -> int {
    let mut s = 0
    for i in 0..16 { s = s + a[i] }
    return s
}

fn sum_range(a: [24]int) -> int {
    let mut s = 7
    for i in 5..21 { s += a[i] }
    return s
}

fn sum_small(a: [8]int) -> int {
    let mut s = 0
    for i in 2..6 { s = s + a[i] }
    return s
}

fn sum_odd(a: [30]int) -> int {
    let mut s = 0
    for i in 0..29 { s = s + a[i] }
    return s
}

fn mul_full(a: [16]int) -> int {
    let mut s = 0
    for i in 0..16 { s = s + a[i] * 3 }
    return s
}

fn mul_neg(a: [16]int) -> int {
    let mut s = 1
    for i in 0..16 { s = s + a[i] * -13 }
    return s
}

fn mul3_ref(a: [16]int, n: int) -> int {
    let mut s = 0
    let mut i = 0
    while i < n {
        s = s + a[i] * 3
        i = i + 1
    }
    return s
}

fn sum_ref(a: [16]int, n: int) -> int {
    let mut s = 0
    let mut i = 0
    while i < n {
        s = s + a[i]
        i = i + 1
    }
    return s
}

fn mul_ref(a: [16]int, n: int) -> int {
    let mut s = 1
    let mut i = 0
    while i < n {
        s = s + a[i] * -13
        i = i + 1
    }
    return s
}

fn sum_range_ref(a: [24]int) -> int {
    let mut s = 7
    let mut i = 5
    while i < 21 {
        s += a[i]
        i = i + 1
    }
    return s
}

fn sum_odd_ref(a: [30]int) -> int {
    let mut s = 0
    let mut i = 0
    while i < 29 {
        s = s + a[i]
        i = i + 1
    }
    return s
}

fn main() {
    let a = [4294967296, 3, -5, 7, -9, 11, -13, 17, -19, 23, -29, 31, -37, 41, -43, 47]
    assert(sum_full(a) == sum_ref(a, 16), "sum_full")
    assert(mul_full(a) == mul3_ref(a, 16), "mul_full")
    assert(mul_neg(a) == mul_ref(a, 16), "mul_neg")
    let b = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24]
    assert(sum_range(b) == sum_range_ref(b), "sum_range")
    let c = [2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37, 41, 43, 47, 53, 59, 61, 67, 71, 73, 79, 83, 89, 97, 101, 103, 107, 109, 113]
    assert(sum_odd(c) == sum_odd_ref(c), "sum_odd")
    let d = [5, 7, 11, 13, 17, 19, 23, 29]
    assert(sum_small(d) == 60, "sum_small")
    print(sum_full(a))
    print(mul_full(a))
    print(mul_neg(a))
    print(sum_range(b))
    print(sum_odd(c))
    print(sum_small(d))
    print("AUTOVEC_A64_SUM_OK")
}
'''

DOT_SRC = r'''
module av4_dot

fn dot_full(a: [16]int, b: [16]int) -> int {
    let mut s = 0
    for i in 0..16 { s = s + a[i] * b[i] }
    return s
}

fn dot_range(a: [24]int, b: [24]int) -> int {
    let mut s = 7
    for i in 5..21 { s += b[i] * a[i] }
    return s
}

fn dot_small(a: [8]int, b: [8]int) -> int {
    let mut s = 0
    for i in 2..6 { s = s + a[i] * b[i] }
    return s
}

fn dot_odd(a: [13]int, b: [13]int) -> int {
    let mut s = 0
    for i in 0..13 { s = s + a[i] * b[i] }
    return s
}

fn dot_mixed(a: [12]int, b: [16]int) -> int {
    let mut s = -1
    for i in 4..11 { s = s + a[i] * b[i] }
    return s
}

fn dot_ref(a: [16]int, b: [16]int, n: int) -> int {
    let mut s = 0
    let mut i = 0
    while i < n {
        s = s + a[i] * b[i]
        i = i + 1
    }
    return s
}

fn main() {
    let a = [4294967296, 3, -5, 7, -9, 11, -13, 17, -19, 23, -29, 31, -37, 41, -43, 47]
    let b = [4294967297, -2, 4, -6, 8, -10, 12, -14, 16, -18, 20, -22, 24, -26, 28, -30]
    assert(dot_full(a, b) == dot_ref(a, b, 16), "dot_full")
    let c = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24]
    let d = [24, 23, 22, 21, 20, 19, 18, 17, 16, 15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1]
    assert(dot_range(c, d) == 2151, "dot_range")
    let e = [5, 7, 11, 13, 17, 19, 23, 29]
    let f = [2, 3, 5, 7, 11, 13, 17, 19]
    assert(dot_small(e, f) == 580, "dot_small")
    let g = [1, -2, 3, -4, 5, -6, 7, -8, 9, -10, 11, -12, 13]
    let h = [13, 12, -11, 10, -9, 8, -7, 6, -5, 4, -3, 2, -1]
    assert(dot_odd(g, h) == -429, "dot_odd")
    let i1 = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]
    let i2 = [1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 2, 2, 2, 2]
    assert(dot_mixed(i1, i2) == 55, "dot_mixed")
    print(dot_full(a, b))
    print(dot_range(c, d))
    print(dot_small(e, f))
    print(dot_odd(g, h))
    print(dot_mixed(i1, i2))
    print("AUTOVEC_A64_DOT_OK")
}
'''

VEC_SRC = r'''
module av4_vec

fn sum_all(v: vec[int], n: int) -> int {
    let mut acc = 0
    let mut k = 0
    while k < n {
        acc = acc + v.get(k)
        k = k + 1
    }
    assert(k == n, "k terminal (sum_all)")
    return acc
}

fn sum_scalar(v: vec[int], n: int) -> int {
    let mut acc = 0
    let mut k = 0
    let mut zz = 0
    while k < n {
        acc = acc + v.get(k)
        k = k + 1
        zz = zz
    }
    return acc
}

fn sum_from(v: vec[int], k0: int, n: int) -> int {
    let mut acc = 100
    let mut k = k0
    while k < n {
        acc = acc + v.get(k)
        k = k + 1
    }
    return acc
}

fn sum_from_scalar(v: vec[int], k0: int, n: int) -> int {
    let mut acc = 100
    let mut k = k0
    let mut zz = 0
    while k < n {
        acc = acc + v.get(k)
        k = k + 1
        zz = zz
    }
    return acc
}

fn main() {
    let mut v = vec[int].new(8)
    let mut i = 0
    while i < 40 {
        v.push(i * 7 - 11)
        i = i + 1
    }
    assert(sum_all(v, 40) == sum_scalar(v, 40), "n=40")
    assert(sum_all(v, 7) == sum_scalar(v, 7), "n=7")
    assert(sum_all(v, 8) == sum_scalar(v, 8), "n=8")
    assert(sum_all(v, 0) == 0, "n=0")
    assert(sum_all(v, 1) == sum_scalar(v, 1), "n=1")
    assert(sum_from(v, 3, 37) == sum_from_scalar(v, 3, 37), "from 3")
    assert(sum_from(v, 5, 9) == sum_from_scalar(v, 5, 9), "from 5 small")
    assert(sum_from(v, 10, 10) == 100, "empty from 10")
    assert(sum_from(v, 12, 10) == 100, "empty from 12 > n")
    print(sum_all(v, 40))
    print(sum_all(v, 7))
    print(sum_from(v, 3, 37))
    print("AUTOVEC_A64_VEC_OK")
}
'''

NEG_SRC = r'''
module av4_neg

fn sum_var(a: [16]int, n: int) -> int {
    let mut s = 0
    for i in 0..n { s = s + a[i] }
    return s
}

fn sub_loop(a: [16]int) -> int {
    let mut s = 0
    for i in 0..16 { s = s - a[i] }
    return s
}

fn vec_three(v: vec[int], n: int) -> int {
    let mut acc = 0
    let mut k = 0
    let mut zz = 0
    while k < n {
        acc = acc + v.get(k)
        k = k + 1
        zz = zz
    }
    return acc
}

fn main() {
    let a = [1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16]
    let mut v = vec[int].new(8)
    let mut i = 0
    while i < 16 {
        v.push(i + 1)
        i = i + 1
    }
    print(sum_var(a, 16))
    print(sub_loop(a))
    print(vec_three(v, 16))
}
'''

FAILFAST_SRC = r'''
module av4_failfast

fn main() {
    let mut v = vec[int].new(8)
    let mut i = 0
    while i < 8 {
        v.push(i * 3 + 1)
        i = i + 1
    }
    let mut acc = 0
    let mut k = 0
    MODE_BODY
    print(acc)
}
'''

COPY_A64_SRC = r'''
module av8_copy

fn copy_vec(dst: int, src: int, b: int) -> int {
    let mut k = 0
    while k < b {
        mem_store64(dst, k, mem_load64(src, k))
        k = k + 1
    }
    return k
}

fn copy_ref(dst: int, src: int, b: int) -> int {
    let mut k = 0
    let mut zz = 0
    while k < b {
        mem_store64(dst, k, mem_load64(src, k))
        k = k + 1
        zz = zz
    }
    return k
}

fn copy8(dst: int, src: int, b: int) -> int {
    let mut k = 0
    while k < b {
        mem_store8(dst, k, mem_load8(src, k))
        k = k + 1
    }
    return k
}

fn stride2(dst: int, src: int, b: int) -> int {
    let mut k = 0
    while k < b {
        mem_store64(dst, k, mem_load64(src, k))
        k = k + 2
    }
    return k
}

fn stride4(dst: int, src: int, b: int) -> int {
    let mut k = 0
    while k < b {
        mem_store64(dst, k, mem_load64(src, k))
        k = k + 4
    }
    return k
}

fn fill64(p: int, n: int) {
    let mut i = 0
    while i < n { mem_store64(p, i, i * 37 - 11)  i = i + 1 }
}

fn fill8(p: int, n: int) {
    let mut i = 0
    while i < n { mem_store8(p, i, (i * 29 + 7) & 255)  i = i + 1 }
}

fn sent64(p: int, n: int) {
    let mut i = 0
    while i < n { mem_store64(p, i, 0 - 1)  i = i + 1 }
}

fn diff64(a: int, b: int, n: int) -> int {
    let mut i = 0
    let mut d = 0
    while i < n { if mem_load64(a, i) != mem_load64(b, i) { d = d + 1 }  i = i + 1 }
    return d
}

fn diff8(a: int, b: int, n: int) -> int {
    let mut i = 0
    let mut d = 0
    while i < n { if mem_load8(a, i) != mem_load8(b, i) { d = d + 1 }  i = i + 1 }
    return d
}

fn main() {
    // 1) 连续 8 字节元素拷贝（AVXM 连续，16 B/块）
    let n = 40
    let s = mem_alloc(n * 8 + 128)
    let d = mem_alloc(n * 8 + 128)
    let r = mem_alloc(n * 8 + 128)
    fill64(s, n)
    sent64(d, n + 16)
    sent64(r, n + 16)
    copy_vec(d, s, n)
    copy_ref(r, s, n)
    print(diff64(d, r, n))
    print(diff64(d, s, n))
    print(mem_load64(d, n))
    print(mem_load64(d, n + 15))
    // 2) 8 位元素连续拷贝（AVXM 16 元素/块）
    let n8 = 80
    let s8 = mem_alloc(n8 + 64)
    let d8 = mem_alloc(n8 + 64)
    fill8(s8, n8)
    let mut i = 0
    while i < n8 + 64 { mem_store8(d8, i, 0xA5)  i = i + 1 }
    copy8(d8, s8, n8)
    print(diff8(d8, s8, n8))
    print(mem_load8(d8, n8))
    // 3) stride=2 / stride=4（4 元素/块，偏移 0/D*8/2D*8/3D*8）
    let s2 = mem_alloc(n * 8 + 256)
    let d2 = mem_alloc(n * 8 + 256)
    fill64(s2, n)
    sent64(d2, n + 32)
    stride2(d2, s2, n)
    let mut b2 = 0
    let mut j = 0
    while j < 20 {
        if mem_load64(d2, j * 2) != mem_load64(s2, j * 2) { b2 = b2 + 1 }
        j = j + 1
    }
    print(b2)
    let s4 = mem_alloc(n * 8 + 256)
    let d4 = mem_alloc(n * 8 + 256)
    fill64(s4, n)
    sent64(d4, n + 32)
    stride4(d4, s4, n)
    let mut b4 = 0
    let mut q = 0
    while q < 10 {
        if mem_load64(d4, q * 4) != mem_load64(s4, q * 4) { b4 = b4 + 1 }
        q = q + 1
    }
    print(b4)
    // 4) 区间重叠 → 守卫交回标量；与标量参照结果必须逐字节一致
    let nb = 64
    let o1 = mem_alloc(nb * 8 + 128)
    let o2 = mem_alloc(nb * 8 + 128)
    fill64(o1, nb)
    let mut z = 0
    while z < nb { mem_store64(o2, z, mem_load64(o1, z))  z = z + 1 }
    copy_vec(o1 + 8, o1, nb - 8)
    copy_ref(o2 + 8, o2, nb - 8)
    print(diff64(o1, o2, nb))
    print("AUTOVEC8_COPY_OK")
}
'''

DOTV_A64_SRC = r'''
module av8_dot

fn dot_vec(v: vec[int], w: vec[int], k0: int, n: int) -> int {
    let mut acc = 0
    let mut k = k0
    while k < n {
        acc = acc + v.get(k) * w.get(k)
        k = k + 1
    }
    return acc
}

fn dot_ref(v: vec[int], w: vec[int], k0: int, n: int) -> int {
    let mut acc = 0
    let mut k = k0
    let mut zz = 0
    while k < n {
        acc = acc + v.get(k) * w.get(k)
        k = k + 1
        zz = zz
    }
    return acc
}

fn main() {
    let mut a = vec[int].new(8)
    let mut b = vec[int].new(8)
    let mut i = 0
    while i < 64 {
        a.push(i * 7 - 11)
        b.push(i * 13 + 5)
        i = i + 1
    }
    assert(dot_vec(a, b, 0, 64) == dot_ref(a, b, 0, 64), "k0=0 n=64")
    assert(dot_vec(a, b, 3, 61) == dot_ref(a, b, 3, 61), "k0=3 tail 2")
    assert(dot_vec(a, b, 5, 9) == dot_ref(a, b, 5, 9), "small")
    assert(dot_vec(a, b, 10, 10) == 0, "empty")
    print(dot_vec(a, b, 0, 64))
    print(dot_vec(a, b, 3, 61))
    print(dot_vec(a, b, 5, 9))
    print("AUTOVEC8_DOT_OK")
}
'''


def _sizes_src():
    sizes = (4, 5, 8, 9, 12, 13, 16, 17, 28, 29, 30, 31, 32, 33)
    lines = ["module av4_sizes", ""]
    for n in sizes:
        lines += [
            f"fn sum_{n}(a: [{n}]int) -> int {{",
            "    let mut s = 0",
            f"    for i in 0..{n} {{ s = s + a[i] }}",
            "    return s",
            "}",
            "",
            f"fn ref_{n}(a: [{n}]int) -> int {{",
            "    let mut s = 0",
            "    let mut i = 0",
            f"    while i < {n} {{",
            "        s = s + a[i]",
            "        i = i + 1",
            "    }",
            "    return s",
            "}",
            "",
        ]
    lines.append("fn main() {")
    for n in sizes:
        vals = ", ".join(str((i * 37 - 11) if i % 3 else (i * 5 - 7)) for i in range(n))
        lines.append(f"    let a{n} = [{vals}]")
        lines.append(f'    assert(sum_{n}(a{n}) == ref_{n}(a{n}), "sum_{n}")')
    lines.append('    print("AUTOVEC_A64_SIZES_OK")')
    lines.append("}")
    return "\n".join(lines) + "\n"


def _vecsizes_src():
    pairs = [(0, 8), (0, 9), (0, 12), (0, 16), (0, 17), (3, 8), (3, 37),
             (5, 9), (7, 15), (8, 8), (8, 20), (0, 1), (2, 2), (0, 0)]
    lines = [
        "module av4_vecsizes", "",
        "fn sum_v(v: vec[int], k0: int, n: int) -> int {",
        "    let mut acc = 0",
        "    let mut k = k0",
        "    while k < n {",
        "        acc = acc + v.get(k)",
        "        k = k + 1",
        "    }",
        "    return acc",
        "}",
        "fn ref_v(v: vec[int], k0: int, n: int) -> int {",
        "    let mut acc = 0",
        "    let mut k = k0",
        "    let mut zz = 0",
        "    while k < n {",
        "        acc = acc + v.get(k)",
        "        k = k + 1",
        "        zz = zz",
        "    }",
        "    return acc",
        "}",
        "",
        "fn main() {",
        "    let mut v = vec[int].new(8)",
        "    let mut i = 0",
        "    while i < 64 {",
        "        v.push(i * 13 - 29)",
        "        i = i + 1",
        "    }",
    ]
    for k0, n in pairs:
        lines.append(f'    assert(sum_v(v, {k0}, {n}) == ref_v(v, {k0}, {n}), "v {k0} {n}")')
    lines.append('    print("AUTOVEC_A64_VECSIZES_OK")')
    lines.append("}")
    return "\n".join(lines) + "\n"


def _write(name, text):
    path = os.path.join(BUILD, name)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def _has_a64_vector(path):
    c = a64_neon_counts(path)
    return c["ldr_q"] > 0 and c["add_2d"] > 0 and c["addp"] > 0


def check_vector_fixture(tag, src, ir_fn, ir_op, marker, want_mul=False,
                         want_neon=True):
    """正例：编译/IR/NEON 编码/执行级/x86 A/B/A64 与 baseline 不同。"""
    print(f"== 正例 {tag} ==")
    elf = os.path.join(BUILD, tag + ".x86.elf")
    a64 = os.path.join(BUILD, tag + ".a64.elf")
    oke, _, see = build(args.qlmc, src, elf, "elf")
    oka, _, sea = build(args.qlmc, src, a64, "arm64")
    if not oke:
        bad(f"{tag}: x86 构建失败 {see[-200:]!r}")
        return
    if not oka:
        bad(f"{tag}: arm64 构建失败 {sea[-200:]!r}")
        return
    # IR
    txt = irdump_text(args.qlmc, src, ir_fn)
    if txt is None:
        bad(f"{tag}: irdump {ir_fn} (arm64) 失败")
    elif ir_op not in txt:
        bad(f"{tag}: IR 缺 {ir_op}")
    else:
        ok(f"{tag}: IR {ir_fn} 有 {ir_op}")
    # 机器码
    c = a64_neon_counts(a64)
    if not want_neon:
        ok(f"{tag}: 点积走展开标量（无 NEON，见 docs/reports/AUTOVEC4-REPORT.md §未覆盖边界）")
    elif c["ldr_q"] > 0 and c["add_2d"] > 0 and c["addp"] > 0:
        ok(f"{tag}: NEON 编码 ldr_q={c['ldr_q']} add_2d={c['add_2d']} "
           f"addp={c['addp']} eor={c['eor_q']}")
    else:
        bad(f"{tag}: A64 产物缺 NEON 编码 {c}")
    if want_mul:
        if c["mul"] > 0:
            ok(f"{tag}: A64 点积展开标量 mul={c['mul']}")
        else:
            bad(f"{tag}: A64 点积产物没有 mul")
    # 执行级
    qemu = None if args.no_qemu else qemu_bin()
    re_ = run_native(elf)
    if re_ is None or re_.returncode != 0:
        bad(f"{tag}: x86 ELF 运行失败 rc={None if re_ is None else re_.returncode}"
            f" {b'' if re_ is None else re_.stderr[-160:]!r}")
    elif marker.encode() not in re_.stdout:
        bad(f"{tag}: x86 stdout 缺标记 {marker}")
    else:
        ok(f"{tag}: x86 ELF rc=0 且夹具内建 assert 全过（{marker}）")
    if qemu is None:
        skip(f"{tag}: 无 qemu-aarch64（或 --no-qemu），A64 执行级跳过")
    else:
        ra = run_a64(a64)
        if ra is None or ra.returncode != 0:
            bad(f"{tag}: A64(qemu) 运行失败 rc={None if ra is None else ra.returncode}"
                f" {b'' if ra is None else ra.stderr[-160:]!r}")
        elif re_ is not None and ra.stdout != re_.stdout:
            bad(f"{tag}: A64(qemu) stdout 与 x86 ELF 不同")
        elif marker.encode() not in ra.stdout:
            bad(f"{tag}: A64 stdout 缺标记 {marker}")
        else:
            ok(f"{tag}: A64(qemu) stdout 与 x86 ELF 逐字节相同"
               f"（{len(ra.stdout)} 字节，rc=0）")
    # A/B（baseline 可选）
    if not args.baseline:
        skip(f"{tag}: 未给 --baseline，产物 A/B 跳过")
        return
    base_a64 = os.path.join(BUILD, tag + ".a64.base")
    base_elf = os.path.join(BUILD, tag + ".x86.base")
    okb1, _, _ = build(args.baseline, src, base_a64, "arm64")
    okb2, _, _ = build(args.baseline, src, base_elf, "elf")
    if not (okb1 and okb2):
        bad(f"{tag}: baseline 构建失败")
        return
    if sha256(elf) == sha256(base_elf):
        ok(f"{tag}: x86-64 ELF 产物与 baseline 逐字节相同（本改动 x86 零影响）")
    else:
        bad(f"{tag}: x86-64 ELF 产物与 baseline 不同")
    if sha256(a64) == sha256(base_a64):
        # baseline 可能已经包含旧的 A64 向量段（例如 AVXD 用展开标量，没有
        # NEON 编码；用 mul 计数认它），此时"产物相同"是正确结果。
        if want_mul and a64_neon_counts(base_a64)["mul"] > 0:
            ok(f"{tag}: arm64 产物与 baseline 逐字节相同（baseline 已含点积展开标量）")
        elif _has_a64_vector(base_a64):
            ok(f"{tag}: arm64 产物与 baseline 逐字节相同（baseline 已含 NEON 段）")
        else:
            bad(f"{tag}: arm64 产物与 baseline 相同 —— NEON 向量段没生成")
    else:
        ok(f"{tag}: arm64 产物与 baseline 不同（NEON 向量段确实生成）")
    # PE 产物 A/B（x86 回归）
    pe = os.path.join(BUILD, tag + ".x86.exe")
    peb = os.path.join(BUILD, tag + ".x86.base.exe")
    okp1, _, _ = build(args.qlmc, src, pe, "win")
    okp2, _, _ = build(args.baseline, src, peb, "win")
    if okp1 and okp2:
        if sha256(pe) == sha256(peb):
            ok(f"{tag}: x86-64 PE 产物与 baseline 逐字节相同")
        else:
            bad(f"{tag}: x86-64 PE 产物与 baseline 不同")
    else:
        skip(f"{tag}: PE 构建不可用，PE A/B 跳过")


def check_sizes(src, marker):
    print("== 多 span 覆盖（4/5/8/9/12/13/16/17/28/29/30/31/32/33）==")
    elf = os.path.join(BUILD, "sizes.x86.elf")
    a64 = os.path.join(BUILD, "sizes.a64.elf")
    oke, _, see = build(args.qlmc, src, elf, "elf")
    oka, _, sea = build(args.qlmc, src, a64, "arm64")
    if not (oke and oka):
        bad(f"多 span: 构建失败 {see[-160:]!r} {sea[-160:]!r}")
        return
    re_ = run_native(elf)
    if re_ is None or re_.returncode != 0 or marker.encode() not in re_.stdout:
        bad(f"多 span: x86 运行失败/缺标记 rc={None if re_ is None else re_.returncode}")
        return
    if qemu_bin() is None or args.no_qemu:
        skip("多 span: 无 qemu-aarch64，A64 执行级跳过")
        return
    ra = run_a64(a64)
    if ra is None or ra.returncode != 0:
        bad(f"多 span: A64(qemu) 运行失败 rc={None if ra is None else ra.returncode}")
    elif ra.stdout != re_.stdout:
        bad("多 span: A64(qemu) stdout 与 x86 ELF 不同")
    else:
        c = a64_neon_counts(a64)
        ok(f"多 span: A64 stdout 与 x86 相同，NEON add_2d={c['add_2d']} "
           f"addp={c['addp']}")


def check_vecsizes(src, marker):
    print("== vec 运行期上界覆盖（非零起点/空循环/各种尾）==")
    elf = os.path.join(BUILD, "vecsizes.x86.elf")
    a64 = os.path.join(BUILD, "vecsizes.a64.elf")
    oke, _, see = build(args.qlmc, src, elf, "elf")
    oka, _, sea = build(args.qlmc, src, a64, "arm64")
    if not (oke and oka):
        bad(f"vec 上界: 构建失败 {see[-160:]!r} {sea[-160:]!r}")
        return
    re_ = run_native(elf)
    if re_ is None or re_.returncode != 0 or marker.encode() not in re_.stdout:
        bad(f"vec 上界: x86 运行失败/缺标记 rc={None if re_ is None else re_.returncode}")
        return
    if qemu_bin() is None or args.no_qemu:
        skip("vec 上界: 无 qemu-aarch64，A64 执行级跳过")
        return
    ra = run_a64(a64)
    if ra is None or ra.returncode != 0:
        bad(f"vec 上界: A64(qemu) 运行失败 rc={None if ra is None else ra.returncode}")
    elif ra.stdout != re_.stdout:
        bad("vec 上界: A64(qemu) stdout 与 x86 ELF 不同")
    else:
        c = a64_neon_counts(a64)
        ok(f"vec 上界: A64 stdout 与 x86 相同，NEON add_2d={c['add_2d']} "
           f"addp={c['addp']}")


def check_nonmatch(src):
    print("== 负向（不匹配形状零痕迹）==")
    a64 = os.path.join(BUILD, "neg.a64.elf")
    elf = os.path.join(BUILD, "neg.x86.elf")
    oka, _, _ = build(args.qlmc, src, a64, "arm64")
    oke, _, _ = build(args.qlmc, src, elf, "elf")
    if not (oka and oke):
        bad("负向: 构建失败")
        return
    for fn in ("sum_var", "sub_loop", "vec_three"):
        txt = irdump_text(args.qlmc, src, fn)
        if txt is None:
            bad(f"负向: irdump {fn} 失败")
        elif "AVX" in txt:
            bad(f"负向: {fn} 命中 AVX（不该向量化）")
        else:
            ok(f"负向: {fn} 无 AVX*")
    if not args.baseline:
        skip("负向: 未给 --baseline，产物 A/B 跳过")
        return
    ba = os.path.join(BUILD, "neg.a64.base")
    be = os.path.join(BUILD, "neg.x86.base")
    okb1, _, _ = build(args.baseline, src, ba, "arm64")
    okb2, _, _ = build(args.baseline, src, be, "elf")
    if not (okb1 and okb2):
        bad("负向: baseline 构建失败")
        return
    if sha256(a64) == sha256(ba):
        ok("负向: arm64 产物与 baseline 逐字节相同（零痕迹）")
    else:
        bad("负向: arm64 产物与 baseline 不同（零痕迹被破坏）")
    if sha256(elf) == sha256(be):
        ok("负向: x86-64 ELF 产物与 baseline 逐字节相同")
    else:
        bad("负向: x86-64 ELF 产物与 baseline 不同")


def _pair_build_run(tag, src, marker):
    """编 x86 ELF / A64 并跑两端。返回 (elf, a64, re_, ra)。"""
    elf = os.path.join(BUILD, tag + ".x86.elf")
    a64 = os.path.join(BUILD, tag + ".a64.elf")
    oke, _, see = build(args.qlmc, src, elf, "elf")
    oka, _, sea = build(args.qlmc, src, a64, "arm64")
    if not oke:
        bad(f"{tag}: x86 构建失败 {see[-200:]!r}")
        return None, None, None, None
    if not oka:
        bad(f"{tag}: arm64 构建失败 {sea[-200:]!r}")
        return elf, None, None, None
    re_ = run_native(elf)
    if re_ is None or re_.returncode != 0:
        bad(f"{tag}: x86 运行失败 rc={None if re_ is None else re_.returncode}")
        return elf, a64, re_, None
    if marker.encode() not in re_.stdout:
        bad(f"{tag}: x86 stdout 缺标记 {marker}")
    else:
        ok(f"{tag}: x86 ELF rc=0 且夹具内建 assert 全过（{marker}）")
    if qemu_bin() is None or args.no_qemu:
        skip(f"{tag}: 无 qemu-aarch64（或 --no-qemu），A64 执行级跳过")
        return elf, a64, re_, None
    ra = run_a64(a64)
    if ra is None or ra.returncode != 0:
        bad(f"{tag}: A64(qemu) 运行失败 rc={None if ra is None else ra.returncode}")
        return elf, a64, re_, ra
    if ra.stdout != re_.stdout:
        bad(f"{tag}: A64(qemu) stdout 与 x86 ELF 不同\n"
            f"      a64={ra.stdout[:200]!r}\n      x86={re_.stdout[:200]!r}")
    elif marker.encode() not in ra.stdout:
        bad(f"{tag}: A64 stdout 缺标记 {marker}")
    else:
        ok(f"{tag}: A64(qemu) stdout 与 x86 ELF 逐字节相同"
           f"（{len(ra.stdout)} 字节，rc=0）")
    return elf, a64, re_, ra

def _check_ir_hit(src, fns, op, expect):
    for fn in fns:
        txt = irdump_text(args.qlmc, src, fn)
        if txt is None:
            bad(f"IR: irdump {fn} (arm64) 失败")
        elif expect and op not in txt:
            bad(f"IR: {fn} 缺 {op}（A64 未命中）")
        elif not expect and op in txt:
            bad(f"IR: {fn} 出现 {op}（本不该命中）")
        else:
            ok(f"IR: {fn} {'有' if expect else '无'} {op}")

def _check_ab_x86(tag, src, elf):
    """x86 ELF/PE 产物与 baseline 逐字节相同（本改动只在 A64 分支）。"""
    if not args.baseline:
        skip(f"{tag}: 未给 --baseline，x86 产物 A/B 跳过")
        return
    pe = os.path.join(BUILD, tag + ".x86.exe")
    okn, _, _ = build(args.qlmc, src, pe, "win")
    if not okn:
        skip(f"{tag}: PE 构建不可用，PE A/B 跳过")
        pe = None
    for tgt, cur in (("elf", elf), ("win", pe)):
        if cur is None:
            continue
        out = os.path.join(BUILD, tag + ".base." + tgt)
        okb, _, _ = build(args.baseline, src, out, tgt)
        if not okb:
            bad(f"{tag}: baseline {tgt} 构建失败")
            continue
        if not os.path.exists(cur):
            bad(f"{tag}: 缺新编译器 {tgt} 产物")
            continue
        if sha256(cur) == sha256(out):
            ok(f"{tag}: x86-64 {tgt} 产物与 baseline 逐字节相同")
        else:
            bad(f"{tag}: x86-64 {tgt} 产物与 baseline 不同")

def _check_a64_ab(tag, src, a64, want_diff=True):
    """A64 产物：默认命中必须与 baseline 不同；两个开关关闭必须同 baseline。"""
    if not args.baseline:
        skip(f"{tag}: 未给 --baseline，A64 产物 A/B 跳过")
        return
    out = os.path.join(BUILD, tag + ".a64.base")
    okb, _, _ = build(args.baseline, src, out, "arm64")
    if not okb:
        bad(f"{tag}: baseline arm64 构建失败")
        return
    if a64 is not None and os.path.exists(a64):
        same = sha256(a64) == sha256(out)
        if same and want_diff:
            bad(f"{tag}: A64 产物与 baseline 相同 —— 新向量段没发射")
        elif (not same) and want_diff:
            ok(f"{tag}: A64 产物与 baseline 不同（v8 向量段确实发射）")
        elif same:
            ok(f"{tag}: A64 产物与 baseline 逐字节相同（未命中，零痕迹）")
        else:
            bad(f"{tag}: A64 产物与 baseline 不同（未命中形状被改写）")
    flags = ["--no-avxm", "--no-avxv"]
    new_off = os.path.join(BUILD, tag + ".a64.off")
    base_off = os.path.join(BUILD, tag + ".a64.baseoff")
    b1, _, _ = build(args.qlmc, src, new_off, "arm64", flags)
    b2, _, _ = build(args.baseline, src, base_off, "arm64", flags)
    if b1 and b2 and sha256(new_off) == sha256(base_off):
        ok(f"{tag}: --no-avxm --no-avxv 时 A64 产物与 baseline 逐字节相同（闸门有效）")
    else:
        bad(f"{tag}: 关闭开关后 A64 产物仍与 baseline 不同")

def check_avxm_a64(src):
    print("== AVXM AArch64：连续 8B / 8 位元素 / stride=2,4 拷贝（v8 新接）==")
    elf, a64, re_, ra = _pair_build_run("avxm8", src, "AUTOVEC8_COPY_OK")
    if a64 is None:
        return
    _check_ir_hit(src, ("copy_vec", "copy8", "stride2", "stride4"), "AVXM", True)
    _check_ir_hit(src, ("copy_ref",), "AVXM", False)
    c = a64_neon_counts(a64)
    if c["ldr_q"] > 0 and c["str_q"] > 0:
        ok(f"机器码: A64 产物含 NEON 128 位搬运 ldr_q={c['ldr_q']} str_q={c['str_q']}")
    else:
        bad(f"机器码: A64 产物缺 NEON 搬运 {c}")
    _check_ab_x86("avxm8", src, elf)
    _check_a64_ab("avxm8", src, a64, want_diff=True)

def check_avxdp_a64(src):
    print("== AVXDP AArch64：vec[int] 运行期上界点积（v8 新接）==")
    elf, a64, re_, ra = _pair_build_run("avxdp8", src, "AUTOVEC8_DOT_OK")
    if a64 is None:
        return
    _check_ir_hit(src, ("dot_vec",), "AVXDP", True)
    _check_ir_hit(src, ("dot_ref",), "AVXDP", False)
    c = a64_neon_counts(a64)
    if c["mul"] >= 4:
        ok(f"机器码: A64 点积 4 对/轮展开标量 mul={c['mul']}")
    else:
        bad(f"机器码: A64 点积产物 mul 指令不足 {c['mul']}（期望 >=4）")
    _check_ab_x86("avxdp8", src, elf)
    _check_a64_ab("avxdp8", src, a64, want_diff=True)

def check_failfast():
    print("== 运行期 fail-fast（A64 与 x86/基线同文）==")
    modes = {
        "neg": "    let mut k = -1\n    while k < 4 {\n        acc = acc + v.get(k)\n        k = k + 1\n    }",
        "over": "    let mut k = 0\n    let n = 100\n    while k < n {\n        acc = acc + v.get(k)\n        k = k + 1\n    }",
        "overfrom": "    let mut k = 5\n    let n = 100\n    while k < n {\n        acc = acc + v.get(k)\n        k = k + 1\n    }",
    }
    for mode, body in modes.items():
        src = _write("failfast_%s.qma" % mode,
                     FAILFAST_SRC.replace("MODE_BODY", body))
        elf = os.path.join(BUILD, "ff_%s.x86.elf" % mode)
        a64 = os.path.join(BUILD, "ff_%s.a64.elf" % mode)
        oke, _, _ = build(args.qlmc, src, elf, "elf")
        oka, _, _ = build(args.qlmc, src, a64, "arm64")
        if not (oke and oka):
            bad(f"fail-fast[{mode}]: 构建失败")
            continue
        re_ = run_native(elf)
        if re_ is None:
            bad(f"fail-fast[{mode}]: x86 运行失败")
            continue
        if re_.returncode != 1:
            bad(f"fail-fast[{mode}]: x86 期望 rc=1，实得 {re_.returncode}")
            continue
        if qemu_bin() is None or args.no_qemu:
            skip(f"fail-fast[{mode}]: 无 qemu-aarch64，A64 侧跳过")
            continue
        ra = run_a64(a64)
        if ra is None:
            bad(f"fail-fast[{mode}]: A64 运行失败")
        elif ra.returncode != 1:
            bad(f"fail-fast[{mode}]: A64 期望 rc=1，实得 {ra.returncode}")
        elif ra.stderr != re_.stderr:
            bad(f"fail-fast[{mode}]: A64 stderr 与 x86 不同\n"
                f"      a64={ra.stderr!r}\n      x86={re_.stderr!r}")
        elif ra.stdout != re_.stdout:
            bad(f"fail-fast[{mode}]: A64 stdout 与 x86 不同")
        else:
            ok(f"fail-fast[{mode}]: x86 与 A64 均 rc=1 且 stderr 逐字节相同"
               f"（{re_.stderr.decode('utf-8', 'replace').strip()}）")
            if args.baseline:
                ba = os.path.join(BUILD, "ff_%s.a64.base" % mode)
                okb, _, _ = build(args.baseline, src, ba, "arm64")
                if not okb:
                    bad(f"fail-fast[{mode}]: baseline A64 构建失败")
                else:
                    rb = run_a64(ba)
                    if (rb is not None and rb.returncode == ra.returncode
                            and rb.stderr == ra.stderr and rb.stdout == ra.stdout):
                        ok(f"fail-fast[{mode}]: A64 与 baseline A64 产物同文同 rc")
                    else:
                        bad(f"fail-fast[{mode}]: A64 与 baseline A64 不同文/不同 rc")


def main():
    global args
    ap = argparse.ArgumentParser(
        description="自动向量化 v4：AArch64/NEON 判据（docs/reports/AUTOVEC4-REPORT.md）")
    ap.add_argument("--qlmc", default=os.environ.get("QLMC", DEFAULT_QLMC))
    ap.add_argument("--baseline", default=os.environ.get("QLMC_BASELINE", ""),
                    help="改动前的 qlmc（做产物 A/B）")
    ap.add_argument("--no-qemu", action="store_true",
                    help="不跑 qemu（只做编译/IR/机器码判据）")
    args = ap.parse_args()

    print("auto_vec_a64_test：自动向量化 v4（AArch64/NEON）")
    print("  qlmc     = " + args.qlmc)
    print("  baseline = " + (args.baseline or "（未给，A/B 项 SKIP）"))
    print("  qemu     = " + str(None if args.no_qemu else qemu_bin()))
    if not os.path.exists(args.qlmc):
        print("FAIL：找不到编译器 " + args.qlmc)
        return 2
    if args.baseline and not os.path.exists(args.baseline):
        print("FAIL：--baseline 不存在 " + args.baseline)
        return 2
    os.makedirs(BUILD, exist_ok=True)

    src_sum = _write("av4_sum.qma", SUM_SRC)
    src_dot = _write("av4_dot.qma", DOT_SRC)
    src_vec = _write("av4_vec.qma", VEC_SRC)
    src_neg = _write("av4_neg.qma", NEG_SRC)
    src_sizes = _write("av4_sizes.qma", _sizes_src())
    src_vecsizes = _write("av4_vecsizes.qma", _vecsizes_src())
    src_copy = _write("av8_copy.qma", COPY_A64_SRC)
    src_dotv = _write("av8_dot.qma", DOTV_A64_SRC)

    check_vector_fixture("sum", src_sum, "sum_full", "AVXV",
                         "AUTOVEC_A64_SUM_OK")
    check_vector_fixture("mul", src_sum, "mul_full", "AVXV",
                         "AUTOVEC_A64_SUM_OK")
    check_vector_fixture("dot", src_dot, "dot_full", "AVXD",
                         "AUTOVEC_A64_DOT_OK", want_mul=True, want_neon=False)
    check_vector_fixture("vec", src_vec, "sum_all", "AVXW",
                         "AUTOVEC_A64_VEC_OK")
    check_sizes(src_sizes, "AUTOVEC_A64_SIZES_OK")
    check_vecsizes(src_vecsizes, "AUTOVEC_A64_VECSIZES_OK")
    check_avxm_a64(src_copy)
    check_avxdp_a64(src_dotv)
    check_nonmatch(src_neg)
    check_failfast()

    print("-" * 64)
    print(f"auto_vec_a64_test: PASS={PASS} FAIL={FAIL} SKIP={SKIP}")
    for m in FAILS:
        print("  - " + m)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
