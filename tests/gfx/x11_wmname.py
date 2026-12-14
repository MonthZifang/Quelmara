#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tests/gfx/x11_wmname.py —— 窗口标题（WM_NAME）的独立裁判

定位：`std/gfx_elf.gfx_elf_open(w, h, title, disp)` 的 `title` 到底有没有
送到 X server？本脚本**不经过 qlmc / std/x11 / std/gfx_elf**，只按 X11 1.0
协议发字节：连接 → Setup → QueryTree(root) 枚举子窗口 → 对每个子窗口发
`GetProperty(WM_NAME)`，把 server 返回的字节原样打印（文本 + 十六进制），
用于和夹具传入的 title **逐字节**比对。

它复用 `tests/gfx/x11_probe.py` 的连接/收包实现（同一套独立客户端写法），
只新增三个核心请求：

    InternAtom(opcode 16)   名字 → 原子 id
    QueryTree(opcode 15)    root 的子窗口列表
    GetProperty(opcode 20)  读回属性（Reply 头 32 字节 + 数据）

复跑（先起 Xvfb）：

    Xvfb :99 -screen 0 320x200x24 &
    python3 tests/gfx/x11_wmname.py --display :99 --expect "gfx wmname 56"
    # 期望：window=0x... type=STRING wm_name="gfx wmname 56"
    #        wm_name_hex=... match=True

空标题（`gfx_elf_open` 传 ""，按约定跳过 ChangeProperty）：

    python3 tests/gfx/x11_wmname.py --display :99 --absent
    # 期望：windows=N wm_name_count=0 absent=True

退出码：0 = 期望成立；1 = 不成立/超时；2 = X server 回 Error；
        3 = 没有 socket / 协议错位。
