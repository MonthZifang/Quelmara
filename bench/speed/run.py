#!/usr/bin/env python3
"""run.py —— Quelmara / C / Go / Python 四语言同题基准驱动器。

口径（很重要，别看错）：
  · 严格使用程序报告的进程内纳秒，取 N 次最小值；不回退墙钟。
    每轮必须成功退出、协议正确且校验和一致，才保留性能数字。
  · 每个基准都打印**校验和**，四个语言必须逐字节相同 —— 不同就判 FAIL，
    说明其中一份写错了（或语言语义有分歧），此时时间数字一概不看。
  · 峰值内存用 `GetProcessMemoryInfo` 轮询采样（Windows），只对编译器那节有意义。

用法：
    python bench/speed/run.py                  # 全部语言 × 全部基准
    python bench/speed/run.py --reps 7         # 每个基准跑 7 次取最小
    python bench/speed/run.py --only b1_int b7_sort
    python bench/speed/run.py --langs quelmara go
    python bench/speed/run.py --langs quelmara0 c go python   # 跨平台（stage-0 后端）
    python bench/speed/run.py --markdown       # 直接出 markdown 表

环境：
    QLMC     qlmc.exe 路径（默认 build/qlmc.exe）
    ZIG      zig.exe 路径（用 `zig cc` 当 C 编译器；默认自动找 winget 安装位置）
    CC       C 编译器命令（优先于 ZIG，例如 "gcc -O2"）
"""
import argparse
import ctypes
import hashlib
import json
import math
import platform
import re
import threading
import os
import shutil
import subprocess
import sys
import time

# qlmc 产生 Windows PE 和 Linux ELF；macOS 尚无 Mach-O 后端。
# 其他语言可以用于跨平台校验，具体覆盖由结果中的状态标明。
IS_WIN = os.name == "nt"
# v4.45：qlmc 的堆上限（MB）。None = 不传，用 qlmc 的编译期默认。
# 由 main() 按"命令行 > Quelmara.toml"决定。
HEAP_MB = None
# v4.155：qlmc 的帧槽上限（个 8 字节槽）。None = 不传（qlmc 默认 416）。
# 由 main() 按"命令行 > Quelmara.toml [build] slot_limit"决定。
SLOT_LIMIT = None
# v4.167：[build] loop_align —— 循环头对齐字节数（0 = 关闭）。
# 由 main() 按"命令行 > Quelmara.toml [build] loop_align"决定。
LOOP_ALIGN = None
# v4.172：两个装载外提阈值（原硬编码）。None = 不传，用 qlmc 的编译期默认。
HOIST_PER_HEAD = None
HOIST_DCNT = None
# v4.158：C 侧的 ISA 档位（`-march=...`）。"" = 不加，用编译器默认档。
# 由 main() 按"命令行 > Quelmara.toml [build] c_march"决定。
# 用途：把 C 侧从"runner 默认档（含 AVX2）"降到基线档，做**同 ISA 表**比较。
C_MARCH = ""
# v4.46：[build] bounds_check。None = 不传（qlmc 默认开）。
NO_BOUNDS = None
# v4.179：逐基准覆盖表**不再是写死的 Python 集合**，而是从 `Quelmara.toml`
# 的 `[bench.<id>]` 段读（`bounds = "on" | "off"`）。这里只放解析结果。
# 历史（v4.49/v4.78）：C / Go / Rust 等被比对象默认不发射越界检查，qlmc 默认
# 发射（每元素多 2 条 cmp+jcc）。为让 quelmara 列与它们同一起跑线，基准构建
# **默认关掉越界检查**；需要例外的基准在配置里写 `bounds = "on"`。
# 这两张表当年是"某台机器实测出来的经验值"，换 CPU/微架构就该重测 ——
# 写死在脚本里既不透明也没法按机器调，所以改成配置驱动（表本身留空）。
KEEP_BOUNDS_BENCH = set()      # 由 bench_overrides_from_toml() 填充
KEEP_BOUNDS_FORCE = False      # 显式 --bounds-check 时置 True
BENCH_OVERRIDES = {}           # {id: {"bounds": "on"|"off"}}
EXE = ".exe" if IS_WIN else ""
if IS_WIN:
    import ctypes.wintypes as wt

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HERE = os.path.dirname(os.path.abspath(__file__))


def _toml_str(cfg_path, section, key):
    """从 `Quelmara.toml` 读一个字符串字段；没配 / 读不到都返回 ""。

    v4.158：与 `_toml_int` 同一个扫描逻辑，只是不做 int() 转换。用于
    `[build] c_march` 这类"档位名"字段（`x86-64-v2` / `armv8-a` 等）。
    """
    if not os.path.exists(cfg_path):
        return ""
    sect = None
    try:
        with open(cfg_path, encoding="utf-8") as f:
            for line in f:
                line = line.split("#", 1)[0].strip()
                if not line:
                    continue
                if line.startswith("[") and line.endswith("]"):
                    sect = line[1:-1].strip()
                    continue
                if sect != section or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                if k.strip() != key:
                    continue
                return v.strip().strip('"').strip("'")
    except OSError:
        return ""
    return ""


def _toml_int(cfg_path, section, key, minimum=1):
    """从 `Quelmara.toml` 读一个整数字段；没配 / 读不到 / 不合规都返回 None。

    v4.155：qlmc 自己没有 toml 解析器（`_read_text` 走 Win32 API，Linux 上
    不可用），所以由**这个跨平台脚本**读配置，再用命令行参数传给 qlmc。
    这里统一处理 `[memory] heap_limit_mb` 与 `[build] slot_limit` 两个字段，
    免得再各写一份 while 循环（原来的 `heap_mb_from_toml` 就是那么写的）。
    """
    if not os.path.exists(cfg_path):
        return None
    sect = None
    try:
        with open(cfg_path, encoding="utf-8") as f:
            for line in f:
                line = line.split("#", 1)[0].strip()
                if not line:
                    continue
                if line.startswith("[") and line.endswith("]"):
                    sect = line[1:-1].strip()
                    continue
                if sect != section or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                if k.strip() != key:
                    continue
                n = int(v.strip())
                return n if n >= minimum else None
    except (OSError, ValueError):
        return None
    return None


def heap_mb_from_toml():
    """读 `[memory] heap_limit_mb`，返回 MB；没配就 None。"""
    return _toml_int(os.path.join(ROOT, "Quelmara.toml"), "memory",
                     "heap_limit_mb")


def hoist_per_head_from_toml():
    """读 `[build] hoist_per_head`（1..8）；没配 → None。"""
    return _toml_int(os.path.join(ROOT, "Quelmara.toml"), "build",
                     "hoist_per_head", minimum=1)


def hoist_dcnt_from_toml():
    """读 `[build] hoist_dcnt`（>=1）；没配 → None。"""
    return _toml_int(os.path.join(ROOT, "Quelmara.toml"), "build",
                     "hoist_dcnt", minimum=1)


def loop_align_from_toml():
    """读 `[build] loop_align`（循环头对齐字节数，0..64）；没配 → None。

    v4.167：不是所有微架构都偏好同一个值，而且**对齐不是单调的** ——
    循环体很小时过度对齐反而会占 fetch 带宽。给它一个开关，调参不必
    改编译器源码重编。0 = 显式关掉对齐（所以不能用 `_toml_int` 的
    minimum=1 语义，这里用 minimum=0）。
    """
    return _toml_int(os.path.join(ROOT, "Quelmara.toml"), "build",
                     "loop_align", minimum=0)


def slot_limit_from_toml():
    """读 `[build] slot_limit`（帧槽上限，64..512）；0 / 没配 → None。

    v4.155：qlmc 的帧槽上限原来是硬编码 416，超了直接 `exit(2)`。现在
    可以在这里调，脚本用 `--slot-limit` 传给 qlmc。
    """
    n = _toml_int(os.path.join(ROOT, "Quelmara.toml"), "build", "slot_limit",
                  minimum=64)
    if n is None or n > 512:
        return None
    return n


def c_march_from_toml():
    """读 `[build] c_march`（C 侧 `-march=` 档位）；没配 → ""。

    v4.158：留空 = 不加 `-march`，用编译器默认档（历史口径）。
    设成 `x86-64-v2` 之类就能把 C 侧钉到基线 ISA，与标量的 qlmc 同表比较。
    """
    return _toml_str(os.path.join(ROOT, "Quelmara.toml"), "build", "c_march")


