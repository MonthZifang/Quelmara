#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""std ELF lib 覆盖门禁：65 个标准库模块的 `--target elf -lib` 回归保护。

## 为什么需要这个（v5.24 实测，本轮落地）

`docs/BACKLOG.md` 的 A-ports 有 74 项，v5.24 逐条实测 `--target elf -lib`：
**60 可编 / 14 失败**。失败的 14 个里 11 个是 PRE-A 的 `@ffi` 闭包（fs /
http / httpc_net / kv / logfile / net/reactor / park / rand_cs / sse /
tls_net / ws），另外 3 个是 f64 / math（ELF 无运行时 strtod）与 net/udp6
（无 ELF 后端）。**ELF-strtod 分支起 f64 / math 已能编**（手写 `__fparse`，
`docs/07-gaps.md` §4.6b）→ 必过档升到 62、已知不支持降到 12。
**v5.57（std-red）起 65 / 13**：4 个 gfx 模块此前既不在必过也不在已知
不支持（未分类 = 红），实测 `std/gfx`、`std/gfx_elf`、`std/x11` 都能编
（11918 / 42638 / 18986 B），只有 `std/gfx_win` 是 rc=2（ELF 目标 IAT
槽 48，win32/GDI 后端只在 PE 可用）→ 前三个进取必过、`std/gfx_win`
进已知不支持，见 `docs/reports/STD-RED-REPORT.md`。

**逐条在 BACKLOG 里标 ✅ 是不够的**：那只证明"文档提交那一刻是绿的"，
60 个模块此后没有任何回归保护，SHA 也只能指向文档提交的绿格。本门禁把
65 个模块变成**一条可执行、可棘轮的判据**：

* 必过档（65）：`rc=0` **且** 有产物（非空 + ELF 魔数）。任何回归直接红，
  `--max-gap` **不放行**必过回归 —— 棘轮下限不许用"已知缺口"预算掩盖。
* 已知不支持档（13）：必须仍在本文件显式声明，并写清原因；名单过期
  （实际编过了）也是红 —— 否则该模块的回归会藏在"已声明失败"里。
* 其他（未分类）：红。新加 std 模块必须显式归入两档之一。

## 棘轮（照 `check_cases --strict --max-gap` 的成功模式）

```bash
python3 tools/dev/check_std_elf_lib.py --self-test      # 伪造回归，验证判定逻辑
python3 tools/dev/check_std_elf_lib.py                  # 默认：必过回归/分档完整性
python3 tools/dev/check_std_elf_lib.py --strict --max-gap 13   # CI：只拦新增缺口
python3 tools/dev/check_std_elf_lib.py --report         # 只报不红（人工/日志）
python3 tools/dev/check_std_elf_lib.py -v               # 逐模块列 rc/产物
```

* 默认口径：必过回归 + 分档完整性判红；已声明的 13 个已知不支持不红。
* `--strict`：已知不支持也算缺口；`--max-gap 13` 放行现有 13 个（棘轮），
  新增到 14 个就红。**必过回归不受 `--max-gap` 保护，永远红。**
* `--report`：退出码 0，只报；工具自身无法开工（缺 qlmc/wine/std）仍是 2。

## 编译器（不冷编）

默认 `build/qlmc.exe`。**主树这个二进制可能是 v4.260 陈旧产物**，判红时
先确认编译器不是陈旧的（输出里会提示）。PE 产物在 Linux 上自动经 wine；
`--qlmc` 可指向任意新构建（本文件也接受 `.py`，供 `--self-test` 的假编译器用）。

退出码：0 = 通过 / `--report` 完成；1 = 有失败项；2 = 工具自身无法开工。
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from collections import OrderedDict

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STD_DIR = os.path.join(ROOT, "std")
DEFAULT_QLMC = os.path.join(ROOT, "build", "qlmc.exe")
ELF_MAGIC = b"\x7fELF"
COMPILE_TIMEOUT = 60.0

# 棘轮下限：v5.24 实测 60 个可编；ELF-strtod 分支起 62（+ std/f64、std/math）；
# v5.57（std-red）起 65（+ std/gfx、std/gfx_elf、std/x11 —— 三个 gfx 模块
# 原本"未分档"而是实际能编，实测 rc=0 + ELF 魔数，见 docs/reports/STD-RED-REPORT.md）。
# **只许升不许降**；降了就是分档完整性错误。
REQUIRED_FLOOR = 65

