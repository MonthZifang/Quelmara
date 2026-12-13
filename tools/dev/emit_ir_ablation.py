#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
`_emit_ir` 全块消融扫描（调研工具，不改主源码）
================================================

背景
----
`_emit_ir` 的帧槽贴着 `SLOT_TEMP`(416) 上限，历史做法是"把 `if op == ...`
的分支体整段搬到独立函数"。前四块（`OP_BINI` / `STORED` 家族 / `OP_RET` /
`LOADD` 家族）实测：**实际帧降 = 消融帧降 − 1 槽**（多出来的是 dispatch
调用本身的 1 槽开销）。

本工具把 `_emit_ir` 里每个顶层 `if op == ...` 块**单独从临时副本里删掉块体**，
用现成 qlmc `irdump` 读 `_emit_ir` 的 frame，换算成槽，按收益排序：

    消融收益(槽) = (baseline_frame − ablated_frame) / 8
    预测实际抽取收益(槽) = 消融收益 − 1        （沿用前四块实测规律）

用法
----
    # 1) 只看块清单（不编译）
    python3 tools/dev/emit_ir_ablation.py --list

    # 2) 全量扫描（默认 8 进程，约 1 分钟；帧 364 的源码用现成 qlmc）
    python3 tools/dev/emit_ir_ablation.py --workers 8 \
        --json build/emit_ir_ablation.json --md build/emit_ir_ablation.md

    # 3) 只扫指定块（索引来自 --list）
    python3 tools/dev/emit_ir_ablation.py --only 0,7,12

    # 4) 多块联合消融：一次删掉多个块体，验证收益是否可加
    python3 tools/dev/emit_ir_ablation.py --combine 7,12,21,24,28

编译器
------
默认找 `build/qlmc.exe`（本 worktree 的产物）；没有就自动在兄弟 worktree
`../wt-*/build/qlmc.exe` 里挑**最新**的一个 —— 只借用产物，不冷编。
也可用 `--qlmc PATH` 或环境变量 `QLMC` 指定。Linux 上 PE 自动套 wine。

注意
----
* 临时副本必须放在**本仓库树内**（`build/` 下），否则 qlmc 找不到 `std/`。
* 删块体会让 IR 语义不完整，但 `irdump` 只做编译期分析、不运行 —— 能编过即可。
* 编不过的副本（删块导致别的块引用出错）标记为 `unablatable` 并跳过。
* **不改** `bootstrap/qlmc/qlmc.qma`；所有副本都在 `build/emit_ir_ablation.*/`。

