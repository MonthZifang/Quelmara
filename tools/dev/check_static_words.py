#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""`static_word(i)` 槽位登记表门禁（v3.23；v5.3 扩到 128 槽 + 检测别名）。

## 为什么需要它

`static_word(i)` 返回"进程级第 i 个 8 字节静态字"的地址（当前共 128 个）。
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
* 槽位 ≥ 128 → FAIL（越界）
* 某模块占了槽位但**没在 REGISTRY 里登记** → FAIL（登记表过期）
* REGISTRY 里登记了但**源码里找不到** → FAIL（登记表过期）
* REGISTRY 记的模块与源码占用者不符 → FAIL（归属不符）

**v5.3 新增 `bootstrap/qlmc/qlmc.qma` 的槽号定义表检查**：

* 同一个槽号出现两个 `const SW_* = N` → FAIL（别名槽，v4.306/v5.0 的
  SW_HEAPMB=8 / SW_GT_BASE=8、SW_STMTLINE=60 / SW_HEAPSET=60 就是这类）；
* 槽号 ≥ 128 → FAIL；
* 0..63 是**目标程序 ABI**（只能出现 SW_HEAPSET / SW_HEAPRES 这两个
  运行时槽），64..127 是**编译器私有**；越界跨段 → FAIL；
* 74..121 是泛型模板表（SW_GT_BASE + GT_MAX*GT_STRIDE），任何具名常量
  落进这个区间 → FAIL；
* QLMC_SLOT_NAMES 与源码双向一致（登记表过期/归属不符）→ FAIL；
* `STATIC_SLOTS` **三处一致**（本文件 `SLOTS` / `qlmc.qma` / stage-0
  `qlm_native.py`）—— 三份常量各写各的正是这次缺陷的历史土壤。

用法：
    python tools/dev/check_static_words.py          # 判定
    python tools/dev/check_static_words.py --self-test  # 伪造回归，验证门禁会红
    python tools/dev/check_static_words.py -v       # 打印完整槽位表
    python tools/dev/check_static_words.py --table  # 只打印 std 源码实际占用
    python tools/dev/check_static_words.py --qlmc-table  # 只打印 qlmc 槽号定义表

