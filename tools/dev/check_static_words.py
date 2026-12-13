#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""`static_word(i)` 槽位登记表门禁（v3.23）。

## 为什么需要它

`static_word(i)` 返回"进程级第 i 个 8 字节静态字"的地址（共 32 个）。
它是语言里**唯一**的进程级可变全局通道 —— 协议库（http / ws / sse）、
日志、定时器、reactor 都靠它把状态放到回调能读到的位置。

**它没有边界检查，也没有登记表。** 实现是：

    off = i << 3
    addr = 静态区基址 + off

于是有两个静默失败模式：

1. **越界**：`static_word(120)` 会写到静态区之外，踩别的全局数据或崩。
2. **抢槽**：两个模块用了同一个 `i`，互相覆盖对方的状态指针。
   这种更常见，也更难查 —— 症状是"用了 A 之后 B 就坏了"，
   而两个模块的代码单独看都没问题。

v3.22 就踩到过一次（测试夹具借用了 120–123），
v3.23 复查时发现**四处真实抢槽**，其中一处会让 `std/log` + `std/timer`
同时使用时静默崩溃。

## 判据

扫描 `std/**/*.qma`，把每一处 `static_word(...)` 解析成**具体槽位号**，
按槽位归组。解析要跨过三层间接：

1. **注释** —— `// static_word(13) = ...` 这种说明文字不是占用。
2. **常量** —— `const _SINK_W = 13` 之后的 `static_word(_SINK_W)`。
3. **辅助函数** —— `log` 的状态全走 `_get(w)` / `_set(w, v)`，
   槽位号在**调用点**（`_get(_SINK_W)`）才定下来。

解析不出来的（参数是运行期变量）单独警告，因为它绕过了整个机制。

然后判定：

* 同一槽位被**多个模块**占用 → FAIL（抢槽）
* 槽位 ≥ 32 → FAIL（越界）
* 某模块占了槽位但**没在 REGISTRY 里登记** → FAIL（登记表过期）
* REGISTRY 里登记了但**源码里找不到** → FAIL（登记表过期）
* REGISTRY 记的模块与源码占用者不符 → FAIL（归属不符）

## v5.4：编译器侧 `SW_*` 定义表（**槽号别名是静默破坏安全特性的 P0**）

`bootstrap/qlmc/qlmc.qma` 自己也用 `static_word` 存编译期状态，槽号写在
`const SW_* = N` 定义表里。v5.3 及以前，这张表和 std 的 0..63 **共用同一段**，
而且有一类别名**靠人工列清单永远会漏**：

    泛型模板表 = SW_GT_BASE + t*GT_STRIDE + k     （t = 0..GT_MAX-1, k = 0..3）

v3.73 把 `SW_GT_BASE` 定成 8，v3.94/v4.167 又把 `SW_HEAPMB=8` /
`SW_NOBOUNDS=9` / `SW_TRACE=10` / `SW_LOOPALIGN=11` 定在模板表的前 4 个槽。
后果：**源码里只要有 1 个泛型模板**，parse 期 `_gt_add` 就把槽 8..11 写成
模板字段，lowering 期 `_no_bounds()` 读到的就不再是 0 —— str 下标的
fail-fast 整段被跳过（`s[9]` 静默读越界字节、rc=0）。`--trace` / `--heap-mb`
同样被吃掉。

所以判据必须**从 `SW_GT_BASE` 推导区间**，而不是人工列模板槽：

* 同一槽号被两个 `SW_*` 名字定义 → FAIL（**别名**）
* 槽号 ≥ `STATIC_SLOTS` → FAIL（越界）
* 编译器私有 `SW_*` 必须落在 **64..127**；目标程序 ABI
  （仅 `SW_HEAPSET` / `SW_HEAPRES`，被生成的目标程序用）必须落在 **0..63**
* 从 `SW_GT_BASE` 推导模板表区间 `GT_BASE .. GT_BASE + GT_MAX*GT_STRIDE - 1`，
  **断言该区间与任何其它 `SW_*` 都不重叠** —— 8..11 那条漏检正是靠这条补的
* 编译器私有槽的**并集**（`SW_*` 定义值 ∪ 模板表区间）必须正好铺满 64..127：
  少一个 = 有死槽/漏登记，多一个 = 串区
* `STATIC_SLOTS` 三处必须一致：本文件 `SLOTS`、`qlmc.qma`、stage-0
  `qlm_native.py`（历史上就是两份常量各写各的才会漂移）
