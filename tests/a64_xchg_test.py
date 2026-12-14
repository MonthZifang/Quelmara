#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""a64_xchg_test.py —— A64 块 8-b 的主判据（RT_MEMXCHG = 26，qemu 对拍）

## 判据

夹具 `tests/a64_xchg.qma` 用 `args()` 第一项选**阶段**（`assert` 失败是
fail-fast，会把进程带走，所以正向语义与负向必须分进程跑）：

| 阶段 | 内容 | 期望 |
|---|---|---|
| （无参） | 返回值 / 内存结果、旧值为 0、负值、同值交换、MAX<->MIN、双地址互换、连续 100 次交换 | rc=0，stdout 精确等于 `LEGAL_OUT` |
| `fail` | 先证明返回旧值 + 内存已写，随后 assert 故意失败 | rc=1，stdout=`FAIL_OUT`，stderr 逐字节同 x86 |

对每个阶段都用**同一个 qlmc** 编两份：

    --target elf     x86-64 ELF，本机直接跑
    --target arm64   AArch64 ELF，qemu-aarch64 跑

要求 **stdout + stderr + 退出码三者逐字节相同**；除"两侧相等"外还断言
**精确期望值**（防止两边一致地错 —— 例如交换返回的是新值而不是旧值）。

## 额外判据（`--gates`，默认开）

1. **按需发射**：不用 `mem_xchg` 的程序 A64 产物里一条精确编码的 `LDAXR`
   都没有；只 `mem_alloc` 的程序（`__alloc` 自旋锁）有 N 条，则 xchg 夹具
   必须正好 N+1 条（`STLXR` 同理）。
2. **指令级结构**：A64 产物里存在 5 字序列
   `LDAXR x2,[x0]` / `STLXR w3,x1,[x0]` / `CBNZ w3, -8` / `MOV x0,x2` /
   `RET` —— `CBNZ` 的 imm19 = -2 就是"失败回循环头重读"的回边。
3. **调用点不在 main 也要发射**：`_a64_rt_used` 扫**全部用户函数**的 fix 表，
   helper 里的 `mem_xchg` 必须同样编出并跑出与 x86 相同的值。
4. **编译期点名不回退**：`spawn`（线程面，A64 未接线）仍 rc=2 + 点名文案。
5. **非法实参**：`mem_xchg(p)`（少一个实参）在两目标上都是 rc=2、stderr
   逐字节相同、都不产出产物（lowering 层的拒绝没有被本块的放行绕过）。
6. **正向棘轮**（`--baseline`）：块 8-b 之前的编译器对同一夹具
   `--target arm64` 必须是 rc=2 + `尚未实现运行库例程 RT_26` 且无产物。
7. **A64 容器**：`e_machine=183`、可执行入口；否则 qemu 可能静默 rc=1
   （见 `a64_hello_test.py` 的已知陷阱）。

## 用法

    python3 tests/a64_xchg_test.py --qlmc /tmp/a8x/qlmc_new
    python3 tests/a64_xchg_test.py --qlmc build/qlmc.exe    # PE 走 wine
    python3 tests/a64_xchg_test.py --qlmc ... --baseline /tmp/a8x/qlmc_base