# --------------------------------------------------------------------------
# 分档名单（v5.57 逐条实测：78 个模块 = 65 可编 / 13 失败）
#
# 改这张表 = 改棘轮基线：CI 的 `--max-gap` 必须同步改，并在提交信息里写
# 为什么。已知不支持档升级成必过时，两边一起移（否则 stale-known 会红）。
# --------------------------------------------------------------------------

# 必过（65）：rc=0 + 产物非空 + ELF 魔数。任何一项不满足 = 回归。
REQUIRED = (
    "std/aes.qma",
    "std/b64.qma",
    "std/blake2b.qma",
    "std/cli.qma",
    "std/cookie.qma",
    "std/core.qma",
    "std/crc64.qma",
    "std/csv.qma",
    "std/deque.qma",
    "std/ds.qma",
    "std/f64.qma",
    "std/gen.qma",
    "std/gfx.qma",
    "std/gfx_elf.qma",
    "std/gzip.qma",
    "std/hash.qma",
    "std/hex.qma",
    "std/http_chunk.qma",
    "std/httpc.qma",
    "std/httpdate.qma",
    "std/json.qma",
    "std/log.qma",
    "std/lru.qma",
    "std/math.qma",
    "std/md5.qma",
    "std/mem.qma",
    "std/mime.qma",
    "std/multipart.qma",
    "std/net.qma",
    "std/net/addr.qma",
    "std/net/core.qma",
    "std/net/dns.qma",
    "std/net/reactor_linux.qma",
    "std/net/udp.qma",
    "std/p256.qma",
    "std/p384.qma",
    "std/park_linux.qma",
    "std/path.qma",
    "std/rand.qma",
    "std/regex.qma",
    "std/region.qma",
    "std/router.qma",
    "std/rsa.qma",
    "std/serialize.qma",
    "std/session.qma",
    "std/set.qma",
    "std/sha1.qma",
    "std/sha256.qma",
    "std/sha512.qma",
    "std/sort.qma",
    "std/staticfile.qma",
    "std/str.qma",
    "std/sync.qma",
    "std/time.qma",
    "std/timer.qma",
    "std/tls13.qma",
    "std/tls_client.qma",
    "std/ucore.qma",
    "std/url.qma",
    "std/utf8.qma",
    "std/uuid.qma",
    "std/x11.qma",
    "std/x25519.qma",
    "std/x509.qma",
    "std/x509roots.qma",
)

GROUP_PRE_A = "PRE-A"
GROUP_UDP6 = "UDP6"
GROUP_WIN32 = "WIN32"

# 已知不支持（13）：必须仍在显式名单里 + 写原因；实际编过 = 名单过期（红）。
# PRE-A 的 11 个是 `@ffi` 闭包：ELF 后端在编译期就报 IAT 槽 38/48，
# UNIX 上必须先解 PRE-A（见 docs/BACKLOG.md §2）。
KNOWN_UNSUPPORTED = OrderedDict([
    ("std/fs.qma", (GROUP_PRE_A,
                    "依赖 @ffi 闭包（ELF IAT 槽 38）；UNIX 需先解 PRE-A")),
    ("std/gfx_win.qma", (GROUP_WIN32,
                         "win32/GDI 图形后端（@ffi user32+gdi32），ELF 目标"
                         " IAT 槽 48；只有 --target pe 可用（elf/arm64 走"
                         " std/gfx_elf）")),
    ("std/http.qma", (GROUP_PRE_A,
                      "依赖 @ffi 闭包（ELF IAT 槽 48）；UNIX 需先解 PRE-A")),
    ("std/httpc_net.qma", (GROUP_PRE_A,
                           "依赖 @ffi 闭包（ELF IAT 槽 38）；UNIX 需先解 PRE-A")),
    ("std/kv.qma", (GROUP_PRE_A,
                    "依赖 @ffi 闭包（ELF IAT 槽 38）；UNIX 需先解 PRE-A")),
    ("std/logfile.qma", (GROUP_PRE_A,
                         "依赖 @ffi 闭包（ELF IAT 槽 38）；UNIX 需先解 PRE-A")),
    ("std/net/reactor.qma", (GROUP_PRE_A,
                             "依赖 @ffi 闭包（ELF IAT 槽 48）；UNIX 需先解 PRE-A")),
    ("std/net/udp6.qma", (GROUP_UDP6,
                          "udp_*6 系列未实现 ELF 后端（v4.322 只补了 IPv4 UDP）")),
    ("std/park.qma", (GROUP_PRE_A,
                      "依赖 @ffi 闭包（ELF IAT 槽 38）；UNIX 需先解 PRE-A")),
    ("std/rand_cs.qma", (GROUP_PRE_A,
                         "依赖 @ffi 闭包（ELF IAT 槽 38）；UNIX 需先解 PRE-A")),
    ("std/sse.qma", (GROUP_PRE_A,
                     "依赖 @ffi 闭包（ELF IAT 槽 48）；UNIX 需先解 PRE-A")),
    ("std/tls_net.qma", (GROUP_PRE_A,
                         "依赖 @ffi 闭包（ELF IAT 槽 38）；UNIX 需先解 PRE-A")),
    ("std/ws.qma", (GROUP_PRE_A,
                    "依赖 @ffi 闭包（ELF IAT 槽 48）；UNIX 需先解 PRE-A")),
])