* std 侧只许用 0..63，且**禁止**占 60/61（`heap_set_limit_mb` /
  `heap_reserved_mb` 的目标程序 ABI 槽）

用法：
    python tools/dev/check_static_words.py          # 判定
    python tools/dev/check_static_words.py -v       # 打印完整槽位表
    python tools/dev/check_static_words.py --table  # 只打印源码实际占用（用于重建 REGISTRY）

退出码：0 = 通过 / 1 = 有冲突或登记表不一致。
"""
import argparse
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STD = os.path.join(ROOT, "std")
SLOTS = 128  # 与 qlmc.qma / qlm_native.py 的 STATIC_SLOTS 一致

# ---- v5.4：编译器私有槽与目标程序 ABI 的硬分区 ----
#
#   0..63   目标程序 ABI（std 0..39、heap 内建 60/61、其余空闲）
#   64..127 编译器私有（qlmc.qma 的 SW_*）
#
# 60/61 是**目标程序**的槽：只有 qlmc 生成的产物会在运行期读写
# `heap_set_limit_mb` / `heap_reserved_mb` 的状态，qlmc 进程自己不碰。
COMPILER_LO = 64
COMPILER_HI = 127
TARGET_ABI = {"SW_HEAPSET", "SW_HEAPRES"}

QLMC_QMA = os.path.join(ROOT, "bootstrap", "qlmc", "qlmc.qma")
STAGE0_PY = os.path.join(ROOT, "tools", "stage0", "qlm_native.py")

CALL = re.compile(r"static_word\(\s*([A-Za-z_0-9]\w*)\s*\)")
CONST = re.compile(r"^\s*const\s+([A-Za-z_]\w*)\s*=\s*(\d+)\s*$", re.M)
# 顶层函数：fn name(params) / pub fn name(params)
FUNC = re.compile(r"^(?:pub\s+)?fn\s+([A-Za-z_]\w*)\s*\(([^)]*)\)", re.M)

# ---------------------------------------------------------------------------
# 登记表：槽位 -> (模块列表, 用途)
#
# **这张表是唯一的权威**。加新槽位必须同时改这里与源码；
# 只改源码会被门禁打回，只改这里也会。
#
# 模块写成**列表**只允许一种情况：http / ws / sse 三个服务端框架
# **共享**同一个回调通道槽 —— 同一个机制、同一个槽，不是冲突。
# 除此之外任何共享都是 bug。
#
# 共享与抢槽是两件事，判据不同：
#
#   抢槽 = 两个模块**互不知情**地用同一个号 -> 必须改
#   共享 = 多个模块**约定**用同一个号，且布局一致、生命周期不重叠 -> 登记即可
#
# 共享槽位额外要求：所有共享者必须调**同一个**状态块构造函数，
# 否则就是"按 A 的布局读 B 的块"，那其实是抢槽。由 SHARED_LAYOUT 声明并校验。
#
# v3.23 重排：原来 log 与 timer 抢 13/14、log 与 reactor 抢 15、
# log 与 sync 抢 28/29 —— 其中 log+timer 那条实测会让程序**静默崩溃**。
# ---------------------------------------------------------------------------
# 共享槽位的布局一致性声明：槽位 -> 所有共享者都必须调用的构造函数
SHARED_LAYOUT = {
    0: "conn_state_new",
}

REGISTRY = {
    0:  (["std/http", "std/ws", "std/sse"],
         "连接状态块（三个服务端框架共享的回调通道）"),    1:  (["std/http"], "解析失败码"),
    2:  (["std/http"], "路由/中间件表"),
    6:  (["std/gzip"], "CRC32 查表指针"),
    8:  (["std/rand"], "xorshift64* 状态（0 = 未播种）"),
    11: (["std/net/core"], "协议库全局自旋锁"),
    12: (["std/aes"], "sbox/inv_sbox 表指针"),
    13: (["std/timer"], "堆块指针"),
    14: (["std/timer"], "存活块指针"),
    15: (["std/net/reactor"], "reactor 全局状态块指针"),
    17: (["std/logfile"], "路径字节指针"),
    18: (["std/logfile"], "路径长度"),
    19: (["std/logfile"], "轮转阈值（字节）"),
    20: (["std/logfile"], "保留份数"),
    21: (["std/logfile"], "文件句柄（0=未打开 -1=失败）"),
    22: (["std/logfile"], "当前文件已写字节"),
    23: (["std/logfile"], "缓冲块指针"),
    24: (["std/logfile"], "缓冲已用字节"),
    25: (["std/logfile"], "累计轮转次数"),
    26: (["std/logfile"], "是否同时打控制台"),
    27: (["std/logfile"], "写锁句柄（0 = 还没建）"),
    28: (["std/sync"], "park 函数指针（park_on）"),
    29: (["std/sync"], "wake 函数指针（wake_all）"),
    30: (["std/park"], "WaitOnAddress 比较值槽"),
    32: (["std/log"], "首条日志 now_ns（相对模式基准）"),
    33: (["std/log"], "当前级别阈值"),
    34: (["std/log"], "输出通道（0=stdout 1=stderr）"),
    35: (["std/log"], "时区偏移（分钟）"),
    36: (["std/log"], "时间戳模式（0=绝对 1=相对）"),
    37: (["std/log"], "输出锁句柄（0 = 还没建）"),
    38: (["std/log"], "时间戳缓存块（惰性分配）"),
    39: (["std/log"], "时间戳缓存键（毫秒×2048+时区+1024）"),
}


def strip_comments(text):
    """去掉 // 行注释，但**尊重字符串字面量**（URL 里也有 //）。"""
    out = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch == '"':
            j = i + 1
            while j < n:
                if text[j] == "\\":
                    j += 2
                    continue
                if text[j] == '"':
                    j += 1
                    break
                j += 1
            out.append(text[i:j])
            i = j
        elif ch == "/" and i + 1 < n and text[i + 1] == "/":
            while i < n and text[i] != "\n":
                i += 1
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def std_files():
    out = []
    for base, _dirs, files in os.walk(STD):
        for f in files:
            if f.endswith(".qma"):
                out.append(os.path.join(base, f))
    return sorted(out)


