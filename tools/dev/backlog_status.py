#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""任务清单结构门禁：`docs/BACKLOG.md` 自己也要被门禁。

## 为什么需要这个

800 项清单烂掉的根因不是“写得少”，是**没有判据**：

* 总数只能靠人肉数，删了几项没人知道；
* 状态列可以永远 ⬜，✅ 不写 commit 也看不出来；
* 模板行（`第 N 片` / `演练 #N` / `第 N 批`）复制 400 遍，正文逐字相同；
* “每项五元组”写在文档里，却没有脚本检查缺项。

本门禁把清单变成可机检对象。它检查：

1. `<!-- BACKLOG-META -->` 声明的总数 == 实际行数 == 分类小计；
2. 状态分布：只允许 ⬜/✅/❌/⛔；✅ 必须带 commit；❌/⛔ 必须写原因；
3. 五元组齐全：对象/判据/现状证据/依赖/规模，规模只能是 S/M/L；
4. 对象存在：单元格里的 `std/...`、`tests/...`、`tools/...` 必须真的存在；
5. 去重：不允许两行对象相同，或对象+判据+证据完全相同；
6. 模板残留：不允许 `第 N 片` / `第 N 批` / `演练 #N`；
7. “已删除项及原因”一节存在，且删除总数与 META 一致；
8. P0（`check_cases` 差分口径）项存在。

`--self-test` 会拿真实文档做七类伪造回归，每条都必须被抓到；干净文档必须通过。
门禁自己也要被门禁。

## 用法

```bash
python3 tools/dev/backlog_status.py
python3 tools/dev/backlog_status.py --self-test
python3 tools/dev/backlog_status.py --doc docs/BACKLOG.md --verbose
```

