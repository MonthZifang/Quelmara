#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""夹具注册门禁：`tests/selfhost/*.qma` 必须真的进某个门禁（v4.256 新增）。

## 为什么要这个

v4.254 与 v4.255 连着两版，根因是**同一个**形状：

* v4.254：`s51_fs.qma` 从 v4.233 就存在，却**从没写进** `tests/qlmc_test.py`
  的 `CASES` —— 于是既不在 PE 对拍里，也不在 ELF 差分里（`elf_diff.py`
  的用例表是从 `CASES` 抓的），三个缺陷全门禁零覆盖活过一整版。
* v4.255：`s57_parfor.qma` 只在 `run_native_tests.sh` 里跑，而那个脚本用的是
  **stage-0 native** —— qlmc 的 PE 产物从来没经过它。`RT_NCORES` 在 PE 上
  没生成、`_emit_spawn_call` 破坏 Win64 ABI、返回裸句柄，三个缺陷叠在一起
  躲过所有门禁。

两版的 CHANGELOG 都写了"值得单独加一个门禁"，但**一直没人加**。这个脚本
就是它。

## 判据

对 `tests/selfhost/*.qma` 里的每个夹具：

1. **没有顶层 `fn main` 的** = 被 import 的依赖模块（`mod_*.qma` 那一类），
   不要求单独入口，只在报告里列出来。**带自检**：如果它在
   `HELPER_OK` 里登记为辅助模块、却其实有 `fn main`，直接报错 —— 否则
   这个名单会变成藏缺口的黑洞（与 `qlmc_coverage.py` 的 `PLATFORM_SPECIFIC`
   自检同一条纪律）。
2. **有 `fn main` 的** = 可执行夹具，必须被至少一个门禁文件引用。
   * **FAIL**：一个门禁都没引用 —— 这份夹具等于不存在。
   * **WARN**：只被 stage-0 轨道的门禁引用（`run_native_tests.sh` /
     `run_tests.sh`）。它测得到 stage-0，但**测不到 qlmc** —— 这正是
     v4.255 的形状。
3. `--strict` 把 WARN 升级成 FAIL（棘轮）。注册完 13 个自举夹具之后就该
   开 `--strict`。

## 门禁文件的分档

| 档 | 文件 | 含义 |
|---|---|---|
| 差分 | `tests/qlmc_test.py` | stage-0 vs qlmc，PE 侧逐字节 |
| 差分 | `tests/run_win_tests.py` | Windows PE 回归（stage-0 与 qlmc 都跑） |
| 差分 | `tests/elf_diff.py` | ELF 侧对拍（用例表从 CASES 抓） |
| stage-0 | `tests/run_native_tests.sh` | **stage-0 native**，与 qlmc 无关 |
| stage-0 | `tests/run_tests.sh` | stage-0 解释器/编译器回归 |

其它 `tests/*.py` / `tests/*.sh` 一律算"其它引用"（不顶差分档，但能让
夹具不至于完全没人跑）。

## 用法

```bash
python3 tools/dev/check_cases.py            # 判定（WARN 不阻断）
python3 tools/dev/check_cases.py --strict   # WARN 也算失败
python3 tools/dev/check_cases.py -v         # 逐夹具列出被谁引用
```

