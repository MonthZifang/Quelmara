#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
三端图形接口判据脚本（AGFX）
============================

复跑：
    python3 tests/gfx_test.py

它做什么（每条判据都打印**真实命令**与**真实输出**）：

  [1] 三端可编：tests/gfx/*.qma 在 win / elf / arm64 三个目标上 rc=0 且有产物
  [2] win 可跑（回退屏幕 DC 路径）：无 DISPLAY 时 wine 下 gfx_hello_win.exe
      rc=0、stdout 有 `client=WxH`（wine 无图形驱动 → CreateWindowExW 0/1400）
  [2c] win 真窗口（v5.57 新增）：Xvfb + 独立轻量 wine 前缀下，stdout 的
      `hwnd=` 必须非 0，且 `screen_pix=16711935`（从窗口 DC 逐点读回品红）
      缺 Xvfb 时 SKIP
  [2d] win 标题 + 关闭消息循环（v5.58 新增）：真窗口路径上
      `SetWindowTextW` 之后用 `GetWindowTextW` **逐字节**读回标题（UTF-16LE
      十六进制与 Python 侧 expected 相同，含非 ASCII 标题）；`PostMessageW
      (hwnd, WM_CLOSE)` 后 `gfx_pump` 必须返回 1 且粘滞，窗口仍活着；
      `gfx_win_bk_close` 调两次 + `gfx_close` 一次，`gfx_win_destroy_count()`
      仍必须是 1（不重复销毁）。缺 Xvfb 时 SKIP 并写原因
  [2e] C 探针校准（v5.58 新增，可选）：`tests/gfx/win_title_probe.c`（mingw
      C，不经过 qlmc/std）在同一环境里建窗 → `GetWindowTextW` 逐字节 →
      `PostMessageW(WM_CLOSE)` → 消息循环 → `DestroyWindow` 幂等语义。
      缺 mingw-w64 时 SKIP
  [2f] win overlapped 外框（v5.58 新增）：`tests/gfx/gfx_winborder.qma` 在
      同一真窗口环境里开 64×48 客户区的 `WS_OVERLAPPEDWINDOW` 窗口；夹具用
      **user32 原始调用**（GetClientRect / GetWindowRect / ClientToScreen /
      GetWindowLongW / GetSystemMetrics / AdjustWindowRectEx）读回：客户区
      严格 64×48、实际外框 == AdjustWindowRectEx 预测、四边差值 ==
      SM_CXFRAME/SM_CYFRAME/SM_CYCAPTION、样式含 WS_CAPTION/WS_THICKFRAME、
      GetWindowTextW 标题逐字节正确。缺 Xvfb/wine 时 SKIP
  [2g] C 探针：外框-客户区差值 = 非客户区度量（v5.58 新增，可选）：
      `tests/gfx/win_border_probe.c`（mingw C，不经过 qlmc/std）证明
      `GetWindowRect - GetClientRect` 的四边差值等于系统非客户区度量，并
      留一组"不处理 WM_GETMINMAXINFO"的对照，记录 wine 的 SM_CXMINTRACK
      夹取（本机控制组客户区 111×48、生产组 64×48）。缺 mingw-w64 时 SKIP
  [3] elf 可跑：Xvfb 下 gfx_hello rc=0；DISPLAY 指向不存在的 socket 时 rc≠0
      且 stderr 有明确诊断（不崩溃、不死等）
  [4] 像素证据：elf 端 PutImage 画 4×4 后 GetImage 读回，CPU 缓冲与
      设备读回的校验和必须相等（X server 自己是裁判）
  [5] arm64 可跑（v5.56 块 4 起）：同一份 gfx_hello 用 `--target arm64` 编、
      qemu-aarch64 + Xvfb 跑，stdout 与 x86-64 **逐字节相同**；另有
      gfx_x11_enc 的请求字节对拍与"无 socket → 明确失败"的负向判据
  [6] 绘图原语回归扩面：同一份 `tests/gfx/gfx_prims.qma` 分别编 elf / arm64，
      对 clear / fill_rect / line / circle 四组逐组做「CPU 缓冲校验和 vs
      X server `GetImage` 读回校验和」对拍，并要求两端 stdout **逐字节相同**；
      另有 win 端 CPU 侧（`gfx_prims_win.qma`）与独立 Python 参考实现
      （`tests/gfx/prims_ref.py`）两条对拍，挡住"两端一起画错还通过"
  [7] 大窗口分块 present（v5.56 增量）：320x240 = 76800 像素 > 单次
      PutImage 的 65529 像素上限。同一份 `tests/gfx/gfx_bigwin.qma`
      分别编 elf / arm64，在 640x480 的 Xvfb 下各跑一次：present 必须
      返回 0（旧实现是 -4）、按行分成 2 块（320 列 → 204 行/块 =
      65280 像素/块）、整窗 CPU 校验和与 X server `GetImage` 读回校验和
      相等（方块故意放在第 2 块和跨块缝上）、两端 stdout 逐字节相同；
      64x48 的既有单块路径由 [3]/[4]/[5]/[6] 继续守着。
  [8] 窗口标题 WM_NAME（v5.56 图形收口）：`tests/gfx/gfx_title.qma` 在 elf 与
      arm64 上各开一次窗，独立纯 Python X11 客户端（`tests/gfx/x11_wmname.py`）
      用 `GetProperty(WM_NAME)` 从 X server 把标题**读回来**，要求与传入的
      title 逐字节相同；另测空标题时窗口**没有** WM_NAME（跳过生效）。
      缺 Xvfb / qemu-aarch64 时记 SKIP 并写原因。
  [8b] 关闭语义 WM_DELETE_WINDOW（v5.57）：`tests/gfx/gfx_close.qma` 在 elf 与
      arm64 上各开一次窗，**独立纯 Python X11 客户端**（`tests/gfx/x11_close.py`）
      先从 X server 用 `GetProperty(WM_PROTOCOLS)` 读回属性（必须是 ATOM[]、
      format=32、且含 WM_DELETE_WINDOW），再发
      `ClientMessage(WM_PROTOCOLS, data[0]=WM_DELETE_WINDOW)`；夹具的
      `gfx_pump` 必须返回 1（stdout `pump_close=1` + `close_requested=1`）、
      进程 rc=0，且 elf 与 arm64 的 stdout **逐字节相同**；另测"空标题也
      照样协商关闭"。缺 Xvfb / qemu-aarch64 时记 SKIP 并写原因。

编译器默认 `build/qlmc.exe`（wine）；可用环境变量 `GFX_QLMC` 指向任意
qlmc（ELF 直接执行、PE 走 wine），便于在 Linux 上用原生编译器复跑。

缺 Xvfb / wine / qemu-aarch64 时该条记 **SKIP**（不是 FAIL）——项目里
`tests/` 的门禁约定（见 docs/11-agent-rules.md R4）。

退出码：0 = 没有 FAIL（SKIP 不算失败）；1 = 有 FAIL。
"""
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILD = os.path.join(ROOT, "build")
QLMC = os.environ.get("GFX_QLMC") or os.path.join(BUILD, "qlmc.exe")
FIX = os.path.join(ROOT, "tests", "gfx")
ENV = dict(os.environ, WINEDEBUG="-all")
# 统一有界子进程执行器（超时 → 整组 SIGKILL + 有界收尾；见 tests/sp_run.py）。
sys.path.insert(0, os.path.join(ROOT, "tests"))
import sp_run  # noqa: E402

_results = []


def record(name, verdict, detail=""):
    _results.append((name, verdict, detail))
    tag = {"PASS": "PASS", "FAIL": "FAIL", "SKIP": "SKIP"}[verdict]
    print(f"[{tag}] {name}" + (f" —— {detail}" if detail else ""))


def run(cmd, cwd=ROOT, timeout=180, env=None):
    """跑一条命令，返回 (rc, out, err)。超时 rc=-9（沿用旧判据语义）。

    v5.65.2：改走 `sp_run.run`——超时先 SIGKILL 整个进程组再限时收尾，
    不再只杀直接子进程；返回码仍映射为 -9，判据不变（见 tests/sp_run.py）。
    """
    r = sp_run.run(cmd, cwd=cwd, capture_output=True, text=True,
                   timeout=timeout, env=env or ENV)
    if getattr(r, "timed_out", False):
        return -9, "", "TIMEOUT"
    return r.returncode, r.stdout, r.stderr


def have(tool):
    return shutil.which(tool) is not None


def tool_cmd(path):
    """qlmc 的 argv 前缀：ELF 直接跑、.py 用 python、其余（PE）走 wine。"""
    ab = os.path.abspath(path)
    if ab.endswith(".py"):
        return [sys.executable, ab]
    try:
        with open(ab, "rb") as f:
            is_elf = f.read(4) == b"\x7fELF"
    except OSError:
        is_elf = False
    if is_elf:
        return [ab]
    return ["wine", ab]


def build(src, target, out):
    """用 qlmc 编一个夹具；返回 (rc, 输出)。"""
    rc, out, err = run(tool_cmd(QLMC) + ["build", src, "--target", target,
                                         "-o", out])
    ok = (rc == 0 and os.path.exists(out))
    return (0 if ok else rc), (out + err).strip()


# ---------------------------------------------------------------------------
# [1] 三端可编
# ---------------------------------------------------------------------------
# 每个夹具只在"它有意义的后端"上编（原因见 docs/13-gfx.md「为什么一份源码
# 分两个夹具」：@ffi 只在 win 编得过、syscall 只在 elf/arm64 编得过）。
COMPILE_MATRIX = [
    ("tests/gfx/gfx_core.qma", ["elf", "win"]),
    ("tests/gfx/gfx_stub.qma", ["elf", "win"]),
    ("tests/gfx/gfx_x11_enc.qma", ["elf"]),
    ("tests/gfx/gfx_hello.qma", ["elf"]),
    ("tests/gfx/gfx_hello_win.qma", ["win"]),
    ("tests/gfx/gfx_prims.qma", ["elf"]),
    ("tests/gfx/gfx_prims_win.qma", ["win"]),
    ("tests/gfx/gfx_title_win.qma", ["win"]),
    ("tests/gfx/gfx_winborder.qma", ["win"]),
    ("tests/gfx/gfx_bigwin.qma", ["elf"]),
    ("tests/gfx/gfx_close.qma", ["elf", "arm64"]),
]


def crit_compile(tmp):
    if not have("wine"):
        record("[1] 三端可编", "SKIP", "缺 wine")
        return
    fails = []
    for src, targets in COMPILE_MATRIX:
        for tgt in targets:
            out = os.path.join(tmp, "c_%s_%s" % (os.path.basename(src), tgt))
            rc, txt = build(src, tgt, out)
            print(f"    $ wine build/qlmc.exe build {src} --target {tgt} -o {out}")
            print("    " + txt.replace("\n", "\n    "))
            if rc != 0 or not os.path.exists(out):
                fails.append(f"{src}@{tgt} rc={rc}")
    if fails:
        record("[1] 三端可编", "FAIL", "; ".join(fails))
    else:
        record("[1] 三端可编", "PASS",
               "%d 个 (夹具, 后端) 组合全部 rc=0 且有产物" % sum(len(t) for _, t in COMPILE_MATRIX))
    # arm64：**只看编译**（执行判据在 [5]/[6b]/[6c]，那里有 DISPLAY 与 x86 对拍）。
    if have("qemu-aarch64"):
        sizes = []
        fails = []
        for src in ("tests/gfx/gfx_hello.qma", "tests/gfx/gfx_prims.qma"):
            out = os.path.join(tmp, "arm64_" + os.path.basename(src))
            rc, txt = build(src, "arm64", out)
            print(f"    $ qlmc build {src} --target arm64 -o {out}")
            print("    " + txt.replace("\n", "\n    "))
            if rc == 0 and os.path.exists(out):
                sizes.append("%s=%d 字节" % (os.path.basename(src), os.path.getsize(out)))
            else:
                fails.append(src)
        if fails:
            record("[1b] arm64 可编", "FAIL", "编译失败：" + ", ".join(fails))
        else:
            record("[1b] arm64 可编", "PASS",
                   "%d 个夹具：" % len(sizes) + "，".join(sizes))
    else:
        record("[1b] arm64 可编", "SKIP", "缺 qemu-aarch64")


# ---------------------------------------------------------------------------
# [2] win 可跑
# ---------------------------------------------------------------------------
def make_win_prefix(tmp):
    """建一个**轻量 wine 前缀**（`drive_c` 软链到默认前缀，只复制注册表）。

    为什么需要独立前缀：wine 的图形驱动在 **wineserver 会话创建时**绑定桌面；
    如果机器上已有别的 wine 进程在无显示环境下建了会话（nodrv），新进程会
    沿用同一个会话，即使带了 `DISPLAY` 也只会拿到 1400。独立前缀 = 独立
    wineserver 会话，真窗口判据就不会被别人的 wine 会话污染。

    返回前缀路径；默认前缀不存在（没有 `drive_c`）时返回 None（退回默认前缀，
    此时真窗口判据可能 SKIP/FAIL，原因会打在输出里）。
    """
    base = os.environ.get("WINEPREFIX") or os.path.expanduser("~/.wine")
    drive = os.path.join(base, "drive_c")
    if not os.path.isdir(drive):
        return None
    wp = os.path.join(tmp, "winprefix")
    try:
        os.makedirs(os.path.join(wp, "dosdevices"), exist_ok=True)
        os.symlink(drive, os.path.join(wp, "drive_c"))
        os.symlink("../drive_c", os.path.join(wp, "dosdevices", "c:"))
        for name in ("system.reg", "user.reg", "userdef.reg", ".update-timestamp"):
            src = os.path.join(base, name)
            if os.path.exists(src):
                shutil.copyfile(src, os.path.join(wp, name))
    except OSError:
        return None
    return wp


# [2d] 的期望值：与 `tests/gfx/gfx_title_win.qma` 里的两个常量逐字节对应。
WIN_TITLE = "gfx wintitle 57"
WIN_TITLE_WIDE = "gfx 窗口标题 57"
# [2e] C 探针（tests/gfx/win_title_probe.c）里的两个标题字面量。
C_TITLE1 = "QLWinTitleProbe"
C_TITLE2 = "win \u00e9 \u4e2d\u6587 title"
# [2c]/[2f]：gfx_hello_win / gfx_winborder 的窗口标题（必须与夹具常量一致）。
# [2f] 的几何期望从探针输出里的 GetSystemMetrics 度量推导，不写死像素。
WIN_HELLO_TITLE = "GfxHello"
WINBORDER_TITLE = "gfx winborder 58"
# WS_OVERLAPPEDWINDOW = WS_OVERLAPPED|WS_CAPTION|WS_SYSMENU|WS_THICKFRAME|
# WS_MINIMIZEBOX|WS_MAXIMIZEBOX（winuser.h 0x00CF0000）。
WS_OVERLAPPEDWINDOW = 0x00CF0000
WS_CAPTION = 0x00C00000


def _win_field(out, key):
    """取 `key=value` 一行的 value（缺失返回 None；空值返回 ""）。"""
    m = re.search(r"(?m)^" + re.escape(key) + r"=(.*)$", out)
    return m.group(1) if m else None


def _win_title_selfcheck(out):
    """[2d] 判据：字段全部来自夹具 stdout，而夹具的读回来自 user32。

    逐项都是"**读回值** vs Python 侧独立期望"，不是"夹具说它对"：
      * `title_hex` = `GetWindowTextW` 读回的 UTF-16LE 十六进制，
        与 `title.encode("utf-16-le").hex()` 必须**逐字节**相同（ASCII 与非
        ASCII 各一个标题）；
      * `pump_*` = 消息循环的返回值（0 → 1 → 粘滞 1）；
      * `destroy_count_*` = WNDPROC 里 `WM_DESTROY` 的计数，close 三连之后
        必须还是 1（不重复销毁）。
    """
    hex1 = WIN_TITLE.encode("utf-16-le").hex()
    hex2 = WIN_TITLE_WIDE.encode("utf-16-le").hex()
    checks = [
        ("hwnd_ok", "true"),
        ("title_set_rc", "1"),
        ("title_len", str(len(WIN_TITLE))),
        ("title_hex", hex1),
        ("pump_idle", "0"),
        ("close_posted", "1"),
        ("pump_after_close", "1"),
        ("pump_again", "1"),
        ("destroy_count_after_pump", "0"),
        ("is_window_after_close", "1"),
        ("close_bk1", "0"),
        ("close_bk2", "0"),
        ("destroy_count_after_bk", "1"),
        ("is_window_after_bk", "0"),
        ("core_close", "0"),
        ("destroy_count_after_core", "1"),
        ("wide_hwnd_ok", "true"),
        ("wide_title_set_rc", "1"),
        ("wide_title_len", str(len(WIN_TITLE_WIDE))),
        ("wide_title_hex", hex2),
        ("core_close_wide", "0"),
        ("destroy_count_final", "2"),
    ]
    bad = []
    for key, want in checks:
        got = _win_field(out, key)
        if got != want:
            bad.append("%s=%s（期望 %s）"
                       % (key, "缺失" if got is None else got, want))
    if bad:
        return False, "；".join(bad)
    return True, ("hwnd=%s title_hex=%s…（%d 码元逐字节相同）；"
                  "WM_CLOSE→pump 1/1（粘滞）、窗口仍活着；"
                  "close 三连后 destroy_count 仍为 1（不重复销毁）；"
                  "非 ASCII 标题 %d 码元逐字节相同"
                  % (_win_field(out, "hwnd"), hex1[:16], len(WIN_TITLE),
                     len(WIN_TITLE_WIDE)))


def _c_probe_selfcheck(out):
    """[2e] C 探针判据：wine/user32 的原始事实（不经过 qlmc/std）。"""
    hex1 = C_TITLE1.encode("utf-16-le").hex()
    hex2 = C_TITLE2.encode("utf-16-le").hex()
    checks = [
        (r"(?m)^title1: get_window_text_w_len=15 want_len=15 match=1$",
         "CreateWindowExW 后 GetWindowTextW 没逐字节读回 title1"),
        (r"(?m)^title1_bytes_ok=1$", "title1 不是逐字节相同"),
        (r"(?m)^title_utf16le_hex=" + hex1 + r"$", "title1 的 UTF-16LE 字节不同"),
        (r"(?m)^SetWindowTextW: rc=1 err=0$", "SetWindowTextW 失败"),
        (r"(?m)^title2: get_window_text_w_len=14 want_len=14 match=1$",
         "SetWindowTextW 后 GetWindowTextW 没逐字节读回 title2"),
        (r"(?m)^title2_bytes_ok=1$", "title2 不是逐字节相同"),
        (r"(?m)^title_utf16le_hex=" + hex2 + r"$", "title2 的 UTF-16LE 字节不同"),
        (r"(?m)^PostMessageW\(WM_CLOSE\)=1 err=0$",
         "PostMessageW(WM_CLOSE) 失败"),
        (r"(?m)^pump_after_close=1 close_msgs=1$",
         "WM_CLOSE 没派发到 WNDPROC（消息循环没跑起来）"),
        (r"(?m)^is_window_after_close=1$",
         "WM_CLOSE 之后窗口不该被自动销毁（与 qma 侧 WNDPROC 语义对齐）"),
        (r"(?m)^destroy_rc=1 err=0$", "DestroyWindow 失败"),
        (r"(?m)^is_window_after_destroy=0$", "DestroyWindow 之后 IsWindow≠0"),
        (r"(?m)^destroy_twice=0 err=5$",
         "第二次 DestroyWindow 的返回值不是 0/err=5（幂等语义的前提变了）"),
        (r"(?m)^destroy_msgs=1$", "WM_DESTROY 到达次数不是 1"),
        (r"(?m)^result=ok$", "探针没跑完"),
    ]
    bad = [why for pat, why in checks if re.search(pat, out) is None]
    if bad:
        return False, "；".join(bad)
    return True, ("C 探针：title1/title2 的 GetWindowTextW 读回与字面量逐字节相同"
                  "（含 é/中文）；WM_CLOSE→pump=1、窗口未自动销毁；"
                  "DestroyWindow 幂等（第二次 rc=0 err=5）")


def _parse_wh(s):
    """`"64x48"` → (64, 48)；解析不了返回 None。"""
    if not s:
        return None
    m = re.match(r"^(\d+)x(\d+)$", s.strip())
    return (int(m.group(1)), int(m.group(2))) if m else None


def _int_field(out, key, base=10):
    v = _win_field(out, key)
    if v is None:
        return None
    try:
        return int(v, base)
    except ValueError:
        return None


def _border_expected(out):
    """从探针输出的 GetSystemMetrics 度量推导非客户区四边宽度。"""
    fx = _int_field(out, "frame_x")
    fy = _int_field(out, "frame_y")
    cap = _int_field(out, "caption_y")
    if fx is None or fy is None or cap is None:
        return None
    return (fx, fy + cap, fx, fy)


def _winborder_selfcheck(out):
    """[2f] qma 夹具判据：几何全部来自 user32 原始读回（不是后端自述）。

    期望值从**探针自己读到的系统度量**推导：
      * client == 64×48（GetClientRect 实测）；
      * outer == adjusted（实际外框 == AdjustWindowRectEx 预测）；
      * border = (SM_CXFRAME, SM_CYFRAME+SM_CYCAPTION, SM_CXFRAME,
        SM_CYFRAME)，outer - client = (2*frame_x, 2*frame_y+caption_y)；
      * style 含 WS_OVERLAPPEDWINDOW 全部位（含 WS_CAPTION/WS_THICKFRAME）；
      * GetWindowTextW 读回的标题 UTF-16LE 逐字节等于夹具常量。
    """
    bad = []
    client = _parse_wh(_win_field(out, "client"))
    outer = _parse_wh(_win_field(out, "outer"))
    adjusted = _parse_wh(_win_field(out, "adjusted"))
    want = (64, 48)
    if client != want:
        bad.append("client=%s（期望 64x48）" % _win_field(out, "client"))
    if adjusted is None:
        bad.append("adjusted 缺失/不可解析")
    elif outer != adjusted:
        bad.append("outer=%s != adjusted=%s"
                   % (_win_field(out, "outer"), _win_field(out, "adjusted")))
    for key in ("client_rc", "window_rc", "client_to_screen_rc", "adjust_rc"):
        if _win_field(out, key) != "1":
            bad.append("%s=%s（期望 1）" % (key, _win_field(out, key)))
    exp = _border_expected(out)
    got = tuple(_int_field(out, "border_" + s) for s in ("l", "t", "r", "b"))
    if exp is None:
        bad.append("frame_x/frame_y/caption_y 缺失")
    elif got != exp:
        bad.append("border=%s（期望 %s）" % (got, exp))
    oc = _parse_wh(_win_field(out, "outer_minus_client"))
    if exp is not None and oc != (exp[0] + exp[2], exp[1] + exp[3]):
        bad.append("outer_minus_client=%s（期望 %dx%d）"
                   % (_win_field(out, "outer_minus_client"),
                      exp[0] + exp[2], exp[1] + exp[3]))
    style = _int_field(out, "style")
    if style is None:
        bad.append("style 缺失")
    elif (style & WS_OVERLAPPEDWINDOW) != WS_OVERLAPPEDWINDOW or \
            (style & WS_CAPTION) != WS_CAPTION:
        bad.append("style=0x%x 不含 WS_OVERLAPPEDWINDOW/WS_CAPTION" % style)
    want_hex = WINBORDER_TITLE.encode("utf-16-le").hex()
    if _win_field(out, "title_hex") != want_hex:
        bad.append("title_hex=%s（期望 %s）"
                   % (_win_field(out, "title_hex"), want_hex))
    if _win_field(out, "result") != "ok":
        bad.append("result=%s（期望 ok）" % _win_field(out, "result"))
    if bad:
        return False, "；".join(bad)
    return True, ("client=%s（GetClientRect 实测）、outer=%s == adjusted=%s；"
                  "border=(%d,%d,%d,%d) = SM_CXFRAME/SM_CYFRAME+SM_CYCAPTION；"
                  "style=0x%x 含 WS_CAPTION/WS_THICKFRAME；"
                  "GetWindowTextW 标题 %d 码元逐字节相同"
                  % (_win_field(out, "client"), _win_field(out, "outer"),
                     _win_field(out, "adjusted"), got[0], got[1], got[2], got[3],
                     style, len(WINBORDER_TITLE)))


def _border_probe_selfcheck(out):
    """[2g] C 探针判据：`GetWindowRect - GetClientRect` 差值 = 非客户区度量。

    与 [2f] 同一组期望，但这条链是 **mingw C**（不经过 qlmc/std），用来把
    "wine/user32 的原始语义"和"qlmc 后端的实现"分开。控制组
    `control_no_minmax` 只记录事实（wine 的最小跟踪尺寸夹取），不参与判定：
    有真实 WM 的环境里可能不出现夹取。
    """
    bad = []
    client = _parse_wh(_win_field(out, "client"))
    outer = _parse_wh(_win_field(out, "outer"))
    adjusted = _parse_wh(_win_field(out, "adjusted"))
    exp = _border_expected(out)
    if client != (64, 48):
        bad.append("client=%s（期望 64x48）" % _win_field(out, "client"))
    if adjusted is None or outer != adjusted:
        bad.append("outer=%s != adjusted=%s"
                   % (_win_field(out, "outer"), _win_field(out, "adjusted")))
    if exp is not None and adjusted is not None and \
            adjusted != (64 + 2 * exp[0], 48 + exp[1] + exp[3]):
        bad.append("adjusted=%s 与度量推导不一致" % (_win_field(out, "adjusted"),))
    got = tuple(_int_field(out, "border_" + s) for s in ("l", "t", "r", "b"))
    if exp is None:
        bad.append("非客户区度量缺失（frame_x/frame_y/caption_y）")
    elif got != exp:
        bad.append("border=%s（期望 %s）" % (got, exp))
    for key in ("client_ok", "outer_ok", "caption_ok", "border_ok"):
        if _win_field(out, key) != "1":
            bad.append("%s=%s（期望 1）" % (key, _win_field(out, key)))
    if _win_field(out, "result") != "ok":
        bad.append("result=%s（期望 ok）" % _win_field(out, "result"))
    if bad:
        return False, "；".join(bad)
    ctl = ""
    if _win_field(out, "control_clamped") == "1":
        ctl = ("；对照组（不处理 WM_GETMINMAXINFO）被夹到 client=%s —— "
               "这就是 v5.57 记为'装饰计算不正常'的真实原因"
               % _win_field(out, "control_client"))
    return True, ("C 探针：client=64x48、outer=adjusted=%s；"
                  "GetWindowRect-GetClientRect = border=(%d,%d,%d,%d) 与 "
                  "SM_CXFRAME/SM_CYFRAME/SM_CYCAPTION 一致%s"
                  % (_win_field(out, "adjusted"), got[0], got[1], got[2],
                     got[3], ctl))


def crit_win(tmp):
    if not have("wine"):
        record("[2] win 可跑", "SKIP", "缺 wine")
        record("[2c] win 真窗口（hwnd 非 0）", "SKIP", "缺 wine")
        record("[2d] win 标题 + 关闭消息循环（GetWindowTextW / WM_CLOSE）",
               "SKIP", "缺 wine")
        record("[2e] C 探针：GetWindowTextW 逐字节 + WM_CLOSE→pump=1",
               "SKIP", "缺 wine")
        record("[2f] win overlapped 外框（AdjustWindowRectEx / GetClientRect）",
               "SKIP", "缺 wine")
        record("[2g] C 探针：外框-客户区差值 = 非客户区度量", "SKIP", "缺 wine")
        return
    exe = os.path.join(tmp, "hello_win.exe")
    rc, txt = build("tests/gfx/gfx_hello_win.qma", "win", exe)
    if rc != 0:
        record("[2] win 可跑", "FAIL", "编译失败：\n" + txt)
        return

    # --- [2] 基线（回退路径）：显式没有 DISPLAY — wine 只走 GetDC(NULL) ---
    env0 = dict(ENV, DISPLAY="")
    print(f"    $ (无 DISPLAY) WINEDEBUG=-all wine {exe}")
    rc2, out, err = run(["wine", exe], timeout=120, env=env0)
    print("    " + (out or "").strip().replace("\n", "\n    "))
    if err.strip():
        print("    stderr: " + err.strip().replace("\n", "\n    "))
    m = re.search(r"client=(\d+)x(\d+)", out)
    if rc2 == 0 and m:
        hw = re.search(r"hwnd=(\d+)", out)
        record("[2] win 可跑（回退屏幕 DC）", "PASS",
               "rc=0 client=%sx%s hwnd=%s"
               % (m.group(1), m.group(2), hw.group(1) if hw else "?"))
    else:
        record("[2] win 可跑（回退屏幕 DC）", "FAIL",
               f"rc={rc2}（期望 0，且 stdout 有 client=WxH）")

    # --- [2c] 真窗口：Xvfb + 独立轻量前缀（自己的 wineserver 会话） ---
    xproc, disp = start_xvfb()
    wprefix = None
    try:
        if disp is None:
            record("[2c] win 真窗口（hwnd 非 0）", "SKIP",
                   "缺 Xvfb（真窗口需要 X server；回退屏幕 DC 路径仍 PASS）")
            record("[2d] win 标题 + 关闭消息循环（GetWindowTextW / WM_CLOSE）",
                   "SKIP", "缺 Xvfb（真窗口的标题/关闭语义必须在真窗口上测；"
                   "回退屏幕 DC 路径没有 HWND，不伪造）")
            record("[2e] C 探针：GetWindowTextW 逐字节 + WM_CLOSE→pump=1",
                   "SKIP", "缺 Xvfb（C 探针同样要真窗口；无显示时 "
                   "CreateWindowExW 返回 0+err=1400）")
            record("[2f] win overlapped 外框（AdjustWindowRectEx / GetClientRect）",
                   "SKIP", "缺 Xvfb（overlapped 客户区/外框必须在真窗口上测）")
            record("[2g] C 探针：外框-客户区差值 = 非客户区度量",
                   "SKIP", "缺 Xvfb（C 探针同样要真窗口；无显示时 "
                   "CreateWindowExW 返回 0+err=1400）")
        else:
            wprefix = make_win_prefix(tmp)
            env2 = dict(ENV, DISPLAY=disp)
            if wprefix:
                env2["WINEPREFIX"] = wprefix
            print("    $ WINEPREFIX=%s DISPLAY=%s wine %s"
                  % (wprefix or "(default)", disp, exe))
            rcw, outw, errw = run(["wine", exe], timeout=180, env=env2)
            print("    " + (outw or "").strip().replace("\n", "\n    "))
            if errw.strip():
                print("    stderr: " + errw.strip().replace("\n", "\n    "))
            hw = re.search(r"hwnd=(\d+)", outw)
            sp = re.search(r"screen_pix=(-?\d+)", outw)
            cw = re.search(r"client=(\d+)x(\d+)", outw)
            ok_client = bool(cw and cw.group(1) == "64" and cw.group(2) == "48")
            ok_hwnd = bool(hw and int(hw.group(1)) > 0)
            ok_pix = bool(sp and sp.group(1) == "16711935")
            want_hello_hex = WIN_HELLO_TITLE.encode("utf-16-le").hex()
            got_hello_hex = _win_field(outw, "title_hex")
            ok_title = got_hello_hex == want_hello_hex
            hello_style = _int_field(outw, "style")
            ok_style = (hello_style is not None and
                        (hello_style & WS_OVERLAPPEDWINDOW) == WS_OVERLAPPEDWINDOW
                        and (hello_style & WS_CAPTION) == WS_CAPTION)
            if rcw == 0 and ok_client and ok_hwnd and ok_pix and ok_title and ok_style:
                record("[2c] win 真窗口（hwnd 非 0）", "PASS",
                       "hwnd=%s client=64x48 style=0x%x（overlapped+WS_CAPTION）"
                       " title_hex=%s screen_pix=16711935"
                       "（窗口 DC 读回品红；DISPLAY=%s）"
                       % (hw.group(1), hello_style, want_hello_hex, disp))
            else:
                record("[2c] win 真窗口（hwnd 非 0）", "FAIL",
                       "rc=%d hwnd=%s client=%s style=%s title_hex=%s "
                       "screen_pix=%s（Xvfb+独立前缀下期望 hwnd≠0、"
                       "client=64x48、overlapped 样式、标题逐字节正确、"
                       "screen_pix=16711935）"
                       % (rcw, hw.group(1) if hw else "?",
                          "%sx%s" % (cw.group(1), cw.group(2)) if cw else "?",
                          hello_style if hello_style is not None else "?",
                          got_hello_hex if got_hello_hex is not None else "?",
                          sp.group(1) if sp else "?"))

            # --- [2d] 真窗口标题 + 关闭消息循环（v5.58）---
            #
            # 与 [2c] 同一个 Xvfb + 独立轻量前缀（真窗口环境），但判的是
            # "标题读回"与"关闭语义"：夹具 `tests/gfx/gfx_title_win.qma` 在
            # `SetWindowTextW` 之后用 `GetWindowTextW` 读回标题（脚本按
            # UTF-16LE 十六进制逐字节比），再用 `PostMessageW(hwnd, WM_CLOSE)`
            # 注入关闭、跑 `gfx_pump` 的消息循环，最后用
            # `gfx_win_destroy_count()` 证明 close 不重复销毁。
            tname = "[2d] win 标题 + 关闭消息循环（GetWindowTextW / WM_CLOSE）"
            tex = os.path.join(tmp, "title_win.exe")
            rc_t, txt_t = build("tests/gfx/gfx_title_win.qma", "win", tex)
            print(f"    $ wine build/qlmc.exe build tests/gfx/gfx_title_win.qma --target win -o {tex}")
            print("    " + (txt_t or "").replace("\n", "\n    "))
            if rc_t != 0:
                record(tname, "FAIL", "编译失败：" + (txt_t or ""))
            else:
                print("    $ WINEPREFIX=%s DISPLAY=%s wine %s"
                      % (wprefix or "(default)", disp, tex))
                rc_t2, out_t, err_t = run(["wine", tex], timeout=180, env=env2)
                print("    " + (out_t or "").strip().replace("\n", "\n    "))
                if err_t.strip():
                    print("    stderr: " + err_t.strip().replace("\n", "\n    "))
                ok_t, det_t = _win_title_selfcheck(out_t)
                if rc_t2 == 0 and ok_t:
                    record(tname, "PASS", det_t)
                else:
                    record(tname, "FAIL", "rc=%d；%s" % (rc_t2, det_t))

            # --- [2e] C 探针校准（mingw，可选）---
            #
            # 同一环境里的 mingw C 探针（不经过 qlmc/std）：把 wine/user32 的
            # 原始语义钉死。没有 mingw 时 SKIP 并写原因（不是 FAIL）。
            pname = "[2e] C 探针：GetWindowTextW 逐字节 + WM_CLOSE→pump=1"
            cc = shutil.which("x86_64-w64-mingw32-gcc")
            if not cc:
                record(pname, "SKIP", "缺 mingw-w64（x86_64-w64-mingw32-gcc）")
            else:
                pexe = os.path.join(tmp, "win_title_probe.exe")
                csrc = os.path.join(FIX, "win_title_probe.c")
                print("    $ x86_64-w64-mingw32-gcc -O1 -o %s "
                      "tests/gfx/win_title_probe.c -lgdi32 -luser32" % pexe)
                prc, pout, perr = run([cc, "-O1", "-o", pexe, csrc,
                                       "-lgdi32", "-luser32"], timeout=120)
                if (pout + perr).strip():
                    print("    " + (pout + perr).strip().replace("\n", "\n    "))
                if prc != 0:
                    record(pname, "FAIL", "C 探针编译失败 rc=%d" % prc)
                else:
                    print("    $ DISPLAY=%s wine %s" % (disp, pexe))
                    rcp, outp, errp = run(["wine", pexe], timeout=180, env=env2)
                    print("    " + (outp or "").strip().replace("\n", "\n    "))
                    if errp.strip():
                        print("    stderr: " + errp.strip().replace("\n", "\n    "))
                    ok_p, det_p = _c_probe_selfcheck(outp)
                    if rcp == 0 and ok_p:
                        record(pname, "PASS", det_p)
                    else:
                        record(pname, "FAIL", "rc=%d；%s" % (rcp, det_p))

            # --- [2f] overlapped 外框 / 客户区（qlmc 产物，user32 原始读回）---
            #
            # 与 [2c]/[2d]/[2e] 同一个 Xvfb + 独立轻量前缀。夹具
            # `tests/gfx/gfx_winborder.qma` 自己声明 user32 FFI，读回
            # GetClientRect / GetWindowRect / ClientToScreen / GWL_STYLE /
            # GetSystemMetrics / AdjustWindowRectEx —— 期望值在 Python 侧从
            # 探针输出的度量推导，所以"客户区严格 w×h + 外框 == 预测 +
            # 四边差值 == 非客户区度量"是三方对拍，不是后端自述。
            bname = "[2f] win overlapped 外框（AdjustWindowRectEx / GetClientRect）"
            bexe = os.path.join(tmp, "winborder.exe")
            rc_b, txt_b = build("tests/gfx/gfx_winborder.qma", "win", bexe)
            print(f"    $ wine build/qlmc.exe build tests/gfx/gfx_winborder.qma "
                  f"--target win -o {bexe}")
            print("    " + (txt_b or "").replace("\n", "\n    "))
            if rc_b != 0:
                record(bname, "FAIL", "编译失败：" + (txt_b or ""))
            else:
                print("    $ WINEPREFIX=%s DISPLAY=%s wine %s"
                      % (wprefix or "(default)", disp, bexe))
                rc_b2, out_b, err_b = run(["wine", bexe], timeout=180, env=env2)
                print("    " + (out_b or "").strip().replace("\n", "\n    "))
                if err_b.strip():
                    print("    stderr: " + err_b.strip().replace("\n", "\n    "))
                ok_b, det_b = _winborder_selfcheck(out_b)
                if rc_b2 == 0 and ok_b:
                    record(bname, "PASS", det_b)
                else:
                    record(bname, "FAIL", "rc=%d；%s" % (rc_b2, det_b))

            # --- [2g] C 探针：GetWindowRect - GetClientRect = 非客户区度量 ---
            #
            # mingw C（不经过 qlmc/std）证明同一组几何关系，并留一组
            # "不处理 WM_GETMINMAXINFO"的对照，记录 wine 的最小跟踪尺寸夹取。
            gname = "[2g] C 探针：外框-客户区差值 = 非客户区度量"
            cc_b = shutil.which("x86_64-w64-mingw32-gcc")
            if not cc_b:
                record(gname, "SKIP", "缺 mingw-w64（x86_64-w64-mingw32-gcc）")
            else:
                gexe = os.path.join(tmp, "win_border_probe.exe")
                gsrc = os.path.join(FIX, "win_border_probe.c")
                print("    $ x86_64-w64-mingw32-gcc -O1 -o %s "
                      "tests/gfx/win_border_probe.c -lgdi32 -luser32" % gexe)
                grc, gout, gerr = run([cc_b, "-O1", "-o", gexe, gsrc,
                                       "-lgdi32", "-luser32"], timeout=120)
                if (gout + gerr).strip():
                    print("    " + (gout + gerr).strip().replace("\n", "\n    "))
                if grc != 0:
                    record(gname, "FAIL", "C 探针编译失败 rc=%d" % grc)
                else:
                    print("    $ DISPLAY=%s wine %s" % (disp, gexe))
                    grc2, gout2, gerr2 = run(["wine", gexe], timeout=180,
                                             env=env2)
                    print("    " + (gout2 or "").strip().replace("\n", "\n    "))
                    if gerr2.strip():
                        print("    stderr: " + gerr2.strip().replace("\n", "\n    "))
                    ok_g, det_g = _border_probe_selfcheck(gout2)
                    if grc2 == 0 and ok_g:
                        record(gname, "PASS", det_g)
                    else:
                        record(gname, "FAIL", "rc=%d；%s" % (grc2, det_g))
    finally:
        if wprefix and have("wineserver"):
            run(["wineserver", "-k"], timeout=15,
                env=dict(ENV, WINEPREFIX=wprefix))
        if xproc is not None:
            xproc.terminate()
            try:
                xproc.wait(timeout=5)
            except Exception:
                xproc.kill()

    # 负向：**没有显示设备**时必须 rc≠0 + 明确诊断。
    #
    # 实测（如实记录）：`DISPLAY=""` 与 `env -u DISPLAY` 在本机**都不**
    # 触发失败 —— wine 仍然报 `GetSystemMetrics=1024x768`、`GetDC(NULL)`
    # 成功、`open` 返回句柄。原因是本机 `/tmp/.X11-unix` 里有别的会话的
    # X server 在跑（:0/:100），wine 的 X11 驱动退回去连上了。要真正复现
    # "无显示"需要独占的 X 命名空间（Linux mount namespace 里 hide 掉
    # `/tmp/.X11-unix`），本脚本不越权做 —— 所以这条判据只记"未复现"，
    # 见 docs/13-gfx.md「诚实边界」。**绝不写"应该能跑"**。
    env3 = dict(ENV, DISPLAY="")
    rc3, out3, err3 = run(["wine", exe], timeout=120, env=env3)
    print(f"    $ (无 DISPLAY) wine {exe}   -> rc={rc3}")
    if err3.strip():
        print("    stderr: " + err3.strip().replace("\n", "\n    "))
    if rc3 != 0 and ("win open failed" in err3 or "failed" in err3):
        record("[2b] win 无显示设备 → 明确失败", "PASS", f"rc={rc3}")
    else:
        record("[2b] win 无显示设备 → 明确失败", "SKIP",
               f"rc={rc3}：DISPLAY 为空时 wine 仍报 GetDC(NULL) 成功，"
               "本机复现不出'无显示'（原因未进一步定位；"
               "不动 mount namespace 无法把显示真正藏掉）")


# ---------------------------------------------------------------------------
# [3] elf 可跑（Xvfb）
# ---------------------------------------------------------------------------
def start_xvfb(screen="320x200x24"):
    """起一个 Xvfb；返回 (proc, display) 或 (None, None)。

    `screen` 是 `-screen 0` 的几何/深度。既有判据都用 320x200x24；
    [7] 的大窗口是 320x240，用 640x480x24 保证整个窗口在屏内。
    """
    if not have("Xvfb"):
        return None, None
    for n in range(90, 120):
        disp = ":%d" % n
        sock = "/tmp/.X11-unix/X%d" % n
        if os.path.exists(sock):
            continue
        p = subprocess.Popen(["Xvfb", disp, "-screen", "0", screen],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(50):
            time.sleep(0.1)
            if os.path.exists(sock):
                return p, disp
        p.terminate()
    return None, None


def crit_elf(tmp):
    exe = os.path.join(tmp, "hello_elf")
    rc, txt = build("tests/gfx/gfx_hello.qma", "elf", exe)
    print(f"    $ wine build/qlmc.exe build tests/gfx/gfx_hello.qma --target elf -o {exe}")
    print("    " + txt.replace("\n", "\n    "))
    if rc != 0:
        record("[3] elf 可跑", "FAIL", "编译失败：" + txt)
        return
    os.chmod(exe, 0o755)
    proc, disp = start_xvfb()
    if proc is None:
        record("[3] elf 可跑", "SKIP", "缺 Xvfb（apt-get install -y xvfb 后复跑）")
        return
    try:
        env2 = dict(ENV, DISPLAY=disp)
        print(f"    $ DISPLAY={disp} {exe}")
        rc2, out, err = run([exe], timeout=60, env=env2)
        print("    rc=%d" % rc2)
        print("    " + (out or "").strip().replace("\n", "\n    "))
        if err.strip():
            print("    stderr: " + err.strip().replace("\n", "\n    "))
        m = re.search(r"client=(\d+)x(\d+)", out)
        if rc2 == 0 and m:
            record("[3] elf 可跑", "PASS", f"rc=0 client={m.group(1)}x{m.group(2)}（DISPLAY={disp}）")
        else:
            record("[3] elf 可跑", "FAIL", f"rc={rc2}")

        # [4] 像素证据（同一进程的输出里）
        cs = re.search(r"cpu_cs=(\d+)", out)
        ds = re.search(r"dc_cs=(\d+)", out)
        if cs and ds:
            if cs.group(1) == ds.group(1):
                record("[4] 像素证据（PutImage→GetImage）", "PASS",
                       f"cpu_cs == dc_cs == {cs.group(1)}")
            else:
                record("[4] 像素证据（PutImage→GetImage）", "FAIL",
                       f"cpu_cs={cs.group(1)} dc_cs={ds.group(1)}")
        else:
            record("[4] 像素证据（PutImage→GetImage）", "FAIL", "输出里没有校验和")

        # [4b] 独立裁判：纯 Python X11 客户端（tests/gfx/x11_probe.py）在
        # 同一个 server 上重跑同一条链。它不经过 qlmc/std，只按协议发字节 ——
        # 用来区分"协议字段错"和"qlmc 产物错"：两边都通过才算像素证据成立。
        probe = os.path.join(FIX, "x11_probe.py")
        if os.path.exists(probe):
            print(f"    $ python3 {probe} --display {disp}")
            rc4, out4, err4 = run([sys.executable, probe, "--display", disp],
                                  timeout=30)
            print("    " + (out4 or "").strip().replace("\n", "\n    "))
            if err4.strip():
                print("    stderr: " + err4.strip().replace("\n", "\n    "))
            if rc4 == 0 and "match=True" in out4:
                m4 = re.search(r"cpu_cs=(\d+)", out4)
                record("[4b] 独立 Python X11 客户端对拍", "PASS",
                       f"match=True cpu_cs={m4.group(1) if m4 else '?'}")
            else:
                record("[4b] 独立 Python X11 客户端对拍", "FAIL",
                       f"rc={rc4}（期望 0 且 match=True）")

        # 负向：DISPLAY 指向不存在的 socket → rc≠0 + 明确诊断（不死等）
        bad = ":%d" % 199
        env3 = dict(ENV, DISPLAY=bad)
        t0 = time.time()
        print(f"    $ DISPLAY={bad} {exe}   (期望：rc≠0 且 stderr 有 x11 诊断)")
        rc3, out3, err3 = run([exe], timeout=30, env=env3)
        dt = time.time() - t0
        print("    rc=%d 用时=%.2fs" % (rc3, dt))
        if err3.strip():
            print("    stderr: " + err3.strip().replace("\n", "\n    "))
        if rc3 not in (0, -9) and ("x11" in err3 or "connect" in err3):
            record("[3b] elf 无 socket → 明确失败", "PASS", f"rc={rc3} 用时 {dt:.2f}s")
        else:
            record("[3b] elf 无 socket → 明确失败", "FAIL",
                   f"rc={rc3} 用时 {dt:.2f}s（期望非 0、非超时、有诊断）")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


def crit_arm64(tmp):
    """[5] arm64 执行判据：qemu-aarch64 + Xvfb，与 x86-64 **逐字节**对拍。

    这是 v5.56 块 4 新增的判据：x86 侧一直是"elf 能跑"的判据，arm64 侧过去
    被 qlmc 的发射层拒绝（记 SKIP）。现在 S 档 + 栈形参/窄化/动态清零 +
    I64FMT/CAT/syscall 都通了，同一份 `gfx_hello.qma` 在两端的 stdout 必须
    逐字节相同 —— 只比 rc 不够（图形判据的**数字**才是证据）。
    """
    if not have("qemu-aarch64"):
        record("[5] arm64 可跑", "SKIP", "缺 qemu-aarch64")
        return
    exe_x = os.path.join(tmp, "hello_elf_arm")
    exe_a = os.path.join(tmp, "hello_a64")
    rc_x, txt_x = build("tests/gfx/gfx_hello.qma", "elf", exe_x)
    rc_a, txt_a = build("tests/gfx/gfx_hello.qma", "arm64", exe_a)
    if rc_x != 0 or rc_a != 0:
        record("[5] arm64 可跑", "FAIL", f"编译失败 elf={rc_x} arm64={rc_a}")
        if txt_a:
            print("    " + txt_a.replace("\n", "\n    "))
        return
    os.chmod(exe_x, 0o755)
    os.chmod(exe_a, 0o755)
    proc, disp = start_xvfb()
    if proc is None:
        record("[5] arm64 可跑", "SKIP", "缺 Xvfb")
        return
    try:
        env2 = dict(ENV, DISPLAY=disp)
        print(f"    $ DISPLAY={disp} {exe_x}")
        rx, out_x, err_x = run([exe_x], timeout=60, env=env2)
        print(f"    $ DISPLAY={disp} qemu-aarch64 {exe_a}")
        ra, out_a, err_a = run(["qemu-aarch64", exe_a], timeout=120, env=env2)
        print(f"    rc: elf={rx} arm64={ra}")
        print("    -- x86-64 --")
        print("    " + (out_x or "").strip().replace("\n", "\n    "))
        print("    -- arm64 --")
        print("    " + (out_a or "").strip().replace("\n", "\n    "))
        if err_a.strip():
            print("    stderr: " + err_a.strip().replace("\n", "\n    "))
        if rx == 0 and ra == 0 and out_x == out_a and "client=" in out_a:
            record("[5] arm64 可跑（与 x86-64 逐字节相同）", "PASS",
                   f"{len(out_a.splitlines())} 行 stdout 相同（DISPLAY={disp}）")
        else:
            record("[5] arm64 可跑（与 x86-64 逐字节相同）", "FAIL",
                   f"rc elf={rx}/arm64={ra}")
        # 像素证据（arm64 侧自证：CPU 缓冲 vs X server 的 GetImage 读回）
        cs = re.search(r"cpu_cs=(\d+)", out_a)
        ds = re.search(r"dc_cs=(\d+)", out_a)
        if cs and ds and cs.group(1) == ds.group(1):
            record("[5b] arm64 像素证据（PutImage→GetImage）", "PASS",
                   f"cpu_cs == dc_cs == {cs.group(1)}")
        else:
            record("[5b] arm64 像素证据（PutImage→GetImage）", "FAIL",
                   "arm64 输出里没有相等的校验和")
        # 负向：DISPLAY 指向不存在的 socket → rc≠0 + 明确诊断。
        # 这条是"别拿罐头输出糊弄"的负控：真的连上 server 才有像素读回。
        bad = ":%d" % 199
        env3 = dict(ENV, DISPLAY=bad)
        t0 = time.time()
        rc3, out3, err3 = run(["qemu-aarch64", exe_a], timeout=60, env=env3)
        dt = time.time() - t0
        if err3.strip():
            print("    stderr: " + err3.strip().replace("\n", "\n    "))
        if rc3 not in (0, -9) and ("x11" in err3 or "connect" in err3):
            record("[5c] arm64 无 socket → 明确失败", "PASS",
                   f"rc={rc3} 用时 {dt:.2f}s")
        else:
            record("[5c] arm64 无 socket → 明确失败", "FAIL",
                   f"rc={rc3} 用时 {dt:.2f}s（期望非 0、非超时、有诊断）")
        # [5d] X11 协议编码对拍：纯函数部分两端必须逐字节相同
        enc_x = os.path.join(tmp, "enc_x")
        enc_a = os.path.join(tmp, "enc_a")
        rc1, _ = build("tests/gfx/gfx_x11_enc.qma", "elf", enc_x)
        rc2, _ = build("tests/gfx/gfx_x11_enc.qma", "arm64", enc_a)
        if rc1 == 0 and rc2 == 0:
            os.chmod(enc_x, 0o755)
            os.chmod(enc_a, 0o755)
            r1, o1, _ = run([enc_x], timeout=60)
            r2, o2, _ = run(["qemu-aarch64", enc_a], timeout=120)
            if r1 == 0 and r2 == 0 and o1 == o2:
                record("[5d] arm64 X11 协议编码逐字节相同", "PASS",
                       f"{len(o1.splitlines())} 行 request 字节相同")
            else:
                record("[5d] arm64 X11 协议编码逐字节相同", "FAIL",
                       f"rc elf={r1}/arm64={r2}")
        else:
            record("[5d] arm64 X11 协议编码逐字节相同", "FAIL", "编译失败")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


# ---------------------------------------------------------------------------
# [8] 窗口标题 WM_NAME（elf + arm64，独立 Python 客户端 GetProperty 读回）
# ---------------------------------------------------------------------------
TITLE_TEXT = "gfx wmname 56"          # 13 字节（非 4 的倍数，顺带压 pad 路径）
TITLE_PROBE = os.path.join(FIX, "x11_wmname.py")


def _title_probe(disp, expect_absent):
    """跑独立 Python X11 客户端；返回 (rc, stdout)。"""
    cmd = [sys.executable, TITLE_PROBE, "--display", disp]
    if expect_absent:
        cmd.append("--absent")
    else:
        cmd += ["--expect", TITLE_TEXT]
    print("    $ " + " ".join(cmd[1:]))
    rc, out, err = run(cmd, timeout=30)
    print("    " + (out or "").strip().replace("\n", "\n    "))
    if err.strip():
        print("    stderr: " + err.strip().replace("\n", "\n    "))
    return rc, out


def _title_end(cmd, disp, expect_absent):
    """跑一个端：起标题夹具 → 探针读 WM_NAME → 终止夹具。

    返回 (ok, detail, evidence)。`evidence` 是探针输出里的关键行
    （`window=... match=True` 或 `... absent=True`），直接写进判据 detail。
    """
    env2 = dict(ENV, DISPLAY=disp)
    if expect_absent:
        env2["GFX_TITLE_EMPTY"] = "1"
    print("    $ DISPLAY=%s %s" % (disp, " ".join(cmd)))
    proc = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, env=env2)
    try:
        time.sleep(0.4)
        if proc.poll() is not None:
            _o, e = proc.communicate(timeout=5)
            return (False, "夹具提前退出 rc=%d stderr=%r"
                    % (proc.returncode, (e or "").strip()), "")
        rc, out = _title_probe(disp, expect_absent)
        evidence = ""
        for ln in out.splitlines():
            if ln.startswith("window=") or "absent=True" in ln:
                evidence = ln
        want = "absent=True" if expect_absent else "match=True"
        return (rc == 0 and want in out), "探针 rc=%d" % rc, evidence
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


def crit_title(tmp):
    """[8] 标题：elf 与 arm64 各一次 GetProperty(WM_NAME) 逐字节读回。

    判据链路两端**各自独立**：qlmc 把它们编出来跑在 Xvfb 上；纯 Python
    客户端（`tests/gfx/x11_wmname.py`，不 import qlmc/std）向 X server 发
    `QueryTree` + `GetProperty(WM_NAME)`，读回字节必须与传入的 title
    逐字节相同。**X server 是裁判**，不是夹具自己说自己对。

    另测"空标题跳过"（`GFX_TITLE_EMPTY=1`）：窗口存在但**没有** WM_NAME。
    缺 Xvfb / qemu-aarch64 / 探针脚本时 SKIP 并写原因。
    """
    name = "[8] 窗口标题 WM_NAME（elf + arm64，GetProperty 读回）"
    if not have("Xvfb"):
        record(name, "SKIP", "缺 Xvfb（apt-get install -y xvfb 后复跑）")
        return
    if not have("qemu-aarch64"):
        record(name, "SKIP", "缺 qemu-aarch64（arm64 端必须实跑，不能只测 elf）")
        return
    if not os.path.exists(TITLE_PROBE):
        record(name, "SKIP", "缺 tests/gfx/x11_wmname.py")
        return
    exe_x = os.path.join(tmp, "title_elf")
    exe_a = os.path.join(tmp, "title_a64")
    rc_x, txt_x = build("tests/gfx/gfx_title.qma", "elf", exe_x)
    print(f"    $ wine build/qlmc.exe build tests/gfx/gfx_title.qma --target elf -o {exe_x}")
    print("    " + (txt_x or "").replace("\n", "\n    "))
    rc_a, txt_a = build("tests/gfx/gfx_title.qma", "arm64", exe_a)
    print(f"    $ wine build/qlmc.exe build tests/gfx/gfx_title.qma --target arm64 -o {exe_a}")
    print("    " + (txt_a or "").replace("\n", "\n    "))
    if rc_x != 0 or rc_a != 0:
        record(name, "FAIL", "编译失败 elf=%d arm64=%d" % (rc_x, rc_a))
        return
    os.chmod(exe_x, 0o755)
    os.chmod(exe_a, 0o755)
    proc, disp = start_xvfb()
    if proc is None:
        record(name, "SKIP", "缺 Xvfb（启动失败）")
        return
    try:
        ok_x, det_x, ev_x = _title_end([exe_x], disp, False)
        print("    [elf]   %s；%s" % (det_x, ev_x))
        ok_a, det_a, ev_a = _title_end(["qemu-aarch64", exe_a], disp, False)
        print("    [arm64] %s；%s" % (det_a, ev_a))
        ok_e, det_e, ev_e = _title_end([exe_x], disp, True)
        print("    [空标题] %s；%s" % (det_e, ev_e))
        want_hex = TITLE_TEXT.encode("utf-8").hex()
        if ok_x and ok_a and ok_e and want_hex in ev_x and want_hex in ev_a:
            record(name, "PASS",
                   "elf/arm64 的 WM_NAME 读回均为 wm_name_hex=%s（STRING，"
                   "逐字节等于 title）；空标题→无 WM_NAME" % want_hex)
        else:
            record(name, "FAIL", "elf(%s) arm64(%s) 空标题(%s)"
                   % (det_x, det_a, det_e))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


# ---------------------------------------------------------------------------
# [8b] 关闭语义 WM_DELETE_WINDOW（elf + arm64，独立客户端发 ClientMessage）
# ---------------------------------------------------------------------------
CLOSE_PROBE = os.path.join(FIX, "x11_close.py")


def _close_probe(disp):
    """跑独立 Python X11 客户端；返回 (rc, stdout)。"""
    cmd = [sys.executable, CLOSE_PROBE, "--display", disp]
    print("    $ " + " ".join(cmd[1:]))
    rc, out, err = run(cmd, timeout=45)
    print("    " + (out or "").strip().replace("\n", "\n    "))
    if err.strip():
        print("    stderr: " + err.strip().replace("\n", "\n    "))
    return rc, out


def _close_evidence(pout):
    """从探针输出里摘关键行（属性读回 / 事件投递 / 窗口消失）。"""
    keys = ("window=", "sent=", "window_gone=")
    return "；".join(ln for ln in pout.splitlines() if ln.startswith(keys))


def _close_events_ok(evidence):
    """探针输出必须同时出现：属性含 WM_DELETE_WINDOW、已发送、窗口已消失。"""
    for field in ("contains_wm_delete=True", "sent=1", "window_gone=1"):
        if field not in evidence:
            return False
    return True


def _close_end(cmd, disp, empty_title):
    """跑一个端：起关闭夹具 → 独立客户端发 ClientMessage → 等夹具退出。

    返回 `(ok, detail, evidence, fixture_stdout)`。
    """
    env2 = dict(ENV, DISPLAY=disp)
    if empty_title:
        env2["GFX_CLOSE_EMPTY"] = "1"
    print("    $ DISPLAY=%s %s" % (disp, " ".join(cmd)))
    proc = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, env=env2)
    try:
        time.sleep(0.4)
        if proc.poll() is not None:
            o, e = proc.communicate(timeout=5)
            return (False, "夹具提前退出 rc=%d stderr=%r"
                    % (proc.returncode, (e or "").strip()), "", o or "")
        rc_p, pout = _close_probe(disp)
        ev = _close_evidence(pout)
        try:
            out, err = proc.communicate(timeout=90)
        except subprocess.TimeoutExpired:
            proc.kill()
            out, err = proc.communicate()
            return (False, "探针 rc=%d；夹具 90s 未退出" % rc_p, ev, out or "")
        print("    " + (out or "").strip().replace("\n", "\n    "))
        if err.strip():
            print("    stderr: " + err.strip().replace("\n", "\n    "))
        ok = (rc_p == 0 and proc.returncode == 0
              and "pump_close=1" in out
              and "close_requested=1" in out
              and "close=0" in out)
        return (ok, "夹具 rc=%d 探针 rc=%d"
                % (proc.returncode, rc_p), ev, out)
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()


def crit_close(tmp):
    """[8b] 关闭语义：WM_PROTOCOLS 协商 + ClientMessage 投递 + pump 返回 1。

    **X server 是裁判**：独立纯 Python 客户端（`tests/gfx/x11_close.py`，
    不 import qlmc/std）从 server 读回 `WM_PROTOCOLS` 属性（必须是 ATOM[]、
    format=32、含 `WM_DELETE_WINDOW`），再按 ICCCM 发
    `ClientMessage(WM_PROTOCOLS, data[0]=WM_DELETE_WINDOW)`；qlmc 夹具的
    stdout（`pump_close=1`、`close_requested=1`）证明 `gfx_pump` 真的返回
    了 1。elf 与 arm64 的 stdout 逐字节相同 = 两端关闭语义一致；空标题端
    再跑一次，证明关闭协商不依赖 WM_NAME 分支。缺 Xvfb / qemu-aarch64 /
    探针脚本时 SKIP 并写原因。
    """
    name = ("[8b] 关闭语义 WM_DELETE_WINDOW"
            "（elf + arm64，独立客户端发 ClientMessage）")
    if not have("Xvfb"):
        record(name, "SKIP", "缺 Xvfb（apt-get install -y xvfb 后复跑）")
        return
    if not have("qemu-aarch64"):
        record(name, "SKIP", "缺 qemu-aarch64（arm64 端必须实跑，不能只测 elf）")
        return
    if not os.path.exists(CLOSE_PROBE):
        record(name, "SKIP", "缺 tests/gfx/x11_close.py")
        return
    exe_x = os.path.join(tmp, "close_elf")
    exe_a = os.path.join(tmp, "close_a64")
    rc_x, txt_x = build("tests/gfx/gfx_close.qma", "elf", exe_x)
    print(f"    $ wine build/qlmc.exe build tests/gfx/gfx_close.qma "
          f"--target elf -o {exe_x}")
    print("    " + (txt_x or "").replace("\n", "\n    "))
    rc_a, txt_a = build("tests/gfx/gfx_close.qma", "arm64", exe_a)
    print(f"    $ wine build/qlmc.exe build tests/gfx/gfx_close.qma "
          f"--target arm64 -o {exe_a}")
    print("    " + (txt_a or "").replace("\n", "\n    "))
    if rc_x != 0 or rc_a != 0:
        record(name, "FAIL", "编译失败 elf=%d arm64=%d" % (rc_x, rc_a))
        return
    os.chmod(exe_x, 0o755)
    os.chmod(exe_a, 0o755)
    proc, disp = start_xvfb()
    if proc is None:
        record(name, "SKIP", "缺 Xvfb（启动失败）")
        return
    try:
        ok_x, det_x, ev_x, out_x = _close_end([exe_x], disp, False)
        print("    [elf]   %s；%s" % (det_x, ev_x))
        ok_a, det_a, ev_a, out_a = _close_end(
            ["qemu-aarch64", exe_a], disp, False)
        print("    [arm64] %s；%s" % (det_a, ev_a))
        ok_e, det_e, ev_e, out_e = _close_end([exe_x], disp, True)
        print("    [空标题] %s；%s" % (det_e, ev_e))
        same = (out_x == out_a)
        same_e = (out_e == out_x)
        ev_ok = (_close_events_ok(ev_x) and _close_events_ok(ev_a)
                 and _close_events_ok(ev_e))
        if ok_x and ok_a and ok_e and same and same_e and ev_ok:
            record(name, "PASS",
                   "WM_PROTOCOLS 属性读回为 ATOM[] 且含 WM_DELETE_WINDOW；"
                   "ClientMessage 投递后 elf/arm64 的 gfx_pump 均返回 1"
                   "（pump_close=1、close_requested=1），两端 stdout 逐字节"
                   "相同；空标题端同样成立")
        else:
            record(name, "FAIL",
                   "elf(%s) arm64(%s) 空标题(%s) stdout同=%s 空标题同=%s "
                   "事件=%s"
                   % (det_x, det_a, det_e, same, same_e, ev_ok))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


# ---------------------------------------------------------------------------
# [6] 绘图原语回归扩面（clear / fill_rect / line / circle）
# ---------------------------------------------------------------------------
PRIM_STEPS = ("clear", "fillrect", "line", "circle")
PRIM_CMP_RE = re.compile(r"^(?:clear|fillrect|line|circle)_(?:cpu_cs|probe_bad)=\d+$")
PRIM_CPU_RE = re.compile(r"^(?:clear|fillrect|line|circle)_cpu_cs=\d+$")


def _prim_field(out, key):
    """取一行 `key=value` 的 value（没有就返回 None）。"""
    m = re.search(r"(?m)^" + re.escape(key) + r"=(\S+)$", out)
    return m.group(1) if m else None


def _prim_cmp_lines(out):
    """原语夹具 stdout 里可跨端比较的行（CPU 校验和 + 语义探针）。"""
    return [ln for ln in out.splitlines() if PRIM_CMP_RE.match(ln)]


def _prim_cpu_lines(out):
    """只取 `*_cpu_cs=` 四行（win CPU 侧 / Python 参考实现对拍用）。"""
    return [ln for ln in out.splitlines() if PRIM_CPU_RE.match(ln)]


def _first_diff(a, b):
    """逐行找第一处不同，返回人可读的说明（用于 FAIL 细节）。"""
    la, lb = a.splitlines(), b.splitlines()
    for i in range(max(len(la), len(lb))):
        x = la[i] if i < len(la) else "<EOF>"
        y = lb[i] if i < len(lb) else "<EOF>"
        if x != y:
            return "第 %d 行 左=%r / 右=%r" % (i + 1, x, y)
    return "行内容相同但行数/结尾不同"


def _prims_selfcheck(out):
    """检查一份原语夹具输出；返回 (ok, detail)。

    每步都必须成立：
      * `<step>_present=0`、`<step>_readback=0`（设备往返没报错）
      * `<step>_mismatch=false`（present 前的 CPU 缓冲 == 设备读回）
      * `<step>_probe_bad=0`（语义探针全对 —— 挡住"两端一起画空"）
      * `<step>_cpu_cs == <step>_dc_cs`（数字层面的同一件事）
      * `bad_total=0`
    """
    problems = []
    for step in PRIM_STEPS:
        c = _prim_field(out, step + "_cpu_cs")
        d = _prim_field(out, step + "_dc_cs")
        if c is None or d is None:
            problems.append("%s 缺 checksum" % step)
        elif c != d:
            problems.append("%s cpu_cs=%s != dc_cs=%s" % (step, c, d))
        for key, want in (("present", "0"), ("readback", "0"),
                          ("mismatch", "false"), ("probe_bad", "0")):
            got = _prim_field(out, step + "_" + key)
            if got is None:
                problems.append("%s 缺 %s" % (step, key))
            elif got != want:
                problems.append("%s_%s=%s（期望 %s）" % (step, key, got, want))
    bt = _prim_field(out, "bad_total")
    if bt is None:
        problems.append("缺 bad_total")
    elif bt != "0":
        problems.append("bad_total=%s（期望 0）" % bt)
    return (not problems), "；".join(problems)


def crit_prims(tmp):
    """[6] 绘图原语：clear / fill_rect / line / circle 四组逐组对拍。

    与 [3]/[4] 的 hello 像素证据同一条通路：每组画完先算 CPU 缓冲校验和，
    `gfx_present` 后 `gfx_readback`（X server 的 GetImage）再算设备侧校验和；
    两边必须相等。然后同一份源码编出的 elf 与 arm64 产物 stdout **逐字节
    相同** —— 只比 rc 不够，图形判据的**数字**才是证据。

    另有两条补充对拍：
      * [6d] win 端 CPU 侧（同样一段绘图代码）：三端 CPU 缓冲校验和相同；
      * [6e] 独立 Python 参考实现（tests/gfx/prims_ref.py）：挡住"两端一起
        画错但彼此一致"的假绿。
    """
    names = ("[6] 绘图原语（elf 自证）",
             "[6b] 绘图原语（arm64 自证）",
             "[6c] 原语 stdout elf/arm64 逐字节相同",
             "[6d] 原语三端 CPU 缓冲一致（win CPU 侧）",
             "[6e] 原语独立 Python 参考实现对拍")
    if not have("Xvfb"):
        for nm in names:
            record(nm, "SKIP", "缺 Xvfb（apt-get install -y xvfb 后复跑）")
        return

    exe_x = os.path.join(tmp, "prims_elf")
    rc_x, txt_x = build("tests/gfx/gfx_prims.qma", "elf", exe_x)
    print(f"    $ wine build/qlmc.exe build tests/gfx/gfx_prims.qma --target elf -o {exe_x}")
    print("    " + txt_x.replace("\n", "\n    "))
    out_x = ""
    rx = -1
    proc, disp = start_xvfb()
    if proc is None:
        for nm in names:
            record(nm, "SKIP", "缺 Xvfb（启动失败）")
        return
    try:
        # --- elf：编译 + 执行 + 自证 ---
        if rc_x != 0:
            record(names[0], "FAIL", "编译失败：" + (txt_x or ""))
        else:
            os.chmod(exe_x, 0o755)
            env2 = dict(ENV, DISPLAY=disp)
            print(f"    $ DISPLAY={disp} {exe_x}")
            rx, out_x, err_x = run([exe_x], timeout=60, env=env2)
            print("    rc=%d" % rx)
            print("    " + (out_x or "").strip().replace("\n", "\n    "))
            if err_x.strip():
                print("    stderr: " + err_x.strip().replace("\n", "\n    "))
            ok, det = _prims_selfcheck(out_x)
            if rx == 0 and ok:
                record(names[0], "PASS",
                       "clear/fillrect/line/circle 四组 cpu_cs==dc_cs、探针 0 失败"
                       "（DISPLAY=%s）" % disp)
            else:
                record(names[0], "FAIL", "rc=%d；%s" % (rx, det))

        # --- arm64：编译 + 执行 + 自证 + 与 elf 逐字节 ---
        if not have("qemu-aarch64"):
            record(names[1], "SKIP", "缺 qemu-aarch64")
            record(names[2], "SKIP", "缺 qemu-aarch64")
        else:
            exe_a = os.path.join(tmp, "prims_a64")
            rc_a, txt_a = build("tests/gfx/gfx_prims.qma", "arm64", exe_a)
            print(f"    $ qlmc build tests/gfx/gfx_prims.qma --target arm64 -o {exe_a}")
            print("    " + txt_a.replace("\n", "\n    "))
            if rc_a != 0:
                record(names[1], "FAIL", "编译失败：" + (txt_a or ""))
                record(names[2], "FAIL", "编译失败")
            else:
                os.chmod(exe_a, 0o755)
                env2 = dict(ENV, DISPLAY=disp)
                print(f"    $ DISPLAY={disp} qemu-aarch64 {exe_a}")
                ra, out_a, err_a = run(["qemu-aarch64", exe_a], timeout=120, env=env2)
                print("    rc=%d" % ra)
                print("    " + (out_a or "").strip().replace("\n", "\n    "))
                if err_a.strip():
                    print("    stderr: " + err_a.strip().replace("\n", "\n    "))
                ok_a, det_a = _prims_selfcheck(out_a)
                if ra == 0 and ok_a:
                    record(names[1], "PASS",
                           "clear/fillrect/line/circle 四组 cpu_cs==dc_cs、探针 0 失败"
                           "（DISPLAY=%s）" % disp)
                else:
                    record(names[1], "FAIL", "rc=%d；%s" % (ra, det_a))
                if rx == 0 and ra == 0 and out_a and out_x == out_a:
                    record(names[2], "PASS",
                           "%d 行 stdout 逐字节相同（DISPLAY=%s）"
                           % (len(out_a.splitlines()), disp))
                else:
                    record(names[2], "FAIL",
                           "rc elf=%d/arm64=%d；%s" % (rx, ra, _first_diff(out_x, out_a)))

        # --- [6d] win 端 CPU 侧：同一段绘图代码，三端 CPU 缓冲应一致 ---
        if not have("wine"):
            record(names[3], "SKIP", "缺 wine")
        elif len(_prim_cmp_lines(out_x)) < 2 * len(PRIM_STEPS):
            record(names[3], "SKIP",
                   "elf 原语输出不完整（%d/%d 行），无法对拍"
                   % (len(_prim_cmp_lines(out_x)), 2 * len(PRIM_STEPS)))
        else:
            exe_w = os.path.join(tmp, "prims_win.exe")
            rc_w, txt_w = build("tests/gfx/gfx_prims_win.qma", "win", exe_w)
            print(f"    $ wine build/qlmc.exe build tests/gfx/gfx_prims_win.qma --target win -o {exe_w}")
            print("    " + txt_w.replace("\n", "\n    "))
            if rc_w != 0:
                record(names[3], "FAIL", "编译失败：" + (txt_w or ""))
            else:
                print(f"    $ wine {exe_w}")
                rw, out_w, err_w = run(["wine", exe_w], timeout=120)
                print("    " + (out_w or "").strip().replace("\n", "\n    "))
                if err_w.strip():
                    print("    stderr: " + err_w.strip().replace("\n", "\n    "))
                lx = _prim_cmp_lines(out_x)
                lw = _prim_cmp_lines(out_w)
                if rw == 0 and lx == lw and len(lw) == 2 * len(PRIM_STEPS):
                    record(names[3], "PASS",
                           "win/elf 的 %d 行（cpu_cs+probe_bad）逐字节相同" % len(lx))
                else:
                    record(names[3], "FAIL",
                           "rc=%d；elf %d 行 / win %d 行；%s"
                           % (rw, len(lx), len(lw),
                              _first_diff("\n".join(lx), "\n".join(lw))))

        # --- [6e] 独立 Python 参考实现：挡"两端一起画错" ---
        ref = os.path.join(FIX, "prims_ref.py")
        if len(_prim_cpu_lines(out_x)) < len(PRIM_STEPS):
            record(names[4], "SKIP", "elf 原语输出不完整（%d/%d 行），无法对拍"
                   % (len(_prim_cpu_lines(out_x)), len(PRIM_STEPS)))
        elif not os.path.exists(ref):
            record(names[4], "SKIP", "缺 tests/gfx/prims_ref.py")
        else:
            print(f"    $ python3 {ref}")
            rr, out_r, err_r = run([sys.executable, ref], timeout=30)
            print("    " + (out_r or "").strip().replace("\n", "\n    "))
            if err_r.strip():
                print("    stderr: " + err_r.strip().replace("\n", "\n    "))
            wx = _prim_cpu_lines(out_x)
            wr = _prim_cpu_lines(out_r)
            if rr == 0 and wr == wx and len(wr) == len(PRIM_STEPS):
                record(names[4], "PASS",
                       "四组 cpu_cs 与独立 Python 参考实现逐字节相同（%s）"
                       % " ".join(x.split("=")[1] for x in wr))
            else:
                record(names[4], "FAIL",
                       "rc=%d；%s" % (rr, _first_diff("\n".join(wx), "\n".join(wr))))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


# ---------------------------------------------------------------------------
# [7] 大窗口分块 present（> 65529 像素；v5.56 增量）
# ---------------------------------------------------------------------------
BIG_W, BIG_H = 320, 240
PUT_IMAGE_MAX_PIX = 65529   # 与 std/x11.qma 的 X11_PUT_IMAGE_MAX_PIX 同值


def _bigwin_selfcheck(out):
    """检查 gfx_bigwin 的输出；返回 (ok, detail, cpu_cs)。"""
    problems = []

    def f(key):
        return _prim_field(out, key)

    for key, want in (("present", "0"), ("readback", "0"),
                      ("mismatch", "false"), ("probe_bad", "0"),
                      ("close", "0")):
        got = f(key)
        if got is None:
            problems.append("缺 %s" % key)
        elif got != want:
            problems.append("%s=%s（期望 %s）" % (key, got, want))
    m = re.search(r"(?m)^client=(\d+)x(\d+)$", out)
    if not m or (int(m.group(1)), int(m.group(2))) != (BIG_W, BIG_H):
        problems.append("client 不是 %dx%d" % (BIG_W, BIG_H))
    c, d = f("cpu_cs"), f("dc_cs")
    if c is None or d is None:
        problems.append("缺 cpu_cs/dc_cs")
    elif c != d:
        problems.append("cpu_cs=%s != dc_cs=%s（分块拼接后的像素不对）" % (c, d))
    rows, pix, nch = f("chunk_rows"), f("chunk_pix"), f("chunks")
    if rows is None or pix is None or nch is None:
        problems.append("缺分块参数")
    else:
        want_rows = PUT_IMAGE_MAX_PIX // BIG_W
        rows_i, pix_i, nch_i = int(rows), int(pix), int(nch)
        if rows_i != want_rows:
            problems.append("chunk_rows=%d（期望 %d）" % (rows_i, want_rows))
        if pix_i != rows_i * BIG_W or pix_i > PUT_IMAGE_MAX_PIX:
            problems.append("chunk_pix=%d（必须 = rows*w 且 ≤ %d）"
                            % (pix_i, PUT_IMAGE_MAX_PIX))
        want_ch = (BIG_H + rows_i - 1) // rows_i if rows_i > 0 else 0
        if nch_i != want_ch or nch_i < 2:
            problems.append("chunks=%d（期望 %d；必须 >1 才算分块）"
                            % (nch_i, want_ch))
    return (not problems), "；".join(problems), c


def crit_present_chunks(tmp):
    """[7] 大窗口分块 present：320x240 = 76800 像素 > 65529 单请求上限。

    v5.56 及以前 `_bk_present` 对超限窗口直接返回 `-4`（X11_ERR_TOO_BIG，
    负向对拍见 `docs/reports/GFX-PRESENT-REPORT.md`）；v5.56 增量改成按行分块：320 列
    → 204 行/块 = 65280 像素/块，每块带自己的 dst-y，最后一次
    `GetGeometry` 往返同步。判据：elf 与 arm64 各跑一次，present=0、
    整窗 cpu_cs == dc_cs（X server 的 GetImage 当裁判）、像素探针（含
    第 2 块与跨块缝上的方块）全对、两端 stdout 逐字节相同。
    """
    name_x = "[7] 大窗口分块 present（320x240）"
    name_a = "[7b] arm64 大窗口分块 present（与 x86-64 逐字节相同）"
    if not have("Xvfb"):
        record(name_x, "SKIP", "缺 Xvfb（apt-get install -y xvfb 后复跑）")
        record(name_a, "SKIP", "缺 Xvfb")
        return

    exe_x = os.path.join(tmp, "bigwin_elf")
    rc_x, txt_x = build("tests/gfx/gfx_bigwin.qma", "elf", exe_x)
    print(f"    $ wine build/qlmc.exe build tests/gfx/gfx_bigwin.qma --target elf -o {exe_x}")
    print("    " + txt_x.replace("\n", "\n    "))
    proc, disp = start_xvfb("640x480x24")
    if proc is None:
        record(name_x, "SKIP", "Xvfb 启动失败")
        record(name_a, "SKIP", "Xvfb 启动失败")
        return
    try:
        out_x, rx = "", -1
        if rc_x != 0:
            record(name_x, "FAIL", "编译失败：" + txt_x)
        else:
            os.chmod(exe_x, 0o755)
            env2 = dict(ENV, DISPLAY=disp)
            print(f"    $ DISPLAY={disp} {exe_x}")
            rx, out_x, err_x = run([exe_x], timeout=60, env=env2)
            print("    rc=%d" % rx)
            print("    " + (out_x or "").strip().replace("\n", "\n    "))
            if err_x.strip():
                print("    stderr: " + err_x.strip().replace("\n", "\n    "))
            ok, det, cs = _bigwin_selfcheck(out_x)
            if rx == 0 and ok:
                record(name_x, "PASS",
                       "present=0（旧实现 -4）；%s 块、%s 像素/块（≤ %d）；"
                       "整窗 cpu_cs == dc_cs == %s（DISPLAY=%s）"
                       % (_prim_field(out_x, "chunks"),
                          _prim_field(out_x, "chunk_pix"),
                          PUT_IMAGE_MAX_PIX, cs, disp))
            else:
                record(name_x, "FAIL", "rc=%d；%s" % (rx, det or "输出不完整"))

        # --- arm64：同一份源码，与 x86-64 逐字节对拍 ---
        if not have("qemu-aarch64"):
            record(name_a, "SKIP", "缺 qemu-aarch64")
        elif rc_x != 0:
            record(name_a, "SKIP", "elf 侧编译失败，无法对拍")
        else:
            exe_a = os.path.join(tmp, "bigwin_a64")
            rc_a, txt_a = build("tests/gfx/gfx_bigwin.qma", "arm64", exe_a)
            print(f"    $ qlmc build tests/gfx/gfx_bigwin.qma --target arm64 -o {exe_a}")
            print("    " + txt_a.replace("\n", "\n    "))
            if rc_a != 0:
                record(name_a, "FAIL", "编译失败：" + txt_a)
            else:
                os.chmod(exe_a, 0o755)
                env2 = dict(ENV, DISPLAY=disp)
                print(f"    $ DISPLAY={disp} qemu-aarch64 {exe_a}")
                ra, out_a, err_a = run(["qemu-aarch64", exe_a], timeout=120, env=env2)
                print("    rc=%d" % ra)
                print("    " + (out_a or "").strip().replace("\n", "\n    "))
                if err_a.strip():
                    print("    stderr: " + err_a.strip().replace("\n", "\n    "))
                ok_a, det_a, cs_a = _bigwin_selfcheck(out_a)
                if rx == 0 and ra == 0 and ok_a and out_x == out_a:
                    record(name_a, "PASS",
                           "%d 行 stdout 与 x86-64 逐字节相同；"
                           "整窗 cpu_cs == dc_cs == %s（DISPLAY=%s）"
                           % (len(out_a.splitlines()), cs_a, disp))
                else:
                    record(name_a, "FAIL",
                           "rc elf=%d/arm64=%d；%s"
                           % (rx, ra, det_a or _first_diff(out_x, out_a)))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


def main():
    print("== 三端图形接口判据（AGFX）==")
    print("cwd=%s" % ROOT)
    if not os.path.exists(QLMC):
        print("FAIL：找不到 build/qlmc.exe（先把 qlmc 编出来）")
        return 1
    tmp = tempfile.mkdtemp(prefix="agfx_")
    try:
        crit_compile(tmp)
        crit_win(tmp)
        crit_elf(tmp)
        crit_arm64(tmp)
        crit_prims(tmp)
        crit_present_chunks(tmp)
        crit_title(tmp)
        crit_close(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    npass = sum(1 for _, v, _ in _results if v == "PASS")
    nfail = sum(1 for _, v, _ in _results if v == "FAIL")
    nskip = sum(1 for _, v, _ in _results if v == "SKIP")
    print()
    print("== 汇总：%d PASS / %d FAIL / %d SKIP ==" % (npass, nfail, nskip))
    for name, v, d in _results:
        print("  %-6s %s%s" % (v, name, (" —— " + d) if d else ""))
    return 0 if nfail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
