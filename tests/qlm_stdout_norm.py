#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""qlm_stdout_norm.py —— stdout 的**时间戳归一化**（v5.28，BACKLOG B009）。

## 为什么需要它

差分门禁（`tests/qlmc_test.py` 的 `CASES`、`tools/dev/diff_sweep.py` 的
四格）的硬判据是 **stdout 逐字节一致 + 退出码一致**。这个判据对确定性
夹具是对的，但对**输出带墙钟时间戳**的夹具是**结构性假红**：

    [INFO] 2026-12-13T22:19:41.617+00:00 out-line

stage-0 与 qlmc 各跑一次，时间戳差几十毫秒，逐字节永远不可能相等。
B009（`tests/log_streams.qma`）就是这种夹具：它测的是 `std/log` 的
**通道分流**（out 走 stdout、err 走 stderr），不是测时钟。

## 归一化规则：只抹时间戳，别的字节一律不动

只有一种替换：

    YYYY-MM-DD[T ]HH:MM:SS[.fraction][Z|±HH:MM]   →   <TIMESTAMP>

要求：

* **必须带日期**（`10:20:30` 这种纯时刻不抹 —— 那可能是被测程序真的在
  打印一个时刻值，抹掉会掩盖分叉）；
* 前后不能紧贴字母/数字（避免把更长的标识符切一半）；
* 时区可省；小数秒 1..9 位；分隔符 `T` 或空格。

**不做**十进制数归一化、路径归一化、空白归一化 —— 那些属于 stderr
诊断比较（`tests/qlm_diag_norm.py`），拿来做 stdout 判据会把
`print(1)` / `print(2)` 判成相等（灾难）。这里只收"墙钟时间戳"这一个
语义上就不该参与差分的字段。

## 用法

```python
from qlm_stdout_norm import compare_stdout, normalize_stdout

st = compare_stdout(a_bytes, b_bytes)   # -> "same" | "ts_same" | "diff"
normalize_stdout(raw)                   # -> bytes
```

`python3 tests/qlm_stdout_norm.py --self-test` 跑伪造回归（6 类）。
"""
import re
import sys

# 只认**带日期**的 ISO-8601 时刻。前后用 ASCII 字母/数字做边界，
# 避免把 `x2026-12-13T...` 这种标识符的内部切掉。
_ISO_TS = re.compile(
    rb"(?<![0-9A-Za-z])"
    rb"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}"
    rb"(?:\.\d{1,9})?"
    rb"(?:Z|[+-]\d{2}:?\d{2})?"
    rb"(?![0-9A-Za-z])"
)
_PLACEHOLDER = b"<TIMESTAMP>"


def normalize_stdout(data):
    """把 stdout 里的 ISO 时间戳（含日期）替换成 `<TIMESTAMP>`。"""
    return _ISO_TS.sub(_PLACEHOLDER, data)


def compare_stdout(a, b):
    """比较两侧 stdout：`same`（原始相等）/ `ts_same`（仅时间戳不同）/ `diff`。"""
    if a == b:
        return "same"
    if normalize_stdout(a) == normalize_stdout(b):
        return "ts_same"
    return "diff"


# --------------------------------------------------------------------------
# 自测：伪造六类回归，证明"该抹的抹、不该抹的不抹"
# --------------------------------------------------------------------------
def self_test():
    print("=== qlm_stdout_norm 自测（时间戳归一化）===")
    ok = bad = 0

    def expect(tag, got, want):
        nonlocal ok, bad
        if got == want:
            ok += 1
            print(f"  [PASS] {tag}")
        else:
            bad += 1
            print(f"  [FAIL] {tag}：得到 {got!r}，期望 {want!r}")

    ts1 = b"[INFO] 2026-12-13T22:19:41.617+00:00 out-line\n"
    ts2 = b"[INFO] 2026-12-13T22:19:41.813+00:00 out-line\n"
    expect("同一时间戳 → same",
           compare_stdout(ts1, ts1), "same")
    expect("仅时间戳不同 → ts_same",
           compare_stdout(ts1, ts2), "ts_same")
    expect("时区偏移不同 → ts_same",
           compare_stdout(b"2026-12-13T22:19:41+00:00 ok",
                          b"2026-12-13T22:19:41+08:00 ok"), "ts_same")
    expect("无小数秒/空格分隔 → ts_same",
           compare_stdout(b"2026-12-13 22:19:41 ok",
                          b"2026-12-13 22:19:42 ok"), "ts_same")
    expect("时间戳之外的正文不同 → diff",
           compare_stdout(ts1, ts2.replace(b"out-line", b"err-line")), "diff")
    expect("普通整数不同**不得**被抹 → diff",
           compare_stdout(b"1\n", b"2\n"), "diff")
    expect("纯时刻不同**不得**被抹 → diff",
           compare_stdout(b"10:20:30\n", b"10:20:31\n"), "diff")
    expect("日期不同但带时间戳 → ts_same（时间戳整体归一）",
           compare_stdout(b"2026-12-13T00:00:00 a",
                          b"2026-12-14T00:00:00 a"), "ts_same")
    expect("标识符内部长数字不误伤",
           compare_stdout(b"x2026-12-13T22:19:41z", b"y2026-12-13T22:19:41z"),
           "diff")

    print(f"=== 自测：PASS={ok} FAIL={bad} ===")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        sys.exit(self_test())
    print(__doc__)
    sys.exit(2)
