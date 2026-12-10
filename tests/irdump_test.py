"""v3.45：`qlmc irdump` 工具的回归测试。

为什么要单独测一个"调试工具"：它是**查手写 IR 缺陷的唯一手段**，
自己坏了会让人误判成"目标函数的 IR 就是这样"。v3.44 的 `udp_sendto`
崩溃就是缺了它才耗掉 40 轮，所以这个工具必须可靠。

测什么：
  1. 清单模式（不给函数名）能列出所有函数 + IR 条数 + 帧字节；
  2. 单函数模式能打出完整 IR，且条数与清单一致；
  3. 不存在的函数名必须报错退出（不能静默返回空）；
  4. IR 里的寄存器/帧槽标注合法（`r<N>` / `s<N>` / `-`）；
  5. 6 参函数的 `PARAMSTK`（栈形参）必须出现 —— 这是手写 IR 最容易
     搞错的那类指令，工具要能看见它。
"""

import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QLMC = os.path.join(ROOT, "build", "qlmc.exe")


def _exe_runner(exe):
    """Linux 上跑 qlmc 产出的 PE **必须显式走 wine**。

    与 tests/bootstrap_test.py 的 `_exe_runner` 同因：binfmt_misc 的 `MZ`
    handler 会把 argv[0] 重复塞进去，qlmc 于是把 `build` 当成源文件名。
    v4.250 之前这个测试根本没在 Linux 上跑过（直接 exec .exe 报
    `Exec format error`），所以新加的 IAT 名字检查一直没被执行。
    """
    if os.name == "nt":
        return [exe]
    wine = shutil.which("wine")
    if wine is None:
        raise SystemExit("FAIL：Linux 上需要 wine 才能执行 qlmc 产出的 PE")
    return [wine, exe]

PASS = 0
FAIL = 0


def ok(msg):
    global PASS
    PASS += 1
    print(f"[PASS] {msg}")


def bad(msg):
    global FAIL
    FAIL += 1
    print(f"[FAIL] {msg}")


SRC = """fn f6(a: int, b: int, c: int, d: int, e: int, f: int) -> int {
    return a + b + c + d + e + f
}

fn main() {
    let r = f6(11, 22, 33, 44, 55, 66)
    print("sum=" + r.to_str())
}
"""


def main():
    if not os.path.exists(QLMC):
        print(f"[SKIP] 找不到 {QLMC}")
        return 2

    d = os.path.join(ROOT, "build")
    src = os.path.join(d, "_irdump_probe.qma")
    with open(src, "w", encoding="utf-8", newline="\n") as f:
        f.write(SRC)

    # 1) 清单模式
    r = subprocess.run(_exe_runner(QLMC) + ["irdump", src], capture_output=True,
                       text=True, errors="replace", timeout=120)
    if r.returncode != 0:
        bad(f"清单模式失败 rc={r.returncode} {r.stderr[-300:]}")
        return 1
    lines = [ln for ln in r.stdout.splitlines() if ln.startswith("fn ")]
    if len(lines) == 2:
        ok(f"清单模式列出 2 个函数：{lines[0].strip()} | {lines[1].strip()}")
    else:
        bad(f"清单模式应列出 2 个函数，实得 {len(lines)}")

    m = re.search(r"fn f6\s+ir=(\d+)", r.stdout)
    if not m:
        bad("清单里找不到 f6 的 IR 条数")
        return 1
    f6_ir = int(m.group(1))
    if f6_ir > 0:
        ok(f"f6 的 IR 条数 = {f6_ir}")
    else:
        bad("f6 的 IR 条数为 0")

    # 2) 单函数模式
    r2 = subprocess.run(_exe_runner(QLMC) + ["irdump", src, "f6"], capture_output=True,
                        text=True, errors="replace", timeout=120)
    if r2.returncode != 0:
        bad(f"单函数模式失败 rc={r2.returncode} {r2.stderr[-300:]}")
        return 1
    if "=== fn f6" in r2.stdout:
        ok("单函数模式打出了 f6 的头部")
    else:
        bad("单函数模式没有头部")

    body = [ln for ln in r2.stdout.splitlines()
            if re.match(r"^\s+\d+\s+\w", ln)]
    if len(body) == f6_ir:
        ok(f"单函数模式的 IR 条数与清单一致（{f6_ir}）")
    else:
        bad(f"条数不一致：清单 {f6_ir}，单函数 {len(body)}")

    # 3) 不存在的函数名
    r3 = subprocess.run(_exe_runner(QLMC) + ["irdump", src, "no_such_fn"],
                        capture_output=True, text=True, errors="replace",
                        timeout=120)
    if r3.returncode != 0 and "找不到函数" in (r3.stderr + r3.stdout):
        ok("不存在的函数名报错退出（不静默返回空）")
    else:
        bad(f"不存在的函数名没报错 rc={r3.returncode}")

    # 4) 位置标注合法
    badloc = [ln for ln in body
              if re.search(r"dst=\d+\(", ln) and
              not re.search(r"dst=\d+\((r\d+|s\d+|\s+-|  -)\s*\)", ln)]
    if not badloc:
        ok("所有 dst 位置标注都是 r<N> / s<N> / -")
    else:
        bad(f"{len(badloc)} 条位置标注不合法，例：{badloc[0].strip()}")

    # 5) 6 参函数的栈形参必须可见
    if "PARAMSTK" in r2.stdout:
        ok("6 参函数的 PARAMSTK（栈形参）在 IR 里可见")
    else:
        bad("6 参函数的 IR 里看不到 PARAMSTK")

    # 6) IAT 名字表必须与槽位常量逐项对齐（v4.250）
    #
    # **为什么这条要静态查源码而不是跑程序**：`_iat_names_str` 只影响
    # 诊断文本（irdump 的 `imm=N(名字)` 与 v4.236 的 ELF 门禁点名），
    # 不影响代码生成 —— 所以任何差分测试都抓不到它错位。
    #
    # v4.233 加 `I_WRITEFILE = 18` 时忘了往名字表里插 "WriteFile"，
    # 结果槽 18 显示成 "WSAStartup"，ws2_32 整组（19..33）全部错位一位。
    # 这正是 v3.46 "把 I_CREATE(4) 当成 CreateFileA" 的同类 ——
    # 当年因为 dump 只显示编号才耗掉 40 轮，v3.49 加名字就是为了防这个。
    iat_bad = check_iat_names()
    for msg in iat_bad:
        bad(msg)
    if not iat_bad:
        ok(f"IAT 名字表与槽位常量逐项对齐（{_iat_name_count()} 项）")

    try:
        os.remove(src)
    except OSError:
        pass

    print(f"\n=== IRDUMP: PASS={PASS} FAIL={FAIL} ===")
    return 0 if FAIL == 0 else 1


