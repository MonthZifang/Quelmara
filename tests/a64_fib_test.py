#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A64-1 块 2 后半的**主判据**：`fib(25)` 在 qemu-aarch64 上跑出 `75025`。

## 为什么是 fib

`fib` 是 F 档（fib / 循环 / 整数算术）的总判据，它同时压到本块新加的几件事：

* **`JCMPI`**（比较立即数 + 条件跳）—— `if n < 2` 降级成 `JCMPI cc=0x8D(JGE)`；
* **`BINI(SUB)`** —— `fib(n-1)` / `fib(n-2)`（`b` 槽放子操作码，不是 vreg）；
* **x28 帧槽** —— `CALL dst=7(s1)` / `ADD dst=4(s0)`，形状与块 2-a 的六变量夹具不同；
* `PARAM/ARG/CALL/ADD/MOV/RET/CONST/LAB/NOP` 的组合。

`while` 版再额外要求 **`JMP` + `ALIGN`**（施工图 §2.1 的 l1 形状），所以本门禁
另有一个 `while` 夹具；`JCMPI` 的**大立即数**（实测 `hello.qma` 有 `imm=67108864`）
与**条件码映射**各有一个专用夹具，避免"fib 恰好没照到"。

## 判据分层（每层独立可失败，每层抓的失效面不同）

| 层 | 判据 | 抓什么 |
|---|---|---|
| L2 | `irdump --target arm64`：fib 的 IR 真的含 `JCMPI(dst=0x8D)` + `BINI(SUB,1/2)`；while 夹具含 `JMP`+`ALIGN`；imm 夹具含 `JCMPI imm=67108864` | 优化/降级把条件或循环拍平（那样执行层就是假绿） |
| L1a | 条件码：反汇编里每条 `b.cond` 的**后缀**逐个等于 IR 里 `JCMP`/`JCMPI` 的 cc 经**本文件独立映射表**算出的后缀 | 条件码反过来（jcc/setcc 差 0x10 那种经典坑） |
| L1b | 回填：每条 `b.cond` 的 imm19、每条 `b` 的 imm26 **由目标地址反算**后必须等于文件里的 4 字节字 | imm19/imm26 回填错（只改了一半位/写错字段） |
| L1c | `JCMPI` 的三档立即数：`2` → `cmp #0x2`；`4096` → `cmp #0x1, lsl #12`；`67108864` → `mov #0x4000000` + `cmp` 寄存器 | 立即数被 `& 0xFFF` 静默截断 |
| L1d | 循环头（**后向**条件跳的目标）16 字节对齐，或属 max-skip=8 的合法跳过；`JMP` 的目标必须正好是那个循环条件 `cmp` | `ALIGN` 没发射 / 补的是 0x90 字节 / JMP 回填错 |
| L3 | `qemu-aarch64`：fib→`75025`、while→`500500`、cond→`1`、imm→`1/2/0`，rc=0 | 语义/结构错 |
| L5 | `tests/a64_emu.py` 三个固定 load_bias 下 stdout 逐字节相同 | 无 qemu 的 CI 层；顺带覆盖 PIE bias |
| N | 每轮真跑**运行期负控**：条件位翻一位 / 比较立即数 `2→3` → 输出必须变 | 防"夹具对条件码/立即数错误不敏感"（那样 L3 绿也证明不了 L1） |
| N' | `--self-test`：把伪造的 objdump/指令字喂给判据，必须**红** | 防"以为在验 X，实际只验了 Y" |

## 抓不住什么（如实）

* **`b.cond` 的目标是不是"语义上正确的那个标签"**：静态层只钉"编码与目标地址一致"
  和"循环头落在预期位置"。fib 的条件分支目标对不对由 L3/L5 的执行结果兜
  （`75025` 对不上就红，且 L1a 钉住方向）。
* **标签→函数边界**：产物是单 PT_LOAD、无节表，函数边界靠 `bl` 目标反推
  （`find_fn_range`：entry 的第一条 `bl` → main，main 的第一条 `bl` → 被测函数）。
  这个反推在"函数按源码顺序、被调函数排在 main 之前"时成立；不成立就**显式报错**，
  不许静默跳过。
* **`ALIGN` 的 max-skip 分支**：若循环头正好落在"需要补 12 字节"的位置，门禁会
  接受"合法跳过"。这是策略本身，不是判据漏洞 —— 但意味着 ALIGN 在某些夹具上
  可能不产生填充，别把这条判据当成"ALIGN 一定发射了"。
* **fib 的 `imm19+1` 扰动是不敏感的（实测，如实登记）**：`b.ge` 的目标第一条是
  `mov x17, x19`（把 n 重新装进 x17），而它是**冗余**的（`cmp` 前刚装过同一个
  n）—— 跳过它输出仍是 `75025`。所以 fib 的运行期负控改成"比较立即数 2→3"；
  imm19 的回填正确性由 **L1b 的逐字反算**钉死，不靠这条运行期扰动。

## 用法

    python3 tests/a64_fib_test.py --qlmc build/impl/qlmc.exe          # PE 走 wine
    python3 tests/a64_fib_test.py --qlmc build/a64/qlmc_elf           # ELF 直接跑
    python3 tests/a64_fib_test.py --qlmc ... --no-qemu                # CI 层（L2/L1/L5）
    python3 tests/a64_fib_test.py --self-test                         # 不需要编译器