def module_of(path):
    """`std/net/reactor.qma` -> `std/net/reactor`（与 REGISTRY 的写法一致）。"""
    rel = os.path.relpath(path, ROOT).replace("\\", "/")
    return rel[:-4] if rel.endswith(".qma") else rel


_TEXT_CACHE = {}


def _module_text(mod):
    """按模块名取源码文本（去注释），供共享布局校验用。"""
    if mod in _TEXT_CACHE:
        return _TEXT_CACHE[mod]
    path = os.path.join(ROOT, mod.replace("/", os.sep) + ".qma")
    try:
        with open(path, encoding="utf-8") as f:
            text = strip_comments(f.read())
    except OSError:
        text = ""
    _TEXT_CACHE[mod] = text
    return text


def module_consts(text):
    return {m.group(1): int(m.group(2)) for m in CONST.finditer(text)}


def passthrough_helpers(text):
    """找出"把 static_word 的槽位号当参数传进来"的函数。

    返回 {函数名: 参数名}，例如 log 的 `_get(w)` / `_set(w, v)`。
    这样 `_get(_SINK_W)` 才能被解析成槽位。
    """
    funcs = list(FUNC.finditer(text))
    helpers = {}
    for k, m in enumerate(funcs):
        start = m.end()
        end = funcs[k + 1].start() if k + 1 < len(funcs) else len(text)
        body = text[start:end]
        for raw in m.group(2).split(","):
            p = raw.split(":")[0].strip()
            if not p:
                continue
            if re.search(r"static_word\(\s*%s\s*\)" % re.escape(p), body):
                helpers[m.group(1)] = p
                break
    return helpers


def scan_module(text):
    """返回 (槽位集合, 无法解析的调用列表[(行号, 参数)])。"""
    text = strip_comments(text)
    consts = module_consts(text)
    helpers = passthrough_helpers(text)
    slots, unresolved = set(), []

    # 辅助函数体内的 static_word(形参) 不是"动态用法"，它是那条通道的
    # 实现本体（`_get(w)` / `_set(w, v)`）；真正要解析的是调用点。
    passthrough = set(helpers.values())

    for m in CALL.finditer(text):
        arg = m.group(1)
        if arg.isdigit():
            slots.add(int(arg))
        elif arg in consts:
            slots.add(consts[arg])
        elif arg in passthrough:
            continue  # 辅助函数形参，槽位由调用点决定
        else:
            line = text[:m.start()].count("\n") + 1
            unresolved.append((line, arg))

    # 辅助函数的调用点：_get(_SINK_W) -> 槽位
    for fn in helpers:
        for cm in re.finditer(r"\b%s\s*\(\s*([A-Za-z_0-9]\w*)" % re.escape(fn), text):
            arg = cm.group(1)
            if arg.isdigit():
                slots.add(int(arg))
            elif arg in consts:
                slots.add(consts[arg])
            elif arg in passthrough:
                continue  # 辅助函数转调另一个辅助函数，槽位更上一层决定
            else:
                line = text[:cm.start()].count("\n") + 1
                unresolved.append((line, "%s(%s)" % (fn, arg)))
    return slots, unresolved


