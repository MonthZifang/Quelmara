# INLINE-REPORT —— v5.59 窄内联 v1 + 循环携带非负归纳（task-49 收尾）

> 任务：`task-49`（窄内联 v1，b57 主攻）。分支 `inline`，基线 master `f00a341`。
> 工作树：`/root/Quelmara/wt-inline`（本分支未合并）。
> 目标锚：`goal-418dd742` 性能追平 C / 自动向量化。
> 结论：**b57_pow_mod 从 ~169ms → ~119.7ms（C ~116ms，≈1.03×），两趟 min-of-5
> 120.9 / 119.7ms，校验和 288251 与 C 逐字节相同；`--no-inline` 精确回到旧
> 路径（322 个两侧可编夹具里 320 个与旧编译器产物逐字节相同，剩 2 个是独立
> 的非负归纳优化所致、stdout/rc 一致）；冷编 stage2==stage3；
> check_docs/check_cases/check_bad/qlmc_test 全 PASS，76 基准无 >5% 回归。**

## 0. 摘要

| 项 | 结果 | 判据 |
|---|---|---|
| `b57_pow_mod` 两趟 min-of-5 | **120.9 / 119.7 ms**（C 116.2–116.5；两趟最小 119.7） | **≤120ms、校验和 288251 同 C** |
| 内联 v1 形状 | 多返回路径合并 / 分支 / 调用链 / 形参按值拷贝（循环体实测负收益已回退，§9） | task-49 #1 |
| `--no-inline` = 旧路径 | **320/322** 个两侧可编夹具产物逐字节相同；2 个例外见 §4.2 | task-49 #2 |
| 非匹配/谓词真夹具 stdout/rc | 402 个夹具：**0 个行为回归**；100 个产物变化逐条列在 §5 | task-49 #2 |
| 冷编不动点 | `stage2 == stage3`（sha256 `6b64824e6491ddf3…`） | task-49 #3 |
| `check_docs` / `check_cases` / `check_bad` | PASS / RATCHET PASS（108≤108）/ PASS（107 负向） | task-49 #4 |
| `qlmc_test`（全量，PE+wine） | **通过 714 项 失败 0 项**（含新夹具 `inline_small` 两条 PASS） | task-49 #4 |
| 76 项基准 A/B（新 vs master） | **76/76 PASS**；b57 167.5→119.6ms（−28.6%）；无 ≥5% 回归 | 无 >5% 无法解释的退化 |

## 1. 环境与复跑命令

| 项 | 值 |
|---|---|
| 工作树 / 分支 | `/root/Quelmara/wt-inline`，`inline`，基于 master `f00a341` |
| 旧编译器（基线） | master PE `build/qlmc.exe`，md5 `8b5bf64e74fd0eab246b917749883580`（1,621,504 B）；ELF 等价物 `/tmp/inline/qlmc_base`（master 源码 + `/tmp/sub_c.exe` 冷编，md5 `3cf4d006…`） |
| 新编译器（ELF 自测） | `/var/tmp/inl3/qlmc_fin4`（sub_c 冷编本分支源码），md5 `31c496daad6ebc5fca0a5c0a911ef2f0`，1,677,794 B |
| 新编译器（PE 官方冷编） | `/var/tmp/inl3/final_s1.exe`（stage-0 编本分支源码）、`final_s2.exe`/`final_s3.exe`（不动点） |
| C 侧 | `/usr/bin/gcc` `-O2`，`b57_c` 由夹具同源 C 编译 |
| 机器 | 24 逻辑核共享开发机（同时跑其它 agent 任务），计时按进程内 `now_ns()` min-of-N |

