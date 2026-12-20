# v5.69.1 CHANGELOG —— 2 条真缺陷 + 4 条经实测否决的方向（负结果入库）

> 日期：2026-12-20　基线：v5.69.0 → 本版 `VERSION` = **5.69.1**

## 一、版本定位

v5.69.1 是 v5.69.0 之后的**第一批并行工作线**收口。本版修 2 条真缺陷
（`vec.new(负数)` 三端 page fault、CLI 数值参数非法值退 1 而非 2），
并把 4 条被自己的实测否决的优化方向**如实入库**（含撤回记录），
外加 3 条新的结构性问题定位（b37 2.57× 的三处否决原因、`--trace` 静默失效、
"两个 qlmc 对同一份源码产出不同字节"）。**性能收益：0。**

## 二、缺陷修复

| # | 缺陷 | 修前 | 修后 |
|---|---|---|---|
| D5 | `vec[T].new(负数)` | len 契约被破坏（长度槽写 -5、`len()` 读另一个槽打 0），`push` 往 `arena-40` 写：PE page fault / ELF SIGSEGV rc=139 / A64 段错误；stage-0 静默钳 4 | 三端 **rc=1** + 同一诊断 `quelmara: vec.new() negative capacity (fail-fast)`；`new(0)` 继续放行（三端 `0/1/9` rc=0） |
| D5b | CLI 数值参数非法值 | `--heap-mb abc` 走 `to_int` fail-fast **rc=1**；`-j 0` / `-j 9999` **静默接受** | 6 个数值参数统一严格十进制解析 → **rc=2** + 点名参数；`-j` 上界 1..64 |

D5 的修法要点（两条**真回归**在过程中被门禁自测抓到）：
1. **不能借 `SW_OPTCHECK`** 存串 id —— `_opt_check_use` 的早退判据就是
   `_optcheck_on() == 0`，存非 0 等于常开 `--check-opt`；
2. **`_trace_on()` 原来是整字读** —— 挪到 `SW_TRACE` 后串 id 必然 >0，
   使 `_trace_on()==1` 恒假、`--trace` **静默失效**（qlmc_test 的 LICM 正控
   "外提总数 0 < 2" 抓到）。已改为读掩码 + 写保位，并把
   「借用 static_word 位必须带读掩码」写成通用规则。
3. PE 的串表只到 SID 12（SID 13 是 ELF 专属的条件 push），把新诊断硬编码成
   "下一条 SID" 在 PE 上必然越界（`LEA 14` 打到 `%I64d`）—— 改为 parse 期
   `_str_id` 幂等登记。

## 三、被实测否决的 4 条方向（负结果，全部有报告与夹具）

| 方向 | 结构性指标 | 墙钟结论 | 处置 |
|---|---|---|---|
| b23 整行拷贝 → `OP_ROWCPY` | 回拷段反汇编 95→41 条（**−56.8%**）、`AVXM` 消失 | b23 **5.2→6.3 ms（+21%）**，reps15 三轮 1.216/1.217/1.292 | `git revert`（保留历史）+ 报告 + 夹具 `s_row_copy` 登记 CASES |
| LICM 放行 PARAM 基址 | 语料 420 文件命中数 **0** | — | 源码撤回，只留诊断 |
| 循环不变 MOV 外提 | 命中数 0（`_bounds_fail_ir` 的 `callish` 在前门一票否决） | — | 未实现 |
| G1「break 致 vec 基址每轮重装」 | — | — | **前提被证伪**（见 §四） |

**通用判据（已写进 `docs/07-gaps.md` §5）**：把内联序列改成 `call` 进共享例程，
即使指令数 −56.8%，墙钟也可能 +21% —— 1400 次/程序的调用边界压过守卫削减收益。
**今后任何"内联序列 → 调用共享例程"的优化必须先用墙钟验证，指令数不是判据。**

## 四、三条新定位（下一轮靶子）

1. **G1 前提证伪**：`_loadhoist_base_ok` 在真实语料里从未遇到 `ndef>=2`
   （带 trace 编整个 qlmc.qma：62 候选全部 ndef=1）；b52 的 data 装载**已经被外提**。
