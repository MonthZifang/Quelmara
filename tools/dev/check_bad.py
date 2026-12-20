#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""负向用例门禁：`tests/bad/` 里的每个文件都必须**在两侧都按预期失败**。

为什么需要这道门：负向用例的价值全在"它失败"这件事上。一旦对应特性落地
（例如 v1.96 做了 enum 派生 / f64 派生 / 运行时反射下标），原本该失败的
用例就变成"能编过"，而**没有任何回归会因此变红**——主回归只跑名单里的
用例，`tests/bad/` 里没登记的文件根本不参与。结果就是负向目录里悄悄躺着
一批失效样本，谁照着它写代码就会被误导。

实例（v2.32 发现）：`derive_enum.qma` / `derive_f64.qma` / `refl_dynidx.qma`
三个文件在特性落地后仍能正常编过并运行（`{"x":1.5}`、反射列出 `x y`），
删掉它们才是对的。当时没有任何检查能发现这件事。

## v5.6：从"一侧拒绝"升级成"两侧拒绝"（本文件的核心）

v5.6 之前这里**只跑 stage-0**，所以它证明的其实是"stage-0 拒绝"，而不是
"两侧都拒绝"。`tests/qlmc_test.py` 里的 `NEGATIVE_BOTH_SIDES` 虽然要求两侧
逐字一致，但它是一张**手工维护的名单**：新加一条语言级检查时，没人强制你
补一行，也没人能发现你只在一侧实现了它。v5.0 的 `let` 不可变检查就是这么
漏的——qlmc 侧做了、stage-0 侧没做，全绿。

因此本文件现在对每个夹具跑**两个**编译器，并按下面三条不变量判红：

  (1) 两侧都拒绝、且**正文逐字相同** → 必须在 `NEGATIVE_BOTH_SIDES` 里登记。
      这条是"每加一条语言级检查都必须补一条"的强制点：只要你在两侧都实现
      了检查，新夹具就会自动落进这个格子，不登记就红。
  (2) 只有**一侧**拒绝 → 必须在 `SINGLE_SIDE_KNOWN` 里声明，并写清为什么
      这一侧独有。v5.0 那种"只在一侧实现"的改动，会立刻在这里要求一句
      显式声明，而不是静默通过。
  (3) 棘轮：登记了却已经不成立（两侧都能编过 / 两侧都拒绝 / 正文已经一致）
      → 直接红，强制删除过期条目。

判据（两侧 CLI 前缀各有惯例，比较的是去掉前缀后的正文）：
  * stage-0 rc=1，前缀 `[qlm] 编译错误：`（**1 层**）
  * qlmc    rc=2，前缀 `error: ` —— 但走 `_fail` / `eprint("qlmc: line …")`
    出口的诊断在 `error: ` **之内还有一层** `qlmc: `（**2 层**）

### v5.72（R7-b）：`norm()` 从"剥一层"改成"剥到稳定"

原口径只剥一层，于是上面那"2 层"里的第二层被当成**正文**：两份**逐字相同**的
诊断被判成不同文，落进"单侧分叉"或干脆没人登记。这不是判据严格，是
**实现细节泄漏成判据**。现在 `norm()` 按 `DIAG_PREFIXES` 白名单循环剥离并
断言不残留（详见 `norm()` 的 docstring）；剥前缀本身不产生可比内容，
"正文逐字相同"这条要求一点没放松。

实测（R7-b，108 个夹具）：qlmc 侧残留 `qlmc: line` 的从 56 降到 52 —— 减少的
4 条正是本轮**新登记**的 `substr_utf8_cut` + 3 个 `lex_*`（之前根本不可比）。
`tests/qlmc_test.py` 的 `neg_msg_body()` 是同口径的复制品，必须同步。