def _toml_sections(cfg_path):
    """把 toml 解析成 `{section: {key: raw_value}}`。

    v4.179：只做"扁平的 section/键 = 值"扫描（和 `_toml_int` 同一套词法），
    不追求完整的 TOML 语法。用途是 `[bench.<id>]` 这种**逐基准覆盖**表 ——
    以前它们是 `run.py` 里写死的 Python 集合（`KEEP_BOUNDS_BENCH` 等），
    换机器/换夹具就只能改脚本。现在改成配置文件里能写、也能留空。
    """
    out = {}
    if not os.path.exists(cfg_path):
        return out
    sect = ""
    try:
        with open(cfg_path, encoding="utf-8") as f:
            for line in f:
                line = line.split("#", 1)[0].strip()
                if not line:
                    continue
                if line.startswith("[") and line.endswith("]"):
                    sect = line[1:-1].strip()
                    continue
                if "=" not in line:
                    continue
                k, v = line.split("=", 1)
                out.setdefault(sect, {})[k.strip()] = v.strip()
    except OSError:
        return out
    return out


def bench_overrides_from_toml():
    """读 `[bench.<id>]` 逐基准覆盖表，返回 `{id: {key: value}}`。

    v4.179：目标里"遇到限制性阈值时改为可在配套文件中自定义"这条的落实。
    以前 `run.py` 里有两张**写死的**基准集合：

      * `KEEP_BOUNDS_BENCH` —— 哪些基准强制保留越界检查；
      * `NO_BOUNDS_BENCH`   —— 哪些基准强制关越界检查。

    它们都是"某台机器上实测出来的经验值"，换 CPU/微架构就该重测，
    写死在脚本里既不透明也没法按机器调。现在表本身留空（默认走全局开关），
    需要例外时在 `Quelmara.toml` 写：

        [bench.b70_lin_search]
        bounds = "on"          # on | off | default

    解析：`bounds` 只认 on/off，其余值忽略（回到全局口径），未知键忽略。

    v4.200：新增 `loop_align` 键（循环头对齐字节数，0..64）。理由同 bounds ——
    v4.167 就写明"对齐不是单调的，不同微架构偏好不同值"，实测 b49_floyd
    在 align=8 时 1.56×、align=16 时 1.58×，而其它项相反。这种**逐基准
    偏好不同**的场景正是逐基准覆盖的用途：

        [bench.b49_floyd]
        loop_align = 8

    v4.220：可覆盖键扩到全部"会因机器/基准而异"的构建旋钮，任一项都
    先在基准自己的段里找、找不到才回落到 `[build]` / `[memory]` 的全局值：

        slot_limit    = 416       # 帧槽上限（64..512）
        heap_mb       = 512       # 堆上限 MB（1..4096）
        hoist_per_head= 1         # 每个循环头最多外提几条装载（1..8）
        hoist_dcnt    = 5         # 循环体内不同临时值种类上限（0..64）
        loop_align    = 16        # 0..64
        bounds        = "on"|"off"

    这样"某个基准的某个函数撞 416 槽 / 某个基准的对齐偏好 8"都能在
    配套文件里就地解决，不必改编译器源码，也不必全局放宽阈值。
    """
    cfg = _toml_sections(os.path.join(ROOT, "Quelmara.toml"))
    overrides = {}
    for sect, kv in cfg.items():
        if not sect.startswith("bench."):
            continue
        bid = sect[len("bench."):].strip()
        if not bid:
            continue
        entry = {}
        bv = kv.get("bounds", "").strip().strip('"').strip("'").lower()
        if bv in ("on", "true", "1", "yes"):
            entry["bounds"] = "on"
        elif bv in ("off", "false", "0", "no"):
            entry["bounds"] = "off"
        raw_la = kv.get("loop_align", "").strip().strip('"').strip("'")
        if raw_la:
            try:
                la = int(raw_la)
            except ValueError:
                la = -1
            if 0 <= la <= 64:
                entry["loop_align"] = la

        def _int_key(name, lo, hi):
            raw = kv.get(name, "").strip().strip('"').strip("'")
            if not raw:
                return None
            try:
                v = int(raw)
            except ValueError:
                return None
            return v if lo <= v <= hi else None

        sl = _int_key("slot_limit", 64, 512)
        if sl is not None:
            entry["slot_limit"] = sl
        hm = _int_key("heap_mb", 1, 4096)
        if hm is not None:
            entry["heap_mb"] = hm
        hp = _int_key("hoist_per_head", 1, 8)
        if hp is not None:
            entry["hoist_per_head"] = hp
        hd = _int_key("hoist_dcnt", 0, 64)
        if hd is not None:
            entry["hoist_dcnt"] = hd
        if entry:
            overrides[bid] = entry
    return overrides


OUT = os.path.join(ROOT, "build", "speed")

# 基准表：(id, 一句话说明)
BENCHES = [
    ("b1_int", "整数运算：2000 万次 (i*7)%13 累加"),
    ("b2_float", "浮点运算：调和级数前 500 万项"),
    ("b3_recursion", "递归：朴素 fib(30)（约 270 万次调用）"),
    ("b4_array", "数组：200 万元素写入 + 顺序 + 跨步遍历"),
    ("b5_string", "字符串：20 万次 int→str→int"),
    ("b6_hash", "哈希表：10 万插入 + 10 万查找（手写开放寻址）"),
    ("b7_sort", "排序：20 万伪随机 int 快排（手写）"),
    ("b8_threads1", "并发：单线程 4000 万次整数运算"),
    ("b8_threads4", "并发：4 线程各 1000 万次（总量相同）"),
    ("b9_json", "JSON：2590 字节文档解析 2000 遍（手写递归下降）"),
    # ---- v3.95 起扩充（目标 75 项，对标 CLBG / Hew / Logicaffeine）----
    # 每一项都要求"三语言算法完全等价，只打印结果 + 耗时"，否则比出来的
    # 是算法差异而不是编译器差异。
    ("b10_ackermann", "递归：Ackermann(2,8) 深层非原始递归"),
    ("b11_nqueens", "回溯：8 皇后 × 2000 轮（数组标记）"),
    ("b12_gcd", "整数：3000 万次辗转相除"),
    ("b13_collatz", "分支预测 + 整数除法：Collatz 1..30 万"),
    ("b15_loopsum", "最朴素循环累加 2 亿次（循环开销基线）"),
    ("b17_bubble", "排序：冒泡 8 万（最坏分支 + 交换开销）"),
    ("b22_knapsack", "DP：0/1 背包 800 件 × 800 容量"),
    ("b27_sieve", "筛法：埃氏筛 5000 万（布尔数组）"),
    ("b28_matrix", "数值：矩阵乘法 300×300（朴素三重循环）"),
    ("b31_memcpy", "IO：大块内存拷贝 100MB"),
    ("b32_io_write", "IO：顺序写 100 万个整数到内存"),
    ("b33_startup", "启动：函数调用 + 初始化开销"),
    ("b34_bitops", "微基准：位运算 2000 万次"),
    ("b35_branch", "微基准：分支预测 2000 万次"),
    ("b36_call", "微基准：函数调用 1000 万次"),
    ("b37_swap", "算法：100 万次交换排序"),
    ("b38_prime", "算法：试除法判定 10 万个素数"),
    ("b39_hash_open", "哈希表：开放寻址 50 万插入+查找"),
    ("b40_binary_search", "搜索：二分查找 100 万次"),
    ("b42_matrix_transpose", "数值：矩阵转置 500x500"),
    ("b43_gcd_lcm", "数论：GCD/LCM 100 万次"),
    ("b44_stack_sim", "数据结构：栈模拟 100 万次"),
    ("b45_accumulate", "数值：多项式求值 100 万次"),
    ("b46_strcat", "字符串：10 万次字符串拼接"),
    ("b47_bitcount", "微基准：位计数 1000 万次"),
    ("b48_sum_matrix", "数值：矩阵行求和 500x500"),
    ("b49_floyd", "图算法：Floyd-Warshall 100 节点"),
    ("b50_permute", "算法：全排列 10! 求和"),
    ("b52_io_scan", "IO：顺序扫描 100 万个整数"),
    ("b53_thread_sim", "并发：模拟 4 路并行累加"),
    ("b54_merge_sort", "排序：归并排序 10 万"),
    ("b55_hash_chain", "哈希表：链地址法 20 万插入"),
    ("b56_sieve_opt", "筛法：线性筛 200 万"),
    ("b57_pow_mod", "数论：快速幂取模 100 万次"),
    ("b58_rec_sum", "递归：递归求和 100 万"),
    ("b59_mat_vec", "数值：矩阵向量乘 500x500"),
    ("b60_murmur", "微基准：MurmurHash 100 万次"),
    ("b61_cache_scan", "微基准：缓存扫描 1000 万次"),
    ("b62_pred_branch", "微基准：不可预测分支 500 万次"),
    ("b65_random_walk", "模拟：随机游走 200 万步"),
    ("b66_integrate", "数值：数值积分 100 万步"),
    ("b67_bubble_opt", "排序：冒泡排序 5000"),
    ("b68_bit_matrix", "数值：位矩阵旋转 256x256"),
    ("b69_hash_fib", "哈希：Fibonacci 散列 50 万次"),
    ("b70_lin_search", "搜索：线性搜索 100 万次"),
    ("b71_sum_squares", "数值：平方和 100 万"),
    ("b72_sort_insert", "排序：插入排序 1 万"),
    ("b73_graph_bfs", "图算法：BFS 1000 节点"),
    ("b74_accum_poly", "数值：多项式累加 500 万"),
    ("b75_fib_matrix", "数值：矩阵快速幂 fib 1000"),
    ("b76_io_line", "IO：逐行扫描 100 万行"),
    ("b77_rec_fib", "递归：fib(25) 朴素递归"),
    ("b78_sum_digits", "数值：数位求和 100 万"),
    ("b79_binary_tree", "数据结构：BST 插入 5 万"),
    ("b81_bit_reverse", "微基准：位反转 100 万次"),
    ("b82_array_fill", "微基准：数组填充 500 万"),
    ("b83_lcg_random", "微基准：LCG 随机数 1000 万"),
    ("b84_pair_swap", "数据结构：键值对交换 100 万"),
    ("b85_count_ones", "微基准：popcount 500 万"),
    ("b86_matrix_diag", "数值：矩阵对角线求和 1000x1000"),
    ("b87_memcopy_big", "内存：mem_copy 大块 100MB（三级拷贝直连）"),
    ("b14_fibiter", "迭代 fib(5000 万)：纯循环 vs 递归对照"),
    ("b16_leibniz", "浮点：Leibniz 级数 π，2000 万项"),
    ("b18_insertion", "排序：插入排序 8 万（最坏情况移动）"),
    ("b23_lcs", "DP：最长公共子序列 1500×1500（滚动数组）"),
    ("b26_maxsub", "DP：Kadane 最大子数组 2000 万"),
    # ---- v5.65.3 perf 基线重锚（task-32）：b3/b77 DP 化后补的非 fib 递归项 ----
    # 这两项与 fib 的 c==1 单参数形状不同，不会被 binrec DP 化；目的：
    # 继续度量"递归代码生成"这条线（b3/b77 已标 algorithmic，见下）。
    ("b88_tree_recwalk", "递归：二叉树后序遍历 120 万节点 × 10 轮（子调用 + 访存混合）"),
    ("b89_grid_recursion", "递归：二维网格路径计数 12×12（约 270 万次调用）"),
]

