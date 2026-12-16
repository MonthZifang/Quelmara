# v5.60 — 性能第三版：自递归内联、条件存储、store 直出、寻址折叠、shift 合并

- 日期：2026-12-15
- 基线：v5.59.0

本版把性能从 v5.59 的中位 1.07× / 几何 1.10× 再推一档：全量对照中确认提速
16 项（b81 −29%、b77 −23%、b3 −21%、b59 −19%、b23 −15%、b72 −15%、
b37 −15%、b18 −13%、b28 −11%、b44 −10%、b65 −9% 等），并修掉两条
v5.60 集成期引入的 P0 语义回归。

## 一、新增优化

### 1. 自递归单层内联（M20，x86-64）
- `_inline_v1_self_try`：只对"根函数体、内联深度 0、被调==自己"的调用点展开
  函数体一层；展开体内递归保持 CALL（单层）；`--no-rec-inline` 开关。
- 效果：**b3 7.63→5.95ms（+22%）、b77 0.70→0.54ms（+23%）**；branches −31%；
  76 基准仅 4 项产物变化（全为自递归形状，输出全等）；A64 14/14 产物不变。
- 两条 P0 回归（见 §三）由 recfix 收口。

### 2. 条件存储选择（单 store 形态，b23）
- `if a cmp b { store a } else { store b }`（两臂同 base/off）→ 地址算一次 +
  `cmov` + 单 store；另支持整块形态 `{let a=..; let b=..; if..}`（两条 let
  直接进临时值，避免分配器把变量挤到帧槽）。
- 效果：b23 对首版 `1cb7dd2` **+3.8~5.6%**，对任务基线中位 +12%；A64 0 差异。

### 3. 64 位 store 值直出
- `_emit_ir_case_stored`：值已在 GPR 时直接从该寄存器 store，不再强制
  `mov rcx,值`（字节 store/帧槽基址/f64 保持原路径）。
- 效果：动态指令 b84 −9.5%、b18 −9.1%、b72 −9.1%；墙钟 **b72 −16.4%、
  b18 −14.1%**；b23 仅 −1.7%（判据 4% 未达，store 端口受限，如实记录）。

### 4. 内层寻址折叠（b28/b59）
- LOADX/LOADD + 紧邻 MUL → `imul d,[ea]`；`t=[ea]; d=t+x; [ea]=d` →
  `add [ea],x`；`_idx_reg` 允许 R12 作 SIB index（旧判据把 R12 与 RSP 混淆）。
- 效果：b28 内层 **13→9 条**、动态指令 −29.4%、墙钟 **−8.4%/−9.4%**；
  b59 内层 9→8 条；A64 294/294 产物不变。

### 5. shift→op copy coalescing（b81）
- `t=v<<1` 紧接 `op dst=v a=t` 且 `vend(t)==i+1` → 在 v 寄存器原地 `add R,R`，
  去掉两条多余 mov。
- 效果：b81 **43.9→30.8ms（−29%）**，对 C 1.78× → **1.09~1.12×**。

### 6. LEA 强度削减 v2（常量左置 + add/sub→lea）
- 常量在左的 ADD/MUL/AND/OR/XOR 交换后走强度削减；`add/sub d,imm`（d≠src）
  → `lea d,[src±imm]`（等长 disp32，不移动后续代码）。
- 效果：b65 **−7.6%/−7.7%**；b13 −0.7~−2.1%（≥10% 未达，如实记录；
  disp8 短编码变体因对齐税 +11.6% 已回退）；A64 278/278 同。

## 二、修复

- **P0（v5.60 首版条件取反）**：首版 storesel 在两臂值与比较操作数顺序相反时
  把机器条件码喂给 parse 操作码反转函数 → `<`/`>=` 方向全错（静默错值，
  std/http|sse|ws 的 SCAN 守卫命中）。一行修法 + 4 条回归；`store_select`
  夹具修复后与 stage-0 逐字节相同。
- **P0（recinline RET0）**：函数体可能掉出末尾（隐式零返回）时不再自递归内联
  → `s_tail_ret0.qma` 恢复 rc=0。
- **P0（recinline deep）**：尾部自递归（`_tail_body` + 单自调用）不再内联，
  保留 `_tail_self` 循环改写 → `rec_sum(1e6)` 从 SIGSEGV 恢复 rc=0、
  `b58` 0.9ms（0.73× C，回归前 5.9ms）；`tests/test_qlmc_tail.py` 全 PASS。

## 三、门禁（发布 HEAD，编译器 md5 `3d4f1fba…` / 1,777,664 B）

- `gate_all` 默认 **18 项**：17 PASS + 1 环境 FAIL（`std_elf_lib` 的
  `std/serialize` 在并发负载下 >60s 超时；**单跑 65/65 PASS**），即实际全绿。
- `qlmc_test` **754 通过 / 0 失败**；`elf_diff` **297 通过 / 4 跳过 / 0 失败**
  （301 例，0 已知红）；`gfx_test` **25 通过 / 0 失败 / 1 跳过**。
- 自举不动点：build/qlmc.exe == s2 == s3（独立重编复验）。
- A64 聚合 A/B（419 夹具）：252 个双侧可编产物**逐字节相同、0 变化**，
  167 个两侧同拒、0 单侧失败；`run_a64_gates.sh` 8/8 PASS。
