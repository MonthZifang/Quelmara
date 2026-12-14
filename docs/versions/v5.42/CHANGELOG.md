# v5.42 — 清单第六批 12 项 + 棘轮 **163 → 150**

- 日期：2026-12-14

## 一、12 项真注册 + 2 条补记（done 64 → **78**）

**注册**：`t181_qlmc_lib` / `t182_qlmc_memdiff` / `t183_qlmc_vecpop` / `t184_qlmc_strptr` /
`t190_qlmc_intcall` / `t41_mem_lib` / `t53_regress` / `t57_vecnest` / `t74_set_deque` /
`t76_codec` / `t78_lru` / `t80_md5`

**补记**：
- `t105_strorder` —— **v5.41 修 std/gen token 空间后转绿**
- `t21_slice` —— 早已进 CASES（v5.35），补记四格 + `elf_diff`

**流程照前五批**：每项先跑 `diff_sweep` 四格（stage-0/q lmc × PE/ELF）stdout+rc 一致才注册；
注册后 `elf_diff` **14/14 逐字节一致**（8–46 字节，rc=0）。**四格和 `elf_diff` 全用 v5.41 全量产物重跑过。**

## 二、判 ❌ 17 条（都是 qlmc 侧能力分叉，stage-0 可编可跑）

| 原因 | 夹具 |
|---|---|
| struct 字段聚合类型 | `t11` / `t9` |
| 语法子集不足（期望标点 #2/#27）| `t12` / `t13` / `t56_generic` / `t81_generic_infer` |
| `len()` 只支持 str/vec | `t16_arrays` / `t36_arrparam` |
| 不认 `?` | `t17_result` / `t83_resagg` |
| 类型缺口 | `t19_option` / `t51_rc` |
| 只支持 `@ffi("dll","Sym")` | `t50_simd` |
| **帧超出（416 槽）** | `t82_vecmap` |
| map 字段访问缺口 | `t86_mapstruct` |
| **单函数 >40 个 f64 字面量** | `t90_mathfn` |
| 未定义 `to_str` | `t93_f64print` |

**每条都写进 BACKLOG 证据 + ❌ 原因。**

**另**：E-gate 表头旧写"不可执行 1、剩 1"，实际 E10/E16 都 ❌ → 改成"不可执行 2、剩 0"。

## 三、棘轮 **163 → 150**

实测 `--strict --max-gap 150` rc=0、149 rc=1。
`check_cases --self-test` **51/51**。
**真差分 194/344 = 56.4%**、零引用 **6**、缺口 **150**。
CI 两处 + `check_cases.py` 文档示例已同步。

## 四、验收

| 判据 | 结果 |
|---|---|
| `backlog_status` | **PASS**（404 行；**META done=78**；A=74 B=200 C=106 D=7 E=16 P0=1）|
| `backlog_status --self-test` | **8/8** |
| `qlmc_test` | **509/0** |
| 文本门禁 | 全 PASS |

## 五、两条如实说明（都值得记）

### ① 它用了**别的 worktree 的产物**，但说清了

> 编译器拷的是 `wt-a641b/build/base/qlmc.exe`（`a8ec02d` 源，9,345,536 B，md5 `b83d6616…`，00:59 产物）。

**而且它承认了一个自己踩的坑**：

> 最初误用侧分支 `bd923c2` 的**旧产物**，`qlmc_test` 出现 3 条既存红
> （2× v5.39 return 数组→切片、1× v5.40 pub）；**换全量产物后清零，注释已更正。**

**这正是 R4 那条"编译器陈旧会致假红"的又一次** —— 而它**自己发现并纠正了**。

### ② 它拒绝注册一个"看起来过了"的夹具

> `t62_pool_log` 四格 OK 但**带 wall clock**；`elf_diff` 是**裸字节比较**（没接 B009 的时间戳归一化），
> **故留 ⬜ 不注册**，已在 `qlmc_test.py` 注释说明。

**这个判断很关键**：

> v5.34 的 B009 只在 `diff_sweep`/`qlmc_test` 的 **stdout 判据**里加了时间戳归一化，
> **`elf_diff` 走的是另一条路径，没有归一化。**

**⇒ 如果它为了让数字好看而注册，就会埋一个"随机红"的地雷。**

## 六、🔴 一个副产品发现：`elf_diff` 缺时间戳归一化

> B009 的归一化只加在 `diff_sweep` / `qlmc_test` 的 stdout 判据里；
> **`elf_diff` 的裸字节比较没有** —— 所以任何带 wall clock 的 ELF 夹具**必然随机红**。

**这是"同一约定在多消费点没贯彻"的第八例。**

**应登记，且修法明确**：把 `qlm_stdout_norm.py` 接到 `elf_diff`。

## 七、进度

| 项 | 值 |
|---|---|
| 清单 done | **64 → 78 / 404** |
| `check_cases` 缺口 | **163 → 150** |
| **真实差分** | **194/344 = 56.4%**（v5.15 是 39.5%）|
| 零引用夹具 | **6**（v5.15 是 14）|
| `qlmc_test` | **509/0** |