def scan():
    """返回 (占用表{槽位: set(模块)}, 无法解析列表[(模块, 行号, 参数)])。"""
    used, unresolved = {}, []
    for path in std_files():
        mod = module_of(path)
        with open(path, encoding="utf-8") as f:
            text = f.read()
        slots, bad = scan_module(text)
        for s in slots:
            used.setdefault(s, set()).add(mod)
        for line, arg in bad:
            unresolved.append((mod, line, arg))
    return used, unresolved


def _compiler_consts():
    """解析 `bootstrap/qlmc/qlmc.qma` 的 `const NAME = N`（去注释）。

    返回 (原始定义列表[(名, 值)], 字典{名: 值})。原始列表用来发现**同名
    重复定义**（字典会把它们悄悄合并掉）。
    """
    with open(QLMC_QMA, encoding="utf-8") as f:
        text = strip_comments(f.read())
    defs = [(m.group(1), int(m.group(2))) for m in CONST.finditer(text)]
    return defs, dict(defs)


def check_compiler_slots():
    """v5.4：qlmc.qma 的 `SW_*` 定义表（返回 FAIL 列表）。

    核心是**从 `SW_GT_BASE` 推导模板表区间**再判重叠 —— 8..11 那类别名
    人工列清单会漏（"模板表起点撞上 4 个独立槽"），公式推导不会。
    """
    fails = []
    if not os.path.exists(QLMC_QMA):
        return ["找不到 bootstrap/qlmc/qlmc.qma（无法校验编译器侧槽位表）"]
    defs, consts = _compiler_consts()

    # 1) 同名重复定义
    names = {}
    for name, val in defs:
        if name.startswith("SW_") and name in names:
            fails.append(f"重定义：const {name} 出现两次")
        names[name] = val
    sw = {k: v for k, v in names.items() if k.startswith("SW_")}
    if not sw:
        return fails + [
            "bootstrap/qlmc/qlmc.qma 里没有 `const SW_* = N` 定义表 —— "
            "门禁失效（改名或写法变了？）"]

    # 2) 同一槽号两个名字 = 别名（**P0 的那条**）
    by_slot = {}
    for name, val in sw.items():
        by_slot.setdefault(val, []).append(name)
    for slot, ns in sorted(by_slot.items()):
        if len(ns) > 1:
            fails.append(f"槽位别名：static_word({slot}) 同时被 "
                         + " / ".join(sorted(ns)) + " 定义（一个槽只能有一个含义）")

    # 3) 越界 + 分区（编译器私有 64..127 / 目标 ABI 0..63）
    for name, val in sorted(sw.items(), key=lambda kv: kv[1]):
        if val >= SLOTS:
            fails.append(f"越界：const {name} = {val} 超出 0..{SLOTS - 1}")
        if name in TARGET_ABI:
            if not (0 <= val < COMPILER_LO):
                fails.append(
                    f"目标 ABI 槽错区：{name} = {val} 必须在 "
                    f"0..{COMPILER_LO - 1}（目标程序 ABI 区）")
        elif not (COMPILER_LO <= val <= COMPILER_HI):
            fails.append(
                f"编译器私有槽错区：{name} = {val} 必须在 "
                f"{COMPILER_LO}..{COMPILER_HI}（0..{COMPILER_LO - 1} 永久留给目标 ABI）")
    for name in sorted(TARGET_ABI):
        if name not in sw:
            fails.append(f"目标 ABI 槽 {name} 在 qlmc.qma 里找不到（表被改名了？）")

    # 4) 从 SW_GT_BASE 推导模板表区间，断言与任何其它 SW_* 不重叠
    gt_base = sw.get("SW_GT_BASE")
    gt_max = consts.get("GT_MAX")
    gt_stride = consts.get("GT_STRIDE")
    if gt_base is None or gt_max is None or gt_stride is None:
        fails.append("推不出模板表区间：缺 SW_GT_BASE / GT_MAX / GT_STRIDE 之一")
        return fails
    lo = gt_base
    hi = gt_base + gt_max * gt_stride - 1
    if hi >= SLOTS:
        fails.append(
            f"模板表越界：{lo}..{hi}（GT_MAX={gt_max} × GT_STRIDE={gt_stride}）"
            f" 超出 0..{SLOTS - 1}")
    for name, val in sorted(sw.items(), key=lambda kv: kv[1]):
        if name == "SW_GT_BASE":
            continue
        if lo <= val <= hi:
            fails.append(
                f"模板表区间撞槽：{name} = {val} 落在 SW_GT_BASE({lo}) .. "
                f"SW_GT_BASE+GT_MAX*GT_STRIDE-1({hi}) 内 —— "
                f"泛型模板登记会覆盖它")

    # 5) 编译器私有槽的并集必须正好铺满 64..127（少 = 死槽/漏登记，多 = 串区）
    covered = {v for n, v in sw.items() if n not in TARGET_ABI}
    covered |= set(range(lo, max(hi, lo) + 1))
    want = set(range(COMPILER_LO, COMPILER_HI + 1))
    missing = sorted(want - covered)
    extra = sorted(covered - want)
    if missing:
        fails.append(
            "编译器私有槽有空洞：64..127 缺 " + ", ".join(map(str, missing)) +
            "（有死槽没登记，或删了常量却忘了重新分配）")
    if extra:
        fails.append("编译器私有槽越出 64..127：" + ", ".join(map(str, extra)))
    return fails