# 算法级（algorithmic）基准：源码形状在 v5.65.3 被编译器降成另一种复杂度，
# Q/C 比值不再度量"跨语言代码生成差距"，只保留编译/运行/校验和的有效性检查。
#   · b3_recursion / b77_rec_fib：binrec 的 c==1 fib 形降为 lag-2 双累加器
#     DP（O(2^n) → O(n)，调用数 0）。Q 侧 210 ns 级、C 侧仍是朴素递归，
#     比值是"算法不同"而不是"代码生成不同"；把它们从 Δratio / 中位 / 几何
#     统计里排除，但仍校验两侧 stdout 校验和、编译与退出码。
# 这是**基准语义**的标记，不是性能豁免：agent 要单独看这两项时用
# `run.py --only b3_recursion` / `perf_gate.py --only b3_recursion` 直接跑。
ALGORITHMIC = {
    "b3_recursion": "binrec c==1 DP 化：O(2^n)→O(n)，调用数 0；Q/C 无跨语言意义",
    "b77_rec_fib": "binrec c==1 DP 化：O(2^n)→O(n)，调用数 0；Q/C 无跨语言意义",
}


# ---------------------------------------------------------------- 峰值内存采样
# 只在 Windows 上可用（psapi）。非 Windows 时 `--mem` 会退化成 0 —— 别假装有数。
if IS_WIN:
    class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
        _fields_ = [
            ("cb", wt.DWORD),
            ("PageFaultCount", wt.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]


def bounds_check_from_toml():
    """读 `[build] bounds_check`。返回 True/False；没配就 None（= 默认开）。

    v4.46：qlmc 没实现这个开关（只有 stage-0 读），所以在 run.py 里读出来
    再通过 `--no-bounds-check` 传进去。
    """
    cfg = os.path.join(ROOT, "Quelmara.toml")
    if not os.path.exists(cfg):
        return None
    sect = None
    try:
        with open(cfg, encoding="utf-8") as f:
            for line in f:
                line = line.split("#", 1)[0].strip()
                if not line:
                    continue
                if line.startswith("[") and line.endswith("]"):
                    sect = line[1:-1].strip()
                    continue
                if sect != "build" or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                if k.strip() != "bounds_check":
                    continue
                return v.strip().lower() not in ("false", "0", "no", "off")
    except OSError:
        return None
    return None


def _peak_ws(handle):
    """采样一次进程峰值工作集（字节）。非 Windows 返回 0（不假装有数）。

    v4.251：v4.113 的坏重构把本函数体误接在 `_bounds_enabled_for` 的
    `return False` 之后（不可达），且丢了 `def` 头 —— 于是 `run_once`
    的 Windows 内存采样线程调用 `_peak_ws` 时抛 NameError。只在
    `IS_WIN and sample_mem` 时触发，本地 Linux 永远看不到。
    """
    if not IS_WIN:
        return 0
    pmc = PROCESS_MEMORY_COUNTERS()
    pmc.cb = ctypes.sizeof(pmc)
    if ctypes.windll.psapi.GetProcessMemoryInfo(
            handle, ctypes.byref(pmc), pmc.cb):
        return int(pmc.PeakWorkingSetSize)
    return 0


def _bounds_enabled_for(bench_id):
    """这个基准要不要**保留**越界检查？v4.179 起由配置决定。

    优先级（高 → 低）：
      1. `--bounds-check`（KEEP_BOUNDS_FORCE）→ 全部保留；
      2. `[bench.<id>] bounds = "on" / "off"`；
      3. 默认：**关**（与 C/Go 的无检查基线对齐，v4.78 口径）。

    **历史口径必须保住**：v4.49 起 `KEEP_BOUNDS_BENCH` 是空集，所以
    基准构建一直是**默认关检查**的（`NO_BOUNDS` 只影响打印的那句提示）。
    如果这里默认改成"开"，所有基准都会慢一截，且与历史 JSON 不可比 ——
    因此默认值取"关"，[build] bounds_check 不再隐式打开基准检查
    （要开就显式 `--bounds-check` 或 `[bench.<id>] bounds = "on"`）。
    """
    if KEEP_BOUNDS_FORCE:
        return True
    ov = BENCH_OVERRIDES.get(bench_id, {}).get("bounds")
    if ov == "on":
        return True
    if ov == "off":
        return False
    return False


DEFAULT_TIMEOUT = 120.0
BUILD_COMMANDS = []


class BenchmarkError(RuntimeError):
    """基准协议/运行错误。`transient` 为真表示"值得重试一次"。

    v4.156：加 `transient` 是为了把**时钟分辨率**与真协议错误分开 ——
    macOS arm64 的 CLOCK_MONOTONIC 只有约 41.7 ns 分辨率，b75 这类
    ~350 ns 的负载会偶发测出 0，重跑一次即可，不该让整个 bench job 红。
    """

    def __init__(self, message, transient=False):
        super().__init__(message)
        self.transient = transient


def run_once(exe, args=None, sample_mem=False, timeout=DEFAULT_TIMEOUT):
    """Return the legacy (wall seconds, peak bytes, stdout) tuple on success.

    Raise BenchmarkError for nonzero exits/timeouts. Drain pipes concurrently
    with memory sampling, so verbose children cannot deadlock the sampler.
    """
    cmd = [exe] + (args or [])
    t0 = time.perf_counter()
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         text=True)
    peak = [0]
    stop = threading.Event()

    def sample():
        while not stop.is_set():
            peak[0] = max(peak[0], _peak_ws(int(p._handle)))
            stop.wait(0.002)

    sampler = None
    if sample_mem and IS_WIN:
        sampler = threading.Thread(target=sample, daemon=True)
        sampler.start()
    try:
        try:
            out, err = p.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            p.kill()
            out, err = p.communicate()
            raise BenchmarkError(f"timeout after {timeout}s: {cmd!r}; "
                                 f"stdout={out!r}; stderr={err!r}")
    finally:
        stop.set()
        if sampler is not None:
            sampler.join()
    if p.returncode != 0:
        raise BenchmarkError(f"exit code {p.returncode}: {cmd!r}; "
                             f"stdout={out!r}; stderr={err!r}")
    return time.perf_counter() - t0, peak[0], out


