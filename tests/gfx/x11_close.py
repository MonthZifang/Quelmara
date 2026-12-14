#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tests/gfx/x11_close.py —— WM_DELETE_WINDOW 关闭语义的独立裁判

定位：`std/gfx_elf` 建窗后到底有没有做 ICCCM 关闭协商？"用户点关闭 →
`gfx_pump` 返回 1"的端到端链路能不能成立？本脚本**不经过 qlmc / std/x11 /
std/gfx_elf**，只按 X11 1.0 协议发字节：

    Setup → InternAtom(WM_PROTOCOLS) / InternAtom(WM_DELETE_WINDOW)
          → QueryTree(root) 枚举子窗口
          → GetProperty(WM_PROTOCOLS, ATOM[]) 读回属性
          → 对含 WM_DELETE_WINDOW 的窗口发
            SendEvent(ClientMessage(message_type=WM_PROTOCOLS,
                                    data[0]=WM_DELETE_WINDOW))
          → 等窗口消失（夹具收到关闭请求后 gfx_close 关连接 → server 销毁窗口）

X server 是裁判：属性值来自 server，事件链路也由 server 投递。本脚本的
退出码只反映"server 上看到的事实"，qlmc 夹具的 stdout（`pump_close=1`）由
`tests/gfx_test.py` 另行核对。

复跑（先起 Xvfb）：

    Xvfb :98 -screen 0 320x200x24 &
    DISPLAY=:98 /tmp/wmd/close_elf &        # 夹具保持窗口，循环 gfx_pump
    python3 tests/gfx/x11_close.py --display :98
    # 期望：window=0x... wm_protocols_hex=... contains_wm_delete=True
    #        sent=1 window_gone=1

退出码：0 = 属性读回 + ClientMessage 投递 + 窗口消失都成立；
        1 = 超时/属性不含 WM_DELETE_WINDOW/窗口没消失；
        2 = X server 回 Error；3 = 没有 socket / 协议错位。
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
XA_ATOM = 4
CLIENT_MESSAGE = 33
SEND_EVENT = 25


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


def send_wm_delete(x, wid, wm_protocols, wm_delete):
    """向 `wid` 发 ClientMessage(WM_PROTOCOLS, data[0]=WM_DELETE_WINDOW)。

    SendEvent(opcode 25)：`[25][propagate=0][length=11]` + destination(4) +
    event-mask(4) + event(32)。event-mask = 0 = 投给**创建窗口的客户端**
    （X11 1.0 §11.2；窗口管理器发关闭请求的标准形态，不需要客户端额外
    订阅 ClientMessage —— 它本来也不是可订阅的事件掩码）。
    """
    ev = struct.pack("<BBHII", CLIENT_MESSAGE, 32, 0, wid, wm_protocols)
    ev += struct.pack("<IIIII", wm_delete, 0, 0, 0, 0)
    assert len(ev) == 32, len(ev)
    req = struct.pack("<BBHII", SEND_EVENT, 0, 11, wid, 0) + ev
    assert len(req) == 44, len(req)
    x.send(req)


def atom_words(data):
    """把 format=32 的属性字节解成 CARD32 列表（小端）。"""
    n = len(data) // 4
    return list(struct.unpack("<%dI" % n, data[:n * 4])) if n else []


def main():
    ap = argparse.ArgumentParser(description="X11 WM_DELETE_WINDOW 独立裁判")
    ap.add_argument("--display", default=os.environ.get("DISPLAY", ":99"))
    ap.add_argument("--timeout", type=float, default=10.0,
                    help="等窗口出现的秒数（默认 10）")
    ap.add_argument("--gone-timeout", type=float, default=10.0,
                    help="发完 ClientMessage 后等窗口消失的秒数（默认 10）")
    a = ap.parse_args()

    num = a.display.split(":")[-1].split(".")[0]
    if not os.path.exists("/tmp/.X11-unix/X" + num):
        print("x11 connect failed: no socket for DISPLAY=%s" % a.display)
        return 3

    x = X11(a.display)
    # only_if_exists=True：两个原子必须**已经**被某个客户端 intern 过
    # （建窗路径先 InternAtom —— 返回 0 就说明关闭协商没做）。
    wm_protocols = intern_atom(x, b"WM_PROTOCOLS", True)
    wm_delete = intern_atom(x, b"WM_DELETE_WINDOW", True)
    print("server: root=0x%x wm_protocols_atom=0x%x wm_delete_atom=0x%x"
          % (x.root, wm_protocols, wm_delete))
    if wm_protocols == 0:
        print("FAIL: server 上没有 WM_PROTOCOLS 原子（建窗路径没 InternAtom）")
        return 1
    if wm_delete == 0:
        print("FAIL: server 上没有 WM_DELETE_WINDOW 原子（建窗路径没 InternAtom）")
        return 1

    deadline = time.time() + a.timeout
    target = None
    last_rows = []
    while True:
        kids = query_tree(x, x.root)
        rows = []
        for wid in kids:
            fmt, ptype, nitems, after, data = get_property(
                x, wid, wm_protocols)
            rows.append((wid, fmt, ptype, nitems, data))
        last_rows = rows
        for wid, fmt, ptype, nitems, data in rows:
            if ptype != XA_ATOM or fmt != 32:
                continue
            words = atom_words(data)
            print("window=0x%x wm_protocols_hex=%s words=%s "
                  "contains_wm_delete=%s"
                  % (wid, data.hex(), ",".join("0x%x" % w for w in words),
                     wm_delete in words))
            if wm_delete in words:
                target = wid
                break
        if target is not None:
            break
        if time.time() >= deadline:
            break
        time.sleep(0.1)

    if target is None:
        print("TIMEOUT: %.1fs 内没有找到 WM_PROTOCOLS 含 0x%x 的窗口"
              % (a.timeout, wm_delete))
        if not last_rows:
            print("  （root 下没有任何子窗口）")
        for wid, fmt, ptype, nitems, data in last_rows:
            print("  window=0x%x format=%d type=0x%x n_items=%d "
                  "wm_protocols_hex=%s"
                  % (wid, fmt, ptype, nitems, data.hex()))
        return 1

    send_wm_delete(x, target, wm_protocols, wm_delete)
    print("sent=1 wid=0x%x client_message=ClientMessage(WM_PROTOCOLS, "
          "data[0]=WM_DELETE_WINDOW)" % target)

    # 关闭链路成立的旁证：夹具收到 pump=1 后 gfx_close 关连接，server 随之
    # 销毁窗口。窗口 id 从 root 的子窗口表里消失 = 关闭链路真的走完了。
    gone_deadline = time.time() + a.gone_timeout
    while True:
        kids = query_tree(x, x.root)
        if target not in kids:
            print("window_gone=1 wid=0x%x" % target)
            return 0
        if time.time() >= gone_deadline:
            break
        time.sleep(0.1)

    print("FAIL: 发完 ClientMessage 后 %.1fs 窗口 0x%x 仍在（夹具没退出？）"
          % (a.gone_timeout, target))
    print("window_gone=0")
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