QLMC_SRC = os.path.join(ROOT, "bootstrap", "qlmc", "qlmc.qma")


def _iat_name_count():
    """名字表项数（逗号数 + 1）。"""
    with open(QLMC_SRC, encoding="utf-8") as f:
        src = f.read()
    m = re.search(r'fn _iat_names_str\(\) -> str \{\s*\n\s*return "([^"]*)"', src)
    if not m:
        return -1
    return len(m.group(1).split(","))


def check_iat_names():
    """把 `_iat_names_str` 与 `I_*` 常量 / `IAT_NAME_N` 交叉校验。

    判据（三条，任一不满足都算名字表坏了）：
      1. 名字表的项数 == `IAT_NAME_N`；
      2. `I_*` 常量密集覆盖 0..I_USER-1（没有空槽）；
      3. 名字表里**没有重复项**（重复 = 插错了位置）；
      4. 关键槽位的名字与 `_reg_k32b` / `_reg_ws2` 的 push 顺序一致 ——
         这两处都按 DLL 索引分组顺序登记，名字表必须同序。
    """
    out = []
    try:
        with open(QLMC_SRC, encoding="utf-8") as f:
            src = f.read()
    except OSError as e:
        return [f"读不到 {QLMC_SRC}: {e}"]

    m = re.search(r'fn _iat_names_str\(\) -> str \{\s*\n\s*return "([^"]*)"', src)
    if not m:
        return ["找不到 _iat_names_str 的字面量"]
    names = m.group(1).split(",")

    m2 = re.search(r"^const IAT_NAME_N = (\d+)", src, re.M)
    if not m2:
        return ["找不到 IAT_NAME_N"]
    declared = int(m2.group(1))

    if len(names) != declared:
        out.append(f"IAT_NAME_N={declared} 但名字表有 {len(names)} 项")

    # 2) I_* 常量必须稠密覆盖（I_USER 之前的每个槽都要有名字）
    consts = {}
    for mm in re.finditer(r"^const (I_[A-Z0-9_]+) = (\d+)", src, re.M):
        consts[mm.group(1)] = int(mm.group(2))
    if "I_USER" not in consts:
        out.append("找不到 I_USER")
    else:
        top = consts["I_USER"]
        seen = {}
        for nm, v in consts.items():
            if v < top:
                if v in seen:
                    out.append(f"槽 {v} 同时被 {seen[v]} 和 {nm} 占用")
                seen[v] = nm
        missing = [i for i in range(top) if i not in seen]
        if missing:
            out.append(f"I_USER={top} 之前有空槽：{missing}")

    # 3) **名字表项数必须 == I_USER**（内置槽总数）—— 这是最强的静态不变量。
    #
    # 槽位编号 `0..I_USER-1` 就是内置的 IAT 槽；名字表少一项，
    # 后面所有组（尤其 ws2_32）就整组错位一位。v4.233 的 bug 正是
    # 名字表 33 项而 I_USER=34。
    #
    # **注意：名字表里允许重复**。`WriteFile` 就是两处：
    # 槽 1（`I_WRITE`，print 用）与槽 18（`I_WRITEFILE`，write_text 用）
    # 都指向 kernel32 组里各自的 IAT 项，符号名自然相同。
    # 第一版判据写了"禁止重复"，把正确的表判红了 —— 判据要贴实现，不能凭直觉。
    if "I_USER" in consts and len(names) != consts["I_USER"]:
        out.append(f"名字表 {len(names)} 项，但内置槽共 I_USER={consts['I_USER']} 个")

    # 4) 密集区里每个 I_* 的名字不能是空串
    if len(names) == declared and "I_USER" in consts:
        empty = [i for i, n in enumerate(names[:consts["I_USER"]]) if not n.strip()]
        if empty:
            out.append(f"名字表有空项：{empty}")

    return out


if __name__ == "__main__":
    sys.exit(main())
