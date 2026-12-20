# v5.70.0 CHANGELOG —— 求值次序契约 + 靶子 B（callish 放行 fail-fast 冷路径）

> 日期：2026-12-20　基线：v5.69.1 → 本版 `VERSION` = **5.70.0**

## 一、版本定位

本版修 1 条**语言契约级**缺陷（二元表达式求值次序两侧不一致，静默错值 + 差分分叉）、
落地 LICM 靶子 B（越界检查的 fail-fast 冷路径不再被 `callish` 一票否决）、
修 1 条 CLI 越界解析缺陷，并把 2 条**立项假设被证伪**的方向如实入库
（G3 / MOV 基址白名单），外加 1 条新纪律条目。**性能收益：仍为 0**
（靶子 B 只是"开了闸"，b37 的下一瓶颈已定位）。

## 二、缺陷修复

| # | 缺陷 | 修前 | 修后 |
|---|---|---|---|
| E1 | **二元表达式求值次序两侧不一致**（`s = s + a.get(k) + bump(a)`） | qlmc **273** / stage-0 **272**（同一源码两个答案，静默错值） | 契约写进 `docs/02-language.md` §6.6「操作数自左向右」；qlmc 的 `_lower_expr` / `_lower_into_raw` 改为「右侧子树含调用 ⇒ 先左后右、否则保持原形状」，判据 `_has_call_free`；两侧都 **272** |
| E2 | `--heap-mb` 等数值参数位数溢出 | `--heap-mb 18446744073709551616` 一路走到 `to_int()` 溢出 → **rc=1** 且看不出是哪个参数 | 位数闸（>19 位）→ **rc=2** 并点名参数；6 个畸形值全拦，`1/4096/65536` 合法值不误伤 |
| E3 | D12 ELF `sleep_ms`（复核项） | — | **已复核不可复现**：三端 `sleep_ms(1)` rc=0（ELF 12ms / wine 118ms / arm64 21ms），`sleep_ms(60)` 真的睡满（74/171/76ms），基线编译器同样全过。**不据此声明已修** |

E1 的代价必须写清（同类改动的验收口径）：新增一个真函数改变了编译器自身帧槽编号，
269 对差异产物**语义等价但非逐字节**（`.rdata`/`.bss` 138/138 全等，`.text` VA 大小
44/138 相同）。判据因此是「指令流等价 + 行为对拍（`qlmc_test` 0 FAIL）」，
不是逐字节 —— 该判据已写进 `docs/07-gaps.md` §5 铁律。

## 三、LICM 靶子 B：越界检查的 fail-fast 冷路径不再否决外提

- **形状**：`JCMP*` 落空 → `LAB lfail` → `LEA sid` / `ARG` / `CALLRT(RT_EPRINT)` →
  `CONST 1` + `EXIT` → `LAB lok`。新增 `_ff_cold_at` **纯静态**识别（判据 A–E：
  唯一入边可证、冷块内无分叉、`[h,e]` 外无引用等），`_licm_has_call` 与
  `_opt_load_hoist` 共用 `_callish_barrier`。
- **安全性三条**：只读 .rdata 常量串 / 永不返回 / 只在越界（= 程序终止）时执行。
- **实测**：b37 的 7 个循环内冷块在真实 IR 上**全部放行**（对照组 `PRINT` 仍被否决）；
  自举 s1=s2=s3；420 语料默认 + `--no-bounds-check` 两种参数 PE 产物
  **366 same / 55 both_fail / 0 DIFF**；A64 12/12 + exec sweep DIFF=0。
- **但**：`HOIST base` 命中数仍是 0、b37 墙钟 1.000/1.008/1.022（持平）、
  产物与基线逐字节相同 ⇒ **靶子 B 只是开了闸，不是 b37 的瓶颈**。下一瓶颈已在
  `docs/07-gaps.md` §5 立项：`_opt_copy` 在 `_opt_load_hoist` 之前把循环内
  `LOADD data,[h+0]` 全部转发并 NOP 掉，候选扫描一条不剩。

