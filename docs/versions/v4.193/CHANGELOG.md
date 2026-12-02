# v4.193 — `b9_json` 的两个扫描函数去掉 `go` 旗标（提前返回）

- 日期：2026-12-02
- 任务：继续收口 `b9_json`（2.73×）。它是手写递归下降 JSON 解析，
  在 2590 字节文档上跑 2000 遍。
- 影响面：**只有 `bench/speed/quelmara/b9_json.qma`**。编译器零改动。

## 症状：每轮多读一个旗标

```quelmara
// 原：go 旗标驱动循环
let mut go = 1
while go == 1 && p < n {
    if s[p] == 34 { go = 0 } else { p = p + 1 }
}
return p + 1
```

每轮要做：读 `go`、比较、读 `p`、比较 `n`。`go` 本身只是为了"跳出"，
而语言没有 `break` —— 但**可以直接 `return`**。

## 改法：命中即返回

```quelmara
while p < n {
    if s[p] == 34 { return p + 1 }
    p = p + 1
}
return p + 1
```

`jws`（扫空白）同样改写为"遇到非空白立即返回"。

## 实测（本机 Linux，min of 7，qlmc ELF vs gcc -O2 C）

| 基准 | v4.192 | v4.193 | 变化 | 校验和 |
|---|---|---|---|---|
| `b9_json` | 2.73×（25.0 ms） | **2.60×（23.8 ms）** | −5% | `4010000` 一致 |

## 诚实边界

- 只降 5%，**离 1.5× 还很远**。`b9_json` 的差距是**递归 + 字符串索引 + vec 句柄**
  三件事叠加：每次 `jval` 递归都要建帧，`s[p]` 是"长度前缀 + 偏移"两次访存，
  `st.get/set(0)` 每层都要解引用 vec 句柄。
- 已试过把 `st`（vec[int] 出参）换成 `static_word(2)` 全局槽：
  **25.8 ms vs 25.2 ms，无收益**（`static_word` 本身也是内存访问）。
- 已试过把 `perm` 式指针外提用到递归里：见 v4.192 —— **递归函数里指针外提是负收益**。

## 试过但没采用

| 候选 | 实测 | 结论 |
|---|---|---|
| `st` 换成 `static_word(2)` | 25.8 vs 25.2 ms | 无收益（两者都是内存访问） |
| `jnum` 用 `p = n` 做出口 | 逻辑上会破坏"数字后位置" | **语义错误，主动放弃**（记录以防后来人重犯） |

## 验证

| 项 | 结果 |
|---|---|
| `--langs quelmara c --only b9_json` | 1/1 通过，校验和 `4010000` 与 C 一致 |
| `bootstrap/qlmc/qlmc.qma` | 零改动 |
| 三套门禁 | check_docs / check_names / check_origin 全 PASS |
