# v5.65.2 CHANGELOG —— A64 侧自动向量化（AVXM/AVXDP）+ 测试工具链有界执行器

> 日期：2026-12-18（UTC）　基线：v5.65.1 → 本版 `VERSION` = **5.65.2**

## 一、版本定位

v5.65.2 补齐三端向量化最后一块：**AArch64 发射器接 AVXM（连续/stride 拷贝）
与 AVXDP（`vec[int]` 点积）**；同时把测试工具链的挂死问题根治到公共层
（`tests/sp_run.py` 有界子进程执行器，qlmc_test/elf_diff/gfx 全接入）。
x86 代码路径零变化。

## 二、A64 侧 AVXM/AVXDP 发射器（task-24）

- 新增 `_emit_ir_a64_avxm`：连续 16 B/块 `ldr q/str q` 循环；stride=2/4 每块
  4 qword 偏移 0/D*8/2D*8/3D*8；w=8 与 w=1 共用字节语义。
- 新增 `_emit_ir_a64_avxdp`：4 对/轮展开标量（NEON 无 64×64→64 乘，同 AVXD
  取舍）。
- `_avxm_pre`/`_avxdp_pre` 架构闸放宽到 X64|A64（target 仍只 PE/ELF，Mach-O
  短路）；lowering 守卫/IR/开关/编码零新增；**x86 路径一字未动**。
- 数字（qemu，min-of-5，相对标量产物）：AVXM 连续拷贝 **1.62×**
  （285.3→176.2 ms，32 MiB）；AVXDP 点积 **2.86×**（226.6→79.3 ms）。
- 验证：`auto_vec_a64_test` **63 项 PASS / 0 FAIL**（三端 stdout/rc 逐字节同）；
  `auto_vec_ext_test` 26/0/2；A64 12 级 **12/12**、sweep **476 无分叉**；
  x86 76/76 bench ELF 与基线逐字节相同；自举 q1==q2==q3=`aad8e838`。
- 报告：`docs/reports/AUTOVEC8-A64-REPORT.md`。

## 三、测试工具链有界执行器（task-26）

- 新增 `tests/sp_run.py`：`subprocess.run` 同签名包装；非 Windows 走
  `start_new_session=True`，超时 → `killpg(SIGKILL)` 整组 → `communicate` 有界
  收尾 → 仍无 EOF 则放弃读管道返回 rc=124 + `timed_out=True`。默认
  `QLMC_SP_TIMEOUT=600s` / `QLMC_SP_DRAIN=5s`。
- `tests/qlmc_test.py` **100 处** subprocess.run 全部接入（0 处裸调用）；
  `elf_diff.py`（build 600s / run 120s）与 `gfx_test.py` 同款接入。
- 自检 `tests/sp_run_selfcheck.py` 17/17 PASS；改前同场景 8 s 硬上限挂死
  （rc=124）vs 改后 2.00 s 收敛；qlmc_test 887/0 ×2、gfx 25/0/1 ×2。
- 报告：`docs/reports/SPRUN-GUARD-REPORT.md`。

## 四、门禁与三端

<!-- GATE_SECTION -->

## 五、已知问题

1. setsid 逃逸的孙进程不在 killpg 范围（不被其管道拖住，但不负责杀）。
2. `run_win_tests.py` 的 `_sp_run` 未并入 sp_run（task-23 已单独加固）。
3. `b68_bit_matrix` 1.43–1.52×、P-D `i*C` 归纳削减、binrec 窄 CSE 仍待。
4. `07-gaps` D06/D08/§4.8/§4.11/§7.74 等残余仍待缺陷线。