退出码
------
0 扫描完成（即使有个别块不可消融）；2 环境/用法错误。
"""

import argparse
import concurrent.futures
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SRC = ROOT / "bootstrap" / "qlmc" / "qlmc.qma"
DEFAULT_FN = "_emit_ir"
SLOT_BYTES = 8
SHADOW_BYTES = 32
HEADER_RE = re.compile(
    r"^=== fn (\w+) +ir=(\d+) +vregs=(\d+) +frame=(\d+)B ===", re.MULTILINE
)
OP_RE = re.compile(r"\bOP_[A-Z0-9_]+\b")
WORD_IF_RE = re.compile(r"\bif\b")
LET_RE = re.compile(r"\blet\s+(?:mut\s+)?([A-Za-z_]\w*)")


# --------------------------------------------------------------------------
# 词法：把注释/字符串遮掉，只对代码做花括号匹配
# --------------------------------------------------------------------------
def code_mask(text: str) -> bytearray:
    """返回与 text 等长的掩码：1=代码字符，0=注释/字符串内容。

    支持 `//` 行注释、`/* ... */` 块注释、`"..."` 字符串（含反斜杠转义）。
    qlm 源码里没有单引号字符字面量（有的话也只会被当成代码，不影响括号计数）。
    """
    mask = bytearray(len(text))
    i, n = 0, len(text)
    state = "code"  # code | line | block | str
    while i < n:
        c = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if state == "code":
            if c == "/" and nxt == "/":
                state = "line"
                i += 2
                continue
            if c == "/" and nxt == "*":
                state = "block"
                i += 2
                continue
            if c == '"':
                state = "str"
                i += 1
                continue
            mask[i] = 1
            i += 1
        elif state == "line":
            if c == "\n":
                state = "code"
                mask[i] = 1  # 换行保留，行号/分句仍可用
            i += 1
        elif state == "block":
            if c == "*" and nxt == "/":
                state = "code"
                i += 2
            else:
                i += 1
        else:  # str
            if c == "\\":
                i += 2
            elif c == '"':
                state = "code"
                i += 1
            else:
                i += 1
    return mask


def _find_code_char(text: str, mask: bytearray, start: int, ch: str) -> int:
    for p in range(start, len(text)):
        if mask[p] and text[p] == ch:
            return p
    return -1


def _match_brace(text: str, mask: bytearray, open_pos: int) -> int:
    depth = 0
    for p in range(open_pos, len(text)):
        if not mask[p]:
            continue
        c = text[p]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return p
    raise ValueError(f"花括号不配对（open at {open_pos}）")


def _line_of(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def _word_at(text: str, mask: bytearray, pos: int, word: str) -> bool:
    if text.startswith(word, pos) and mask[pos]:
        before = text[pos - 1] if pos > 0 else ""
        after = text[pos + len(word)] if pos + len(word) < len(text) else ""
        if not (before.isalnum() or before == "_"):
            if not (after.isalnum() or after == "_"):
                return True
    return False


# --------------------------------------------------------------------------
# 解析 `_emit_ir` 的顶层 `if op == ...` 块
# --------------------------------------------------------------------------
@dataclass
class Block:
    idx: int
    name: str
    cond: str
    ops: list
    start: int          # `if` 的字符偏移
    body_open: int      # `{`
    body_close: int     # `}`
    start_line: int
    end_line: int
    total_lines: int
    body_lines: int     # 花括号内非空行数
    has_return_tail: bool
    outer_mutation: bool
    uses_i: bool         # 块体是否直接引用参数 i（引用就要传 i，+1 槽）
    notes: list


def parse_blocks(text: str, fn: str = DEFAULT_FN):
    """解析 fn 函数体内、顶层（函数体直属）的 `if op == ...` 块。"""
    mask = code_mask(text)
    m = re.search(r"\bfn\s+" + re.escape(fn) + r"\s*\(", text)
    if not m:
        raise SystemExit(f"[FAIL] 源码里找不到 fn {fn}")
    open_pos = _find_code_char(text, mask, m.end(), "{")
    if open_pos < 0:
        raise SystemExit(f"[FAIL] fn {fn} 找不到函数体左花括号")
    close_pos = _match_brace(text, mask, open_pos)

    blocks = []
    depth = 0
    pos = open_pos
    while pos <= close_pos:
        if not mask[pos]:
            pos += 1
            continue
        c = text[pos]
        if c == "{":
            depth += 1
            pos += 1
            continue
        if c == "}":
            depth -= 1
            pos += 1
            continue
        # 函数体直属（depth==1）的 if
        if depth == 1 and _word_at(text, mask, pos, "if"):
            # `else if` 不单独算块（目前这里没有）
            before = text[max(0, pos - 12):pos]
            if re.search(r"\belse\s*$", before):
                pos += 2
                continue
            cond_start = pos + 2
            body_open = _find_code_char(text, mask, cond_start, "{")
            if body_open < 0 or body_open > close_pos:
                pos += 2
                continue
            # 条件里出现 `{` 之前不能有分号（防御式）
            semi = text.find(";", cond_start, body_open)
            if semi != -1:
                pos += 2
                continue
            body_close = _match_brace(text, mask, body_open)
            cond = text[cond_start:body_open]
            if re.search(r"\bop\s*==", cond):
                ops = OP_RE.findall(cond)
                name = "|".join(ops) if ops else "op==?"
                start_line = _line_of(text, pos)
                end_line = _line_of(text, body_close)
                body_text = text[body_open + 1:body_close]
                body_lines = sum(
                    1 for ln in body_text.splitlines() if ln.strip()
                )
                has_tail, notes = _analyse_body(text, mask, body_open, body_close)
                outer_mut = _mutation_check(text, mask, body_open, body_close)
                uses_i = _body_uses_i(text, mask, body_open, body_close)
                if uses_i:
                    notes.append("块体引用参数 i：抽取要带 i，实测 +1 槽")
                if outer_mut:
                    notes.append("块体对 ins/code/op 赋值（抽取要改成返回值）")
                blocks.append(Block(
                    idx=len(blocks), name=name, cond=" ".join(cond.split()),
                    ops=ops, start=pos, body_open=body_open,
                    body_close=body_close, start_line=start_line,
                    end_line=end_line,
                    total_lines=end_line - start_line + 1,
                    body_lines=body_lines,
                    has_return_tail=has_tail, outer_mutation=outer_mut,
                    uses_i=uses_i, notes=notes,
                ))
            pos = body_close + 1
            continue
        pos += 1
    return blocks


def _body_code_lines(text: str, mask: bytearray, body_open: int,
                     body_close: int):
    """把块体按行切出来，标出每行在块体内的相对花括号深度。"""
    out = []
    depth = 0
    line_start = body_open + 1
    p = body_open + 1
    while p <= body_close:
        if not mask[p]:
            p += 1
            continue
        c = text[p]
        if c == "\n":
            raw = text[line_start:p]
            code = "".join(
                text[q] if mask[q] else " "
                for q in range(line_start, p)
            )
            out.append((depth, code.strip(), raw))
            line_start = p + 1
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
        p += 1
    raw = text[line_start:body_close]
    code = "".join(
        text[q] if mask[q] else " " for q in range(line_start, body_close)
    )
    if code.strip():
        out.append((depth, code.strip(), raw))
    return out


def _analyse_body(text: str, mask: bytearray, body_open: int,
                  body_close: int):
    """判断块体末行是否 return/_die 收尾，并收集人工复核提示。"""
    lines = _body_code_lines(text, mask, body_open, body_close)
    notes = []
    if not lines:
        return False, ["块体为空"]
    last_depth, last_code, _ = lines[-1]
    tail_ok = last_depth == 0 and (
        last_code.startswith("return") or last_code.startswith("_die(")
    )
    if not tail_ok:
        notes.append(f"块体末行不是 return/_die（`{last_code[:60]}`）")
    if "_vnew" in text[body_open:body_close]:
        notes.append("块体调用 _vnew：搬运时不能重排 vreg 分配顺序（R4）")
    if "goto" in text[body_open:body_close] or "goto " in text[body_open:body_close]:
        notes.append("块体含 goto：抽取要连 label 一起搬")
    return tail_ok, notes


def _mutation_check(text: str, mask: bytearray, body_open: int,
                    body_close: int) -> bool:
    body = "".join(
        text[q] if mask[q] else " " for q in range(body_open + 1, body_close)
    )
    # 排除 `let op = ...` 的局部遮蔽；只看对函数级 ins/code/op 的赋值
    for m in re.finditer(r"(?<![\w.])(ins|code|op)\s*=(?!=)", body):
        line_start = body.rfind("\n", 0, m.start()) + 1
        prefix = body[line_start:m.start()]
        if re.search(r"\blet\s+(?:mut\s+)?$", prefix):
            continue
        return True
    return False


def _body_uses_i(text: str, mask: bytearray, body_open: int,
                 body_close: int) -> bool:
    """块体是否直接引用参数 `i`（排除 `.i` 这样的字段名）。"""
    body = "".join(
        text[q] if mask[q] else " " for q in range(body_open + 1, body_close)
    )
    return bool(re.search(r"(?<![\w.])i(?![\w])", body))


# --------------------------------------------------------------------------
# 编译器发现 + irdump
# --------------------------------------------------------------------------
def find_qlmc(explicit: str) -> Path:
    if explicit:
        p = Path(explicit).expanduser()
        if not p.is_file():
            raise SystemExit(f"[FAIL] --qlmc 不存在：{p}")
        return p.resolve()
    env = os.environ.get("QLMC")
    if env:
        p = Path(env).expanduser()
        if p.is_file():
            return p.resolve()
    local = ROOT / "build" / "qlmc.exe"
    if local.is_file():
        return local
    # 借兄弟 worktree 的最新产物（只读，不冷编）
    cands = []
    for p in sorted(ROOT.parent.glob("wt-*/build/qlmc.exe")):
        try:
            cands.append((p.stat().st_mtime, p))
        except OSError:
            pass
    if cands:
        newest = max(cands)[1]
        print(f"[note] 本 worktree 没有 build/qlmc.exe，借用最新兄弟产物：{newest}",
              file=sys.stderr)
        return newest.resolve()
    raise SystemExit(
        "[FAIL] 找不到 qlmc：先在别的 worktree 构建，或 --qlmc PATH / QLMC=..."
    )


def is_pe(path: Path) -> bool:
    try:
        with open(path, "rb") as f:
            return f.read(2) == b"MZ"
    except OSError:
        return False


def run_irdump(qlmc: Path, src: Path, fn: str, timeout: float):
    """返回 (header dict | None, err str, seconds)。header 含 ir/vregs/frame。"""
    cmd = [str(qlmc), "irdump", str(src), fn]
    if os.name != "nt" and is_pe(qlmc):
        wine = shutil.which("wine")
        if wine is None:
            raise SystemExit("[FAIL] PE 编译器需要 wine，但 PATH 里没有 wine")
        cmd = [wine] + cmd
    env = os.environ.copy()
    env.setdefault("WINEDEBUG", "-all")
    t0 = time.time()
    try:
        p = subprocess.run(
            cmd, capture_output=True, text=True, errors="replace",
            timeout=timeout, cwd=str(ROOT), env=env,
        )
    except subprocess.TimeoutExpired:
        return None, f"irdump 超时（{timeout:.0f}s）", time.time() - t0
    except OSError as e:
        return None, f"启动 qlmc 失败：{e}", time.time() - t0
    dt = time.time() - t0
    if p.returncode != 0:
        tail = ((p.stderr or "") + (p.stdout or "")).strip().splitlines()
        return None, f"退出码 {p.returncode}：" + " / ".join(tail[-3:]), dt
    m = None
    for mm in HEADER_RE.finditer(p.stdout or ""):
        if mm.group(1) == fn:
            m = mm
            break
    if not m:
        tail = ((p.stdout or "") + (p.stderr or "")).strip().splitlines()
        return None, "输出里没有 fn 头：" + " / ".join(tail[-3:]), dt
    return {
        "fn": m.group(1), "ir": int(m.group(2)),
        "vregs": int(m.group(3)), "frame": int(m.group(4)),
    }, "", dt


def slot_count(frame_bytes: int):
    """(frame - 32) / 8；不能整除说明口径变了，返回 None。"""
    rem = frame_bytes - SHADOW_BYTES
    if rem < 0 or rem % SLOT_BYTES:
        return None
    return rem // SLOT_BYTES


# --------------------------------------------------------------------------
# 消融
# --------------------------------------------------------------------------
def ablate_text(text: str, blocks, indices) -> str:
    """删掉指定块的块体（保留 `if ... { }` 空壳），从后往前替换保持偏移。"""
    chosen = sorted((blocks[i] for i in indices),
                    key=lambda b: b.body_open, reverse=True)
    for b in chosen:
        text = text[:b.body_open + 1] + "\n" + text[b.body_close:]
    return text


def make_ablation_file(text: str, blocks, indices, tag: str, tmpdir: Path) -> Path:
    slug = "_".join(re.sub(r"\W+", "", blocks[i].name)[:20] or f"b{i}"
                    for i in indices[:4])
    path = tmpdir / f"abl_{tag}_{slug}.qma"
    path.write_text(ablate_text(text, blocks, indices), encoding="utf-8")
    return path


def run_one(qlmc, text, blocks, idx, tmpdir, timeout):
    b = blocks[idx]
    path = make_ablation_file(text, blocks, [idx], f"{idx:02d}", tmpdir)
    hdr, err, dt = run_irdump(qlmc, path, DEFAULT_FN, timeout)
    return idx, hdr, err, dt


# --------------------------------------------------------------------------
# 输出
# --------------------------------------------------------------------------
# --------------------------------------------------------------------------
# 真实抽取原型：临时把块体搬进新函数，量 _emit_ir 的真实帧（不提交）
# --------------------------------------------------------------------------
def build_prototype(text: str, blocks, indices, fn: str, tag: str):
    """生成"块体搬进独立函数 + 调用点"的临时源码，返回 (text, 说明列表)。

    签名规则（实测：只有传 `i` 会多吃 1 槽）：
      * 块体不引用 i → `(fc, ins, code, op)`  [4 参，0 开销]
      * 块体引用 i   → `(fc, i, ins, code, op)` [5 参，+1 槽]
    块体逐字搬，不重排；`op` 一律传（块体不用也无害，0 开销）。
    """
    chosen = [blocks[i] for i in indices]
    helpers, repl = [], {}
    for k, b in enumerate(chosen):
        name = f"_{fn.lstrip('_')}_proto_{tag}_{b.idx}"
        body = text[b.body_open + 1:b.body_close]
        if b.uses_i:
            sig = "fc: FnCtx, i: int, ins: Ir, code: vec[int], op: int"
            call = "fc, i, ins, code, op"
        else:
            sig = "fc: FnCtx, ins: Ir, code: vec[int], op: int"
            call = "fc, ins, code, op"
        helpers.append(f"fn {name}({sig}) {{\n{body}}}\n\n")
        repl[b.idx] = (name, call, sig)
    new = text
    for b in sorted(chosen, key=lambda x: x.body_open, reverse=True):
        name, call, _sig = repl[b.idx]
        new = (new[:b.body_open + 1]
               + f"\n        {name}({call})\n        return\n    "
               + new[b.body_close:])
    m = re.search(r"\bfn\s+" + re.escape(fn) + r"\s*\(", new)
    if not m:
        raise RuntimeError(f"原型插入点找不到 fn {fn}")
    new = new[:m.start()] + "".join(helpers) + new[m.start():]
    return new, [{"idx": b.idx, "name": b.name, "helper": repl[b.idx][0],
                  "signature": repl[b.idx][2], "uses_i": b.uses_i}
                 for b in chosen]


def run_prototype(qlmc, text, blocks, indices, base_slots, fn, timeout,
                  tmpdir, tag):
    new, helpers = build_prototype(text, blocks, indices, fn, tag)
    path = tmpdir / f"prototype_{tag}.qma"
    path.write_text(new, encoding="utf-8")
    hdr, err, dt = run_irdump(qlmc, path, fn, timeout)
    if hdr is None:
        return None, err, dt, helpers
    slots = slot_count(hdr["frame"])
    if slots is None:
        return None, f"frame={hdr['frame']}B 口径异常", dt, helpers
    return {
        "frame": hdr["frame"], "slots": slots, "ir": hdr["ir"],
        "vregs": hdr["vregs"], "saved": base_slots - slots,
        "helpers": helpers, "seconds": round(dt, 1),
    }, "", dt, helpers


def fmt_table(rows, limit=20, md=False):
    out = []
    out.append("| # | 块名 | 起止行 | 行数 | 消融(槽) | 预测@5参 | 预测@省i "
               "| 可独立抽 |")
    out.append("|---:|---|---:|---:|---:|---:|---:|:--:|")
    for r in rows[:limit]:
        name = r["name"].replace("|", "\\|") if md else r["name"]
        if r.get("error"):
            out.append(
                f"| {r['idx']} | `{name}` | {r['start_line']}–{r['end_line']} "
                f"| {r['total_lines']} | — | — | — | ❌ 无法消融 |"
            )
            continue
        if not r["mechanical"]:
            verdict = "⚠️ 需分析"
        elif r.get("uses_i"):
            verdict = "✅ 机械(+i)"
        else:
            verdict = "✅ 机械"
        out.append(
            f"| {r['idx']} | `{name}` | {r['start_line']}–{r['end_line']} "
            f"| {r['total_lines']} | {r['ablation_slots']} "
            f"| {r['predict_slots']} | {r['predict_noi']} | {verdict} |"
        )
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="_emit_ir 全块消融扫描（不改主源码）")
    ap.add_argument("--src", default=str(DEFAULT_SRC),
                    help="被扫描的源码（默认 bootstrap/qlmc/qlmc.qma）")
    ap.add_argument("--fn", default=DEFAULT_FN, help="目标函数（默认 _emit_ir）")
    ap.add_argument("--qlmc", default="", help="编译器路径（PE 自动套 wine）")
    ap.add_argument("--workers", type=int, default=8,
                    help="并行 irdump 进程数（默认 8）")
    ap.add_argument("--timeout", type=float, default=180,
                    help="单个 irdump 超时秒数（默认 180）")
    ap.add_argument("--only", default="",
                    help="只扫这些索引，逗号分隔（索引见 --list）")
    ap.add_argument("--list", action="store_true", help="只列块，不编译")
    ap.add_argument("--combine", default="",
                    help="联合消融：一次删这些索引的块体，只跑 baseline+1 次")
    ap.add_argument("--combine-top", type=int, default=0,
                    help="全量扫完后，再对收益前 N 的块做一次联合消融")
    ap.add_argument("--prototype", default="",
                    help="对指定索引做真实抽取原型（临时副本，只量帧，不提交）")
    ap.add_argument("--prototype-top", type=int, default=0,
                    help="全量扫完后，对收益前 N 块做真实抽取原型并量帧")
    ap.add_argument("--json", default="", help="结果写 JSON")
    ap.add_argument("--md", default="", help="前 20 名表格写 Markdown")
    ap.add_argument("--top", type=int, default=20, help="表格显示前 N（默认 20）")
    ap.add_argument("--keep", action="store_true", help="保留临时副本")
    args = ap.parse_args(argv)

    src = Path(args.src)
    if not src.is_file():
        raise SystemExit(f"[FAIL] 源码不存在：{src}")
    text = src.read_text(encoding="utf-8")

    blocks = parse_blocks(text, args.fn)
    if not blocks:
        raise SystemExit(f"[FAIL] {args.fn} 里没解析到任何 `if op == ...` 块")
    print(f"源码：{src}")
    print(f"块数：{len(blocks)}（{args.fn} 顶层 `if op == ...`）")
    if len(blocks) != 64:
        print(f"[warn] 期望 64 块，实际 {len(blocks)} —— 源码可能已变动，"
              f"行号/收益需复核", file=sys.stderr)

    if args.list:
        print(f"\n{'idx':>3}  {'start':>6}  {'end':>6}  {'lines':>5}  "
              f"{'body':>4}  块名")
        for b in blocks:
            print(f"{b.idx:>3}  {b.start_line:>6}  {b.end_line:>6}  "
                  f"{b.total_lines:>5}  {b.body_lines:>4}  {b.name}")
        return 0

    qlmc = find_qlmc(args.qlmc)
    print(f"编译器：{qlmc}")

    tmpdir = Path(tempfile.mkdtemp(prefix="emit_ir_ablation.",
                                   dir=str(ROOT / "build")))
    print(f"临时副本：{tmpdir}")

    base_hdr, base_err, base_dt = run_irdump(qlmc, src, args.fn, args.timeout)
    if base_hdr is None:
        print(f"[FAIL] baseline irdump 失败：{base_err}", file=sys.stderr)
        return 2
    base_slots = slot_count(base_hdr["frame"])
    if base_slots is None:
        print(f"[FAIL] baseline frame={base_hdr['frame']}B 不是 (32+8n) 口径",
              file=sys.stderr)
        return 2
    print(f"baseline：{args.fn} ir={base_hdr['ir']} vregs={base_hdr['vregs']} "
          f"frame={base_hdr['frame']}B（{base_slots} 槽）  [{base_dt:.1f}s]")

    # 真实抽取原型（独立模式）：只跑 baseline + 一次原型，不扫全量
    if args.prototype and not args.prototype_top and not args.combine:
        try:
            idxs = [int(x) for x in args.prototype.split(",") if x.strip()]
        except ValueError:
            raise SystemExit("[FAIL] --prototype 需要逗号分隔的整数索引")
        for i in idxs:
            if not 0 <= i < len(blocks):
                raise SystemExit(f"[FAIL] 索引越界：{i}（0..{len(blocks)-1}）")
        res, err, dt, helpers = run_prototype(
            qlmc, text, blocks, idxs, base_slots, args.fn, args.timeout,
            tmpdir, "sel")
        if res is None:
            print(f"[FAIL] 抽取原型编译失败：{err}", file=sys.stderr)
            return 2
        print(f"\n抽取原型（临时副本，未改主源码）：{len(idxs)} 块")
        print(f"  {args.fn} frame={res['frame']}B（{res['slots']} 槽）"
              f"  实测降 {res['saved']} 槽  [{res['seconds']}s]")
        for h in helpers:
            print(f"  - {h['idx']:>2} {h['name']:<28} -> {h['helper']}"
                  f"  ({h['signature']})")
        if args.json:
            q = Path(args.json)
            q.parent.mkdir(parents=True, exist_ok=True)
            q.write_text(json.dumps({
                "source": str(src), "fn": args.fn, "qlmc": str(qlmc),
                "baseline": {"frame": base_hdr["frame"], "slots": base_slots},
                "prototype": res,
                "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(f"JSON：{q}")
        if not args.keep:
            shutil.rmtree(tmpdir, ignore_errors=True)
        return 0

    # 联合消融模式：只跑一次，不扫全量
    if args.combine:
        try:
            idxs = [int(x) for x in args.combine.split(",") if x.strip()]
        except ValueError:
            raise SystemExit("[FAIL] --combine 需要逗号分隔的整数索引")
        for i in idxs:
            if not 0 <= i < len(blocks):
                raise SystemExit(f"[FAIL] 索引越界：{i}（0..{len(blocks)-1}）")
        path = make_ablation_file(text, blocks, idxs, "combined", tmpdir)
        hdr, err, dt = run_irdump(qlmc, path, args.fn, args.timeout)
        if hdr is None:
            print(f"[FAIL] 联合消融失败：{err}", file=sys.stderr)
            return 2
        n = len(idxs)
        slots = slot_count(hdr["frame"])
        delta = base_slots - slots
        print(f"联合消融 {idxs}（{n} 块）：frame={hdr['frame']}B（{slots} 槽）"
              f"  消融降 {delta} 槽；按 5 参抽取→预计 {base_slots - (delta - n)} 槽，"
              f"省 i（≤4 参）→ {base_slots - delta} 槽  [{dt:.1f}s]")
        print("块：" + ", ".join(f"{i}:{blocks[i].name}" for i in idxs))
        if not args.keep:
            shutil.rmtree(tmpdir, ignore_errors=True)
        return 0

    scan_idxs = list(range(len(blocks)))
    if args.only:
        scan_idxs = [int(x) for x in args.only.split(",") if x.strip()]
        for i in scan_idxs:
            if not 0 <= i < len(blocks):
                raise SystemExit(f"[FAIL] 索引越界：{i}")

    t0 = time.time()
    results = {}
    with concurrent.futures.ThreadPoolExecutor(
            max_workers=max(1, args.workers)) as ex:
        futs = {ex.submit(run_one, qlmc, text, blocks, i, tmpdir,
                          args.timeout): i for i in scan_idxs}
        done = 0
        for fut in concurrent.futures.as_completed(futs):
            i = futs[fut]
            idx, hdr, err, dt = fut.result()
            results[idx] = (hdr, err, dt)
            done += 1
            b = blocks[idx]
            if hdr is None:
                print(f"  [{done:>2}/{len(scan_idxs)}] {idx:>2} {b.name:<32} "
                      f"FAIL：{err[:100]}")
            else:
                slots = slot_count(hdr["frame"])
                print(f"  [{done:>2}/{len(scan_idxs)}] {idx:>2} {b.name:<32} "
                      f"frame={hdr['frame']}B  "
                      f"消融降 {base_slots - slots} 槽  [{dt:.1f}s]")
    print(f"扫描耗时 {time.time() - t0:.1f}s")

    rows = []
    for b in blocks:
        if b.idx not in results:
            continue
        hdr, err, dt = results[b.idx]
        row = asdict(b)
        row["cond"] = b.cond
        if hdr is None:
            row.update(error=err, ablated_frame=None, ablation_slots=None,
                       predict_slots=None, predict_noi=None, mechanical=False,
                       verdict="unablatable", seconds=round(dt, 1))
        else:
            slots = slot_count(hdr["frame"])
            if slots is None:
                row.update(error=f"frame={hdr['frame']}B 口径异常",
                           ablated_frame=hdr["frame"], ablation_slots=None,
                           predict_slots=None, predict_noi=None, mechanical=False,
                           verdict="unablatable", seconds=round(dt, 1))
            else:
                delta = base_slots - slots
                mech = b.has_return_tail and not b.outer_mutation
                row.update(
                    error="", ablated_frame=hdr["frame"],
                    ablated_ir=hdr["ir"], ablated_vregs=hdr["vregs"],
                    ablation_slots=delta, predict_slots=delta - 1,
                    predict_noi=delta - (1 if b.uses_i else 0),
                    mechanical=mech,
                    verdict="mechanical" if mech else "needs-analysis",
                    seconds=round(dt, 1),
                )
        rows.append(row)

    # 排序：能消融的按消融收益降序；不可消融的放最后
    rows.sort(key=lambda r: (
        0 if r.get("ablation_slots") is not None else 1,
        -(r.get("ablation_slots") or 0), r["idx"]))

    print("\n按消融收益排序（只列前 %d）：" % args.top)
    print(fmt_table(rows, args.top))
    print("\n注：消融收益 = baseline − 删块体后的帧（槽）。"
          "预测@5参 = 消融 − 1（前四块 (fc,i,ins,code,op) 经验）；"
          "预测@省i = 消融 − (块体用 i ? 1 : 0)（4 参实测 0 开销）。")
    print("`行数` = 从 `if` 行到 `}` 的总行数；"
          "`✅ 机械` = 块体 return 收尾且不写函数级 ins/code/op；"
          "`+i` = 块体引用参数 i，抽取要多带 1 槽。")

    bad = [r for r in rows if r.get("ablation_slots") is None]
    if bad:
        print(f"\n无法消融 {len(bad)} 块：" +
              ", ".join(f"{r['idx']}:{r['name']}" for r in bad))

    out = {
        "source": str(src), "fn": args.fn, "qlmc": str(qlmc),
        "baseline": {
            "frame": base_hdr["frame"], "slots": base_slots,
            "ir": base_hdr["ir"], "vregs": base_hdr["vregs"],
        },
        "block_count": len(blocks),
        "scanned": len(rows),
        "rule": ("predict_slots = ablation_slots - 1（前四块 5 参经验）；"
                 "predict_noi = ablation_slots - (1 if uses_i else 0)"),
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "rows": rows,
    }

    if args.combine_top:
        top = [r for r in rows if r.get("ablation_slots") is not None][
            :args.combine_top]
        idxs = [r["idx"] for r in top]
        path = make_ablation_file(text, blocks, idxs, "combined_top", tmpdir)
        hdr, err, dt = run_irdump(qlmc, path, args.fn, args.timeout)
        if hdr is None:
            print(f"\n[FAIL] combine-top 失败：{err}", file=sys.stderr)
        else:
            slots = slot_count(hdr["frame"])
            n = len(idxs)
            delta = base_slots - slots
            print(f"\n联合消融前 {n} 块（{idxs}）：frame={hdr['frame']}B"
                  f"（{slots} 槽），消融降 {delta} 槽，"
                  f"预测实际降 {delta - n} 槽 → 预计 {base_slots - (delta - n)} 槽")
            out["combine_top"] = {
                "n": n, "indices": idxs, "frame": hdr["frame"],
                "slots": slots, "ablation_slots": delta,
                "predict_slots": delta - n,
                "projected_slots": base_slots - (delta - n),
            }

    if args.prototype_top:
        top = [r for r in rows if r.get("ablation_slots") is not None][
            :args.prototype_top]
        idxs = [r["idx"] for r in top]
        if idxs:
            res, err, dt, helpers = run_prototype(
                qlmc, text, blocks, idxs, base_slots, args.fn, args.timeout,
                tmpdir, "top")
            if res is None:
                print(f"\n[FAIL] prototype-top 抽取原型编译失败：{err}",
                      file=sys.stderr)
                out["prototype_top"] = {"error": err, "indices": idxs}
            else:
                print(f"\n真实抽取原型前 {len(idxs)} 块（临时副本）："
                      f"frame={res['frame']}B（{res['slots']} 槽），"
                      f"实测降 {res['saved']} 槽 "
                      f"（消融降 {res['saved']}）")
                for h in helpers:
                    print(f"  - {h['idx']:>2} {h['name']:<28} -> {h['helper']}"
                          f"  ({h['signature']})")
                out["prototype_top"] = res
        else:
            print("\n[warn] --prototype-top：没有可用的扫描结果", file=sys.stderr)

    if args.json:
        p = Path(args.json)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n",
                     encoding="utf-8")
        print(f"JSON：{p}")
    if args.md:
        p = Path(args.md)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(fmt_table(rows, args.top, md=True) + "\n",
                     encoding="utf-8")
        print(f"Markdown 表：{p}")

    if not args.keep:
        shutil.rmtree(tmpdir, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