def parse_out(out):
    """Strict checksum lines + T + positive integer nanoseconds; no fallback."""
    lines = (out or "").splitlines()
    if lines.count("T") != 1:
        raise BenchmarkError("protocol: expected exactly one T marker")
    i = lines.index("T")
    if i == 0 or any(not line.strip() for line in lines[:i]):
        raise BenchmarkError("protocol: missing/empty checksum")
    if len(lines) != i + 2 or not re.fullmatch(r"[0-9]+", lines[i + 1]):
        raise BenchmarkError("protocol: expected one integer nanosecond line after T")
    ns = int(lines[i + 1])
    if ns <= 0:
        # v4.156：**不是协议错误，是时钟分辨率问题**。
        #
        # macOS（arm64 runner）的 `CLOCK_MONOTONIC` 分辨率约 41.7 ns
        # （24 MHz 时基），而 b75_fib_matrix 这类负载本体只有 300–400 ns：
        # 负载跑完时刻与 T0 落在同一个 tick 时，差值就是 0。
        # 这不是被测程序写错了，重跑一次几乎必然拿到非零值。
        #
        # 以前这里直接抛 BenchmarkError → 整格 FAIL → 整个 bench job 红，
        # 把真正的性能信号盖掉（v4.150/v4.153/v4.154 三次红都是它，
        # 而那三次一个是纯文档提交）。标成 transient，由 measure() 重试。
        raise BenchmarkError("protocol: nanoseconds must be positive",
                             transient=True)
    return "\n".join(lines[:i]), ns


# 单轮最多重跑几次"时钟分辨不出"的瞬间。3 次足以穿过 41.7 ns 的量化误差，
# 又不至于让一个真·空负载把 CI 卡住。
TRANSIENT_RETRIES = 3


def measure(cmd, reps, sample_mem=False, timeout=DEFAULT_TIMEOUT):
    """Retain every attempted round; any bad round invalidates the cell."""
    result = {"command": cmd, "rounds": [], "status": "ok"}
    reference = None
    for index in range(reps):
        record = {"round": index + 1}
        result["rounds"].append(record)
        try:
            attempt = 0
            while True:
                try:
                    dt, mem, out = run_once(cmd[0], cmd[1:],
                                            sample_mem=sample_mem,
                                            timeout=timeout)
                    record.update(wall_ns=int(dt * 1e9), peak_bytes=mem,
                                  stdout=out)
                    ck, ns = parse_out(out)
                    break
                except BenchmarkError as exc:
                    # 只有明确标了 transient 的（时钟分辨率）才重跑
                    if not getattr(exc, "transient", False) or \
                       attempt >= TRANSIENT_RETRIES:
                        raise
                    attempt += 1
                    record["retries"] = attempt
            record.update(checksum=ck, ns=ns)
            if reference is not None and ck != reference:
                raise BenchmarkError("checksum changed between rounds")
            reference = ck
            record["status"] = "ok"
        except (BenchmarkError, OSError) as exc:
            record.update(status="failed", error=str(exc))
            result.update(status="failed", error=str(exc))
    if result["status"] == "ok":
        result.update(checksum=reference,
                      best_ns=min(r["ns"] for r in result["rounds"]),
                      peak_bytes=max(r["peak_bytes"] for r in result["rounds"]))
    return result


def _artifact_stamp(path):
    try:
        st = os.stat(path)
        return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
    except FileNotFoundError:
        return None


def _build_run(cmd, expected_output=None, **kwargs):
    BUILD_COMMANDS.append(list(cmd))
    try:
        before = _artifact_stamp(expected_output) if expected_output else None
        result = subprocess.run(cmd, timeout=DEFAULT_TIMEOUT, **kwargs)
        if result.returncode == 0 and expected_output:
            after = _artifact_stamp(expected_output)
            if after is None or after == before or after[2] == 0:
                return subprocess.CompletedProcess(
                    cmd, 1, result.stdout or "",
                    (result.stderr or "") +
                    f"\nbuild produced no fresh nonempty artifact: {expected_output}")
        return result
    except (OSError, subprocess.TimeoutExpired) as exc:
        return subprocess.CompletedProcess(cmd, 1, "", str(exc))


def _note(notes, lang, message):
    # Preserve all build failures, not just the first one for each language.
    notes[lang] = notes.get(lang, "") + ("\n" if lang in notes else "") + message


# ---------------------------------------------------------------- 工具链探测
def find_zig():
    v = os.environ.get("ZIG")
    if v and os.path.exists(v):
        return v
    cands = [
        os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WinGet\Links\zig.exe"),
        os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WinGet\Packages"),
    ]
    if os.path.exists(cands[0]):
        return cands[0]
    for base, dirs, files in os.walk(cands[1]):
        if "zig.exe" in files:
            return os.path.join(base, "zig.exe")
    return shutil.which("zig")


def cc_command():
    """返回 (名字, 命令前缀列表)；找不到返回 (None, None)。

    v4.158：可选地把 C 侧的 **ISA 档位**钉死（`[build] c_march` / `--c-march`）。

    为什么需要：CI 的 `cc` 在 ubuntu runner 上默认 target 已含 AVX2，于是 C 侧
    自动向量化（`b70_lin_search` 一次比 4 个元素），而 qlmc 是**标量**编译器
    补不上 —— b70 因此显示 11×。本机实测同一份源码三种编法：

        gcc -O2                      811 ms
        gcc -O2 -march=native        127 ms   （6.4×，vpcmpeqq）
        gcc -O2 -fno-tree-vectorize  828 ms   （与 -O2 相同 → 差的就是向量化）

    把 `c_march` 设成基线档（例如 `x86-64-v2`）就能让两侧站在**同一张 ISA 表**
    上比较，得到"纯代码生成质量"的比值；留空则维持历史上"各家默认档"口径。
    这是用户要求的"把限制性问题改成可在配套文件里自定义"，不锁死任何一方。

    环境变量 `CC` 优先：显式给了就原样用（用户自己负责档位），不再追加 `-march`。
    """
    env = os.environ.get("CC")
    if env:
        return env.split()[0], env.split()
    march = ["-march=" + C_MARCH] if C_MARCH else []
    zig = find_zig()
    if zig:
        return "zig cc", [zig, "cc", "-O2"] + march
    for cand in ("gcc", "clang", "cc"):
        p = shutil.which(cand)
        if p:
            return cand, [p, "-O2"] + march
    return None, None


def go_exe():
    return shutil.which("go")


def qlmc_exe():
    p = os.environ.get("QLMC") or os.path.join(ROOT, "build", "qlmc.exe")
    return p if os.path.exists(p) else None