退出码：0 = 通过 / 1 = 有冲突或登记表不一致。
"""
import argparse
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STD = os.path.join(ROOT, "std")
QLMC = os.path.join(ROOT, "bootstrap", "qlmc", "qlmc.qma")
STAGE0_NATIVE = os.path.join(ROOT, "tools", "stage0", "qlm_native.py")
SLOTS = 128  # 与 qlm_native.py / qlmc.qma 的 STATIC_SLOTS 一致（v5.3，v5.4 起由门禁强制）

# 0..63 = 目标程序 ABI（std + heap 运行时槽），64..127 = qlmc 编译器私有。
# 这两段**不许复用同一个槽号**；60/61 是目标程序的 heap 运行时槽。
QLMC_INTERNAL_BASE = 64
TARGET_ABI_RESERVED = {
    60: "heap_set_limit_mb（被编译程序的运行期请求）",
    61: "heap_reserved_mb（被编译程序的预留量）",
}

CALL = re.compile(r"static_word\(\s*([A-Za-z_0-9]\w*)\s*\)")
CONST = re.compile(r"^\s*const\s+([A-Za-z_]\w*)\s*=\s*(\d+)\s*$", re.M)
# 顶层函数：fn name(params) / pub fn name(params)
FUNC = re.compile(r"^(?:pub\s+)?fn\s+([A-Za-z_]\w*)\s*\(([^)]*)\)", re.M)
# qlmc 的槽号定义（允许行尾 // 注释；必须是**纯整数字面量**）
QLMC_CONST = re.compile(r"^\s*const\s+(SW_[A-Za-z_0-9]+)\s*=\s*(\d+)[ \t]*$", re.M)
# 任何 SW_* / GT_* 定义（含表达式）：槽号/表参数必须是字面量，否则门禁无法判重
QLMC_CONST_ANY = re.compile(
    r"^\s*const\s+((?:SW_|GT_)[A-Za-z_0-9]+)\s*=\s*(.+?)[ \t]*$", re.M)

# ---------------------------------------------------------------------------
# qlmc 编译器私有槽登记表：槽位 -> 常量名
#
# 与 std 的 REGISTRY 同理，是**双向强制**的：源码新增/改名/改号都要同步这里。
# 74..121 是泛型模板表，只登记基址 SW_GT_BASE；其余槽没有独立名字。
#
# 注意：SW_HEAPSET / SW_HEAPRES 是**目标程序 ABI**，不是编译器私有槽 ——
# qlmc 只用它们给被编译程序的 .bss 算偏移，运行期不读。
# ---------------------------------------------------------------------------
QLMC_SLOT_NAMES = {
    60: "SW_HEAPSET",
    61: "SW_HEAPRES",
    64: "SW_MOD_ID",
    65: "SW_GT_TNAME",
    66: "SW_GT_BIND",
    67: "SW_GT_N",
    68: "SW_TARGET",
    69: "SW_SLOTLIM",
    70: "SW_HEAPMB",
    71: "SW_NOBOUNDS",
    72: "SW_TRACE",
    73: "SW_LOOPALIGN",
    74: "SW_GT_BASE",       # 74..121：12 个模板 × 4 槽
    122: "SW_HOISTN",
    123: "SW_HOISTDC",
    124: "SW_OPTCHECK",
    125: "SW_STMTLINE",
    126: "SW_USESFREE",
    127: "SW_GT_EXPANDING",
}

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
    # ---- v5.55 AGFX：`std/gfx` 三端图形（平台无关核心 + 两个注入式后端）----
    # 核心只存注入进 6 个回调指针与后端 id；后端各自独占一段，互不重叠。
    # ⚠️ 60/61 是**目标程序 ABI**（heap_set_limit_mb / heap_reserved_mb），
    # gfx_win 第一版占了这两格 —— 会改掉用户程序的堆上限。已重排到 62/63。
    40: (["std/gfx"], "后端回调 op_open"),
    41: (["std/gfx"], "后端回调 op_clear"),
    42: (["std/gfx"], "后端回调 op_present"),
    43: (["std/gfx"], "后端回调 op_pump"),
    44: (["std/gfx"], "后端回调 op_readback"),
    45: (["std/gfx"], "后端回调 op_close"),
    46: (["std/gfx"], "后端 id（0 = 未注入）"),
    47: (["std/gfx_elf"], "X11 socket fd"),
    48: (["std/gfx_elf"], "X11 window id"),
    49: (["std/gfx_elf"], "X11 GC id"),
    50: (["std/gfx_elf"], "X11 root window"),
    51: (["std/gfx_elf"], "X11 screen depth"),
    52: (["std/gfx_elf"], "X11 screen visual"),
    53: (["std/gfx_elf"], "X11 resource-id-base（server 分配）"),
    54: (["std/gfx_elf"], "X11 请求缓冲块指针"),
    55: (["std/gfx_elf"], "X11 读缓冲块指针"),
    56: (["std/gfx_elf"], "X11 最近错误码"),
    57: (["std/gfx_win"], "HWND 对应的屏幕 DC"),
    58: (["std/gfx_win"], "窗口句柄（0 = 未建）"),
    59: (["std/gfx_win"], "最近失败码"),
    62: (["std/gfx_win"], "屏幕宽"),
    63: (["std/gfx_win"], "屏幕高"),
    64: (["std/gfx_win"], "DIB 缓冲块指针"),
    65: (["std/gfx_win"], "视口 x 偏移"),
    66: (["std/gfx_win"], "视口 y 偏移"),
    67: (["std/gfx_win"], "内存 DC（回读用）"),
    68: (["std/gfx_win"], "内存位图"),
    69: (["std/gfx_elf"], "X11 resource-id-mask（server 分配）"),
    70: (["std/gfx_elf"], "X11 WM_PROTOCOLS 原子 id"),
    71: (["std/gfx_elf"], "X11 WM_DELETE_WINDOW 原子 id"),
    72: (["std/gfx_elf"], "X11 关闭标志（收到 WM_DELETE_WINDOW / DestroyNotify）"),
    # ---- v5.57 窗口标题 + 关闭消息循环（std/gfx_win）----
    73: (["std/gfx_win"], "窗口状态位（bit0 关闭请求 / bit1 已销毁 / bit2 标题设成功）"),
    74: (["std/gfx_win"], "WM_DESTROY 累计次数（close 幂等证据）"),
    75: (["std/gfx_win"], "MSG 结构体缓冲指针（pump 复用）"),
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


def scan_qlmc_text(raw):
    """从 qlmc 源码文本解析槽号定义表（`--self-test` 也走这条纯函数）。

    返回 ([(常量名, 槽号, 行号)], {常量名: 值}, [非字面量定义])。
    """
    text = strip_comments(raw)
    defs = []
    for m in QLMC_CONST.finditer(text):
        line = text[:m.start()].count("\n") + 1
        defs.append((m.group(1), int(m.group(2)), line))
    bad_expr = []
    for m in QLMC_CONST_ANY.finditer(text):
        rhs = m.group(2).strip()
        if not re.fullmatch(r"\d+", rhs):
            line = text[:m.start()].count("\n") + 1
            bad_expr.append((m.group(1), rhs, line))
    return defs, module_consts(text), bad_expr


def scan_qlmc():
    """返回 ([(常量名, 槽号, 行号)], {常量名: 值}, [非字面量定义])。

    只认 `const SW_* = <整数>`（允许行尾 `//` 注释），与 qlmc 源码里的
    槽号定义表一一对应。`GT_MAX` / `GT_STRIDE` 也一并解析，用于模板表区间。
    槽号定义必须是整数字面量 —— 写成表达式会让门禁无法静态判重。
    """
    with open(QLMC, encoding="utf-8") as f:
        return scan_qlmc_text(f.read())


def judge_qlmc(defs, consts, bad_expr=(), slot_names=None, slots=SLOTS,
               internal_base=QLMC_INTERNAL_BASE):
    """qlmc 槽号表的全部判据（纯函数；`--self-test` 直接喂伪造定义）。"""
    if slot_names is None:
        slot_names = QLMC_SLOT_NAMES
    fails = []
    by_slot = {}
    for name, slot, line in defs:
        by_slot.setdefault(slot, []).append((name, line))
    for name, rhs, line in bad_expr:
        fails.append(f"槽号定义必须是整数字面量：{name}(L{line}) = {rhs} "
                     f"—— 表达式无法被门禁静态判重")

    # ---- 1. 别名槽：同一槽号两个名字（v4.306/v5.0 的定时炸弹）----
    for slot in sorted(by_slot):
        if len(by_slot[slot]) > 1:
            names = "、".join(f"{n}(L{l})" for n, l in by_slot[slot])
            fails.append(f"别名槽：qlmc 槽 {slot} 同时被 {names} 定义 —— "
                         f"两个不同含义共用一个槽号")

    # ---- 2. 越界 + 编译器私有/目标 ABI 分段 ----
    for name, slot, line in defs:
        if slot < 0 or slot >= slots:
            fails.append(f"越界：qlmc {name}(L{line}) = {slot} 超出 0..{slots - 1}")
        elif name in ("SW_HEAPSET", "SW_HEAPRES"):
            if slot >= internal_base:
                fails.append(f"跨段：目标 ABI 槽 {name}(L{line}) = {slot} "
                             f"落进编译器私有段 {internal_base}..{slots - 1}")
        elif slot < internal_base:
            fails.append(f"跨段：编译器私有槽 {name}(L{line}) = {slot} "
                         f"落在目标 ABI 段 0..{internal_base - 1}；必须 >= {internal_base}")

    # ---- 3. QLMC_SLOT_NAMES 与源码双向一致 ----
    for name, slot, line in defs:
        reg = slot_names.get(slot)
        if reg is None:
            fails.append(f"未登记：qlmc {name}(L{line}) = {slot}，"
                         f"QLMC_SLOT_NAMES 里没有这个槽")
        elif reg != name:
            fails.append(f"归属不符：qlmc 槽 {slot} 源码是 {name}(L{line})，"
                         f"QLMC_SLOT_NAMES 记的是 {reg}")
    for slot, name in sorted(slot_names.items()):
        if slot not in by_slot:
            fails.append(f"登记过期：QLMC_SLOT_NAMES 说槽 {slot} 是 {name}，"
                         f"但源码里找不到这个 const")

    # ---- 4. 泛型模板表区间：74 + GT_MAX*GT_STRIDE = 122 ----
    base = consts.get("SW_GT_BASE")
    stride = consts.get("GT_STRIDE")
    nmax = consts.get("GT_MAX")
    if base is None or stride is None or nmax is None:
        fails.append("槽号表缺常量：需要 SW_GT_BASE / GT_STRIDE / GT_MAX "
                     "才能校验泛型模板表区间")
    else:
        end = base + nmax * stride
        if base < internal_base or end > slots:
            fails.append(f"模板表越界：{base}..{end - 1} 必须落在 "
                         f"{internal_base}..{slots - 1}")
        for name, slot, line in defs:
            if name == "SW_GT_BASE":
                continue
            if base <= slot < end:
                fails.append(f"模板表冲突：{name}(L{line}) = {slot} 落在泛型"
                             f"模板表 {base}..{end - 1} 内")
        if consts.get("SW_GT_EXPANDING", -1) != -1 \
                and base <= consts["SW_GT_EXPANDING"] < end:
            fails.append("模板表冲突：SW_GT_EXPANDING 落在泛型模板表区间内")

    return fails


def judge_std(used, registry=None, shared_layout=None, slots=SLOTS,
              reserved=None, text_of=None):
    """std 静态字占用表的全部判据（纯函数；`--self-test` 直接喂伪造占用）。"""
    if registry is None:
        registry = REGISTRY
    if shared_layout is None:
        shared_layout = SHARED_LAYOUT
    if reserved is None:
        reserved = TARGET_ABI_RESERVED
    if text_of is None:
        text_of = _module_text
    fails = []

    # ---- 1. 越界 ----
    for idx in sorted(used):
        if idx < 0 or idx >= slots:
            fails.append(f"越界：static_word({idx}) 超出 0..{slots - 1}"
                         f"（{', '.join(sorted(used[idx]))}）")
        if idx in reserved:
            fails.append(f"目标 ABI 保留槽：std 模块 "
                         f"{', '.join(sorted(used[idx]))} 用了 "
                         f"static_word({idx})，但它是 {reserved[idx]}")

    # ---- 2. 抢槽：同一槽位被多个模块用 ----
    # 例外：REGISTRY 里明确登记为**共享**的槽位（模块列表长度 > 1）。
    # 目前只有 static_word(0) —— http/ws/sse 三个服务端框架的回调通道。
    for idx in sorted(used):
        if len(used[idx]) > 1:
            declared = registry.get(idx, (None, None))[0]
            if isinstance(declared, list) and len(declared) > 1 \
                    and set(declared) == used[idx]:
                # 登记为共享且占用者一致 —— 还要验证**布局一致**，
                # 否则就是"按 A 的布局读 B 的块"，那其实是抢槽
                ctor = shared_layout.get(idx)
                if ctor is None:
                    fails.append(
                        f"共享未声明布局：static_word({idx}) 登记为共享"
                        f"（{', '.join(sorted(used[idx]))}），但 SHARED_LAYOUT "
                        f"里没有说明它们用哪个构造函数 —— 补上才能证明布局一致")
                else:
                    bad_mods = [m for m in sorted(used[idx])
                                if ctor not in text_of(m)]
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
        if idx not in registry:
            mods = ", ".join(sorted(used[idx]))
            fails.append(f"未登记：static_word({idx}) 被 {mods} 使用，"
                         f"但 REGISTRY 里没有这一项")
    for idx in sorted(registry):
        if idx not in used:
            mods, what = registry[idx]
            fails.append(f"登记过期：REGISTRY 说 static_word({idx}) 属于 "
                         f"{', '.join(mods)}（{what}），但源码里找不到")

    # ---- 4. 登记表里的模块名与占用者不符 ----
    for idx in sorted(used):
        if idx in registry:
            declared = set(registry[idx][0])
            actual = used[idx]
            if declared != actual:
                fails.append(
                    f"归属不符：static_word({idx}) 源码里是 "
                    f"{', '.join(sorted(actual))}，REGISTRY 记的是 "
                    f"{', '.join(sorted(declared))}")
    return fails


def check_qlmc():
    """qlmc 槽号定义表的全部判据。返回 (fail 列表, defs)。"""
    defs, consts, bad_expr = scan_qlmc()
    fails = judge_qlmc(defs, consts, bad_expr)
    # ---- 5. STATIC_SLOTS 三处一致 ----
    fails.extend(check_slots_sync(consts))
    return fails, defs


def check_slots_sync(consts, slots=SLOTS, qlmc_text=None, stage0_text=None):
    """`STATIC_SLOTS` 三处必须一致：本文件 `SLOTS` / `qlmc.qma` / stage-0。

    为什么必须门禁：这个数**存在三份**（Python 后端的常量、qlmc 源码里的
    const、本文件的 SLOTS）。v3.23 的 32→64 与 v5.4 的 64→128 都是"记得改
    两边"的人工约定；只要有一处漏改，静态区尺寸（bss）与编译期越界判据
    就会分叉 —— 那是"编译时接受、运行时踩到静态区外"的静默内存错误，
    比槽号别名更难查（后者至少只是丢状态）。所以让门禁直接盯住这个数。

    `qlmc_text` / `stage0_text` 可注入（`--self-test` 用），默认读真实文件。
    """
    fails = []
    q = consts.get("STATIC_SLOTS")
    if qlmc_text is not None:
        m = re.search(r"^const\s+STATIC_SLOTS\s*=\s*(\d+)",
                      strip_comments(qlmc_text), re.M)
        q = int(m.group(1)) if m else None
    if q != slots:
        fails.append(f"STATIC_SLOTS 不一致：本文件 SLOTS={slots}，"
                     f"qlmc.qma STATIC_SLOTS={q}")
    s0 = None
    if stage0_text is None:
        try:
            with open(STAGE0_NATIVE, encoding="utf-8") as f:
                stage0_text = f.read()
        except OSError:
            fails.append(f"找不到 stage-0 后端 {STAGE0_NATIVE}"
                         f"（无法校验 STATIC_SLOTS 三处一致）")
            return fails
    m = re.search(r"^STATIC_SLOTS\s*=\s*(\d+)", stage0_text, re.M)
    s0 = int(m.group(1)) if m else None
    if s0 != slots:
        fails.append(f"STATIC_SLOTS 不一致：本文件 SLOTS={slots}，"
                     f"stage-0 qlm_native.py STATIC_SLOTS={s0}")
    return fails


def self_test():
    """门禁自己也要被门禁：伪造 std 占用与 qlmc 槽号表的各类回归。

    为什么自测必须喂纯函数：真仓库只能证明"当前源码绿"，不能证明"判据本身
    会红"。这道门禁的价值全在"抢槽/越界/登记过期必须被抓到"—— 任何一条判据
    写空或写反，全仓会永远绿，与"真的没有冲突"看起来一模一样。
    """
    print("=== check_static_words 自测（伪造槽位回归）===")
    ok = bad = 0

    def expect(tag, cond, detail=""):
        nonlocal ok, bad
        if cond:
            ok += 1
            print(f"  [PASS] {tag}")
        else:
            bad += 1
            print(f"  [FAIL] {tag}：{detail}")

    def has(fails, keyword):
        return any(keyword in f for f in fails)

    # ---- 解析层：常量 / 辅助函数调用点 / 运行期变量 ----
    src = ("const _SINK_W = 13\n"
           "fn _get(w: int) -> int {\n"
           "    return static_word(w)\n"
           "}\n"
           "fn main() { _get(_SINK_W) }\n")
    slots, unresolved = scan_module(src)
    expect("跨辅助函数解析出槽位 13", slots == {13}, (slots, unresolved))
    expect("辅助函数形参不算动态用法", not unresolved, unresolved)
    slots, unresolved = scan_module("// static_word(13)\nfn main() { static_word(7) }\n")
    expect("注释里的 static_word 不算占用", slots == {7}, slots)
    slots, unresolved = scan_module("fn main() {\n    let i = 3\n    static_word(i)\n}\n")
    expect("运行期变量进 unresolved", len(unresolved) == 1, unresolved)

    # ---- std 判据层 ----
    reg = {0: (["std/http", "std/ws"], "共享回调通道")}
    lay = {0: "conn_state_new"}
    text_of = lambda _m: "conn_state_new()"
    fails = judge_std({}, registry=reg, shared_layout=lay, text_of=text_of)
    expect("登记过期被抓到", has(fails, "登记过期"), fails)
    fails = judge_std({0: {"std/http"}}, registry={}, text_of=text_of)
    expect("未登记被抓到", has(fails, "未登记"), fails)
    fails = judge_std({0: {"std/http"}}, registry=reg, shared_layout=lay,
                      text_of=text_of)
    expect("归属不符被抓到", has(fails, "归属不符"), fails)
    fails = judge_std({130: {"std/x"}}, registry={130: (["std/x"], "x")},
                      text_of=text_of)
    expect("越界被抓到", has(fails, "越界"), fails)
    fails = judge_std({60: {"std/x"}}, registry={60: (["std/x"], "x")},
                      text_of=text_of)
    expect("目标 ABI 保留槽被抓到", has(fails, "目标 ABI 保留槽"), fails)
    fails = judge_std({7: {"std/a", "std/b"}},
                      registry={}, text_of=text_of, shared_layout={})
    expect("抢槽（未登记）被抓到", has(fails, "抢槽"), fails)
    fails = judge_std({7: {"std/a", "std/b"}},
                      registry={7: (["std/a", "std/b"], "共享")},
                      shared_layout={}, text_of=text_of)
    expect("共享但未声明布局被抓到", has(fails, "共享未声明布局"), fails)
    fails = judge_std({7: {"std/a", "std/b"}},
                      registry={7: (["std/a", "std/b"], "共享")},
                      shared_layout={7: "conn_state_new"},
                      text_of=lambda m: "conn_state_new()" if m == "std/a" else "x")
    expect("共享布局不一致被抓到", has(fails, "共享布局不一致"), fails)
    fails = judge_std({0: {"std/http", "std/ws"}}, registry=reg,
                      shared_layout=lay, text_of=text_of)
    expect("干净共享槽不红", not fails, fails)

    # ---- qlmc 槽号表判据层 ----
    clean_defs = [("SW_HEAPSET", 60, 1), ("SW_HEAPRES", 61, 1),
                  ("SW_GT_BASE", 74, 1)]
    clean_consts = {"SW_GT_BASE": 74, "GT_STRIDE": 4, "GT_MAX": 12,
                    "STATIC_SLOTS": 128, "SW_GT_EXPANDING": 127}
    clean_names = {60: "SW_HEAPSET", 61: "SW_HEAPRES", 74: "SW_GT_BASE"}
    fails = judge_qlmc(clean_defs, clean_consts, slot_names=clean_names)
    expect("干净 qlmc 槽号表不红", not fails, fails)

    fails = judge_qlmc([("SW_A", 100, 1), ("SW_B", 100, 2)],
                       {"SW_A": 100, "SW_B": 100}, slot_names={},
                       internal_base=64)
    expect("别名槽被抓到", has(fails, "别名槽"), fails)
    fails = judge_qlmc([("SW_X", 128, 1)], {}, slot_names={100: "SW_X"})
    expect("越界被抓到", has(fails, "越界"), fails)
    fails = judge_qlmc([("SW_X", 63, 1)], {}, slot_names={63: "SW_X"})
    expect("私有槽落 ABI 段被抓到", has(fails, "跨段"), fails)
    fails = judge_qlmc([("SW_HEAPSET", 100, 1)], {}, slot_names={100: "SW_HEAPSET"})
    expect("ABI 槽落私有段被抓到", has(fails, "跨段"), fails)
    fails = judge_qlmc([("SW_X", 100, 1)], {}, slot_names={})
    expect("qlmc 未登记被抓到", has(fails, "未登记"), fails)
    fails = judge_qlmc([], {}, slot_names={100: "SW_X"})
    expect("qlmc 登记过期被抓到", has(fails, "登记过期"), fails)
    fails = judge_qlmc([("SW_A", 100, 1)], {}, slot_names={100: "SW_B"})
    expect("qlmc 归属不符被抓到", has(fails, "归属不符"), fails)
    fails = judge_qlmc([("SW_E", 100, 1)], {}, bad_expr=[("SW_E", "64 + 1", 1)],
                       slot_names={100: "SW_E"})
    expect("非字面量槽号被抓到", has(fails, "必须是整数字面量"), fails)
    fails = judge_qlmc([("SW_GT_BASE", 74, 1), ("SW_GT_EXPANDING", 80, 2)],
                       {"SW_GT_BASE": 74, "GT_STRIDE": 4, "GT_MAX": 12,
                        "SW_GT_EXPANDING": 80},
                       slot_names={74: "SW_GT_BASE", 80: "SW_GT_EXPANDING"})
    expect("模板表冲突被抓到", has(fails, "模板表冲突"), fails)
    fails = judge_qlmc([], {}, slot_names={})
    expect("模板表常量缺失被抓到", has(fails, "槽号表缺常量"), fails)

    # ---- STATIC_SLOTS 三处一致（注入文本，不读真实文件）----
    fails = check_slots_sync({}, slots=128,
                             qlmc_text="const STATIC_SLOTS = 64",
                             stage0_text="STATIC_SLOTS = 128")
    expect("qlmc 侧 STATIC_SLOTS 不一致被抓到",
           has(fails, "qlmc.qma STATIC_SLOTS=64"), fails)
    fails = check_slots_sync({}, slots=128,
                             qlmc_text="const STATIC_SLOTS = 128",
                             stage0_text="STATIC_SLOTS = 64")
    expect("stage-0 侧 STATIC_SLOTS 不一致被抓到",
           has(fails, "qlm_native.py STATIC_SLOTS=64"), fails)
    fails = check_slots_sync({}, slots=128,
                             qlmc_text="const STATIC_SLOTS = 128",
                             stage0_text="STATIC_SLOTS = 128")
    expect("三处一致不红", not fails, fails)

    print(f"=== 自测：PASS={ok} FAIL={bad} ===")
    return 0 if bad == 0 else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-v", "--verbose", action="store_true")
    ap.add_argument("--table", action="store_true",
                    help="只打印 std 源码实际占用（用于重建 REGISTRY）")
    ap.add_argument("--qlmc-table", action="store_true",
                    help="只打印 qlmc 的 SW_* 槽号定义表")
    ap.add_argument("--self-test", action="store_true",
                    help="伪造槽位回归，验证判定规则本身会红")
    args = ap.parse_args()

    if args.self_test:
        return self_test()

    used, unresolved = scan()
    qlmc_defs, _qlmc_consts, _bad_expr = scan_qlmc()

    if args.table or args.qlmc_table:
        if args.table:
            for idx in sorted(used):
                print(f"{idx:>3}  {', '.join(sorted(used[idx]))}")
        if args.qlmc_table:
            if args.table:
                print()
            print("槽号 段      常量名               行号")
            print("-" * 52)
            for name, slot, line in sorted(qlmc_defs, key=lambda x: (x[1], x[0])):
                seg = "目标ABI" if slot < QLMC_INTERNAL_BASE else "编译器"
                print(f"{slot:>3}  {seg:<8} {name:<18} L{line}")
        return 0

    qlmc_fails, qlmc_defs = check_qlmc()
    fails = list(qlmc_fails)
    fails.extend(judge_std(used))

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
        for idx in sorted(set(list(REGISTRY) + list(used))):
            if idx in REGISTRY:
                mods, what = REGISTRY[idx]
                mark = "" if idx in used else "  [未使用]"
                print(f"{idx:>3}  {', '.join(mods):<22} {what}{mark}")
            else:
                print(f"{idx:>3}  {', '.join(sorted(used[idx])):<22} [未登记]")
        print("-" * 74)
        print(f"std：{len(used)} 个槽位在用 / {SLOTS} 个可用")
        print()
        print("qlmc 槽号定义表（0..63 目标 ABI / 64..127 编译器私有）：")
        print(f"{'idx':>3}  {'段':<8} {'常量名':<18} 行号")
        print("-" * 52)
        for name, slot, line in sorted(qlmc_defs, key=lambda x: (x[1], x[0])):
            seg = "目标ABI" if slot < QLMC_INTERNAL_BASE else "编译器"
            print(f"{slot:>3}  {seg:<8} {name:<18} L{line}")
        print("-" * 52)
        print(f"qlmc：{len(qlmc_defs)} 个具名槽 / {SLOTS} 个可用")

    if fails:
        print(f"\nstatic_word 登记检查 FAIL（{len(fails)} 项）：")
        for f in fails:
            print("  -", f)
        print("\n修法：改源码避开冲突；std 改 REGISTRY，qlmc 改 QLMC_SLOT_NAMES / "
              "源码槽号表（两边必须一致）。")
        return 1

    print(f"PASS：std {len(used)} 个 static_word 槽位无冲突/无越界/登记一致；"
          f"qlmc {len(qlmc_defs)} 个 SW_* 槽号无别名/无越界/分段正确"
          f"（共 {SLOTS} 个可用）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
