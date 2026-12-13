#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""帧槽预算门禁：把 `SLOT_TEMP = 416` 从"冷编才知道"变成秒级断言。

## 为什么有这个东西

`bootstrap/qlmc/qlmc.qma` 里的 `const SLOT_TEMP = 416` 是自举编译器的硬帧
上限：`_st_units()` 只要 `已用 + 本次 > 416` 就打印诊断并 `_die(2)`。
`_lower_builtin` / `_emit_ir` 等函数贴着这条线，历史上多次为了压帧把代码
拆成独立函数（v4.256、v4.323、v5.3 的 CHANGELOG 里写的都是这个理由）。

问题是这条线只在**冷编自举链**时才被踩到：一次 stage-0 冷编约 6 分钟，
失败信息还埋在构建日志里。于是"顺手多加几个局部变量"这种改动，代价是
6 分钟后才红灯。这个脚本把它变成立刻可跑的断言。

## 数据来源

`qlmc irdump <src.qma>` 的**清单模式**（不给函数名）：对每个函数跑
`_lower_fn` / `_opt` / `_alloc`，然后打一行

    fn _lower_builtin  ir=...  vregs=...  frame=3312B

`_frame_bytes()`（qlmc.qma 约 18020 行）的公式是 `units * 8 + 32`，+32 是
Win64 的 32 字节影子空间。所以 `SLOT_TEMP` 真正卡的槽数是

    slots = (frame_bytes - 32) // 8

门禁对 `--functions` 点名的每个函数报 `slots / 剩余（416-slots）/ 状态`：
`--warn`（默认 410）及以上 WARN；`--fail`（默认 416）**严格超过**才 FAIL
（416 本身合法：`_st_units()` 也是 `>416` 才 `_die(2)`）。416 会因
`--warn` 报 WARN —— 零余量必须可见，但不误伤仍能自举的源码。详见
"抓不住什么"里对 `_st_units` 与临时槽池的区分。

## 判据

1. 每个 `fn ...` 行必须能被

       ^fn\\s+(\\S+)\\s+ir=(\\d+)\\s+vregs=(\\d+)\\s+frame=(\\d+)B\\s*$

   解析（容忍任意多空格）。解析不了的行、`frame < 32`、`(frame-32) % 8 != 0`
   都算**坏行** → FAIL：这些情况下槽数根本算不出来，不能静默跳过。
2. `frame > 4096` 独立 FAIL：`_frame_bytes()` 自己有 4 KB 硬 guard
   （没有栈探测，超了会跨 guard page）。正常 irdump 不会打出这种行，
   这条防的是"离线保存的清单来自别的版本 / 格式漂移"。
3. 点名函数**必须存在**：缺失就是 FAIL。否则函数改名后门禁会安静地
   什么都不查（比红更糟）。
4. 点名函数按 `--warn` / `--fail` 判状态：`slots > --fail` 才 FAIL，
   `>= --warn` 报 WARN；只要有一个 FAIL 就 exit 1。WARN 只提示，exit 0
   （默认 `--fail 416` 是**合法上限**，与 `_st_units()` 的 `>416` 一致）。
5. 若源码可读，做锚点自检：`const SLOT_TEMP = N` 必须仍是 416，否则本
   门禁写死的口径已经过期 → FAIL（先改本脚本再谈阈值）。找不到定义只
   警告（源码可能重排），因为真正的数据仍然来自 irdump。

## 抓不住什么

* `--slot-limit` / `Quelmara.toml [build] slot_limit` 临时放宽后的构建：
  门禁固定按编译期默认 416 判，CI 不传这个开关。
* `slots = (frame-32)//8` 是 `_frame_bytes()` 的**最深帧槽号**（变量区 +
  临时槽池）；`_st_units()` 只数变量/聚合（`C_ST`）。所以 416 时不一定已
  被 `_st_units` 拒绝（它只在 >416 时 `_die(2)`），但余量已经是 0 —— 本门
  禁在 `--warn`（默认 410）报 WARN，让"贴着上限"在 CI 里持续可见；只有
  **严格超过** 416（编译器真的编不过）才 FAIL。想更早拦（把 416 也判红）
  传 `--fail 416` 并把 `--warn` 调低即可 —— 默认不这么做，是因为基线
  `_emit_ir` 正好是 416，判红会让门禁自己永久红。