```bash
# 快速冷编（迭代用）
/tmp/sub_c.exe build bootstrap/qlmc/qlmc.qma --target elf -o /var/tmp/inl3/qlmc_fin4
# 官方冷编链（PE）：stage-0 -> s1 -> s2 -> s3，判据 s2 == s3
python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o /var/tmp/inl3/final_s1.exe
wine /var/tmp/inl3/final_s1.exe build bootstrap/qlmc/qlmc.qma -o /var/tmp/inl3/final_s2.exe
wine /var/tmp/inl3/final_s2.exe build bootstrap/qlmc/qlmc.qma -o /var/tmp/inl3/final_s3.exe
sha256sum /var/tmp/inl3/final_s{1,2,3}.exe
# b57 计时（两趟 x min-of-5）
python3 bench/speed/ab_compare.py --base build/qlmc.exe --new /var/tmp/inl3/final_s2.exe \
        --reps 5 --only b57_pow_mod --workdir /var/tmp/inl3/ab-b57
# 产物 A/B 扫（402 夹具 x 三编译器：master / 新 / 新 --no-inline）
python3 /var/tmp/inl3/sweep3.py
python3 /var/tmp/inl3/ni_all4.py
```

## 2. 交付内容

本分支（`inline`）的提交：

| 提交 | 内容 |
|---|---|
| `14f1fe7` | **内联 v1**：多返回路径合并 / for / 调用链 / 形参按值拷贝；`--no-inline` 开关；调用点/嵌套/IR 预算 |
| `9de6c6f` | **循环携带非负归纳**（WIP 落盘）：`_nn_carry_induct` / `_nn_rot_induct` / `_nn_c_prove` / `_nn_c_inst` / `_nn_c_derive_*` + `_nn_loop_induct` 内层回边放宽；b57 的 `% 1000003` 改走无符号链 |
| 本提交 | 收尾：`--no-inline` 语义修正、递归判据修复、循环体内联回退、帧槽超限重试、自举缓冲扩容、编译器崩溃修复、`tests/inline_small.qma` + 注册、本报告 |

### 2.1 内联 v1 形状与预算（`14f1fe7` + 收尾收窄）

判据全部在 AST/IR 层可证（不看 vreg 编号，自举不动点安全）：

- 同模块、非 `@ffi`、非 void / f64 / 聚合返回；形参全为 8 字节标量；
- 体内变量封闭（每个变量引用都是形参或体内声明）；
- 体内无 defer / match / foreach / parfor / exit / 闭包 / 容器字面量 /
  方法调用 / 裸 `return;` / **循环（while、for）**；
- 沿同模块调用图 DFS 无递归（含直接自递归，收尾修掉一个漏判，见 §9.2）；
- 预算：`IL_MAX_SITES=8` 个调用点、`IL_MAX_DEPTH=2` 层嵌套、
  `IL_COST_LIMIT=40`（AST 估算）、`IL_MAX_IR=320` 条累计增量；
- 失败方向：任何一条不满足 → 原样发 `OP_CALL`，不发 IR/不占 vreg/不动作用域。

实现要点：形参按值拷贝（v4.119 的直绑会被体内改写污染调用方）、结果变量 +
合并标签（多返回路径），内联体的 `return` 不再跑调用方 defer
（`C_ILDEP == 0` 才 `_emit_defers`），局部变量作用域在内联结束后截回。

> 与 `14f1fe7` 的差异：那一版允许 `for`/循环体；收尾的 76 项基准 A/B 实测
> 循环体内联在 3 个基准上造成 4.4×–5.5× 变慢（变量寄存器争用 → 落帧槽），
> 已回退为"含循环体不内联"，数据见 §9.2。这是按 task-49 "负收益就回退、
> 不假绿"的纪律。

### 2.2 循环携带非负归纳（`9de6c6f` + 本提交的收尾）

老的非负分析（v4.122~v4.169）只认：单定义临时值、计数循环归纳变量、
LCG、收敛型循环。**"入口 1 次 + 体内 1 次"的循环携带变量**（b57 的
`r=(r*b)%mod`、`b=(b*b)%mod`、`acc=(acc+r)%mod`）全落在缝里，`% 常量`
一直走有符号魔数链（15 条、~19 拍）。本补丁对回边区间 `[h,i]` 内唯一写点
的变量做**写点执行序列**归纳：