退出码：0 = 通过 / 1 = 有失败项。
"""
import argparse
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FIXTURE_DIR = os.path.join(ROOT, "tests", "selfhost")

# 差分档：真的把 stage-0 与 qlmc 放在一起比的门禁。
DIFF_GATES = ["tests/qlmc_test.py", "tests/run_win_tests.py", "tests/elf_diff.py"]
# stage-0 档：只测 stage-0 的门禁。被它们"覆盖"的夹具对 qlmc 是盲区。
STAGE0_GATES = ["tests/run_native_tests.sh", "tests/run_tests.sh"]

# 允许"没有 fn main"的模块名单。**带自检**：登记在这里的文件如果其实有
# `fn main`，直接判失败 —— 否则这个名单会变成藏缺口的黑洞。
# 目前为空：`mod_*.qma` 由下面的"无 fn main"判据自动识别，不需要白名单。
# 只有"有 fn main 但确实不该单独跑"的夹具才需要登记，且要在注释里写清理由。
HELPER_OK = set()

FN_MAIN_RE = re.compile(r"^fn\s+main\s*\(", re.M)


def _read(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def _gate_corpus():
    """把 tests/ 下所有 .py/.sh 的正文拼成 {相对路径: 正文}。"""
    out = {}
    tests_dir = os.path.join(ROOT, "tests")
    for name in sorted(os.listdir(tests_dir)):
        if not name.endswith((".py", ".sh")):
            continue
        rel = "tests/" + name
        out[rel] = _read(os.path.join(tests_dir, name))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--strict", action="store_true",
                    help="把 WARN（只被 stage-0 门禁引用）升级成 FAIL")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args()

    if not os.path.isdir(FIXTURE_DIR):
        sys.stderr.write(f"FAIL：找不到夹具目录 {FIXTURE_DIR}\n")
        return 1

    corpus = _gate_corpus()
    fixtures = sorted(n for n in os.listdir(FIXTURE_DIR) if n.endswith(".qma"))
    if not fixtures:
        sys.stderr.write("FAIL：tests/selfhost/ 下没有任何 .qma 夹具\n")
        return 1

    print(f"检查 {len(fixtures)} 个 selfhost 夹具的注册情况 …")
    print("-" * 56)

    fails = []
    warns = []
    helpers = []
    rows = []

    for fn in fixtures:
        stem = fn[:-4]
        body = _read(os.path.join(FIXTURE_DIR, fn))
        has_main = bool(FN_MAIN_RE.search(body))

        # 自检：HELPER_OK 里的条目不许有 fn main
        if stem in HELPER_OK and has_main:
            fails.append(f"{stem}：登记在 HELPER_OK 里，但它**有** `fn main` "
                         "—— 辅助模块名单不能这么用")
            continue
        if not has_main and stem in HELPER_OK:
            continue

        if not has_main:
            # 被 import 的依赖模块：不要求单独入口。
            helpers.append(stem)
            continue

        # 有 fn main：必须被某个门禁引用。
        hit_diff = [g for g in DIFF_GATES if g in corpus and stem in corpus[g]]
        hit_s0 = [g for g in STAGE0_GATES if g in corpus and stem in corpus[g]]
        hit_other = [g for g in corpus
                     if g not in DIFF_GATES and g not in STAGE0_GATES
                     and stem in corpus[g]]

        if hit_diff:
            rows.append((stem, "差分", ",".join(hit_diff), ""))
        elif hit_s0:
            rows.append((stem, "stage-0", ",".join(hit_s0), "warn"))
            warns.append(f"{stem}：只被 stage-0 门禁引用（{', '.join(hit_s0)}）"
                         "—— **qlmc 侧是盲区**，正是 v4.255 的形状")
        elif hit_other:
            rows.append((stem, "其它", ",".join(hit_other), "warn"))
            warns.append(f"{stem}：只被非门禁脚本引用（{', '.join(hit_other)}）"
                         "—— 不在任何正式门禁里")
        else:
            rows.append((stem, "**无**", "", "fail"))
            fails.append(f"{stem}：**一个门禁都没引用** —— 这份夹具等于不存在")

    if a.verbose:
        print(f"{'夹具':<22}{'档位':<10}{'被谁引用'}")
        for stem, tier, who, _ in rows:
            print(f"{stem:<22}{tier:<10}{who}")

    print("-" * 56)
    print(f"夹具 {len(fixtures)} 个：可执行 {len(rows)} 个 / 依赖模块 {len(helpers)} 个")
    if helpers:
        print(f"  依赖模块（无 fn main，不要求入口）：{', '.join(helpers)}")
    diff_n = sum(1 for r in rows if r[1] == "差分")
    print(f"  差分档覆盖：{diff_n} / {len(rows)}")
    print()

    for w in warns:
        print(f"[WARN] {w}")
    for f in fails:
        print(f"[FAIL] {f}")

    if fails or (a.strict and warns):
        print()
        if a.strict and warns and not fails:
            print("FAIL：--strict 下 WARN 也算失败（棘轮）")
        else:
            print(f"FAIL：{len(fails)} 处夹具未进任何门禁")
        return 1

    print("PASS：每个可执行夹具都至少被一个门禁引用"
          + ("（--strict 通过）" if a.strict else ""))
    if warns and not a.strict:
        print(f"提示：有 {len(warns)} 条 WARN，注册完可以开 --strict 收紧")
    return 0


if __name__ == "__main__":
    sys.exit(main())