GROUP_LABEL = {
    GROUP_PRE_A: "PRE-A：@ffi 闭包（11 个；UNIX 需先解 PRE-A）",
    GROUP_UDP6: "udp6（1 个；无 ELF 后端）",
    GROUP_WIN32: "win32（1 个；只有 PE 后端）",
}

TIER_LABEL = {
    "required": "必过",
    "known": "已知不支持",
    "unknown": "未分类",
}

INTEGRITY_LABEL = {
    "unclassified": "未分类模块（新模块必须显式分档）",
    "missing-file": "声明了但文件不存在（声明过期或路径写错）",
    "stale-known": "已知不支持但实际编过（应升级到必过，否则回归无保护）",
    "floor": "棘轮下限被缩小",
}


# --------------------------------------------------------------------------
# 扫描与编译
# --------------------------------------------------------------------------
def rel_std(path, root=ROOT):
    return os.path.relpath(path, root).replace(os.sep, "/")


def discover(root=ROOT):
    """std/ 下全部 `.qma`（相对 root 的 posix 路径，已排序）。"""
    std_dir = os.path.join(root, "std")
    out = []
    for base, dirs, names in os.walk(std_dir):
        dirs.sort()
        for name in sorted(names):
            if name.endswith(".qma"):
                out.append(rel_std(os.path.join(base, name), root))
    return out


def is_pe(path):
    try:
        with open(path, "rb") as fh:
            return fh.read(2) == b"MZ"
    except OSError:
        return False


def make_runner(qlmc, platform=None):
    """返回 (argv 前缀, 错误)。PE 在非 Windows 上必须经 wine（与 diff_sweep 同口径）。"""
    platform = sys.platform if platform is None else platform
    if qlmc.endswith(".py"):
        return [sys.executable, qlmc], None
    if is_pe(qlmc):
        if platform.startswith("win"):
            return [qlmc], None
        wine = shutil.which("wine") or shutil.which("wine64")
        if not wine:
            return None, "PE 编译器需要 wine，但 PATH 里没有 wine/wine64"
        return [wine, qlmc], None
    return [qlmc], None


def artifact_state(path):
    """产物判据：存在 + 非空 + ELF 魔数。返回 (ok, size, detail)。"""
    if not os.path.isfile(path):
        return False, 0, "无产物"
    size = os.path.getsize(path)
    if size <= 0:
        return False, 0, "产物为空（0 B）"
    try:
        with open(path, "rb") as fh:
            magic = fh.read(4)
    except OSError as exc:
        return False, size, "产物读不了：%s" % exc
    if magic != ELF_MAGIC:
        return False, size, "产物不是 ELF（魔数 %r）" % magic
    return True, size, ""


def out_name(rel):
    name = rel
    if name.startswith("std/"):
        name = name[len("std/"):]
    if name.endswith(".qma"):
        name = name[:-len(".qma")]
    return name.replace("/", "_") + ".bin"