1. `ndef[v] == 2`（入口 + 体内各一次）、入口写点 `ep < h`、未取址；
2. 没有跳转落进 `(ep,h)`（否则入口可能被跳过；跳过即源码层未初始化读 = UB）；
3. 入口值非负且带上界（`_nn_c_inst`：CONST/MOV/ADD/MUL/BINI(ADD/MUL/AND/SHR/SAR)/DIVC）；
4. 更新值在 `v ∈ [0,U]` 假设下非负且 ≤ U'，从入口上界迭代到不动点
   （U 单调增、2^62 溢出闸、12 步不收敛就放弃）；
5. 旋转计数环（v4.167 之后 `while` 的常态：守卫在回边上）由
   `_nn_rot_induct` 单独证 `ivar ∈ [0, hi]`，体内派生临时值由
   `_nn_c_derive_all/_loops` 补 nn/ub。

证不出就什么都不标，`DIVC` 继续走有符号链（失败方向安全）。

## 3. b57_pow_mod：性能与归因

### 3.1 两趟 min-of-5

| 趟 | master | 本分支 | C |
|---|---:|---:|---:|
| 第 1 趟（5 次最小） | 168.54 ms | **120.85 ms** | 116.25 ms |
| 第 2 趟（5 次最小） | 169.80 ms | **119.67 ms** | 116.43 ms |
| 校验和 | 288251 | 288251 | 288251 |

两趟最小 119.67ms ≤ 120ms；两趟分别 −28.3% / −29.5%。

**b57 的加速不是内联带来的**：

| 编译器 | 源码状态 | 产物 md5 | T |
|---|---|---|---|
| master `f00a341` | 无 v1 / 无非负归纳 | `349e4989b3feeec90a7e78a0d16effd6` | ~169–170ms |
| `14f1fe7`（仅内联 v1） | v1 生效，无新归纳 | **`349e4989…`（与 master 逐字节相同）** | ~169ms |
| 本分支 | v1 + 新归纳 | `f6a7c3b2f7d3286fb149722f75d5750c` | **~119–120ms** |

最后一行与上一行的唯一区别是新归纳（v1 对 b57 不命中：pow_mod 已被
v4.119 通用叶子内联搬进 main）。反汇编证据：`% 1000003` 的 15 条有符号
魔数链（`mov/sar/xor/sub` 修正）变成 8 条无符号链（`shr/imul/sub`），
主循环每轮少 ~7 条指令。这就是任务背景里"强开无符号 DIVC 166→120ms"
的结构化实现。

### 3.2 归因实验

- `b57 --no-inline`：`f6a7c3b2…`（= default），122.4ms——开关只关 v1，
  此处 v1 本来就没命中，故产物与默认相同；证明加速不来自 v1。
- `14f1fe7`（仅 v1）编 b57：产物 `349e4989…` 与 master 逐字节相同；证明
  v1 不改变 b57 的旧路径。

## 4. `--no-inline`：语义与"旧路径逐字节相同"

### 4.1 语义（本提交修正）

`--no-inline` **只关 v5.59 内联 v1**，v4.117 纯表达式 / v4.119 通用叶子
内联保持（它们是 v5.58 就有的"旧路径"）。理由：

- 判据是"A/B 出 v1 的影响"：若把旧路径一起关掉，b57 会从 ~167ms 掉到
  ~455ms——那是换了一个编译器，不是 A/B；
- 关掉 v1 后，任何**没有**被新归纳改动 codegen 的夹具，产物必须与旧编译器
  逐字节相同（本版 320/322）；被新归纳改动的 2 个夹具单独列出（§4.2）。

开关占 `SW_TARGET` bit 17（static_word 已满 128 槽；扩槽会改每个产物的
.bss 大小），只在编译期读，**不进任何产物**。

### 4.2 旧路径逐字节判据（402 夹具）

对每个夹具编三份：master / 新默认 / 新 `--no-inline`。