* `_emit_fn` 的序言/尾声（保存 callee-saved）不占 `C_ST` 槽，irdump 的
  frame 也不含它；本门禁核对的是 `_frame_bytes` 的口径，不是反汇编帧。
  反汇编那边看 `tools/dev/frame_scan.py`（4 KB guard，不同层）。
* 内建个数 / 名字集合等语义问题：见 `tools/dev/check_builtin_arity.py`。
* 清单模式要对**所有**函数做下层化+优化+槽分配（自举源码 600+ 个函数）。
  实测本机约 12s（677 个函数，含 wine 启动），但比单函数 irdump 还是重
  得多 —— 适合"编译后跑一次"，不适合每改一行就跑。`--from` 可解析已保存
  的清单，不重跑编译器。

## 用法

    python3 tools/dev/check_frame_slots.py                  # 跑 irdump 并判定
    python3 tools/dev/check_frame_slots.py --from dump.txt   # 解析已保存清单
    python3 tools/dev/check_frame_slots.py --self-test       # 合成文本自测（不碰编译器）
    python3 tools/dev/check_frame_slots.py --functions _lower_builtin,lex --warn 400

退出码：
    0 = 通过（允许 WARN）
    1 = FAIL（点名函数超阈值 / 缺失 / 坏行 / irdump 跑失败）
    2 = 用法或环境错误（缺编译器、缺源码、缺 wine、--from 文件读不到）