# ---------------------------------------------------------------- 各语言构建
def build_all(langs, only):
    os.makedirs(OUT, exist_ok=True)
    built = {}          # (lang, bench) -> exe 或命令
    notes = {}

    if "quelmara" in langs:
        q = qlmc_exe()
        if sys.platform == "darwin":
            notes["quelmara"] = "跳过：qlmc 没有 macOS Mach-O 后端"
        elif not q:
            notes["quelmara"] = ("跳过：build/qlmc.exe 不存在（先自举："
                                 "python tools/stage0/qlm_cli.py build "
                                 "bootstrap/qlmc/qlmc.qma --target win -o build/qlmc.exe）")
        else:
            # v4.02：**Linux 上走 qlmc 的 ELF 后端**（v3.94 加的那个）。
            # 以前这里硬编码 PE，于是 posix 上 quelmara 列永远是空的 ——
            # 只能靠 quelmara0（stage-0）凑数。现在 qlmc 自己能出 ELF，
            # 两边同台比才有意义。
            #
            # qlmc 本身是 PE 产物，在 Linux 上要用 wine 跑；
            # 它**编出来**的可执行文件是原生 ELF，直接 exec 即可。
            ELF = (not IS_WIN)
            # qlmc 是 PE 产物，Linux 上要用 wine 跑它（**只包编译器本身**，
            # 它编出来的 ELF 是原生的，直接 exec）。binfmt 的 MZ handler 会
            # 把 argv[0] 重复塞进去，所以不能用 `./qlmc.exe` 的裸执行。
            wine = os.environ.get("WINE") or shutil.which("wine") or shutil.which("wine64")
            runner = ([wine, q] if (ELF and wine) else [q])
            for b, _ in BENCHES:
                if only and b not in only:
                    continue
                src = os.path.join(HERE, "quelmara", b + ".qma")
                exe = os.path.join(OUT, "qlm_" + b + ("" if ELF else EXE))
                cmd = runner + ["build", src, "-o", exe]
                if ELF:
                    cmd += ["--target", "elf"]
                ovb = BENCH_OVERRIDES.get(b, {})
                # v4.220：逐基准优先，找不到才回落全局值。
                hm = ovb.get("heap_mb", HEAP_MB)
                if hm:
                    cmd += ["--heap-mb", str(hm)]
                sl = ovb.get("slot_limit", SLOT_LIMIT)
                if sl:
                    cmd += ["--slot-limit", str(sl)]
                # v4.167：把 [build] loop_align（循环头对齐）传给 qlmc
                # v4.200：逐基准可覆盖（`[bench.<id>] loop_align = N`）。
                la = ovb.get("loop_align")
                if la is None:
                    la = LOOP_ALIGN
                if la is not None:
                    cmd += ["--loop-align", str(la)]
                # v4.172：装载外提的两个阈值
                hp = ovb.get("hoist_per_head", HOIST_PER_HEAD)
                if hp is not None:
                    cmd += ["--hoist-per-head", str(hp)]
                hd = ovb.get("hoist_dcnt", HOIST_DCNT)
                if hd is not None:
                    cmd += ["--hoist-dcnt", str(hd)]
                # v4.179：逐基准覆盖改成**配置驱动**（`[bench.<id>] bounds = on|off`）。
                # 优先级：命令行 --bounds-check > [bench.<id>] > [build] bounds_check
                #         > 默认（关，与 C/Go 的无检查基线对齐）。
                if _bounds_enabled_for(b):
                    pass    # 保持检查：不追加 --no-bounds-check
                else:
                    cmd += ["--no-bounds-check"]
                r = _build_run(cmd, expected_output=exe, capture_output=True, text=True)
                if r.returncode != 0:
                    _note(notes, "quelmara", f"{b} 编译失败: " +
                                     (r.stdout + r.stderr).strip()[:200])
                    continue
                if ELF:
                    os.chmod(exe, 0o755)
                built[("quelmara", b)] = [exe]

    if "quelmara0" in langs:
        py = sys.executable
        cli = os.path.join(ROOT, "tools", "stage0", "qlm_cli.py")
        # stage-0 的三个后端：win = PE、native = **ELF64（Linux）**、arm64。
        # **macOS 没有后端**（它需要 Mach-O），`--target native` 在 Darwin 上
        # 产出的仍是 ELF，执行时报 `OSError: [Errno 8] Exec format error`。
        # 与其假装跑过，不如明确跳过 —— 缺口记在 docs/07-gaps.md 的平台支持表里。
        tgt = "win" if IS_WIN else "native"
        if sys.platform == "darwin":
            notes["quelmara0"] = ("跳过：stage-0 的 native 后端是 ELF64，macOS 需要 "
                                  "Mach-O（本版没有）。qlmc 也没有 Mach-O 后端。")
        # macOS 没有后端（见上）→ 整个循环跳过
        bench_ids = []
        if sys.platform != "darwin":
            bench_ids = [x for x, _ in BENCHES]
        for b in bench_ids:
            if only and b not in only:
                continue
            src = os.path.join(HERE, "quelmara", b + ".qma")
            exe = os.path.join(OUT, "qlm0_" + b + EXE)
            r = _build_run([py, cli, "build", src, "--target", tgt,
                                "-o", exe], expected_output=exe,
                               capture_output=True, text=True)
            if r.returncode != 0:
                _note(notes, "quelmara0", f"{b} 编译失败: " +
                                 (r.stdout + r.stderr).strip()[:200])
                continue
            if not IS_WIN:
                # POSIX 上刚写出来的文件没有执行位（Windows 不需要）
                os.chmod(exe, 0o755)
            built[("quelmara0", b)] = [exe]

    if "c" in langs:
        name, cc = cc_command()
        if not cc:
            notes["c"] = "跳过：本机没有 C 编译器（gcc/clang/zig 都没有）"
        else:
            for b, _ in BENCHES:
                if only and b not in only:
                    continue
                src = os.path.join(HERE, "c", b + ".c")
                exe = os.path.join(OUT, "c_" + b + EXE)
                r = _build_run(cc + ["-o", exe, src], expected_output=exe,
                                   capture_output=True, text=True)
                if r.returncode != 0:
                    _note(notes, "c", f"{b} 编译失败: " +
                                     (r.stdout + r.stderr).strip()[:200])
                    continue
                built[("c", b)] = [exe]

    if "go" in langs:
        if not go_exe():
            notes["go"] = "跳过：没有 go"
        else:
            for b, _ in BENCHES:
                if only and b not in only:
                    continue
                src = os.path.join(HERE, "go", b + ".go")
                exe = os.path.join(OUT, "go_" + b + EXE)
                if not os.path.exists(src):
                    continue
                timer = os.path.join(HERE, "go", "bench_clock_windows.go"
                                     if os.environ.get("GOOS", "windows" if IS_WIN else "") == "windows"
                                     else "bench_clock_other.go")
                r = _build_run([go_exe(), "build", "-o", exe, src, timer], expected_output=exe,
                                   capture_output=True, text=True,
                                   cwd=os.path.join(HERE, "go"))
                if r.returncode != 0:
                    _note(notes, "go", f"{b} 编译失败: " +
                                     (r.stdout + r.stderr).strip()[:200])
                    continue
                built[("go", b)] = [exe]

    if "python" in langs:
        py = sys.executable
        for b, _ in BENCHES:
            if only and b not in only:
                continue
            built[("python", b)] = [py, os.path.join(HERE, "python", b + ".py")]

    # ---- v3.99：数据驱动的多语言接入（v3.99 起从 c/go/python 扩到 11 种）----
    #
    # 每种语言只要在 `EXTRA_LANGS` 里登记 (扩展名, 找编译器, 拼构建命令,
    # 可选的自有 build 目录)，下面这段就统一处理。**没有编译器就明确跳过
    # 并记进 notes**，不假装测过。
    for lang in langs:
        if lang not in EXTRA_LANGS:
            continue
        ext, find_cc, mk_cmd, need_dir = EXTRA_LANGS[lang]
        cc = find_cc()
        if not cc:
            notes[lang] = f"跳过：没有找到 {lang} 的编译器（{EXTRA_HINT.get(lang, '')}）"
            continue
        for b, _ in BENCHES:
            if only and b not in only:
                continue
            src = os.path.join(HERE, lang, b + ext)
            if not os.path.exists(src):
                continue
            exe = os.path.join(OUT, lang + "_" + b + EXE)
            cmd = mk_cmd(cc, src, exe)
            r = _build_run(cmd, expected_output=exe, capture_output=True, text=True,
                               cwd=os.path.join(HERE, lang) if need_dir else None)
            if r.returncode != 0:
                _note(notes, lang, f"{b} 编译失败: " +
                                 (r.stdout + r.stderr).strip()[:200])
                continue
            built[(lang, b)] = [exe]

    return built, notes


# ---------------------------------------------------------------- 主流程
# quelmara = stage-1 qlmc；quelmara0 = stage-0 参考编译器。
# 两者均可生成 Windows PE 和 Linux ELF，均没有 macOS Mach-O 后端。
LANGS = ["quelmara", "quelmara0", "c", "go", "python",
         "cpp", "rust", "zig", "nim", "d", "csharp", "ada", "fortran"]

# v3.99：数据驱动接入。每项 = (源码扩展名, 找编译器, 拼命令, 是否在语言目录里构建)
#
# **为什么用数据而不是每种语言写一段 if**：原来 c/go/python 各写了一段，
# 加第 4 种就要复制一遍 20 行。现在加语言只改这张表。
#
# 找编译器的顺序是"优先用 PATH 里第一个能跑通的"，找不到就 `None`
# → 上层明确跳过并在结果里写"Why"，**不假装测过**。
def _find(*names):
    def f():
        for n in names:
            p = shutil.which(n)
            if p:
                return p
        return None
    return f