用法：
    python tools/dev/check_bad.py            # 全量扫描（两侧）
    python tools/dev/check_bad.py --verbose  # 打印每个用例的失败信息首行
    python tools/dev/check_bad.py --jobs 8   # 并行（默认按 CPU 数）
    python tools/dev/check_bad.py --self-test     # 伪造九类回归，验证判定规则会红
    python tools/dev/check_bad.py --stage0-only   # 只跑 stage-0（v5.6 之前的行为）

退出码：0 = 全部不变量成立；1 = 有违例（逐条列出）。
"""
import argparse
import ast
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BAD = os.path.join(ROOT, "tests", "bad")
CLI = os.path.join(ROOT, "tools", "stage0", "qlm_cli.py")
QLMC = os.path.join(ROOT, "build", "qlmc.exe")
PROBE = os.path.join(ROOT, "build", "dev", "probe")
TEST_SCRIPT = os.path.join(ROOT, "tests", "qlmc_test.py")

S0_PREFIX = "[qlm] 编译错误："
QLMC_PREFIX = "error: "
# v5.72（R7-b）：**多**层前缀的白名单（见 `norm()`）。顺序即剥离顺序的候选，
# 每一项都是**显式**的已知 CLI 前缀；**不用** `\w+: ` 这类宽松正则。
DIAG_PREFIXES = (
    "[qlm] 编译错误：",
    "[qlm] 编译错误:",
    "[qlm] ",
    "error: ",
    "qlmc: ",
)
_RUN_ENV = dict(os.environ, WINEDEBUG="-all") if os.name != "nt" else None


# v5.6：**只有一侧拒绝**的已知分叉清单（棘轮：条目失效即红）。
#
# 这张表是"诚实记账"用的，不是豁免。它把 `tests/bad/` 里现存的单侧分叉
# 摆到台面上：一侧独有、另一侧还没实现的语言级检查。
# 值为 (拒绝的那一侧, 原因)；`stage0` = 只有 stage-0 拒绝，`qlmc` = 反之。
#
# v5.6 实测（build/qlmc.exe + tools/stage0/qlm.py，82 个夹具）：
#   两侧都拒绝 70（其中正文逐字相同 4 = NEGATIVE_BOTH_SIDES）
#   只有 stage-0 拒绝 12（下表）
#   只有 qlmc 拒绝 0
#   **两侧都能编过 0**
SINGLE_SIDE_KNOWN = {
    # v5.9：v5.6 登记在这里的 12 条**反向分叉**（只有 stage-0 拒绝、qlmc
    # 接受）已全部在 qlmc 侧实现并移入 tests/qlmc_test.py 的
    # NEGATIVE_BOTH_SIDES。判据从"已知单侧"变成"两侧逐字同文"。
}


def collect():
    """收集所有负向用例：(名字, 源文件)。支持 `x.qma` 与 `x/main.qma` 两种形态。"""
    out = []
    for nm in sorted(os.listdir(BAD)):
        p = os.path.join(BAD, nm)
        if os.path.isdir(p):
            m = os.path.join(p, "main.qma")
            if os.path.exists(m):
                out.append((nm, m))
        elif nm.endswith(".qma"):
            out.append((nm, p))
    return out


def load_both_sides():
    """从 `tests/qlmc_test.py` 里读 `NEGATIVE_BOTH_SIDES`（单一事实来源）。

    用 `ast` 静态取值而不是 `import`：既不会执行测试脚本的模块级代码，
    也不会把它的依赖链拖进本工具。
    """
    try:
        with open(TEST_SCRIPT, encoding="utf-8") as f:
            tree = ast.parse(f.read())
    except (OSError, SyntaxError) as exc:
        print(f"WARN：读不到 NEGATIVE_BOTH_SIDES（{exc}），跳过两侧一致性判据")
        return {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            names = [t.id for t in node.targets if isinstance(t, ast.Name)]
            if "NEGATIVE_BOTH_SIDES" in names:
                try:
                    rows = ast.literal_eval(node.value)
                except (ValueError, SyntaxError) as exc:
                    print(f"WARN：NEGATIVE_BOTH_SIDES 不是字面量（{exc}）")
                    return {}
                return {row[1]: row[0] for row in rows}
    return {}


def runner(exe):
    """执行 qlmc 产出的 PE 需要的命令前缀；没有 wine 返回 None。"""
    if os.name == "nt":
        return [exe]
    wine = shutil.which("wine")
    return [wine, exe] if wine else None


def norm(text):
    """取最后一条真正的诊断，剥掉**全部**已知 CLI 前缀（v5.72 口径）。

    ## v5.72（R7-b）为什么从"剥一层"改成"剥到稳定"

    原实现只剥**一层**：stage-0 的 `[qlm] 编译错误：` 或 qlmc 的 `error: `。
    但那两种编译器的首行前缀层数本来就不同：

    ```
    stage-0 : [qlm] 编译错误：line 3, col 5: 非法字符 '$'      ← 1 层
    qlmc    : error: qlmc: line 3, col 5: 非法字符 '$'          ← 2 层
              ↓ 剥一层后 stage-0 是 `line 3, col 5: …`，
                qlmc 却是 `qlmc: line 3, col 5: …` —— **真实同文被判成不同文**
    ```

    后果不是"少报一条"：这些诊断会落进 `SINGLE_SIDE_KNOWN`（单侧分叉）或干脆
    没人登记，一整类"早就同文"的语言级检查因此**永远进不了差分判据**
    （R7-b 实测：8 处 `eprint("qlmc: line …")` 出口里 5 条与 stage-0 逐字相同，
    其中 `substr_utf8_cut` 从未登记）。见 `docs/reports/DIAG-NORMALIZE-R7.md` §2。

    判定没有放宽 —— 剥前缀**不产生任何可比内容**：剥完仍要求两侧正文逐字相同。
    三条约束（按 lead 的口径定的，别再"简化"回去）：

    1. **白名单显式**：`DIAG_PREFIXES` 列出的字面前缀，按顺序循环剥离，
       最多 `len(DIAG_PREFIXES) + 1` 轮（防"剥离有环"）。**不用** `\\w+: ` 这类
       宽松正则 —— 那会把 `note: ` / 正文里的冒号吞掉，把判据掏空。
    2. **留一条残留断言**：剥完之后正文里**不许**再出现 `qlmc: ` / `error: `
       （在开头位置）—— 万一出口又长出一层前缀，这里会断言失败而不是静默
       把两层当正文。
    3. `tests/qlmc_test.py` 的 `neg_msg_body()` 是同一口径的**复制品**
       （那边不能 import 本工具），改这里必须同步那边；`--self-test` 覆盖。
    """
    lines = [ln for ln in (text or "").strip().splitlines()
             if not ln.startswith("[qlm] config")]
    last = lines[-1].strip() if lines else ""
    for _ in range(len(DIAG_PREFIXES) + 1):
        for pre in DIAG_PREFIXES:
            if last.startswith(pre):
                last = last[len(pre):].strip()
                break
        else:
            break
    # 约束 2：剥完不该再有已知前缀（有 = 出口又多长了一层，说明有人改了
    # 前缀形状却没同步这里；断言比静默容忍更容易被发现）。
    for pre in ("qlmc: ", "error: "):
        assert not last.startswith(pre), (
            f"norm() 剥完仍残留 CLI 前缀 {pre!r}：{last!r}"
            "（出口前缀形状变了，请同步 DIAG_PREFIXES）")
    return last


def probe(item):
    nm, src = item
    rel = os.path.relpath(src, ROOT)
    os.makedirs(PROBE, exist_ok=True)
    exe0 = os.path.join(PROBE, f"{nm}_s0.exe")
    try:
        r0 = subprocess.run([sys.executable, CLI, "build", src,
                             "--target", "win", "-o", exe0],
                            capture_output=True, text=True, timeout=300)
        rc0, msg0 = r0.returncode, norm(r0.stdout + r0.stderr)
    except subprocess.TimeoutExpired:
        rc0, msg0 = "TIMEOUT", "stage-0 编译超时"
    if runner(QLMC) is None:
        return nm, rel, rc0, msg0, None, ""
    exe1 = os.path.join(PROBE, f"{nm}_q.exe")
    try:
        r1 = subprocess.run(runner(QLMC) + ["build", src, "-o", exe1],
                            capture_output=True, text=True, timeout=300,
                            env=_RUN_ENV)
        rc1, msg1 = r1.returncode, norm(r1.stdout + r1.stderr)
    except subprocess.TimeoutExpired:
        rc1, msg1 = "TIMEOUT", "qlmc 编译超时"
    return nm, rel, rc0, msg0, rc1, msg1


def judge(results, both_sides, single_side_known, stage0_only=False):
    """按三条不变量判定扫描结果（v5.6 起抽成纯函数，供 `--self-test` 用）。

    判定只吃 `probe()` 的结果元组，不碰编译器、不碰文件 —— 这样自测可以
    构造任意"假想回归"直接喂进来，验证每一条规则**真的会红**。
    """
    stale0 = [(nm, msg0, msg1) for nm, rel, rc0, msg0, rc1, msg1 in results
              if rc0 == 0 and rc1 is not None and rc1 == 0]
    broken = [(nm, msg0) for nm, rel, rc0, msg0, rc1, msg1 in results
              if rc0 == "TIMEOUT" or rc1 == "TIMEOUT"]

    two_sided = not stage0_only and all(r[4] is not None for r in results)
    unreg, undeclared, stale_decl, stale_reg = [], [], [], []
    if two_sided:
        for nm, rel, rc0, msg0, rc1, msg1 in results:
            if rc0 == "TIMEOUT" or rc1 == "TIMEOUT":
                continue
            rej0, rej1 = rc0 != 0, rc1 != 0
            if rej0 and rej1:
                # (1) 两侧都拒绝：正文逐字相同就必须登记
                if msg0 == msg1 and rel not in both_sides:
                    unreg.append((rel, msg0))
                # 登记了但正文已经不一致 -> 棘轮，条目失效
                if rel in both_sides and msg0 != msg1:
                    stale_reg.append((rel, msg0, msg1))
            elif rej0 != rej1:
                # (2) 单侧拒绝：必须显式声明
                side = "stage0" if rej0 else "qlmc"
                got = single_side_known.get(rel)
                if got is None:
                    undeclared.append((rel, side, msg0 if rej0 else msg1))
                elif got[0] != side:
                    stale_decl.append((rel, got[0], side))
    # (3) 棘轮：声明了却已经不成立
    seen = {rel for _, rel, *_ in results}
    for rel, (side, _why) in single_side_known.items():
        if rel not in seen:
            stale_decl.append((rel, side, "MISSING"))
            continue
        if not two_sided:
            continue
        row = next(r for r in results if r[1] == rel)
        rc0, rc1 = row[2], row[4]
        if rc0 == "TIMEOUT" or rc1 == "TIMEOUT":
            continue
        rej0, rej1 = rc0 != 0, rc1 != 0
        if rej0 == rej1:  # 两侧一致了：要么都拒绝要么都放过，声明已过期
            stale_decl.append((rel, side, "BOTH_REJECT" if rej0 else "BOTH_ACCEPT"))
    for rel in both_sides:
        if rel not in seen:
            stale_reg.append((rel, "MISSING", ""))

    return {"stale0": stale0, "broken": broken, "unreg": unreg,
            "undeclared": undeclared, "stale_decl": stale_decl,
            "stale_reg": stale_reg, "two_sided": two_sided}


def self_test():
    """门禁自己也要被门禁：伪造九类回归，每条都必须在对应规则上判红。

    为什么自测必须走 `judge()` 而不是跑真编译器：真编译器只能证明"当前
    仓库绿"，不能证明"规则本身会红"。门禁最危险的失效是**判据写反/写空**
    —— 那时全仓永远绿，和"真的没有违例"看起来一模一样。
    """
    print("=== check_bad 自测（伪造负向用例判定）===")
    ok = bad = 0

    def expect(tag, cond, detail=""):
        nonlocal ok, bad
        if cond:
            ok += 1
            print(f"  [PASS] {tag}")
        else:
            bad += 1
            print(f"  [FAIL] {tag}：{detail}")

    def row(rel, rc0, msg0, rc1, msg1):
        return ("x", rel, rc0, msg0, rc1, msg1)

    # (1) 两侧都拒绝 + 正文逐字相同 + 未登记 -> 必须红（unreg）
    o = judge([row("tests/bad/a.qma", 1, "缺分号", 2, "缺分号")], {}, {})
    expect("两侧同文未登记 -> unreg 红", len(o["unreg"]) == 1, o)

    # (1) 同上但已登记 -> 绿
    o = judge([row("tests/bad/a.qma", 1, "缺分号", 2, "缺分号")],
              {"tests/bad/a.qma": "a"}, {})
    expect("两侧同文已登记 -> 不红", not o["unreg"] and not o["stale_reg"], o)

    # (1b) 已登记但正文已经不一致 -> 棘轮红（stale_reg）
    o = judge([row("tests/bad/a.qma", 1, "缺分号", 2, "别的诊断")],
              {"tests/bad/a.qma": "a"}, {})
    expect("登记后正文分叉 -> stale_reg 红", len(o["stale_reg"]) == 1, o)

    # (2) 只有 stage-0 拒绝 + 未声明 -> 必须红（undeclared）
    o = judge([row("tests/bad/b.qma", 1, "只有 s0 拒", 0, "")], {}, {})
    expect("单侧拒绝未声明 -> undeclared 红", len(o["undeclared"]) == 1, o)

    # (2) 只有 qlmc 拒绝 + 未声明 -> 也必须红（方向相反也抓）
    o = judge([row("tests/bad/c.qma", 0, "", 2, "只有 qlmc 拒")], {}, {})
    expect("反向单侧拒绝未声明 -> undeclared 红", len(o["undeclared"]) == 1, o)

    # (2b) 声明了 stage0，实际是 qlmc -> 声明过期（stale_decl）
    o = judge([row("tests/bad/b.qma", 0, "", 2, "只有 qlmc 拒")], {},
              {"tests/bad/b.qma": ("stage0", "理由")})
    expect("声明侧写错 -> stale_decl 红", len(o["stale_decl"]) == 1, o)

    # (3) 声明了单侧，但两侧已经都拒绝 -> 棘轮红
    o = judge([row("tests/bad/b.qma", 1, "同文", 2, "同文")], {},
              {"tests/bad/b.qma": ("stage0", "理由")})
    expect("声明已不成立(BOTH_REJECT) -> stale_decl 红",
           any(x[2] == "BOTH_REJECT" for x in o["stale_decl"]), o)

    # (3) 声明了单侧，但夹具已经不存在 -> 棘轮红（MISSING）
    o = judge([], {}, {"tests/bad/gone.qma": ("stage0", "理由")})
    expect("声明条目对应夹具消失 -> stale_decl 红",
           any(x[2] == "MISSING" for x in o["stale_decl"]), o)

    # (3) 登记了两侧同文，但夹具消失 -> 棘轮红（stale_reg MISSING）
    o = judge([], {"tests/bad/gone.qma": "gone"}, {})
    expect("登记条目对应夹具消失 -> stale_reg 红",
           any(x[1] == "MISSING" for x in o["stale_reg"]), o)

    # 两侧都能编过 -> 失效样本，必须红（stale0）
    o = judge([row("tests/bad/d.qma", 0, "", 0, "")], {}, {})
    expect("两侧都能编过 -> stale0 红", len(o["stale0"]) == 1, o)

    # 超时 -> 必须红（broken），不能被当成"编不过"放过
    o = judge([row("tests/bad/e.qma", "TIMEOUT", "超时", 2, "")], {}, {})
    expect("编译超时 -> broken 红", len(o["broken"]) == 1, o)

    # 干净输入 -> 全绿
    o = judge([row("tests/bad/f.qma", 1, "错", 2, "错"),
               row("tests/bad/g.qma", 1, "只 s0", 0, "")],
              {"tests/bad/f.qma": "f"},
              {"tests/bad/g.qma": ("stage0", "理由")})
    expect("干净输入 -> 不红",
           not any(o[k] for k in ("stale0", "broken", "unreg", "undeclared",
                                  "stale_decl", "stale_reg")), o)

    # ---- v5.72（R7-b）：`norm()` 的多层前缀口径 ----
    #
    # 这一组是**判据修正**的自测：原口径（剥一层）会把逐字相同的诊断判成
    # 不同文 —— 那是本门禁历史上最大的假红来源（`substr_utf8_cut` 因此
    # 从来没进过 NEGATIVE_BOTH_SIDES）。同时钉住"不能剥过头"：
    # 正文里的 `error: ` / `qlmc: ` 只有在**开头**才算前缀。
    s0 = norm("[qlm] config x\n[qlm] 编译错误：line 7: 括号没有闭合（缺少与之配对的右括号）")
    q2 = norm("error: qlmc: line 7: 括号没有闭合（缺少与之配对的右括号）")
    expect("两层前缀（error: + qlmc:）与 stage-0 一层前缀剥完同文",
           s0 == q2 == "line 7: 括号没有闭合（缺少与之配对的右括号）", (s0, q2))

    q1 = norm("error: line 7: 括号没有闭合（缺少与之配对的右括号）")
    expect("一层前缀（error:）也剥到同一正文", q1 == s0, (q1, s0))

    keep = norm("error: 请把 error: 当成正文：不能被吞")
    expect("只剥开头的前缀，正文中间的 `error: ` 不动",
           keep == "请把 error: 当成正文：不能被吞", keep)

    keep2 = norm("error: note: 这是正文里的 note: ")
    expect("不剥白名单之外的 `note: `（不用宽松正则）",
           keep2 == "note: 这是正文里的 note:", keep2)

    # 与 qlmc_test.neg_msg_body 同口径（那边是复制品，这里对拍防漂移）
    # 判据：把 `DIAG_PREFIXES` 的每一项当**字面量**去那边找。不猜"哪些字符串
    # 像前缀"（那会把 docstring 也算进去，也会漏掉 `[qlm] 编译错误:` 这种
    # 不带全角冒号的变体，因为它不以空格结尾）。
    try:
        with open(TEST_SCRIPT, encoding="utf-8") as f:
            tree = ast.parse(f.read())
        fn = next(n for n in tree.body
                  if isinstance(n, ast.FunctionDef) and n.name == "neg_msg_body")
        lits = {n.value for n in ast.walk(fn)
                if isinstance(n, ast.Constant) and isinstance(n.value, str)}
        missing = [p for p in DIAG_PREFIXES if p not in lits]
        expect("qlmc_test.neg_msg_body 的白名单与 check_bad 一致",
               not missing, f"缺 {missing}")
    except (OSError, StopIteration, SyntaxError) as exc:
        expect("qlmc_test.neg_msg_body 的白名单与 check_bad 一致", False, exc)

    print(f"=== 自测：PASS={ok} FAIL={bad} ===")
    return 0 if bad == 0 else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--jobs", type=int, default=min(8, os.cpu_count() or 4))
    ap.add_argument("--stage0-only", action="store_true",
                    help="只跑 stage-0（v5.6 之前的旧行为，不做两侧判据）")
    ap.add_argument("--self-test", action="store_true",
                    help="伪造九类负向用例回归，验证判定规则本身会红")
    args = ap.parse_args()

    if args.self_test:
        return self_test()

    items = collect()
    both_sides = load_both_sides()
    print(f"扫描 {len(items)} 个负向用例（tests/bad/）…")
    with ThreadPoolExecutor(max_workers=args.jobs) as ex:
        results = list(ex.map(probe, items))

    if args.verbose:
        for nm, rel, rc0, msg0, rc1, msg1 in results:
            flag = "编过了!!" if rc0 == 0 else "ok"
            print(f"  [{flag:8}] {nm:32} s0={rc0} {msg0[:60]}")
            if rc1 is not None:
                print(f"  [{'':8}] {'':32} q ={rc1} {msg1[:60]}")

    out = judge(results, both_sides, SINGLE_SIDE_KNOWN, args.stage0_only)
    stale0, broken = out["stale0"], out["broken"]
    unreg, undeclared = out["unreg"], out["undeclared"]
    stale_decl, stale_reg = out["stale_decl"], out["stale_reg"]
    two_sided = out["two_sided"]

    print("-" * 56)
    rc = 0
    if stale0:
        rc = 1
        print(f"FAIL：{len(stale0)} 个负向用例**能被两个编译器都编过**"
              f"（特性已落地，应该删掉或改成正向用例）：")
        for nm, m0, m1 in stale0:
            print(f"  - tests/bad/{nm}  | {m0[:70]}")
    if broken:
        rc = 1
        print(f"FAIL：{len(broken)} 个用例编译超时（不是编不过，是卡住了）：")
        for nm, msg in broken:
            print(f"  - tests/bad/{nm}  | {msg[:70]}")
    if unreg:
        rc = 1
        print(f"FAIL：{len(unreg)} 个用例**两侧都拒绝且正文逐字相同**，"
              f"却没登记进 tests/qlmc_test.py 的 NEGATIVE_BOTH_SIDES：")
        for rel, msg in unreg:
            print(f"  - {rel}  | {msg[:70]}")
        print("      → 这就是「每加一条语言级检查都必须补一条」的强制点。")
    if undeclared:
        rc = 1
        print(f"FAIL：{len(undeclared)} 个用例**只有一侧拒绝**，却没在 "
              f"SINGLE_SIDE_KNOWN 里声明：")
        for rel, side, msg in undeclared:
            print(f"  - {rel}  | 只有 {side} 拒绝 | {msg[:60]}")
        print("      → 只在一侧实现语言级检查 = v5.0 那个 bug 的形状，"
              "必须显式记账。")
    if stale_decl:
        rc = 1
        print(f"FAIL：{len(stale_decl)} 条 SINGLE_SIDE_KNOWN 声明已失效"
              f"（棘轮：修好就删条目）：")
        for rel, want, got in stale_decl:
            print(f"  - {rel}  | 声明={want} 实际={got}")
    if stale_reg:
        rc = 1
        print(f"FAIL：{len(stale_reg)} 条 NEGATIVE_BOTH_SIDES 登记已失效"
              f"（棘轮：修好/改措辞就删条目）：")
        for rel, m0, m1 in stale_reg:
            print(f"  - {rel}\n      stage0={m0[:70]!r}\n      qlmc  ={m1[:70]!r}")
    if rc:
        return rc

    n_two = len(both_sides)
    if two_sided:
        print(f"PASS：{len(items)} 个负向用例全部在两侧按预期编不过"
              f"（其中 {n_two} 个两侧正文逐字相同，已登记 NEGATIVE_BOTH_SIDES；"
              f"{len(SINGLE_SIDE_KNOWN)} 个已知单侧分叉）")
    else:
        print(f"PASS：{len(items)} 个负向用例在 stage-0 上全部按预期编不过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