- 322 个两侧都编得过的夹具里：**320 个 `--no-inline` 产物与 master 逐字节相同**；
- 2 个不同（都属于"新归纳让 `% 常量` 走无符号链"的谓词真夹具，行为一致）：
  - `inline_gen`：`--no-inline` 产物 == 强制关 v1 的编译器产物（`cb0afe90…`），
    与 master 的差异来自新归纳，不是开关失效；
  - `lcg_branch`：`--no-inline` == default，产物因新归纳变化，stdout/rc 同 master；
- 80 个两侧都编不过（平台/子集边界，A/B 不计）；
- 新夹具 `tests/inline_small.qma`：default 8584 B；`--no-inline` 7845 B ==
  master 逐字节（md5 `bd62cf8c…`），stdout/rc/stderr 全同。

### 4.3 内联 v1 的 IR 证据（`tests/inline_small.qma`）

`qlmc irdump`（default vs 强制关 v1 的构建）：

| 函数 | 关 v1 | 开 v1 | 说明 |
|---|---:|---:|---|
| `main` | 162 IR / 85 vregs / 22 个 CALL | **342 IR / 153 vregs / 14 个 CALL** | 8 个调用点被内联 |
| `chain3` | 9 IR，1 个 CALL | **17 IR，0 个 CALL** | 调用链两级内联 |
| `sign_scale`（多返回） | 叶函数 | 叶函数 | 被 main 内联后 CALL 消失 |
| `sum_to`（含 for） | 36 IR | 36 IR | **收尾后不再内联**（循环体回退） |
| `fact` / `mk_pair` / `noisy` | — | 保持 CALL | 递归 / 聚合返回 / 含 print 副作用 → 判据拒绝 |

## 5. 产物 A/B（402 夹具：401 个既有 + `inline_small`）

扫法见 §1 的 `sweep3.py`：master vs 新默认 vs 新 `--no-inline`，比较**产物
字节**；产物不同时运行两侧比较 stdout/rc/stderr。

| 类别 | 数量 | 说明 |
|---|---:|---|
| 产物逐字节相同 | 222 | 内联/归纳均未命中（"非匹配夹具产物不变"） |
| 产物变化、stdout/rc/stderr 相同 | 95 | 内联 v1 或新归纳命中，逐条列在下方 |
| 产物变化 + 环境性输出差异 | 5 | 时间戳/性能计数/网络噪声，master 侧自身也会抖（见 §5.2） |
| 两侧都编不过 | 80 | 平台/子集边界（a64/f64/`@derive` 等），A/B 不计 |
| **新编得过、旧编不过** | **0** | 收尾时修掉 5 个（§6），最终为 0 |

### 5.1 产物变化的夹具清单

- **v1 命中（98 个；`--no-inline` == master）**：
  `s1_basics, s2_str, s2_assert, s16_stackargs, s18_vecagg, s38_modscope,
  s40_generic, s44_wideargs, s45_aesmain, t49_width, t85_narrowstore,
  pow2_mod, inline, inline_small, nonneg_sound, load_endpoints, sw_slots,
  strconst, boundsfail, str_escapes, csubns_spill, t44_str, t46_json, t129_ds,
  map_str_key, opt_copy_use, interval_hoist, t75_utf8, gen_oob, log_streams,
  doc, t31_logic, t128_mainret, t141_vecindex, t153_interp_fn, t105_strorder,
  t41_mem_lib, t53_regress, t74_set_deque, t76_codec, t78_lru, t80_md5,
  t205_strcmp_branch_only, t43_sha256, t45_url, t63_inflate, t65_x25519,
  t67_ecdsa, t71_rsa, t72_rsa2048, t73_ghash, t87_callrelax, t95_hash512,
  t97_blake2b, t62_pool_log, t106_weblib, t107_staticfile, t109_cookie,
  t110_session, t111_multipart, t112_httpdate, t113_csv, t114_path, t115_uuid,
  t158_chunk, t42_crypto, t99_regex, t122_syncport, t161_p384chain,
  t179_arg_types, t48_aes, t66_tls13, t68_x509, t69_tls_client, t79_sse,
  t176_slot0_share, t176_tls_policy, t177_tls_cv_gate, t177_ws_sse,
  t130_router_dispatch, f64_elf, ifconv_basic, ifconv_b35like, t108_staticserve,
  t121_syncmpmc, t140_net6, t143_parshard, t169_spin_wait, t172_park_linux,
  t174_peer_ip, t175_static_words, t200_ucore, t47_gzip, t55_sync, t58_stdmin,
  t64_math, t70_times, hello`
