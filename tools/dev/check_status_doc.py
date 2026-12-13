#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""门禁：`docs/06-status.md` 的机器生成区块必须与采集结果一致（v4.313）。

## 为什么存在

`06-status.md` 是"全部实测数字的唯一出处"，但它的表长期靠手抄。v4.313 把
能由命令复现的部分改成生成物（`tools/dev/gen_status_doc.py`），本脚本是
它的门禁入口，风格与 `check_names.py` / `check_cases.py` 一致。

## 两档

| 档 | 命令 | 耗时 | 查什么 |
|---|---|---|---|
| 默认（结构档） | `python tools/dev/check_status_doc.py` | < 0.1 s | 文档区块 ↔ `docs/status-results.json` 是否逐字一致（防手改 / 防只改了一边） |
| `--run-fast`（漂移档） | `python tools/dev/check_status_doc.py --run-fast` | 约 40 s | 真的重跑 fast 档套件，再比数字（防结果 JSON 过期） |
| 自测 | `python tools/dev/check_status_doc.py --self-test` | 约 1 s | 改一份结果 JSON 里的数字，验证门禁真的会红 |

**默认档不跑测试**，因为它要能在每次提交/CI 里无条件执行；真要防"代码变了、
快照没变"必须用 `--run-fast`，或者由跑过全量套件的 CI job 产出新 JSON 后
执行 `gen_status_doc.py --check --from-json <artifact>`（见 06-status §1.1）。

## 退出码

0 = 一致 / 1 = 漂移或套件 FAIL / 2 = 标记缺失或结果文件缺失。
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GEN = os.path.join(ROOT, "tools", "dev", "gen_status_doc.py")
RESULTS = os.path.join(ROOT, "docs", "status-results.json")


def _gen(json_path=None, extra=()):
    """跑一次生成器的 --check，返回 CompletedProcess（捕获输出）。"""
    cmd = [sys.executable, GEN, "--check"]
    if json_path:
        cmd += ["--from-json", json_path]
    cmd += list(extra)
    return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)


def self_test():
    """门禁自己也要被门禁：改一份结果 JSON，必须真的漂移。

    旧门禁只被"正常跑绿"证明过，没有任何东西证明它**能红**。这里用
    `--from-json` 复制一份真实结果、只改一个会被渲染的数字，再跑一次；
    基线副本必须绿、篡改副本必须红。样本写在 build/dev/，跑完即删。
    """
    print("=== check_status_doc 自测（伪造漂移）===")
    ok = bad = 0

    def expect(tag, cond, detail=""):
        nonlocal ok, bad
        if cond:
            ok += 1
            print(f"  [PASS] {tag}")
        else:
            bad += 1
            print(f"  [FAIL] {tag}：{detail}")

    dev_dir = os.path.join(ROOT, "build", "dev")
    os.makedirs(dev_dir, exist_ok=True)
    base = tempfile.mkdtemp(prefix="status_selftest_", dir=dev_dir)
    try:
        with open(RESULTS, encoding="utf-8") as f:
            data = json.load(f)
        suites = data.get("suites") or {}
        if "lexdiff" not in suites or "pass" not in (suites["lexdiff"].get("metrics") or {}):
            print("  [FAIL] 结果 JSON 里没有 lexdiff.metrics.pass，自测锚点失效")
            return 1

        copy = os.path.join(base, "status-results.json")
        with open(copy, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)

        r = _gen(copy)
        expect("未篡改副本 PASS", r.returncode == 0,
               f"rc={r.returncode}\n{r.stdout}{r.stderr}")

        data["suites"]["lexdiff"]["metrics"]["pass"] += 1
        with open(copy, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        r = _gen(copy)
        expect("数字篡改后 FAIL", r.returncode != 0,
               f"rc={r.returncode}（门禁没红）\n{r.stdout}{r.stderr}")
    finally:
        shutil.rmtree(base, ignore_errors=True)

    print(f"=== 自测：PASS={ok} FAIL={bad} ===")
    return 0 if bad == 0 else 1


def main():
    ap = argparse.ArgumentParser(description="06-status 机器生成区块漂移门禁")
    ap.add_argument("--run-fast", action="store_true",
                    help="重跑 fast 档套件再比（约 40 s；默认只比结果 JSON）")
    ap.add_argument("--from-json", metavar="PATH",
                    help="用指定的结果 JSON 比（CI artifact 场景）")
    ap.add_argument("--partial", action="store_true",
                    help="只校验 --from-json 里出现的套件（CI 分 job 产 artifact 时用）")
    ap.add_argument("--self-test", action="store_true",
                    help="伪造漂移自测：改结果 JSON 里的数字，必须报红")
    args = ap.parse_args()

    if args.self_test:
        return self_test()

    extra = []
    if args.run_fast:
        extra += ["--run", "--tier", "fast"]
    if args.partial:
        extra += ["--partial"]

    r = _gen(args.from_json, extra)
    out = r.stdout + r.stderr
    print(out, end="")
    if r.returncode == 0:
        mode = "重跑 fast 档" if args.run_fast else "结构档"
        print(f"PASS：check_status_doc（{mode}）—— 06-status 机器生成区块无漂移")
    else:
        print("FAIL：check_status_doc —— 先运行 "
              "python tools/dev/gen_status_doc.py 重新生成", file=sys.stderr)
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())
