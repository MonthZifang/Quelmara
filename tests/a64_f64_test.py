#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""a64_f64_test.py —— A64 块 7（f64）的主判据（qemu 对拍 + 精确 golden）

## 判据

对同一份源码用**同一个 qlmc** 编两份：

    --target elf     x86-64 ELF，本机直接跑
    --target arm64   AArch64 ELF，qemu-aarch64 跑

要求 **stdout 逐字节相同 + stderr 逐字节相同 + 退出码相同**。除此之外
还断言 **精确 golden**（两侧一致地错也要红：例如把 `1.5` 打成 `0`，
`999999999999.0` 打成 `999999999999` 而不是 x86 算法的
`999999999999.000064`）。

覆盖两层：

| 层 | 夹具 | 压到什么 |
|---|---|---|
| 主夹具 | `tests/a64_f64.qma`（64 行） | 五个最小冒烟 + 四则/别名 + 六种比较 + NaN + `to_int` 边界 + 形参/返回值/10 参栈形参 + 结构体 f64 字段 + F64FMT 全套 + 插值串/`.to_str()` |
| 最小夹具 | 运行时生成 5 条单行程序 | 任务验收的**原样**判据：`print(1.5)` / `1.5+2.5` / `1.5<2.5` / `to_int(1.5)` / `-1.5` |

## 额外判据（`--gates`，默认开）

1. **A64 容器**：`e_machine=183`、ELFCLASS64/ELFDATA2LSB、可执行入口
   （否则 qemu 会静默 rc=1，见 `a64_hello_test.py` 的已知陷阱）。
2. **f64 指令真的进了产物**：主夹具的机器码里必须出现 `fdiv d*,d*,d*`
   （`0x1E601800` 族）—— 防止"输出对但算术被折叠成常量"的假绿。
3. **编译期缺口保持**（不是回归）：不可折叠的 f64 字面量（`print(1e300)`）
   在 `--target arm64` 上仍 `rc=2` + 点位诊断 + **无产物**。这是
   ELF/A64 共用的运行时 strtod 缺口（M30 / 07-gaps §4.6b），块 7 按设计
   **不实现** `RT_FPARSE`；x86-64 ELF 侧已由 ELF-strtod 块补齐（本判据
   只锁 A64 侧，不拿两侧做差分）。
4. **棘轮正向面**：块 7 之前 `print(1.5)` 在 arm64 上是 `rc=2`（"opcode 67
   尚未实现"）；现在必须 `rc=0` 产出产物 —— 防止某次改动悄悄退回编译期拒绝。

## 用法

    python3 tests/a64_f64_test.py --qlmc build/qlmc.exe        # PE 走 wine
    python3 tests/a64_f64_test.py --qlmc /tmp/f64w/qlmc5       # ELF 直接跑
    python3 tests/a64_f64_test.py --qlmc ... --qemu qemu-aarch64
    python3 tests/a64_f64_test.py --qlmc ... --no-qemu         # 只编译/容器层
    python3 tests/a64_f64_test.py --qlmc ... --no-gates        # 跳过额外判据
    python3 tests/a64_f64_test.py --qlmc ... --keep            # 保留产物

