// b89_grid_recursion —— 二维网格路径计数 paths(12,12)
// 与 quelmara 版逐行对应：两条子递归 + 下标运算；无记忆化，gcc -O2 也无法
// 折成闭式（两条递归调用不在尾位置），两侧测的都是真实递归调用开销。
#include <stdio.h>
#include <stdint.h>
#include "bench.h"

static int64_t paths(int64_t r, int64_t c) {
    if (r == 0 || c == 0) return 1;
    return paths(r - 1, c) + paths(r, c - 1);
}

int main(void) {
    T0();
    int64_t s = paths(12, 12);
    T1();
    printf("%lld\n", (long long)s);
    TPRINT();
    return 0;
}