## 四、两条被证伪的方向 + 一条新纪律

- **G3「`JCMPVLEN` 前紧贴 LOAD/LOADD」**：全语料 **3836 处**检查的 prevop 直方图
  `LOAD/LOADD = 0 / 0` ⇒ 形状不存在，pass 永不触发。保留为**护栏**
  （`tests/get_len_reuse_test.py` 是可执行熔断器，用强制改写形状的编译器验证过会 FAIL），
  G3 的真实位置在 lowering `_vec_check` 与发射器，**不在优化层**。
- **MOV 基址白名单**：b37 上一次都不触发，撤回源码只留诊断。
- **新纪律**：`docs/07-gaps.md` §5「**优化层看不到的缺口，不要再从优化层立项**」——
  连续两轮（G1、G3）都栽在"没先统计形状存在性就写 pass"。今后第一步必须是
  统计全语料出现次数，为 0 就当场停手、写成负结果入库。

## 五、门禁与三端

### 5.1 主门禁（`tools/dev/gate_all.py`，编译器 md5 `3b140d6f`）

- `gate_all`：**25 PASS / 0 FAIL / 0 SKIP**（main 8 / aux 11 / feat 6，总 11m26.3s）。
- `qlmc_test` 全量：**931 通过 / 0 失败**（净增 E1 的 `eval_order` 三端 4 条 +
  E2 的位数闸 9 条 + 其它夹具）。
- 轻门禁：check_docs（875 md）/ check_cases（**RATCHET PASS 108≤108，基线未动**）/
  check_bad（114 负向）/ check_op_names / check_static_words / backlog_gen --check /
  check_sp_timeout 全 PASS。
- `qlmc_test` / `elf_diff` / `bootstrap` / `gfx` 在主门禁内全 PASS。

### 5.2 自举与三端

- 自举：发布编译器 `127c1330` → `q1 = dfb93cb1`（stage-0/发布编译器产）→
  **`q2 == q3 == 3b140d6f`**（2,048,000 B）。按仓内判据不动点是 **stage-2 == stage-3**；
  q1 与 q2 不同属既有的"发布编译器未对齐"现象。
- A64 12 级：**12 PASS / 0 FAIL / 0 SKIP**（138.41s）。
- A64 执行级 sweep：**DIFF=0**（退出码 0，无分叉）。
- 三端 `tests/eval_order.qma`：ELF / PE(wine) / arm64(qemu) stdout **124 B 逐字节相同**、
  rc=0、stderr 空（修前基线在 d1/d2/d4/d8/d9 五格与 stage-0 分叉）。

### 5.3 性能回归门禁

- **PASS**：`total=78 ok=71 improved=4 suspect=1 fail=0 retested=1 size_fail=0`；
  中位 **1.033×**、几何 **1.038×**；体积逐项超阈值 0 项。
- 改善 4 项：b86 −26.2%、b52 −17.0%、b68 −14.7%、b55 −11.7%。
- 存疑 1 项：b39_hash_open（复测合并 +12.2%，漂移 10.1%，10–20% 带内，**不是 FAIL**）。
- **真实回归 0 项**。E1 的墙钟由两轮 `ab_bench --reps 9` 确认在噪声内
  （几何 1.0025 / 1.0012）。


## 六、已知问题

1. b37 的真实瓶颈（`_opt_copy` 吞掉 LOADD 候选 → `_loadhoist_pure` 不认 `JCMPVLEN`
   → `_loadhoist_mem_safe` 的 h 别名集含 `STORED`）留给下一轮，已按依赖顺序立项。
2. E1 引入的 269 对非逐字节产物差异（语义等价，已用行为对拍与指令流等价证明）。
3. 三条工具链/语言小毛病已登记 `docs/07-gaps.md` §5.2（`--trace` 实参渲染丢值、
   不支持裸 `{}` 语句块、优化期诊断会被静默吞掉）。