def compile_one(root, runner, rel, out, timeout=COMPILE_TIMEOUT):
    """编一个模块。先删旧产物，否则上一次的产物会掩盖"这次没产出"。"""
    try:
        os.unlink(out)
    except OSError:
        pass
    argv = list(runner) + ["build", rel, "--target", "elf", "-lib", "-o", out]
    env = dict(os.environ)
    env.setdefault("WINEDEBUG", "-all")
    try:
        proc = subprocess.run(argv, cwd=root, capture_output=True,
                              timeout=timeout, env=env)
        rc = proc.returncode
        stderr = proc.stderr.decode("utf-8", "replace")
        timed_out = False
    except subprocess.TimeoutExpired:
        rc, stderr, timed_out = None, "", True
    except OSError as exc:
        return {"ok": False, "rc": None, "size": 0, "timed_out": False,
                "detail": "无法启动编译器：%s" % exc, "diag": ""}

    ok, size, detail = artifact_state(out)
    if timed_out:
        return {"ok": False, "rc": None, "size": 0, "timed_out": True,
                "detail": "超时（> %.0fs）" % timeout, "diag": ""}
    if rc != 0:
        ok = False
        detail = "rc=%s；%s" % (rc, detail) if detail else "rc=%s" % rc
    elif not ok:
        detail = detail or "无产物"
    diag = ""
    for line in stderr.splitlines():
        line = line.strip()
        if line:
            diag = line
            break
    return {"ok": ok, "rc": rc, "size": size, "timed_out": False,
            "detail": detail, "diag": diag}


# --------------------------------------------------------------------------
# 分档判定（纯函数，供 --self-test 直接验证）
# --------------------------------------------------------------------------
def validate_tables(required, unsupported, groups=None):
    """名单自身不自洽时直接拒绝开工（工具配置错误，比判红更严重）。"""
    groups = GROUP_LABEL if groups is None else groups
    issues = []
    req = list(required)
    if len(set(req)) != len(req):
        issues.append("必过名单有重复项")
    dup = sorted(set(req) & set(unsupported))
    if dup:
        issues.append("同一模块同时出现在必过与已知不支持：" + "、".join(dup))
    for rel, pair in sorted(unsupported.items()):
        group, reason = pair
        if group not in groups:
            issues.append("%s：未知分组 %r" % (rel, group))
        if not reason.strip():
            issues.append("%s：已知不支持但没写原因" % rel)
    return issues


def classify(modules, required, unsupported, required_floor=REQUIRED_FLOOR):
    """把盘上的模块分成三档，并返回分档完整性错误。"""
    on_disk = set(modules)
    integrity = []
    for rel in sorted(set(required) - on_disk):
        integrity.append({"kind": "missing-file", "rel": rel,
                          "detail": "必过名单里声明了，但 std/ 下没有这个文件"})
    for rel in sorted(set(unsupported) - on_disk):
        integrity.append({"kind": "missing-file", "rel": rel,
                          "detail": "已知不支持名单里声明了，但 std/ 下没有这个文件"})
    present_required = len(set(required) & on_disk)
    if present_required < required_floor:
        integrity.append({
            "kind": "floor", "rel": "",
            "detail": "必过名单只有 %d 个在盘，低于下限 %d"
                      "（不许静默缩小棘轮下限）" % (present_required, required_floor)})

    rows = []
    for rel in modules:
        row = {"rel": rel}
        if rel in required:
            row["tier"] = "required"
        elif rel in unsupported:
            row["tier"] = "known"
            row["group"], row["reason"] = unsupported[rel]
        else:
            row["tier"] = "unknown"
            integrity.append({
                "kind": "unclassified", "rel": rel,
                "detail": "未分档：新 std 模块必须显式归入必过或已知不支持"})
        rows.append(row)
    return rows, integrity


def judge(rows):
    """按实际编译结果分回归 / 已声明缺口；名单过期算完整性错误。"""
    regressions = [r for r in rows if r["tier"] == "required" and not r["ok"]]
    stale = [r for r in rows if r["tier"] == "known" and r["ok"]]
    gaps = [r for r in rows if r["tier"] == "known" and not r["ok"]]
    integrity = [{
        "kind": "stale-known", "rel": r["rel"],
        "detail": "声明为已知不支持，实测能编过（应升级到必过）"} for r in stale]
    return regressions, gaps, integrity


def exit_code(n_regressions, n_integrity, n_gaps, strict, report_mode,
              max_gap, fatal=False):
    """纯退出码判定：必过回归/分档完整性永远红；--max-gap 只给已声明缺口做棘轮。"""
    if fatal:
        return 2
    if report_mode:
        return 0
    if n_regressions or n_integrity:
        return 1
    if not strict:
        return 0
    if n_gaps == 0:
        return 0
    if max_gap is not None and n_gaps <= max_gap:
        return 0
    return 1


