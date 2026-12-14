#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""绘图原语的**独立 Python 参考实现**（AGFX 扩面判据用）

它不 import qlmc、不 import std、也不碰 X server —— 只按 `std/gfx.qma` 的
算法（clear / fill_rect / line / circle）在 Python 里重画 `gfx_prims.qma`
的同一串绘图，再用与 `gfx_checksum` 相同的公式算出整窗校验和。

用途（`tests/gfx_test.py` 的 [6e]）：
  * qlmc 编出的 elf / arm64 产物打印的 `*_cpu_cs` 是本脚本的**对拍对象**；
  * 两端一起画错（共享核心层的同一个 bug）时，两端仍会"逐字节相同"——
    这条判据是防止这种"假绿"的第二实现；
  * 它抓的是算法/算术层（含常量折叠、窄化）的错，不是 X11 协议层的错
    （协议层证据是 `tests/gfx/x11_probe.py` 的 [4b]）。

输出（与 `gfx_prims.qma` 的对应行同名，便于逐行 diff）：

    clear_cpu_cs=<n>
    fillrect_cpu_cs=<n>
    line_cpu_cs=<n>
    circle_cpu_cs=<n>

`std/gfx.qma` 的像素布局是 **8 字节/像素**、值 = 0x00BBGGRR（低位 R）；
校验和 = 对每个像素按 R、G、B 顺序 `h = ((h + v) * 16777619) & 0xFFFFFFFF`，
初值 2166136261（见 `std/gfx.qma` 的 `gfx_checksum` 注释）。
"""
import sys

W = 64
H = 48

# 与夹具相同的颜色常量（0x00BBGGRR）
BG = (16, 32, 48)
C1 = (255, 0, 0)
C2 = (0, 255, 0)
C3 = (0, 0, 255)
C4 = (255, 255, 255)


class Canvas:
    """一块 W×H 的 RGB 画布，语义逐条对应 std/gfx.qma。"""

    def __init__(self, w, h):
        self.w = w
        self.h = h
        self.px = [[(0, 0, 0)] * w for _ in range(h)]

    # -- 原语 -----------------------------------------------------------

    def clear(self, c):
        for y in range(self.h):
            for x in range(self.w):
                self.px[y][x] = c

    def pixel(self, x, y, c):
        if x < 0 or y < 0 or x >= self.w or y >= self.h:
            return
        self.px[y][x] = c

    def fill_rect(self, x, y, w, h, c):
        # 本版核心语义（std/gfx.qma gfx_fill_rect）：
        #   * 左/上为负 → 从 0 开始裁；
        #   * 右/下越界 → **整块丢弃**（不是部分裁剪）。
        if w <= 0 or h <= 0:
            return
        y0, y1 = max(y, 0), y + h
        if y1 > self.h:
            return
        x0, x1 = max(x, 0), x + w
        if x1 > self.w:
            return
        for yy in range(y0, y1):
            for xx in range(x0, x1):
                self.px[yy][xx] = c

    def line(self, x0, y0, x1, y1, c):
        # Bresenham，端点含；与 std/gfx.qma 逐分支同构。
        x, y = x0, y0
        if x0 == x1:
            a, b = (y0, y1) if y0 < y1 else (y1, y0)
            while a <= b:
                self.pixel(x0, a, c)
                a += 1
            return
        dx, dy = x1 - x0, y1 - y0
        adx, ady = abs(dx), abs(dy)
        sx = 1 if dx >= 0 else -1
        sy = 1 if dy >= 0 else -1
        err = adx - ady
        while True:
            self.pixel(x, y, c)
            if x == x1 and y == y1:
                return
            e2 = err * 2
            if e2 > -ady:
                err -= ady
                x += sx
            if e2 < adx:
                err += adx
                y += sy

    def circle(self, cx, cy, r, c):
        # 中点画圆，八分对称，只画轮廓；r <= 0 画一个点。
        if r <= 0:
            self.pixel(cx, cy, c)
            return
        x, y = r, 0
        err = 1 - r
        while x >= y:
            self.pixel(cx + x, cy + y, c)
            self.pixel(cx + y, cy + x, c)
            self.pixel(cx - y, cy + x, c)
            self.pixel(cx - x, cy + y, c)
            self.pixel(cx - x, cy - y, c)
            self.pixel(cx - y, cy - x, c)
            self.pixel(cx + y, cy - x, c)
            self.pixel(cx + x, cy - y, c)
            y += 1
            if err < 0:
                err += 2 * y + 1
            else:
                x -= 1
                err += 2 * (y - x) + 1

    # -- 校验和 ---------------------------------------------------------

    def checksum(self):
        h = 2166136261
        for row in self.px:
            for (r, g, b) in row:
                for v in (r, g, b):
                    h = ((h + v) * 16777619) & 0xFFFFFFFF
        return h


def main():
    cv = Canvas(W, H)
    out = []

    # ---- 1) clear ----
    cv.clear(BG)
    out.append(("clear", cv.checksum()))

    # ---- 2) fill_rect：多块 + 左上裁剪 + 右下越界整块丢弃 ----
    cv.fill_rect(2, 2, 6, 6, C1)
    cv.fill_rect(20, 4, 16, 10, C2)
    cv.fill_rect(-4, -4, 8, 8, C3)
    cv.fill_rect(60, 44, 8, 8, C4)
    out.append(("fillrect", cv.checksum()))

    # ---- 3) line：横 / 竖 / 斜 / 陡斜（端点含）----
    cv.line(0, 20, 30, 20, C1)
    cv.line(40, 0, 40, 30, C2)
    cv.line(2, 45, 20, 27, C3)
    cv.line(58, 2, 50, 40, C4)
    out.append(("line", cv.checksum()))

    # ---- 4) circle：r=7 与 r=9，八分对称，只画轮廓 ----
    cv.circle(16, 32, 7, C1)
    cv.circle(48, 16, 9, C2)
    out.append(("circle", cv.checksum()))

    for name, cs in out:
        print("%s_cpu_cs=%d" % (name, cs))
    return 0


if __name__ == "__main__":
    sys.exit(main())
