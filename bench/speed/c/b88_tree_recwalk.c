// b88_tree_recwalk —— 朴素二叉树后序遍历 120 万节点 × 10 轮
// 与 quelmara 版逐行对应：left/right/val 三列平铺，计时区只包 walk。
// 递归在 gcc -O2 下不会被消除（两个子调用之和不是尾调用，也无法折成闭式）。
// 计时区内固定 10 轮（与 quelmara 版相同的抗瞬态干扰口径）。
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include "bench.h"

static int64_t walk(const int64_t *flat, int64_t i) {
    if (i < 0) return 0;
    return flat[i*3+2] + walk(flat, flat[i*3]) + walk(flat, flat[i*3+1]);
}

int main(void) {
    int64_t n = 1200000;
    int64_t *flat = malloc((size_t)n * 3 * sizeof(int64_t));
    if (!flat) return 2;
    for (int64_t i = 0; i < n; i++) {
        int64_t l = -1, r = -1;
        if (i*2+1 < n) l = i*2+1;
        if (i*2+2 < n) r = i*2+2;
        flat[i*3]   = l;
        flat[i*3+1] = r;
        flat[i*3+2] = (i*7) % 11;
    }
    T0();
    int64_t s = 0;
    for (int rep = 0; rep < 10; rep++) s += walk(flat, 0);
    T1();
    printf("%lld\n", (long long)s);
    TPRINT();
    free(flat);
    return 0;
}