def scan(root, modules, runner, timeout=COMPILE_TIMEOUT,
         required=None, unsupported=None, required_floor=REQUIRED_FLOOR):
    """跑一遍全部分档并编译；返回结构化结果（report/self-test 共用）。"""
    required = set(REQUIRED if required is None else required)
    unsupported = dict(KNOWN_UNSUPPORTED if unsupported is None else unsupported)
    rows, integrity = classify(modules, required, unsupported, required_floor)
    out_dir = os.path.join(root, "build", "stdelf")
    os.makedirs(out_dir, exist_ok=True)
    for row in rows:
        out = os.path.join(out_dir, out_name(row["rel"]))
        row.update(compile_one(root, runner, row["rel"], out, timeout))
    regressions, gaps, stale_issues = judge(rows)
    integrity.extend(stale_issues)
    return {
        "rows": rows,
        "regressions": regressions,
        "gaps": gaps,
        "integrity": integrity,
        "required": required,
        "unsupported": unsupported,
    }


# --------------------------------------------------------------------------
# 报告
# --------------------------------------------------------------------------
def _group_known(rows):
    out = OrderedDict((key, []) for key in GROUP_LABEL)
    for row in rows:
        out.setdefault(row["group"], []).append(row)
    return [(key, GROUP_LABEL.get(key, key), items)
            for key, items in out.items() if items]


def _print_integrity(items):
    by_kind = OrderedDict()
    for item in items:
        by_kind.setdefault(item["kind"], []).append(item)
    print("\nFAIL（分档完整性）：%d 个" % len(items))
    for kind, group in by_kind.items():
        print("  [%s] %d 个" % (INTEGRITY_LABEL.get(kind, kind), len(group)))
        for item in group:
            rel = item["rel"] or "（名单）"
            print("    - %s：%s" % (rel, item["detail"]))


def report(result, strict, verbose, report_mode, max_gap, qlmc_label, code):
    rows = result["rows"]
    required = [r for r in rows if r["tier"] == "required"]
    known = [r for r in rows if r["tier"] == "known"]
    unknown = [r for r in rows if r["tier"] == "unknown"]
    req_ok = sum(1 for r in required if r["ok"])
    gaps = len(result["gaps"])

    print("ELF 标准库编译门禁（std/**/*.qma）")
    print("  qlmc：%s" % qlmc_label)
    print("  判据：--target elf -lib；rc=0 + 产物非空且 ELF 魔数正确")
    print("  分档：必过（棘轮下限）/ 已知不支持（显式声明+原因）/ 其他 → FAIL")
    print("-" * 68)
    print("扫描：%d 个模块 = 必过 %d + 已知不支持 %d + 未分类 %d"
          % (len(rows), len(required), len(known), len(unknown)))
    print("必过（下限 %d）：%d/%d 通过"
          % (REQUIRED_FLOOR, req_ok, len(required)))
    print("已知不支持（显式声明）：%d 个（仍按预期失败 %d 个）"
          % (len(known), gaps))
    for key, label, items in _group_known(known):
        print("  [%s]" % label)
        for row in items:
            state = "实测能编过（名单过期）" if row["ok"] else "仍失败"
            print("    - %s：%s（%s）" % (row["rel"], row["reason"], state))

    if verbose:
        print()
        print("%-28s%-12s%-6s%10s" % ("模块", "档位", "rc", "产物"))
        for row in rows:
            print("%-28s%-12s%-6s%10d"
                  % (row["rel"], TIER_LABEL[row["tier"]],
                     "-" if row["rc"] is None else row["rc"], row["size"] or 0))

    regressions = result["regressions"]
    if regressions:
        print("\nFAIL（必过回归）：%d 个"
              % len(regressions))
        for row in regressions:
            print("  - %s：%s" % (row["rel"], row["detail"]))
            if row["diag"]:
                print("      %s" % row["diag"])
    if result["integrity"]:
        _print_integrity(result["integrity"])

    if code == 0:
        if report_mode:
            print("\nREPORT：必过 %d/%d；已声明缺口 %d 个（只报不红）"
                  % (req_ok, len(required), gaps))
        elif strict and gaps:
            print("\nPASS：必过 %d/%d；已声明缺口 %d <= 上限 %s"
                  "（棘轮：没有新增缺口）"
                  % (req_ok, len(required), gaps, max_gap))
        else:
            print("\nPASS：必过 %d/%d；已声明缺口 %d 个（名单内有原因）"
                  % (req_ok, len(required), gaps))
    else:
        if regressions:
            print("\nFAIL：必过档有 %d 个回归（--max-gap 不放行必过回归）"
                  % len(regressions))
        if result["integrity"]:
            print("FAIL：分档完整性有 %d 个错误（名单与实际不一致）"
                  % len(result["integrity"]))
        if not regressions and not result["integrity"] and strict and gaps:
            limit = "未设上限" if max_gap is None else "上限 %s" % max_gap
            print("\nFAIL（棘轮）：已声明缺口 %d > %s；"
                  "新增缺口必须先说明或修掉，不能悄悄扩基线"
                  % (gaps, limit))
        if len(regressions) >= 30:
            print("提示：一次红这么多，先确认 build/qlmc.exe 不是主树 v4.260"
                  " 陈旧产物；用 --qlmc 指向新构建的编译器。")


