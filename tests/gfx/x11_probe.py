#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tests/gfx/x11_probe.py —— 纯 Python X11 参考客户端（无第三方库）

定位：`std/x11` / `std/gfx_elf` 的**独立裁判**。它不做任何抽象，直接按
X11 1.0 协议把字节发到 `/tmp/.X11-unix/X<n>`，用来回答两个问题：

  1. 同一组字段，纯 Python 发能成功吗？（区分"协议字段错"与"qlmc 编错"）
  2. server 对 qlmc 产物的 Error 是哪条请求、哪个错误码？

默认跑完整判据链：Setup → CreateWindow → ChangeWindowAttributes(事件订阅)
→ CreateGC → MapWindow → GetGeometry(同步) → PutImage(4×4 洋红) →
GetImage(整窗读回)，比较 CPU 缓冲与 server 读回的校验和（与
`std/gfx.gfx_checksum_rect` 同一 FNV 混合）。

复跑（先起 Xvfb）：

    Xvfb :99 -screen 0 320x200x24 &
    python3 tests/gfx/x11_probe.py --display :99
    # 期望：pix(4,4)=0x00ff00ff  cpu_cs=3375135557  dev_cs=3375135557  match=True

复现 v5.55 的失败形态（可组合）：

    python3 tests/gfx/x11_probe.py --display :99 --wid-hex 0x100001
        # → ERROR code=14 IDChoice（资源 id 不在 base 空间）
    python3 tests/gfx/x11_probe.py --display :99 --len 10 --with-title
        # → ERROR code=16 BadLength（CreateWindow 多塞了 title）
    python3 tests/gfx/x11_probe.py --display :99 --len 9 --with-title
        # → 无 Reply（title 留在流里，请求错位，read 阻塞；本脚本会超时退出）

