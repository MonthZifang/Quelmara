#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""块 2-a 的主判据：**`x28` 帧槽的 `str`/`ldr` 真的被执行，而且偏移算对**。

## 为什么必须单独一条门禁

块 1 的三条残余风险里第一条是「`x28` 的槽访存路径零覆盖」：H 档任何程序都
**不产生溢出**，`ldr/str [x28,#off]` 的代码存在但从未执行。实测确认，
**最朴素的 6 个 `let` + `print(和)` 并不能覆盖它**：

    let a=1 … let f=6; print(a+b+c+d+e+f)
    → irdump:  CONST dst=11(s0) imm=6     （只有 str）
               CONST dst=13(r8) imm=21    （和已被常量折叠，f 从未被读回）

`_opt` 的常量折叠（`qlmc.qma:16091`）会把整条表达式折成立即数，于是
「第 6 个变量落 s0」只证明**写**，证明不了**读**。要逼出 `ldr` 必须有
**运行期值**：本门禁的夹具用一个「体内有调用、因此不会被内联」的哑函数
造出 6 个运行期值，main 里才会出现

    MOV dst=16(s0) a=18     ← str x?,[x28,#off]
    ADD dst=19 a=20 b=16    ← ldr x?,[x28,#off]

## 判据四层（每层独立可失败）

| 层 | 判据 | 抓什么 |
|---|---|---|
| L2' | `irdump --target arm64 main`：`frame` 对、**有** `dst=N(sK)`、**且** N 后来被当 a/b 读过 | 「溢出发生了」且「读回发生了」 |
| L1 | `objdump -d`：`str/ldr [x28, #off]` 都在，且 off **逐个等于** `F-8*(i+1)`（`F=align16(frame)`），顺序也必须是 s0→sN | offset 算错（会静默读到别的变量）与槽序错 |
| L3 | qemu-aarch64 跑：stdout 逐字节相同、rc=0 | 语义/结构错 |
| L5 | `tests/a64_emu.py`（独立按位解码器）三个固定 bias 同 stdout | 无 qemu 的 CI 层 |
| L5b | 第三个夹具 `pint`：`print(0/-1/-1234/INT64_MAX)` 逐字节对 | 新写的 `print_i64` 运行库的符号/多位数 |
| N | `--self-test`：把 irdump/objdump 喂成错的，判据必须**红** | 防「以为在验 X，实际只验了 Y」 |

## 两个夹具：一个验"能算对"，一个验"offset 错一定看得出来"

* `six`（验收）：6 个**互不相同**的运行期值 1..6 → `print(a+b+…+f)` 必须打 `21`。
* `eight`（**区分 offset 错误**）：8 个值是 1/2/4/8/16/32/64/128，逐个 `print`。
  8 个值 → **3 个帧槽**（s0=32、s1=64、s2=128），偏移分别是 56/48/40。
  任何「基准用错」（`8*(i+1)` 而不是 `F-8*(i+1)`）或「槽序反了」都会让
  stdout 的三行变成别的数/别的顺序 —— 这正是 `21` 这种**和**证明不了的：
  和与顺序无关，逐值打印才与顺序有关。

## 已知陷阱

* 产物必须 `chmod +x`，否则 qemu 静默 rc=1（块 1 记录的坑）。
* `irdump` 的 `--target` 必须写在**函数名之后**（`irdump <src> <fn> --target arm64`），
  否则 `--target` 会被当成函数名，报「找不到函数 --target」。

## 用法

    python3 tests/a64_frame_slot_test.py --qlmc build/impl/qlmc.exe
    python3 tests/a64_frame_slot_test.py --qlmc ... --no-qemu      # CI 层
    python3 tests/a64_frame_slot_test.py --self-test               # 不需要编译器

退出码：0 = 全 PASS / 1 = 有 FAIL / 2 = 环境错误。
"""
import argparse
import os
import re
import shutil
import struct
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILD = os.path.join(ROOT, "build", "a64_frame_slot")
DEFAULT_QLMC = os.path.join(ROOT, "build", "impl", "qlmc.exe")
EMU = os.path.join(ROOT, "tests", "a64_emu.py")
EMU_BIASES = (0x10000000, 0x40000000, 0x7F000000)

# ---------------------------------------------------------------------------
# 夹具
# ---------------------------------------------------------------------------
# 哑函数 `v` 的体内有调用（`id(0)`）→ `_inline_candidate`（:9673）与
# `_inline_candidate_gen`（:9823）都拒它 —— 于是 `v(1)..v(6)` 是**运行期值**，
# 常量折叠碰不到。这是本门禁能逼出 `ldr` 的唯一原因。
_MOD = """module m
fn id(x: int) -> int {{ return x }}
fn v(x: int) -> int {{
    let t = id(0)
    return x
}}
fn main() {{
{body}
}}
"""

SIX_BODY = """    let a = v(1)
    let b = v(2)
    let c = v(3)
    let d = v(4)
    let e = v(5)
    let f = v(6)
    print(a + b + c + d + e + f)"""
SIX_SRC = _MOD.format(body=SIX_BODY)
SIX_OUT = b"21\n"
# irdump 里的 `frame=NB`（`_frame_bytes` = 槽数*8+32；A64 发射时会 align16）
SIX_FRAME = 40
SIX_SLOTS = 1

# 8 个值 → 3 个帧槽。**互不相同且按定义顺序递增**：槽序/基准算错都会改变输出。
EIGHT_VALS = (1, 2, 4, 8, 16, 32, 64, 128)
EIGHT_BODY = "\n".join(
    [f"    let {name} = v({val})" for name, val in
     zip("abcdefgh", EIGHT_VALS)] +
    [f"    print({name})" for name in "abcdefgh"])
EIGHT_SRC = _MOD.format(body=EIGHT_BODY)
EIGHT_OUT = "".join(f"{v}\n" for v in EIGHT_VALS).encode()
EIGHT_FRAME = 56
EIGHT_SLOTS = 3

# 运行库 `print_i64` 的边角值：0 / 负数 / 多位数 / INT64_MAX。
# 这些是**符号处理**的反例（A64 的 `fcvtzs` 之类在负数上最容易写错），
# 而且它们全部是常量 —— 常数折叠后只剩 `CONST + PRINT(int)`，
# 正好单独验证运行库、不与帧槽路径纠缠。
PINT_SRC = """module m
fn main() {
    print(0)
    print(7)
    print(-1)
    print(-1234)
    print(1234567890123)
    print(9223372036854775807)
}
"""
PINT_OUT = b"0\n7\n-1\n-1234\n1234567890123\n9223372036854775807\n"

ELF_BASE = 0x400000
ELF_ENTRY = 0x400078
EM_AARCH64 = 183
ET_DYN = 3

# `irdump` 的一行：`  7  MOV  dst=16(s0)  a=18  b=0  imm=0`
IRD_RE = re.compile(
    r"^\s*(\d+)\s+(\S+)\s+dst=(\d+)\(\s*(.*?)\s*\)\s+"
    r"a=(-?\d+)\s+b=(-?\d+)\s+imm=(-?\d+)")
IRD_FRAME_RE = re.compile(r"frame=(\d+)B")
SLOT_RE = re.compile(r"^s(\d+)$")

# `objdump -d` 的一行（\t 分隔）
OBJ_RE = re.compile(
    r"^\s*([0-9a-f]+):\s+([0-9a-f]{8})\s+(\S+)(?:\s+(.*?))?\s*$")
# 只认 `[x28, #imm]` / `[x28]`；别的基址（x29/sp/xN）不算帧槽访存
X28_RE = re.compile(
    r"^(str|ldr|stur|ldur)\s+(x\d+),\s*\[x28(?:,\s*#(-?\d+))?\]$")


def align16(n):
    return (n + 15) // 16 * 16


def tool_cmd(path):
    """把可执行文件变成 argv 前缀：.py → python，ELF → 直接跑，其余 → wine。"""
    path = os.path.abspath(path)
    if path.endswith(".py"):
        return [sys.executable, path]
    if os.name == "nt" or _is_elf(path):
        return [path]
    wine = shutil.which("wine")
    if not wine:
        raise SystemExit(f"[setup] {path} 不是 ELF，且本机没有 wine")
    return [wine, path]


def _is_elf(path):
    try:
        with open(path, "rb") as f:
            return f.read(4) == b"\x7fELF"
    except OSError:
        return False


def run(cmd, timeout=600):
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
# L2' irdump：帧槽"写"与"读"都必须出现
# ---------------------------------------------------------------------------
def parse_irdump(text):
    """把 `irdump <src> <fn> --target arm64` 的清单解析成纯数据（自测可直接喂）。"""
    frame = None
    m = IRD_FRAME_RE.search(text)
    if m:
        frame = int(m.group(1))
    insns = []
    for line in text.splitlines():
        m = IRD_RE.match(line)
        if not m:
            continue
        insns.append({
            "i": int(m.group(1)),
            "op": m.group(2),
            "dst": int(m.group(3)),
            "dloc": m.group(4).strip(),
            "a": int(m.group(5)),
            "b": int(m.group(6)),
            "imm": m.group(7),
        })
    return {"frame": frame, "insns": insns}


def slot_layout(insns):
    """返回 (vreg→槽号, 槽号→是否有写, 槽号→被读次数)。

    槽号来自**定义点**的 `dst=N(sK)`；后续 `a=N` / `b=N` 就是对该槽的读。
    这正是"溢出发生了"与"读回发生了"两件事的判据。
    """
    vslot = {}
    for ins in insns:
        if ins["dst"] > 0:
            m = SLOT_RE.match(ins["dloc"])
            if m:
                vslot[ins["dst"]] = int(m.group(1))
    wrote = {}
    for v, k in vslot.items():
        wrote[k] = wrote.get(k, 0) + 1
    reads = {}
    for ins in insns:
        for key in ("a", "b"):
            v = ins[key]
            if v in vslot:
                k = vslot[v]
                reads[k] = reads.get(k, 0) + 1
    return vslot, wrote, reads


def check_ir(parsed, want_frame, want_slots):
    """L2'：frame 对、槽号恰好 0..n-1、**每个槽都被读过**。"""
    if not parsed["insns"]:
        return False, "irdump 没解析到任何指令（清单格式变了？）"
    if parsed["frame"] != want_frame:
        return False, f"frame={parsed['frame']}（期望 {want_frame}）"
    vslot, wrote, reads = slot_layout(parsed["insns"])
    if len(wrote) != want_slots:
        return False, f"帧槽数 {len(wrote)}（期望 {want_slots}）：槽号 {sorted(wrote)}"
    if sorted(wrote) != list(range(want_slots)):
        return False, f"槽号必须是 0..{want_slots - 1} 连续，实测 {sorted(wrote)}"
    vreads = [k for k in sorted(reads) if reads[k] > 0]
    if len(vreads) != want_slots:
        return False, (f"只有 {vreads} 被读过（期望每个槽都被读：{list(range(want_slots))}）"
                       " —— 只写不读等于没覆盖 ldr")
    return True, (f"frame={want_frame}B、槽 {sorted(wrote)}、"
                  f"读次数 {dict(sorted(reads.items()))}")


def probe_irdump(exe, src, fn="main", target="arm64"):
    r = run(tool_cmd(exe) + ["irdump", src, fn, "--target", target])
    text = (r.stdout or "") + (r.stderr or "")
    if r.returncode != 0:
        return None, f"irdump rc={r.returncode}：{text.strip()[:160]}"
    return parse_irdump(r.stdout or ""), ""


# ---------------------------------------------------------------------------
# L1 objdump：`str/ldr [x28, #off]` 必须存在，且偏移/顺序逐个对
# ---------------------------------------------------------------------------
def parse_objdump(text):
    insns = []
    for line in text.splitlines():
        m = OBJ_RE.match(line)
        if not m:
            continue
        insns.append((int(m.group(1), 16), m.group(3), (m.group(4) or "").strip()))
    return insns


def x28_accesses(insns):
    """按代码顺序返回 (助记符, 偏移) —— 只认基址是 x28 的访存。"""
    out = []
    for _addr, mn, ops in insns:
        # `objdump` 把助记符和操作数分成两列，拼回去再匹配（自测喂的是同一种形状）
        m = X28_RE.match(mn + " " + ops)
        if m:
            off = int(m.group(3)) if m.group(3) is not None else 0
            out.append((m.group(1), off))
    return out


def check_x28(insns, frame, want_slots):
    """L1：偏移必须逐个等于 `F-8*(i+1)`（F=align16(frame)），且顺序 s0→sN。

    **顺序**也要：写按定义顺序（s0,s1,…），读按使用顺序（本例同为 s0,s1,…）。
    槽序反过来（或基准从 x28 往上加）都会让这里的列表不相等 —— 而"和"
    这种判据看不出顺序，所以必须逐条比。
    """
    f = align16(frame)
    want = [f - 8 * (k + 1) for k in range(want_slots)]
    acc = x28_accesses(insns)
    str_offs = [off for mn, off in acc if mn in ("str", "stur")]
    ldr_offs = [off for mn, off in acc if mn in ("ldr", "ldur")]
    if not str_offs:
        return False, "反汇编里没有 str [x28, ...]（帧槽写没发射/被优化掉）"
    if not ldr_offs:
        return False, ("反汇编里没有 ldr [x28, ...]（帧槽**读**没发射）"
                       " —— 这正是块 1 零覆盖的那条路径")
    if str_offs != want:
        return False, f"str 偏移 {str_offs} ≠ 期望 {want}（F={f}）"
    if ldr_offs != want:
        return False, f"ldr 偏移 {ldr_offs} ≠ 期望 {want}（F={f}）"
    return True, f"str {str_offs} / ldr {ldr_offs}（F={f}，逐个等于 F-8*(i+1)）"


def parse_objdump_words(text):
    """objdump 行 → (地址, 指令字, 助记符, 操作数)；扰动负控要写回指令字。"""
    out = []
    for line in text.splitlines():
        m = OBJ_RE.match(line)
        if not m:
            continue
        out.append((int(m.group(1), 16), int(m.group(2), 16),
                    m.group(3), (m.group(4) or "").strip()))
    return out


def probe_disasm(elf, objdump):
    """整文件反汇编（本容器**没有节表**，`-d` 一条都解不出来）。

    两个细节（与 `a64_hello_test.py:260` 同口径，抄过来免得再踩）：
      · 必须 `-D` + `-b binary`：A64 产物是单 PT_LOAD、无 `.text` 节，
        `objdump -d` 解出 **0 条** —— 那样"反汇编里没有 x28"会假红/假绿；
      · `--adjust-vma=0x400000`（不是 0x400078）: 喂的是整个文件，
        p_offset=0 / p_vaddr=0x400000，所以"地址 = 0x400000 + 文件偏移"。
    """
    r = run([objdump, "-D", "-b", "binary", "-m", "aarch64",
             f"--adjust-vma={ELF_BASE:#x}", elf])
    if r.returncode != 0 or not (r.stdout or "").strip():
        return None, f"objdump rc={r.returncode}：{(r.stderr or '').strip()[:120]}"
    words = parse_objdump_words(r.stdout or "")
    if len(words) < 8:
        return None, f"objdump 只解出 {len(words)} 条指令"
    return words, f"{len(words)} 条指令"


def probe_offset_error_runtime(elf, words, want_out):
    """**运行期负控**：把第一条 `ldr [x28,#off]` 的偏移 +8 字节（只改这一条）。

    这模拟的正是"offset 算错"最典型的一种：读到了**相邻的另一个槽**。
    判据是 stdout 必须**变了** —— 如果没变，说明这套夹具对读错槽不敏感，
    那它证明不了任何事（R4：门禁必须能红）。

    为什么不是改源码再冷编：那要 ~7 分钟且要维护一份"故意错"的分支；
    改指令字是同一件事的更小闭环（而且 `a64_emu.py` 是独立解码器，
    它执行的是**字节**，不是我们的语义）。
    """
    target = None
    for addr, word, mn, ops in words:
        m = X28_RE.match(mn + " " + ops)
        if m and m.group(1) == "ldr" and m.group(3) is not None:
            target = (addr, word, int(m.group(3)))
            break
    if target is None:
        return False, "找不到可扰动的 `ldr [x28,#off]`"
    addr, word, off = target
    imm = (word >> 10) & 0xFFF
    new_word = (word & ~(0xFFF << 10)) | ((imm + 1) & 0xFFF)
    foff = addr - ELF_BASE
    raw = bytearray(open(elf, "rb").read())
    if foff < 0 or foff + 4 > len(raw):
        return False, f"指令地址 {addr:#x} 不在文件内"
    struct.pack_into("<I", raw, foff, new_word)
    bad = os.path.join(BUILD, os.path.basename(elf) + ".bad_off")
    with open(bad, "wb") as f:
        f.write(raw)
    os.chmod(bad, 0o755)
    r = subprocess.run([sys.executable, EMU, bad], capture_output=True,
                       text=True, timeout=300, cwd=ROOT,
                       env=dict(os.environ, QLM_A64_BIAS=hex(EMU_BIASES[1])))
    got = (r.stdout or "").encode()
    if got == want_out:
        return False, (f"把 ldr 偏移 {off}→{off + 8} 后 stdout 仍然相同"
                       " —— 夹具对「读错槽」不敏感，判据无效")
    return True, f"ldr 偏移 {off}→{off + 8} 后 stdout 变成 {got!r}（读到相邻槽）"


# ---------------------------------------------------------------------------
# L3/L5 执行
# ---------------------------------------------------------------------------
def check_stdout(got, want, rc, want_rc=0):
    if got != want:
        return False, f"stdout={got!r}（期望 {want!r}）"
    if rc != want_rc:
        return False, f"rc={rc}（期望 {want_rc}）"
    return True, f"stdout={got!r}、rc={rc}"


def probe_qemu(qemu, elf, want, want_rc=0):
    r = run([qemu, elf])
    return check_stdout((r.stdout or "").encode(), want, r.returncode, want_rc)


def probe_emu(elf, want):
    outs = []
    for bias in EMU_BIASES:
        r = subprocess.run([sys.executable, EMU, elf], capture_output=True,
                           text=True, timeout=300, cwd=ROOT,
                           env=dict(os.environ, QLM_A64_BIAS=hex(bias)))
        ok, detail = check_stdout((r.stdout or "").encode(), want, r.returncode)
        if not ok:
            return False, f"bias={bias:#x}：{detail} {(r.stderr or '')[:160]}"
        outs.append(hex(bias))
    return True, f"模拟器 3/3 bias 一致（{', '.join(outs)}）"


# ---------------------------------------------------------------------------
# --self-test：判据必须能红（R4 纪律）
# ---------------------------------------------------------------------------
GOOD_IRD = """=== fn main  ir=33  vregs=25  frame=40B ===
 22  CALL  dst=18(r8)  a=0  b=0  imm=1
 23  MOV  dst=16(s0)  a=18  b=0  imm=0
 28  ADD  dst=19(r8)  a=20  b=16  imm=0
 29  PRINT  dst=0(  -  )  a=19  b=0  imm=0
"""

# 只写不读：唯一改动是把第 28 条的 b=16 改成 b=20
ONLY_WRITE_IRD = GOOD_IRD.replace("a=20  b=16", "a=20  b=20")
# frame 少了 8（没把那个溢出算进去）
BAD_FRAME_IRD = GOOD_IRD.replace("frame=40B", "frame=32B")

GOOD_OBJ = """
0000000000400220 <main>:
    4002b0:\t910003fc \tadd\tx28, sp, #0x0
    4002c0:\tf9000fd0 \tstr\tx16, [x28, #24]
    4002c4:\tf9400fd0 \tldr\tx16, [x28, #24]
"""
# 偏移差 8（把 F-8*(i+1) 算成 F-8*i 之类）
BAD_OFF_OBJ = GOOD_OBJ.replace("#24]", "#16]")
# 丢了 ldr（块 1 的真实形态：只有 str）
NO_LDR_OBJ = "\n".join(l for l in GOOD_OBJ.splitlines() if "\tldr\t" not in l)
# 基址写成 x29（不是帧基址）——不能被当成 x28 槽访存
WRONG_BASE_OBJ = GOOD_OBJ.replace("[x28, #24]", "[x29, #24]")


def probe_self_test():
    led = Ledger()
    parsed = parse_irdump(GOOD_IRD)
    ok, _ = check_ir(parsed, 40, 1)
    led.record("N1 irdump 判据：写+读都在必须绿", ok)
    ok, _ = check_ir(parse_irdump(ONLY_WRITE_IRD), 40, 1)
    led.record("N2 irdump 判据：只有写、没有读必须红", not ok)
    ok, _ = check_ir(parse_irdump(BAD_FRAME_IRD), 40, 1)
    led.record("N3 irdump 判据：frame 不对必须红", not ok)
    ok, _ = check_ir(parsed, 40, 2)
    led.record("N4 irdump 判据：槽数不对必须红", not ok)

    # GOOD_OBJ 的 frame=32（F=32）→ s0 的偏移 = 32-8 = 24
    ok, _ = check_x28(parse_objdump(GOOD_OBJ), 32, 1)
    led.record("N5 objdump 判据：str/ldr #24 必须绿", ok)
    ok, _ = check_x28(parse_objdump(BAD_OFF_OBJ), 32, 1)
    led.record("N6 objdump 判据：偏移差 8 必须红", not ok)
    ok, _ = check_x28(parse_objdump(NO_LDR_OBJ), 32, 1)
    led.record("N7 objdump 判据：缺 ldr 必须红", not ok)
    ok, _ = check_x28(parse_objdump(WRONG_BASE_OBJ), 32, 1)
    led.record("N8 objdump 判据：基址是 x29 不算 x28 槽访存（必须红）", not ok)
    ok, _ = check_x28(parse_objdump(GOOD_OBJ), 32, 2)
    led.record("N9 objdump 判据：槽数对不上必须红", not ok)

    # 多槽：FIX8 的口径（F=64，s0=56/s1=48/s2=40）
    multi = """
    400300:\tf9001ff0 \tstr\tx16, [x28, #56]
    400304:\tf9001bf0 \tstr\tx16, [x28, #48]
    400308:\tf90017f0 \tstr\tx16, [x28, #40]
    40030c:\tf9401ff0 \tldr\tx0, [x28, #56]
    400310:\tf9401bf0 \tldr\tx0, [x28, #48]
    400314:\tf94017f0 \tldr\tx0, [x28, #40]
"""
    ok, _ = check_x28(parse_objdump(multi), 56, 3)
    led.record("N10 objdump 多槽：56/48/40 顺序必须绿", ok)
    swapped = multi.replace("#56]", "#TMP]").replace("#40]", "#56]") \
                   .replace("#TMP]", "#40]")
    ok, _ = check_x28(parse_objdump(swapped), 56, 3)
    led.record("N11 objdump 多槽：槽序反了必须红（和判据看不出的那类错）", not ok)
    return led


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def build_fixture(exe, name, src, want_header=True):
    os.makedirs(BUILD, exist_ok=True)
    sp = os.path.join(BUILD, name + ".qma")
    ep = os.path.join(BUILD, name + ".elf")
    with open(sp, "w", encoding="utf-8") as f:
        f.write(src)
    if os.path.exists(ep):
        os.remove(ep)
    r = run(tool_cmd(exe) + ["build", os.path.relpath(sp, ROOT),
                             "--target", "arm64",
                             "-o", os.path.relpath(ep, ROOT), "-j", "1"])
    if r.returncode != 0 or not os.path.exists(ep):
        return None, ("rc=%d：%s" % (r.returncode,
                      ((r.stdout or "") + (r.stderr or "")).strip()[-200:]))
    os.chmod(ep, 0o755)
    data = open(ep, "rb").read()
    if want_header:
        if data[:4] != b"\x7fELF" or len(data) < 0x78:
            return None, "产物不是 ELF64"
        e_type, e_machine = struct.unpack_from("<HH", data, 0x10)
        e_entry = struct.unpack_from("<Q", data, 0x18)[0]
        if (e_type, e_machine, e_entry) != (ET_DYN, EM_AARCH64, ELF_ENTRY):
            return None, (f"容器不对：e_type={e_type} e_machine={e_machine} "
                          f"e_entry={e_entry:#x}")
    return ep, data


def run_checks(exe, name):
    led = Ledger()
    print(f"== 帧槽门禁：{name} ==")
    qemu = None if args.no_qemu else shutil.which("qemu-aarch64")
    objdump = shutil.which("aarch64-linux-gnu-objdump")

    for tag, src, want_out, want_frame, want_slots in (
            ("six", SIX_SRC, SIX_OUT, SIX_FRAME, SIX_SLOTS),
            ("eight", EIGHT_SRC, EIGHT_OUT, EIGHT_FRAME, EIGHT_SLOTS)):
        elf, data = build_fixture(exe, tag, src)
        if elf is None:
            led.record(f"{tag}: build", False, data)
            continue
        # ---- L2' irdump ----
        sp = os.path.join(BUILD, tag + ".qma")
        parsed, why = probe_irdump(exe, os.path.relpath(sp, ROOT))
        if parsed is None:
            led.record(f"{tag}: irdump", False, why)
        else:
            ok, detail = check_ir(parsed, want_frame, want_slots)
            led.record(f"{tag}: L2' irdump 有溢出写、也有读回", ok, detail)
        # ---- L1 objdump ----
        if not objdump:
            led.skip_(f"{tag}: L1 objdump", "本机没有 aarch64-linux-gnu-objdump")
        else:
            words, why = probe_disasm(elf, objdump)
            if words is None:
                led.record(f"{tag}: L1 objdump", False, why)
            else:
                ins = [(a, mn, ops) for a, _w, mn, ops in words]
                ok, detail = check_x28(ins, want_frame, want_slots)
                led.record(f"{tag}: L1 objdump x28 槽访存偏移逐个对", ok, detail)
                # R4 运行期负控：扰动一条 ldr 的偏移，输出必须变（每轮都要跑，
                # 否则"夹具对读错槽敏感"这件事本身没人证明）。
                ok, detail = probe_offset_error_runtime(elf, words, want_out)
                led.record(f"{tag}: N 偏移扰动的运行期负控（必须读错值）",
                           ok, detail)
        # ---- L5 模拟器 ----
        ok, detail = probe_emu(elf, want_out)
        led.record(f"{tag}: L5 a64_emu stdout（3 个 bias）", ok, detail)
        # ---- L3 qemu ----
        if not qemu:
            led.skip_(f"{tag}: L3 qemu", "--no-qemu 或本机没有 qemu-aarch64")
        else:
            ok, detail = probe_qemu(qemu, elf, want_out)
            led.record(f"{tag}: L3 qemu-aarch64 stdout/rc", ok, detail)

    # ---- 运行库 print_i64 的边角值（本版新写的例程）----
    elf, data = build_fixture(exe, "pint", PINT_SRC)
    if elf is None:
        led.record("pint: build", False, data)
    else:
        ok, detail = probe_emu(elf, PINT_OUT)
        led.record("pint: L5 a64_emu print_i64 边角值（0/负数/INT64_MAX）",
                   ok, detail)
        if not qemu:
            led.skip_("pint: L3 qemu", "--no-qemu 或本机没有 qemu-aarch64")
        else:
            ok, detail = probe_qemu(qemu, elf, PINT_OUT)
            led.record("pint: L3 qemu print_i64 边角值", ok, detail)
    return led


def main():
    global args
    ap = argparse.ArgumentParser()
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
    led = run_checks(exe, os.path.basename(exe))
    print(f"PASS={led.ok} FAIL={led.bad} SKIP={led.skip}")
    if led.bad:
        print("  FAIL 项：" + " / ".join(led.fail_names))
    return 0 if led.bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