2. **b37 的真实开销是 len 检查**：同一份源码只差 `--no-bounds-check`，
   **8393.7 ms → 3266.8 ms（2.57×）**。三处否决原因（下一轮靶子，按依赖排序）：
   - **B**：`_bounds_fail_ir` 在循环体内发 `LEA+ARG+CALLRT+EXIT`，
     被 `_load_hoist_one` 的 `callish` **一票否决** ⇒ 默认构建下所有带
     `.get/.set` 的循环整圈跳过（这是 A 的前置）；
   - **A**：`_loadhoist_pure` 白名单不含 `JCMPVLEN` / `JCMPSTR`；
   - **C**：每头 1 条的预算闸。
3. **两个 qlmc 对同一份源码产出不同字节**：`9152b61c` 与 `fcd729bc`
   编同一份源码得不同字节，且各自都满足不动点 —— 属既有的
   "编译器自身版本决定非语义差异"（同类历史：§7.65 `-j` 依赖、§7.30 分配器状态）。
   已建议在发版流程里**记录**三元组（qlmc / s1 / s2==s3）并解释差异来源，
   **不是**断言相等。

## 五、门禁与三端

### 5.1 主门禁（`tools/dev/gate_all.py`，编译器 md5 `127c1330`）

- `gate_all`：**25 PASS / 0 FAIL / 0 SKIP**（main 8 / aux 11 / feat 6，总 12m00.8s）。
- `qlmc_test` 全量：**914 通过 / 0 失败**（净增 10 条：D5 三端 4 条 + s_row_copy/
  s_load_hoist_break/s_licm_handle 的真差分）。
- `elf_diff`：351 通过 / 4 SKIP / 0 FAIL。
- 轻门禁：check_docs（871 md）/ check_cases（**RATCHET PASS 108≤108，基线未动**）/
  check_bad（114 负向）/ check_op_names（100 项）/ check_static_words（128 槽，
  未扩容）/ backlog_gen --check / check_sp_timeout 全 PASS。

### 5.2 自举与三端

- 自举：`q1 = bafd53c8`（stage-0/发布编译器产）→ **`q2 == q3 == 127c1330`**
  （2,040,320 B）。按仓内判据（`gate_all.py:361`、`build_all.py:101`）不动点是
  **stage-2 == stage-3**；q1 与 q2 不同属既有的"发布编译器未对齐"现象，见 §四.3。
- A64 12 级：**12 PASS / 0 FAIL / 0 SKIP**（132.80s）。
- A64 执行级 sweep：**DIFF=0**（SAME 299 / ENV_DIFF 2 / A64_REJECT 93 /
  SKIP_BOTH 81 / SKIP_TIMEOUT 5）。
- 三端 D5 夹具（PE wine / ELF 直跑 / arm64 qemu）：stdout + stderr + rc **逐字节一致**。

### 5.3 性能回归门禁

- **PASS**（第二轮，空载窗口 loadavg ≈1.6）：`total=78 ok=70 improved=3 suspect=3
  fail=0 retested=4 size_fail=0`；中位 **1.054×**、几何 **1.050×**。
- 首轮（loadavg ≈15）报 `FAIL b69_hash_fib +32.9%`；空载复跑同一编译器该项
  Δ 降为 **+10.7%（存疑带）**，且 `ab_bench --reps 9` 三次复跑 b69 为
  **−17.2% / +0.7% / −6.7%**，几何 0.943–1.005 ⇒ 首轮是**负载噪声**，非真实回归。
- 存疑 3 项：b52_io_scan（复测合并 +14.8%）、b69_hash_fib（+10.7%）、
  b86_matrix_diag（+13.8%），三者复测漂移 14.6%–35.4%，按门禁口径留在
  10–20% 存疑带，**不是** FAIL。
- 体积：逐项超阈值 0 项。


## 六、已知问题

1. b23 的真实缺口（AVXM 守卫位置 + 帧槽往返）未解决；重做必须**内联**方案且先测墙钟。
2. b69_hash_fib / b48_sum_matrix / b86_matrix_diag 在性能门禁里落 **10–20% 存疑带**
   （复测 4 趟仍存疑，漂移 14.6%–35.4%）；A/B 三次复跑几何 0.943–1.005、b69 三次全在 ±8% 内，
   属噪声，未判真实回归。
3. D12（ELF `sleep_ms`）未复核；D5 的"彻底方案"（冷路径直接打 .rdata 常量）未做。