退出码：0 = 整条链通过；1 = 校验和不一致；2 = server 回 Error；
3 = 超时/协议错位。
"""
import argparse
import os
import socket
import struct
import sys

W, H = 64, 48
MAGENTA = 0x00FF00FF  # gfx_rgb(255, 0, 255)


def recvn(sock, n):
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise EOFError("eof after %d/%d bytes" % (len(buf), n))
        buf += chunk
    return buf


def checksum_rect(px, width, x, y, rw, rh):
    """与 std/gfx.gfx_checksum_rect 相同的 FNV 混合（逐像素 R,G,B）。"""
    hv = 2166136261
    for yy in range(y, y + rh):
        for xx in range(x, x + rw):
            v = px[yy * width + xx] & 0xFFFFFF
            for c in (v & 0xFF, (v >> 8) & 0xFF, (v >> 16) & 0xFF):
                hv = ((hv + c) * 16777619) & 0xFFFFFFFF
    return hv


class X11:
    def __init__(self, display):
        num = display.split(":")[-1].split(".")[0]
        path = "/tmp/.X11-unix/X%s" % num
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(path)
        # Setup 请求 12 字节：'l'(LSBFirst) + pad + 11.0 + 0 认证长度 + pad
        self.sock.sendall(struct.pack("<BBHHHHH", 0x6C, 0, 11, 0, 0, 0, 0))
        success, rlen, major, minor, tlen = struct.unpack("<BBHHH", recvn(self.sock, 8))
        if success != 1:
            reason = recvn(self.sock, rlen) if rlen else b""
            raise SystemExit("X server refused setup: %r" % reason)
        data = recvn(self.sock, tlen * 4)
        self.release = struct.unpack_from("<I", data, 0)[0]
        self.base = struct.unpack_from("<I", data, 4)[0]
        self.mask = struct.unpack_from("<I", data, 8)[0]
        vendor_len = struct.unpack_from("<H", data, 16)[0]
        nformats = data[21]
        # X11 1.0 §8.1：固定头 32 字节（含 4 pad）后是 vendor，再是 formats
        off = 32 + ((vendor_len + 3) & ~3) + nformats * 8
        self.root = struct.unpack_from("<I", data, off)[0]
        self.visual = struct.unpack_from("<I", data, off + 32)[0]
        self.depth = data[off + 38]
        self.sock.settimeout(5)

    def send(self, blob):
        self.sock.sendall(blob)

    def wait_reply(self, what):
        """读 32 字节包，跳过事件；Error 打印原文并以 code 2 退出。"""
        while True:
            p = recvn(self.sock, 32)
            rtype = p[0] & 0x7F
            if rtype == 1:
                return p
            if rtype == 0:
                ecode = p[1]
                seq = struct.unpack_from("<H", p, 2)[0]
                bad = struct.unpack_from("<I", p, 4)[0]
                major = p[10]
                minor = struct.unpack_from("<H", p, 8)[0]
                print("ERROR code=%d seq=%d bad_value=0x%x major=%d minor=%d (%s)"
                      % (ecode, seq, bad, major, minor, what))
                sys.exit(2)
            # 其他事件（MapNotify/Expose/...）：丢弃后继续等 Reply
            print("  (event type=%d, skipped)" % rtype)


def main():
    ap = argparse.ArgumentParser(description="纯 Python X11 参考客户端")
    ap.add_argument("--display", default=os.environ.get("DISPLAY", ":99"))
    ap.add_argument("--wid-hex", type=lambda s: int(s, 0), default=None,
                    help="覆盖窗口 id（复现 IDChoice 用）")
    ap.add_argument("--len", type=int, default=None,
                    help="覆盖 CreateWindow 的 length 字段（复现 BadLength 用）")
    ap.add_argument("--with-title", action="store_true",
                    help="在 CreateWindow 请求体尾部多塞 'gfx\\0'（复现 v5.55 形态）")
    a = ap.parse_args()
    if not os.path.exists("/tmp/.X11-unix/X" + a.display.split(":")[-1].split(".")[0]):
        print("x11 connect failed: no socket for DISPLAY=%s" % a.display)
        return 3

    x = X11(a.display)
    print("server: root=0x%x visual=0x%x depth=%d base=0x%x mask=0x%x"
          % (x.root, x.visual, x.depth, x.base, x.mask))
    wid = a.wid_hex if a.wid_hex is not None else (x.base | 1)
    gc = x.base | 2

    # ---- CreateWindow：**协议没有 window-name 字段**，length = 8+n_vals ----
    nvals = 1
    length = a.len if a.len is not None else 8 + nvals
    req = struct.pack("<BBHIIhhhhhhII", 1, x.depth, length, wid, x.root,
                      0, 0, W, H, 0, 1, x.visual, 0x2)  # CWBackPixel
    req += struct.pack("<I", 0)                          # 黑
    if a.with_title:
        req += b"gfx\x00"
    print("CreateWindow bytes: %s" % req.hex())
    x.send(req)

    # ---- 事件订阅 = ChangeWindowAttributes(opcode 2)+CWEventMask ----
    x.send(struct.pack("<BBHIII", 2, 0, 4, wid, 0x800, 0x428000))
    x.send(struct.pack("<BBHIII", 55, 0, 4, gc, wid, 0))  # CreateGC
    x.send(struct.pack("<BBHI", 8, 0, 2, wid))            # MapWindow

    def sync():
        x.send(struct.pack("<BBHI", 14, 0, 2, wid))       # GetGeometry
        p = x.wait_reply("GetGeometry")
        return struct.unpack_from("<HH", p, 16)

    sw, sh = sync()
    print("GetGeometry -> (%d, %d)" % (sw, sh))

    # ---- PutImage：black + 4x4 洋红 @ (4,4) ----
    px = [0] * (W * H)
    for yy in range(4, 8):
        for xx in range(4, 8):
            px[yy * W + xx] = MAGENTA
    raw = b"".join(struct.pack("<I", v) for v in px)
    body = 6 + len(px)  # 含 4 字节请求头
    hdr = struct.pack("<BBHIIHHHHBBH", 72, 2, body, wid, gc, W, H, 0, 0, 0, x.depth, 0)
    assert len(hdr) == 24
    x.send(hdr + raw)
    print("PutImage words=%d bytes=%d" % (body, len(hdr) + len(raw)))
    print("sync after PutImage ->", sync())

    # ---- GetImage：数据量 = reply.length*4（Reply 头没有 size 字段）----
    x.send(struct.pack("<BBHIHHHHI", 73, 2, 5, wid, 0, 0, W, H, 0xFFFFFFFF))
    p = x.wait_reply("GetImage")
    nbytes = struct.unpack_from("<I", p, 4)[0] * 4
    blob = recvn(x.sock, nbytes)
    got = [struct.unpack_from("<I", blob, i * 4)[0] & 0xFFFFFF for i in range(nbytes // 4)]
    print("GetImage reply: depth=%d visual=0x%x bytes=%d len_words=%d"
          % (p[1], struct.unpack_from("<I", p, 8)[0], nbytes, nbytes // 4))
    cpu_cs = checksum_rect(px, W, 4, 4, 4, 4)
    dev_cs = checksum_rect(got, W, 4, 4, 4, 4)
    print("pix(4,4)=0x%08x  cpu_cs=%d  dev_cs=%d  match=%s"
          % (got[4 * W + 4], cpu_cs, dev_cs, cpu_cs == dev_cs))
    return 0 if cpu_cs == dev_cs else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except socket.timeout:
        print("TIMEOUT: no Reply (protocol desync; see --len/--with-title)")
        sys.exit(3)
    except EOFError as e:
        print("EOF: %s" % e)
        sys.exit(3)