退出码：0 = 全 PASS（允许显式 SKIP）/ 1 = 有 FAIL / 2 = 环境错误。
"""
import argparse
import os
import shutil
import struct
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILD = os.path.join(ROOT, "build", "a64_xchg")
SRC = "tests/a64_xchg.qma"

EM_AARCH64 = 183

# 正向阶段的**精确** stdout（21 行）。
LEGAL_OUT = (
    b"10\n"                              # 返回旧值 10
    b"99\n"                              # 内存写入 99
    b"99\n"                              # 新值为 0：返回旧值 99
    b"0\n"                               # 内存变 0
    b"0\n"                               # 旧值为 0：返回 0
    b"7\n"                               # 内存变 7
    b"-7\n"                              # 负旧值
    b"-123\n"                            # 负新值
    b"42\n"                              # 新旧相同：返回 42
    b"42\n"                              # 内存仍 42
    b"9223372036854775807\n"             # MAX <-> MIN：返回 MAX
    b"-9223372036854775808\n"            # 内存 MIN
    b"-9223372036854775808\n"            # 返回 MIN
    b"9223372036854775807\n"             # 内存 MAX
    b"1234\n"                            # 双地址互换：p 的旧值
    b"5678\n"                            # q 的旧值
    b"5678\n"                            # p 变为 q 的值
    b"1234\n"                            # q 变为 p 的旧值
    b"4950\n"                            # 连续 100 次交换的旧值之和
    b"100\n"                             # 最终内存
    b"ok\n"
)

FAIL_OUT = b"11\n22\n"
FAIL_ERR = b"assert failed: mem_xchg fail-fast probe\n"

PHASES = [
    ("legal", [], LEGAL_OUT, b"", 0),
    ("fail", ["fail"], FAIL_OUT, FAIL_ERR, 1),
]

# 判据 1/2 的对照程序：不碰原子原语 / 只 mem_alloc（量 __alloc 自旋锁）。
PLAIN_SRC = """fn main() {
    let n = 6 * 7
    print("plain")
    print(n)
}
"""
PLAIN_OUT = b"plain\n42\n"

ALLOC_SRC = """fn main() {
    let p = mem_alloc(16)
    mem_store64(p, 0, 1)
    print(mem_load64(p, 0))
}
"""
ALLOC_OUT = b"1\n"

# 判据 3：调用点在用户函数（不是 main）里，按需发射的扫描不能只扫 main。
HELPER_SRC = """fn swap(p: int, v: int) -> int {
    return mem_xchg(p, v)
}
fn bump(p: int, n: int) -> int {
    let mut i = 0
    let mut s = 0
    while i < n {
        s = s + swap(p, i + 1)
        i = i + 1
    }
    return s
}
fn main() {
    let p = mem_alloc(16)
    mem_store64(p, 0, 5)
    print(bump(p, 10))
    print(mem_load64(p, 0))
    print(swap(p, 99))
    print(mem_load64(p, 0))
}
"""
HELPER_OUT = b"50\n10\n10\n99\n"

# 判据 4：仍未接线的线程面（spawn）必须编译期点名。
SPAWN_SRC = """fn worker() -> int { return 42 }
fn main() {
    let h = spawn worker()
    print(join(h))
}
"""

# 判据 5：少一个实参的非法调用（两目标同一条诊断）。
BADARITY_SRC = """fn main() {
    let p = mem_alloc(8)
    print(mem_xchg(p))
}
"""
BADARITY_ERR = "qlmc: 内建 mem_xchg 需要 2 个实参，给了 1 个"

# 判据 2：`mem_xchg` 例程的 5 条指令（精确机器码，见 qlmc.qma 块 8-b）。
XCHG_WORDS = [
    0xC85FFC02,   # ldaxr x2, [x0]
    0xC803FC01,   # stlxr w3, x1, [x0]
    0xB5FFFFC3,   # cbnz  w3, .try（imm19 = -2 → 回 ldaxr）
    0xAA0203E0,   # mov   x0, x2
    0xD65F03C0,   # ret
]


def _is_elf(path):
    try:
        with open(path, "rb") as f:
            return f.read(4) == b"\x7fELF"
    except OSError:
        return False


def tool_cmd(path):
    """可执行文件 → argv 前缀：.py → python、ELF → 直接跑、其余 → wine。"""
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
        return subprocess.run(cmd, cwd=ROOT, capture_output=True, timeout=timeout,
                              env=env)
    except subprocess.TimeoutExpired:
        class _R:
            returncode = -9
            stdout = b""
            stderr = b"TIMEOUT"
        return _R()


def check_a64_elf(data):
    """容器层：AArch64 ELF64、e_machine=183、可执行入口。"""
    if len(data) < 0x40:
        return False, f"产物只有 {len(data)} 字节"
    if data[:4] != b"\x7fELF" or data[4] != 2 or data[5] != 1:
        return False, "不是 ELFCLASS64/ELFDATA2LSB"
    e_type, e_machine = struct.unpack_from("<HH", data, 0x10)
    if e_machine != EM_AARCH64:
        return False, f"e_machine={e_machine}（期望 {EM_AARCH64}）"
    e_entry = struct.unpack_from("<Q", data, 0x18)[0]
    if e_entry == 0:
        return False, "e_entry=0"
    return True, f"e_type={e_type} e_machine={e_machine} e_entry={e_entry:#x}"


def count_words(elf, mask, want):
    """数 4 字节对齐窗口里满足 `(w & mask) == want` 的指令。

    A64 产物里夹着**永不执行的 x86 例程死字节**，所以只按精确机器码数
    4 字节对齐的窗口；不按 ELF 段解析（当前产物是单 PT_LOAD、p_offset=0）。
    """
    n = 0
    for off in range(0, len(elf) - 4, 4):
        w = struct.unpack_from("<I", elf, off)[0]
        if (w & mask) == want:
            n += 1
    return n


def count_ldaxr(elf):
    return count_words(elf, 0xFFFFFC00, 0xC85FFC00)


def count_stlxr(elf):
    return count_words(elf, 0xFFE0FC00, 0xC800FC00)


def find_word_seq(elf, words):
    """在 4 字节对齐窗口里找精确指令序列，返回首个偏移或 -1。"""
    raw = b"".join(struct.pack("<I", w) for w in words)
    for off in range(0, len(elf) - len(raw) + 1, 4):
        if elf[off:off + len(raw)] == raw:
            return off
    return -1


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


def build_one(qcmd, src, target, out):
    for stale in (out,):
        try:
            os.unlink(stale)
        except OSError:
            pass
    cmd = qcmd + ["build", src, "--target", target, "-o", out]
    return run(cmd), cmd


def write_src(name, text):
    path = os.path.join(BUILD, name)
    with open(path, "w") as f:
        f.write(text)
    return path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--qlmc", default=os.path.join(ROOT, "build", "qlmc.exe"),
                    help="qlmc 可执行文件（PE 走 wine，ELF 直接跑）")
    ap.add_argument("--qemu", default="qemu-aarch64")
    ap.add_argument("--baseline", default=None,
                    help="块 8-b 之前的 qlmc（可选，用来跑正向棘轮）")
    ap.add_argument("--no-qemu", action="store_true",
                    help="只到编译/容器层（CI 没有 qemu 时用）")
    ap.add_argument("--no-gates", action="store_true", help="跳过额外判据")
    ap.add_argument("--keep", action="store_true", help="保留 build/a64_xchg 产物")
    args = ap.parse_args()

    qlmc = os.path.abspath(args.qlmc)
    if not os.path.isfile(qlmc):
        print(f"[setup] 找不到 qlmc：{qlmc}", file=sys.stderr)
        return 2
    qemu = shutil.which(args.qemu)
    if qemu is None and not args.no_qemu:
        print(f"[setup] 找不到 {args.qemu}（可用 --no-qemu 只跑编译层）",
              file=sys.stderr)
        return 2
    qcmd = tool_cmd(qlmc)
    print(f"[setup] qlmc = {' '.join(qcmd)}")
    print(f"[setup] qemu = {qemu}")

    os.makedirs(BUILD, exist_ok=True)
    led = Ledger()

    src = os.path.join(ROOT, SRC)
    if not os.path.isfile(src):
        print(f"[setup] 夹具不存在：{SRC}", file=sys.stderr)
        return 2
    elf_out = os.path.join(BUILD, "xchg.x86_64.elf")
    a64_out = os.path.join(BUILD, "xchg.aarch64.elf")
    r1, c1 = build_one(qcmd, src, "elf", elf_out)
    r2, c2 = build_one(qcmd, src, "arm64", a64_out)
    print("== 编译夹具（同一个 qlmc 编两份） ==")
    print("  $ " + " ".join(c1))
    print("  $ " + " ".join(c2))
    if r1.returncode != 0:
        led.record("夹具: x86-64 编译", False,
                   f"rc={r1.returncode} {r1.stderr[-200:]!r}")
        print("-" * 52)
        print(f"PASS={led.ok} FAIL={led.bad} SKIP={led.skip}")
        return 1
    if r2.returncode != 0:
        led.record("夹具: arm64 编译", False,
                   f"rc={r2.returncode} {r2.stderr[-240:]!r}")
        print("-" * 52)
        print(f"PASS={led.ok} FAIL={led.bad} SKIP={led.skip}")
        return 1
    # 块 8-b 之前这里一定是 rc=2（RT_26 编译期点名）；rc=0 就是棘轮正向面。
    led.record("夹具: arm64 编译（RT_MEMXCHG 已放行）", True, "rc=0")

    data = open(a64_out, "rb").read()
    okc, detail = check_a64_elf(data)
    led.record("夹具: A64 容器", okc, detail)
    try:
        os.chmod(elf_out, 0o755)
        os.chmod(a64_out, 0o755)
    except OSError as ex:
        led.record("夹具: chmod +x", False, str(ex))
        return 1

    if args.no_qemu:
        for tag, _argv, _out, _err, _rc in PHASES:
            led.skip_(f"{tag}: 三通道对拍", "--no-qemu")
    else:
        for tag, argv, want_out, want_err, want_rc in PHASES:
            print(f"== {tag} ==")
            pe = run(tool_cmd(elf_out) + argv)
            pq = run([qemu, a64_out] + argv)
            same_out = pe.stdout == pq.stdout
            same_err = pe.stderr == pq.stderr
            same_rc = pe.returncode == pq.returncode
            detail = (f"x86 rc={pe.returncode} {len(pe.stdout)}B / "
                      f"qemu rc={pq.returncode} {len(pq.stdout)}B")
            led.record(f"{tag}: stdout 逐字节", same_out, detail
                       + ("" if same_out else
                          f"\n       x86={pe.stdout!r}\n       a64={pq.stdout!r}"))
            led.record(f"{tag}: stderr 逐字节", same_err,
                       f"x86 {len(pe.stderr)}B / qemu {len(pq.stderr)}B"
                       + ("" if same_err else
                          f"\n       x86={pe.stderr!r}\n       a64={pq.stderr!r}"))
            led.record(f"{tag}: 退出码一致", same_rc, detail)
            # 两侧相等之外还要**各自正确**：防止两边一致地错。
            led.record(f"{tag}: stdout 精确值", pe.stdout == want_out,
                       f"得到 {pe.stdout!r}")
            led.record(f"{tag}: stderr 精确值", pe.stderr == want_err,
                       f"得到 {pe.stderr!r}")
            led.record(f"{tag}: rc 精确值", pe.returncode == want_rc,
                       f"得到 {pe.returncode} 期望 {want_rc}")

    if not args.no_gates:
        # ---- 判据 1：按需发射（plain 无 LDAXR；alloc-only 是基线）----
        print("== 额外判据：按需发射（用多少发多少） ==")
        plain = write_src("plain.qma", PLAIN_SRC)
        pa = os.path.join(BUILD, "plain.aarch64.elf")
        px = os.path.join(BUILD, "plain.x86_64.elf")
        pr1, _ = build_one(qcmd, plain, "elf", px)
        pr2, pc2 = build_one(qcmd, plain, "arm64", pa)
        print("  $ " + " ".join(pc2))
        pgate = pr1.returncode == 0 and pr2.returncode == 0
        led.record("plain: 两目标编译", pgate,
                   f"rc x86={pr1.returncode} arm64={pr2.returncode}")
        if pgate:
            pdata = open(pa, "rb").read()
            n_plain = count_ldaxr(pdata)
            n_xchg = count_ldaxr(data)
            led.record("plain: A64 产物无 LDAXR（按需发射）", n_plain == 0,
                       f"LDAXR={n_plain}；xchg 夹具 LDAXR={n_xchg}")
            if not args.no_qemu:
                try:
                    os.chmod(px, 0o755)
                    os.chmod(pa, 0o755)
                except OSError:
                    pass
                ppe = run(tool_cmd(px))
                ppq = run([qemu, pa])
                led.record("plain: stdout 逐字节", ppe.stdout == ppq.stdout,
                           f"x86={ppe.stdout!r} a64={ppq.stdout!r}")
                led.record("plain: stdout 精确值", ppe.stdout == PLAIN_OUT,
                           f"得到 {ppe.stdout!r} 期望 {PLAIN_OUT!r}")

        alloc = write_src("alloc.qma", ALLOC_SRC)
        aa = os.path.join(BUILD, "alloc.aarch64.elf")
        ax = os.path.join(BUILD, "alloc.x86_64.elf")
        ar1, _ = build_one(qcmd, alloc, "elf", ax)
        ar2, ac2 = build_one(qcmd, alloc, "arm64", aa)
        print("  $ " + " ".join(ac2))
        agate = ar1.returncode == 0 and ar2.returncode == 0
        led.record("alloc-only: 两目标编译", agate,
                   f"rc x86={ar1.returncode} arm64={ar2.returncode}")
        if agate:
            adata = open(aa, "rb").read()
            n_alloc_l = count_ldaxr(adata)
            n_alloc_s = count_stlxr(adata)
            led.record("按需: xchg 夹具 LDAXR = alloc-only + 1",
                       count_ldaxr(data) == n_alloc_l + 1,
                       f"xchg={count_ldaxr(data)} alloc={n_alloc_l}")
            led.record("按需: xchg 夹具 STLXR = alloc-only + 1",
                       count_stlxr(data) == n_alloc_s + 1,
                       f"xchg={count_stlxr(data)} alloc={n_alloc_s}")
            if not args.no_qemu:
                try:
                    os.chmod(ax, 0o755)
                    os.chmod(aa, 0o755)
                except OSError:
                    pass
                ape = run(tool_cmd(ax))
                apq = run([qemu, aa])
                led.record("alloc-only: stdout 逐字节", ape.stdout == apq.stdout,
                           f"x86={ape.stdout!r} a64={apq.stdout!r}")
                led.record("alloc-only: stdout 精确值", ape.stdout == ALLOC_OUT,
                           f"得到 {ape.stdout!r} 期望 {ALLOC_OUT!r}")

        # ---- 判据 2：例程的 LL/SC 回边结构（精确机器码）----
        print("== 额外判据：mem_xchg 例程的 LL/SC 回边 ==")
        off = find_word_seq(data, XCHG_WORDS)
        led.record("结构: LDAXR/STLXR(w3,x1)/CBNZ(-8)/MOV/RET 五字序列",
                   off >= 0,
                   f"偏移 {off:#x}" if off >= 0 else "未找到（例程被改坏）")

        # ---- 判据 3：调用点在用户函数（非 main）也按需发射 ----
        print("== 额外判据：调用点在用户函数（非 main）也按需发射 ==")
        helper = write_src("helper.qma", HELPER_SRC)
        hx = os.path.join(BUILD, "helper.x86_64.elf")
        ha = os.path.join(BUILD, "helper.aarch64.elf")
        hr1, _ = build_one(qcmd, helper, "elf", hx)
        hr2, hc2 = build_one(qcmd, helper, "arm64", ha)
        print("  $ " + " ".join(hc2))
        hgate = hr1.returncode == 0 and hr2.returncode == 0
        led.record("helper: 两目标编译", hgate,
                   f"rc x86={hr1.returncode} arm64={hr2.returncode}")
        if hgate:
            try:
                os.chmod(hx, 0o755)
                os.chmod(ha, 0o755)
            except OSError:
                pass
            if args.no_qemu:
                led.skip_("helper: 运行对拍", "--no-qemu")
            else:
                hp = run(tool_cmd(hx))
                hq = run([qemu, ha])
                led.record("helper: stdout 逐字节", hp.stdout == hq.stdout,
                           f"x86={hp.stdout!r} a64={hq.stdout!r}")
                led.record("helper: stdout 精确值", hp.stdout == HELPER_OUT,
                           f"得到 {hp.stdout!r} 期望 {HELPER_OUT!r}")
                led.record("helper: rc 一致", hp.returncode == hq.returncode,
                           f"x86={hp.returncode} a64={hq.returncode}")

        # ---- 判据 4：未接线的线程面继续编译期点名 ----
        print("== 负控：未接线的 RT（spawn）必须编译期点名 ==")
        spawn = write_src("gate_spawn.qma", SPAWN_SRC)
        sa = os.path.join(BUILD, "gate_spawn.aarch64.elf")
        sr, sc = build_one(qcmd, spawn, "arm64", sa)
        print("  $ " + " ".join(sc))
        stxt = (sr.stdout + sr.stderr).decode("utf-8", "replace")
        sgood = (sr.returncode == 2 and "尚未实现运行库例程 RT_" in stxt
                 and not os.path.exists(sa))
        led.record("负控: spawn(线程面) 在 A64 上编译期拒绝", sgood,
                   f"rc={sr.returncode} 产物存在={os.path.exists(sa)} "
                   f"stderr={stxt.strip().splitlines()[:1]}")

        # ---- 判据 5：非法实参在 lowering 层被拒（两目标同一条诊断）----
        print("== 负控：非法实参（少一个）两目标同一条 rc=2 + 同文 stderr ==")
        bad = write_src("gate_badarity.qma", BADARITY_SRC)
        bx = os.path.join(BUILD, "gate_badarity.x86_64.elf")
        ba = os.path.join(BUILD, "gate_badarity.aarch64.elf")
        br1, _ = build_one(qcmd, bad, "elf", bx)
        br2, bc2 = build_one(qcmd, bad, "arm64", ba)
        print("  $ " + " ".join(bc2))
        bdetail = f"rc x86={br1.returncode} arm64={br2.returncode}"
        led.record("非法实参: 两目标 rc=2",
                   br1.returncode == 2 and br2.returncode == 2, bdetail)
        led.record("非法实参: 两目标 stderr 逐字节",
                   br1.stderr == br2.stderr and not os.path.exists(bx)
                   and not os.path.exists(ba), bdetail)
        led.record("非法实参: stderr 含准确文案",
                   BADARITY_ERR.encode() in br2.stderr,
                   f"得到 {br2.stderr!r}")

        # ---- 判据 6：正向棘轮（基线编译器必须点名拒绝 RT_26）----
        print("== 正向棘轮：块 8-b 之前的编译器必须拒绝 RT_26 ==")
        if args.baseline is None:
            led.skip_("棘轮: 基线 mem_xchg 编译期拒绝", "未给 --baseline")
        else:
            bqlmc = os.path.abspath(args.baseline)
            if not os.path.isfile(bqlmc):
                led.record("棘轮: 基线存在", False, bqlmc)
            else:
                bcmd = tool_cmd(bqlmc)
                ba64 = os.path.join(BUILD, "baseline.aarch64.elf")
                bres, bcc = build_one(bcmd, src, "arm64", ba64)
                print("  $ " + " ".join(bcc))
                btxt = (bres.stdout + bres.stderr).decode("utf-8", "replace")
                bgood = (bres.returncode == 2
                         and "尚未实现运行库例程 RT_26" in btxt
                         and not os.path.exists(ba64))
                led.record("棘轮: 基线 mem_xchg 编译期拒绝", bgood,
                           f"rc={bres.returncode} 产物存在={os.path.exists(ba64)} "
                           f"stderr={btxt.strip().splitlines()[:1]}")

    if not args.keep and led.bad == 0:
        shutil.rmtree(BUILD, ignore_errors=True)

    print("-" * 52)
    print(f"PASS={led.ok} FAIL={led.bad} SKIP={led.skip}")
    if led.bad:
        print("FAILED: " + ", ".join(led.fail_names))
    return 1 if led.bad else 0


if __name__ == "__main__":
    sys.exit(main())
