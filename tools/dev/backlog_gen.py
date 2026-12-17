#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从仓库**真实枚举**生成 `docs/BACKLOG.md`（v5.9 重建 800 项清单）。

## 为什么需要这个

旧的 800 项清单里 489 项是按模板展开的（`第 N 片` / `演练 #N` / `第 N 批`），
真正能执行的对象反而被漏枚举了：

* `tests/*.qma` 实际有 231 个，旧清单只收了 140 个 —— 生成器用了
  `t1*` 前缀（覆盖 `t1/t10..t19/t100..t199`），漏掉 `t3..t9`、`t20..t99`、
  `t200..t203`、`win_*`；
* `std/**/*.qma` 实际 74 个，旧清单写成 73 个，其中 6 个还是**不存在的**
  扁平路径（`std/net_addr`，真实路径是 `std/net/addr.qma`），并漏了
  `std/net/reactor_linux.qma`；
* 内建分派实际 106 个（v5.8 epoll 合并后 +10），旧清单只有 96 个。

本脚本不信任何手写数量：先枚举对象，再算分类，最后才写表。数量对不上就
拒绝生成（`check_counts`）。

## 五元组

每一项必须有：对象、判据（可复制命令）、现状证据（文件:行 / commit）、
依赖（共享前置 ID 或 `—`）、规模（S/M/L）。缺项由
`tools/dev/backlog_status.py` 判红。

## 用法

```bash
python3 tools/dev/backlog_gen.py                 # 只打印统计，不写文件
python3 tools/dev/backlog_gen.py --write         # 写 docs/BACKLOG.md
python3 tools/dev/backlog_gen.py --check         # 重新生成并与现有文件逐字节比
python3 tools/dev/backlog_gen.py --json out.json # 导出结构化快照（调试用）
```

不编译、不跑 `build/qlmc.exe`，只读源码与测试文件。
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DOC = os.path.join(ROOT, "docs", "BACKLOG.md")
OLD_SNAPSHOT = os.path.join(ROOT, "tools", "dev", "backlog-800-archive.md")
OLD_FALLBACK = os.path.join(ROOT, "build", "backlog", "BACKLOG-800.old.md")
GAPS = os.path.join(ROOT, "docs", "07-gaps.md")

# 共享前置：不单独计作清单项，但被依赖列引用。
PREREQ = {
    "PRE-A": "ELF 平台抽象（raw syscall 版 fs / park / net reactor）；"
             "解除前 11 个 `@ffi` 闭包模块无法在 `--target elf` 编译。",
    "PRE-B": "平台夹具基座：wine、loopback、真线程/通道、时钟容差、CPU 特性探测；"
             "解除前网络/线程/文件/时钟类夹具只能 SKIP。",
    "PRE-C": "`build/qlmc.exe`（PE 编译器产物）；E-gate 的 8 个构建/产物门禁需要它。",
    "PRE-D": "vreg 编号控制器（能确定性地移位寄存器编号）；7.64 的潜伏缺陷需要它复现。",
}