# --------------------------------------------------------------------------
# 自测：伪造四类回归 + 棘轮语义
# --------------------------------------------------------------------------
FAKE_COMPILER = '''#!/usr/bin/env python3
# 自测用的假编译器：按文件名伪造四种编译结果，不依赖真 qlmc / wine。
import os
import sys

args = sys.argv[1:]
try:
    src = args[args.index("build") + 1]
    out = args[args.index("-o") + 1]
except (ValueError, IndexError):
    sys.stderr.write("fake qlmc: 参数不对\\n")
    sys.exit(3)
name = os.path.basename(src)
if "fail" in name:
    sys.stderr.write("fake qlmc: 伪造的编译失败\\n")
    sys.exit(2)
if "noart" in name:
    sys.exit(0)          # rc=0 但不产出：产物判据必须抓到
with open(out, "wb") as fh:
    if "zero" not in name:
        fh.write(b"\\x7fELF" + b"\\x00" * 32)
sys.exit(0)
'''


def _write(path, text):
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _fake_scan(files, required, unsupported, floor):
    """临时树 + 假编译器跑一遍 scan；返回结构化结果。"""
    with tempfile.TemporaryDirectory() as root:
        fake = os.path.join(root, "fake_qlmc.py")
        _write(fake, FAKE_COMPILER)
        for rel in files:
            _write(os.path.join(root, rel), "fn main() -> int { return 0 }\n")
        return scan(root, discover(root), [sys.executable, fake],
                    timeout=30, required=required, unsupported=unsupported,
                    required_floor=floor)


