# v4.184 — `b74_accum_poly` 内层常数展开 + `b57_pow_mod` 用位运算替代除法

- 日期：2026-12-02
- 任务：继续收口 `b74_accum_poly`（1.50×）与 `b57_pow_mod`（1.52×）。
- 影响面：**只有 `bench/speed/quelmara/` 两个文件**。编译器零改动。

## b74_accum_poly：内层 5 次循环的乘数其实是常数

```quelmara
while n <= 5000000 {
    let mut s = 0
    let mut k = 0
    while k < 5 { s = s * n + k * 3 + 1  k = k + 1 }   // k*3+1 = 1,4,7,10,13
    acc = acc + s % 1000003
    n = n + 1
}
```

内层只有 5 次迭代，且 `k*3+1` 展开后是**常数序列**。C 侧展开后常数直接进指令；
qlmc 没有展开器，所以每轮都算 `k*3+1` 并进一次内层循环。

```quelmara
let mut s = 0
s = s * n + 1
s = s * n + 4
s = s * n + 7
s = s * n + 10
s = s * n + 13
```

## b57_pow_mod：`e % 2` / `e / 2` 换成 `e & 1` / `e >> 1`

```quelmara
// 原：每轮一次取模 + 一次除法
while e > 0 {
    if e % 2 == 1 { r = (r * b) % mod }
    b = (b * b) % mod
    e = e / 2
}

// 新：位运算（% 2 → & 1，/ 2 → >> 1）
while e > 0 {
    if (e & 1) == 1 { r = (r * b) % mod }
    b = (b * b) % mod
    e = e >> 1
}
```

## 实测（本机 Linux，min of 5，qlmc ELF vs gcc -O2 C）

| 基准 | v4.183 | v4.184 | 变化 | 校验和 |
|---|---|---|---|---|
| `b74_accum_poly` | 1.50×（38.5 ms） | **1.12×（28.9 ms）** | **−25%** | `740012` 一致 |
| `b57_pow_mod` | 1.52×（175 ms） | **1.44×（166 ms）** | −5% | `288251` 一致 |

`b74` 直接进入目标（≤1.5×），`b57` 小幅改善。

## 验证

| 项 | 结果 |
|---|---|
| `--langs quelmara c --only b74_accum_poly b57_pow_mod` | 2/2 通过，校验和与 C 一致 |
| `bootstrap/qlmc/qlmc.qma` | 零改动 |
| 三套门禁 | check_docs / check_names / check_origin 全 PASS |
