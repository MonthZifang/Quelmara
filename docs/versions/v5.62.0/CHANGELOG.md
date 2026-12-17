# v5.62.0 — 递归/向量/拷贝三线加速 + A64 网络族打通

- 日期：2026-12-17
- 基线：v5.61.2

本版把 v5.61.2 之后积压的三批真实改动合入同一条 master 并升版：
**性能线**（二层自递归内联、AVXM 拷贝循环、精确整除强度削减、运行时 memcpy/memmove
向量化）、**A64 能力线**（阻塞 socket 族、epoll/eventfd/timerfd/poll 三端打通、
A64/NEON 自动向量化）、**缺陷线**（A64 未对齐 8 字节 store 把地址当值写回、取址逃逸
帧槽变量被当常量源、stage-0 `xmm_store` 非对齐崩溃）。每条都带三端差分夹具与
旧编译器对照；失败方向一律"不匹配 = 一行不改"。

## 一、性能：递归 / 向量 / 拷贝

### 1. 二层自递归内联（`recinline2`，b3/b77 主攻）

- 只对**二叉自递归**（恰好 2 个直接自调用点，fib/walk 形）开放第二层；3 路自递归
  （`ackermann`/`tri`/`sign_sum`）与单路非尾递归（`deep2`）保持 v5.60 单层行为，
  产物逐字节相同。
- 预算：根层 `IL_REC_SITES = 2`（向前兼容），第二层最多再展开 4 点，两层累计
  `IL_REC_SITES_TOTAL = 6`；fib 体 7 份副本、IR 56→128、frame 48→96B。
- 实测：b3_recursion 墙钟 **−11.6%**（指令 −15.7%）、b77_rec_fib **−13.8%**
  （指令 −11.9%）；`--no-rec-inline` 下产物与基线逐字节相同；A64 312 夹具 0 变化。
- 报告：`docs/reports/REC-INLINE2-REPORT.md`。

### 2. AVXM 拷贝循环自动向量化（`avxcopy`，b23 主攻）

- 形状 `while k < B | k <= B { mem_store64(dst, k, mem_load64(src, k)); k = k + 1 }`
  自动发 `OP_AVXM`：XMM 4×64 位块、运行期上界、7 道守卫（别名/自拷贝/步长/对齐），
  任一不满足交回标量。
- 实测：b23_lcs 墙钟 **−11.9%**（copy 段 ≈2.0×）；76 项 bench 产物 75 同 / 1 变；
  A64 278 同 / 0 变；`--no-avxm` 零 IR 零帧槽。
- 顺带修掉 stage-0 `xmm_store` 非对齐崩溃（`movdqa`→`movdqu`，前缀 66→F3），
  回归夹具 `tests/xmm_unaligned.qma`。
- 报告：`docs/reports/AUTOVEC5-REPORT.md`。

### 3. 精确整除强度削减（`b13div`，b13_collatz 主攻）

- 形状：`if x % 2^k == 0 { ... x / 2^j ... }`（1 ≤ j ≤ k），守卫融合成
  `FLAG_TEST` 后落空块里 `DIVC/MODC` 折成单条 `sar` / 常量 0。
- 精确性：x 是 2^j 的倍数时，向零截断的有符号除法与算术右移**逐位相同**
  （含负数），不要求非负——与只证非负的 `_opt_divc_unsigned` 互补。
- 安全性四道：x 无地址逃逸、落空区间单入口、守卫后无写、只认 `jne` 落空；
  任一不满足一行不改（负向夹具段要求产物与基线逐字节相同）。
- 报告：`docs/reports/B13-DIV-REPORT.md`。

### 4. 运行时内存拷贝向量化（`memvec`，b79 主攻）

- `__memcpy` 分级：<16 B / 16..255 B 的 32B `movdqu` / 256 B..4 MB 的 `rep movsb` /
  ≥4 MB 回 32B；`__memmove` 改 32B `movdqu` 反向（只作用于 `dst >= src`，
  `dst < src` 保留旧 8B 实现，语义不变）。
- 实测：b79_binary_tree **979.6 → 830.6 ms（−15.2%）**，Q/C 1.53× → 1.30×；
  100 MB 单次拷贝不退化；b9/b74/b28/b23/b46/b54/b7/b5/b76 无 >2% 退化。
- 边界矩阵 `tests/mem_copy_edge.qma`（673 组判据）+ `tests/mem_move_overlap.qma`。
- 报告：`docs/reports/MEMVEC-REPORT.md`。

## 二、A64：网络族与 NEON

### 5. A64-3a 阻塞 socket 族 + 未对齐 8 字节 store P0（`a64net`）

- **P0 静默错值**：A64 上未按 8 对齐的 8 字节 store 把地址当值写回（`str x16,[x16]`）；
  `sockaddr_in.sin_addr`（+4）是第一个暴露点，`bind` 收到栈地址字节 → `EADDRNOTAVAIL`
  无诊断。修法：`_a64_str_off` 兜底路径把地址就地算进基址，值不动。
- 能力：`_a64_sysno` 补 9 个阻塞 socket 映射；`tcp_*`/`udp_*` 在 A64 可用。
  三端（ELF/qemu/win）TCP+UDP 夹具 stdout 逐字节相同：`a64_net_test.py` 21/0/0。
