#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""opt_diff_fuzz.py —— 优化器差分模糊：随机**合法**程序，stage-0 与 qlmc 逐字节差分

为什么存在
==========
这个项目的缺陷几乎全是"**静默错值**"，而不是崩溃：优化器（LICM/hoist、CSE、
unroll、autovec、inline、rec-inline、store-select、copy-coalescing、块作用域）
动了一个值，程序仍然跑完、rc=0，只是打印的数字变了。历史上一串 P0 都是这么
被抓到的，而且**每一次都是人肉构造最小复现**：

  * CSE 跨 `print`（task-91，`tests/cse_print_clobber.qma`）
  * 聚合零初始化跨调用 CSE（`zerobar`，`tests/cse_zero_barrier.qma`）
  * LICM 外提值跨 `print`（task-101，`tests/licm_print_clobber.qma`）
  * 块作用域遮蔽 / 循环变量泄漏（`scope`，`tests/scope_blocks.qma`）
  * 聚合字面量缺省字段未清零（`aggfix`，PE 读栈垃圾）

人肉构造的覆盖面 = 人想到的形状。`tests/qlmc_test.py` 的 CASES 只差分**登记过**
的夹具（`diff_sweep.py` 的教训：`s51_fs`/`s57_parfor` 就是"夹具存在但没登记"
躲过门禁的）。本工具换个方法：**每次随机拼一个合法程序**，两侧各编一次、各跑
一次，比较 stdout + 退出码。不依赖登记、不依赖"人想到"。

判据（与 `tools/dev/diff_sweep.py` 同口径：stage-0 是语义 oracle）
====================================================================
每个随机程序（mutant）跑两格：

    ① stage-0 → ELF native（`tools/stage0/qlm_cli.py build --target native`），直接 exec
    ② qlmc    → ELF       （`build/qlmc.exe build --target elf`），直接 exec

分类（**只有第 1 类是红**）：

    semantic   双方都编过、都跑完，但 stdout 或 rc 不一致   → 静默错值 / 语义分叉
    capability 一侧编过、另一侧拒绝                        → 能力分叉（单列，不计红）
    timeout    运行超时 / 崩溃（负 rc）                    → 单列（可能是生成器 bug）
    both_reject 两侧都拒绝                                 → 正常（生成器偶尔拼出非法形状）
    pass       两侧都编过且逐字节一致                      → 通过

生成器覆盖面（每个 mutant 从形状池里随机抽 2–4 个 kernel 拼装）
====================================================================
* `licm`       循环内不变式算术（`kk * A + B`），含"外提值再进函数调用"变体
* `licm_nest`  两层 while，不变式在外层、内层每轮使用
* `cse`        同一子表达式连续求值两次（含 `%`、`mem_load64` 重复读）
* `unroll`     常量界 `for`（span 4/5/8/9/13/20/21，lo 非零，体内 if/else）
* `autovec`    `[N]int` 常量界归约（整段 / 子区间 / span%8 尾）+ 变量上界对照
* `vec_reduce` `vec[int]` 运行期上界两语句形状（autovec v3）+ 三语句非匹配对照
* `floyd`      Floyd 形状 min-plus 行更新（autovec v6 / `OP_AVXF`）：两行
               不相交/同行/部分重叠/非零起点/负起点 + 5 类负向近形（依赖链/
               条件反向/多一条 let/非连续 stride/指针不同/存错值）
* `avxm32`     AVXM 宽度/步长扩展（autovec v7 / 仍是 `OP_AVXM`）：8 位元素
               连续拷贝、stride=2/4 拷贝、别名（dst=src+1 传播语义必须回退）、
               余数尾巴；上界由形参派生（运行期值，避免被归一成计数 for）
* `avxdp`      `vec[int]` 两路运行期上界点积（autovec v7 / `OP_AVXDP`）：
               非零起点、余数尾巴、自点积（同一句柄→形状拒绝）、
               "多一条 let"的标量参照逐值对拍
* `store_sel`  `if x > y { mem_store64(p,k,x) } else { mem_store64(p,k,y) }` 单 store 形态
* `inline`     小叶子 helper 在循环里被反复调用
* `rec`        朴素 `fib` 自递归（rec-inline 形状）
* `bits`       移位 / 异或 / 或 链（copy-coalescing、常量左置）
* `divmod`     常量除数与取模（magic multiply 与零守卫消除）
* `ifconv`     `if x > y { m = x } else { m = y }` 标量 if-conversion
* `scope`      if/while/for 体内 `let` 遮蔽 + 嵌套同名循环变量 + 块外读外层
* `clobber`    循环体内 `print`（`--print-in-loop` 才开；已知 task-101 家族，
               单独计数，不算"新发现"）
* `f64arith`   f64 字面量/变量四则、六种比较、一元负、`to_int`、`print(f64)`、
               循环携带 f64 累加（XMM 分配/生命周期类）
* `f64loop`    f64 不变量跨 `print` 外提（clobber 家族）+ f64 阈值跨循环比较
               （`while v >= big`，即 XMM 分配缺陷的最小形状）
* `aggstruct`  struct 全/缺省字段字面量、字段读/写、struct 形参/返回、
               `==`/`!=` 结构比较、大整数字段、循环内 struct 局部（零屏障/CSE 类）
* `aggenum`    无载荷 + 单载荷 enum（`Circle(r: int)`）、`match` 各分支、
               循环内重新赋值后 match、载荷相等比较（aggzero 类）

**不覆盖**：字符串/IO、线程/parfor、defer、闭包、泛型。它们的随机生成成本高，
且现有夹具/门禁已覆盖；本工具先啃"整数标量 + 访存 + f64 + 聚合 + 优化器交叉"
这一片（历史 P0 密度最高的一片）。

用法
====
    # 冒烟（20 例；本机实测 ~2 秒，CI 机 < 2 分钟）
    python3 tools/dev/opt_diff_fuzz.py --n 20

    # 正式一轮（600 例；默认 -j 6，可按核数调）
    python3 tools/dev/opt_diff_fuzz.py --n 600 --seed 0 --jobs 6

    # 复现分叉（把落盘的源码直接再跑一次）
    python3 tools/dev/opt_diff_fuzz.py --file build/optfuzz/fail/m000123.qma

    # 只跑某几类形状 / 打开 print-in-loop 家族
    python3 tools/dev/opt_diff_fuzz.py --n 100 --only licm,cse --print-in-loop

    # 生成器确定性：两个独立进程各落盘 200 例，逐字节 diff 必须为空
    python3 tools/dev/opt_diff_fuzz.py --emit /tmp/e1 --n 200
    python3 tools/dev/opt_diff_fuzz.py --emit /tmp/e2 --n 200
    diff -r /tmp/e1 /tmp/e2

    # 三端扩展：PE（wine）/ arm64（qemu-aarch64），oracle 都是 stage-0
    python3 tools/dev/opt_diff_fuzz.py --n 100 --pe
    python3 tools/dev/opt_diff_fuzz.py --n 100 --a64

