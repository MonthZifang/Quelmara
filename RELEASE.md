# v5.62 交付总览 —— 递归/向量/拷贝三线加速 + A64 网络族打通

> 日期：2026-12-17　基线：v5.61.2 → 本版 `VERSION` = **5.62.0**

## 这一版做了什么

v5.61.2 之后积压的三批真实改动合入同一条 master 并升版：**性能线**（二层自递归
内联、AVXM 拷贝循环、精确整除强度削减、运行时 memcpy/memmove 向量化）、
**A64 能力线**（阻塞 socket 族、epoll/eventfd/timerfd/poll 三端打通、A64/NEON
自动向量化）、**缺陷线**（A64 未对齐 8 字节 store 把地址当值写回、取址逃逸帧槽
变量被当常量源、stage-0 `xmm_store` 非对齐崩溃）。每条都带三端差分夹具与旧编译器
对照；失败方向一律"不匹配 = 一行不改"。

### 性能（同机 ELF，交替 A/B）

| 基准 | 改动 | 实测 |
|---|---|---:|
| b3_recursion | 二层自递归内联 | 墙钟 −11.6%（指令 −15.7%） |
| b77_rec_fib | 二层自递归内联 | 墙钟 −13.8%（指令 −11.9%） |
| b23_lcs | AVXM 拷贝循环自动向量化 | 墙钟 −11.9%（copy 段 ≈2.0×） |
| b79_binary_tree | `__memcpy`/`__memmove` 向量化 | 979.6 → 830.6 ms（−15.2%），Q/C 1.53× → 1.30× |
| b13_collatz | 精确整除强度削减 | 偶数分支 6 条符号修正链 → 1 条 `sar`（全量比值见 `docs/reports/V562-PERF.md`） |

全量 76 项对照与逐项比值以 `docs/reports/V562-PERF.md` 为准（数字单一来源：
精确计数只写在 `docs/06-status.md` 与 `docs/versions/v5.62.0/CHANGELOG.md`）。

### A64 能力

- **A64-3a**：阻塞 socket 族（`tcp_*`/`udp_*`）在 A64 可用；顺带修掉
  **未对齐 8 字节 store 把地址当值写回**的 P0（`sockaddr_in.sin_addr` 是第一个
  暴露点，`bind` 收到栈地址字节 → `EADDRNOTAVAIL` 无诊断）。
- **A64-3b**：`epoll`/`eventfd`/`timerfd`/`poll` 三端打通；`epoll_event` 在 A64
  是 16 B（x86-64 12 B）、`epoll_wait→epoll_pwait` 6 参、`poll→ppoll` 5 参。
  判据的核心是**两条事件同轮返回**且 data 各自正确（步长错一位只测一条发现不了）。
- **A64/NEON 自动向量化**：`OP_AVXV`/`OP_AVXW` 发射 NEON 8 元素/轮主循环，
  qemu 执行与 x86-64 ELF 逐字节同 stdout/同 rc。

### 缺陷修复（静默错值）

| 缺陷 | 症状 | 修法 |
|---|---|---|
| 取址逃逸帧槽变量被当常量源 | `&y` 传进被调后 `y/2` 仍折旧值（`-8/2` → `-4`，正解 `-3`） | 三处 `cok.set` 补 `_nn_escaped` |
| A64 未对齐 8 字节 store | 地址当值写回，网络 `bind` 静默失败 | `_a64_str_off` 兜底把地址算进基址 |
| stage-0 `xmm_store` 非对齐 | `movdqa` 要求 16 B 对齐 → SIGSEGV | 前缀 66→F3（`movdqu`） |

## 门禁

`gate_all` 24 项（8 main + 10 aux + 6 feat）全部通过；`run_a64_gates.sh` 12 级
（新增第 12 级 `a64_epoll`）；自举不动点（`q1 == q2`，冷编 `q2 == q3`）；
`qlmc_test`、`elf_diff`、`check_docs`、`check_cases --strict --max-gap 108`、
`check_bad`、`gen_status_doc --check` 全绿。精确计数只写在 `docs/06-status.md`
与 `docs/versions/v5.62.0/CHANGELOG.md`（数字单一来源）。

## 未完成（v5.63 候选）

- b3/b77 仍 ~2.1×/2.0×：第三层递归内联（收益递减）与循环形递归（非二叉）未做。
- b23 ~1.8×：copy 段已 2.0×，剩余在 cell 访问（store 端口/依赖链）。
- b13 仍 ~1.3×：只削了守卫后的精确整除；循环归纳重写未做。
- A64 网络：IPv6、多线程网络、`tcp_send_n_to` 的 A64 分叉未做。
- `memmove(dst < src)` 仍是旧 8B 反向路径（语义保持）；AVX2/NT store 未做。
- `opt_diff_fuzz` v3 只跑了单形状 campaign，多 seed 多端 campaign 留待常备跑。
