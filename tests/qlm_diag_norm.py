#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""qlm_diag_norm.py —— 诊断输出（stderr）的归一化比较（v4.300）。

## 为什么需要它

`tests/qlmc_test.py` 的差分判据一直是 **stdout + 退出码**，**不比 stderr**。
于是"两侧都 rc=1，但一边有诊断、一边静默"这类分叉**完全不被门禁看见** ——
v4.299 审计的 stderr 契约扫描在 118 条 CASES 里扫出 5 条：4 条是
`str.to_int()` 在 qlmc PE 侧静默（v4.300 已修），1 条是 `args()` 越界消息
（`index out of bounds` vs `vec index out of bounds`，属 §7.52 待修的真实分叉）。

## 为什么不直接全等

stderr 里会混入**环境相关内容**：

* 路径（`C:\\Users\\...`、`/root/Quelmara/...`）；
* 十六进制地址 / 句柄（`0x7ff6...`）；
* 错误码 / 行号 / 计数这类与环境或实现相关的十进制数；
* wine 自己的诊断行（`wine: ...`、`err:module:...`）—— CI 在 Windows 原生跑时没有。

所以比较分三步：**① 原始字节全等** → **② 归一化后全等** → **③ 都不等**才交给
调用方判定（真分叉 / 已知分叉 / 平台差异）。第 ② 步的规则集中在本文件，
`tests/qlmc_test.py`（门禁）与 `build/impl/*` 下的审计脚本共用同一份实现。

## 归一化规则（按顺序）

1. 解码为 UTF-8（非法字节替换，不抛异常）× 统一换行；
2. **丢弃 wine 自身的诊断行**（`wine:` / `wineserver:` / `err:module:` / `err:seh:`）：
   它们是运行环境噪声，不是被测程序的输出；
3. Windows 绝对路径 → `<path>`（`C:\a\b` / `C:/a/b`）；
4. POSIX 绝对路径 → `<path>`（至少两级，`/a/b`；`/` 单独不算，避免误伤分数/除法）；
5. `0x...` 十六进制 → `<hex>`；
6. 十进制数字 → `<errno>`（错误码/行号/计数与环境相关；**原始全等已在第 ① 步通过**，
   所以这一步只会放过"仅数字不同"的差异）；
7. 行尾空白 / 多余空行归一。

## 用法

```python
from qlm_diag_norm import compare_diag, normalize_diag

st = compare_diag(stderr_a, stderr_b)   # -> "same" | "norm_same" | "diff"
if st == "diff":
    print(normalize_diag(stderr_a), normalize_diag(stderr_b))
```

`QLM_DIAG_STRICT=1` 时禁用归一化（只认原始全等），用于排查"到底哪个字节不同"。
"""

import os
import re

_WINE_NOISE = re.compile(
    r"^(?:"
    # wine 的调试行可能带线程号前缀：`02dc:err:winediag:...`
    r"[0-9a-fA-F]{2,8}:(?:err|fixme|warn|trace):"
    r"|(?:err|fixme|warn|trace):"                    # err:module: / err:seh: ...
    r"|wine(?:server|diag)?:"                        # wine: / wineserver:
    # 容器/无显示环境下的固定噪声（不是被测程序输出）
    r"|error: XDG_RUNTIME_DIR is invalid or not set in the environment\."
    r")", re.IGNORECASE)

# Windows 绝对路径：C:\a\b / C:/a/b（贪婪到空白或引号）
_WIN_PATH = re.compile(r"\b[A-Za-z]:[\\/][^\s\"'<>|]*")
# POSIX 绝对路径：至少两级，例如 /root/Quelmara/Quelmara/build/x.exe
# 前后要求非路径字符，避免把 "a/b" 这类普通文本吃掉。
_POSIX_PATH = re.compile(r"(?<![\w./])/(?:[^\s/\"'<>|]+/)+[^\s/\"'<>|]+")
_HEX = re.compile(r"0x[0-9a-fA-F]+")
_DEC = re.compile(r"\b\d+\b")
_TRAIL = re.compile(r"[ \t]+$", re.M)
_BLANKS = re.compile(r"\n{3,}")


def _as_text(data):
    if isinstance(data, bytes):
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError:
            return data.decode("utf-8", "replace")
    return data or ""


def strip_noise_lines(data):
    """删掉 wine 自身的诊断行（与 `normalize_diag` 第 2 步同一份规则）。

    `normalize_diag` 是自己用的；但"取首行/逐字节比较"的判据（如
    `tests/qlmc_test.py` 的 `_diag_body()`、INT64_MIN 的 stderr 断言）
    必须**先**剥掉噪声行，否则 `error: XDG_RUNTIME_DIR ...` /
    `err:winediag:nodrv_*` / `err:hid:*` 会顶替真正的诊断正文 ——
    M29 的 8 条环境假红就是这条。返回 str；其余行序与内容不动。
    """
    s = _as_text(data).replace("\r\n", "\n").replace("\r", "\n")
    return "\n".join(line for line in s.split("\n")
                     if not _WINE_NOISE.match(line.strip()))


def normalize_diag(data):
    """把诊断输出归一化成"可跨环境比较"的文本（规则见模块头）。

    `data` 可以是 bytes 或 str；返回 str。**不修改仓库任何状态。**
    """
    s = strip_noise_lines(data)
    s = _WIN_PATH.sub("<path>", s)
    s = _POSIX_PATH.sub("<path>", s)
    s = _HEX.sub("<hex>", s)
    s = _DEC.sub("<errno>", s)
    s = _TRAIL.sub("", s)
    s = _BLANKS.sub("\n\n", s)
    return s.strip()


def compare_diag(a, b):
    """比较两侧 stderr。

    返回 `"same"`（原始字节全等）/ `"norm_same"`（归一化后全等）/ `"diff"`。
    `QLM_DIAG_STRICT=1` 时只返回 same/diff（不做归一化）。
    """
    ba = a if isinstance(a, bytes) else (a or "").encode("utf-8")
    bb = b if isinstance(b, bytes) else (b or "").encode("utf-8")
    if ba == bb:
        return "same"
    if os.environ.get("QLM_DIAG_STRICT") == "1":
        return "diff"
    return "norm_same" if normalize_diag(ba) == normalize_diag(bb) else "diff"


if __name__ == "__main__":  # 手动调试：python tests/qlm_diag_norm.py "<a>" "<b>"
    import sys
    if len(sys.argv) >= 3:
        print(compare_diag(sys.argv[1].encode(), sys.argv[2].encode()))
        print("A:", normalize_diag(sys.argv[1]))
        print("B:", normalize_diag(sys.argv[2]))