退出码：0 = 没有 semantic 分叉；1 = 有；2 = 环境问题（缺编译器）。
"""

import argparse
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PY = sys.executable
STAGE0_CLI = os.path.join(ROOT, "tools", "stage0", "qlm_cli.py")
DEFAULT_QLMC = os.path.join(ROOT, "build", "qlmc.exe")
DEFAULT_WORK = os.path.join(ROOT, "build", "optfuzz")


# ---------------------------------------------------------------------------
# 0. 小工具
# ---------------------------------------------------------------------------
def _md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _git_head():
    try:
        return subprocess.run(["git", "-C", ROOT, "rev-parse", "--short", "HEAD"],
                              capture_output=True, text=True).stdout.strip()
    except OSError:
        return "?"


def _run(argv, timeout, cwd=None):
    """返回 (rc, stdout_bytes, stderr_text)。超时 rc=None。"""
    try:
        p = subprocess.run(argv, capture_output=True, timeout=timeout, cwd=cwd)
        return p.returncode, p.stdout, p.stderr.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        return None, b"", "<timeout>"
    except OSError as e:
        return -1, b"", f"<oserror {e}>"


# ---------------------------------------------------------------------------
# 1. 程序生成器
# ---------------------------------------------------------------------------
POOL_ARR_VAL = list(range(-500, 501, 7))     # 固定取值池，保证可复现
UNROLL_SPANS = [4, 5, 8, 9, 12, 13, 16, 20, 21]


class Gen:
    """一个 mutant 的生成上下文。所有随机性都来自 `self.rng`，因此同 seed 可复现。"""

    def __init__(self, rng, feats, print_in_loop=False):
        self.rng = rng
        self.feats = feats
        self.print_in_loop = print_in_loop
        self.helpers = []        # [(name, code)]
        self.fib_needed = False
        # v5.61.1（task-117）：聚合形状的**共享声明**（struct/enum + 辅助 fn）。
        # 同一次 mutant 里 aggstruct 与 aggenum 可能同时被抽中，声明只许出现一次。
        self.decls = []
        self._need_struct = False
        self._need_enum = False

    # -- 取值助手 ----------------------------------------------------------
    def c(self, lo=1, hi=9):
        return self.rng.randint(lo, hi)

    def arr(self, n):
        return [self.rng.choice(POOL_ARR_VAL) for _ in range(n)]

    def arr_lit(self, n):
        return "[" + ", ".join(str(v) for v in self.arr(n)) + "]"

    # -- 每个 kernel 一个 fn -------------------------------------------------
    def _licm(self, idx, sig):
        # q 是形参（非常量）：`q * A + B` 才是真正的不变式，才会被 _opt_licm 外提。
        a, b = self.c(2, 9), self.c(0, 40)
        n = self.c(2, 40)
        seed = self.c(0, 30)
        L = [sig,
             f"    let mut i = 0",
             f"    let mut s = {seed}",
             f"    let n = {n}",
             f"    while i < n {{",
             f"        let t = q * {a} + {b}"]
        # 已知 clobber 形状（task-101）：`let t = ...` 之后**立即** print(t)，
        # 外提值在 R8 里被 __print_i64 改写，第二轮起 t 读垃圾。
        if self.print_in_loop and self.rng.random() < 0.7:
            L.append("        print(t)")
        if self.rng.random() < 0.5:
            L.append(f"        if t > {self.c(0, 50)} {{ s = s + t }} else {{ s = s - 1 }}")
        else:
            L.append("        s = s + t")
        L += ["        i = i + 1", "    }", f"    return s + i", "}", ""]
        return "\n".join(L)

    def _licm_nest(self, idx, sig):
        a, b = self.c(1, 6), self.c(0, 20)
        outer, inner = self.c(2, 9), self.c(1, 7)
        seed = self.c(0, 20)
        L = [sig,
             "    let mut i = 0",
             f"    let mut s = {seed}",
             f"    while i < {outer} {{",
             f"        let inv = q * {a} + {b}",
             "        let mut j = 0",
             f"        while j < {inner} {{",
             f"            s = s + inv + j * {self.c(1, 5)}",
             "            j = j + 1",
             "        }",
             "        i = i + 1",
             "    }",
             "    return s",
             "}", ""]
        return "\n".join(L)

    def _cse(self, idx, sig):
        x, y = f"q * {self.c(1, 6)} + {self.c(1, 20)}", self.c(1, 40)
        a, b, c = self.c(2, 9), self.c(2, 9), self.c(3, 30)
        L = [sig,
             f"    let x = {x}",
             f"    let y = {y}",
             f"    let p = (x * {a} + y * {b}) % {c}"]
        if self.print_in_loop and self.rng.random() < 0.8:
            # CSE 跨 print：两次重复求值之间夹一条 print，合并后的临时值
            # 若留在临时池（R8-R11）会被 __print_i64 改写（task-91 家族）。
            L.append("    print(p)")
        L += [f"    let qq = (x * {a} + y * {b}) % {c}",
             "    let mut s = p + qq",
             f"    let r = (x * {a} + y * {b}) % {c}",
             "    s = s + r",
             f"    if p == qq {{ s = s + 1000 }} else {{ s = s - 1000 }}",
             "    return s",
             "}", ""]
        return "\n".join(L)

    def _unroll(self, idx, sig):
        span = self.rng.choice(UNROLL_SPANS)
        lo = self.rng.choice([0, 0, 2, 3, 12])
        hi = lo + span
        a, b = self.c(2, 9), self.c(0, 9)
        seed = self.c(0, 30)
        L = [sig,
             f"    let mut s = {seed}",
             f"    for i in 0..{span} {{ s = s + i * {a} + {b} }}",
             f"    let mut t = 0",
             f"    for i in {lo}..{hi} {{",
             "        if i % 3 == 0 { t = t + i } else { t = t - 1 }",
             "        s = s + t",
             "    }",
             f"    let mut u = 0",
             f"    for i in 0..{self.rng.choice([2, 3])} {{",
             "        if i > 0 { u = u + i } else { u = u + 5 }",
             "    }",
             "    return s + u",
             "}", ""]
        return "\n".join(L)

    def _autovec(self, idx, sig):
        n = self.rng.choice([8, 12, 16, 20, 24, 29, 32])
        seed = self.c(0, 40)
        lo = self.rng.choice([0, 1, 2, 5])
        hi = self.rng.choice([n, n - 1, n - 5]) if n > 8 else n
        if hi <= lo:
            hi = n
        L = [sig,
             f"    let a = {self.arr_lit(n)}",
             f"    let mut s = {seed}",
             f"    for i in 0..{n} {{ s = s + a[i] }}",
             f"    let mut sub = 0",
             f"    for i in {lo}..{hi} {{ sub = sub + a[i] }}",
             f"    let mut var = 0",
             f"    let m = {n}",
             "    for i in 0..m { var = var + a[i] }",
             "    return s + sub * 3 + var",
             "}", ""]
        return "\n".join(L)

    def _vec_reduce(self, idx, sig):
        n = self.rng.choice([8, 16, 24, 31, 40])
        a, b, c = self.c(1, 9), self.c(0, 99), self.c(7, 97)
        seed = self.c(0, 30)
        k0 = self.rng.choice([0, 0, 1, 2])
        L = [sig,
             f"    let n = {n}",
             "    let v = vec[int].new(n + 4)",
             "    let mut i = 0",
             f"    while i < n {{ v.push((i * {a} + {b}) % {c})  i = i + 1 }}",
             f"    let mut acc = {seed}",
             f"    let mut k = {k0}",
             "    while k < n {",
             "        acc = acc + v.get(k)",
             "        k = k + 1",
             "    }",
             "    let mut acc2 = 0",
             "    let mut zz = 0",
             "    k = 0",
             "    while k < n {",
             "        acc2 = acc2 + v.get(k)",
             "        k = k + 1",
             "        zz = zz",
             "    }",
             "    return acc + acc2 * 2",
             "}", ""]
        return "\n".join(L)

    def _avxcopy(self, idx, sig):
        """自动向量化 v5（OP_AVXM）拷贝循环：运行期上界 + 别名/自拷贝/XMM 保存恢复。

        形状与 tests/auto_vec_copy.qma 对齐（两条语句、顺序固定）：
            while k < B { mem_store64(dst, k, mem_load64(src, k))
                          k = k + 1 }
        覆盖：`<`/`<=` 两种比较、非零起点、行内完整拷贝；重叠（右移/左移）与
        同址自拷贝必须由运行期**别名守卫**交回标量（前向拷贝的"传播语义"会被
        SIMD 改变）；xmm 变体验证 AVXM 对 XMM4/XMM5 的保存恢复（用户值必须原样）。
        n 由形参 q 派生 ⇒ 循环上界是运行期值（不是编译期常量），正是 v5 的入口条件。
        """
        mode = self.rng.choice(["distinct", "distinct", "distinct",
                                "overlap_right", "overlap_left", "selfcopy", "xmm"])
        nmod = self.rng.choice([3, 4, 5, 7, 9, 11])
        nbase = self.rng.choice([0, 1, 2, 3, 5])
        start = self.rng.choice([0, 0, 0, 1, 2])
        op = "<=" if self.rng.random() < 0.35 else "<"
        seed_a, seed_b = self.c(0, 40), self.c(50, 120)
        L = [sig,
             f"    let n = q % {nmod} + {nbase}",
             "    let m = n + 8"]
        if mode == "distinct":
            L += ["    let a = vec[int].new(m)",
                  f"    avx_fill(a, m, {seed_a})",
                  "    let b = vec[int].new(m)",
                  f"    avx_fill(b, m, {seed_b})",
                  "    let ap = mem_load64(a, 0)",
                  "    let bp = mem_load64(b, 0)",
                  f"    let mut k = {start}",
                  f"    while k {op} n {{ mem_store64(bp, k, mem_load64(ap, k))  k = k + 1 }}",
                  "    return avx_sum(a, m) + avx_sum(b, m) * 7 + k"]
        elif mode == "xmm":
            L += ["    let a = vec[int].new(m)",
                  f"    avx_fill(a, m, {seed_a})",
                  "    let b = vec[int].new(m)",
                  f"    avx_fill(b, m, {seed_b})",
                  "    let p1 = vec[int].new(8)",
                  f"    avx_fill(p1, 8, {self.c(1, 60)})",
                  "    let p2 = vec[int].new(8)",
                  "    avx_fill(p2, 8, 0)",
                  "    let ap = mem_load64(a, 0)",
                  "    let bp = mem_load64(b, 0)",
                  "    let s1 = mem_load64(p1, 0)",
                  "    let s2 = mem_load64(p2, 0)",
                  "    xmm_load(4, s1)",
                  "    xmm_load(5, s1)",
                  f"    let mut k = {start}",
                  f"    while k {op} n {{ mem_store64(bp, k, mem_load64(ap, k))  k = k + 1 }}",
                  "    xmm_store(s2, 4)",
                  "    xmm_store(s2, 5)",
                  "    let mut d = 0",
                  "    let mut i = 0",
                  "    while i < 16 {",
                  "        if mem_load8(s1, i) != mem_load8(s2, i) { d = d + 1 }",
                  "        i = i + 1",
                  "    }",
                  "    return avx_sum(a, m) + avx_sum(b, m) * 5 + k * 11 + d * 1000"]
        else:
            src = "pp + 8" if mode == "overlap_left" else "pp"
            dst = {"overlap_right": "pp + 8", "overlap_left": "pp",
                   "selfcopy": "pp"}[mode]
            L += ["    let p = vec[int].new(m)",
                  f"    avx_fill(p, m, {seed_a})",
                  "    let pp = mem_load64(p, 0)",
                  f"    let src = {src}",
                  f"    let dst = {dst}",
                  f"    let mut k = {start}",
                  f"    while k {op} n {{ mem_store64(dst, k, mem_load64(src, k))  k = k + 1 }}",
                  "    return avx_sum(p, m) + k * 13"]
        L += ["}", ""]
        return "\n".join(L)

    def _avxm32(self, idx, sig):
        """AVXM 宽度/步长扩展（v5.64/task-9）：8 位元素连续拷贝 + stride=2/4。

        形状（**运行期上界** B 由形参 q 派生 —— 字面量界会被 lower 成计数 for，
        绕开 AVXM 入口）：
            while k < B { mem_store8(dst, k, mem_load8(src, k))  k = k + 1 }
            while k < B { mem_store64(dst, k, mem_load64(src, k))  k = k + 2/4 }
        覆盖：非零起点、别名（dst=src+1 的前向传播语义必须交回标量）、
        stride2/4 的余数尾巴；校验和按位置加权（对顺序/漏写敏感）。
        """
        mode = self.rng.choice(["byte", "byte", "byte", "alias",
                                "stride2", "stride4"])
        nmod = self.rng.choice([4, 5, 7, 9, 13])
        nbase = self.rng.choice([16, 20, 17, 33])
        start = self.rng.choice([0, 0, 1, 3])
        a, b = self.c(1, 9), self.c(0, 99)
        L = [sig,
             f"    let n = q % {nmod} + {nbase}",
             "    let m = n + 128",
             "    let src = mem_alloc(m + 32)",
             "    let dst = mem_alloc(m + 32)",
             "    let mut i = 0",
             f"    while i < m {{ mem_store8(src, i, (i * {a} + {b}) & 255)  i = i + 1 }}"]
        if mode == "byte":
            L += ["    let mut k = 0",
                  "    while k < n { mem_store8(dst, k, mem_load8(src, k))  k = k + 1 }",
                  "    let mut s = 0",
                  "    let mut j = 0",
                  "    while j < n { s = s + mem_load8(dst, j) * (j + 1)  j = j + 1 }",
                  "    return s + k"]
        elif mode == "alias":
            # dst = src + 1：前向拷贝的传播语义必须由别名守卫整段交回标量
            # 基址必须是**变量**（`src + 1` 是表达式，形状就会拒绝）；
            # 赋给两个变量后形状命中、运行期别名守卫负责回退。
            L += ["    let sp = src + 1",
                  "    let mut k = 1",
                  "    while k < n { mem_store8(sp, k, mem_load8(src, k))  k = k + 1 }",
                  "    let mut s = 0",
                  "    let mut j = 1",
                  "    while j < n + 1 { s = s + mem_load8(src, j) * (j + 1)  j = j + 1 }",
                  "    return s + k"]
        else:
            step = 2 if mode == "stride2" else 4
            L += ["    let mut q0 = 0",
                  f"    while q0 < n {{ mem_store64(dst, q0, q0 * {a} + {b})  q0 = q0 + {step} }}",
                  "    let mut k = 0",
                  f"    while k < n {{ mem_store64(dst, k, mem_load64(src, k))  k = k + {step} }}",
                  "    let mut s = 0",
                  "    let mut j = 0",
                  f"    while j < n {{ s = s + mem_load64(dst, j)  j = j + {step} }}",
                  "    return s + k"]
        L.append("}")
        return "\n".join(L)

    def _avxdp(self, idx, sig):
        """`vec[int]` 两路运行期上界点积（v5.64/task-9 / `OP_AVXDP`）。

        形状：
            while k < B { acc = acc + va.get(k) * vb.get(k)  k = k + 1 }
        覆盖：非零起点、余数尾巴、自点积（同一句柄 → 形状拒绝，走标量）、
        以及"多一条 let"的标量参照 —— 三者结果必须一致（mod 2^64）。
        """
        nmod = self.rng.choice([4, 5, 7, 9, 11])
        nbase = self.rng.choice([4, 16, 15, 33])
        start = self.rng.choice([0, 0, 1, 2])
        a, b = self.c(1, 9), self.c(0, 97)
        c, d = self.c(3, 13), self.c(0, 55)
        L = [sig,
             f"    let n = q % {nmod} + {nbase}",
             "    let m = n + 8",
             "    let va = vec[int].new(m)",
             "    let vb = vec[int].new(m)",
             "    let mut i = 0",
             f"    while i < m {{ va.push((i * {a} + {b}) % {c})  vb.push((i * {a} + {d}) % 1000)  i = i + 1 }}",
             f"    let mut acc = 0",
             f"    let mut k = {start}",
             "    while k < n { acc = acc + va.get(k) * vb.get(k)  k = k + 1 }",
             "    let mut acc2 = 0",
             "    let mut k2 = 0",
             "    while k2 < n {",
             "        let t = va.get(k2) * vb.get(k2)",
             "        acc2 = acc2 + t",
             "        k2 = k2 + 1",
             "    }",
             "    let mut selfd = 0",
             "    let mut k3 = 0",
             "    while k3 < n { selfd = selfd + va.get(k3) * va.get(k3)  k3 = k3 + 1 }",
             "    return acc + acc2 * 3 + selfd * 5 + k"]
        L.append("}")
        return "\n".join(L)

    def _store_sel(self, idx, sig):
        n = self.rng.choice([8, 12, 17, 24])
        a, b, c = self.c(1, 9), self.c(0, 40), self.c(7, 97)
        d, e, f = self.c(1, 9), self.c(0, 40), self.c(7, 97)
        cmp_op = self.rng.choice([">", ">", ">="])
        L = [sig,
             f"    let n = {n}",
             "    let v = vec[int].new(n + 4)",
             "    let mut i = 0",
             "    while i <= n { v.push(0)  i = i + 1 }",
             "    let p = mem_load64(v, 0)",
             "    let mut k = 0",
             "    while k < n {",
             f"        let x = (k * {a} + {b}) % {c}",
             f"        let y = (k * {d} + {e}) % {f}",
             f"        if x {cmp_op} y {{ mem_store64(p, k, x) }} else {{ mem_store64(p, k, y) }}",
             "        k = k + 1",
             "    }",
             "    let mut s = 0",
             "    k = 0",
             "    while k < n { s = s + mem_load64(p, k)  k = k + 1 }",
             "    return s",
             "}", ""]
        return "\n".join(L)

    def _floyd(self, idx, sig):
        """自动向量化 v6（OP_AVXF）Floyd min-plus 行更新：正/负变体。

        形状（与 tests/auto_vec_floyd*.qma / b49_floyd 最内层同形）：
            while c < n {
                let d1 = mem_load64(dp, b1 + c)
                let d2 = ba + mem_load64(dp, b2 + c)
                if d2 < d1 { mem_store64(dp, b1 + c, d2) }
                c = c + 1
            }
        正变体：两行不相交、同行（b1==b2，ba 为负 → 每格都更新）、部分重叠
        （b1≠b2 差 < n → 运行期别名守卫必须交回标量）、非零起点、负起点
        （c<0 → 标量）。负变体（近形，一个 AVXF 都不该发）：条件反向 d1>d2、
        多一条 let、非连续 stride（c*2）、指针不同（dp+0）、存错值 d1。
        n/b1/b2/ba 都由形参 q 派生（运行期值，不是编译期常量）。输出只由
        元素值/终值决定，stage-0（纯标量）与 qlmc 必须逐字节相同。
        """
        mode = self.rng.choice(["disjoint", "disjoint", "disjoint", "same",
                                "overlap", "from", "negfrom",
                                "neg_gt", "neg_extra", "neg_stride",
                                "neg_ptr", "neg_store"])
        nmod = self.rng.choice([3, 4, 5, 7, 9, 11])
        nbase = self.rng.choice([2, 3, 5])
        a, b, c = self.c(1, 9), self.c(0, 40), self.c(7, 97)
        d = self.c(1, 40)
        b1 = self.rng.choice([0, 1, 2, 3])
        L = [sig,
             f"    let n = q % {nmod} + {nbase}",
             "    let m = 3 * n + 32",
             "    let v = vec[int].new(m)",
             f"    avx_fill(v, m, {self.c(0, 40)})",
             "    let dp = mem_load64(v, 0)",
             "    let mut c = 0"]
        if mode == "same":
            L += [f"    let b1 = {b1}", "    let b2 = b1",
                  f"    let ba = 0 - ((q * {a} + {b}) % {c} + 1)"]
        elif mode == "overlap":
            b1 = self.rng.choice([2, 3, 5])
            b2 = b1 + self.rng.choice([1, 2, 3])
            L += [f"    let b1 = {b1}", f"    let b2 = {b2}",
                  f"    let ba = (q * {a} + {b}) % {c} - {d}"]
        elif mode == "from":
            L += ["    let b1 = 8", "    let b2 = n + 12",
                  f"    let ba = 0 - ((q * {a} + {b}) % {c} + 1)",
                  "    c = q % 4 + 1"]
        elif mode == "negfrom":
            L += ["    let b1 = 8", "    let b2 = n + 12",
                  f"    let ba = 0 - ((q * {a} + {b}) % {c} + 1)",
                  "    c = 0 - (q % 3 + 1)"]
        else:
            L += [f"    let b1 = {b1}", f"    let b2 = n + {self.c(4, 12)}",
                  f"    let ba = (q * {a} + {b}) % {c} - {d}"]
        body = ["        let d1 = mem_load64(dp, b1 + c)",
                "        let d2 = ba + mem_load64(dp, b2 + c)",
                "        if d2 < d1 { mem_store64(dp, b1 + c, d2) }"]
        if mode == "neg_extra":
            body = ["        let d1 = mem_load64(dp, b1 + c)",
                    "        let d2 = ba + mem_load64(dp, b2 + c)",
                    "        let d3 = d2",
                    "        if d3 < d1 { mem_store64(dp, b1 + c, d3) }"]
        elif mode == "neg_gt":
            body = ["        let d1 = mem_load64(dp, b1 + c)",
                    "        let d2 = ba + mem_load64(dp, b2 + c)",
                    "        if d1 > d2 { mem_store64(dp, b1 + c, d2) }"]
        elif mode == "neg_stride":
            body = ["        let d1 = mem_load64(dp, b1 + c)",
                    "        let d2 = ba + mem_load64(dp, b2 + c * 2)",
                    "        if d2 < d1 { mem_store64(dp, b1 + c, d2) }"]
        elif mode == "neg_ptr":
            body = ["        let d1 = mem_load64(dp, b1 + c)",
                    "        let d2 = ba + mem_load64(dp + 0, b2 + c)",
                    "        if d2 < d1 { mem_store64(dp, b1 + c, d2) }"]
        elif mode == "neg_store":
            body = ["        let d1 = mem_load64(dp, b1 + c)",
                    "        let d2 = ba + mem_load64(dp, b2 + c)",
                    "        if d2 < d1 { mem_store64(dp, b1 + c, d1) }"]
        L += ["    while c < n {"] + body + ["        c = c + 1", "    }"]
        L += ["    return avx_sum(v, m) + c * 7", "}", ""]
        return "\n".join(L)

    def _inline(self, idx, sig):
        n = self.c(8, 30)
        L = [sig,
             "    let mut i = 0",
             "    let mut s = 0",
             f"    while i < {n} {{",
             f"        let u = h0(i) + h1(i + {self.c(1, 5)})"]
        if self.print_in_loop and self.rng.random() < 0.8:
            L.append("        print(u)")
        L += ["        s = s + u",
             "        i = i + 1",
             "    }",
             "    return s",
             "}", ""]
        return "\n".join(L)

    def _rec(self, idx, sig):
        self.fib_needed = True
        m = self.c(10, 18)
        L = [sig,
             "    let mut i = 0",
             "    let mut s = 0",
             f"    while i <= {m} {{",
             "        s = s + fib(i)",
             "        i = i + 1",
             "    }",
             "    return s",
             "}", ""]
        return "\n".join(L)

    def _bits(self, idx, sig):
        n = self.c(6, 30)
        s1, s2 = self.c(0, 6), self.c(0, 6)
        k = self.c(1, 9)
        L = [sig,
             "    let mut i = 0",
             "    let mut s = 0",
             f"    while i < {n} {{",
             f"        let x = i << {s1}",
             f"        let y = i >> {s2}",
             f"        let t = (x ^ y) | (q * (i + {self.c(1, 5)}))"]
        if self.print_in_loop and self.rng.random() < 0.8:
            L.append("        print(t)")
        L += ["        s = s + t",
             "        i = i + 1",
             "    }",
             "    return s",
             "}", ""]
        return "\n".join(L)

    def _divmod(self, idx, sig):
        n = self.c(4, 25)
        d = self.c(3, 9)
        a, b = self.c(2, 9), self.c(0, 40)
        var_d = self.c(3, 9)
        L = [sig,
             "    let mut i = 1",
             "    let mut s = 0",
             # 除数是**字面量**才会走"magic multiply + 去零守卫"窄优化；
             # 末尾再用一个变量除数的控制段，确认不匹配路径仍是标量 idiv。
             f"    while i <= {n} {{",
             f"        let m = (i * {a} + {b}) % {d}"]
        if self.print_in_loop and self.rng.random() < 0.8:
            L.append("        print(m)")
        L += ["        s = s + m",
             f"        s = s - i / {d}",
             "        i = i + 1",
             "    }",
             "    let mut j = 1",
             f"    let dd = {var_d}",
             f"    while j <= {n} {{",
             "        s = s + (j * 3 + 7) % dd",
             "        j = j + 1",
             "    }",
             "    return s",
             "}", ""]
        return "\n".join(L)

    def _ifconv(self, idx, sig):
        n = self.c(6, 30)
        a, b, c = self.c(1, 9), self.c(0, 30), self.c(7, 60)
        d, e, f = self.c(1, 9), self.c(0, 30), self.c(7, 60)
        L = [sig,
             "    let mut i = 0",
             "    let mut s = 0",
             f"    while i < {n} {{",
             f"        let x = (i * {a} + {b}) % {c}",
             f"        let y = (i * {d} + {e}) % {f}",
             "        let mut m = 0",
             # `_ifconv_try` 只认"一边是 int32 字面量"或"条件是 bool 变量"；
             # 两变量比较**不**转换（qlmc.qma `_ifconv_try` 的条件形状）。
             f"        if x > {self.c(0, 40)} {{ m = x }} else {{ m = y }}",
             "        let mut q = 0",
             f"        if y < {self.c(0, 40)} {{ q = x * 2 }} else {{ q = y - 3 }}",
             "        s = s + m + q",
             "        i = i + 1",
             "    }",
             "    return s",
             "}", ""]
        return "\n".join(L)

    def _scope(self, idx, sig):
        a = f"q * {self.c(1, 5)} + {self.c(1, 60)}"
        b, c = f"q + {self.c(1, 60)}", self.c(1, 60)
        d = self.c(1, 9)
        L = [sig,
             f"    let x = {a}",
             "    let mut s = 0",
             f"    if q > 0 {{ let x = {b}  s = s + x }}",
             "    s = s + x",
             f"    let k = {c}",
             "    let mut i = 0",
             "    while i < 3 {",
             f"        let k = i + {d}",
             "        s = s + k",
             "        i = i + 1",
             "    }",
             "    s = s + k",
             "    for i in 0..3 { s = s + i }",
             "    for i in 0..2 { for i in 0..3 { s = s + i } }",
             "    return s + i",
             "}", ""]
        return "\n".join(L)

    # -- v5.61.1（task-117）：f64 / 聚合形状 --------------------------------
    #
    # 为什么补这两族：历史 P0 里 aggzero（聚合缺省字段未清零，PE 读栈垃圾）、
    # XMM 分配（f64 局部跨循环静默错值）、eprint 类型（三端崩溃）都落在
    # "f64 / 聚合"这一片，而 v1 生成器明确不覆盖它们。这里按**两编译器都合法**
    # 的最小子集生成（f64 字面量四则/比较/to_int/print；struct 全/缺省字段字面量、
    # 字段读写、struct 形参返回、结构比较；无载荷 + 单载荷 enum + match），
    # 随机参数全部来自 self.rng，保证同 seed 逐字节可复现。
    def _agg_decls(self):
        """按需产出共享聚合声明（同一次 mutant 只产出一次）。"""
        if self._need_struct and "struct St" not in "".join(self.decls):
            self.decls.append(
                "struct St { a: int, b: int, c: int }\n"
                "fn st_mk(a: int, b: int) -> St {\n"
                "    return St { a: a, b: b, c: 0 }\n"
                "}\n"
                "fn st_tot(p: St) -> int {\n"
                "    return p.a * 3 + p.b * 5 + p.c * 7\n"
                "}\n")
        if self._need_enum and "enum Sh" not in "".join(self.decls):
            self.decls.append(
                "enum Sh { Dot, Circle(r: int), Sq(s: int), Nul }\n"
                "fn sh_pick(e: Sh) -> int {\n"
                "    return match e {\n"
                "        Sh.Dot => 11\n"
                "        Sh.Circle(r) => r + 100\n"
                "        Sh.Sq(s) => s * 2 + 200\n"
                "        Sh.Nul => 999\n"
                "    }\n"
                "}\n")

    def _f64arith(self, idx, sig):
        m1 = self.rng.choice(["1.5", "2.25", "0.75", "3.5", "1.25"])
        m2 = self.rng.choice(["2.0", "4.0", "8.0"])
        k1 = self.rng.choice(["0.5", "1.5", "2.5"])
        k2 = self.rng.choice(["0.25", "1.25", "3.75"])
        n = self.c(2, 8)
        L = [sig,
             f"    let a = 0.5 * q + {k2}",
             f"    let b = a * {m1} - {k1}",
             f"    let c = b / {m2}",
             "    let d = -c",
             "    print(a)",
             "    print(b)",
             "    print(c)",
             "    print(d)",
             "    print(a < b)",
             "    print(a > b)",
             "    print(a <= b)",
             "    print(b >= c)",
             "    print(a == b)",
             "    print(d != c)",
             "    print(to_int(a * 2.0))",
             "    let mut s = 0.0",
             "    let mut i = 0",
             f"    while i < {n} {{",
             f"        let t = a * {m1} + b"]
        if self.print_in_loop and self.rng.random() < 0.7:
            L.append("        print(t)")
        L += ["        s = s + t",
              "        i = i + 1",
              "    }",
              "    return s + c",
              "}", ""]
        return "\n".join(L)

    def _f64loop(self, idx, sig):
        m = self.rng.choice(["2.5", "3.5", "1.25"])
        k = self.rng.choice(["0.5", "1.25", "2.75"])
        n = self.c(2, 6)
        L = [sig,
             f"    let a = 0.5 * q + {k}",
             f"    let big = a * {m} + {k}",
             # 外提值（循环不变量）跨 print：task-101 的 clobber 家族，f64 版。
             "    print(big)",
             "    let mut s = 0.0",
             "    let mut i = 0",
             f"    while i < {n} {{",
             "        s = s + big"]
        if self.print_in_loop and self.rng.random() < 0.7:
            L.append("        print(s)")
        L += ["        i = i + 1",
              "    }",
              # XMM 分配缺陷的最小形状：阈值 `big` 跨循环使用（task-27）。
              "    let mut v = big * 4.0",
              "    let mut cnt = 0",
              "    while v >= big {",
              "        v = v - big * 0.5",
              "        cnt = cnt + 1",
              "        print(v)",
              "        if cnt > 12 { break }",
              "    }",
              "    return s + v + 1.0 * cnt",
              "}", ""]
        return "\n".join(L)

    def _aggstruct(self, idx, sig):
        self._need_struct = True
        self._agg_decls()
        a1, b1 = self.c(1, 9), self.c(0, 40)
        c1 = self.c(0, 30)
        n = self.c(2, 6)
        a2, b2 = self.c(1, 7), self.c(0, 20)
        kk = self.c(1, 9)
        pv = self.c(1, 50)
        L = [sig,
             f"    let p1 = St {{ a: q * {a1} + {b1}, b: {c1}, c: {self.c(1, 9)} }}",
             f"    let p2 = st_mk(q + {self.c(1, 9)}, {self.c(0, 20)})",
             "    print(st_tot(p1))",
             "    print(st_tot(p2))",
             "    print(p1 == p2)",
             # 缺省字段字面量：b/c 必须清零，且参与结构比较（aggzero 类）。
             f"    let part = St {{ a: {pv} }}",
             "    print(part.b)",
             "    print(part.c)",
             f"    print(part == St {{ a: {pv} }})",
             "    let mut acc = st_tot(p1)",
             "    let mut i = 0",
             f"    while i < {n} {{",
             f"        let loc = St {{ a: i * {a2} + {b2}, b: q + i, c: 0 }}",
             "        let t = st_tot(loc)"]
        if self.print_in_loop and self.rng.random() < 0.7:
            L.append("        print(t)")
        L += ["        acc = acc + t",
              "        i = i + 1",
              "    }",
              f"    let big = St {{ a: 4294967296, b: {self.c(0, 9)}, c: 3 }}",
              "    acc = acc + st_tot(big)",
              "    acc = acc + st_tot(St { a: -9223372036854775807, b: 1, c: 1 })",
              "    let mut m = p1",
              f"    m.c = m.c + {kk}",
              f"    m.b = {self.c(0, 30)}",
              "    acc = acc + st_tot(m)",
              "    let cp = m",
              "    print(cp == m)",
              "    print(m.c >= 1)",
              "    return acc",
              "}", ""]
        return "\n".join(L)

    def _aggenum(self, idx, sig):
        self._need_enum = True
        self._agg_decls()
        a, b = self.c(1, 5), self.c(0, 9)
        n = self.c(3, 9)
        c, d = self.c(1, 4), self.c(0, 12)
        e = self.c(1, 9)
        L = [sig,
             "    let mut e = Sh.Dot",
             "    let mut i = 0",
             "    let mut s = 0",
             f"    while i < {n} {{",
             f"        if i % 3 == 0 {{ e = Sh.Dot }} else {{ if i % 3 == 1 "
             f"{{ e = Sh.Circle(r: i * {a} + {b}) }} else {{ e = Sh.Sq(s: i + {e}) }} }}",
             "        s = s + sh_pick(e)"]
        if self.print_in_loop and self.rng.random() < 0.7:
            L.append("        print(s)")
        L += ["        i = i + 1",
              "    }",
              "    print(e == Sh.Dot)",
              "    print(Sh.Circle(r: 5) == Sh.Circle(r: 5))",
              "    print(Sh.Circle(r: 5) == Sh.Sq(s: 5))",
              f"    let mut z = Sh.Circle(r: q * {c} + {d})",
              "    print(sh_pick(z))",
              "    z = Sh.Nul",
              "    print(sh_pick(z))",
              "    print(z == Sh.Nul)",
              "    return s + sh_pick(z)",
              "}", ""]
        return "\n".join(L)

    # 形参个数 > 0 的 kernel：实参从 main 的 `w` 传入，**不是编译期常量**。
    # 这是 LICM/hoist 覆盖率的关键：如果不变式只用局部常量（`let kk = 3`），
    # 常量折叠会把 `kk * 8 + 30` 直接折成 54，`_opt_licm` 无事可做 —— 生成器
    # 的"LICM 覆盖"就变成假的（2026-12-15 实测：整批 clobber 家族 0 分叉，
    # 原因就是这条，用 stage-0 与 lmc 都能看到 CONST 54）。
    NPARAMS = {"licm": 1, "nest": 1, "bits": 1, "cse": 1, "scope": 1,
               "f64arith": 1, "f64loop": 1, "aggstruct": 1, "aggenum": 1,
               "avxcopy": 1, "floyd": 1, "avxm32": 1, "avxdp": 1}

    # kernel 返回类型：f64 形状直接 `print(f64)`（走 RT_F64FMT），其余按 int。
    RET_TY = {"f64arith": "f64", "f64loop": "f64"}

    KERNELS = {
        "licm": "_licm", "nest": "_licm_nest", "cse": "_cse", "unroll": "_unroll",
        "autovec": "_autovec", "vec": "_vec_reduce", "store": "_store_sel",
        "inline": "_inline", "rec": "_rec", "bits": "_bits", "divmod": "_divmod",
        "ifconv": "_ifconv", "scope": "_scope", "f64arith": "_f64arith",
        "f64loop": "_f64loop", "aggstruct": "_aggstruct", "aggenum": "_aggenum",
        "avxcopy": "_avxcopy", "floyd": "_floyd",
        "avxm32": "_avxm32", "avxdp": "_avxdp",
    }

    # -- 拼装一个完整程序 ----------------------------------------------------
    def program(self, nkern):
        names = sorted(self.feats) if self.feats else sorted(self.KERNELS)
        # `--only` 可能把形状池缩到比 nkern 还小：先压到池子大小，否则死循环
        nkern = min(nkern, len(names))
        picked = self.rng.sample(names, nkern)
        want_inline = "inline" in picked
        if want_inline and not self.helpers:
            a0, b0 = self.c(1, 9), self.c(0, 20)
            a1, b1 = self.c(1, 9), self.c(0, 20)
            self.helpers = [
                ("h0", f"fn h0(x: int) -> int {{\n    return x * {a0} + {b0}\n}}\n"),
                ("h1", f"fn h1(x: int) -> int {{\n    return x * {a1} - {b1}\n}}\n"),
            ]
        # AVXM（自动向量化 v5，拷贝循环）需要两个辅助函数：
        #   avx_fill 填 vec[int]（值 > 2^32，便于发现 32 位截断）
        #   avx_sum  位置加权校验和（对元素顺序/位置敏感，防"换位/漏写"漏检）
        if ("avxcopy" in picked or "floyd" in picked) and not any(n == "avx_fill" for n, _c in self.helpers):
            self.helpers += [
                ("avx_fill", "fn avx_fill(v: vec[int], n: int, seed: int) {\n"
                             "    let mut i = 0\n"
                             "    while i < n {\n"
                             "        v.push((seed + i) * 131 + i * i * 7 + 4294967296)\n"
                             "        i = i + 1\n"
                             "    }\n}\n"),
                ("avx_sum", "fn avx_sum(v: vec[int], n: int) -> int {\n"
                            "    let mut s = 0\n"
                            "    let mut i = 0\n"
                            "    while i < n {\n"
                            "        s = s + v.get(i) * (i + 1)\n"
                            "        i = i + 1\n"
                            "    }\n    return s\n}\n"),
            ]
        body = []
        for i, nm in enumerate(picked):
            npar = self.NPARAMS.get(nm, 0)
            ps = ", ".join(["q: int"] * npar) if npar else ""
            rt = self.RET_TY.get(nm, "int")
            sig = f"fn k{i}({ps}) -> {rt} {{"
            body.append(getattr(self, self.KERNELS[nm])(i, sig))
        head = "module fuzz_m{}\n".format(self.rng.randrange(1 << 30))
        parts = [head]
        # 聚合形状的共享声明（struct/enum + 辅助 fn）必须在 kernel 之前。
        for d in self.decls:
            parts.append(d)
        if self.fib_needed:
            parts.append("fn fib(n: int) -> int {\n"
                         "    if n < 2 { return n }\n"
                         "    return fib(n - 1) + fib(n - 2)\n}\n")
        for _n, code in self.helpers:
            parts.append(code)
        parts.extend(body)
        # main 里先算一个**编译器看不穿**的实参 `w`（走 vec 运行期 .get），
        # 保证被调函数的形参不是编译期常量 —— 否则 inline 之后又会被折叠。
        call = []
        for nm in picked:
            npar = self.NPARAMS.get(nm, 0)
            call.append("(" + ", ".join(["w"] * npar) + ")" if npar else "()")
        main = ["fn main() {",
                "    let vv = vec[int].new(4)",
                "    let mut j0 = 0",
                "    while j0 < 2 { vv.push(11 + j0 * 7)  j0 = j0 + 1 }",
                "    let w = vv.get(0) + vv.get(1) - 7",
                "    let mut ti = 0",
                "    let mut tf = 0.0"]
        # 每个 kernel 先落局部再 print：f64 kernel 的结果与 int 分开累加
        # （同一行里混 int/f64 加法两侧都不合法）。
        for i, nm in enumerate(picked):
            main.append(f"    let r{i} = k{i}{call[i]}")
            main.append(f"    print(r{i})")
            if self.RET_TY.get(nm, "int") == "f64":
                main.append(f"    tf = tf + r{i}")
            else:
                main.append(f"    ti = ti + r{i}")
        main.append("    print(ti)")
        main.append("    print(tf)")
        main.append("}")
        parts.append("\n".join(main) + "\n")
        return "\n".join(parts), picked


def gen_source(seed, feats=None, print_in_loop=False, nkern=None):
    """按 seed 生成 (源码, 形状列表, rng_md5)。同 seed 必须逐字节相同。"""
    rng = random.Random(seed)
    feats = [f for f in (feats or []) if f in Gen.KERNELS] or None
    g = Gen(rng, feats, print_in_loop=print_in_loop)
    nk = nkern if nkern else rng.randint(2, 4)
    src, picked = g.program(nk)
    digest = hashlib.md5(src.encode()).hexdigest()
    return src, picked, digest


# ---------------------------------------------------------------------------
# 2. 差分执行
# ---------------------------------------------------------------------------
class Runner:
    def __init__(self, qlmc, work, jobs=1, pe=False, a64=False,
                 compile_timeout=120.0, run_timeout=10.0, keep_fail=True,
                 feats=None, print_in_loop=False):
        self.qlmc = qlmc
        self.work = work
        self.jobs = jobs
        self.pe = pe
        self.a64 = a64
        self.compile_timeout = compile_timeout
        self.run_timeout = run_timeout
        self.keep_fail = keep_fail
        self.wine = shutil.which("wine")
        self.qemu = shutil.which("qemu-aarch64")
        self.fail_dir = os.path.join(work, "fail")
        self.feats = feats
        self.print_in_loop = print_in_loop

    # -- 单格 ----------------------------------------------------------------
    def compile_stage0(self, src, out, target):
        return _run([PY, STAGE0_CLI, "build", src, "--target", target, "-o", out],
                    self.compile_timeout, cwd=ROOT)

    def compile_qlmc(self, src, out, target):
        argv = [self.qlmc, "build", src, "--target", target, "-o", out]
        if self.wine and self.qlmc.lower().endswith(".exe"):
            argv = [self.wine] + argv
        return _run(argv, self.compile_timeout, cwd=ROOT)

    def _prep_exec(self, path):
        try:
            os.chmod(path, 0o755)
        except OSError:
            pass

    def _exec(self, path, arm64=False):
        self._prep_exec(path)
        if arm64:
            # A64 格：静态 ELF，qemu-user 直接跑（与 a64_exec_sweep.py 同口径）
            if not self.qemu:
                return None, b"", "<no qemu-aarch64>"
            return _run([self.qemu, path], self.run_timeout)
        if self.pe:
            # PE 格：Linux 上没有原生 PE 执行器，用 wine 跑（stderr 噪声不比）
            if not self.wine:
                return None, b"", "<no wine>"
            return _run([self.wine, path], self.run_timeout)
        return _run([path], self.run_timeout)

    # -- 编译两格（one() 与最小化共用同一判据）-------------------------------
    def compile_pair(self, src_path, d):
        """按当前 mode 编译 (oracle, 被测)，返回 (s0, q, rc0, rcq, e0, eq)。

        三格都以 **stage-0 为语义 oracle**（与 tools/dev/diff_sweep.py 同口径）：
          elf : stage-0 --target native vs qlmc --target elf
          pe  : stage-0 --target win    vs qlmc --target pe    （wine 跑）
          a64 : stage-0 --target native vs qlmc --target arm64 （qemu 跑）
        a64 格不能让 qlmc ELF 当 oracle —— 那只是"同一后端实现的两个架构"，
        测不出对语言语义的偏离。
        """
        if self.a64:
            s0 = os.path.join(d, "s0.elf")
            rc0, _, e0 = self.compile_stage0(src_path, s0, "native")
            q = os.path.join(d, "q.a64")
            rcq, _, eq = self.compile_qlmc(src_path, q, "arm64")
        elif self.pe:
            s0 = os.path.join(d, "s0.exe")
            rc0, _, e0 = self.compile_stage0(src_path, s0, "win")
            q = os.path.join(d, "q.exe")
            rcq, _, eq = self.compile_qlmc(src_path, q, "pe")
        else:
            s0 = os.path.join(d, "s0.elf")
            rc0, _, e0 = self.compile_stage0(src_path, s0, "native")
            q = os.path.join(d, "q.elf")
            rcq, _, eq = self.compile_qlmc(src_path, q, "elf")
        return s0, q, rc0, rcq, e0, eq

    # -- 一个 mutant ---------------------------------------------------------
    def one(self, idx, seed, src=None, feats=None, print_in_loop=False):
        feats = feats or self.feats
        print_in_loop = print_in_loop or self.print_in_loop
        if src is None:
            src, picked, _ = gen_source(seed, feats, print_in_loop)
        else:
            picked = ["<file>"]
        d = os.path.join(self.work, "run", f"m{idx:06d}")
        os.makedirs(d, exist_ok=True)
        fsrc = os.path.join(d, "case.qma")
        with open(fsrc, "w", encoding="utf-8") as f:
            f.write(src)
        rec = {"idx": idx, "seed": seed, "features": picked, "src": fsrc}

        s0, q, rc0, rcq, e0, eq = self.compile_pair(fsrc, d)
        # 能力分叉先复跑一次：共享机 / 6 路并发 wine 下偶发"编译侧假失败"
        # （实测 600 例里有 1 例 qlmc 报"找不到 case.qma"，单独复跑 3/3 绿；
        #   与 tools/dev/diff_sweep.py 的 --retry 同口径，只在 XOR 失败时复跑）。
        if (rc0 != 0) != (rcq != 0):
            s0, q, rc0, rcq, e0, eq = self.compile_pair(fsrc, d)
        if rc0 != 0 and rcq != 0:
            rec.update(kind="both_reject", detail=(e0.strip().splitlines() or [""])[-1])
            return rec
        if rc0 != 0 or rcq != 0:
            rec.update(kind="capability", detail=("stage0" if rc0 != 0 else "qlmc") + " 拒绝："
                                                   + ((e0 if rc0 != 0 else eq).strip().splitlines() or [""])[-1])
            return rec
        r0 = self._exec(s0, arm64=False)
        rq = self._exec(q, arm64=self.a64)
        if r0[0] is None or rq[0] is None or r0[0] < 0 or rq[0] < 0:
            # 运行超时 / 负 rc：单次复跑（超时是"进程被 kill"，重跑即可；
            # 真挂死会两次都超时，仍判 timeout —— 复跑只滤调度/负载噪声）。
            r0 = self._exec(s0, arm64=False)
            rq = self._exec(q, arm64=self.a64)
        if r0[0] is None or rq[0] is None or r0[0] < 0 or rq[0] < 0:
            rec.update(kind="timeout", detail=f"rc0={r0[0]} rcq={rq[0]}")
            return rec
        if r0[0] != rq[0] or r0[1] != rq[1]:
            rec.update(kind="semantic", rc0=r0[0], rcq=rq[0],
                       out0=r0[1].decode("utf-8", "replace"),
                       outq=rq[1].decode("utf-8", "replace"))
            return rec
        rec.update(kind="pass", out=r0[1].decode("utf-8", "replace")[:200])
        return rec

    # -- 批量 ----------------------------------------------------------------
    def batch(self, cases):
        """cases: [(idx, seed)]；并发执行，返回 rec 列表（按 idx 保序）。"""
        results = {}
        total = len(cases)
        done = [0, 0]  # done, semantic
        lock_t0 = time.time()

        def work(item):
            idx, seed = item
            try:
                rec = self.one(idx, seed)
            except Exception as e:  # 生成器/环境异常不能吞掉，但要落成记录
                rec = {"idx": idx, "seed": seed, "kind": "harness_error", "detail": repr(e)}
            results[idx] = rec
            done[0] += 1
            if rec["kind"] == "semantic":
                done[1] += 1
            if done[0] % 50 == 0 or done[0] == total:
                el = time.time() - lock_t0
                print(f"  … {done[0]}/{total}  semantic={done[1]}  {el:.0f}s", flush=True)
            return rec

        if self.jobs <= 1:
            for item in cases:
                work(item)
        else:
            with ThreadPoolExecutor(max_workers=self.jobs) as ex:
                list(ex.map(work, cases))
        return [results[i] for i, _ in cases if i in results]


# ---------------------------------------------------------------------------
# 3. 最小化（ddmin：只在"两侧都编过且仍分叉"时接受简化）
# ---------------------------------------------------------------------------
def _still_diverges(runner, src, idx):
    with tempfile.TemporaryDirectory() as d:
        fsrc = os.path.join(d, "c.qma")
        with open(fsrc, "w", encoding="utf-8") as f:
            f.write(src)
        s0, q, rc0, rcq, _e0, _eq = runner.compile_pair(fsrc, d)
        if rc0 != 0 or rcq != 0:
            return False
        r0 = runner._exec(s0)
        rq = runner._exec(q, arm64=runner.a64)
        if r0[0] is None or rq[0] is None or r0[0] < 0 or rq[0] < 0:
            return False
        return r0[0] != rq[0] or r0[1] != rq[1]


def minimize(runner, src, idx=0, max_rounds=200):
    """贪心删行 ddmin。任何一步只要"仍两侧编过且仍分叉"就接受。"""
    lines = src.splitlines(keepends=True)
    changed = True
    rounds = 0
    while changed and rounds < max_rounds:
        changed = False
        i = 0
        while i < len(lines) and rounds < max_rounds:
            cand = lines[:i] + lines[i + 1:]
            text = "".join(cand)
            rounds += 1
            if _still_diverges(runner, text, idx):
                lines = cand
                changed = True
            else:
                i += 1
    return "".join(lines)


# ---------------------------------------------------------------------------
# 3.5 覆盖证明：随机程序到底有没有命中文档里说的那些优化器
# ---------------------------------------------------------------------------
def _irdump(runner, src, fn, target="elf"):
    """对给定源码 dump 一个函数的 IR 文本；失败返回 None。"""
    with tempfile.TemporaryDirectory() as d:
        fsrc = os.path.join(d, "c.qma")
        with open(fsrc, "w", encoding="utf-8") as f:
            f.write(src)
        argv = [runner.qlmc, "irdump", fsrc, fn, "--target", target]
        if runner.wine and runner.qlmc.lower().endswith(".exe"):
            argv = [runner.wine] + argv
        rc, out, _err = _run(argv, 60)
        return out.decode("utf-8", "replace") if rc == 0 else None


def _ir_facts(txt):
    """从 irdump 文本里抽可判定事实（粗判，用于覆盖率统计，不作为正确性判据）。"""
    if not txt:
        return {}
    lines = txt.splitlines()
    m = re.search(r"ir=(\d+)", lines[0]) if lines else None
    facts = {"ir": int(m.group(1)) if m else 0,
             "avxv": "AVXV" in txt, "avxd": "AVXD" in txt, "avxw": "AVXW" in txt,
             "avxm": "AVXM" in txt, "avxf": "AVXF" in txt,
             "avxdp": "AVXDP" in txt,
             "cmovc": "CMOVC" in txt,
             "calls": sum(1 for ln in lines if " CALL " in ln or " CALLRT " in ln),
             "jcjmp": sum(1 for ln in lines if " JCMP" in ln)}
    # `_opt_licm` 的外提标记：第一条循环头（LAB ... imm=1）之前出现了 BINI
    head = None
    for i, ln in enumerate(lines):
        if " LAB " in ln and "imm=1" in ln:
            head = i
            break
    facts["hoist"] = head is not None and any(
        "BINI" in ln for ln in lines[:head])
    return facts


def coverage(runner, n_per_shape, seed, target="elf", feats=None):
    """每个形状生成 n 例，统计"优化器命中率"。命中率≈0 说明 fuzz 覆盖是假的。"""
    print(f"{'shape':<10}{'N':>4}{'hoist':>7}{'AVXV':>7}{'AVXW':>7}{'AVXM':>7}"
          f"{'AVXF':>7}{'AVXM32':>8}{'AVXDP':>7}{'CMOVC':>7}{'CALL=0':>8}"
          f"{'avg_ir':>8}")
    for sh in (sorted(feats) if feats else sorted(Gen.KERNELS)):
        hoist = avxv = avxw = avxm = avxf = cmovc = call0 = 0
        avxm32 = avxdp = 0
        irs = []
        ok = 0
        for i in range(n_per_shape):
            src, _f, _d = gen_source(seed + i, [sh], print_in_loop=False, nkern=1)
            txt = _irdump(runner, src, "k0", target)
            f = _ir_facts(txt) if txt else None
            if not f:
                continue
            ok += 1
            hoist += 1 if f["hoist"] else 0
            avxv += 1 if f["avxv"] else 0
            avxw += 1 if f["avxw"] else 0
            avxm += 1 if f["avxm"] else 0
            avxf += 1 if f["avxf"] else 0
            avxdp += 1 if f["avxdp"] else 0
            # AVXM32 列 = "窄宽度/步长 AVXM"：源里出现 8 位访存（宽度扩展）或
            # stride 自增，且 IR 命中 AVXM。
            if f["avxm"] and ("mem_store8(" in src or "k + 2" in src or
                              "k + 4" in src):
                avxm32 += 1
            cmovc += 1 if f["cmovc"] else 0
            call0 += 1 if f["calls"] == 0 else 0
            irs.append(f["ir"])
        if not ok:
            print(f"{sh:<10}{0:>4}{'--':>8}")
            continue
        pct = lambda v: f"{100 * v // ok:>6}%"
        # hoist 判据（BINI 在首个 LAB1 之前）只对带循环的 licm/nest 有意义；
        # 其它形状没有循环头，标 `--` 免得被误读。
        hp = pct(hoist) if sh in ("licm", "nest") else f"{'--':>7}"
        print(f"{sh:<10}{ok:>4}{hp}{pct(avxv)}{pct(avxw)}{pct(avxm)}"
              f"{pct(avxf)}{pct(avxm32)}{pct(avxdp)}{pct(cmovc)}"
              f"{pct(call0)}{sum(irs) // len(irs):>8}")


# ---------------------------------------------------------------------------
# 4. CLI
# ---------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description="优化器差分模糊（stage-0 vs qlmc）")
    ap.add_argument("--n", type=int, default=400, help="mutant 例数（默认 400）")
    ap.add_argument("--seed", type=int, default=0, help="起始 seed（默认 0）")
    ap.add_argument("--jobs", "-j", type=int, default=6, help="并发数（默认 6）")
    ap.add_argument("--qlmc", default=DEFAULT_QLMC, help="qlmc 产物（默认 build/qlmc.exe）")
    ap.add_argument("--work", default=DEFAULT_WORK, help="工作目录（默认 build/optfuzz）")
    ap.add_argument("--only", default="", help="只生成这些 kernel 形状（逗号分隔）")
    ap.add_argument("--print-in-loop", action="store_true",
                    help="打开循环内 print（clobber 家族，已知 task-101，不算新发现）")
    ap.add_argument("--file", help="复现单个已落盘源码（与 --n 互斥）")
    ap.add_argument("--pe", action="store_true",
                    help="PE 两格（stage-0 --target win vs qlmc --target pe，wine 跑）")
    ap.add_argument("--a64", action="store_true",
                    help="A64 两格（oracle=stage-0 native vs 被测=qlmc arm64，qemu-aarch64 跑）")
    # 分叉落盘默认带最小化（ddmin 贪心删语句）；大量已知红做对照时用 --no-minimize 提速。
    ap.add_argument("--minimize", dest="minimize", action="store_true", default=True,
                    help="对 semantic 分叉自动 ddmin（默认开）")
    ap.add_argument("--no-minimize", dest="minimize", action="store_false",
                    help="关闭自动最小化")
    ap.add_argument("--no-keep", action="store_true", help="不落盘分叉源码")
    ap.add_argument("--coverage", type=int, default=0, metavar="N",
                    help="每个形状生成 N 例统计优化器命中率（证明 fuzz 覆盖不是假的）")
    ap.add_argument("--selfcheck", action="store_true",
                    help="生成器确定性自检：同 seed 两次生成必须逐字节相同")
    ap.add_argument("--emit", metavar="DIR",
                    help="只把 n 份随机源码写到 DIR（不编译；用于跨进程确定性自检）")
    ap.add_argument("--json-out", help="把结果写成 JSON")
    args = ap.parse_args()

    feats = [x.strip() for x in args.only.split(",") if x.strip()] if args.only else None
    if feats:
        bad_names = [f for f in feats if f not in Gen.KERNELS]
        if bad_names:
            print(f"未知形状：{bad_names}；可选：{sorted(Gen.KERNELS)}", file=sys.stderr)
            return 2

    if not os.path.isfile(STAGE0_CLI):
        print(f"找不到 stage-0 CLI：{STAGE0_CLI}", file=sys.stderr)
        return 2

    # 生成器确定性自检 / 落盘源码不需要编译器（先跑，方便在 CI/无编译器机器上验生成器）
    if args.emit:
        os.makedirs(args.emit, exist_ok=True)
        digests = []
        for i in range(args.n):
            src, _picked, dg = gen_source(args.seed + i, feats, args.print_in_loop)
            with open(os.path.join(args.emit, f"m{i:06d}.qma"), "w", encoding="utf-8") as f:
                f.write(src)
            digests.append(dg)
        with open(os.path.join(args.emit, "MANIFEST.md5"), "w", encoding="utf-8") as f:
            f.write("".join(d + "\n" for d in digests))
        print(f"生成 {args.n} 例 -> {args.emit}（清单 {args.emit}/MANIFEST.md5）")
        return 0

    if args.selfcheck:
        ok = True
        for s in range(30):
            a, _p, _ = gen_source(s, print_in_loop=False)
            b, _p, _ = gen_source(s, print_in_loop=False)
            if a != b:
                print(f"  [FAIL] seed {s} 两次生成不同", file=sys.stderr)
                ok = False
        print("生成器确定性自检：" + ("PASS（30 seeds 逐字节相同）" if ok else "FAIL"))
        return 0 if ok else 1

    if not os.path.isfile(args.qlmc):
        print(f"找不到编译器：{args.qlmc}", file=sys.stderr)
        return 2

    if args.coverage:
        os.makedirs(args.work, exist_ok=True)
        runner = Runner(args.qlmc, args.work, jobs=1)
        print(f"== 优化器覆盖率 == HEAD={_git_head()} qlmc md5={_md5(args.qlmc)}")
        coverage(runner, args.coverage, args.seed, feats=feats)
        return 0

    os.makedirs(args.work, exist_ok=True)
    runner = Runner(args.qlmc, args.work, jobs=args.jobs, pe=args.pe, a64=args.a64,
                    keep_fail=not args.no_keep, feats=feats,
                    print_in_loop=args.print_in_loop)
    mode = "a64" if args.a64 else ("pe" if args.pe else "elf")
    if args.file:
        print(f"== opt_diff_fuzz --file ==  HEAD={_git_head()}  qlmc={args.qlmc} "
              f"md5={_md5(args.qlmc)}  file={args.file}  mode={mode}")
    else:
        print(f"== opt_diff_fuzz ==  HEAD={_git_head()}  qlmc={args.qlmc} "
              f"md5={_md5(args.qlmc)}  n={args.n} seed={args.seed} jobs={args.jobs} "
              f"mode={mode}")

    t0 = time.time()
    if args.file:
        with open(args.file, encoding="utf-8") as f:
            src = f.read()
        rec = runner.one(0, -1, src=src)
        print(json.dumps({k: v for k, v in rec.items() if k != "src"},
                         ensure_ascii=False, indent=2))
        if rec["kind"] == "semantic":
            print("--- stage-0 stdout ---\n" + rec["out0"])
            print("--- qlmc    stdout ---\n" + rec["outq"])
            return 1
        return 0

    cases = [(i, args.seed + i) for i in range(args.n)]
    recs = runner.batch(cases)

    # 统计
    kinds = {}
    for r in recs:
        kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
    print("\n=== 汇总 ===")
    for k in ("pass", "semantic", "capability", "timeout", "both_reject", "harness_error"):
        print(f"  {k:<14} {kinds.get(k, 0)}")
    el = time.time() - t0
    print(f"  总计 {len(recs)} 例，{el:.1f}s（{el / max(1, len(recs)) * 1000:.0f} ms/例）")

    fails = [r for r in recs if r["kind"] in ("semantic", "timeout")]
    if fails:
        if args.no_keep:
            print(f"\n=== 分叉 {len(fails)} 例（--no-keep：不落盘，源在 {runner.work}/run/）===")
            fails = []
    if fails:
        os.makedirs(runner.fail_dir, exist_ok=True)
        print(f"\n=== 分叉 {len(fails)} 例 ===")
        for r in fails[:20]:
            base = os.path.join(runner.fail_dir, f"m{r['idx']:06d}")
            shutil.copyfile(r["src"], base + ".qma")
            r["saved"] = base + ".qma"
            print(f"  [{r['kind']}] seed={r['seed']} features={r['features']} -> {base}.qma")
            if r["kind"] == "semantic":
                print(f"      rc: stage0={r['rc0']} qlmc={r['rcq']}")
                print("      stage0 stdout: " + r["out0"][:160].replace("\n", " | "))
                print("      qlmc   stdout: " + r["outq"][:160].replace("\n", " | "))
        if args.minimize:
            print("\n=== 最小化 ===")
            for r in fails:
                if r["kind"] != "semantic":
                    continue
                with open(r["src"], encoding="utf-8") as f:
                    src = f.read()
                small = minimize(runner, src, r["idx"])
                path = os.path.join(runner.fail_dir, f"m{r['idx']:06d}.min.qma")
                with open(path, "w", encoding="utf-8") as f:
                    f.write(small)
                r["min"] = path
                print(f"  m{r['idx']:06d}: {len(src.splitlines())} 行 -> "
                      f"{len(small.splitlines())} 行 -> {path}")
    else:
        print("\n无 semantic / timeout 分叉。")

    caps = {r["detail"] for r in recs if r["kind"] == "capability"}
    if caps:
        print(f"\n=== 能力分叉（单列，不计红）{len(caps)} 种 ===")
        for c in sorted(caps)[:10]:
            print("  " + c[:200])

    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as f:
            json.dump({"head": _git_head(), "qlmc": args.qlmc, "qlmc_md5": _md5(args.qlmc),
                       "n": args.n, "seed": args.seed, "kinds": kinds,
                       "elapsed_s": round(el, 1), "cases": recs}, f,
                      ensure_ascii=False, indent=1)
        print(f"JSON -> {args.json_out}")

    # 退出码：0 = 没有 semantic 分叉（判据本身）；1 = 有 semantic；2 = 本次跑
    # 出现了 harness_error（生成/执行框架自身异常，结果不可信 —— 不能当绿）。
    # timeout 属于"单列观察项"（共享机负载噪声），按任务口径不计红，但要吼一声。
    if any(r["kind"] == "harness_error" for r in recs):
        print("WARNING：出现 harness_error，本次结果不可信", file=sys.stderr)
        return 2
    if kinds.get("timeout"):
        print(f"WARNING：{kinds['timeout']} 例 timeout/崩溃（单列，不计 semantic 红）",
              file=sys.stderr)
    return 1 if any(r["kind"] == "semantic" for r in recs) else 0


if __name__ == "__main__":
    sys.exit(main())