退出码：0 = 通过 / 1 = 有 FAIL。
"""
import argparse
import os
import re
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_DOC = os.path.join(ROOT, "docs", "BACKLOG.md")

STATUS = ("⬜", "✅", "❌", "⛔")
SIZES = ("S", "M", "L")
TEMPLATE_PAT = [
    re.compile(r"第\s*\d+\s*片"),
    re.compile(r"第\s*\d+\s*批"),
    re.compile(r"演练\s*#\d+"),
]
CELL_SPLIT = re.compile(r"(?<!\\)\|")


def read(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def split_row(line):
    """按未转义的 `|` 切单元格；去掉首尾空串。"""
    parts = CELL_SPLIT.split(line.strip())
    if parts and parts[0].strip() == "":
        parts = parts[1:]
    if parts and parts[-1].strip() == "":
        parts = parts[:-1]
    return [p.strip() for p in parts]


def parse_meta(text):
    m = re.search(r"<!--\s*BACKLOG-META\s*\n(.*?)\n\s*-->", text, re.S)
    if not m:
        return {}
    meta = {}
    for ln in m.group(1).splitlines():
        kv = ln.split("=", 1)
        if len(kv) == 2:
            key = kv[0].strip()
            for tok in kv[1].split():
                if "=" in tok:
                    k2, v2 = tok.split("=", 1)
                    meta[k2.strip()] = v2.strip()
                else:
                    meta[key] = tok.strip()
    return meta


def obj_path(cell):
    """从对象单元格里取真实路径：优先反引号里的第一个路径。"""
    m = re.search(r"`([^`]+)`", cell)
    if not m:
        return None
    raw = m.group(1).strip()
    raw = raw.split("（")[0].split("(")[0].strip()
    raw = raw.split("§")[0].strip()
    if "/" not in raw:
        return None
    if not re.search(r"\.(qma|py|sh|md|json|toml)$", raw):
        return None
    return raw


def validate(path):
    errors = []
    text = read(path)
    meta = parse_meta(text)
    rows = []
    seen_ids = set()
    for lineno, line in enumerate(text.splitlines(), 1):
        if not line.startswith("|"):
            continue
        cells = split_row(line)
        if len(cells) < 8:
            continue
        if not re.match(r"^(?:[ABCDE]\d+|P0)$", cells[0]):
            continue
        rows.append((lineno, cells))

    if not rows:
        errors.append("没有任何任务行（期望 `| A01 | ... |` 这样的 8 列行）")
        return errors, meta, rows

    # ---- 1. 总数 / 分类 ----
    actual = {"total": len(rows)}
    for _ln, c in rows:
        actual[c[1]] = actual.get(c[1], 0) + 1
    if "total" not in meta:
        errors.append("缺少 `<!-- BACKLOG-META -->` 或没有 `total=` 声明")
    else:
        try:
            if int(meta["total"]) != len(rows):
                errors.append("META total=%s，但实际任务行 %d 条"
                              % (meta["total"], len(rows)))
        except ValueError:
            errors.append("META total 不是整数：%r" % meta.get("total"))
    for cat in ("A-ports", "B-diff", "C-builtin", "D-gaps", "E-gate", "P0"):
        declared = meta.get(cat.split("-")[0]) or meta.get(cat)
        if declared is None:
            continue
        try:
            if int(declared) != actual.get(cat, 0):
                errors.append("META %s=%s，但实际 %d 条"
                              % (cat, declared, actual.get(cat, 0)))
        except ValueError:
            errors.append("META %s 不是整数：%r" % (cat, declared))

    # 直接/前置/完成分布（依赖为 — 即直接）
    direct = sum(1 for _l, c in rows if c[5] == "—")
    prereq = len(rows) - direct
    done = sum(1 for _l, c in rows if c[7].startswith("✅"))
    for key, val in (("direct", direct), ("prereq", prereq), ("done", done)):
        if key in meta:
            try:
                if int(meta[key]) != val:
                    errors.append("META %s=%s，但实际 %d" % (key, meta[key], val))
            except ValueError:
                errors.append("META %s 不是整数：%r" % (key, meta.get(key)))

    # ---- 2/3/4/5/6. 逐行 ----
    bodies = {}
    objs = {}
    seq = {}
    for lineno, c in rows:
        rid, cat, obj, crit, ev, dep, size, status = c[:8]
        where = f"L{lineno} {rid}"
        if rid in seen_ids:
            errors.append(f"{where}：ID 重复")
        seen_ids.add(rid)
        seq.setdefault(cat, []).append(rid)

        # 五元组
        if not obj:
            errors.append(f"{where}：缺对象")
        if not crit or crit in ("—", "-"):
            errors.append(f"{where}：缺判据")
        if not ev or ev in ("—", "-"):
            errors.append(f"{where}：缺现状证据")
        if size not in SIZES:
            errors.append(f"{where}：规模 {size!r} 不在 S/M/L")
        if not dep:
            errors.append(f"{where}：缺依赖（无前置写 `—`）")
        elif dep != "—" and not re.match(r"^(?:PRE-[A-Z]|[ABCDE]\d+|P0)"
                                          r"(?:[、,，]\s*(?:PRE-[A-Z]|[ABCDE]\d+|P0))*$",
                                          dep):
            errors.append(f"{where}：依赖格式 {dep!r} 无法解析")

        # 状态
        st = status[:1]
        if st not in STATUS:
            errors.append(f"{where}：状态 {status!r} 不是 ⬜/✅/❌/⛔ 之一")
        elif st == "✅":
            if not re.search(r"\b[0-9a-f]{7,40}\b", ev):
                errors.append(f"{where}：✅ 但现状证据里没有 commit SHA")
        elif st in ("❌", "⛔"):
            if len(status) <= 1:
                errors.append(f"{where}：{st} 但没写原因")

        # 对象存在性
        p = obj_path(obj)
        if p:
            full = os.path.join(ROOT, p)
            if not os.path.exists(full):
                errors.append(f"{where}：对象路径不存在 `{p}`")

        # 去重
        if obj and obj in objs:
            errors.append(f"{where}：对象与 L{objs[obj]} 重复：{obj}")
        else:
            objs[obj] = lineno
        body = (obj, crit, ev)
        if body in bodies:
            errors.append(f"{where}：对象+判据+证据与 L{bodies[body]} 完全相同")
        else:
            bodies[body] = lineno

        # 模板残留
        for pat in TEMPLATE_PAT:
            if pat.search(obj) or pat.search(crit):
                errors.append(f"{where}：模板残留 {pat.pattern}")
                break

    # ID 连续性（P0 除外）
    for cat, ids in seq.items():
        nums = []
        for rid in ids:
            m = re.match(r"^([ABCDE])(\d+)$", rid)
            if m:
                nums.append(int(m.group(2)))
        if nums and sorted(nums) != list(range(1, len(nums) + 1)):
            errors.append(f"{cat}：ID 不连续或重复：{sorted(nums)}")

    # ---- 7. 已删除项一节 ----
    m = re.search(r"^##\s*9\.\s*已删除项及原因（(\d+)\s*项）", text, re.M)
    if not m:
        errors.append("缺“## 9. 已删除项及原因（N 项）”一节")
    else:
        declared = int(m.group(1))
        actual_del = meta.get("deleted")
        if actual_del is not None:
            try:
                if int(actual_del) != declared:
                    errors.append("META deleted=%s，但 §9 标题写 %d 项"
                                  % (actual_del, declared))
            except ValueError:
                errors.append("META deleted 不是整数：%r" % actual_del)
        if "**%d**" % declared not in text:
            errors.append("§9 删除表里没有 `**%d**` 的合计行" % declared)

    # ---- 8. P0 ----
    if not any(c[1] == "P0" for _l, c in rows):
        errors.append("缺 P0（`check_cases` 差分口径）项")
    for _l, c in rows:
        if c[1] == "P0" and "check_cases" not in c[2] + c[4]:
            errors.append("P0 项没有指向 `check_cases`")

    return errors, meta, rows


# --------------------------------------------------------------------------
# 自测：拿真实文档做七类伪造回归
# --------------------------------------------------------------------------
def self_test():
    print("=== backlog_status 自测（伪造七类清单回归）===")
    if not os.path.isfile(DEFAULT_DOC):
        print(f"[FAIL] 找不到 {DEFAULT_DOC}")
        return 1
    text = read(DEFAULT_DOC)
    errors, meta, rows = validate(DEFAULT_DOC)
    ok = bad = 0

    def expect(tag, cond, detail=""):
        nonlocal ok, bad
        if cond:
            ok += 1
            print(f"  [PASS] {tag}")
        else:
            bad += 1
            print(f"  [FAIL] {tag}：{detail}")

    expect("干净文档通过", not errors, errors[:3])

    # 找一条 B 行做各种篡改。**优先挑 ⬜ 行**：清单会不断把前面的行做成 ✅
    # （bl3 就把 B001 做完了），若锚点行本身已是 ✅，「✅ 无 commit」那条
    # 伪造会把原有 SHA 一起保留，自测永远红 —— 门禁的锚点不能依赖"第一行
    # 还没做完"这种会过期的前提。
    by_lines = text.splitlines()
    b_idx = next((i for i, ln in enumerate(by_lines)
                  if re.match(r"^\|\s*B\d+\s*\|", ln)
                  and split_row(ln)[7].startswith("⬜")), None)
    if b_idx is None:
        b_idx = next((i for i, ln in enumerate(by_lines)
                      if re.match(r"^\|\s*B\d+\s*\|", ln)), None)
    if b_idx is None:
        print("[FAIL] 文档里没有 B 行，无法自测")
        return 1
    b_cells = split_row(by_lines[b_idx])

    def mutate(tag, old, new, keyword, count=1):
        nonlocal ok, bad
        if old not in text:
            print(f"  [FAIL] {tag}：篡改锚点不存在")
            bad += 1
            return
        tmp = text.replace(old, new, count)
        fd, path = tempfile.mkstemp(suffix=".md", prefix="backlog_selftest_")
        os.close(fd)
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(tmp)
            errs, _m, _r = validate(path)
        finally:
            os.remove(path)
        hit = any(keyword in e for e in errs)
        if hit:
            ok += 1
            print(f"  [PASS] {tag} 被抓到")
        else:
            bad += 1
            print(f"  [FAIL] {tag}：期望含 {keyword!r}，实际 {errs[:3]}")

    # 1) 总数篡改
    mutate("总数篡改", "total=%s" % meta.get("total"),
           "total=%d" % (int(meta.get("total", "0")) + 1), "META total")
    # 2) ✅ 无 commit：把锚点行状态改成 ✅，并把证据里的 SHA 一起抹掉
    # （锚点万一已是 ✅，只改状态不会产生"缺 SHA"——见上面选锚点的注释）
    new_cells = list(b_cells)
    new_cells[7] = "✅"
    new_cells[4] = "（自测伪造：证据里没有 commit）"
    mutate("✅ 无 commit", by_lines[b_idx],
           "| " + " | ".join(new_cells) + " |", "✅ 但")
    # 3) 重复行
    mutate("重复行", by_lines[b_idx], by_lines[b_idx] + "\n" + by_lines[b_idx],
           "重复")
    # 4) 缺判据：把判据单元格清空
    empty_cells = list(b_cells)
    empty_cells[3] = ""
    mutate("缺判据", by_lines[b_idx], "| " + " | ".join(empty_cells) + " |",
           "缺判据")
    # 5) 非法规模
    sz_cells = list(b_cells)
    sz_cells[6] = "X"
    mutate("非法规模", by_lines[b_idx], "| " + " | ".join(sz_cells) + " |",
           "规模")
    # 6) 删掉已删除一节
    mutate("删掉已删除一节", "## 9. 已删除项及原因", "## 9. 已删除", "删除项及原因")
    # 7) 模板残留
    tpl_cells = list(b_cells)
    tpl_cells[2] = "审计 docs/02-language.md 第 3 片"
    mutate("模板残留", by_lines[b_idx], "| " + " | ".join(tpl_cells) + " |",
           "模板残留")

    print(f"=== 自测：PASS={ok} FAIL={bad} ===")
    return 0 if bad == 0 else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--doc", default=DEFAULT_DOC, help="清单路径")
    ap.add_argument("--self-test", action="store_true", help="伪造七类回归自测")
    ap.add_argument("--verbose", action="store_true")
    a = ap.parse_args()

    if a.self_test:
        return self_test()

    errors, meta, rows = validate(a.doc)
    rel = os.path.relpath(a.doc, ROOT)
    print(f"检查 {rel}：{len(rows)} 条任务行")
    print(f"  声明总数 {meta.get('total', '?')}；"
          f"分类 A={meta.get('A', '?')} B={meta.get('B', '?')} "
          f"C={meta.get('C', '?')} D={meta.get('D', '?')} "
          f"E={meta.get('E', '?')} P0={meta.get('P0', '?')}")
    if a.verbose:
        print(f"  direct={meta.get('direct', '?')} "
              f"prereq={meta.get('prereq', '?')} done={meta.get('done', '?')} "
              f"deleted={meta.get('deleted', '?')}")
    if errors:
        print(f"FAIL：{len(errors)} 处")
        for e in errors:
            print("  [FAIL] " + e)
        return 1
    print("PASS：总数 / 五元组 / 状态 / commit / 去重 / 已删除一节 全部成立")
    return 0


if __name__ == "__main__":
    sys.exit(main())