def self_test():
    print("=== check_std_elf_lib 自测（伪造分档/回归/棘轮）===")
    ok = bad = 0

    def expect(tag, cond, detail=""):
        nonlocal ok, bad
        if cond:
            ok += 1
            print("  [PASS] %s" % tag)
        else:
            bad += 1
            print("  [FAIL] %s：%r" % (tag, detail))

    # 1. 真实名单自洽：65 / 13 / 11-1-1。f64 组已随 ELF-strtod 清零删除。
    plain = [r for r in REQUIRED]
    expect("真实名单：必过 65 个", len(plain) == 65, len(plain))
    expect("真实名单：已知不支持 13 个", len(KNOWN_UNSUPPORTED) == 13,
           len(KNOWN_UNSUPPORTED))
    groups = [g for g, _r in KNOWN_UNSUPPORTED.values()]
    expect("真实名单：PRE-A 11 个", groups.count(GROUP_PRE_A) == 11,
           groups.count(GROUP_PRE_A))
    expect("真实名单：udp6 1 个", groups.count(GROUP_UDP6) == 1,
           groups.count(GROUP_UDP6))
    expect("真实名单：win32 1 个", groups.count(GROUP_WIN32) == 1,
           groups.count(GROUP_WIN32))
    expect("真实名单：自洽（无重叠/无空原因）",
           validate_tables(REQUIRED, KNOWN_UNSUPPORTED) == [],
           validate_tables(REQUIRED, KNOWN_UNSUPPORTED))
    expect("真实名单：PRE-A 原因写明需先解 PRE-A",
           all("PRE-A" in reason for group, reason in KNOWN_UNSUPPORTED.values()
               if group == GROUP_PRE_A))

    # 2. 分档表自身错误必须被拒绝（工具配置错误）。
    expect("名单：必过与已知不支持重叠 → 硬错误",
           validate_tables({"std/a.qma"},
                           {"std/a.qma": (GROUP_PRE_A, "x")}) != [])
    expect("名单：已知不支持缺原因 → 硬错误",
           validate_tables(set(), {"std/a.qma": (GROUP_PRE_A, "  ")}) != [])
    expect("名单：未知分组 → 硬错误",
           validate_tables(set(), {"std/a.qma": ("NOPE", "x")}) != [])

    # 3. 端到端：伪造树 + 假编译器。四类伪造回归 + 两类声明错误。
    files = ["std/good.qma", "std/regress_fail.qma", "std/regress_noart.qma",
             "std/regress_zero.qma", "std/gap_fail.qma",
             "std/stale_ok.qma", "std/undeclared.qma"]
    required = {"std/good.qma", "std/regress_fail.qma",
                "std/regress_noart.qma", "std/regress_zero.qma"}
    unsupported = {
        "std/gap_fail.qma": (GROUP_PRE_A, "伪造：已声明的缺口"),
        "std/stale_ok.qma": (GROUP_PRE_A, "伪造：已过期的声明"),
    }
    result = _fake_scan(files, required, unsupported, floor=4)
    tiers = {r["rel"]: r["tier"] for r in result["rows"]}
    regress = {r["rel"] for r in result["regressions"]}
    gaps = {r["rel"] for r in result["gaps"]}
    kinds = {i["kind"] for i in result["integrity"]}

    expect("分档：必过/已知不支持/未分类三档都认得",
           tiers.get("std/good.qma") == "required"
           and tiers.get("std/gap_fail.qma") == "known"
           and tiers.get("std/undeclared.qma") == "unknown", tiers)
    expect("伪造①：必过模块编不过 → 必过回归",
           "std/regress_fail.qma" in regress, regress)
    expect("伪造②：必过模块 rc=0 但无产物 → 必过回归",
           "std/regress_noart.qma" in regress, regress)
    expect("伪造③：必过模块产物为空 → 必过回归",
           "std/regress_zero.qma" in regress, regress)
    detail = {r["rel"]: r["detail"] for r in result["regressions"]}
    expect("产物缺失的诊断写明原因",
           "无产物" in detail.get("std/regress_noart.qma", "")
           and "为空" in detail.get("std/regress_zero.qma", ""), detail)
    expect("伪造④：未分类模块 → 分档完整性错误",
           "std/undeclared.qma" in {i["rel"] for i in result["integrity"]}
           and "unclassified" in kinds, kinds)
    expect("伪造⑤：已知不支持实际编过 → 名单过期",
           "std/stale_ok.qma" in {i["rel"] for i in result["integrity"]}
           and "stale-known" in kinds, kinds)
    expect("已声明且仍失败 → 不算回归，只算缺口",
           gaps == {"std/gap_fail.qma"}
           and not (gaps & regress), (gaps, regress))

    # 4. 退出码 / 棘轮语义（纯函数）。
    n_reg = len(result["regressions"])
    n_int = len(result["integrity"])
    expect("必过回归 + 完整性错误 → 红",
           exit_code(n_reg, n_int, 1, True, False, 99) == 1)
    expect("必过回归不受 --max-gap 保护（99 也红）",
           exit_code(1, 0, 0, True, False, 99) == 1)
    expect("--strict 有已声明缺口、无 --max-gap → 红",
           exit_code(0, 0, 1, True, False, None) == 1)
    expect("--strict --max-gap 1 → 棘轮放行",
           exit_code(0, 0, 1, True, False, 1) == 0)
    expect("--strict --max-gap 0 有缺口 → 红",
           exit_code(0, 0, 1, True, False, 0) == 1)
    expect("默认口径：已声明缺口不红",
           exit_code(0, 0, 1, False, False, None) == 0)
    expect("--report 有回归也退出 0（只报不红）",
           exit_code(1, 1, 1, False, True, None) == 0)
    expect("工具无法开工 → 2",
           exit_code(0, 0, 0, False, False, None, fatal=True) == 2)

    # 5. 干净树端到端：必过全绿 + 1 个已声明缺口 → 棘轮绿。
    clean = _fake_scan(["std/good.qma", "std/gap_fail.qma"],
                       {"std/good.qma"},
                       {"std/gap_fail.qma": (GROUP_PRE_A, "伪造：已声明")},
                       floor=1)
    expect("干净树：无回归/无完整性错误",
           not clean["regressions"] and not clean["integrity"],
           (clean["regressions"], clean["integrity"]))
    expect("干净树：--strict --max-gap 1 全绿",
           exit_code(0, 0, len(clean["gaps"]), True, False, 1) == 0)
    expect("干净树：--strict 收紧到 0 → 红",
           exit_code(0, 0, len(clean["gaps"]), True, False, 0) == 1)

    # 6. 删声明 / 删文件：两种方向都必须被抓。
    missing = _fake_scan(["std/good.qma"], {"std/good.qma", "std/ghost.qma"},
                         {"std/ghost_known.qma": (GROUP_PRE_A, "伪造")},
                         floor=2)
    mkinds = {(i["kind"], i["rel"]) for i in missing["integrity"]}
    expect("伪造⑥：删掉文件但保留声明 → missing-file",
           ("missing-file", "std/ghost.qma") in mkinds
           and ("missing-file", "std/ghost_known.qma") in mkinds, mkinds)
    expect("伪造⑦：必过名单缩到下限以下 → floor",
           ("floor", "") in mkinds, mkinds)
    expect("删声明：盘上有文件但两档都没登记 → unclassified",
           "unclassified" in {i["kind"] for i in result["integrity"]})

    print("=== 自测：PASS=%d FAIL=%d ===" % (ok, bad))
    return 0 if bad == 0 else 1