- **新归纳命中、v1 无关（2 个）**：`inline_gen`、`lcg_branch`。

### 5.2 五个"环境性"输出差异（均与本次改动无关）

| 夹具 | 差异 | 证据 |
|---|---|---|
| `log_streams` / `t62_pool_log` / `t175_static_words` | 日志时间戳差 1–3ms 边界 | 内容与行序相同；`tests/qlm_stdout_norm.py` 的时间戳归一化正是为此 |
| `t200_ucore` | `eff=` 性能数字随机器负载变化 | 同一二进制重复运行也变；PASS 行相同 |
| `t174_peer_ip` | 网络夹具 rc 抖动（2/3） | master 二进制手动跑 3 次：rc=2/3/3；ELF 侧 `tcp_connect("::1")` 是已知 fail-fast，端口/线程先后决定先撞哪个 |

## 6. 收尾修掉的 5 个编译回归（初测发现）

| 夹具 | 症状（修前） | 根因 | 修法 |
|---|---|---|---|
| `t177_ws_sse` / `t121_syncmpmc` | 编译器自己崩：`vec index out of bounds` | `_nn_loop_induct` 调 `_nn_loop_derive_all(..., h, i+1)`；回边是函数最后一条指令时 `i+1 == len(ir)` 越界读 | 传 `i`；`_nn_loop_derive_all` 内加 `i < len(ir)`、`d < len(ndef)` 兜底；`_nn_rot/_carry` 的 `ndef.get` 补上界 |
| `t69_tls_client` / `t176_tls_policy` / `t177_tls_cv_gate` | `qlmc: 局部变量/聚合超出帧（416）…需要 417`（master 能编） | v1 把被调函数的变量搬进 `tls_client_handshake`（原本已用 415 槽），多 2 格就撞上限 | `_st_units` 撞上限时先记标志、用夹在限内的假槽号跑完 lowering；`_compile_range` 对该函数**整体禁用 v1 重编一次**；仍超限才按原口径 die（绝不吞错误）。三个夹具恢复：stdout/rc/stderr 与 master 全同 |
| 自举（`qlmc` 编自己，`-j auto`） | `qlmc: 编译缓冲不够（线程 3）` | 产物 1.65→1.72MB，`ARENA_CAP/4` 每线程 1MiB 装不下最大 worker | `ARENA_CAP` 4MiB→8MiB（只动编译期工作区；同一源码 `-j 1` 与 `-j auto` 产物仍逐字节相同） |

另修：`_nn_carry_induct` 顶部判据注释与实际实现不一致（实现有意去掉
"入口不能被外层回边包住"一条，理由已写清），以及 `_nn_loop_induct`
旧注释里 `i+1` 的隐患说明。

## 7. 冷编不动点（官方 PE 链）

```text
stage-0 -> s1：11,382,784 B，8m59s，sha256 5c3a1ba7ff5217b61f29a9893bc671fa7b767e17eb192bc114e5c70510164c2d
s1 -> s2    ：1,717,760 B，6.3s，sha256 6b64824e6491ddf39a0ddee0a4c1cc0ad53f9326e405dd064b968ad465b8f87b
s2 -> s3    ：1,717,760 B，5.8s，sha256 6b64824e6491ddf39a0ddee0a4c1cc0ad53f9326e405dd064b968ad465b8f87b
sha256(s2) == sha256(s3)   ✅
```