退出码：0 = 全 PASS（允许显式 SKIP）/ 1 = 有 FAIL / 2 = 环境错误。
"""
import argparse
import os
import shutil
import struct
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILD = os.path.join(ROOT, "build", "a64_f64")
SRC = "tests/a64_f64.qma"

EM_AARCH64 = 183

# `tests/a64_f64.qma` 的**精确** stdout（64 行）。golden 依据：
# x86-64 `--target elf` 实跑（块 7 之前就存在的语义），A64 必须逐字节复刻。
# 其中 `999999999999.000064` 是 x86 `|x|*1e6+0.5` 在双精度下丢精度的
# **算法性怪值** —— 必须原样复刻，不许"修得更好看"。
GOLDEN = (
    b"1.5\n"
    b"4\n"
    b"true\n"
    b"1\n"
    b"-1.5\n"
    b"3.75\n"
    b"0.75\n"
    b"6\n"
    b"0.75\n"
    b"-7.5\n"
    b"-1.5\n"
    b"true\n"
    b"false\n"
    b"true\n"
    b"true\n"
    b"true\n"
    b"true\n"
    b"false\n"
    b"false\n"
    b"true\n"
    b"false\n"
    b"false\n"
    b"false\n"
    b"false\n"
    b"true\n"
    b"true\n"
    b"true\n"
    b"3\n"
    b"-3\n"
    b"0\n"
    b"0\n"
    b"-9223372036854775808\n"
    b"-9223372036854775808\n"
    b"-9223372036854775808\n"
    b"2000000000000000000\n"
    b"-2000000000000000000\n"
    b"true\n"
    b"true\n"
    b"2.5\n"
    b"9\n"
    b"60\n"
    b"1.5\n"
    b"4\n"
    b"0.1\n"
    b"0.333333\n"
    b"0.000001\n"
    b"9e-7\n"
    b"1.000001\n"
    b"1e+12\n"
    b"999999999999.000064\n"
    b"999000000000\n"
    b"1.234568e-7\n"
    b"1e-20\n"
    b"2e+19\n"
    b"0\n"
    b"0\n"
    b"inf\n"
    b"-inf\n"
    b"nan\n"
    b"9.999889e-321\n"
    b"0.5\n"
    b"0.25\n"
    b"f64=1.5\n"
    b"3.75 2.5\n"
    b"1.5\n"
    b"7.5\n"
)

# 任务验收的**原样**最小夹具：(tag, 源码, 期望 stdout)。
MINI = [
    ("mini_print", "fn main() { print(1.5) }\n", b"1.5\n"),
    ("mini_arith", "fn main() { print(1.5 + 2.5) }\n", b"4\n"),
    ("mini_cmp", "fn main() { print(1.5 < 2.5) }\n", b"true\n"),
    ("mini_toint", "fn main() { print(to_int(1.5)) }\n", b"1\n"),
    ("mini_neg", "fn main() { print(-1.5) }\n", b"-1.5\n"),
]

# 不可折叠的 f64 字面量：A64 侧必须**保持**编译期拒绝（M30 缺口，块 7 不碰）。
NEG_BIGLIT = "fn main() {\n    print(1e300)\n}\n"
NEG_BIGLIT_MSG = "AArch64 后端没有运行时 f64 解析"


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


def run(cmd, timeout=600):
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


def has_fdiv_word(data):
    """机器码里有没有 `fdiv d*, d*, d*`（0x1E601800 族）。

    A64 的 f64 除法只有 `OP_FBIN imm=3` 一条路径会发它。主夹具里
    `b / 3.0`、`half(5.0)`、`1.0 / 3.0` 都压到它 —— 找不到就说明
    "算术被编译期折叠成常量"或发射器把 fdiv 漏了。
    """
    for off in range(0, len(data) - 3, 4):
        w = int.from_bytes(data[off:off + 4], "little")
        if (w & 0xFFE0FC00) == 0x1E601800:
            return True
    return False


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
    cmd = qcmd + ["build", src, "--target", target, "-o", out]
    return run(cmd), cmd


def compare_and_assert(led, qcmd, qemu, src, tag, want_out, no_qemu):
    """编一份 elf + 一份 arm64，跑两侧，逐字节/逐回返回码对拍 + 精确 golden。"""
    elf_out = os.path.join(BUILD, tag + ".x86_64.elf")
    a64_out = os.path.join(BUILD, tag + ".aarch64.elf")
    r1, c1 = build_one(qcmd, src, "elf", elf_out)
    r2, c2 = build_one(qcmd, src, "arm64", a64_out)
    print(f"== {tag} ==")
    print("  $ " + " ".join(c1))
    print("  $ " + " ".join(c2))
    if r1.returncode != 0:
        led.record(f"{tag}: x86-64 编译", False,
                   f"rc={r1.returncode} {r1.stderr[-200:]!r}")
        return
    # 棘轮正向面：块 7 之前这里一定是 rc=2（"opcode 67/75 尚未实现"）。
    led.record(f"{tag}: arm64 编译（块 7 已放行）", r2.returncode == 0,
               f"rc={r2.returncode}"
               + ("" if r2.returncode == 0 else f" {r2.stderr[-240:]!r}"))
    if r2.returncode != 0:
        return
    data = open(a64_out, "rb").read()
    okc, detail = check_a64_elf(data)
    led.record(f"{tag}: A64 容器", okc, detail)
    try:
        os.chmod(elf_out, 0o755)
        os.chmod(a64_out, 0o755)
    except OSError as ex:
        led.record(f"{tag}: chmod +x", False, str(ex))
        return

    if no_qemu:
        led.skip_(f"{tag}: 三通道对拍", "--no-qemu")
        return
    pe = run(tool_cmd(elf_out))
    pq = run([qemu, a64_out])
    led.record(f"{tag}: stdout 逐字节", pe.stdout == pq.stdout,
               f"x86 {len(pe.stdout)}B / qemu {len(pq.stdout)}B"
               + ("" if pe.stdout == pq.stdout else
                  f"\n       x86={pe.stdout!r}\n       a64={pq.stdout!r}"))
    led.record(f"{tag}: stderr 逐字节", pe.stderr == pq.stderr,
               f"x86 {len(pe.stderr)}B / qemu {len(pq.stderr)}B"
               + ("" if pe.stderr == pq.stderr else
                  f"\n       x86={pe.stderr!r}\n       a64={pq.stderr!r}"))
    led.record(f"{tag}: 退出码一致", pe.returncode == pq.returncode,
               f"x86={pe.returncode} a64={pq.returncode}")
    # 两侧相等之外还要**各自正确**：防止两边一致地错。
    led.record(f"{tag}: stdout 精确 golden", pe.stdout == want_out,
               f"得到 {pe.stdout!r} 期望 {want_out!r}")
    led.record(f"{tag}: rc 精确值", pe.returncode == 0,
               f"得到 {pe.returncode} 期望 0")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--qlmc", default=os.path.join(ROOT, "build", "qlmc.exe"),
                    help="qlmc 可执行文件（PE 走 wine，ELF 直接跑）")
    ap.add_argument("--qemu", default="qemu-aarch64")
    ap.add_argument("--no-qemu", action="store_true",
                    help="只到编译/容器层（CI 没有 qemu 时用）")
    ap.add_argument("--no-gates", action="store_true", help="跳过额外判据")
    ap.add_argument("--keep", action="store_true", help="保留 build/a64_f64 产物")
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

    # 1) 主夹具（64 行精确 golden + 三通道对拍）
    compare_and_assert(led, qcmd, qemu, src, "main", GOLDEN, args.no_qemu)

    # 2) 任务验收的 5 条最小夹具（原样源码，逐条单独进程）
    for tag, body, want in MINI:
        path = os.path.join(BUILD, tag + ".qma")
        with open(path, "w", encoding="utf-8") as f:
            f.write(body)
        compare_and_assert(led, qcmd, qemu, path, tag, want, args.no_qemu)

    if not args.no_gates:
        print("== 额外判据 ==")
        a64_main = os.path.join(BUILD, "main.aarch64.elf")
        if os.path.isfile(a64_main):
            data = open(a64_main, "rb").read()
            led.record("产物里出现 fdiv（算术真的被发射，不是折叠成常量）",
                       has_fdiv_word(data),
                       "找到 0x1E601800 族 fdiv" if has_fdiv_word(data)
                       else "机器码里没有 fdiv")
        # 缺口保持：不可折叠字面量在 A64 上仍编译期拒绝、无产物。
        neg = os.path.join(BUILD, "neg_biglit.qma")
        with open(neg, "w", encoding="utf-8") as f:
            f.write(NEG_BIGLIT)
        neg_out = os.path.join(BUILD, "neg_biglit.aarch64.elf")
        if os.path.exists(neg_out):
            os.remove(neg_out)
        r, _c = build_one(qcmd, neg, "arm64", neg_out)
        text = ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", "replace")
        led.record("负控：不可折叠 f64 字面量保持编译期拒绝（M30 缺口）",
                   r.returncode == 2 and not os.path.exists(neg_out)
                   and NEG_BIGLIT_MSG in text,
                   f"rc={r.returncode}、产物={'有' if os.path.exists(neg_out) else '无'}、"
                   f"诊断={'命中' if NEG_BIGLIT_MSG in text else text[-160:]!r}")

    if not args.keep and led.bad == 0:
        shutil.rmtree(BUILD, ignore_errors=True)

    print("-" * 52)
    print(f"PASS={led.ok} FAIL={led.bad} SKIP={led.skip}")
    if led.bad:
        print("FAILED: " + ", ".join(led.fail_names))
    return 1 if led.bad else 0


if __name__ == "__main__":
    sys.exit(main())