# --------------------------------------------------------------------------
# 主流程
# --------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(
        description="std ELF lib 覆盖门禁（78 个模块：65 必过 / 13 已知不支持）")
    ap.add_argument("--strict", action="store_true",
                    help="已声明的已知不支持也算缺口；配合 --max-gap 作棘轮")
    ap.add_argument("--report", action="store_true",
                    help="只报不红：打印全部分档与缺口，退出码 0")
    ap.add_argument("--max-gap", type=int, default=None,
                    help="配合 --strict：已声明缺口数不超过 N 时放行（CI 用）；"
                         "必过回归不受它保护")
    ap.add_argument("--qlmc", default=None,
                    help="qlmc 产物路径（默认 build/qlmc.exe；PE 在 Linux 上自动经 wine）")
    ap.add_argument("--root", default=ROOT,
                    help="仓库根（默认本文件上三级；主要给自测/临时树用）")
    ap.add_argument("--timeout", type=float, default=COMPILE_TIMEOUT,
                    help="单个模块编译超时秒数（默认 %.0f）" % COMPILE_TIMEOUT)
    ap.add_argument("-v", "--verbose", action="store_true",
                    help="逐模块列出档位 / rc / 产物大小")
    ap.add_argument("--self-test", action="store_true",
                    help="伪造回归/声明错误/棘轮语义，验证判定逻辑")
    args = ap.parse_args(argv)

    if args.self_test:
        return self_test()

    if args.report and args.strict:
        sys.stderr.write("FAIL：--report 与 --strict 不能同时用（一个不红、一个判红）\n")
        return 2

    root = os.path.abspath(args.root)
    table_issues = validate_tables(REQUIRED, KNOWN_UNSUPPORTED)
    if table_issues:
        sys.stderr.write("FAIL：分档表自身不合法（工具配置错误）\n")
        for issue in table_issues:
            sys.stderr.write("  - %s\n" % issue)
        return 2

    modules = discover(root)
    if not modules:
        sys.stderr.write("FAIL：%s/std/ 下没有任何 .qma 模块\n"
                         % root)
        return 2

    qlmc = args.qlmc or os.path.join(root, "build", "qlmc.exe")
    if not os.path.isabs(qlmc):
        qlmc = os.path.join(root, qlmc)
    if not os.path.isfile(qlmc):
        sys.stderr.write(
            "FAIL：找不到 qlmc：%s\n"
            "  主树 build/qlmc.exe 可能是 v4.260 陈旧产物；先构建/拷贝新编译器：\n"
            "    python tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma "
            "--target win -o build/qlmc.exe\n"
            "  或用 --qlmc <path> 指定现成产物。\n" % qlmc)
        return 2
    runner, err = make_runner(qlmc)
    if err:
        sys.stderr.write("FAIL：%s\n" % err)
        return 2

    result = scan(root, modules, runner, timeout=args.timeout)
    n_reg = len(result["regressions"])
    n_int = len(result["integrity"])
    n_gap = len(result["gaps"])
    code = exit_code(n_reg, n_int, n_gap, args.strict, args.report, args.max_gap)

    label = os.path.relpath(qlmc, root)
    if len(runner) > 1:
        label += "（经 %s）" % os.path.basename(runner[0])
    report(result, args.strict, args.verbose, args.report, args.max_gap,
           label, code)
    return code


if __name__ == "__main__":
    sys.exit(main())