EXTRA_LANGS = {
    # Prefer the explicitly configured C++ toolchain; CI uses zig c++ on Windows.
    # v4.158：C++ 侧也遵守 `[build] c_march`，否则 C 与 C++ 会在不同 ISA 表上。
    "cpp": (".cpp", lambda: os.environ.get("CXX") or _find("g++", "clang++")(),
            lambda cc, src, out: ([cc, "c++"] if os.path.basename(cc).lower() in ("zig", "zig.exe") else [cc]) +
                                  ["-O2"] + (["-march=" + C_MARCH] if C_MARCH else []) +
                                  ["-I", os.path.join(HERE, "c"), "-o", out, src], False),
    # Rust：bench/*.rs 里自己做了单调时钟，rustc -O
    "rust": (".rs", _find("rustc"),
             lambda cc, src, out: [cc, "-O", "-o", out, src], False),
    # Zig：`zig build-exe -O ReleaseFast`
    "zig": (".zig", _find("zig"),
            lambda cc, src, out: [cc, "build-exe", "-O", "ReleaseFast",
                                  "-femit-bin=" + out, src], False),
    # Nim：`nim c -d:release --out:...`（要 --hints:off 免得刷屏）
    "nim": (".nim", _find("nim"),
            lambda cc, src, out: [cc, "c", "-d:release", "--hints:off",
                                  "--out:" + out, src], False),
    # D（LDC）
    "d": (".d", _find("ldc2"),
          lambda cc, src, out: [cc, "-O3", "-of=" + out, src], False),
    # C#（.NET）。**只支持 net6+ 的 top-level program**，且构建慢，
    # 所以单独放在 csharp/ 目录里用 `dotnet run` 不方便——改成
    # 预生成 .csproj 太复杂，这里用 `csc`/`dotnet script` 都不可靠，
    # 暂时只登记不启用（见 EXTRA_HINT）。
    "ada": (".adb", _find("gnatmake"),
            lambda cc, src, out: [cc, "-O2", "-o", out, src], False),
    "fortran": (".f90", _find("gfortran"),
                lambda cc, src, out: [cc, "-O2", "-o", out, src], False),
    # Java：javac 编到临时目录，run() 用 `java -cp <dir> Main` 跑（无包名）。
    # 源码必须是 `public class Main`（toolchain 约定，见 verify_lang.py）。
    "java": (".java", _find("javac"),
             lambda cc, src, out: [cc, "-d", out + ".d", src], True),
    # C#：需要 .NET SDK（dotnet）。本机若无 dotnet 则 runner 跳过并写进 notes，
    # 不假装测过；CI 的 windows runner 有 dotnet，可真跑。
    "csharp": (".cs", _find("dotnet", "csc"),
               lambda cc, src, out: [cc, "build", "-c", "Release", "-o",
                                     out + ".bin", src], True),
}

EXTRA_HINT = {
    "cpp": "g++ / clang++",
    "rust": "rustc（rustup component）",
    "zig": "zig（ziglang.org 下载版）",
    "nim": "nim（choosenim）",
    "d": "ldc2（D 的 LLVM 版）",
    "ada": "gnat（GNAT Community / gnatmake）",
    "fortran": "gfortran（gcc-fortran 包）",
}


def report_checksums(fails, rows):
    """Never describe one implementation or incomplete coverage as a cross-check."""
    for r in rows:
        print(f"[{r['validation'].upper()}] {r['bench']}: "
              f"{len(r['out'])} successful implementations")
        if r["validation"] == "mismatch":
            for lang, checksum in r["out"].items():
                print(f"  {lang}: {checksum!r}")
        for lang, cell in r["results"].items():
            if cell["status"] != "ok":
                print(f"  [{cell['status'].upper()}] {lang}: {cell.get('error', '')}")
    verified = sum(r["validation"] == "cross_language_pass" for r in rows)
    print(f"\n跨语言校验通过：{verified}/{len(rows)}；单实现仅验证各轮一致，不代表跨语言通过。")
    return 1 if fails else 0


def compiler_metadata():
    """Record exact invocations and file hashes without extra compiler runs."""
    paths = {shutil.which(cmd[0]) or os.path.abspath(cmd[0])
             for cmd in BUILD_COMMANDS}
    paths.update((qlmc_exe(), os.path.join(ROOT, "tools", "stage0", "qlm_cli.py")))
    identities = []
    for path in sorted(p for p in paths if p):
        identity = {"path": path}
        try:
            with open(path, "rb") as source:
                digest = hashlib.sha256()
                for chunk in iter(lambda: source.read(1024 * 1024), b""):
                    digest.update(chunk)
            identity["sha256"] = digest.hexdigest()
        except OSError as exc:
            identity["error"] = str(exc)
        identities.append(identity)
    return {"invocations": list(BUILD_COMMANDS), "identities": identities}


def save_results(path, args, notes, rows, exit_code):
    payload = {
        "schema_version": 1, "timing": "in_process_ns_min",
        "platform": {"system": platform.system(), "release": platform.release(),
                     "machine": platform.machine(), "processor": platform.processor(),
                     "python": sys.version},
        "compilers": compiler_metadata(), "options": vars(args),
        "build_options": {"heap_mb": HEAP_MB, "no_bounds": NO_BOUNDS,
                          "keep_bounds_force": KEEP_BOUNDS_FORCE,
                          "keep_bounds_benches": sorted(KEEP_BOUNDS_BENCH),
                          "bench_overrides": dict(BENCH_OVERRIDES)},
        "notes": notes, "benchmarks": rows, "exit_code": exit_code,
    }
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as target:
        json.dump(payload, target, ensure_ascii=False, indent=2)
        target.write("\n")
    print(f"JSON: {path}")


def _update_toml_bench(path, bid, key, value):
    """把 `[bench.<bid>]` 的 `key = value` 写进 Quelmara.toml（保留注释/其它键）。

    v4.223：`--tune-write` 用。只做最小文本编辑 —— 找到同名段就更新键，
    没有就追加一段；不重排、不重写注释。
    """
    with open(path, "r", encoding="utf-8") as f:
        lines = f.read().splitlines()
    header = f"[bench.{bid}]"
    start = None
    for i, line in enumerate(lines):
        if line.strip() == header:
            start = i
            break
    if start is None:
        lines.extend(["", header, f"{key} = {value}"])
    else:
        end = len(lines)
        for j in range(start + 1, len(lines)):
            t = lines[j].strip()
            if t.startswith("[") and t.endswith("]"):
                end = j
                break
        found = None
        for j in range(start + 1, end):
            if lines[j].split("=")[0].strip() == key:
                found = j
                break
        if found is not None:
            lines[found] = f"{key} = {value}"
        else:
            lines.insert(start + 1, f"{key} = {value}")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


# v4.226：`--tune` 可扫的三个旋钮。键名与 `[bench.<id>]` / 命令行一致，
# 顺序即"逐轴下降"的顺序（见 `_tune_axes`）。
TUNE_KNOBS = ("loop_align", "hoist_per_head", "hoist_dcnt")


def _tune_list(raw, knob):
    """把 `--tune-<knob> 1,2,3` 解析成有序去重列表；空串 → None（不扫这轴）。"""
    if raw is None:
        return None
    raw = str(raw).strip()
    if not raw:
        return None
    try:
        return sorted({int(x) for x in raw.split(",") if x.strip()})
    except ValueError:
        raise ValueError(f"--tune-{knob.replace('_', '-')} 需要逗号分隔的整数")


def _tune_axes(args):
    """把命令行拆成 `{knob: [候选值...]}`，只保留真的给了候选的轴。

    v4.226 之前只扫 `loop_align` 一个轴；目标里的"逐基准 loop_align/hoist"
    要求三个轴都能扫。**不做笛卡尔积**：三个轴各 4 个候选就是 64 次全链路
    重编，而这三个旋钮互相干扰不强（都是"每循环头外提几条 / 循环体多复杂 /
    循环头对齐到几字节"），逐轴下降（coordinate descent）两轮就收敛，
    成本只有线性。`--tune-rounds` 控制轮数。
    """
    out = {}
    for knob in TUNE_KNOBS:
        vals = _tune_list(getattr(args, "tune_" + knob, None), knob)
        if vals:
            out[knob] = vals
    if not out:
        # 一个都没给 → 保持 v4.223 的默认口径（只扫 loop_align 默认候选）。
        out["loop_align"] = _tune_list(args.tune_aligns, "loop_align") or [0, 8, 16, 32]
    return out