退出码：0 = 全 PASS（允许显式 SKIP）/ 1 = 有 FAIL / 2 = 环境错误。
"""
import argparse
import os
import re
import shutil
import struct
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILD = os.path.join(ROOT, "build", "a64_fib")
DEFAULT_QLMC = os.path.join(ROOT, "build", "impl", "qlmc.exe")
EMU = os.path.join(ROOT, "tests", "a64_emu.py")
EMU_BIASES = (0x10000000, 0x40000000, 0x7F000000)

ELF_BASE = 0x400000
ELF_ENTRY = 0x400078
EM_AARCH64 = 183
ET_DYN = 3

# ---------------------------------------------------------------------------
# 夹具
# ---------------------------------------------------------------------------
FIB_SRC = os.path.join(ROOT, "examples", "fib.qma")
FIB_OUT = b"75025\n"

# while 版：必须逼出 `JMP + ALIGN + JCMP`（`i < n` 是两个 vreg 比，落 `JCMP`）。
#
# `sum` 里那行 `let t = id(0)` 是**必需的**：不带它，`sum(1001)` 会被保守内联
# 进 main（v5.49 的实测），于是产物里根本没有独立的 `sum` 函数 —— 本门禁的
# "靠 `bl` 目标反推函数区间"就落空（会拿 runtime 的 b.cond 当被测函数）。
# 体内有调用的函数不是内联候选（`_inline_candidate` 的口径）。
WHILE_SRC = """module m
fn id(x: int) -> int {
    let t = x * 1
    return t
}
fn sum(n: int) -> int {
    let t = id(0)
    let mut i = 0
    let mut s = 0
    while i < n {
        s = s + i
        i = i + 1
    }
    return s
}
fn main() {
    print(sum(1001))
}
"""
WHILE_OUT = b"500500\n"

# 条件码映射：六个 if 对应 6 个 jcc（JGE/JG/JLE/JL/JNE/JE）。
# `id(0)` 只是"体内有调用、因此不会被内联"的哑调用（与块 2-a 的夹具同款手法）。
COND_SRC = """module m
fn id(x: int) -> int {
    let t = x * 1
    return t
}
fn c(a: int, b: int) -> int {
    let k = id(0)
    if a < b { return 1 }
    if a <= b { return 2 }
    if a > b { return 3 }
    if a >= b { return 4 }
    if a == b { return 5 }
    if a != b { return 6 }
    return 0
}
fn main() {
    print(c(3, 4))
}
"""
COND_OUT = b"1\n"
# 期望的 A64 条件后缀（**本文件独立维护**，不 import 编译器里的表）。
# 方向：`if <cond> { body }` 降级成"条件**不**成立就跳过 body"，
# 所以 `a < b` → JGE、`a <= b` → JG、`a > b` → JLE、`a >= b` → JL、
# `a == b` → JNE、`a != b` → JE。
COND_WANT = ["ge", "gt", "le", "lt", "ne", "eq"]

# JCMPI 的三档立即数：0..4095 / 4096（lsl12）/ 67108864（>24 位）。
IMM_SRC = """module m
fn id(x: int) -> int {
    let t = x * 1
    return t
}
fn f(n: int) -> int {
    let t = id(0)
    if n == 67108864 { return 1 }
    if n == 4096 { return 2 }
    if n == 2 { return 3 }
    return 0
}
fn main() {
    print(f(67108864))
    print(f(4096))
    print(f(2))
    print(f(4095))
}
"""
IMM_OUT = b"1\n2\n3\n0\n"

# 本门禁允许出现在被测函数里的 opcode（多一个就说明"以为验证的是 X"）。
FIB_IR_OPS = {"PARAM", "NOP", "JCMPI", "MOV", "RET", "LAB", "BINI", "ARG",
              "CALL", "ADD", "CONST"}
WHILE_IR_OPS = {"PARAM", "NOP", "CONST", "JMP", "ALIGN", "LAB", "ADD", "BINI",
                "JCMP", "MOV", "RET", "CALL", "ARG"}

# irdump 一行：`  2  JCMPI  dst=141(  -  )  a=1  b=2  imm=1`
IRD_RE = re.compile(
    r"^\s*(\d+)\s+(\S+)\s+dst=(\d+)\(\s*(.*?)\s*\)\s+"
    r"a=(-?\d+)\s+b=(-?\d+)\s+imm=(-?\d+)")
IRD_FRAME_RE = re.compile(r"frame=(\d+)B")

# objdump 一行（\t 分隔）：`  4000dc:\t5400006a \tb.ge\t0x4000e8  // b.tcont`
OBJ_RE = re.compile(
    r"^\s*([0-9a-f]+):\s+([0-9a-f]{8})\s+(\S+)(?:\s+(.*?))?\s*$")

# x86 cc 低 4 位 → A64 条件后缀（jcc 0x8x 与 setcc 0x9x 的低位映射相同）。
CC_TO_SUFFIX = {0x4: "eq", 0x5: "ne", 0x2: "lo", 0x3: "hs", 0x7: "hi",
                0x6: "ls", 0xC: "lt", 0xD: "ge", 0xE: "le", 0xF: "gt"}
# 后缀 → A64 cond 编码（b.cond 的 bit3:0）
SUFFIX_TO_COND = {"eq": 0, "ne": 1, "hs": 2, "cs": 2, "lo": 3, "cc": 3,
                  "mi": 4, "pl": 5, "vs": 6, "vc": 7, "hi": 8, "ls": 9,
                  "ge": 10, "lt": 11, "gt": 12, "le": 13, "al": 14, "nv": 15}


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------
def _is_elf(path):
    try:
        with open(path, "rb") as f:
            return f.read(4) == b"\x7fELF"
    except OSError:
        return False


def tool_cmd(path):
    """可执行文件 → argv 前缀：.py → python，ELF → 直接跑，其余 → wine。"""
    path = os.path.abspath(path)
    if path.endswith(".py"):
        return [sys.executable, path]
    if os.name == "nt" or _is_elf(path):
        return [path]
    wine = shutil.which("wine")
    if not wine:
        raise SystemExit(f"[setup] {path} 不是 ELF，且本机没有 wine")
    return [wine, path]


def run(cmd, timeout=900):
    env = dict(os.environ, WINEDEBUG="-all")
    try:
        return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                              timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        class _R:
            returncode = -9
            stdout = ""
            stderr = "TIMEOUT"
        return _R()


class Ledger:
    def __init__(self):
        self.ok = 0
        self.bad = 0
        self.skip = 0
        self.fail_names = []

    def record(self, name, ok, detail=""):
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}"
              + (f" —— {detail}" if detail else ""))
        if ok:
            self.ok += 1
        else:
            self.bad += 1
            self.fail_names.append(name)
        return ok

    def skip_(self, name, why):
        print(f"  [SKIP] {name} —— {why}")
        self.skip += 1


# ---------------------------------------------------------------------------
# 解析器（纯函数，`--self-test` 直接喂伪造数据）
# ---------------------------------------------------------------------------
def parse_objdump(text):
    """objdump → [{addr, word, mn, ops, target}]（顺序即地址顺序）。"""
    out = []
    for line in text.splitlines():
        m = OBJ_RE.match(line)
        if not m:
            continue
        addr = int(m.group(1), 16)
        word = int(m.group(2), 16)
        mn = m.group(3)
        ops = (m.group(4) or "").strip()
        tgt = None
        if mn in ("b", "bl", "cbz", "cbnz") or mn.startswith("b."):
            mt = re.search(r"0x([0-9a-f]+)", ops)
            if mt:
                tgt = int(mt.group(1), 16)
        out.append({"addr": addr, "word": word, "mn": mn, "ops": ops,
                    "target": tgt})
    return out


def parse_irdump(text):
    """`irdump <src> <fn> --target arm64` → {frame, insns}。"""
    frame = None
    m = IRD_FRAME_RE.search(text)
    if m:
        frame = int(m.group(1))
    insns = []
    for line in text.splitlines():
        m = IRD_RE.match(line)
        if not m:
            continue
        insns.append({"i": int(m.group(1)), "op": m.group(2),
                      "dst": int(m.group(3)), "dloc": m.group(4).strip(),
                      "a": int(m.group(5)), "b": int(m.group(6)),
                      "imm": int(m.group(7))})
    return {"frame": frame, "insns": insns}


def load_segments(blob):
    """单 PT_LOAD 的 (file_off, vaddr, filesz) 列表。"""
    e_phoff = struct.unpack_from("<Q", blob, 0x20)[0]
    e_phentsize, e_phnum = struct.unpack_from("<HH", blob, 0x36)
    segs = []
    for k in range(e_phnum):
        p = struct.unpack_from("<IIQQQQQQ", blob, e_phoff + k * e_phentsize)
        if p[0] == 1:                       # PT_LOAD
            segs.append((p[2], p[3], p[5]))
    return segs


def file_off(vaddr, segs):
    for off, va, fsz in segs:
        if va <= vaddr < va + fsz:
            return off + (vaddr - va)
    return None


def word_at(blob, vaddr, segs):
    o = file_off(vaddr, segs)
    if o is None or o + 4 > len(blob):
        return None
    return struct.unpack_from("<I", blob, o)[0]


def find_fn_range(insns):
    """靠 `bl` 目标反推被测函数的地址区间 `[fn_start, main_start)`。

    * entry 的第一条 `bl` → main；
    * main 的第一条 `bl` → 被测函数（fixture 里 main 的第一个调用就是它）。

    反推不成立时**显式报错**（不允许静默跳过）。
    """
    tail = [i for i in insns if i["addr"] >= ELF_ENTRY]
    if not tail:
        return None, "反汇编里没有 >= entry 的指令"
    mains = [i for i in tail if i["mn"] == "bl" and i["target"]]
    if not mains:
        return None, "entry 里没有 bl（找不到 main）"
    main_start = mains[0]["target"]
    inner = [i for i in tail if i["addr"] >= main_start and i["mn"] == "bl"
             and i["target"]]
    if not inner:
        return None, "main 里没有 bl（找不到被测函数）"
    fn_start = inner[0]["target"]
    if fn_start >= main_start:
        return None, (f"被测函数 {fn_start:#x} 不在 main({main_start:#x}) 之前："
                      "布局假设失效，拒绝静默跳过")
    return (fn_start, main_start), ""


def expected_conds(ir_insns):
    """IR 里的 JCMP/JCMPI 顺序 → 期望的 A64 条件后缀顺序（独立映射表）。

    `JCMPI` 的 FLAG_TEST 形态（`(a&b)==0` 融合）把 cc 编成 0x180+，先减回去。
    """
    out = []
    for ins in ir_insns:
        if ins["op"] in ("JCMP", "JCMPI"):
            cc = ins["dst"]
            if 0x180 <= cc <= 0x18F:
                cc = cc - 0x100
            suf = CC_TO_SUFFIX.get(cc & 0x0F) if 0x80 <= cc <= 0x8F else None
            out.append(suf if suf else f"?{cc:02x}")
    return out


def actual_conds(insns, lo, hi):
    """反汇编区间内的 `b.<cond>` 后缀（地址顺序）。"""
    return [i["mn"][2:] for i in insns
            if lo <= i["addr"] < hi and i["mn"].startswith("b.")]


def check_cond_list(want, got):
    if want != got:
        return False, f"条件后缀 {got} ≠ 期望 {want}（IR 的 jcc 映射对不上）"
    return True, f"逐个对上：{got}"


def check_branch_words(insns, blob, segs, lo, hi):
    """L1b：`b.cond` 的 imm19 / `b` 的 imm26 由目标反算后必须等于文件里的字。"""
    bad = []
    n_cond = 0
    n_b = 0
    for i in insns:
        if not (lo <= i["addr"] < hi):
            continue
        mn = i["mn"]
        if mn.startswith("b."):
            suf = mn[2:]
            cond = SUFFIX_TO_COND.get(suf)
            if cond is None:
                bad.append(f"{i['addr']:#x} 未知条件 {mn}")
                continue
            if i["target"] is None:
                bad.append(f"{i['addr']:#x} {mn} 没解出目标")
                continue
            delta = i["target"] - i["addr"]
            if delta % 4 != 0:
                bad.append(f"{i['addr']:#x} {mn} 目标差 {delta} 不是 4 的倍数")
                continue
            want = 0x54000000 | (((delta >> 2) & 0x7FFFF) << 5) | cond
            n_cond += 1
        elif mn == "b":
            if i["target"] is None:
                bad.append(f"{i['addr']:#x} b 没解出目标")
                continue
            delta = i["target"] - i["addr"]
            if delta % 4 != 0:
                bad.append(f"{i['addr']:#x} b 目标差 {delta} 不是 4 的倍数")
                continue
            want = 0x14000000 | ((delta >> 2) & 0x3FFFFFF)
            n_b += 1
        else:
            continue
        got = word_at(blob, i["addr"], segs)
        if got is None:
            bad.append(f"{i['addr']:#x} {mn} 的地址不在文件里")
            continue
        if got != i["word"]:
            bad.append(f"{i['addr']:#x} {mn}: 反汇编显示 {i['word']:#010x} ≠ "
                       f"文件里的字 {got:#010x}（解析/地址映射错？）")
        elif got != want:
            bad.append(f"{i['addr']:#x} {mn}: 文件字 {got:#010x} ≠ "
                       f"由目标反算 {want:#010x}")
    return n_cond, n_b, bad


def check_loop_align(loop_head, cmp_addr=None, jmp_target=None):
    """L1d：循环头对齐 + `JMP` 目标必须落在循环条件的比较序列里。

    max-skip=8（与 x86 的 `-falign-loops=16:8` 同口径）：要补 >8 字节就不对齐，
    所以 `head % 16 == 4`（要补 12）是**合法**的跳过；`head % 16 ∈ {8, 12}`
    （要补 8 / 4，都 ≤8）却没对齐，才是 ALIGN 没发射/补错。

    `JMP` 的目标是 `LAB`，而 `LAB` 落在 `JCMP` 的**第一条发射**上；`JCMP` 的两个
    操作数在帧槽/别的寄存器时，那条 `LAB` 前面还有 1–2 条 `mov`（本例 `mov x17,
    x20; mov x16, x19; cmp`），所以判据是"目标 ≤ cmp 且只隔 ≤ 2 条 mov"，
    **不是**"目标 == cmp"。
    """
    rem = loop_head % 16
    if rem == 0:
        detail = f"循环头 {loop_head:#x} 16 对齐"
    else:
        pad = 16 - rem
        if pad != 12:
            return False, (f"循环头 {loop_head:#x} 未对齐（%16={rem}，要补 {pad} "
                           "字节 ≤ 8 却没补）—— ALIGN 没发射或补的不是 NOP 字")
        detail = f"循环头 {loop_head:#x} 属 max-skip 合法跳过（要补 12 > 8）"
    if cmp_addr is not None and jmp_target is not None:
        if not (cmp_addr - 12 <= jmp_target <= cmp_addr):
            return False, (f"JMP 目标 {jmp_target:#x} 不在循环条件 cmp "
                           f"{cmp_addr:#x} 的前 3 条指令内（imm26 回填到错的标签？）")
        detail += f"；JMP {jmp_target:#x} → 条件 cmp {cmp_addr:#x}"
    return True, detail


def find_cmp_imm(insns, lo, hi, expr):
    """区间内找一条 `cmp`，其操作数匹配 `expr`（正则）。"""
    for i in insns:
        if lo <= i["addr"] < hi and i["mn"] == "cmp" and re.search(expr, i["ops"]):
            return i
    return None


def check_imm_tiers(insns, lo, hi):
    """L1c：`JCMPI` 的三档立即数形态必须真的按预期发射。"""
    # ① 2 → `cmp xN, #0x2`（imm12 一条）
    if find_cmp_imm(insns, lo, hi, r"#0x2(?![0-9a-f])") is None:
        return False, "没有 `cmp #0x2`（imm12 档没发）"
    # ② 4096 → `cmp xN, #0x1, lsl #12`
    if find_cmp_imm(insns, lo, hi, r"#0x1,\s*lsl\s*#12") is None:
        return False, "没有 `cmp #0x1, lsl #12`（lsl12 档没发）"
    # ③ 67108864 → movz/mov 先造进 x16，再 `cmp xN, x16`
    mov = None
    for i in insns:
        if not (lo <= i["addr"] < hi):
            continue
        if i["mn"] in ("mov", "movz") and re.search(r"#0x4000000(?![0-9a-f])",
                                                    i["ops"]):
            mov = i
            break
    if mov is None:
        return False, "没有 `mov x16, #0x4000000`（>12 位立即数没走 movz 构造）"
    # 紧随其后的必须是一条**寄存器**形态的 cmp（不是把大数塞进 imm12）
    nxt = [i for i in insns if i["addr"] == mov["addr"] + 4]
    if not nxt:
        return False, f"{mov['addr']:#x} 的 mov 后面没有指令"
    n = nxt[0]
    if n["mn"] != "cmp" or not re.search(r"x\d+,\s*x\d+$", n["ops"].split("//")[0].strip()):
        return False, f"{n['addr']:#x} 不是寄存器形态的 cmp：{n['mn']} {n['ops']}"
    # 区间里不允许出现"把大数截成 imm12"的痕迹（cmp 带 #0x4000000 之类）
    for i in insns:
        if lo <= i["addr"] < hi and i["mn"] == "cmp" and "#0x4000000" in i["ops"]:
            return False, f"{i['addr']:#x} 出现了 `cmp #0x4000000` —— 立即数被截断"
    return True, (f"{mov['addr']:#x} mov #0x4000000 → {n['addr']:#x} "
                  f"cmp {n['ops'].split('//')[0].strip()}；"
                  "另有 `cmp #0x2` 与 `cmp #0x1, lsl #12` 两档")


# ---------------------------------------------------------------------------
# 编译 / 反汇编 / 执行
# ---------------------------------------------------------------------------
def build_fixture(exe, tag, src_path):
    """编一个夹具，返回 (elf 路径, 错误信息)；顺带钉住容器头。"""
    os.makedirs(BUILD, exist_ok=True)
    out = os.path.join(BUILD, tag + ".elf")
    if os.path.exists(out):
        os.remove(out)
    r = run(tool_cmd(exe) + ["build", os.path.relpath(src_path, ROOT),
                             "--target", "arm64",
                             "-o", os.path.relpath(out, ROOT), "-j", "1"])
    if r.returncode != 0 or not os.path.exists(out):
        return None, ("rc=%d：%s" % (r.returncode,
                      ((r.stdout or "") + (r.stderr or "")).strip()[-240:]))
    os.chmod(out, 0o755)                    # 不 chmod，qemu 静默 rc=1
    data = open(out, "rb").read()
    if data[:4] != b"\x7fELF" or len(data) < 0x78:
        return None, "产物不是 ELF64"
    e_type, e_machine = struct.unpack_from("<HH", data, 0x10)
    e_entry = struct.unpack_from("<Q", data, 0x18)[0]
    if (e_type, e_machine, e_entry) != (ET_DYN, EM_AARCH64, ELF_ENTRY):
        return None, (f"容器不对：e_type={e_type} e_machine={e_machine} "
                      f"e_entry={e_entry:#x}")
    return out, ""


def probe_irdump(exe, src_path, fn):
    r = run(tool_cmd(exe) + ["irdump", os.path.relpath(src_path, ROOT), fn,
                             "--target", "arm64"])
    text = (r.stdout or "") + (r.stderr or "")
    if r.returncode != 0:
        return None, f"irdump rc={r.returncode}：{text.strip()[:200]}"
    return parse_irdump(r.stdout or ""), ""


def probe_disasm(elf, objdump):
    """整文件反汇编（单 PT_LOAD、无节表，必须 `-D -b binary`）。"""
    r = run([objdump, "-D", "-b", "binary", "-m", "aarch64",
             f"--adjust-vma={ELF_BASE:#x}", elf])
    if r.returncode != 0 or not (r.stdout or "").strip():
        return None, f"objdump rc={r.returncode}：{(r.stderr or '').strip()[:160]}"
    insns = parse_objdump(r.stdout or "")
    if len(insns) < 16:
        return None, f"objdump 只解出 {len(insns)} 条指令"
    return insns, ""


def check_stdout(got, want, rc, want_rc=0):
    if got != want:
        return False, f"stdout={got!r}（期望 {want!r}）"
    if rc != want_rc:
        return False, f"rc={rc}（期望 {want_rc}）"
    return True, f"stdout={got!r}、rc={rc}"


def probe_qemu(qemu, elf, want, want_rc=0):
    r = run([qemu, elf], timeout=600)
    return check_stdout((r.stdout or "").encode(), want, r.returncode, want_rc)


def probe_emu(elf, want, max_steps=None):
    outs = []
    for bias in EMU_BIASES:
        cmd = [sys.executable, EMU, elf]
        if max_steps is not None:
            cmd.append(str(max_steps))
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=600,
                           cwd=ROOT, env=dict(os.environ, QLM_A64_BIAS=hex(bias)))
        ok, detail = check_stdout((r.stdout or "").encode(), want, r.returncode)
        if not ok:
            return False, f"bias={bias:#x}：{detail} {(r.stderr or '')[:200]}"
        outs.append(hex(bias))
    return True, f"模拟器 3/3 bias 一致（{', '.join(outs)}）"


def patch_words(elf, patches, tag):
    """把 (vaddr, word) 补丁写进一份产物副本，返回新路径（运行期负控用）。"""
    raw = bytearray(open(elf, "rb").read())
    segs = load_segments(raw)
    for vaddr, word in patches:
        o = file_off(vaddr, segs)
        if o is None or o + 4 > len(raw):
            return None, f"{vaddr:#x} 不在文件里"
        struct.pack_into("<I", raw, o, word)
    out = os.path.join(BUILD, os.path.basename(elf) + "." + tag)
    with open(out, "wb") as f:
        f.write(raw)
    os.chmod(out, 0o755)
    return out, ""


def probe_neg_cond_flip(elf, insns, lo, hi, want_out):
    """运行期负控 ①：把第一条 `b.cond` 的条件位翻一位，输出必须**变**。

    这条防的是"条件码映射整体反了但夹具恰好仍然对"：映射反了 → 这条 b.cond
    走反 → 执行结果必然不同（`c(3,4)` 从 1 变 2 之类）。
    """
    conds = [i for i in insns if lo <= i["addr"] < hi and i["mn"].startswith("b.")]
    if not conds:
        return False, "区间里没有 b.cond，无法做条件位负控"
    c = conds[0]
    new = c["word"] ^ 0x1                   # cond ^ 1 = 条件取反（A64 恰好是异或 1）
    bad, why = patch_words(elf, [(c["addr"], new)], "condflip")
    if bad is None:
        return False, why
    r = subprocess.run([sys.executable, EMU, bad, "20000000"],
                       capture_output=True, text=True, timeout=600, cwd=ROOT,
                       env=dict(os.environ, QLM_A64_BIAS=hex(EMU_BIASES[1])))
    got = (r.stdout or "").encode()
    if got == want_out:
        return False, (f"{c['mn']} 的条件位翻一位后 stdout 仍然相同"
                       " —— 夹具对条件码错误不敏感，判据无效")
    return True, (f"{c['mn']}@{c['addr']:#x} 条件位翻转后 stdout 变成 {got!r}"
                  "（条件码方向真的被执行到了）")


def probe_neg_cmp_imm(elf, insns, lo, hi, want_out):
    """运行期负控 ②：把 `cmp xN, #0x2`（fib 的 `n < 2`）的 imm12 改成 `#0x3`。

    **为什么 fib 不用 imm19+1**：实测 fib 的 `b.ge` 目标是 `mov x17, x19`
    （把 n 重新装进 x17），而这条 mov 是**冗余**的（x17 在 `cmp` 前刚装过同一个
    n）—— 跳过它输出仍然是 `75025`。所以"imm19 扰动"在 fib 上**不敏感**，
    拿它当负控会自我欺骗；fib 改用"比较立即数"扰动（结果必然变），
    imm19 的回填由静态 L1b 逐字反算钉死（不是靠运行期）。
    """
    target = None
    for i in insns:
        if lo <= i["addr"] < hi and i["mn"] == "cmp" \
                and re.search(r"#0x2(?![0-9a-f])", i["ops"]):
            target = i
            break
    if target is None:
        return False, "找不到 `cmp #0x2`（fib 的 n<2），无法做比较立即数负控"
    imm12 = (target["word"] >> 10) & 0xFFF
    if imm12 != 2:
        return False, f"cmp 的 imm12={imm12}（期望 2），负控口径失效"
    new = (target["word"] & ~(0xFFF << 10)) | (3 << 10)
    bad, why = patch_words(elf, [(target["addr"], new)], "cmpimm")
    if bad is None:
        return False, why
    r = subprocess.run([sys.executable, EMU, bad, "20000000"],
                       capture_output=True, text=True, timeout=600, cwd=ROOT,
                       env=dict(os.environ, QLM_A64_BIAS=hex(EMU_BIASES[1])))
    got = (r.stdout or "").encode()
    if got == want_out:
        return False, ("把 `cmp #0x2` 改成 `#0x3` 后 stdout 仍然相同 —— "
                       "夹具对 JCMPI 的立即数不敏感，判据无效")
    return True, (f"cmp@{target['addr']:#x} 的立即数 2→3 后 stdout 变成 {got!r}"
                  "（JCMPI 的比较立即数真的被执行到了）")


# ---------------------------------------------------------------------------
# L2：IR 判据
# ---------------------------------------------------------------------------
def check_ir_ops(parsed, allowed, want_ops):
    if parsed is None or not parsed["insns"]:
        return False, "irdump 没解析到任何指令（清单格式变了？）"
    ops = [ins["op"] for ins in parsed["insns"]]
    extra = sorted(set(ops) - allowed)
    if extra:
        return False, f"出现计划外的 opcode {extra}（本门禁没打算验它们）"
    missing = [op for op in want_ops if op not in ops]
    if missing:
        return False, f"缺少期望的 opcode {missing}（降级把结构拍平了？）"
    return True, f"opcode 集合 {sorted(set(ops))}（frame={parsed['frame']}B）"


def check_fib_ir(parsed):
    ok, detail = check_ir_ops(parsed, FIB_IR_OPS,
                              ("JCMPI", "BINI", "CALL", "ADD", "PARAM"))
    if not ok:
        return False, detail
    jc = [i for i in parsed["insns"] if i["op"] == "JCMPI"]
    if len(jc) != 1 or jc[0]["dst"] != 0x8D:
        return False, f"fib 的 JCMPI 应恰好 1 条且 cc=0x8D(JGE)，实测 {jc}"
    bins = [i for i in parsed["insns"] if i["op"] == "BINI"]
    subs = sorted((i["imm"], i["b"]) for i in bins)
    if subs != [(1, 4), (2, 4)]:
        return False, f"fib 的 BINI 应是 (imm=1,sub=SUB) 与 (imm=2,sub=SUB)，实测 {subs}"
    return True, detail + "；JCMPI cc=0x8D、BINI(SUB) imm=1/2"


def check_while_ir(parsed):
    ok, detail = check_ir_ops(parsed, WHILE_IR_OPS, ("JMP", "ALIGN", "JCMP"))
    if not ok:
        return False, detail
    al = [i for i in parsed["insns"] if i["op"] == "ALIGN"]
    if not al or al[0]["imm"] != 16:
        return False, f"while 夹具的 ALIGN 应是 imm=16，实测 {al}"
    return True, detail + "；JMP + ALIGN(16) + JCMP 都在"


def check_imm_ir(parsed):
    ok, detail = check_ir_ops(parsed, {"PARAM", "NOP", "CONST", "JCMPI", "RET",
                                       "LAB", "MOV", "CALL", "ARG"},
                              ("JCMPI",))
    if not ok:
        return False, detail
    imms = [i["b"] for i in parsed["insns"] if i["op"] == "JCMPI"]
    if imms != [67108864, 4096, 2]:
        return False, f"JCMPI 的比较常量应为 [67108864, 4096, 2]，实测 {imms}"
    return True, detail + "；JCMPI imm=67108864/4096/2 三档都在"


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def run_fixture(led, exe, objdump, qemu, tag, src_path, fn, want_out,
                ir_check=None, extra_static=None, neg_controls=None):
    print(f"-- {tag} --")
    elf, why = build_fixture(exe, tag, src_path)
    if elf is None:
        return led.record(f"{tag}: L0 编译", False, why)
    blob = open(elf, "rb").read()
    segs = load_segments(blob)
    led.record(f"{tag}: L0 编译出 AArch64/ET_DYN", True,
               f"{len(blob)} 字节、e_entry={ELF_ENTRY:#x}")

    parsed, why = probe_irdump(exe, src_path, fn)
    if parsed is None:
        led.record(f"{tag}: L2 irdump", False, why)
        return False
    if ir_check is not None:
        ok, detail = ir_check(parsed)
        led.record(f"{tag}: L2 IR 形态", ok, detail)

    if not objdump:
        led.skip_(f"{tag}: L1 objdump", "本机没有 aarch64-linux-gnu-objdump")
    else:
        insns, why = probe_disasm(elf, objdump)
        if insns is None:
            led.record(f"{tag}: L1 objdump", False, why)
        else:
            rng, why = find_fn_range(insns)
            if rng is None:
                led.record(f"{tag}: L1 函数区间反推", False, why)
            else:
                lo, hi = rng
                want_conds = expected_conds(parsed["insns"])
                got_conds = actual_conds(insns, lo, hi)
                led.record(f"{tag}: L1a 条件码映射（IR cc → b.cond 后缀）",
                           *check_cond_list(want_conds, got_conds))
                n_cond, n_b, bads = check_branch_words(insns, blob, segs, lo, hi)
                ok = not bads
                led.record(f"{tag}: L1b 分支回填（imm19/imm26 由目标反算）", ok,
                           (f"{n_cond} 条 b.cond + {n_b} 条 b 逐字对上"
                            if ok else "；".join(bads[:4])))
                if extra_static is not None:
                    ok, detail = extra_static(insns, lo, hi, blob, segs)
                    led.record(f"{tag}: L1c/L1d 静态附加判据", ok, detail)
                if neg_controls is not None:
                    for name, fnc in neg_controls:
                        led.record(f"{tag}: N 运行期负控 —— {name}",
                                   *fnc(elf, insns, lo, hi, want_out))

    ok, detail = probe_emu(elf, want_out)
    led.record(f"{tag}: L5 a64_emu stdout（3 个 bias）", ok, detail)
    if not qemu:
        led.skip_(f"{tag}: L3 qemu", "--no-qemu 或本机没有 qemu-aarch64")
    else:
        led.record(f"{tag}: L3 qemu-aarch64 stdout/rc",
                   *probe_qemu(qemu, elf, want_out))
    return True


def run_checks(exe, name, use_qemu=True):
    led = Ledger()
    print(f"== fib/F 档门禁：{name} ==")
    qemu = shutil.which("qemu-aarch64") if use_qemu else None
    objdump = shutil.which("aarch64-linux-gnu-objdump")

    run_fixture(led, exe, objdump, qemu, "fib", FIB_SRC, "fib", FIB_OUT,
                ir_check=check_fib_ir,
                neg_controls=[("条件位翻转", probe_neg_cond_flip),
                              ("比较立即数扰动", probe_neg_cmp_imm)])
    run_fixture(led, exe, objdump, qemu, "while", _ensure_src("while", WHILE_SRC),
                "sum", WHILE_OUT,
                ir_check=check_while_ir,
                extra_static=check_while_static)
    run_fixture(led, exe, objdump, qemu, "cond", _ensure_src("cond", COND_SRC),
                "c", COND_OUT, neg_controls=[("条件位翻转", probe_neg_cond_flip)])
    run_fixture(led, exe, objdump, qemu, "imm", _ensure_src("imm", IMM_SRC),
                "f", IMM_OUT, ir_check=check_imm_ir,
                extra_static=check_imm_static)
    return led


def _ensure_src(tag, body):
    os.makedirs(BUILD, exist_ok=True)
    p = os.path.join(BUILD, tag + ".qma")
    with open(p, "w", encoding="utf-8") as f:
        f.write(body)
    return p


def check_while_static(insns, lo, hi, blob, segs):
    """while：后向条件跳 = 循环头（ALIGN 之后），前向 `b` = 循环条件的 cmp。

    `RET` 也会发前向 `b C_EP`，所以**不能**靠"只有一条前向 b"来认 JMP；
    这里认的是"目标正好落在那条 `cmp` 上的前向 `b`"。
    """
    back = [i for i in insns if lo <= i["addr"] < hi and i["mn"].startswith("b.")
            and i["target"] is not None and i["target"] < i["addr"]]
    if len(back) != 1:
        return False, f"后向条件跳应恰好 1 条（while 回边），实测 {len(back)}"
    back = back[0]
    cmp_addr = back["addr"] - 4             # `_emit_ir_a64_jcmp`：cmp 紧接 b.cond
    cmp_ins = [i for i in insns if i["addr"] == cmp_addr]
    if not cmp_ins or cmp_ins[0]["mn"] != "cmp":
        return False, (f"{cmp_addr:#x} 不是 cmp（b.cond 前面应当是循环条件）"
                       f"：{cmp_ins[0]['mn'] if cmp_ins else '缺指令'}")
    # `LAB` 落在 JCMP 的第一条发射上；操作数需要搬时，cmp 前还有 1–2 条 mov。
    jmps = []
    for i in insns:
        if not (lo <= i["addr"] < hi) or i["mn"] != "b" or i["target"] is None:
            continue
        if not (cmp_addr - 12 <= i["target"] <= cmp_addr):
            continue
        seg = [x for x in insns if i["target"] <= x["addr"] <= cmp_addr]
        if 2 <= len(seg) <= 4 and all(x["mn"] in ("mov", "cmp") for x in seg):
            jmps.append(i)
    if len(jmps) != 1:
        return False, (f"找不到唯一一条" + f"跳到循环条件 cmp {cmp_addr:#x} 的 JMP"
                       f"（实测 {len(jmps)} 条）")
    return check_loop_align(back["target"], cmp_addr, jmps[0]["target"])


def check_imm_static(insns, lo, hi, blob, segs):
    ok, detail = check_imm_tiers(insns, lo, hi)
    if not ok:
        return False, detail
    return True, detail


# ---------------------------------------------------------------------------
# --self-test：判据必须能红（R4 纪律）
# ---------------------------------------------------------------------------
GOOD_OBJ = """
  4000dc:\t5400006a \tb.ge\t0x4000e8  // b.tcont
  4000e0:\t14000000 \tb\t0x4000e0