（`s1` 由 stage-0 Python 编出，和 `s2` 是不同后端，本来就不该逐字节相等；
判据是 `s2 == s3`，与 `tests/bootstrap_test.py` 的口径一致。）

`-j 1` 与 `-j auto` 自编译产物逐字节相同（md5 `e5a6e26ff439656a28e54ddcf724c766`，
1,746,758 B；auto 4.8s / j1 11.8s）。

## 8. 门禁

```text
python3 tools/dev/check_docs.py                         -> PASS（740 个 md）
python3 tools/dev/check_cases.py --strict --max-gap 108 -> RATCHET PASS：108<=108（无新增缺口）
python3 tools/dev/check_bad.py                          -> PASS：107 个负向用例两侧按预期编不过
python3 tests/qlmc_test.py --qlmc <新 PE 编译器>        -> 通过 714 项 失败 0 项
```

`tests/inline_small.qma` 已注册进 `tests/qlmc_test.py` 的 `CASES`（2 元组），
PE 侧差分（stage-0 vs 新编译器、wine 运行）stdout/rc/stderr 全同。

## 9. 76 项基准 A/B（新 vs master）与性能回归修复

### 9.1 结果

`bench/speed/ab_compare.py`（四趟 ABBA，`--reps 5`，两侧都用 ELF 产物同台；
基线 `/tmp/inline/qlmc_base`，候选 `/var/tmp/inl3/qlmc_fin3`）：

```text
有效 76/76；产物逐字节相同 71/76；复测项 8
复测后仍 >=+3%: b23_lcs +3.1%
门禁: PASS（无基准比基线慢 >= 5%）
```

| 基准 | 基线 (ms) | 候选 (ms) | 候选/基线 | 产物 |
|---|---:|---:|---:|---|
| `b57_pow_mod` | 167.509 | **119.578** | **0.714（−28.6%）** | 异（新归纳） |
| `b66_integrate` | 7.265 | **5.162** | **0.711（−28.9%）** | 异（新归纳） |
| `b69_hash_fib` | 3.789 | 3.317 | 0.875（−12.5%） | 异（新归纳） |
| `b23_lcs`（复测） | 7.453 | 7.681 | 1.031（+3.1%） | 异（新归纳，<5%） |
| `b3_recursion` | 9.202 | 9.128 | 0.992 | 同 |
| `b36_call` | 8.440 | 8.452 | 1.001 | 同 |
| `b77_rec_fib` | 0.827 | 0.820 | 0.991 | 同 |
| `b13_collatz` | 135.985 | 137.053 | 1.008 | 同 |
| `b53_thread_sim` | 4.239 | 4.243 | 1.001 | 同 |
| `b10_ackermann` | 0.001 | 0.001 | 1.010 | 同 |

产物变化的 5 项：`b57` / `b66` / `b69`（新归纳把 `% 常量` 改无符号链）、
`b70_lin_search`（−0.7%，噪声级）、`b23_lcs`（+3.1%）；其余 71 项产物逐字节
相同。`b3` / `b36` / `b77` 三项回归哨兵全部 ±1% 内（远低于 3% 阈值）。

**v1 本身在 76 基准上没有可测收益**：没有一个基准因为多返回路径内联而变快
（b57 的热路径本来就被 v4.119 内联；b66/b69 的提速来自新归纳）。这是诚实
现状——v1 目前是"形状覆盖"（把旧路径不认的多返回小函数搬进调用方），
不是性能杠杆；收尾砍掉有负收益的循环体形状后，它的净性能影响 ≈ 0。

### 9.2 初测发现的 4 个性能回归（已修，最终 AB 见上表）

