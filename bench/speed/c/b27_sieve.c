// b27_sieve —— 埃氏筛 1000 万
//
// **元素宽度必须与 quelmara/b27_sieve.qma 对齐（v4.149）**。
//
// 本文件原用 `uint8_t`（1 字节槽，10 MB 工作集，全在 L3 里），而 Quelmara
// 侧是 `vec[int]`（8 字节槽，80 MB）。同机实测：C 用 uint8_t 49.6 ms、
// 改成 int64_t 417.3 ms、Quelmara 332.3 ms —— 比值 6.6× 几乎全部来自
// "10 MB 全在缓存 vs 80 MB 每步打内存"，而不是代码生成质量。
//
// 对齐到 int64_t 后，两边是同一算法 + 同一数据布局，比值才反映编译器。
// （Quelmara 做不到 1 字节槽是**真实缺陷**，已登记在 docs/07-gaps.md
//  §5「vec 窄元素槽压缩」：`vec[u8]` 语法上能编过，但槽仍是 8 字节。）
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include "bench.h"

int main(void) {
    int64_t n = 10000000;
    T0();
    int64_t *c = (int64_t *)calloc(n + 1, sizeof(int64_t));
    for (int64_t i = 0; i <= n; i++) c[i] = 1;
    c[0] = 0; c[1] = 0;
    for (int64_t p = 2; p * p <= n; p++)
        if (c[p])
            for (int64_t q = p * p; q <= n; q += p) c[q] = 0;
    int64_t cnt = 0;
    for (int64_t i = 0; i <= n; i++) cnt += c[i];
    printf("%lld\n", (long long)cnt);
    T1();
    TPRINT();
    free(c);
    return 0;
}