- 其他：check_docs/check_cases（104≤108）/check_bad(107)/aux 层 10/10 全 PASS。
- 三端完整测试（独立复核 `docs/reports/THREE-END-GATE.md`）：`run_a64_gates.sh` **8/8**、
  gfx 三端矩阵 **25/0/1**、`elf_diff` **297/4/0**、`qlmc_test` **754/0**、
  A64 红线 24 夹具 changed=0。

## 四、诚实边界

1. 全量对照仍确认 **b66_integrate +7~13%** 回归（常量左置强度削减的 `3*x`
   指令选择副作用，产物 6229→6226B）——task-83 跟踪，尚未修复。recfix 后的
   独立复核（`docs/reports/PERF-V560-RECFIX-VERIFY.md`）给出当前值 **+11.2%**（同趟 Q/C
   0.871→0.982），并证明 75/76 基准产物与预 recfix 逐字节相同、b58 已恢复。
2. b3/b77 仍 2.4×：gcc -O2 对 fib 只剩 1 个自调用点（qlmc 4 个），差距是
   **递归重写层级**，需二层递归内联（L 级，建议单独版本做）。
3. b23 仍 ~2×（store 端口受限；条件存储已消掉 50/50 数据相关分支）；
   b13 1.4×（C 的循环/归纳重写）；b28 1.29×（剩余 3 条为循环级基址强度削减）。
4. vec push 快路径实测墙钟仅 −0.8%（b68 访存受限），已判定不值得做，从
   backlog 划掉（POST-MERGE-EVIDENCE §6）。
5. 自动向量化仍只覆盖整数归约/点积/vec[int] 运行期上界；A64/NEON、f64、AVX2
   未做。

## 五、发布后修复（post-release）

### 1. qlmc 聚合字面量缺省字段未初始化（07-gaps §7.6b，2026-12-15，task-93）

- **缺陷**：`_lower_into_agg` 对 `E_STRUCTLIT` 只写"给出的"字段、无载荷
  `E_ENUMCTOR` 只写 tag；帧槽由 `_st_units` 单调分配、**不保证为零**。PE 上
  `Q { a: 7 }` 的缺省字段读到栈垃圾（实测 `8064` / `639`），v3.78 起的聚合
  结构比较（`RT_MEMCMP` 整块）因此为 `false`；ELF 干净栈碰巧为 0，缺陷自
  v3.78 起潜伏，直到 task-90 用 `==` 把它暴露。**不是 task-90 引入**。
- **修法**：struct 部分字面量在编译期扫出缺失字段，对每个缺失字段发
  `OP_ADDRF` + `OP_STORE 0`（共享一个零常量与一个基址，不重复发 IR）；
  无载荷 enum 的载荷字 `[base+8]` 置 0。**失败方向安全**：字段给满的字面量
  零额外 IR / 零额外 vreg —— 76 项 bench 的 ELF 产物修前修后逐字节相同，
  性能门禁结论沿用，不重测。
- **自举（合并 b66fix + CSE P1 之后重建）**：qlmc 源码自身有 4 处 `P { ... }`
  部分字面量（`_prescan_imports` / `_prescan_consts` / `parse` /
  `_chk_all_bound_bodies`）——旧编译器不补零、修后编译器补，故第一轮
  `mm = master_compiler(新源)` 与第二轮 `mm3 = mm(新源)` 不同是**预期**；
  `mm3 == mm4` 为不动点，即冻结编译器：`build/qlmc.exe` md5 `0cadf0b8…` /
  1,780,224 B（master 基线冻结编译器 `90fd904b…` 为对照）。stage-0 冷编
  `t1 → t2 → t3`，`t2 == t3 == build/qlmc.exe`；ELF 链 `ee1 == ee2 == ee3`
  （md5 `4ad2b3fe…`）。
- **夹具**：`tests/aggeq_defaults.qma`（新增；先垫高帧槽再构造部分字段字面量 /
  无载荷 enum，PE+ELF 差分）+ `s42_aggeq` 的 [8] 段补回。修前 PE
  `8064/0/639/0/false`，修后 `0 0 0 0 true`；stage-0 与 qlmc 两侧逐字节相同。
- **产物 A/B**（422 夹具，vs master 冻结编译器）：pe 349 同 / 65 双侧同拒 / 8 变；
  elf 333 同 / 81 同拒 / 8 变；arm64 247 同 / 167 同拒 / 8 变。8 个变化夹具全部归因到
  "部分字段字面量零填充（新增夹具 + `s42_aggeq`）"与"无载荷 enum 载荷字清零
  （`t14` / `t156_interp_enum` / `s5_enum` / `s62_optres` / `s90_enum_ret` /
  `examples/traffic_light`）"，三端实跑行为逐字节相同。A64 红线
  （`docs/reports/THREE-END-GATE.md` §4 的 23 夹具 vs v5.59 基线 `94e85119`）：same 22 /
  both-rejected 1 / **changed 0**。
- **门禁**：`gate_all` **18 PASS / 0 FAIL / 0 SKIP**（qlmc_test 762/0、
  elf_diff 301/0/4、gfx 25/0/1、std_elf_lib 65/65、bootstrap q1==q2）；
  check_docs / check_cases（103 ≤ 108）/ check_bad（107）/
  backlog_gen --check / gen_status_doc --check --run --tier fast 全 PASS；
  特性套件 `test_qlmc_tail` / `auto_vec`（82/0/5）/ `auto_vec_dot`（14/0/1）不退化。
  完整证据见 `docs/reports/QLMC-AGGZERO-REPORT.md`。