- 执行级全量：433 夹具 DIFF=0 / TIMEOUT=0 / EXEC_ERR=0；`A64_REJECT` 101→92。
- 报告：`docs/reports/A64-NET-REPORT.md`。

### 6. A64-3b epoll / eventfd / timerfd / poll（`a64epoll`）

- `_a64_sysno` 补 7 个映射：`poll→ppoll 73`、`epoll_create1 20`、`epoll_ctl 21`、
  `epoll_wait→epoll_pwait 22`、`eventfd2 19`、`timerfd_create 85`、`timerfd_settime 86`。
- ABI 分叉：`epoll_event` 在 A64 是 16 B（events 4 + data 8，总步长 16）、
  x86-64 是 12 B；`epoll_pwait` 6 参（sigmask=0, sigsetsize=8）；`ppoll` 5 参
  （毫秒→`struct timespec*`，tmo<0 → NULL）。
- 判据：`tests/a64_epoll_test.py` 10 通过 / 0 失败 / 0 跳过，核心断言是
  **两条事件同轮返回**且 data 各自正确（步长错一位只测一条事件发现不了）；
  两条旧负控改正控（`a64_net_gate.qma` 的 poll 真发数据、syscall 闸探针）。
- 门禁：`run_a64_gates.sh` 显式接线第 12 级 `a64_epoll`。
- 报告：`docs/reports/A64-EPOLL-REPORT.md`。

### 7. A64/NEON 自动向量化（`autovec4`）

- `--target arm64` 的 `OP_AVXV`（字面量界定长归约）与 `OP_AVXW`（`vec[int]`
  运行期上界归约）发射 **NEON 8 元素/轮**主循环（`ldr q17` + `add v16.2d` ×4，
  `addp`+`fmov` 收尾）；`OP_AVXD`（int64 点积）用 4 对/轮展开标量。
- 判据：qemu-aarch64 执行与 x86-64 ELF 逐字节同 stdout/同 rc；x86-64 PE/ELF
  产物 0 变化；越界 fail-fast 三端同文。
- 报告：`docs/reports/AUTOVEC4-REPORT.md`。

## 三、缺陷修复（静默错值）

### 8. 取址逃逸帧槽变量被当常量源（P0，`b13div`）

- `fn poke(x: &int) { x = x + 1 }` 后 `y / 2` 仍用旧值折常量：
  旧 `-8/2` → `-4`（正解 `-3`）；`y*2` → `-16`（正解 `-14`）。三端一致静默错值。
- 根因：`ndef == 1 ⇒ 读取点值等于该 CONST` 对**取址逃逸**帧槽不成立——被调可写穿。
- 修法：三处 `cok.set` 补 `_nn_escaped` 判据；失败方向安全（只是不进常量表）。
  非取址程序逐字节不变。

### 9. stage-0 `xmm_store` 非对齐崩溃（`avxcopy`）

- `xmm_store(p+8, 4)` 在 stage-0 native/win 上 SIGSEGV/page fault：`movdqa` 要求
  16 B 对齐。修法：`qlm_native.py::movdqu_mr` 前缀 66→F3（`movdqu`）；
  回归夹具 `tests/xmm_unaligned.qma`。

## 四、工具与流程

- `opt_diff_fuzz` **v3**：新增 `avxcopy` 形状（运行期上界 + 别名/自拷贝/XMM 保存
  恢复三种变体），覆盖率表增 `AVXM` 列；`--only avxcopy` 可单形状 campaign。
- 报告归档规范：一次性报告统一进 `docs/reports/` 并在 `docs/README.md` 登记，
  根目录只留 4 份常备文档（`check_docs` 白名单硬门禁）。
- `gate_all` 保持 24 项；`run_a64_gates.sh` 从 11 级扩到 **12 级**。
- `tests/qlmc_test.py` 新增 3 条夹具：`mem_copy_edge`、`mem_move_overlap`、
  `b13_div_exact`。

## 五、门禁（合入态）

- 自举不动点：`gate_all` 第 6 项（q1 == q2）通过；冷编链 `q2 == q3`……
- `gate_all` 24 项（8 main + 10 aux + 6 feat）：……
- `run_a64_gates.sh` 12 级：……
- `qlmc_test`：…… 通过 / 0 失败；`elf_diff`：…… 通过 / …… 跳过 / 0 失败。
- `check_docs` / `check_cases --strict --max-gap 108` / `check_bad` /
  `gen_status_doc --check`：全部 PASS（数字单一来源，明细见 `docs/06-status.md`）。

## 六、未完成（v5.63 候选）

1. b3/b77 仍 ~2.1×/2.0×：第三层递归内联（收益递减）与循环形递归（非二叉）未做。
2. b23 ~1.8×：copy 段已 2.0×，剩余在 cell 访问（store 端口/依赖链）。
3. b13 仍 ~1.3×：只削了守卫后的精确整除；循环归纳重写未做。
4. A64 网络：IPv6、多线程网络、`tcp_send_n_to` 的 A64 分叉未做；
   `epoll_wait` 的 sigmask 语义未测信号打断路径。
5. `memmove(dst < src)` 仍是旧 8B 反向路径（语义保持）；AVX2/NT store 未做。
6. `opt_diff_fuzz` v3 只跑了单形状 campaign，多 seed 多端 campaign 留待常备跑。