def _tune_measure(bench_id, knob, value, reps, tmp_json):
    """用给定旋钮跑一次全链路，返回 (ns, ok)。ns 为 None 表示这一轮没拿到数。

    **仍然走子进程 + 完整链路**：构建、跨语言校验和、min-of-N 全部复用
    `main()`，避免把跑分逻辑复制一份。命令行显式传该旋钮，覆盖 TOML。
    """
    cmd = [sys.executable, os.path.abspath(__file__),
           "--langs", "quelmara", "c", "--only", bench_id,
           "--reps", str(reps), "--require-complete", "--json", tmp_json,
           "--" + knob.replace("_", "-"), str(value)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    ns = None
    ok = r.returncode == 0 and os.path.isfile(tmp_json)
    if ok:
        try:
            with open(tmp_json, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            d, ok = {}, False
        rows = d.get("benchmarks") or d.get("results") or []
        for row in rows:
            if row.get("bench") == bench_id:
                t = (row.get("t") or {}).get("quelmara")
                # run.py 的 JSON 里 t 的单位是**秒**；tune 内部统一用 ns。
                if t:
                    ns = float(t) * 1e9
                ok = ok and bool((row.get("out") or {}).get("quelmara"))
                break
    return ns, ok, r


def tune(args):
    """v4.223 起：逐基准扫编译旋钮，取最小耗时并报告/写回 Quelmara.toml。

    为什么用子进程：正常跑分的构建/校验/计时都封装在 main() 里，
    调参只需"换一个旋钮值再跑一遍"。子进程调用本文件既能复用全链路
    （含跨语言校验和），又不必把 main() 拆成可重入函数。

    v4.226：从"只扫 loop_align"扩到 `loop_align` / `hoist_per_head` /
    `hoist_dcnt` 三轴，逐轴下降（不做笛卡尔积），并把**每一轴的最优值**
    都写回 `[bench.<id>]`。

    默认只扫**已经有 `[bench.<id>]` 覆盖**的基准，
    `--only` 指定别的，`--tune-all` 才扫全部 76 项（数小时）。
    """
    try:
        axes = _tune_axes(args)
    except ValueError as e:
        print(f"[tune] {e}")
        return 2
    rounds = max(1, int(getattr(args, "tune_rounds", 1) or 1))
    toml_path = os.path.join(ROOT, "Quelmara.toml")
    if args.only:
        ids = list(args.only)
    elif args.tune_all:
        ids = [b for b, _ in BENCHES]
    else:
        ids = sorted(bench_overrides_from_toml().keys())
        if not ids:
            print("[tune] 没有已覆盖的基准；用 --only <id...> 或 --tune-all")
            return 2
    grid = "、".join(f"{k} {v}" for k, v in axes.items())
    print(f"[tune] 基准 {len(ids)} 项 × {grid} × reps {args.reps} × {rounds} 轮")
    if len(ids) > 8:
        print("[tune] 警告：项目较多，可能跑很久（每项都要重新构建+跨语言校验）")
    tmp_json = os.path.join(OUT, "_tune_tmp.json")
    best = {}       # bench -> {"knobs": {...}, "ns": float}
    for b in ids:
        print(f"[tune] {b}")
        cur = {}            # 当前该基准的旋钮取值（未扫的轴不出现）
        cur_ns = None
        for rd in range(rounds):
            improved = False
            for knob, vals in axes.items():
                per = []
                for v in vals:
                    ns, ok, r = _tune_measure(b, knob, v, args.reps, tmp_json)
                    per.append((v, ns, ok))
                    if ok and ns:
                        print(f"        r{rd + 1} {knob}={v:<3} {ns/1e6:9.3f} ms")
                    else:
                        tail = (r.stdout + r.stderr).strip().splitlines()
                        print(f"        r{rd + 1} {knob}={v:<3} FAIL："
                              f"{tail[-1][:70] if tail else 'rc=' + str(r.returncode)}")
                good = [(ns, v) for v, ns, ok in per if ok and ns]
                if not good:
                    continue
                ns, v = min(good)
                if cur_ns is None or ns < cur_ns:
                    improved = True
                cur[knob] = v
                cur_ns = ns
            if not improved and rd > 0:
                break       # 这一轮没有任何轴变好 → 已收敛
        if cur_ns is not None:
            best[b] = {"knobs": dict(cur), "ns": cur_ns}
    if not best:
        print("[tune] 没有可用的测量结果")
        return 1
    cols = [k for k in TUNE_KNOBS if any(k in v["knobs"] for v in best.values())]
    print()
    print("基准                " + "".join(f"{c:>16}" for c in cols) + "        耗时")
    print("-" * (20 + 16 * len(cols) + 14))
    for b in ids:
        if b in best:
            row = "".join(f"{best[b]['knobs'].get(c, '-'):>16}" for c in cols)
            print(f"{b:<20}{row}   {best[b]['ns']/1e6:8.3f} ms")
    print("-" * (20 + 16 * len(cols) + 14))
    print("把下面几段写进 Quelmara.toml 的 [bench.<id>] 即可（或用 --tune-write）：")
    for b in ids:
        if b in best:
            print(f"  [bench.{b}]")
            for k in cols:
                if k in best[b]["knobs"]:
                    print(f"  {k} = {best[b]['knobs'][k]}")
    if args.tune_write:
        for b, info in best.items():
            for k, v in info["knobs"].items():
                _update_toml_bench(toml_path, b, k, v)
        print(f"[tune] 已写回 {toml_path}")
    return 0


def main():
    global OUT
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT,
                    help="每轮运行超时秒数（默认 120）")
    ap.add_argument("--output-dir", default=OUT,
                    help="构建输出目录；并行或不同检查配置必须使用独立目录")
    ap.add_argument("--json", default=None,
                    help="结果 JSON 路径（默认输出目录下 results.json）")
    ap.add_argument("--only", nargs="*", default=None)
    ap.add_argument("--langs", nargs="+", choices=LANGS, default=LANGS)
    ap.add_argument("--markdown", action="store_true")
    ap.add_argument("--require-complete", action="store_true",
                    help="缺少任何请求的语言或基准时失败，适用于完整基准门禁")
    ap.add_argument("--mem", action="store_true", help="同时采峰值内存（慢）")
    ap.add_argument("--no-bounds-check", action="store_true",
                    help="关掉 vec 越界检查（对应 [build] bounds_check = false）")
    ap.add_argument("--bounds-check", action="store_true",
                    help="强制保留所有基准的 vec 越界检查（覆盖 v4.78 默认关检查的公平性设置）")
    ap.add_argument("--heap-mb", type=int, default=None,
                    help="传给 qlmc 的堆上限（MB）。不填则读 Quelmara.toml "
                         "的 [memory] heap_limit_mb")
    ap.add_argument("--slot-limit", type=int, default=None,
                    help="传给 qlmc 的帧槽上限（64..512）。不填则读 "
                         "Quelmara.toml 的 [build] slot_limit")
    ap.add_argument("--loop-align", type=int, default=None,
                    help="传给 qlmc 的循环头对齐字节数（0..64，0 = 关掉）。不填则读 "
                         "Quelmara.toml 的 [build] loop_align")
    ap.add_argument("--hoist-per-head", type=int, default=None,
                    help="传给 qlmc 的每循环头外提条数上限（1..8）。"
                         "不填则用 qlmc 的编译期默认（1）")
    ap.add_argument("--hoist-dcnt", type=int, default=None,
                    help="传给 qlmc 的外提寄存器压力阈值（不同临时值种类数上限）。"
                         "不填则用 qlmc 的编译期默认（5）")
    ap.add_argument("--c-march", default=None, metavar="ARCH",
                    help="C 侧的 -march=<ARCH> 档位（如 x86-64-v2）。不填则读 "
                         "Quelmara.toml 的 [build] c_march；两者都没有就不加")
    # v4.223：**自动调参**。把"某台机器实测出来的逐基准经验值"从人肉扫描
    # 变成一条命令：对每个基准试一组 loop_align，取最小耗时，报告/写回
    # Quelmara.toml 的 [bench.<id>] 段。
    ap.add_argument("--tune", action="store_true",
                    help="自动扫描逐基准 loop_align（默认只扫已有 "
                         "[bench.<id>] 覆盖的基准；配合 --only 指定基准）")
    ap.add_argument("--tune-all", action="store_true",
                    help="--tune 时扫描全部 76 项（很慢，需数小时）")
    ap.add_argument("--tune-aligns", default="0,8,16,32",
                    help="--tune 的 loop_align 候选（逗号分隔，默认 0,8,16,32）")
    # v4.226：把可扫的旋钮从 1 个扩到 3 个（逐轴下降，不做笛卡尔积）。
    # 空串 = 不扫这一轴；不写 `--tune-loop-align` 时回落到 `--tune-aligns`。
    ap.add_argument("--tune-loop-align", default=None, metavar="LIST",
                    help="--tune 的 loop_align 候选（覆盖 --tune-aligns）")
    ap.add_argument("--tune-hoist-per-head", default=None, metavar="LIST",
                    help="--tune 的 hoist_per_head 候选（1..8，逗号分隔）")
    ap.add_argument("--tune-hoist-dcnt", default=None, metavar="LIST",
                    help="--tune 的 hoist_dcnt 候选（0..64，逗号分隔）")
    ap.add_argument("--tune-rounds", type=int, default=1, metavar="N",
                    help="--tune 逐轴下降的轮数（默认 1；2 轮用于确认收敛）")
    ap.add_argument("--tune-write", action="store_true",
                    help="--tune 后把每个基准的最优旋钮值写回 Quelmara.toml")
    args = ap.parse_args()
    OUT = os.path.abspath(args.output_dir)
    args.output_dir = OUT
    if args.json is None:
        args.json = os.path.join(OUT, "results.json")
    if args.reps <= 0:
        ap.error("--reps must be positive")
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        ap.error("--timeout must be finite and positive")
    if args.only and set(args.only) - {b for b, _ in BENCHES}:
        ap.error("--only contains unknown benchmark IDs")
    args.langs = list(dict.fromkeys(args.langs))
    BUILD_COMMANDS.clear()
    # v4.223：自动调参模式在正常构建/跑分之前分叉出去。
    if args.tune:
        return tune(args)
    # v4.45：命令行 > Quelmara.toml > 不传（qlmc 用编译期默认）
    global HEAP_MB
    HEAP_MB = args.heap_mb if args.heap_mb else heap_mb_from_toml()
    global NO_BOUNDS, KEEP_BOUNDS_FORCE, BENCH_OVERRIDES, KEEP_BOUNDS_BENCH
    NO_BOUNDS = args.no_bounds_check or (bounds_check_from_toml() is False)
    KEEP_BOUNDS_FORCE = args.bounds_check
    # v4.179：逐基准覆盖从 `[bench.<id>]` 段读（不再是写死的集合）。
    BENCH_OVERRIDES = bench_overrides_from_toml()
    # 兼容旧 JSON 字段 `keep_bounds_benches`：把 bounds="on" 的基准列出来。
    KEEP_BOUNDS_BENCH = {b for b, ov in BENCH_OVERRIDES.items()
                         if ov.get("bounds") == "on"}
    if BENCH_OVERRIDES:
        print(f"[bench] 逐基准覆盖 {len(BENCH_OVERRIDES)} 条"
              f"（Quelmara.toml [bench.<id>]）")
    if NO_BOUNDS:
        print("[bounds] 越界检查已关（更快，越界即 UB）")
    if HEAP_MB:
        print(f"[heap] 堆上限 {HEAP_MB} MB"
              f"（{'命令行 --heap-mb' if args.heap_mb else 'Quelmara.toml'}）")
    # v4.155：帧槽上限，同样"命令行 > Quelmara.toml > 不传"
    global SLOT_LIMIT, LOOP_ALIGN, HOIST_PER_HEAD, HOIST_DCNT
    SLOT_LIMIT = args.slot_limit if args.slot_limit else slot_limit_from_toml()
    LOOP_ALIGN = args.loop_align if args.loop_align is not None else loop_align_from_toml()
    HOIST_PER_HEAD = (args.hoist_per_head if args.hoist_per_head is not None
                      else hoist_per_head_from_toml())
    HOIST_DCNT = (args.hoist_dcnt if args.hoist_dcnt is not None
                  else hoist_dcnt_from_toml())
    if SLOT_LIMIT:
        print(f"[slot] 帧槽上限 {SLOT_LIMIT}"
              f"（{'命令行 --slot-limit' if args.slot_limit else 'Quelmara.toml'}）")
    # v4.158：C 侧 ISA 档位（同 ISA 表比较用）。留空 = 编译器默认档。
    global C_MARCH
    C_MARCH = (args.c_march if args.c_march is not None
               else c_march_from_toml()) or ""
    if C_MARCH:
        print(f"[march] C 侧 -march={C_MARCH}"
              f"（{'命令行 --c-march' if args.c_march is not None else 'Quelmara.toml'}）"
              " —— 与标量 qlmc 同 ISA 表比较")

    built, notes = build_all(args.langs, args.only)
    for k, v in notes.items():
        print(f"[{k}] {v}")

    # Retain every requested column/row, including entirely missing builds.
    langs = args.langs
    rows = []
    fails = []
    for b, desc in BENCHES:
        if args.only and b not in args.only:
            continue
        rec = {"bench": b, "desc": desc, "t": {}, "mem": {}, "out": {},
               "results": {}}
        for lang in langs:
            if (lang, b) not in built:
                rec["results"][lang] = {
                    "status": ("failed" if f"{b} 编译失败:" in notes.get(lang, "")
                               else "missing"), "rounds": [],
                    "error": notes.get(lang, "source/build unavailable or unsupported")}
                continue
            cell = measure(built[(lang, b)], args.reps, args.mem, args.timeout)
            rec["results"][lang] = cell
            if cell["status"] == "ok":
                rec["t"][lang] = cell["best_ns"] / 1e9
                rec["mem"][lang] = cell["peak_bytes"]
                rec["out"][lang] = cell["checksum"]
        mismatch = len(set(rec["out"].values())) > 1
        failed = any(c["status"] == "failed" for c in rec["results"].values())
        missing = any(c["status"] == "missing" for c in rec["results"].values())
        if mismatch:
            rec["validation"] = "mismatch"
        elif failed:
            rec["validation"] = "failed"
        elif missing:
            rec["validation"] = "incomplete"
        elif len(rec["out"]) >= 2:
            rec["validation"] = "cross_language_pass"
        else:
            rec["validation"] = "single_language_unverified"
        if mismatch or failed or (missing and args.require_complete):
            fails.append(b)
            if mismatch or failed:
                rec["t"].clear()  # A failure invalidates comparative timing.
        rows.append(rec)

    exit_code = report_checksums(fails, rows)
    if not any(r["out"] for r in rows):
        print("没有任何有效的基准结果。")
        exit_code = 1
    save_results(args.json, args, notes, rows, exit_code)

    # ---- 输出 ----
    if args.markdown:
        print()
        head = "| 基准 | 规模/说明 | " + " | ".join(langs) + " | 最快/最慢 |"
        print(head)
        print("|" + "---|" * (len(langs) + 3))
        for r in rows:
            ts = [r["t"][l] for l in langs if l in r["t"]]
            ratio = (max(ts) / max(min(ts), 1e-9)) if len(ts) > 1 else 0
            cells = []
            for l in langs:
                cells.append(f"{r['t'][l]*1000:.1f}" if l in r["t"] else "—")
            print(f"| `{r['bench']}` | {r['desc']} | " + " | ".join(cells) +
                  f" | {ratio:.0f}× |")
        print("\n单位：毫秒（min of %d）" % args.reps)
        # **校验和门禁在 markdown 模式下也必须走**（CI 用的就是 --markdown）。
        # 以前这里直接 return 0，于是"某个语言写错了"在 CI 上是静默的 ——
        # 而校验和一致是整张表的前提，不一致时时间数字一概不能看。
        return exit_code

    print()
    w = 13
    print(f"{'基准':<{w}}" + "".join(f"{l:>13}" for l in langs) +
          f"{'最快/最慢':>11}")
    print("-" * (w + 13 * len(langs) + 11))
    for r in rows:
        ts = [r["t"][l] for l in langs if l in r["t"]]
        ratio = (max(ts) / min(ts)) if len(ts) > 1 else 0
        line = f"{r['bench']:<{w}}"
        for l in langs:
            line += (f"{r['t'][l]*1000:>12.1f} " if l in r["t"]
                     else f"{'—':>12} ")
        line += f"{ratio:>10.0f}×"
        print(line)
    print("-" * (w + 13 * len(langs) + 11))
    print(f"单位：毫秒（min of {args.reps}）。本机 VBS 噪声大，只做同表横向比较。")

    return exit_code


if __name__ == "__main__":
    sys.exit(main())