def check_slots_sync():
    """`STATIC_SLOTS` 三处必须一致：本文件 / qlmc.qma / stage-0。

    历史上就是两份常量各写各的才会漂移（32 时代 std 占满、64 时代编译器
    私有槽和泛型模板表撞车），所以让门禁直接盯住这个数。
    """
    fails = []
    if not os.path.exists(QLMC_QMA):
        return ["找不到 bootstrap/qlmc/qlmc.qma"]
    _, consts = _compiler_consts()
    q = consts.get("STATIC_SLOTS")
    if q != SLOTS:
        fails.append(f"STATIC_SLOTS 不一致：本文件 SLOTS={SLOTS}，"
                     f"qlmc.qma STATIC_SLOTS={q}")
    s0 = None
    try:
        with open(STAGE0_PY, encoding="utf-8") as f:
            m = re.search(r"^STATIC_SLOTS\s*=\s*(\d+)", f.read(), re.M)
        s0 = int(m.group(1)) if m else None
    except OSError:
        pass
    if s0 != SLOTS:
        fails.append(f"STATIC_SLOTS 不一致：本文件 SLOTS={SLOTS}，"
                     f"stage-0 qlm_native.py STATIC_SLOTS={s0}")
    return fails


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-v", "--verbose", action="store_true")
    ap.add_argument("--table", action="store_true",
                    help="只打印源码实际占用（用于重建 REGISTRY）")
    args = ap.parse_args()

    used, unresolved = scan()

    if args.table:
        for idx in sorted(used):
            print(f"{idx:>3}  {', '.join(sorted(used[idx]))}")
        return 0

    fails = []

    # ---- 1. 越界 ----
    for idx in sorted(used):
        if idx < 0 or idx >= SLOTS:
            fails.append(f"越界：static_word({idx}) 超出 0..{SLOTS - 1}"
                         f"（{', '.join(sorted(used[idx]))}）")

    # ---- 2. 抢槽：同一槽位被多个模块用 ----
    # 例外：REGISTRY 里明确登记为**共享**的槽位（模块列表长度 > 1）。
    # 目前只有 static_word(0) —— http/ws/sse 三个服务端框架的回调通道。
    for idx in sorted(used):
        if len(used[idx]) > 1:
            declared = REGISTRY.get(idx, (None, None))[0]
            if isinstance(declared, list) and len(declared) > 1 \
                    and set(declared) == used[idx]:
                # 登记为共享且占用者一致 —— 还要验证**布局一致**，
                # 否则就是"按 A 的布局读 B 的块"，那其实是抢槽
                ctor = SHARED_LAYOUT.get(idx)
                if ctor is None:
                    fails.append(
                        f"共享未声明布局：static_word({idx}) 登记为共享"
                        f"（{', '.join(sorted(used[idx]))}），但 SHARED_LAYOUT "
                        f"里没有说明它们用哪个构造函数 —— 补上才能证明布局一致")
                else:
                    bad_mods = [m for m in sorted(used[idx])
                                if ctor not in _module_text(m)]
                    if bad_mods:
                        fails.append(
                            f"共享布局不一致：static_word({idx}) 声明共享者是 "
                            f"{ctor} 的调用方，但 {', '.join(bad_mods)} 里找不到它"
                            f"（布局不同就是抢槽，不是共享）")
                continue  # 登记为共享，且占用者与登记一致
            mods = ", ".join(sorted(used[idx]))
            fails.append(f"抢槽：static_word({idx}) 被多个模块占用 —— {mods}")

    # ---- 3. 登记表与源码不一致（双向）----
    for idx in sorted(used):
        if idx not in REGISTRY:
            mods = ", ".join(sorted(used[idx]))
            fails.append(f"未登记：static_word({idx}) 被 {mods} 使用，"
                         f"但 REGISTRY 里没有这一项")
    for idx in sorted(REGISTRY):
        if idx not in used:
            mods, what = REGISTRY[idx]
            fails.append(f"登记过期：REGISTRY 说 static_word({idx}) 属于 "
                         f"{', '.join(mods)}（{what}），但源码里找不到")

    # ---- 4. 登记表里的模块名与占用者不符 ----
    for idx in sorted(used):
        if idx in REGISTRY:
            declared = set(REGISTRY[idx][0])
            actual = used[idx]
            if declared != actual:
                fails.append(
                    f"归属不符：static_word({idx}) 源码里是 "
                    f"{', '.join(sorted(actual))}，REGISTRY 记的是 "
                    f"{', '.join(sorted(declared))}")

    # ---- 4.5 v5.4：std 只许用 0..63，且**不许占 60/61** ----
    # 60/61 是目标程序 ABI：qlmc 生成的产物在运行期用
    # `heap_set_limit_mb` / `heap_reserved_mb` 读写它们。std 抢占会让
    # 用户程序的 heap 配置被库的私有状态覆盖。
    for idx in sorted(used):
        if idx in (60, 61):
            fails.append(
                f"std 占了目标 ABI 槽：static_word({idx}) 被 "
                f"{', '.join(sorted(used[idx]))} 使用 —— 60/61 是 "
                f"heap_set_limit_mb / heap_reserved_mb 的状态槽")
        elif idx >= COMPILER_LO:
            fails.append(
                f"std 占了编译器私有槽：static_word({idx}) 被 "
                f"{', '.join(sorted(used[idx]))} 使用 —— "
                f"{COMPILER_LO}..{COMPILER_HI} 归 bootstrap/qlmc/qlmc.qma 的 SW_* 专用")

    # ---- 4.6 v5.4：编译器侧 `SW_*` 定义表（别名 / 分区 / 模板表区间推导）----
    fails.extend(check_compiler_slots())
    fails.extend(check_slots_sync())

    # ---- 5. 无法解析的调用（警告，不判失败）----
    if unresolved:
        print(f"  [warn] {len(unresolved)} 处 static_word(...) 参数是运行期变量，"
              f"绕过登记机制、无法静态检查：")
        for mod, line, arg in unresolved:
            print(f"         {mod}:{line}  static_word({arg})")

    # ---- 输出 ----
    if args.verbose:
        print(f"{'idx':>3}  {'模块':<22} 用途")
        print("-" * 74)
        for idx in range(SLOTS):
            if idx in REGISTRY:
                mods, what = REGISTRY[idx]
                mark = "" if idx in used else "  [未使用]"
                print(f"{idx:>3}  {', '.join(mods):<22} {what}{mark}")
        print("-" * 74)
        print(f"共 {len(used)} 个槽位在用 / {SLOTS} 个可用")

    if fails:
        print(f"\nstatic_word 登记检查 FAIL（{len(fails)} 项）：")
        for f in fails:
            print("  -", f)
        print("\n修法：改源码避开冲突，或改 REGISTRY 登记（两边必须一致）。")
        return 1

    print(f"PASS：{len(used)} 个 std static_word 槽位无冲突、无越界、"
          f"登记表与源码一致；编译器 SW_* 定义表无别名、模板表区间无重叠"
          f"（共 {SLOTS} 个槽位，编译器私有 {COMPILER_LO}..{COMPILER_HI}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