依赖：仅标准库。非 Windows 上通过 wine 执行 PE 版 qlmc。
"""
import argparse
import io
import os
import re
import shutil
import subprocess
import sys
from contextlib import redirect_stdout

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_QLMC = os.path.join(ROOT, "build", "qlmc.exe")
DEFAULT_SRC = os.path.join(ROOT, "bootstrap", "qlmc", "qlmc.qma")

# 自举编译器的硬帧上限（bootstrap/qlmc/qlmc.qma: const SLOT_TEMP = 416）。
SLOT_TEMP = 416
# `_frame_bytes()` 的口径：槽 * 8 + Win64 影子空间 32 字节。
SLOT_BYTES = 8
SHADOW_BYTES = 32
# `_frame_bytes()` 自己的 4 KB fail-fast guard（没有栈探测）。
FRAME_HARD_MAX = 4096
# 默认点名的函数：都是历史上贴着 416 的（实测 _emit_ir 最紧、_lower_builtin 次之）。
DEFAULT_FUNCTIONS = ["_lower_builtin", "_emit_ir", "lex", "parse"]
WARN_DEFAULT = 410
FAIL_DEFAULT = SLOT_TEMP
RUN_TIMEOUT = 600

# irdump 清单行：`fn <name>  ir=<N>  vregs=<N>  frame=<N>B`
FN_RE = re.compile(r"^fn\s+(\S+)\s+ir=(\d+)\s+vregs=(\d+)\s+frame=(\d+)B\s*$")
# 锚点自检：顶格的 `const SLOT_TEMP = N`（注释行不匹配）。
SLOT_TEMP_DEF_RE = re.compile(r"^\s*const\s+SLOT_TEMP\s*=\s*(\d+)\b", re.MULTILINE)


def slot_count(frame_bytes):
    """帧字节 → 槽数；坏行抛 ValueError（带清晰原因）。

    为什么坏行也要 FAIL：frame 是 `_frame_bytes()` 算的，< 32 或不是
    `8 的倍数 + 32` 说明输出格式（或版本）变了，此时的"槽数"是猜的。
    宁可红，也不要拿一个猜出来的数字去判预算。
    """
    if frame_bytes > FRAME_HARD_MAX:
        raise ValueError(
            f"frame={frame_bytes}B 超过 4 KB 硬上限 {FRAME_HARD_MAX}B"
            f"（_frame_bytes 的 guard 没生效 / 清单来自别的版本？）")
    if frame_bytes < SHADOW_BYTES:
        raise ValueError(
            f"frame={frame_bytes}B 小于影子空间 {SHADOW_BYTES}B"
            f" —— 不可能由 _frame_bytes 打出")
    rest = frame_bytes - SHADOW_BYTES
    if rest % SLOT_BYTES != 0:
        raise ValueError(
            f"frame={frame_bytes}B 减 {SHADOW_BYTES}B 后 = {rest}B，"
            f"不是 {SLOT_BYTES} 的倍数 —— 行格式/算法变了")
    return rest // SLOT_BYTES


def parse_irdump(text):
    """解析 irdump 清单文本。

    返回 `(fns, errors, bad_names)`：
      * `fns`: name -> (ir, vregs, frame_bytes)，只含口径合法的行；
      * `errors`: [(函数名或 None, 消息)]，坏行逐条记录；
      * `bad_names`: 出过坏行的函数名（用来避免"坏行 + 缺失"双重报错）。

    只认（去空白后）以 `fn ` 开头的行：wine 的 fixme/err 噪声若混进
    stdout 会被忽略；但一行以 `fn ` 开头却解析不了 → 当成坏行，不静默
    丢弃。
    """
    fns = {}
    errors = []
    bad_names = set()
    for raw in text.splitlines():
        s = raw.strip()
        if not re.match(r"^fn\s", s):
            continue
        m = FN_RE.match(s)
        if m is None:
            errors.append((None, f"无法解析的 fn 行：{s[:160]!r}"))
            continue
        name = m.group(1)
        ir = int(m.group(2))
        vregs = int(m.group(3))
        fb = int(m.group(4))
        try:
            slot_count(fb)
        except ValueError as e:
            errors.append((name, str(e)))
            bad_names.add(name)
            continue
        fns[name] = (ir, vregs, fb)
    return fns, errors, bad_names


def check_text(text, functions, warn, fail):
    """核心判定：解析 + 逐函数判定 + 打印。返回退出码（0 通过 / 1 FAIL）。

    自测也走这里（同一份 parse/check 代码路径），所以"自测能红"等价于
    "真实清单也能红" —— 不会出现自测和正式路径各写一套的假安全感。
    """
    fns, errors, bad_names = parse_irdump(text)

    lines = []
    fail_count = 0
    fail_names = []

    for name, msg in errors:
        lines.append(f"  [FAIL] {name + ': ' if name else ''}{msg}")
        fail_count += 1
        fail_names.append(name or "坏行")

    lines.append(f"清单函数数：{len(fns)}")

    if not fns and not errors:
        lines.append("  [FAIL] 没解析到任何 fn 行 —— irdump 清单格式变了吗？"
                     "（wine 噪声在 stderr，不该进 stdout）")
        fail_count += 1
        fail_names.append("无 fn 行")

    for name in dict.fromkeys(functions):
        if name in bad_names:
            # 坏行已经在上面逐条点名，这里只补一条状态行，不重复计数。
            lines.append(f"{name}: 坏行  FAIL（帧字节换算不出槽数，见上面的 [FAIL] 行）")
            continue
        if name not in fns:
            lines.append(f"{name}: 缺失  FAIL（irdump 清单里没有这个函数"
                         f" —— 改名了？irdump 没跑到它？）")
            fail_count += 1
            fail_names.append(f"{name}=缺失")
            continue

        _ir, _vregs, fb = fns[name]
        slots = slot_count(fb)  # parse 已验过，这里不会抛
        remain = SLOT_TEMP - slots
        if slots > fail:
            status = f"FAIL(>{fail})"
        elif slots >= warn:
            status = f"WARN(>={warn})"
        else:
            status = "ok"
        tail = ""
        if slots > SLOT_TEMP:
            tail = f"  [已超 SLOT_TEMP={SLOT_TEMP}]"
        lines.append(f"{name}: slots={slots} (frame={fb}B)  "
                     f"剩余 {remain} 格  {status}{tail}")
        if slots > fail:
            fail_count += 1
            fail_names.append(f"{name}={slots}")

    if fail_count:
        joined = ", ".join(dict.fromkeys(fail_names))
        lines.append(f"frame_slots: FAIL ({fail_count} 项：{joined})")
    else:
        lines.append("frame_slots: PASS")

    print("\n".join(lines))
    return 1 if fail_count else 0


def read_slot_temp(src):
    """从源码里取 `const SLOT_TEMP = N`；读不到/找不到返回 None。"""
    try:
        with open(src, encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        return None
    m = SLOT_TEMP_DEF_RE.search(text)
    return int(m.group(1)) if m else None


def _setup_error(msg):
    print(f"[setup] {msg}")
    print("frame_slots: ERROR（无法验证）")
    return None, 2


def run_irdump(qlmc, src):
    """跑 `qlmc irdump <src>` 清单模式 → (stdout, 0)；失败 → (None, 1/2)。

    2 是环境/用法错误（缺编译器、缺源码、缺 wine）；
    1 是"工具跑了但没给出可信清单"（非零退出、超时、起不来）——
    按"无法验证 = FAIL，不是跳过"处理（否则门禁在坏环境里会变绿）。
    """
    if not os.path.isfile(qlmc):
        return _setup_error(
            f"找不到编译器：{qlmc}\n"
            f"        先构建 build/qlmc.exe，或用 --from 解析已保存的清单。")
    if not os.path.isfile(src):
        return _setup_error(f"找不到源码：{src}")

    if os.name == "nt":
        cmd = [qlmc, "irdump", src]
    else:
        wine = shutil.which("wine")
        if wine is None:
            return _setup_error(
                "非 Windows 平台需要 wine 才能执行 PE 编译器，"
                "但 PATH 里没有 wine。")
        cmd = [wine, qlmc, "irdump", src]

    print(f"正在运行：{qlmc} irdump {src}")
    print("（清单模式对每个函数跑下层化/优化/槽分配；600+ 函数本机约 12s，"
          "冷启动可能更慢）")
    print()

    try:
        p = subprocess.run(cmd, capture_output=True, text=True,
                           errors="replace", timeout=RUN_TIMEOUT)
    except subprocess.TimeoutExpired:
        print(f"[FAIL] qlmc irdump 超时（{RUN_TIMEOUT}s）—— 无法验证帧槽预算")
        print("frame_slots: FAIL（irdump 超时，无法验证）")
        return None, 1
    except OSError as e:
        print(f"[FAIL] 启动 qlmc 失败：{e}")
        print("frame_slots: FAIL（qlmc 无法启动，无法验证）")
        return None, 1

    if p.returncode != 0:
        tail = (p.stdout or "") + (p.stderr or "")
        print(f"[FAIL] qlmc irdump 退出码 {p.returncode} —— 无法验证帧槽预算")
        print("---- 输出末尾 ----")
        print(tail[-2000:])
        print("frame_slots: FAIL（qlmc irdump 非零退出，无法验证）")
        return None, 1

    # 只解析 stdout：wine 的 fixme/err 噪声在 stderr。
    return p.stdout or "", 0


def _fn_line(name, slots, frame=None):
    """自测用合成清单行：故意用多余空格，顺带验证正则容忍空格。"""
    fb = frame if frame is not None else slots * SLOT_BYTES + SHADOW_BYTES
    return f"fn  {name}   ir=42   vregs=17   frame={fb}B"


def _capture(text, functions, warn=WARN_DEFAULT, fail=FAIL_DEFAULT):
    """在进程内跑 check_text 并捕获输出 → (rc, stdout)。"""
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = check_text(text, functions, warn, fail)
    return rc, buf.getvalue()


def _line_with(out, needle):
    for ln in out.splitlines():
        if needle in ln:
            return ln.strip()
    return f"（没有包含 {needle!r} 的输出行）"


def self_test():
    """门禁自己也要被门禁：合成 irdump 文本，证明确实能红/能绿/能只警告。

    **不依赖已构建的编译器、不联网**：只走 parse_irdump + check_text
    这条与正式判定完全相同的代码路径。
    """
    print("=== check_frame_slots 自测（合成 irdump 文本，走与正式判定"
          "同一条 parse/check_text 路径）===")
    npass = 0
    nfail = 0

    def report(tag, good, detail):
        nonlocal npass, nfail
        if good:
            npass += 1
            print(f"  [PASS] {tag}：{detail}")
        else:
            nfail += 1
            print(f"  [FAIL] {tag}：{detail}")

    # wine 噪声不该破坏解析（正式路径里它通常在 stderr，这里多防一层）。
    noise = "wine: created the configuration directory '/root/.wine'\n"

    # 1) 416 槽 = 合法上限（`_st_units` 只在 >416 时死）→ WARN 但 exit 0
    rc, out = _capture(noise + _fn_line("_lower_builtin", SLOT_TEMP),
                       ["_lower_builtin"])
    report("1/5  416 格（frame=3360B，合法上限）",
           rc == 0 and "slots=416" in out and "WARN(>=410)" in out
           and "FAIL" not in out and "frame_slots: PASS" in out,
           f"rc={rc}；{_line_with(out, '_lower_builtin:')}")

    # 1b) 417 槽 = 严格超过硬上限 → 必须红（退出码 1）
    rc, out = _capture(_fn_line("_lower_builtin", SLOT_TEMP + 1),
                       ["_lower_builtin"])
    report("1b/5 417 格（frame=3368B，超上限）",
           rc == 1 and "slots=417" in out and "FAIL(>416)" in out
           and "frame_slots: FAIL" in out,
           f"rc={rc}；{_line_with(out, '_lower_builtin:')}")

    # 2) 409 槽 → 必须绿（warn=410 不能误报）
    rc, out = _capture(_fn_line("_lower_builtin", 409), ["_lower_builtin"])
    report("2/5  409 格（frame=3304B）",
           rc == 0 and "slots=409" in out and "  ok" in out
           and "WARN" not in out and "frame_slots: PASS" in out,
           f"rc={rc}；{_line_with(out, '_lower_builtin:')}")

    # 3) 410 槽 → WARN，但仍然 exit 0（警告不是红）
    rc, out = _capture(_fn_line("_lower_builtin", 410), ["_lower_builtin"])
    report("3/5  410 格（frame=3312B）",
           rc == 0 and "WARN(>=410)" in out and "FAIL" not in out
           and "frame_slots: PASS" in out,
           f"rc={rc}；{_line_with(out, '_lower_builtin:')}")

    # 4a) 坏帧（< 32B）→ 必须红
    rc, out = _capture(_fn_line("_lower_builtin", 0, frame=100),
                       ["_lower_builtin"])
    report("4/5a 坏帧 frame=100B",
           rc == 1 and "frame=100B" in out and "frame_slots: FAIL" in out,
           f"rc={rc}；{_line_with(out, 'frame=100B')}")

    # 4a2) 坏帧的另一个分支：< 影子空间 → 必须红
    rc, out = _capture(_fn_line("_lower_builtin", 0, frame=24),
                       ["_lower_builtin"])
    report("4/5a2 坏帧 frame=24B（<32B）",
           rc == 1 and "小于影子空间" in out and "frame_slots: FAIL" in out,
           f"rc={rc}；{_line_with(out, 'frame=24B')}")

    # 4b) 点名函数缺失（改名/没跑到）→ 必须红
    rc, out = _capture(_fn_line("lex", 123), ["_lower_builtin"])
    report("4/5b 点名函数缺失",
           rc == 1 and "缺失" in out and "_lower_builtin" in out
           and "frame_slots: FAIL" in out,
           f"rc={rc}；{_line_with(out, '_lower_builtin:')}")

    # 附加：4 KB 硬 guard（离线清单来自别的版本时才会出现）→ 必须红
    rc, out = _capture(_fn_line("_lower_builtin", 0, frame=4104),
                       ["_lower_builtin"])
    report("附/5  4 KB 硬上限 frame=4104B",
           rc == 1 and "4096" in out and "frame_slots: FAIL" in out,
           f"rc={rc}；{_line_with(out, '4104')}")

    print(f"=== 自测：PASS={npass} FAIL={nfail} ===")
    if nfail == 0:
        print("SELF-TEST: PASS")
        return 0
    print("SELF-TEST: FAIL")
    return 1


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="帧槽预算门禁：解析 qlmc irdump 清单，检查点名函数的"
                    f"帧槽数是否超过 SLOT_TEMP={SLOT_TEMP}")
    ap.add_argument("--qlmc", default=DEFAULT_QLMC,
                    help="编译器路径（默认 build/qlmc.exe，相对仓库根）")
    ap.add_argument("--src", default=DEFAULT_SRC,
                    help="自举源码路径（默认 bootstrap/qlmc/qlmc.qma，"
                         "相对仓库根）")
    ap.add_argument("--from", dest="from_file", metavar="FILE",
                    help="解析已保存的 irdump 清单文本，不运行编译器")
    ap.add_argument("--warn", type=int, default=WARN_DEFAULT,
                    help=f"WARN 阈值（槽，默认 {WARN_DEFAULT}）")
    ap.add_argument("--fail", type=int, default=FAIL_DEFAULT,
                    help=f"FAIL 阈值（槽，默认 {FAIL_DEFAULT}=SLOT_TEMP；严格超过才红，416 本身合法）")
    ap.add_argument("--functions", default=",".join(DEFAULT_FUNCTIONS),
                    help="逗号分隔的点名函数（默认 "
                         + ",".join(DEFAULT_FUNCTIONS) + "）")
    ap.add_argument("--self-test", action="store_true",
                    help="合成 irdump 文本自测（不需要编译器）")
    a = ap.parse_args(argv)

    if a.self_test:
        return self_test()

    functions = [x.strip() for x in a.functions.split(",") if x.strip()]
    if not functions:
        _setup_error("--functions 为空 —— 至少点名一个函数，否则门禁没有判据")
        return 2
    if a.warn < 0 or a.fail < 0:
        _setup_error(f"阈值不能为负：--warn={a.warn} --fail={a.fail}")
        return 2

    if a.from_file:
        input_desc = f"--from {a.from_file}（离线清单，不运行编译器）"
    else:
        input_desc = f"{a.qlmc} irdump {a.src}"

    print(f"=== 帧槽预算门禁（SLOT_TEMP = {SLOT_TEMP} 个 8 字节槽）===")
    print(f"输入：{input_desc}")
    print(f"阈值：WARN >= {a.warn} 格，FAIL > {a.fail} 格"
          f"（{a.fail} 是合法上限，与 _st_units 的 > 口径一致）")
    print(f"口径：slots = (frame_bytes - 32) // 8；剩余 = {SLOT_TEMP} - slots"
          f"（对硬上限 SLOT_TEMP，不是 --fail）")
    print("SLOT_TEMP 定义在 bootstrap/qlmc/qlmc.qma（const SLOT_TEMP = "
          f"{SLOT_TEMP}）；_st_units() 超限直接 exit(2)")
    if a.fail != SLOT_TEMP:
        print(f"注意：--fail={a.fail} 与 SLOT_TEMP={SLOT_TEMP} 不同；"
              f"剩余格数仍按 {SLOT_TEMP} 算。")
    if a.warn > a.fail:
        print(f"注意：--warn={a.warn} > --fail={a.fail}，两者独立判定（FAIL 先报）。")
    print()

    # 锚点自检：写死的 SLOT_TEMP 必须与源码一致，否则"剩余格数"是错的。
    anchor = read_slot_temp(a.src)
    if anchor is None:
        if os.path.isfile(a.src):
            print(f"[警告] 没在 {a.src} 找到 `const SLOT_TEMP = N` —— "
                  f"跳过锚点自检（源码结构可能重排）")
    elif anchor != SLOT_TEMP:
        print(f"[FAIL] {a.src} 里 `const SLOT_TEMP = {anchor}`，"
              f"与本门禁写死的 {SLOT_TEMP} 不一致")
        print("       先更新 check_frame_slots.py 的 SLOT_TEMP（否则剩余格数"
              "算错），再改阈值。")
        print(f"frame_slots: FAIL (SLOT_TEMP 锚点漂移：源码 {anchor} ≠ 脚本 "
              f"{SLOT_TEMP})")
        return 1

    if a.from_file:
        try:
            with open(a.from_file, encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError as e:
            print(f"[setup] 读不了 --from 文件：{e}")
            print("frame_slots: ERROR（无法验证：清单文件读不到）")
            return 2
    else:
        text, rc = run_irdump(a.qlmc, a.src)
        if rc != 0:
            return rc

    return check_text(text, functions, a.warn, a.fail)


if __name__ == "__main__":
    sys.exit(main())