"""
import argparse
import os
import socket
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from x11_probe import X11, recvn  # noqa: E402

ANY_PROPERTY_TYPE = 0


def pad4(n):
    return (n + 3) & ~3


def intern_atom(x, name, only_if_exists):
    """InternAtom(opcode 16)：返回原子 id（0 = 不存在）。"""
    raw = name if isinstance(name, bytes) else name.encode()
    body = 2 + pad4(len(raw)) // 4
    req = struct.pack("<BBHHH", 16, 1 if only_if_exists else 0, body,
                      len(raw), 0)
    req += raw + b"\x00" * (pad4(len(raw)) - len(raw))
    x.send(req)
    p = x.wait_reply("InternAtom %s" % raw.decode(errors="replace"))
    return struct.unpack_from("<I", p, 8)[0]


def query_tree(x, wid):
    """QueryTree(opcode 15)：返回窗口 `wid` 的子窗口 id 列表。"""
    x.send(struct.pack("<BBHI", 15, 0, 2, wid))
    p = x.wait_reply("QueryTree")
    n = struct.unpack_from("<H", p, 16)[0]
    blob = recvn(x.sock, n * 4) if n else b""
    return list(struct.unpack("<%dI" % n, blob)) if n else []


def get_property(x, wid, prop, typ=ANY_PROPERTY_TYPE, offset=0, length=4096):
    """GetProperty(opcode 20)。

    返回 `(format, type_atom, n_items, bytes_after, data_bytes)`；
    属性不存在时 `type_atom == 0`、`n_items == 0`、data 为空。
    """
    x.send(struct.pack("<BBHIIIII", 20, 0, 6, wid, prop, typ,
                       offset, length))
    p = x.wait_reply("GetProperty")
    fmt = p[1]
    ptype = struct.unpack_from("<I", p, 8)[0]
    bytes_after = struct.unpack_from("<I", p, 12)[0]
    n_items = struct.unpack_from("<I", p, 16)[0]
    nbytes = n_items * (fmt // 8) if fmt else 0
    data = b""
    if nbytes:
        data = recvn(x.sock, pad4(nbytes))[:nbytes]
    return fmt, ptype, n_items, bytes_after, data


def show_bytes(data):
    """字节流的可读形态：可打印 ASCII 原样，其余 \\xNN。"""
    out = []
    for b in data:
        if 0x20 <= b <= 0x7E and b != 0x5C:  # 反斜杠也转义，避免歧义
            out.append(chr(b))
        else:
            out.append("\\x%02x" % b)
    return "".join(out)


def main():
    ap = argparse.ArgumentParser(description="X11 WM_NAME 独立裁判")
    ap.add_argument("--display", default=os.environ.get("DISPLAY", ":99"))
    ap.add_argument("--expect", default=None,
                    help="期望的标题文本（按 UTF-8 编码后逐字节比对）")
    ap.add_argument("--absent", action="store_true",
                    help="期望窗口存在但**没有** WM_NAME（空标题跳过）")
    ap.add_argument("--timeout", type=float, default=8.0,
                    help="等待窗口出现的秒数（默认 8）")
    a = ap.parse_args()
    if a.expect is None and not a.absent:
        print("用法：--expect <title> 或 --absent")
        return 1

    num = a.display.split(":")[-1].split(".")[0]
    if not os.path.exists("/tmp/.X11-unix/X" + num):
        print("x11 connect failed: no socket for DISPLAY=%s" % a.display)
        return 3

    expected = a.expect.encode("utf-8") if a.expect is not None else None
    x = X11(a.display)
    wm_name = intern_atom(x, b"WM_NAME", True)
    string = intern_atom(x, b"STRING", True)
    print("server: root=0x%x wm_name_atom=0x%x string_atom=0x%x expect=%r"
          % (x.root, wm_name, string, a.expect))
    if wm_name == 0:
        print("FAIL: server 上没有 WM_NAME 原子（没有任何窗口设过标题）")
        return 1

    deadline = time.time() + a.timeout
    last_rows = []
    while True:
        kids = query_tree(x, x.root)
        rows = []
        for wid in kids:
            fmt, ptype, nitems, after, data = get_property(x, wid, wm_name)
            rows.append((wid, fmt, ptype, nitems, data))
        last_rows = rows
        if a.absent:
            if kids:
                titled = [r for r in rows if r[2] != 0]
                if not titled:
                    print("windows=%d wm_name_count=0 absent=True"
                          % len(kids))
                    return 0
                print("FAIL: 期望没有 WM_NAME，但 %d 个窗口里有标题：" %
                      len(titled))
                for r in titled:
                    print("  window=0x%x wm_name_hex=%s wm_name=%s"
                          % (r[0], r[4].hex(), show_bytes(r[4])))
                return 1
        else:
            for wid, fmt, ptype, nitems, data in rows:
                if ptype == 0:
                    continue
                is_string = (ptype == string)
                ok = (data == expected) and is_string
                print("window=0x%x format=%d type=0x%x(%s) n_items=%d "
                      "wm_name_hex=%s wm_name=%s match=%s"
                      % (wid, fmt, ptype,
                         "STRING" if is_string else "other",
                         nitems, data.hex(), show_bytes(data), ok))
                if ok:
                    return 0
        if time.time() >= deadline:
            break
        time.sleep(0.1)

    print("TIMEOUT: %.1fs 内没有找到标题逐字节等于 %r 的窗口"
          % (a.timeout, a.expect))
    if not last_rows:
        print("  （root 下没有任何子窗口）")
    for wid, fmt, ptype, nitems, data in last_rows:
        if ptype == 0:
            print("  window=0x%x WM_NAME=<absent>" % wid)
        else:
            print("  window=0x%x format=%d type=0x%x n_items=%d "
                  "wm_name_hex=%s wm_name=%s"
                  % (wid, fmt, ptype, nitems, data.hex(), show_bytes(data)))
    return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except socket.timeout:
        print("TIMEOUT: no Reply (protocol desync)")
        sys.exit(3)
    except EOFError as e:
        print("EOF: %s" % e)
        sys.exit(3)