| 基准 | 初测（修前） | 根因 | 修法 | 修后 |
|---|---:|---|---|---|
| `b53_thread_sim` | 4.30 → **22.2ms（5.5×）** | v1 把 4 个调用点的 `work`（含 `for`）全内联进 main；循环变量/累加器超出变量寄存器池 → 每轮落帧槽 | **含循环体的函数不内联**（`_il_block_walk` shape 模式对 S_WHILE/S_FOR 返回 0；调用图模式仍遍历以保递归检测） | 4.34ms，产物 == master |
| `b33_startup` | 0.002 → **0.008ms（4.4×）** | 同上，`init()` 的 while 体 ×4 内联 | 同上 | 0.002ms，产物 == master |
| `b13_collatz` | 136.1 → **154.8ms（+13%）** | 同上，`clen` 的 while 体被内联进外层循环 | 同上 | 136.1ms，产物 == master |
| `b10_ackermann` | 1.10 → **1.35µs（+22%）** | `_il_cycle` 的 seen 判据直接 `continue`，**候选自身的直接递归没被识别**（候选不在内联栈里）；ack 被搬进 main（IR 50→196），违反"无递归"判据 | `_il_cycle` 在"节点已见过"时若 `cur == fi` 返回 1（递归） | 1.10µs，产物 == master |

其余复测 >3% 项：`b23_lcs` +3.4%（新归纳改 codegen，产物 272d2e87；<5% 阈值）、
`b48_sum_matrix` +3.7% / `b73_graph_bfs` +3.3%（两侧产物逐字节相同 → 机器噪声）。

## 10. 未做 / 边界（诚实清单）

- **A64 不内联**：`_inline_v1_try` 入口 `_cur_arch() != ARCH_X64` 短路，A64
  产物逐字节不变（sweep 里 A64 夹具两侧都编不过，未单独跑 arm64 产物）。
- **拒内联的形状**：递归（含直接自递归）、聚合返回/形参、f64、闭包/捕获、
  @ffi、defer、match/foreach/parfor/exit、方法调用、容器字面量、裸 `return;`、
  **含循环体（while/for）**。
- **非负归纳只认常量除数**：变量除数走原路径；`OP_SUB`/`OP_LOAD` 等未纳入
  证明器（保守返回 -1）；内联深度/调用点预算之外不展开。
- **b57 与 C 仍差 ~3%**（119–121ms vs 116ms）：剩余是 `e>>1`、分支布局与
  调用链残差，本版不做。
- **帧槽超限重试**是"整函数禁用 v1 重编一次"，只在该函数真的撞 416 时发生，
  不是按溢出槽做的内联启发式（v2.96 `no_inline` 的教训：用分配结果反推
  内联决策会随分配器抖动，破坏 `-j` 确定性与不动点；本判据只看 AST/IR 形状）。
- **没有改 VERSION**；没有合并到 master。

## 11. 复跑命令

```bash
# 1) b57 两趟 min-of-5（ABBA，reps=5）
python3 bench/speed/ab_compare.py --base build/qlmc.exe \
    --new /var/tmp/inl3/final_s2.exe --reps 5 --only b57_pow_mod \
    --workdir /var/tmp/inl3/ab-b57 --json-out /var/tmp/inl3/ab-b57.json

# 2) 产物 A/B（402 夹具）
python3 /var/tmp/inl3/sweep3.py
python3 /var/tmp/inl3/ni_all4.py

# 3) 冷编不动点
python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o /var/tmp/inl3/final_s1.exe
wine /var/tmp/inl3/final_s1.exe build bootstrap/qlmc/qlmc.qma -o /var/tmp/inl3/final_s2.exe
wine /var/tmp/inl3/final_s2.exe build bootstrap/qlmc/qlmc.qma -o /var/tmp/inl3/final_s3.exe
sha256sum /var/tmp/inl3/final_s{2,3}.exe

# 4) 门禁 + qlmc_test
python3 tools/dev/check_docs.py
python3 tools/dev/check_cases.py --strict --max-gap 108
python3 tools/dev/check_bad.py
python3 tests/qlmc_test.py --qlmc /var/tmp/inl3/final_s1.exe
```
