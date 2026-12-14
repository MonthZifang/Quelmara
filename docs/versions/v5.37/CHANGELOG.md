# v5.37 — 清单第五批 13 项 + 棘轮 **175 → 163**

- 日期：2026-12-14

## 一、13 项完成（12 B-diff + 1 E-gate）

**B-diff**：`t100_interp` / `t144_licm_bytes` / `t145_licm_multiedge` / `t146_const_div` /
`t147_itoa_magic` / `t149_store_back` / `t150_flag_loop` / `t152_interp_control` /
`t153_interp_fn` / `t155_interp_struct` / `t156_interp_enum` / `t178_phi_copy`

**E09 `qlmc_coverage`**：实测 **72/72 PASS**（7 m 5 s）

### 证据链（这一批的流程值得记）

1. **`diff_sweep` 全量扫 111 条待办**（v5.35 产物 md5 `cf6ed5e5…`，**先 t21_slice 验明正身**）
2. **61 条四格 OK**
3. **挑 12 条 `-j2` 复跑 48/48**
4. 注册进 `CASES`
5. **`elf_diff` 12/12 逐字节一致**
6. `qlmc_test` **PASS=476 FAIL=0**

> **"先全量扫 → 挑出的再 `-j2` 复跑 → 注册 → `elf_diff` 逐字节"** —— 四道关卡，
> 而不是"跑一遍看着对就注册"。

## 二、🔴 判 ❌ 10 项（每条都写清原因，不是笼统标记）

| 项 | 原因 |
|---|---|
| `t101_bounds` | 无 `interface` |
| **`t105_strorder`** | **`import std.gen` 让 qlmc fail-fast 崩**（3 行复现，v5.29/ei8/bl4 三个旧产物同崩 → **老 bug**） |
| `t115_derive` | 无 `@derive` |
| `t116_iface_multi` | 无 `interface` |
| `t124_macro` | 无 `macro` |
| `t126_closure` | 无 `closure` |
| `t148_f64_xmm` | 不认 `float` |
| `t98_constfn` | 无 `const fn` |
| `t99_generic_struct` | 无泛型 struct |
| **E10 `parallel_j4_gate`** | **`examples/sse_demo.qma` 的 `on_sub` 非 pub**：stage-0 rc=0、qlmc 血统 rc=2 ⇒ **`-j1` 参考产物都出不来** |

**另 45 条扫出能力分叉但未逐条判定，保持 ⬜** —— 没有为了"清零"而乱标。

## 三、✅ 棘轮 175 → 163（主动收紧）

`ck` 实测缺口 175 − 12 = **163**；已改：
- `ci.yml` 2 处
- `check_cases.py` 文档示例
- `BACKLOG §8` 验收行 / P0 行

**这是连续第三次主动收紧棘轮**（v5.32 的 205→176、v5.35 的 176→175、本版 175→163）。

> v5.32 立的规矩"棘轮的更新必须是注册动作的一部分"**已经生效了** ——
> 三批 agent 都不需要提醒就做了。

## 四、验收

| 判据 | 结果 |
|---|---|
| `backlog_status` | **PASS**（404 行 / 五元组 / 状态 / commit / 去重 / 已删除节） |
| `backlog_status --self-test` | **8/8** |
| `check_cases --self-test` | **51/51** |
| `check_cases --strict --max-gap 163` | **RATCHET PASS**（不带 max-gap 仍 rc=1） |
| 文本门禁 | `check_names` / `check_origin` / `check_docs` / `check_status_doc` / `check_builtin_arity` / `check_op_names` 全 PASS |

## 五、它主动提醒的两件事（都已派）

> **提醒：合并后 CI 的 `parallel_j4_gate` 一行仍会红（E10 的夹具问题，见②）；
> 另有 `import std.gen` 崩溃（发现 1）建议单开任务。**

**两个都已作为 P0 派出**：
- `wt-gen`：`import std.gen` 崩溃
- `wt-pub`：`pub` 检查过严（v5.11 回归）

**它没有"发现了但不说"，也没有自己顺手改别的线的东西。**

## 六、进度

| 项 | 值 |
|---|---|
| 清单 done | **51 → 64 / 404** |
| `check_cases` 缺口 | **175 → 163** |
| `qlmc_test` | **476/0** |

## 七、E10 那条我做了个判断

**E10（`parallel_j4_gate`）判 ❌ 是对的** —— 它没有"假装 ✅"。

但**这条必须修**，因为：
- `parallel_j4_gate` 是**验证 `-j` 确定性的核心门禁**
- 它现在**连参考产物都出不来** ⇒ **`-j1` vs `-j4` 的一致性完全没人验**
- 而 `-j` 依赖是 v5.3 刚修好的东西（`_fc_reset` 的 `C_SRET`）

**已作为 P0-2 派出**（`wt-pub`）。
