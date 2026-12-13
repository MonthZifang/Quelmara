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

**默认档不跑测试**，因为它要能在每次提交/CI 里无条件执行；真要防"代码变了、
快照没变"必须用 `--run-fast`，或者由跑过全量套件的 CI job 产出新 JSON 后
执行 `gen_status_doc.py --check --from-json <artifact>`（见 06-status §1.1）。

## 退出码

0 = 一致 / 1 = 漂移或套件 FAIL / 2 = 标记缺失或结果文件缺失。
"""
import argparse
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
GEN = os.path.join(ROOT, "tools", "dev", "gen_status_doc.py")


def main():
    ap = argparse.ArgumentParser(description="06-status 机器生成区块漂移门禁")
    ap.add_argument("--run-fast", action="store_true",
                    help="重跑 fast 档套件再比（约 40 s；默认只比结果 JSON）")
    ap.add_argument("--from-json", metavar="PATH",
                    help="用指定的结果 JSON 比（CI artifact 场景）")
    ap.add_argument("--partial", action="store_true",
                    help="只校验 --from-json 里出现的套件（CI 分 job 产 artifact 时用）")
    args = ap.parse_args()

    cmd = [sys.executable, GEN, "--check"]
    if args.run_fast:
        cmd += ["--run", "--tier", "fast"]
    if args.from_json:
        cmd += ["--from-json", args.from_json]
    if args.partial:
        cmd += ["--partial"]

    r = subprocess.run(cmd, cwd=ROOT)
    if r.returncode == 0:
        mode = "重跑 fast 档" if args.run_fast else "结构档"
        print(f"PASS：check_status_doc（{mode}）—— 06-status 机器生成区块无漂移")
    else:
        print("FAIL：check_status_doc —— 先运行 "
              "python tools/dev/gen_status_doc.py 重新生成", file=sys.stderr)
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())
