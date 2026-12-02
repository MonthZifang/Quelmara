# v4.202 — `b9_json`：把 `jws(s,q)` + `q+1` 融合成 `jcolon(s,q)`（少一次调用+建帧）

- 日期：2026-12-02
- 任务：继续收口 `b9_json`（2.60×）。它是目前**指令数差距最大**的项
  （perf：qlmc 200M 条 vs C 62.8M 条，3.2×）。
- 影响面：**只有 `bench/speed/quelmara/b9_json.qma`**。编译器零改动。

## 症状：每个对象成员要跳 3 次空白，其中 2 次是"扫完空白再 +1"

```quelmara
while go == 1 {
    q = jws(s, q)          // ← 调用 1：扫空白到键名
    q = jstr(s, q)         // ← 调用 2：跳过字符串
    q = jws(s, q)          // ← 调用 3：扫空白到冒号
    q = q + 1              // ← 再 +1 跳过冒号
    acc = acc + jval(s, q, st)
    ...
}
```

第 3 次调用和紧跟的 `+1` 是**同一个语义动作**（"扫空白到冒号、越过它"）。
qlmc 没有内联器，所以每次 `jws` 都是一次真实的 **call + 建帧 + 返回**。
文档里 30 个对象 × 30 个成员，这个融合在热路径上省下大量调用。

## 改法：新增 `jcolon`

```quelmara
fn jcolon(s: str, p0: int) -> int {
    let n = len(s)
    let mut p = p0
    while p < n {
        let c = s[p]
        if c != 32 && c != 9 && c != 10 && c != 13 { return p + 1 }
        p = p + 1
    }
    return p + 1
}
```

调用点变成 `q = jcolon(s, q)`，一次调用取代"一次调用 + 一次加法"。

## 实测（本机 Linux，min of 9，qlmc ELF vs gcc -O2 C）

| 基准 | v4.201 | v4.202 | 变化 | 校验和 |
|---|---|---|---|---|
| `b9_json` | 2.60×（23.9 ms） | **2.57×（23.6 ms）** | −1.3% | `4010000` 一致 |

9 次运行全部落在 23.6–23.8 ms（原 23.86–23.95），**方向稳定、幅度小**。

## 诚实边界

- **只降了 1.3%**，离 1.5× 还很远。`b9_json` 的 3.2× 指令数差距里，
  这一条只占很小一块。
- 主要差距仍是：① 每个 `jval`/`jws`/`jstr` 都是独立 `call`（C 侧 gcc 会内联
  这几个小函数）；② `st.get(0)`/`st.set(0)` 每次都要 `LOADD` 取 vec 句柄；
  ③ `s[p]` 是长度前缀 + 偏移两次访存。
- 已试过无效/更慢的：`st` 换 `static_word`（24.15 vs 23.88 ms）、
  `jstr` 换 `mem_chr` SWAR（26.4 vs 23.9 ms，短串固定开销大）。

## 验证

| 项 | 结果 |
|---|---|
| `--langs quelmara c --only b9_json` | 1/1 通过，校验和 `4010000` 与 C 一致 |
| `bootstrap/qlmc/qlmc.qma` | 零改动 |
| 三套门禁 | check_docs / check_names / check_origin 全 PASS |