"""

# 条件码换掉（ge → lt）：L1a 必须红
BAD_COND_OBJ = GOOD_OBJ.replace("b.ge", "b.lt")
# 反汇编文本里的字与文件里的字不一致（0x6a → 0x8a）：L1b 必须红
BAD_WORD_OBJ = GOOD_OBJ.replace("5400006a", "5400008a")
# 目标改 4 字节但文件字不动（由目标反算 ≠ 文件字）：L1b 必须红
BAD_TGT_OBJ = GOOD_OBJ.replace("b.ge\t0x4000e8", "b.ge\t0x4000ec")


def _fake_elf(vaddr, word):
    """造一个最小的 '单 PT_LOAD' 字节串 + 段表，给纯函数判据喂数据。"""
    blob = bytearray(0x200)
    struct.pack_into("<I", blob, 0x100, word)
    segs = [(0, vaddr - 0x100, 0x200)]
    return bytes(blob), segs


def probe_self_test():
    led = Ledger()
    print("== --self-test：判据必须能抓住伪造的反汇编 ==")

    ins = parse_objdump(GOOD_OBJ)           # addr 0x4000dc / 0x4000e0
    blob, segs = _fake_elf(0x4000dc, 0x5400006a)
    # 第二条 b 的字也放进 blob（0x4000e0 → 文件偏移 0x104）
    raw = bytearray(blob)
    struct.pack_into("<I", raw, 0x104, 0x14000000)
    blob = bytes(raw)

    n_cond, n_b, bads = check_branch_words(ins, blob, segs, 0x4000dc, 0x400100)
    led.record("N1 分支回填：一致的 b.cond/b 必须绿",
               n_cond == 1 and n_b == 1 and not bads,
               f"{n_cond} cond / {n_b} b，bads={bads}")

    bad_ins = parse_objdump(BAD_WORD_OBJ)
    _n, _nb, bads2 = check_branch_words(bad_ins, blob, segs, 0x4000dc, 0x400100)
    led.record("N2 分支回填：反汇编文本与文件字不一致必须红", bool(bads2),
               "；".join(bads2[:2]))
    tgt_ins = parse_objdump(BAD_TGT_OBJ)
    _n, _nb, bads3 = check_branch_words(tgt_ins, blob, segs, 0x4000dc, 0x400100)
    led.record("N2b 分支回填：目标与 imm19 对不上必须红", bool(bads3),
               "；".join(bads3[:2]))

    want = expected_conds([{"op": "JCMPI", "dst": 0x8D},
                           {"op": "JCMP", "dst": 0x84}])
    two = parse_objdump(
        "  4000dc:\t5400006a \tb.ge\t0x4000e8\n"
        "  4000e0:\t54000000 \tb.eq\t0x4000e0\n")
    got = actual_conds(two, 0x4000dc, 0x400100)
    led.record("N3 条件映射：IR(0x8D/0x84) 对应 b.ge/b.eq 必须绿",
               want == ["ge", "eq"] and check_cond_list(want, got)[0],
               f"want={want} got={got}")
    ok, _ = check_cond_list(want, ["lt", "eq"])
    led.record("N4 条件映射：把 ge 换成 lt 必须红", not ok)
    ok, _ = check_cond_list(expected_conds([{"op": "JCMPI", "dst": 0x8A}]),
                            ["ge"])
    led.record("N5 无对应条件码（0x8A 奇偶）必须报 '?' 而不是猜一个",
               not ok)

    led.record("N6 循环头 16 对齐必须绿", check_loop_align(0x4000d0)[0])
    led.record("N7 循环头 pad=8（要补 8 字节）没补必须红",
               not check_loop_align(0x4000d8)[0])
    led.record("N8 循环头 pad=12（max-skip 合法跳过）必须绿",
               check_loop_align(0x4000d4)[0])
    ok, _ = check_loop_align(0x4000d0, 0x4000d8, 0x4000dc)
    led.record("N9 JMP 目标 ≠ 循环条件 cmp 必须红", not ok)

    # L1c：伪造三档形态齐全的片段必须绿，缺 lsl12 档必须红
    good = parse_objdump(
        "  400100:\tf1000a3f \tcmp\tx17, #0x2\n"
        "  400104:\tf140063f \tcmp\tx17, #0x1, lsl #12\n"
        "  400108:\td2a08010 \tmov\tx16, #0x4000000             	// #67108864\n"
        "  40010c:\teb10023f \tcmp\tx17, x16\n")
    ok, detail = check_imm_tiers(good, 0x400100, 0x400200)
    led.record("N10 三档立即数齐全必须绿", ok, detail)
    bad = parse_objdump(
        "  400100:\tf1000a3f \tcmp\tx17, #0x2\n"
        "  400108:\td2a08010 \tmov\tx16, #0x4000000\n"
        "  40010c:\teb10023f \tcmp\tx17, x16\n")
    ok, _ = check_imm_tiers(bad, 0x400100, 0x400200)
    led.record("N11 缺 lsl12 档必须红", not ok)

    # 函数区间反推：没有 bl 必须报错（而不是静默返回空区间）
    rng, why = find_fn_range(parse_objdump(
        "  400078:\td2800020 \tmov\tx0, #0x1\n"))
    led.record("N12 没有 bl 时函数区间反推必须显式报错", rng is None and bool(why),
               why)
    return led


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--qlmc", default=DEFAULT_QLMC)
    ap.add_argument("--no-qemu", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    if args.self_test:
        led = probe_self_test()
        print(f"PASS={led.ok} FAIL={led.bad}")
        if led.bad:
            print("  FAIL 项：" + " / ".join(led.fail_names))
        return 0 if led.bad == 0 else 1

    exe = args.qlmc
    if not os.path.exists(exe):
        print(f"[setup] 编译器不存在：{exe}")
        print("        先构建一份：QLM_NO_CACHE=1 python3 tools/stage0/qlm_cli.py "
              "build bootstrap/qlmc/qlmc.qma --target win -o build/impl/qlmc.exe")
        print("        （**不允许静默跳过**：被跳过的门禁等于没有）")
        return 2
    led = run_checks(exe, os.path.relpath(exe, ROOT), use_qemu=not args.no_qemu)
    print(f"PASS={led.ok} FAIL={led.bad} SKIP={led.skip}")
    if led.bad:
        print("  FAIL 项：" + " / ".join(led.fail_names))
    return 0 if led.bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