def read(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def lines(path):
    return read(path).splitlines()


def esc(cell):
    return str(cell).replace("|", "\\|").replace("\n", " ").strip()


def size_of(n):
    return "S" if n <= 200 else ("M" if n <= 600 else "L")


def code_only(text):
    """去掉 // 行注释，避免把注释里的 `chan` / `connect(` 当成平台依赖。"""
    return "\n".join(re.sub(r"//.*", "", ln) for ln in text.splitlines())


# --------------------------------------------------------------------------
# A-ports：std/**/*.qma
# --------------------------------------------------------------------------
def enum_std():
    files = {}
    for dirpath, _dirs, names in os.walk(os.path.join(ROOT, "std")):
        for name in names:
            if not name.endswith(".qma"):
                continue
            path = os.path.join(dirpath, name)
            rel = "std/" + os.path.relpath(path, os.path.join(ROOT, "std"))[:-4]
            files[rel.replace("\\", "/")] = path

    def imports(path):
        out = set()
        for m in re.findall(r"^\s*import\s+std\.([A-Za-z0-9_.]+)",
                            read(path), re.M):
            out.add("std/" + m.replace(".", "/"))
        return out

    direct = [k for k, p in files.items() if "@ffi(" in read(p)]
    rev = {k: set() for k in files}
    for k, p in files.items():
        for dep in imports(p):
            if dep in rev:
                rev[dep].add(k)
    closure = set(direct)
    stack = list(direct)
    while stack:
        cur = stack.pop()
        for user in rev.get(cur, ()):  # 反向：谁 import 了 cur
            if user not in closure:
                closure.add(user)
                stack.append(user)

    importers = {k: [] for k in files}
    candidates = (glob.glob(os.path.join(ROOT, "tests", "*.qma")) +
                  glob.glob(os.path.join(ROOT, "tests", "selfhost", "*.qma")) +
                  glob.glob(os.path.join(ROOT, "examples", "**", "*.qma"),
                            recursive=True) +
                  glob.glob(os.path.join(ROOT, "fixtures", "**", "*.qma"),
                            recursive=True))
    for p in sorted(set(candidates)):
        relp = os.path.relpath(p, ROOT).replace("\\", "/")
        for dep in imports(p):
            if dep in importers:
                importers[dep].append(relp)
    for k in importers:
        importers[k] = sorted(set(importers[k]))

    doc_lines = lines(os.path.join(ROOT, "docs", "03-stdlib.md"))
    items = []
    for idx, k in enumerate(sorted(files), 1):
        n = len(lines(files[k]))
        anchor = 0
        for i, ln in enumerate(doc_lines, 1):
            if not ln.startswith("|"):
                continue
            cells = [c.strip().strip("`") for c in ln.strip().strip("|").split("|")]
            if cells and cells[0] == k:
                anchor = i
                break
        if not anchor:  # 兜底：正文里的首次提及
            for i, ln in enumerate(doc_lines, 1):
                if k in ln:
                    anchor = i
                    break
        imp = sorted(set(importers[k]))
        evidence = f"{k}.qma:L1-{n}"
        if anchor:
            evidence += f"；docs/03-stdlib.md:L{anchor}"
        if imp:
            evidence += f"；{len(imp)} 个调用方 import（{imp[0]}）"
        else:
            evidence += "；无 tests/examples 调用方（qlmc_coverage BASELINE=72 覆盖编译）"
        items.append({
            "id": "A%02d" % idx,
            "cat": "A-ports",
            "std": k,
            "lines": n,
            "ffi": k in closure,
            "importers": imp,
            "doc_line": anchor,
            "evidence": evidence,
            "size": size_of(n),
        })
    return items


# --------------------------------------------------------------------------
# B-diff：tests/*.qma 中**未注册进 CASES** 的
# --------------------------------------------------------------------------
GATE_FILES = ["tests/qlmc_test.py", "tests/run_win_tests.py", "tests/elf_diff.py",
              "tests/run_native_tests.sh", "tests/run_tests.sh"]
STAGE0_GATES = {"tests/run_native_tests.sh", "tests/run_tests.sh"}
PLATFORM = {
    "net": (r"\b(tcp_[a-z0-9_]+|udp_[a-z0-9_]+|net_config)\b"
            r"|import\s+std\.net\b|\b(connect|listen|accept|send|recv|close_conn)\s*\(",
            "网络/socket"),
    "thread": (r"\b(thread_start|spawn|parfor|chan|select|park|wg_)\b", "线程/通道"),
    "ffi": (r"@ffi\b|\bextern\b", "@ffi/extern"),
    "file": (r"\b(read_text|write_text|file_exists|file_size|fs_mkdir|fs_remove)\b"
             r"|import\s+std\.fs\b", "文件 I/O"),
    "time": (r"\b(now_ns|wall_ms|sleep_ms|timerfd|timer_[a-z]+)\b", "时钟/定时器"),
    "syscall": (r"\bsyscall\s*\(", "syscall"),
}


def enum_diff():
    names = sorted(f for f in os.listdir(os.path.join(ROOT, "tests"))
                   if f.endswith(".qma"))
    gate_files = list(GATE_FILES)
    for f in sorted(os.listdir(os.path.join(ROOT, "tests"))):
        if f.endswith((".py", ".sh")) and "tests/" + f not in gate_files:
            gate_files.append("tests/" + f)
    src = {g: lines(os.path.join(ROOT, g)) for g in gate_files
           if os.path.isfile(os.path.join(ROOT, g))}
    cases = set(re.findall(r'"tests/([A-Za-z0-9_.]+\.qma)"',
                           read(os.path.join(ROOT, "tests", "qlmc_test.py"))))

    def call_name(g, i):
        ln = src[g][i - 1].strip()
        m = re.match(r"([A-Za-z_][A-Za-z0-9_]*)\s*\(", ln)
        if m:
            return m.group(1)
        if ln.startswith(("for ", "(", '"', "'", "[")):
            return "list"
        return "ref"

    rows = []
    for name in names:
        rel = "tests/" + name
        refs = []
        for g in gate_files:
            if g not in src:
                continue
            for i, ln in enumerate(src[g], 1):
                if rel in ln:
                    refs.append({"file": g, "line": i,
                                 "fn": call_name(g, i) if g.endswith(".py") else "sh"})
        body = code_only(read(os.path.join(ROOT, rel)))
        cats = [label for key, (pat, label) in PLATFORM.items()
                if re.search(pat, body)]
        rows.append({
            "name": name, "registered": name in cases, "refs": refs,
            "zero_ref": not refs and name not in cases,
            "platform": bool(cats), "platform_reason": "+".join(cats),
            "lines": len(lines(os.path.join(ROOT, rel))),
        })

    unregistered = [r for r in rows if not r["registered"]]
    items = []
    for idx, r in enumerate(sorted(unregistered, key=lambda x: x["name"]), 1):
        if r["zero_ref"]:
            evidence = "无任何 tests/ 门禁精确路径引用（动态拼接/裸基名不算；见 check_cases --report）"
        else:
            win = [x for x in r["refs"] if x["file"] == "tests/run_win_tests.py"
                   and x["fn"] in ("case_selfcheck", "case_selfcheck_to")]
            if win:
                evidence = (f"tests/run_win_tests.py:L{win[0]['line']}"
                            f"（{win[0]['fn']}，仅 stage-0）")
            else:
                x = r["refs"][0]
                label = {"build": "stage-0 build", "case_output": "stage-0 case_output",
                         "list": "列表/循环引用", "ref": "引用"}.get(x["fn"], x["fn"])
                evidence = f"{x['file']}:L{x['line']}（{label}）"
            if len(r["refs"]) > 1:
                evidence += f" 等 {len(r['refs'])} 处"
        items.append({
            "id": "B%03d" % idx,
            "cat": "B-diff",
            "file": "tests/" + r["name"],
            "lines": r["lines"],
            "platform": r["platform"],
            "platform_reason": r["platform_reason"],
            "evidence": evidence,
            "size": size_of(r["lines"]),
        })
    stats = {
        "total": len(rows),
        "registered": len(rows) - len(unregistered),
        "unregistered": len(unregistered),
        "zero_ref": sum(r["zero_ref"] for r in unregistered),
        "platform": sum(r["platform"] for r in unregistered),
        "registered_names": sorted(r["name"] for r in rows if r["registered"]),
    }
    return items, stats


# --------------------------------------------------------------------------
# C-builtin：qlmc 分派的内建
# --------------------------------------------------------------------------
def enum_builtins():
    sys.path.insert(0, os.path.join(ROOT, "tools", "dev"))
    import check_builtin_arity as cba  # noqa: E402

    src = cba.read_src(cba.QLMC_SRC)
    fns = cba.split_functions(src)
    dispatch = {}
    for fn in cba.DISPATCH_FNS:
        for name in cba.BN_EQ.findall(fns[fn]):
            dispatch.setdefault(name, fn)
    table = set(cba.BN_EQ.findall(fns[cba.TABLE_FN]))
    exempt = set(cba.EXEMPT)

    NET = set("tcp_accept tcp_close tcp_connect tcp_listen tcp_listen6 "
              "tcp_peer_raw tcp_recv tcp_recv_to tcp_send tcp_send_n "
              "tcp_send_n_to udp_bind udp_open udp_open6 udp_recvfrom "
              "udp_recvfrom6 udp_recvfrom6_to udp_recvfrom_to udp_sendto "
              "udp_sendto6 net_config".split())
    FILE = {"file_exists", "file_size", "fs_mkdir", "fs_remove",
            "read_text", "write_text"}
    THREAD_TIME = {"thread_start", "thread_yield", "sleep_ms", "now_ns",
                   "wall_ms", "cores", "spin_hint"}
    SIMD = set("aesenc aesenclast cpu_aes cpu_pclmul pand pclmulqdq por "
               "pshufb pslldq psllq psllw psrldq psrlq psrlw xmm_load "
               "xmm_mov xmm_pxor xmm_store".split())
    EPOLL = set("epoll_create1 epoll_ctl epoll_ev_data epoll_ev_events "
                "epoll_wait eventfd_new eventfd_post eventfd_read "
                "timerfd_new timerfd_settime".split())
    SYSCALL = {"syscall"}

    def group(name):
        if name in NET:
            return "net"
        if name in FILE:
            return "file"
        if name in THREAD_TIME:
            return "thread_time"
        if name in SIMD:
            return "simd"
        if name in EPOLL:
            return "epoll"
        if name in SYSCALL:
            return "syscall"
        return "other"

    all_lines = src.splitlines()
    # 分派函数的真实行区间：证据必须落在分派函数体内，不能取到 arity 表。
    ranges = {}
    for fn in cba.DISPATCH_FNS + [cba.TABLE_FN]:
        start = next((i for i, ln in enumerate(all_lines, 1)
                      if re.match(r"^fn\s+" + re.escape(fn) + r"\s*\(", ln)), 0)
        if not start:
            continue
        end = len(all_lines)
        for j in range(start, len(all_lines)):
            if re.match(r"^fn\s+[A-Za-z_]", all_lines[j]):
                end = j
                break
        ranges[fn] = (start, end)

    def fn_line(fn, name):
        if fn not in ranges:
            return 0
        a0, b0 = ranges[fn]
        for i in range(a0 - 1, b0):
            if f'bn == "{name}"' in all_lines[i]:
                return i + 1
        return 0

    fixture_text = {}
    for dirpath, _dirs, names in os.walk(os.path.join(ROOT, "tests")):
        for name in names:
            if name.endswith(".qma"):
                p = os.path.join(dirpath, name)
                fixture_text[os.path.relpath(p, ROOT).replace("\\", "/")] = read(p)

    items = []
    for idx, name in enumerate(sorted(dispatch), 1):
        dline = fn_line(dispatch[name], name)
        if dispatch[name] == cba.TABLE_FN:
            dline = 0
        tline = fn_line(cba.TABLE_FN, name)
        rel = []
        for path, text in fixture_text.items():
            if re.search(r"\b" + re.escape(name) + r"\b", text):
                rel.append(path)
        rel.sort(key=lambda p: (0 if "/selfhost/" in p else 1, p))
        g = group(name)
        evidence = (f"bootstrap/qlmc/qlmc.qma:L{dline}"
                    f"（{dispatch[name]}）")
        if name in table:
            evidence += f"；arity 表 L{tline}"
        if name in exempt:
            evidence += "；豁免（规则见 check_builtin_arity.py）"
        if rel:
            evidence += f"；夹具 {rel[0]}"
        else:
            evidence += "；无专用夹具"
        items.append({
            "id": "C%03d" % idx,
            "cat": "C-builtin",
            "name": name,
            "dispatch_fn": dispatch[name],
            "qlmc_line": dline,
            "in_table": name in table,
            "exempt": name in exempt,
            "group": g,
            "related": rel[:3],
            "evidence": evidence,
            "size": "L" if g == "simd" else ("M" if g in ("net", "file", "epoll") else "S"),
        })
    groups = {}
    for it in items:
        groups[it["group"]] = groups.get(it["group"], 0) + 1
    stats = {"total": len(items), "table": len(table), "exempt": len(exempt),
             "dispatch_fns": len(dispatch), "groups": groups}
    return items, stats


# --------------------------------------------------------------------------
# D-gaps：07-gaps 的待处理小节
# --------------------------------------------------------------------------
D_RETAIN = {
    "7.25": dict(
        obj="`tools/stage0/` 的 `eprint(<含 sret 聚合调用>)` 寄存器分配",
        crit="`printf 'fn main() {\\n    let x =\\n}\\n' > build/bad_syntax.qma && "
             "python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma "
             "--target win -o build/qlmc_stage1.exe && "
             "build/qlmc_stage1.exe build build/bad_syntax.qma`（期望 rc=2，不是 139）",
        size="M", dep="—"),
    "7.50": dict(
        obj="`now_ns` 缺陷 B：qlmc ELF 后端时钟/堆路径",
        crit="`python3 tools/dev/diff_sweep.py --dir tests/selfhost --only now_ns "
             "--only s91_now_ns_heap --qlmc build/qlmc.exe`",
        size="M", dep="—"),
    "7.52": dict(
        obj="`args()` 返回类型：stage-0 `[]str` vs qlmc `vec[str]`；qlmc 缺 `arg(i)`",
        crit="`python3 tools/dev/diff_sweep.py --dir tests --only args "
             "--qlmc build/qlmc.exe`",
        size="S", dep="—"),
    "7.60": dict(
        obj="`to_int(\"-9223372036854775808\")`：两侧都拒 INT64_MIN",
        crit="`python3 tools/dev/diff_sweep.py --dir tests --only toint "
             "--qlmc build/qlmc.exe`",
        size="S", dep="—"),
    "7.63": dict(
        obj="顶层函数重复定义：两侧诊断不一致",
        crit="`printf 'fn f() {}\\nfn f() {}\\nfn main() {}\\n' > build/dup.qma && "
             "build/qlmc.exe build build/dup.qma --target pe`（两侧同 rc/同诊断）",
        size="S", dep="—"),
    "7.64": dict(
        obj="vreg 编号位移触发的 f64 潜伏缺陷（当前只是被绕开）",
        crit="`python3 tools/dev/diff_sweep.py tests/t148_f64_xmm.qma "
             "--qlmc build/qlmc.exe`（PRE-D 控制器移位编号后仍须 OK）",
        size="M", dep="PRE-D"),
    "7.69": dict(
        obj="空体函数 `fn f() {}` 被当作无体声明，直接调用发假 IAT 槽",
        crit="`printf 'fn f() {}\\nfn main() {\\n    f()\\n}\\n' > build/empty_body.qma && "
             "build/qlmc.exe irdump build/empty_body.qma main --target win`"
             "（期望：不再出现 `CALLIAT`，或编译期显式拒绝）",
        size="M", dep="—"),
    "7.74": dict(
        obj="qlmc 前端能力缺口剩余 11 行（聚合字段、`[]T`/`[N]T`/`chan[T]` 字段、"
            "接口动态分发、闭包、`?`、`option[T]`、多载荷 enum、`arena` 块、"
            "`@derive`+`macro`+`const fn`+泛型 struct；`float` 别名与 `len([N]T)` "
            "已在 v5.59 收口，`map` 字段访问条目已过时）",
        crit="按行起最小探针、两编译器各编一次比 rc + stdout（逐条输出见 "
             "`docs/reports/DEFECTS2-REPORT.md` §5.3）；已收两行的判据是 `tests/qlmc_test.py` 的 "
             "CASES 差分：`tests/pit2_float_alias.qma` / `tests/pit2_len_array.qma`",
        size="L", dep="—"),
}
D_DELETE_REASON = {
    "7.31": ("too_big", "太大：`bench/speed` 三个独立瓶颈方向，需拆分后重入"),
    "7.61": ("obsolete", "已过时：15 行分叉表全部已修或为平台差异（原审计误判“太大”）"),
    "7.68": ("wontfix", "07-gaps 明确“登记，不修”，无可验收产出"),
    "7.70": ("wontfix", "07-gaps 明确“不修”：根因是类型推断本体，超出单项范围"),
    "7.73": ("obsolete", "已收口：7.73.1 由块 2-a 帧槽门禁覆盖（12/12）；"
                         "7.73.2 v5.59 起 A64 跳过整段 x86 运行库发射"
                         "（hello 产物 5578→2581 B）；7.73.3 注释标签已改 v5.45"),
}

# --------------------------------------------------------------------------
# v5.63.1（task-11）：D 类按**本轮实测**覆盖状态与证据（BACKLOG 仍由本生成器
# 重生成，不手改）。键 = 07-gaps 小节号；只覆盖 retained 行的
# status/evidence（必要时 crit）。✅ 的证据里必须带实测 commit 短 SHA
# （backlog_status 要求），❌ 的状态里必须带原因。
# --------------------------------------------------------------------------
D_OVERRIDE = {
    # v5.63.1 task-11 实测（DEFECT-LEDGER-V563.md §5）
    "7.25": dict(
        status="✅",
        evidence="docs/07-gaps.md §7.25；v5.63.1 复核：stage-0 编出的 stage-1 "
                 "对坏语法 rc=2（不是 139）；✅ 429907b7"),
    "7.50": dict(
        status="✅",
        evidence="docs/07-gaps.md §7.50；v4.03 已修 / v5.13 复核；v5.63.1 "
                 "diff_sweep now_ns + s91 四格 OK、0 DIFF（rc=0）；✅ 429907b7"),
    "7.52": dict(
        status="✅",
        evidence="docs/07-gaps.md §7.52；v5.13 已修；v5.63.1 diff_sweep args "
                 "四格 2 OK / 0 DIFF（rc=0）；✅ 429907b7"),
    "7.60": dict(
        status="✅",
        evidence="docs/07-gaps.md §7.60；v5.13 已定档；v5.63.1 diff_sweep "
                 "toint 四格 OK、0 DIFF（rc=0）；✅ 429907b7"),
    "7.63": dict(
        status="⛔ 判据过期（同诊断已成立；rc 口径是两套 CLI 约定：qlmc 2 / stage-0 1）",
        evidence="docs/07-gaps.md §7.63；v5.63.1 实测：两编译器同文 "
                 "`函数重复定义 f`，rc 分别为 2 / 1（不是语义分叉）；429907b7"),
    "7.64": dict(
        status="⬜",
        evidence="docs/07-gaps.md §7.64；v5.63.1 探针 tests/pit_u01_vreg_f64.qma "
                 "在 PE/ELF 都是 4/30/8；仍无最小复现（阻塞 PRE-D）"),
    "7.69": dict(
        status="✅",
        evidence="docs/07-gaps.md §7.69；v5.13 已修；v5.63.1 irdump 空体函数："
                 "CALLIAT=0、CALL=1（不再发假 IAT 槽）；✅ 429907b7"),
    "7.74": dict(
        status="⬜",
        evidence="docs/07-gaps.md §7.74；v5.63.1 逐行探针：11 行仍 qlmc rc=2 "
                 "（逐行诊断见 DEFECT-LEDGER-V563.md §6.7）；float/len/map 字段 3 行已收"),
}


def enum_gaps():
    text = read(GAPS)
    ls = text.splitlines()
    sections = []
    for i, ln in enumerate(ls):
        m = re.match(r"^### (7\.\d+) (.*)$", ln)
        if not m:
            continue
        gid, title = m.group(1), m.group(2)
        if title.startswith("补充"):
            continue  # 同一节的补充说明，不另计一项
        j = i + 1
        while j < len(ls) and not re.match(r"^### ", ls[j]):
            j += 1
        body = "\n".join(ls[i:j])
        done = bool(re.search(r"✅|已修|已收|已定档|已不可复现", title))
        sections.append({"id": gid, "line": i + 1, "title": title,
                         "done": done, "body": body})
    by_id = {s["id"]: s for s in sections}
    retained, deleted = [], []
    for s in sections:
        gid = s["id"]
        if gid in D_RETAIN:
            meta = D_RETAIN[gid]
            retained.append({
                "id": "D%02d" % (len(retained) + 1),
                "cat": "D-gaps", "gap": gid, "obj": meta["obj"],
                "crit": meta["crit"], "size": meta["size"], "dep": meta["dep"],
                "evidence": "docs/07-gaps.md:L%d（%s）" % (
                    s["line"],
                    re.sub(r"\*\*|✅|🟡|`", "", s["title"])[:44].rstrip() + "…"),
            })
        elif gid in D_DELETE_REASON:
            kind, why = D_DELETE_REASON[gid]
            deleted.append({"gap": gid, "kind": kind, "reason": why,
                            "line": s["line"], "title": s["title"]})
        elif s["done"]:
            deleted.append({"gap": gid, "kind": "obsolete",
                            "reason": "07-gaps 该节已 ✅/已修/已定档",
                            "line": s["line"], "title": s["title"]})
        elif re.search(r"🟡|待修|待做|待处理", s["title"]):
            # 仍是开放状态的 gap 却没登记保留 → 必须显式决定，不能静默丢。
            raise SystemExit(f"07-gaps {gid} 仍是开放状态但未分类：{s['title']}；"
                             f"请在 D_RETAIN/D_DELETE_REASON 里显式登记")
        else:
            # 历史上已收口的记录（无 🟡、标题不含“待修”）。
            deleted.append({"gap": gid, "kind": "obsolete",
                            "reason": "07-gaps 历史记录（已修/已定档，无开放状态标记）",
                            "line": s["line"], "title": s["title"]})
    stats = {"sections": len(sections), "retained": len(retained),
             "deleted": len(deleted),
             "deleted_obsolete": sum(1 for d in deleted if d["kind"] == "obsolete"),
             "deleted_too_big": sum(1 for d in deleted if d["kind"] == "too_big"),
             "deleted_wontfix": sum(1 for d in deleted if d["kind"] == "wontfix")}
    return retained, deleted, stats


# --------------------------------------------------------------------------
# E-gate：18 个旧 E-gate 项，剔除 2 个已有自测的过时项
# --------------------------------------------------------------------------
E_GATES = [
    (377, "check_docs", "tools/dev/check_docs.py", "text", "done", "f138a23"),
    (378, "check_names", "tools/dev/check_names.py", "text", "done", "6c99223"),
    (379, "check_origin", "tools/dev/check_origin.py", "text", "done", "3c8abfb"),
    (380, "check_cases", "tools/dev/check_cases.py", "text", "done", "e6174c7"),
    (381, "check_bad", "tools/dev/check_bad.py", "text", "pending", ""),
    (382, "check_builtin_arity", "tools/dev/check_builtin_arity.py", "text", "obsolete", ""),
    (383, "check_op_names", "tools/dev/check_op_names.py", "text", "obsolete", ""),
    (384, "check_static_words", "tools/dev/check_static_words.py", "text", "pending", ""),
    (385, "check_status_doc", "tools/dev/check_status_doc.py", "text", "done", "574f425"),
    (386, "check_type_annot", "tools/dev/check_type_annot.py", "text", "pending", ""),
    (387, "qlmc_coverage", "tools/dev/qlmc_coverage.py", "build", "pending", ""),
    (388, "parallel_j4_gate", "tests/parallel_j4_gate.py", "build", "pending", ""),
    (389, "elf_diff", "tests/elf_diff.py", "build", "pending", ""),
    (390, "lexdiff", "tests/lexdiff.py", "build", "pending", ""),
    (391, "parsediff", "tests/parsediff.py", "build", "pending", ""),
    (392, "irdiff", "tests/irdiff.py", "build", "pending", ""),
    (393, "emitdiff", "tests/emitdiff.py", "build", "pending", ""),
    (394, "bodydiff", "tests/bodydiff.py", "build", "pending", ""),
]

# v5.63.1（task-11）：E 类按**本轮实跑**覆盖状态与证据。
#   status "done"    → 表格渲染 ✅；evidence 必须带实测 commit 短 SHA。
#   status "blocked" → 表格渲染 "❌ <blocked 文案>"（可执行但诊断红/非门禁）。
# 键 = gate 名字（E_GATES 的第 2 列）。
E_OVERRIDE = {
    # v5.63.1 task-11 实测（DEFECT-LEDGER-V563.md §3/§4）
    "check_bad": dict(
        status="done",
        crit="`python3 tools/dev/check_bad.py --self-test && "
             f"python3 tools/dev/check_bad.py`",
        evidence="tools/dev/check_bad.py；`--self-test` 12 通过 / 0 失败 + "
                 "110 个负向用例实跑（0 个单侧分叉）；✅ 429907b7"),
    "check_static_words": dict(
        status="done",
        crit="`python3 tools/dev/check_static_words.py --self-test && "
             f"python3 tools/dev/check_static_words.py`",
        evidence="tools/dev/check_static_words.py；`--self-test` 27 通过 / "
                 "0 失败 + 实跑 std 66 槽与 qlmc 19 个 SW_* 一致；✅ 429907b7"),
    "check_type_annot": dict(
        status="done",
        crit="`python3 tools/dev/check_type_annot.py --self-test && "
             f"python3 tools/dev/check_type_annot.py`",
        evidence="tools/dev/check_type_annot.py；`--self-test` 12 通过 / "
                 "0 失败 + 实跑“会红 0 处”（约 103 s）；✅ 429907b7"),
    "qlmc_coverage": dict(
        status="done",
        crit="`python3 tools/dev/qlmc_coverage.py`（需要 PRE-C 产物 / wine）",
        evidence="tools/dev/qlmc_coverage.py；v5.63.1 实跑 std/ 覆盖率 74/76，"
                 "BASELINE 72→74（只许上调）；✅ 429907b7"),
    "parallel_j4_gate": dict(
        status="done",
        crit="`python3 tests/parallel_j4_gate.py --runs 60`（需要 PRE-C 产物 / wine）",
        evidence="tests/parallel_j4_gate.py；v5.63.1 实跑 60 次 -j4 全部 == -j1 "
                 "参考、-j auto == -j1；✅ 429907b7"),
    "elf_diff": dict(
        status="done",
        crit="`python3 tests/elf_diff.py`（需要 PRE-C 产物 / wine）",
        evidence="tests/elf_diff.py；v5.63.1 实跑 323 通过 / 4 跳过 / 0 失败"
                 "（327 用例）；✅ 429907b7"),
    "lexdiff": dict(
        status="done",
        crit="`python3 tests/lexdiff.py`（需要 PRE-C 产物 / wine）",
        evidence="tests/lexdiff.py；v5.63.1 实跑 604 通过 / 0 失败"
                 "（611 源文件，7 SKIP）；✅ 429907b7"),
    "parsediff": dict(
        status="done",
        crit="`python3 tests/parsediff.py`（需要 PRE-C 产物 / wine）",
        evidence="tests/parsediff.py；v5.63.1 实跑 475 通过 / 0 失败"
                 "（476 源文件）；✅ 429907b7"),
    "irdiff": dict(
        status="done",
        crit="`python3 tests/irdiff.py`（需要 PRE-C 产物 / wine）",
        evidence="tests/irdiff.py；v5.63.1 实跑 188 通过 / 0 失败 / 142 跳过"
                 "（修掉 t184 折叠常量与 a64_fs_io 内核 ABI 两处判据假红）；"
                 "✅ 429907b7"),
    "emitdiff": dict(
        status="done",
        crit="`python3 tests/emitdiff.py`（需要 PRE-C 产物 / wine）",
        evidence="tests/emitdiff.py；v5.63.1 实跑 10 通过 / 0 失败；✅ 429907b7"),
    "bodydiff": dict(
        status="blocked",
        blocked="可执行但诊断红（非门禁；dump 分叉 3887，等 body parser Phase 2）",
        crit="`python3 tests/bodydiff.py`（诊断项，非门禁）",
        evidence="tests/bodydiff.py；v5.63.1 补上 build/_qp.qex 的生成步骤"
                 "（之前无脚本、FileNotFound）；实跑一致 7020 / 分叉 3887；"
                 "DEFECT-LEDGER-V563.md §4.2"),
}


def enum_gates():
    items = []
    for old_id, gate, path, kind, status, sha in E_GATES:
        if status == "obsolete":
            continue
        p = os.path.join(ROOT, path)
        exists = os.path.isfile(p)
        has_self = exists and "--self-test" in read(p)
        if status == "done":
            evidence = f"{path}；`--self-test`；✅ {sha}"
            crit = f"`python3 {path} --self-test && python3 {path}`"
        elif kind == "text":
            crit = f"`python3 {path} --self-test && python3 {path}`（先补 `--self-test`）"
            evidence = f"{path}；" + ("已有 `--self-test`" if has_self
                                      else "**尚无** `--self-test`")
            if not exists:
                evidence = f"{path}；**文件不存在**"
        else:
            crit = f"`python3 {path}`（需要 PRE-C 产物 / wine）"
            evidence = f"{path}；" + ("存在" if exists else "**文件不存在**") + \
                       "；构建/产物门禁"
        items.append({
            "id": "E%02d" % (len(items) + 1), "cat": "E-gate", "old_id": old_id,
            "gate": gate, "path": path, "kind": kind, "status": status,
            "crit": crit, "evidence": evidence, "dep": "PRE-C" if kind == "build" else "—",
            "size": "M" if kind == "build" else "S",
        })
        if gate in E_OVERRIDE:
            items[-1].update(E_OVERRIDE[gate])
    stats = {"total": len(items),
             "done": sum(1 for x in items if x["status"] == "done"),
             "pending": sum(1 for x in items if x["status"] == "pending"),
             "text_pending": sum(1 for x in items
                                 if x["status"] == "pending" and x["kind"] == "text"),
             "build_pending": sum(1 for x in items
                                  if x["status"] == "pending" and x["kind"] == "build")}
    return items, stats


# --------------------------------------------------------------------------
# P0：check_cases 的差分口径缺陷（本轮核实）
# --------------------------------------------------------------------------
def enum_p0():
    return {
        "id": "P0", "cat": "P0",
        "obj": "`tools/dev/check_cases.py` 的 `DIFF_GATES` / `judge()`；"
               "`tests/run_win_tests.py` 的 `case_selfcheck`",
        "crit": "`python3 tools/dev/check_cases.py --self-test`（伪造档："
                "仅被 `run_win_tests.py` 的 `case_selfcheck` 引用的夹具必须判"
                "“仅 stage-0”，不得计入差分档）`&& python3 tools/dev/check_cases.py "
                "--report`（真差分 134/339、零引用 14）`&& python3 "
                "tools/dev/check_cases.py --strict`（205 个真实缺口判红）",
        "evidence": "修复前 `tools/dev/check_cases.py:L70` 把 "
                    "`tests/run_win_tests.py` 列进 `DIFF_GATES`；但 "
                    "`tests/run_win_tests.py:L200-210` 的 `case_selfcheck` 走 "
                    "`build()` → `qlm_pe.transpile_win`"
                    "（`tests/run_win_tests.py:L68`），只编 stage-0，从未调用 "
                    "qlmc。**v5.13 已修（`ce6129e`）**：`DIFF_GATES` 只余 "
                    "`tests/qlmc_test.py` + `tests/elf_diff.py`（派生），扫描覆盖 "
                    "根 231 + selfhost 114",
        "dep": "—", "size": "S", "status": "done",
    }


# --------------------------------------------------------------------------
# 已删除项：从旧 800 行表真实解析
# --------------------------------------------------------------------------
def load_old_rows():
    if os.path.isfile(OLD_SNAPSHOT):
        text = read(OLD_SNAPSHOT)
    elif os.path.isfile(OLD_FALLBACK):
        text = read(OLD_FALLBACK)
    else:
        text = subprocess.run(["git", "-C", ROOT, "show", "2d64924:docs/BACKLOG.md"],
                              capture_output=True, text=True, check=True).stdout
    rows = []
    for ln in text.splitlines():
        p = [x.strip() for x in ln.split("|")]
        if len(p) >= 6 and p[1].isdigit():
            rows.append({"id": int(p[1]), "cat": p[2], "title": p[3],
                         "status": p[4]})
    return rows


def enum_deleted():
    rows = load_old_rows()
    out = []
    for r in rows:
        gid = None
        m = re.search(r"07-gaps (7\.\d+)", r["title"])
        if m:
            gid = m.group(1)
        if 395 <= r["id"] <= 466:
            kind, reason = "template", "“第 N 片”无定义：无切片脚本/章节边界/验收命令"
        elif 467 <= r["id"] <= 545:
            kind, reason = "template", "79 行正文逐字相同，仅序号不同，无独立产出"
        elif 546 <= r["id"] <= 800:
            kind, reason = "template", "“第 N 批”无定义：8 目标 × 32 批是模板循环"
        elif gid == "7.68":
            kind, reason = "wontfix", "07-gaps 明确“登记，不修”"
        elif gid == "7.31":
            kind, reason = "too_big", "太大：bench/speed 三个独立瓶颈方向"
        elif gid == "7.61":
            kind, reason = "obsolete", "已过时：15 行分叉表全部已修/平台差异"
        elif r["status"].startswith("⛔"):
            kind, reason = "obsolete", "旧表 ⛔：主线已覆盖/已修"
        elif r["cat"] == "D-gaps" and gid and gid not in D_RETAIN:
            kind, reason = "obsolete", "07-gaps 该节已 ✅/已修/已定档"
        else:
            continue
        out.append({**r, "kind": kind, "reason": reason, "gap": gid})
    return out, rows


# --------------------------------------------------------------------------
# Markdown
# --------------------------------------------------------------------------
def build_markdown(a, ast, b, bst, c, cst, d, dst, e, est, p0, deleted,
                   old_rows, ddeleted):
    retained_old = len(old_rows) - len(deleted)
    total = len(a) + len(b) + len(c) + len(d) + len(e) + 1
    direct = (sum(1 for x in a if not x["ffi"]) +
              sum(1 for x in b if not x["platform"]) +
              sum(1 for x in c if x["group"] == "other") +
              sum(1 for x in d if x["dep"] == "—") +
              sum(1 for x in e if x["kind"] == "text") + 1)
    prereq = total - direct
    edone = sum(1 for x in e if x["status"] == "done")
    # v5.63.1：D 类也会被本轮实测改成 ✅（D_OVERRIDE），总数要与行状态一致
    # —— META done= 由 backlog_status 逐行核对，漏算会红。
    for x in d:
        if x["gap"] in D_OVERRIDE:
            x.update(D_OVERRIDE[x["gap"]])
    ddone = sum(1 for x in d if str(x.get("status", "")).startswith("✅"))
    done = edone + ddone + (1 if p0.get("status") == "done" else 0)
    by_kind = {}
    for x in deleted:
        by_kind[x["kind"]] = by_kind.get(x["kind"], 0) + 1
    counts = {"total": total, "A": len(a), "B": len(b), "C": len(c),
              "D": len(d), "E": len(e), "P0": 1, "direct": direct,
              "prereq": prereq, "done": done, "deleted": len(deleted),
              "template": by_kind.get("template", 0),
              "obsolete": by_kind.get("obsolete", 0),
              "too_big": by_kind.get("too_big", 0),
              "wontfix": by_kind.get("wontfix", 0)}

    def check_counts():
        # v5.59（收 task-51 的台账红）：这四条原来写成**等号快照**
        # （A==74 / B==200 / C==106 / D==7 / total==404），而它们枚举的是
        # **会动的对象集** —— 夹具注册进 `CASES` 会让 B 变小、新增 `std`
        # 模块或内建会让 A/C 变大、`07-gaps` 保留项会让 D 变化。等号断言
        # 于是在"做对了事"时红：v5.58 实测 A=78 / B=103 / C=109 / D=8 /
        # total=315，`backlog_gen.py --check` 从某次注册起就不可能 PASS
        # （此前一直先撞上 7.73 未分类，所以没暴露）。
        #
        # 改成**单向棘轮**：A/C 只增、B 只减、E 是静态清单、D 与 D_RETAIN
        # 一致。这样"对象在正向演进"不会误报，而"枚举器坏了导致某类突然
        # 归零/暴涨"仍然会红。静态输入（旧 800 表）的计数保持等号。
        assert len(a) >= 74, f"A-ports 不应少于 74（实测 {len(a)}）"
        assert len(b) <= 200, f"B-diff 不应多于 200（实测 {len(b)}）"
        assert len(c) >= 106, f"C-builtin 不应少于 106（实测 {len(c)}）"
        assert len(d) == len(D_RETAIN), (
            f"D-gaps 应等于 D_RETAIN 条目数 {len(D_RETAIN)}（实测 {len(d)}）")
        assert len(e) == 16, f"E-gate 应为 16（实测 {len(e)}）"
        assert total == len(a) + len(b) + len(c) + len(d) + len(e) + 1, (
            f"总项数应与各分类之和不一致（实测 {total}）")
        assert len(deleted) == 489, f"删除应为 489（实测 {len(deleted)}）"
        assert retained_old == 311, f"旧表保留应为 311（实测 {retained_old}）"
        assert by_kind.get("template", 0) == 406, by_kind
        assert by_kind.get("obsolete", 0) == 81, by_kind
        assert by_kind.get("too_big", 0) == 1, by_kind
        assert by_kind.get("wontfix", 0) == 1, by_kind

    check_counts()

    L = []
    add = L.append
    add("# Quelmara 任务清单（真实枚举重建）")
    add("")
    add("> 重建基准：v5.8.0（`ced2cb2`）。原 800 项表冻结在 "
        "[`tools/dev/backlog-800-archive.md`](../tools/dev/backlog-800-archive.md)"
        "（`git show 2d64924:docs/BACKLOG.md`）。")
    add("> 可执行性审计：[`BACKLOG-AUDIT.md`](BACKLOG-AUDIT.md)。")
    add("> 生成脚本：[`tools/dev/backlog_gen.py`](../tools/dev/backlog_gen.py) —— "
        "先枚举对象再写表，数量对不上拒绝生成。")
    add("> 结构门禁：[`tools/dev/backlog_status.py`](../tools/dev/backlog_status.py) —— "
        "总数 / 五元组 / ✅ commit / 去重。")
    add("")
    add("<!-- BACKLOG-META")
    add("total=%d" % counts["total"])
    add("A=%d B=%d C=%d D=%d E=%d P0=1" % (counts["A"], counts["B"],
                                            counts["C"], counts["D"], counts["E"]))
    add("direct=%d prereq=%d done=%d" % (counts["direct"], counts["prereq"],
                                          counts["done"]))
    add("deleted=%d template=%d obsolete=%d too_big=%d wontfix=%d"
        % (counts["deleted"], counts["template"], counts["obsolete"],
           counts["too_big"], counts["wontfix"]))
    add("-->")
    add("")
    add("## 0. 总账")
    add("")
    add("本清单不是“800 删到 311”的同一张表。按审计建议**先删后加**：")
    add("")
    add("- **删**：从旧 800 项移出 489 项（406 模板 / 81 已过时 / 1 太大 / 1 不修），"
        "逐条见 §9。")
    add("- **留**：审计判定的 311 个**对象**全部保留（审计口径 213 可直接执行 + "
        "98 需要前置）；6 个假的 `std/net_*` 路径改成真实路径。")
    add("- **补**：v5.8 的真实枚举补回旧清单漏掉的 92 个对象（B +80 / C +10 / "
        "A +1 / D +1），外加 1 个门禁缺陷（P0）。**这张表每次重新枚举**："
        "夹具注册进 `CASES` 会让 B 变小、新增 `std` 模块/内建会让 A/C 变大、"
        "`07-gaps` 的保留项会让 D 变化 —— v5.59 重新枚举为 "
        "A=%d / B=%d / C=%d / D=%d → **%d 项**。" % (len(a), len(b), len(c),
                                                    len(d), total))
    add("")
    add("| 类别 | 对象来源（真实枚举） | 项数 | 直接可执行 | 需要前置 | 已完成 |")
    add("|---|---|---:|---:|---:|---:|")
    add("| A-ports | `std/**/*.qma` | %d | %d | %d | 0 |"
        % (len(a), sum(1 for x in a if not x["ffi"]),
           sum(1 for x in a if x["ffi"])))
    add("| B-diff | 根 `tests/*.qma` 中未注册进 `CASES` 的 %d 个 | %d | %d | %d | 0 |"
        % (bst["unregistered"], len(b),
           sum(1 for x in b if not x["platform"]),
           sum(1 for x in b if x["platform"])))
    add("| C-builtin | qlmc 分派内建 | %d | %d | %d | 0 |"
        % (len(c), sum(1 for x in c if x["group"] == "other"),
           sum(1 for x in c if x["group"] != "other")))
    add("| D-gaps | `07-gaps.md` 待处理小节 | %d | %d | %d | 0 |"
        % (len(d), sum(1 for x in d if x["dep"] == "—"),
           sum(1 for x in d if x["dep"] != "—")))
    add("| E-gate | 18 个旧门禁项剔除 2 个过时 | %d | %d | %d | %d |"
        % (len(e), sum(1 for x in e if x["kind"] == "text"),
           sum(1 for x in e if x["kind"] == "build"), edone))
    add("| P0 | `check_cases` 差分口径缺陷 | 1 | 1 | 0 | %d |"
        % (1 if p0.get("status") == "done" else 0))
    add("| **合计** | | **%d** | **%d** | **%d** | **%d** |"
        % (total, direct, prereq, done))
    add("")
    add("### 0.1 与审计 311 项的差异")
    add("")
    add("| 来源 | 数量 | 证据 |")
    add("|---|---:|---|")
    add("| 审计保留（213 + 98） | 311 | `docs/BACKLOG-AUDIT.md` §2 |")
    add("| B-diff 漏枚举补回 | +80 | 根 `tests/*.qma` 实测 231；旧清单只收 140（`t1*` 前缀漏 91，"
        "其中 11 已注册进 `CASES`） |")
    add("| C-builtin 漏枚举补回 | +10 | 内建分派实测 106；v5.8 合入 epoll/eventfd/timerfd 10 个 |")
    add("| A-ports 漏枚举补回 | +1 | `std/net/reactor_linux.qma`；另 6 个假路径已改正 |")
    add("| D-gaps 新增 | +1 | `07-gaps 7.69`（v5.3 登记，旧审计基准之后新增） |")
    add("| 本轮新发现 P0 | +1 | `check_cases` 把 stage-0 自检误记为差分（§8） |")
    add("| v5.8 之后重新枚举 | %+d | 夹具注册让 B 从 200 降到 %d、新增 `std` "
        "模块/内建让 A/C 从 74/106 变为 %d/%d、`07-gaps` 保留项让 D 从 7 变 %d"
        "（本次逐项见 §3–§6） |"
        % (total - 404, len(b), len(a), len(c), len(d)))
    add("| **合计** | **%d** | |" % total)
    add("")
    add("> **直接/前置口径说明**：保留的 311 个对象不变；但审计的 213/98 只把"
        "网络/线程/`@ffi`/channel 算前置。本清单按代码里真实的平台 API 重算，"
        "旧 B 类 120 项中有 39 项带文件/时钟/网络依赖，因此保留集重算为"
        " **198 直接 + 113 前置**；补录 92 项与 P0 后，全表为"
        " **%d 直接 + %d 前置**。这不是新增/删除对象，是同一批对象的依赖判定变严。"
        % (direct, prereq))
    add("")
    add("## 1. 五元组与状态图例")
    add("")
    add("每项固定八列：`# | 类别 | 对象 | 判据 | 现状证据 | 依赖 | 规模 | 状态`。")
    add("")
    add("- **对象**：真实文件 / 函数 / 夹具，必须能在仓库里点到；")
    add("- **判据**：可复制执行的命令；Linux 下 `build/qlmc.exe ...` 前加 `wine`"
        "（`diff_sweep.py` 内部已处理）；")
    add("- **现状证据**：`文件:行`、夹具、commit；")
    add("- **依赖**：`—` 或共享前置 ID（§2）；")
    add("- **规模**：S（≤ 半天）/ M（1–2 天）/ L（> 2 天，需拆分）；")
    add("- **状态**：⬜ 待做；✅ 完成（必须带短 SHA）；❌ 不可执行（必须写原因）；"
        "⛔ 已过时（必须写原因）。")
    add("")
    add("## 2. 共享前置（不计入项数）")
    add("")
    add("| ID | 内容 | 被谁依赖 |")
    add("|---|---|---|")
    add("| PRE-A | %s | A 类 11 个 `@ffi` 闭包模块 |" % esc(PREREQ["PRE-A"]))
    add("| PRE-B | %s | B/C 类平台项 |" % esc(PREREQ["PRE-B"]))
    add("| PRE-C | %s | E 类 8 个构建门禁 |" % esc(PREREQ["PRE-C"]))
    add("| PRE-D | %s | D 类 7.64 |" % esc(PREREQ["PRE-D"]))
    add("")
    add("> 环境假设：`build/qlmc.exe` 由 CI/本地构建；它不阻塞“可直接执行”的"
        "分类（审计口径同样如此），只阻塞 E 类 8 个产物门禁。")
    add("")

    def table(items, cols=("对象", "判据", "现状证据", "依赖", "规模", "状态")):
        add("| # | 类别 | 对象 | 判据 | 现状证据 | 依赖 | 规模 | 状态 |")
        add("|---|---|---|---|---|---|---|---|")
        for x in items:
            add("| %s | %s | %s | %s | %s | %s | %s | %s |" % (
                x["id"], x["cat"], esc(x.get("obj", "")), esc(x.get("crit", "")),
                esc(x.get("evidence", "")), esc(x.get("dep", "—")),
                esc(x.get("size", "S")), esc(x.get("status", "⬜"))))

    # A
    add("## 3. A-ports（%d 项：%d 直接 + %d 前置）"
        % (len(a), sum(1 for x in a if not x["ffi"]),
           sum(1 for x in a if x["ffi"])))
    add("")
    add("判据统一为 qlmc 的 ELF 库编译：`build/qlmc.exe build <mod> --target elf -lib "
        "-o build/stdelf/<mod>.bin`；编译期硬失败即红。`@ffi` 闭包模块先等 PRE-A。")
    add("")
    for x in a:
        x["obj"] = f"`{x['std']}.qma`（{x['lines']} 行）"
        x["crit"] = (f"`mkdir -p build/stdelf && build/qlmc.exe build {x['std']}.qma "
                     f"--target elf -lib -o build/stdelf/"
                     f"{x['std'].replace('std/', '').replace('/', '_')}.bin`")
        x["dep"] = "PRE-A" if x["ffi"] else "—"
        x["status"] = "⬜"
    table(a)
    add("")

    # B
    add("## 4. B-diff（%d 项：%d 直接 + %d 前置）"
        % (len(b), sum(1 for x in b if not x["platform"]),
           sum(1 for x in b if x["platform"])))
    add("")
    add("### 4.1 按覆盖状态重排（注册档由 `CASES` 精确判）")
    add("")
    add("| 覆盖状态 | 数量 | 判定依据 | 处置 |")
    add("|---|---:|---|---|")
    add("| 已注册（`CASES`） | %d | `tests/qlmc_test.py` 的 `CASES` 精确命中 | "
        "移出待办（已过时，§9） |" % bst["registered"])
    add("| 已有夹具未注册 | %d | 有 `tests/*.qma`，但不在 `CASES`；含零引用 %d 个 | "
        "本清单 B 项（直接） |" % (bst["unregistered"] - bst["platform"],
                                     bst["zero_ref"]))
    add("| 无夹具 | 0 | B-diff 的对象就是夹具 | — |")
    add("| 需平台 | %d | 网络/线程/文件/时钟/`@ffi`/`syscall` 标记 | "
        "本清单 B 项（前置 PRE-B） |" % bst["platform"])
    add("| **合计** | **%d** | | |" % bst["total"])
    add("")
    add("> 反查命令（check_cases v2）：`python3 tools/dev/check_cases.py "
        "--report -v` 现在同时覆盖 `tests/selfhost/` 与根 `tests/*.qma`，输出本表"
        "的“已注册 / 已有夹具未注册 / 零引用 / 需平台”分布；差分档只认 `CASES`，"
        "`run_win_tests.py` 的 `case_selfcheck*` 只算 stage-0 引用。零引用数的"
        "机器口径与 `enum_diff()` 的整行文本口径可能差几项（AST 能认出 "
        "`os.path.join` 拆路径，文本扫描认不出）；本表的 %d 是 `enum_diff()` "
        "口径，`check_cases` 报 14 个可执行零引用（差额来自它认得出 "
        "`os.path.join` 拆路径与裸基名）。" % bst["zero_ref"])
    add("")
    add("### 4.2 任务表")
    add("")
    add("判据统一为四格差分：`python3 tools/dev/diff_sweep.py tests/<name>.qma "
        "--qlmc build/qlmc.exe`；网络/超时类加 `--timeout 60`。")
    add("")
    for x in b:
        x["obj"] = f"`{x['file']}`（{x['lines']} 行）"
        x["crit"] = (f"`python3 tools/dev/diff_sweep.py {x['file']} "
                     f"--qlmc build/qlmc.exe" +
                     (" --timeout 60" if x["platform"] else "") + "`")
        x["dep"] = "PRE-B" if x["platform"] else "—"
        x["status"] = "⬜"
        if x["platform"]:
            x["evidence"] += f"；平台标记：{x['platform_reason']}"
    table(b)
    add("")

    # C
    add("## 5. C-builtin（%d 项：%d 直接 + %d 前置）"
        % (len(c), sum(1 for x in c if x["group"] == "other"),
           sum(1 for x in c if x["group"] != "other")))
    add("")
    add("判据：先建 `tests/builtin/<name>.qma`，五格（合法边界 / 错误输入 / 大值 / "
        "负数 / 空输入）都要有断言，再跑 diff_sweep 两侧逐字节比。"
        "纯标量/字符串/内存类可直接做；网络/文件/线程/SIMD/epoll 类等 PRE-B。")
    add("")
    for x in c:
        x["obj"] = f"`{x['name']}`（`{x['dispatch_fn']}`）"
        x["crit"] = (f"`python3 tools/dev/diff_sweep.py tests/builtin/{x['name']}.qma "
                     f"--qlmc build/qlmc.exe`（先建五格夹具）")
        x["dep"] = "—" if x["group"] == "other" else "PRE-B"
        x["status"] = "⬜"
    table(c)
    add("")

    # D
    add("## 6. D-gaps（%d 项：%d 直接 + %d 前置）"
        % (len(d), sum(1 for x in d if x["dep"] == "—"),
           sum(1 for x in d if x["dep"] != "—")))
    add("")
    add("只保留 `07-gaps.md` 里仍然成立的缺陷；✅/已定档的 %d 节、明确不修的 2 节、"
        "太大的 1 节全部移出（§9）。7.61 经逐行核对已全部收口，改判“已过时”；"
        "7.73 在 v5.59 逐条复核后同样改判“已过时”（三条风险分别由块 2-a 门禁、"
        "A64 死字节修复、注释标签修正收口）。"
        % sum(1 for x in ddeleted if x["kind"] == "obsolete"))
    add("")
    for x in d:
        x["obj"] = f"`docs/07-gaps.md §{x['gap']}`：{x['obj']}"
        if x["gap"] in D_OVERRIDE:
            x.update(D_OVERRIDE[x["gap"]])
    table(d)
    add("")

    # E
    add("## 7. E-gate（%d 项：%d 直接 + %d 前置；已完成 %d）"
        % (len(e), sum(1 for x in e if x["kind"] == "text"),
           sum(1 for x in e if x["kind"] == "build"), edone))
    add("")
    for x in e:
        x["obj"] = f"`{x['path']}`"
        if x["status"] == "done":
            x["status"] = "✅"
        elif x["status"] == "blocked":
            x["status"] = "❌ " + x.get("blocked", "阻塞（原因未登记）")
        else:
            x["status"] = "⬜"
    table(e)
    add("")

    # P0
    add("## 8. P0：`check_cases` 把 stage-0 自检记成了差分（第四个门禁盲区）")
    add("")
    add("**结论：成立，且比审计写的更严重。v5.13 已修（`ce6129e`）；以下保留当时的证据与修法。**")
    add("")
    add("`tools/dev/check_cases.py` 的 `DIFF_GATES` 包含 `tests/run_win_tests.py`"
        "（L70），于是只要夹具出现在该文件里就记“差分档”。但该文件里根 `tests/*.qma`"
        " 的绝大多数引用走 `case_selfcheck()`（L200-210）或 `case_selfcheck_to()`"
        "（L247-258）：它们调用 `build()`（L68）→ `qlm_pe.transpile_win`，"
        "**只编 stage-0，从未调用 qlmc**。")
    add("")
    add("实测（本仓库当前快照，旧 140 项 B-diff）：")
    add("- 按 `run_win_tests.py` 单文件口径：**48 项**只走 `case_selfcheck`、")
    add("  **22 项**只走 `case_selfcheck_to`，合计 **70 项**；")
    add("- 按“全仓唯一引用”口径（再排除同时出现在 `run_native_tests.sh` / "
        "`run_tests.sh` 的）：35 + 18 = **53 项**；")
    add("- 审计写的“66 个”介于两种口径之间，说明其计数口径没写清；"
        "无论取哪个口径，**结构性结论不变**：`--strict` 全绿只证明"
        "“夹具被某个档引用”，不证明 stage-0 vs qlmc 的差分覆盖。")
    add("")
    add("| 门禁盲区 | 症状 | 现状 |")
    add("|---|---|---|")
    add("| `check_bad` 只跑 stage-0 | v5.6 前只证明“stage-0 拒绝” | ✅ v5.6 已升级为两侧拒绝 |")
    add("| CI 绿 ≠ 产物对 | CI 只跑登记用例，未登记的不跑 | ⚠️ 仍在（`cases_cover.py` 只报告不阻断） |")
    add("| `qlmc_test` 只验 stdout | 早期只比 stdout，诊断分叉看不见 | ✅ 已加 stderr 归一化 + rc |")
    add("| **`check_cases` 差分档混入 stage-0 自检** | 旧口径 109/109 全绿，真实差分覆盖远低于此 | ✅ v5.13 已修（`ce6129e`；真差分 134/339） |")
    add("")
    add("### 8.1 修法（P0 项，已全部落地）")
    add("")
    add("1. `DIFF_GATES` 只保留真正把两侧放在一起比的文件：`tests/qlmc_test.py`、"
        "`tests/elf_diff.py`；把 `tests/run_win_tests.py` 移出。")
    add("2. 新增 stage-0 引用档：解析 `run_win_tests.py` 的调用点，出现在 "
        "`case_selfcheck`/`case_selfcheck_to`/`case_output`/`build()` 实参里的算 "
        "stage-0；出现在 `case_qlmc_*` / `_build_with_qlmc` 里的算 qlmc 轨。"
        "**两者都不是差分** —— 差分只有 `CASES` 二元组。")
    add("3. `judge()` 增加“已引用但未差分”档，`--strict` 下判 FAIL；汇总行从旧的 "
        "`差分档覆盖：109/109` 改成真实分子/分母（现在报可执行真差分 / 可执行总数）。")
    add("4. `--self-test` 增加伪造回归：`run_win_tests.py` 里只有 `case_selfcheck(\"x\", ...)` 时，"
        "`x` 必须判“未差分”而不是“差分”；删掉该伪造引用后才允许绿。")
    add("5. 文档头表格同步改口径（现在写“差分：stage-0 与 qlmc 都跑”，与实现不符）。")
    add("6. **覆盖范围**：修复前 `check_cases.py` 的 `FIXTURE_DIR` 只指向 "
        "`tests/selfhost/`，根 `tests/*.qma` 的 200 项它根本看不到。v5.13 已把根目录"
        "纳入扫描；`--report` 直接输出 §4.1 的分布。")
    add("")
    add("验收：`--self-test` 51/51 通过；`--report` 报可执行真差分 134/339、"
        "零引用 14；`--strict` 在 205 个真实缺口上红；CI 用 "
        "`--strict --max-gap 205` 棘轮（只拦新增缺口）。")
    add("")
    add("> **修复记录（check_cases v2 / v5.13，commit ce6129e）**：六步全部落地。")
    add("> `DIFF_GATES` 只剩 `tests/qlmc_test.py`（`elf_diff.py` 派生）；")
    add("> `run_win_tests.py` 的引用按函数体 AST 分 stage-0 / qlmc / both 轨；")
    add("> `judge()` 出“已引用但未差分”档；`--self-test` 51 条断言（含")
    add("> `case_selfcheck`-only 必须判红、精确路径 `t2` ≠ `t27_str`、注释/docstring")
    add("> 不算引用）；扫描覆盖 selfhost 114 + 根 231；`--report` 只报不红，")
    add("> `--strict` 在真实缺口上红，CI 用 `--strict --max-gap 205` 棘轮。")
    add("> 根目录新分布：已注册 31 / 已有夹具未注册 200（直接 147 + 需平台 53）/")
    add("> 无夹具 0；可执行真差分 134/339。P0 行已按 `backlog_status.py` 的规则转 ✅")
    add("> （META `done=6`），现状证据里带修复 commit。")
    add("")
    add("| # | 类别 | 对象 | 判据 | 现状证据 | 依赖 | 规模 | 状态 |")
    add("|---|---|---|---|---|---|---|---|")
    add("| P0 | P0 | %s | %s | %s | — | S | %s |"
        % (esc(p0["obj"]), esc(p0["crit"]), esc(p0["evidence"]),
           "✅" if p0.get("status") == "done" else "⬜"))
    add("")

    # Deleted
    add("## 9. 已删除项及原因（%d 项）" % len(deleted))
    add("")
    add("旧表 %d 项 = 保留 %d + 删除 %d。删除不是静默的：按原因给出旧编号与数量，"
        "模板族逐族说明为什么无法验收。" % (len(old_rows), retained_old, len(deleted)))
    add("")
    add("| 原因 | 类别 | 旧编号 | 数量 | 判据/说明 |")
    add("|---|---|---|---:|---|")
    add("| 不可执行（模板） | F-doc | 395–466 | 72 | “第 N 片”没有定义：无切片脚本、"
        "无章节/行号边界、无验收命令；9 份文档 × 8 片是模板×序号。 |")
    add("| 不可执行（模板） | G-flow | 467–545 | 79 | 79 行正文逐字相同，只改序号；"
        "版本流程已在 `08-handoff.md` §5.1，无独立产出。 |")
    add("| 不可执行（模板） | H-audit | 546–800 | 255 | “第 N 批”没有定义；"
        "8 目标 × 32 批是循环生成，`std/kv` 缺第 32 批正好暴露了填充本质。 |")
    add("| 不可执行（不修） | D-gaps 7.68 | %s | 1 | 07-gaps 明确“登记，不修”。 |"
        % _ids_of(deleted, "7.68"))
    add("| 已过时（已注册） | B-diff | %s | %d | 已在 `tests/qlmc_test.py` 的 "
        "`CASES`，差分门禁已覆盖。 |"
        % (_ids_of(deleted, kind="obsolete", cat="B-diff"),
           sum(1 for x in deleted if x["kind"] == "obsolete" and x["cat"] == "B-diff")))
    add("| 已过时（已修/已定档） | D-gaps | %d 节（明细见 §9.1，不压缩成假区间） | %d | "
        "07-gaps 该节标题已 ✅/已修（含 7.61 逐行核对后的 15 条）。 |"
        % (sum(1 for x in ddeleted if x["kind"] == "obsolete"),
           sum(1 for x in deleted if x["kind"] == "obsolete" and x["cat"] == "D-gaps")))
    add("| 已过时（已有自测） | E-gate | %s | 2 | `check_builtin_arity` / "
        "`check_op_names` 已有 `--self-test`。 |"
        % _ids_of(deleted, kind="obsolete", cat="E-gate"))
    add("| 太大（需拆分） | D-gaps 7.31 | %s | 1 | `bench/speed` 三个独立瓶颈方向，"
        "拆成可独立验收的子项后才允许重入。 |" % _ids_of(deleted, "7.31"))
    add("| **合计** | | | **%d** | |" % len(deleted))
    add("")
    add("### 9.1 逐项证据（不要静默删除）")
    add("")
    add("**模板族**：")
    add("")
    add("- F-doc 395–466：9 份文档 × 8 片；仓库里没有定义“片”的脚本/文档，"
        "`check_docs.py` 已有过期断言黑名单，人工再“找”一遍只会重复。")
    add("- G-flow 467–545：79 行逐字相同；`08-handoff.md` §5.1 已有版本流程清单，"
        "仓库历史已演练数百次。")
    add("- H-audit 546–800：8 目标 × 32 批；没有“批”的清单/脚本能回答“第 17 批含哪些文件”。")
    add("")
    add("**B-diff 已注册（%d 个，旧编号 %s）**："
        % (sum(1 for x in deleted if x["cat"] == "B-diff" and x["kind"] == "obsolete"),
           _ids_of(deleted, kind="obsolete", cat="B-diff")))
    add("")
    add("`" + "`、`".join(x["title"].split("tests/")[-1].split(".qma")[0] + ".qma"
                          for x in deleted
                          if x["cat"] == "B-diff" and x["kind"] == "obsolete") + "`")
    add("")
    add("另有 **11 个**旧清单从未枚举、但实测已注册的夹具（不在 800 内，直接移出候选）：")
    add("")
    reg = ["t201_qlmc_mapnew.qma", "t202_qlmc_simd.qma", "t203_qlmc_aes.qma",
           "t27_str.qma", "t34_vec.qma", "t40_mem.qma", "t44_str.qma",
           "t46_json.qma", "t49_width.qma", "t75_utf8.qma", "t85_narrowstore.qma"]
    add("`" + "`、`".join(reg) + "`")
    add("")
    add("**D-gaps 已过时/不修/太大（%d 节，含旧清单之后新增的 7.70）**：" % len(ddeleted))
    add("")
    add("| 节 | 行 | 处置 | 理由 |")
    add("|---|---:|---|---|")
    for x in sorted(ddeleted, key=lambda y: float(y["gap"].split(".")[1])):
        add("| %s | %d | %s | %s |" % (x["gap"], x["line"],
                                       {"obsolete": "已过时", "too_big": "太大",
                                        "wontfix": "不修"}[x["kind"]],
                                       esc(x["reason"])))
    add("")
    add("**E-gate 382 / 383**：两个门禁都已有 `--self-test`，旧项“加一条它能抓的假想回归”"
        "已经完成，移出。")
    add("")

    # Verify
    add("## 10. 复核")
    add("")
    add("```bash")
    add("# 1) 重新枚举，必须与本文逐字节一致（对象变了就该重生成）")
    add("python3 tools/dev/backlog_gen.py --check")
    add("")
    add("# 2) 结构 / 五元组 / 总数 / ✅ commit / 去重")
    add("python3 tools/dev/backlog_status.py --self-test")
    add("python3 tools/dev/backlog_status.py")
    add("")
    add("# 3) 文本门禁")
    add("python3 tools/dev/check_docs.py")
    add("python3 tools/dev/check_names.py")
    add("python3 tools/dev/check_origin.py")
    add("python3 tools/dev/check_cases.py --strict")
    add("```")
    add("")
    add("各项总数由 `<!-- BACKLOG-META -->` 声明，`backlog_status.py` 同时校验"
        "“声明值 == 实际行数 == 分类小计”；声明值与实际不一致就红，"
        "防止有人只改表头数字。")
    # v5.59：去掉尾部那个空 add("") 产生的**双换行**（`git diff --check` 会
    # 报 "new blank line at EOF"）。文件以单个换行结束。
    while L and L[-1] == "":
        L.pop()
    return "\n".join(L) + "\n"


def _ids_of(deleted, gap=None, kind=None, cat=None):
    ids = []
    for x in deleted:
        if gap and x.get("gap") != gap:
            continue
        if kind and x["kind"] != kind:
            continue
        if cat and x["cat"] != cat:
            continue
        ids.append(x["id"])
    ids.sort()
    if not ids:
        return "—"
    # 压成区间，但保留 7.x 的原始编号
    return "、".join(str(i) for i in ids) if len(ids) <= 20 else \
        f"{ids[0]}–{ids[-1]}（{len(ids)}）"


def collect():
    a = enum_std()
    b, bst = enum_diff()
    c, cst = enum_builtins()
    d, ddel, dst = enum_gaps()
    e, est = enum_gates()
    p0 = enum_p0()
    deleted, old_rows = enum_deleted()
    return a, b, bst, c, cst, d, dst, e, est, p0, deleted, old_rows, ddel


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--write", action="store_true", help="写 docs/BACKLOG.md")
    ap.add_argument("--check", action="store_true", help="重新生成并与现有文件比较")
    ap.add_argument("--json", help="导出结构化快照")
    args = ap.parse_args()

    (a, b, bst, c, cst, d, dst, e, est, p0, deleted, old_rows,
     ddel) = collect()
    md = build_markdown(a, None, b, bst, c, cst, d, dst, e, est, p0,
                        deleted, old_rows, ddel)
    total = len(a) + len(b) + len(c) + len(d) + len(e) + 1
    print(f"真实枚举：A={len(a)} B={len(b)} C={len(c)} D={len(d)} E={len(e)} P0=1 "
          f"→ 总 {total}")
    print(f"B-diff 覆盖：已注册 {bst['registered']} / 未注册 {bst['unregistered']} "
          f"（零引用 {bst['zero_ref']}，需平台 {bst['platform']}）")
    print(f"C-builtin：分派 {cst['total']}（表 {cst['table']} + 豁免 {cst['exempt']}），"
          f"分组 {cst['groups']}")
    print(f"D-gaps：07-gaps 共 {dst['sections']} 节，保留 {dst['retained']}、"
          f"删除 {dst['deleted']}")
    print(f"E-gate：保留 {est['total']}（已完成 {est['done']}，待做文本 "
          f"{est['text_pending']}，待构建 {est['build_pending']}）")
    print(f"已删除：{len(deleted)}（模板 {sum(1 for x in deleted if x['kind']=='template')}，"
          f"过时 {sum(1 for x in deleted if x['kind']=='obsolete')}，"
          f"太大 {sum(1 for x in deleted if x['kind']=='too_big')}，"
          f"不修 {sum(1 for x in deleted if x['kind']=='wontfix')}）")

    if args.json:
        snap = {"A": a, "B": b, "B_stats": bst, "C": c, "C_stats": cst,
                "D": d, "D_stats": dst, "E": e, "E_stats": est, "P0": p0,
                "deleted": deleted, "old_count": len(old_rows)}
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(snap, fh, ensure_ascii=False, indent=1)
        print(f"已写 {args.json}")

    if args.write:
        with open(DOC, "w", encoding="utf-8") as fh:
            fh.write(md)
        print(f"已写 {DOC}")
    if args.check:
        cur = read(DOC)
        if cur != md:
            print("FAIL：docs/BACKLOG.md 与真实枚举不一致；请运行 --write 重生成")
            return 1
        print("PASS：docs/BACKLOG.md 与真实枚举一致")
    return 0


if __name__ == "__main__":
    sys.exit(main())
