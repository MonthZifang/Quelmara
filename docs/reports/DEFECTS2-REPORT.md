# DEFECTS2-REPORT —— 历史遗留缺陷批次 2：台账红 + 🟡 项复核与修复（task-51）

- 工作树：`/root/Quelmara/wt-defects2`（分支 `defects2`，基于 master `484e29d`）
- 共享板任务：**task-51**；计划树 tree-65525703db6821a3
- 编译器基线：主树 `build/qlmc.exe`（md5 `219c6d0a…`）→ 复制到本树 `build/`
- 本轮编译器：冷编 stage-1 **`acdbab05…`**（stage-0 编，11516416 B）→ 最终使用
  stage-2 **`3a5df793…`**（stage-1 编自己，1727488 B，与仓库官方产物同一条链路；
  两者源码相同，生成行为一致，见 §6.6/§6.7 的构建形态差异）
- 产物 / 日志目录：`/var/tmp/def2/`；**VERSION 未改（5.58.0）**；未合并 master；未碰其它 `wt-*`
- 提交：`fix(qlmc)` → `docs(ledger)` 两笔（见 §9）

## 0. 结论（TL;DR）

| # | 项 | 修前（基线编译器） | 修后（新编译器） | 判据 |
|---|---|---|---|---|
| 1 | §7.73 未分类 → 台账红 | `backlog_gen.py --check` rc=1；`backlog_status.py` PASS | **两者 PASS** | §1 |
| 2 | §7.73.1 `x28` 槽零覆盖 | 块 2-a 起已有门禁，但 07-gaps 一直标 🟡 | **✅ 收口**（12 项全通过） | §2.1 |
| 3 | §7.73.2 A64 产物 5 KB 死字节 | hello 产物 **5578 B**（代码段 3329 B 多是 x86 死字节） | **2581 B**（代码段 **332 B**，−2997 B） | §2.2 |
| 4 | §7.73.3 注释版本标签 | 三处 `v5.42（A64-1 块 1）` | 改为 `v5.45（A64 块 1）` | §2.3 |
| 5 | §7.74 `float` 别名 | qlmc `未知类型 float`（rc=2）/ stage-0 打 `1.5` | **两侧 stdout 逐字节相同** | §5.1 |
| 6 | §7.74 `len([N]T)` | qlmc `len() 只支持 str 与 vec`（rc=2）/ stage-0 打 7 | **两侧 stdout 逐字节相同** | §5.2 |
| 7 | §7.74 `map` 字段访问 | 旧表写 ❌，实测**早已可用** | 只更正文档（不虚报修复日期） | §5.3 |
| 8 | §7.61 15 行分叉表 | 已收 / 平台差异 | **复核不变**（10 行实测 + 5 行引既有门禁） | §3 |
| 9 | §7.64 vreg 位移 f64 潜伏 | 4/30/8（早期警报常绿） | **仍未复现，保持 🟡 / D_RETAIN** | §4 |

**一句话**：修掉 3 项真实缺陷（`float` 别名、`len([N]T)`、A64 死字节）+ 1 项纯注释缺陷；
台账红不是"给 7.73 挑个类别"就完事 —— 生成器的 A/B/C/D 数字是**冻结快照**，
而它们枚举的对象集一直在正向演进，本轮一并改成单向棘轮（§1.2）。

---

## 1. 台账红（判据 1：两条 PASS）

### 1.1 原始红（未改任何东西时）

```
$ python3 tools/dev/backlog_gen.py --check
07-gaps 7.73 仍是开放状态但未分类：🟡 A64 块 1 的三条残余风险（v5.45 登记，全部影响块 2）；
请在 D_RETAIN/D_DELETE_REASON 里显式登记              [rc=1]
$ python3 tools/dev/backlog_status.py
PASS：总数/五元组/状态/commit/去重/已删除一节 全部成立  [rc=0]
```

`backlog_status.py` 当时已经是 PASS；说"两条都红"不准确 —— 红的是
`backlog_gen.py --check`。**并且它只是第一条红**：把 7.73 登记掉之后，
7.74 会接着报同样的问题，再之后 `build_markdown` 的 `check_counts()`
会因 A/B/C/D 数字不符而 `AssertionError`（见 §1.2）。

### 1.2 生成器与源不一致（修生成器，不绕过）

`check_counts()` 原来写的是**等号快照**：

| 断言 | 快照 | v5.59 真实枚举 | 为什么会变 |
|---|---:|---:|---|
| A-ports | 74 | **78** | v5.8 之后新增 4 个 `std/**/*.qma` |
| B-diff | 200 | **103**（登记 6 条 CASES 后 97） | 夹具注册进 `CASES` 是**正向演进**（v5.58 已注册 171 个） |
| C-builtin | 106 | **109** | 新增 3 个内建分派 |
| D-gaps | 7 | **8**（7.74 保留） | 7.73 收口 + 7.74 显式保留 |
| total | 404 | **315 → 309** | 上面四条之和 |

等号断言会在"做对了事"（注册夹具 / 加模块 / 加内建）时红，于是
`--check` 从某次注册起就不可能 PASS；此前一直被 7.73 的 `SystemExit`
挡在前面，所以没人看见。改法（`tools/dev/backlog_gen.py`）：

- A/C 改成**只增**下界、B 改成**只减**上界、D 与 `D_RETAIN` 条目数一致、
  total 与各分类之和一致；静态输入（旧 800 表）的 489/311/406/81/1/1 保持等号。
  "枚举器坏了导致某类归零/暴涨"仍然会红。
- §0 的 "→ 404 项"、§0.1 的合计行改成动态数字，并新增一行
  "v5.8 之后重新枚举"把 404→309 的差值逐项交代；
  §6 里硬编码的 "59 节" 改成按 `07-gaps` 实际已过时节数计算。

### 1.3 7.73 / 7.74 的分类（带理由）

| gap | 分类 | 理由 |
|---|---|---|
| **7.73** | `D_DELETE_REASON("obsolete", …)` | 三条已全部收口：7.73.1 由块 2-a 帧槽门禁覆盖（12 项全通过）；7.73.2 v5.59 起 A64 跳过整段 x86 运行库发射（hello 5578→2581 B）；7.73.3 注释标签已改 v5.45 |
| **7.74** | `D_RETAIN`（size L） | 14 行里 3 行已收（`float`/`len`/`map` 字段），**其余 11 行仍是真缺口**；它是一张"逐行最小探针"清单，不虚报成已修 |

### 1.4 结果

```
$ python3 tools/dev/backlog_gen.py --check
PASS：docs/BACKLOG.md 与真实枚举一致                   [rc=0]
$ python3 tools/dev/backlog_status.py
检查 docs/BACKLOG.md：309 条任务行
  声明总数 309；分类 A=78 B=97 C=109 D=8 E=16 P0=1
PASS：总数 / 五元组 / 状态 / commit / 去重 / 已删除一节 全部成立  [rc=0]
```

---

## 2. §7.73 三条残余风险复核

### 2.1 7.73.1 `x28` 槽访存路径零覆盖 —— ✅ 早已收口，文档滞后

本条要求的判据"块 2 的第一条：6 个变量 + print"落地成了
`tests/a64_frame_slot_test.py`，而且比原判据更硬（朴素写法会被常量折叠成
立即数，只证明写、不证明读；夹具用"体内有调用"的哑函数造运行期值）：

```
$ python3 tests/a64_frame_slot_test.py --qlmc build/qlmc.exe
  [PASS] six:  L2' irdump 有溢出写、也有读回 —— frame=40B、槽[0]、读次数 {0:1}
  [PASS] six:  L1 objdump x28 槽访存偏移逐个对 —— str [40] / ldr [40]（F=48）
  [PASS] six:  N 偏移扰动负控（必须读错值）—— 偏移 40→48 后 stdout 变成 b'30\n'
  [PASS] eight: str [56,48,40] / ldr [56,48,40]，负控读成相邻槽
  [PASS] pint: print_i64 边角值（0/7/-1/-1234/…/INT64_MAX）
  12 项全通过（0 失败、0 跳过）
```

### 2.2 7.73.2 A64 产物约 5.1 KB 死字节 —— ✅ v5.59 修掉（本次唯一"结构性"修复）

**根因**：`_gen_memcpy` … `_gen_f64_fmt` 这一整段是 x86-64 机器码生成器，
块 1 起在 A64 目标上**也照发**，只是 `_gen_memmove`/`_gen_strcmp` 等少数几处
跳过 `rt_pos` 的写入（见那两个函数里的"会把 A64 位置覆盖回 x86 死字节"注释）。
于是每个 `--target arm64` 产物都白带一截永远不会执行的 x86 指令流。

**修法**（`bootstrap/qlmc/qlmc.qma`）：该整段 + `_gen_now_elf`/`_gen_fparse_elf`
+ `_gen_memmove`/`_gen_strcmp` 在 `_cur_arch() == ARCH_A64` 时**整段跳过**。
A64 的运行库本来就是 `_a64_gen_runtime`（entry/pstr/pint）+
`_a64_emit_late_runtime`（按引用计数逐例程发射）两处枚举的，
"没接线的 RT"由 `_a64_rt_supported` + `_a64_check_rt_refs` 编译期点名 ——
`rt_pos == -1` 的依赖已在块 3 就处理过，不靠死字节兜底。

**实测**（`fn main(){ print("hi") }`，`--target arm64`）：

| 口径 | 修前（`219c6d0a`） | 修后（`acdbab05`） | 变化 |
|---|---:|---:|---:|
| 产物总大小 | 5578 B | **2581 B** | −2997 B（−53.7%） |
| 代码段（rdata 之前） | 3329 B | **332 B** | −2997 B |
| rdata | 2129 B | 2129 B | 不变（见下） |
| qemu-aarch64 运行 | `hi` rc=0 | `hi` rc=0 | 不变 |

反汇编（`aarch64-linux-gnu-objdump`）确认修后代码段 `0x78..0x1c0`
**全部是 A64 指令**（entry → print_str → print_i64 → main），末尾 `d503201f`
（nop）对齐到 4 字节，然后才是 rdata；修前同一位置是 x86 指令流夹在
A64 运行库与 `main`（`0x400b30`）之间。

**残留（不是本条，不冒充已修）**：rdata 里那 2129 B 是 **IAT/诊断字符串**
（`GetStdHandle`/`WriteFile`/`user32.dll`… + 各 fail-fast 消息）。x86-64 ELF
产物同样携带它们 —— 实测同程序 `--target elf` 5899 B 里同样有 45 条这类
字符串。要把它们也剥掉得动 `build_rdata` 的共用逻辑（影响 x86 产物字节），
风险远大于 2 KB 收益，本轮**不做**，只在 07-gaps 里写明边界。

### 2.3 7.73.3 注释版本标签 —— ✅ v5.59 修掉

`qlmc.qma` 里三处 `v5.42（A64-1 块 1）` 改为 `v5.45（A64 块 1）`：
块 1（`print("hi")` 真跑通）实际落地版本是 **v5.45**
（`docs/versions/v5.45/CHANGELOG.md` 首行）；v5.42 是同期的视图生命周期检查。
`grep -c "v5.42（A64-1 块 1）"` 修后为 **0**。

### 2.4 附带：`FTOI` 语义差异已由块 7 收口

原 7.73 附注要求块 7 二选一（3 条 `fcmp+csel` 复刻或登记 SKIP）。
块 7 选了前者：`_emit_ir_a64_ftoi` 先用位模式阈值判定再发 `fcvtzs`
（A64 的 `fcvtzs` 饱和：NaN→0、+Inf→INT64_MAX，与 x86 `cvttsd2si` 不同），
`tests/a64_f64.qma` 的 to_int 段（NaN/±Inf/越界/±0）在 qemu 上与 x86-64
逐字节相同（`a64_f64` 44 项全通过）。文档里改成 ✅ 并写清机制。

---

## 3. §7.61 15 行分叉表复核 —— 结论不变（全部已收 / 平台差异）

10 行直接起进程、两编译器各编一次比 stdout+rc（探针在
`/var/tmp/def2/probes/g61*.py`，产物 `/var/tmp/def2/probes/g61/`）：

| # | 探针 | qlmc | stage-0 | 判定 |
|---|---|---|---|---|
| ① | `map.get(缺键)` | rc=1 `quelmara: map key not found (fail-fast)` | 同文同 rc | ✅ 已修 |
| ② | int 键 `0` 的 `has/get/遍历` | `true / 42 / 1` | 同 | ✅ 已修 |
| ③ | `let c = v.pop()`（struct） | `16` | `16` | ✅ 已修 |
| ④ | `fs_mkdir` 失败/成功 | `-1 / 0` | `-1 / 0` | ✅ 已修 |
| ⑥ | `defer` 的 continue + break 路径 | `30` | `30` | ✅ 已修 |
| ⑦ | `1e19 / 1e300 / 1e-7` | `1e+19 / 1e+300 / 1e-7` | 同 | ✅ 已修 |
| ⑨ | `for x in vec[f64]/vec[bool]/vec[struct]` | `1.5 2.5 3 true false` | 同 | ✅ 已修 |
| ⑩ | `map.new(0)` | rc=2 同文拒绝 | rc=1 同文 | ✅ 已修 |
| ⑫ | 连续两个 `parfor` 归约 | `6 / 6` | `6 / 6` | ✅ 已修（修前 12） |
| ⑬ | `sleep_ms(-5)` | 立即返回、不挂死 | 同 | ✅ 已修 |

⑤（`_sext32` 符号扩展）、⑧（stage-0 `vec[f64]/bool` 元素读取）、
⑪（PE `cores()`）、⑭（`sleep_ms(≥2^32)` 分块）、⑮（超长 DNS 标签）是
内部辅助位/平台差异，判据分别在 `tcp_loopback` 四格、`vec_elem_types`、
PE `cores()` 实测、`sleep_ms` 分块 IR 断言与 v4.272 的平台差异说明里，
本轮**不重跑**（都在既有门禁里），也没有发现回归。

---

## 4. §7.64 vreg 编号位移触发的 f64 潜伏缺陷复核 —— 仍未复现，保持 🟡

- 探针 `tests/pit_u01_vreg_f64.qma`（CASES 内）在当前编译器上仍是 **4 / 30 / 8**
  （stage-0 与 qlmc 的 PE/ELF 四方一致）。
- task-34 已经做过"把 E_BIN 改回 v4.307 首版求值序再冷编"的实验，同一夹具
  **未复现**。本轮不再重复等价实验：换一种任意写法"仍然没复现"不构成比它
  更强的证据，而"触发集合未知"正是本条的定义。
- **判定**：不转 ✅（不虚报），`D_RETAIN` 的 7.64 保留；判据仍是"能确定性
  移位 vreg 编号的控制器（PRE-D）+ 旧复现转绿"，不是 `s21_f64` 常绿。
- 本轮的编译器改动**没有碰** `_lower_expr` 的 E_BIN 求值序（只在 E_CALL 的
  `len` 分支加了一条纯常量路径、在 `_type` 加了一个标量别名），不改变
  既有程序的 vreg 编号 —— x86 A/B 逐字节相同（§6.5）就是这条的证据。

---

## 5. §7.74 逐条探针 + 两处修复

### 5.1 `float` 别名（= f64）—— ✅ 已修

**修前**（基线编译器）：

```
$ wine build/qlmc.exe build /var/tmp/def2/g74/float.qma --target elf -o …
qlmc: line 2: 未知类型 float                              [rc=2]
$ wine /var/tmp/def2/g74/float_s0.exe        # stage-0 产物
1.5                                                        [rc=0]
```

**根因**：`_type()` 的标量分支只认 `f64`；而 stage-0 从 v1 起就把 `float`
映射成 `double`（`tools/stage0/qlm.py` 的 `"float": "double"`），
`t23_float`/`t148_f64_xmm` 的形参/返回值/局部变量全写 `float`。
旁证：qlmc 自己扫"返回 f64 的函数"的 `_prescan_f64_fns` 早就写了
`rt.s == "f64" || rt.s == "float"` —— 别名是既定口径，只是类型解析器漏了
（与 §7.72"双路径只有一边置标志"同型）。

**修法**：`_type()` 标量分支加 `if t.s == "float" { return TY_F64 }`。
**只认 `float`，不认 `f32`** —— stage-0 的 `f32` 是真 32 位浮点
（`"f32": "float"`），qlmc 没有该类型，别名成 f64 会静默改精度。

**判据**：新夹具 `tests/pit2_float_alias.qma`（局部变量 / 形参+返回值 /
struct 字段 / `vec[float]` / 与 `f64` 混写，6 处）进 `CASES`：
stage-0 与 qlmc 的 stdout/rc 逐字节相同。顺带解锁两条既有夹具
（`t23_float`、`t148_f64_xmm`），也一并进 `CASES`。

### 5.2 `len([N]T)` —— ✅ 已修

**修前**：

```
$ wine build/qlmc.exe build …/lenarr2.qma --target elf -o …
qlmc: len() 只支持 str 与 vec                              [rc=2]
$ wine …/lenarr2.s0.exe
7 / 44 / 18                                                [rc=0]
```

**修法**：`len` 内建的 lowering 在 vec/map/slice 之后补一条
`aty >= TY_ARRAY` 分支 → 编译期常量 `_ty_arr_len(aty)`
（`(ty - TY_ARRAY) >> 8`，类型码里本来就编码了长度）。

**失败方向**（两个坑，都是实测踩出来的）：

1. 第一版写成 `nd.op == E_VAR` —— `nd` 是 **E_CALL 节点本身**，条件恒假，
   实测仍然报"只支持 str 与 vec"；改成取 `fc.nodes.get(nd.b).op` 才对。
2. **只收纯 place 实参**（变量/字段）：`len(g())`（g 返回 `[3]int`）在 stage-0
   侧同样是拒绝（`len() 目前只支持定长数组、切片、map 或 str`），
   若在 qlmc 无条件折成常量，会把调用**及其副作用**整段丢掉。所以对
   `E_CALL`/`E_MATCH` 形态保持原诊断（rc=2），不静默。

**判据**：新夹具 `tests/pit2_len_array.qma`（局部 / 形参 / `while i < len(a)`
/ 算术四处）进 `CASES`。顺带解锁 `t16_arrays`、`t36_arrparam`（以前
07-gaps 把它们列为"真分叉、不注册"），两条也进 `CASES`。

### 5.3 §7.74 逐条探针（修前基线编译器；两编译器各编一次）

| 行 | 最小探针 | qlmc | stage-0 | 现状 |
|---|---|---|---|---|
| struct 聚合字段 | `tests/t9.qma` | rc=2 `本版 struct 字段不支持聚合类型（struct/enum/数组/切片/闭包）` | rc=0 | ❌ |
| `[]T` 字段 | `struct S { xs: []int }` | rc=2 同上 | rc=0 | ❌ |
| `[N]T` 字段 | `struct S { xs: [3]int }` | rc=2 同上 | rc=1 `下标只能用于定长数组…` | ❌（stage-0 假支持） |
| `chan[T]` 字段 | `struct S { c: chan[int] }` | rc=2 `期望类型` | rc=1 `期望 open，得到 'new'` | ❌ |
| interface 动态分发 | `tests/t101_bounds.qma` | rc=2 `顶层期望 fn / const / struct` | rc=0 | ❌ |
| 闭包 | `tests/t126_closure.qma` | rc=2 `未知类型 closure` | rc=0 | ❌ |
| **`float` 别名** | `let x: float = 1.5` | rc=2 `未知类型 float` | rc=0 打 `1.5` | ✅ **本轮修** |
| `?` 传播 | `tests/t17_result.qma` | rc=2 `非法字符 '?'` | rc=0 | ❌ |
| `option[T]` | `tests/t19_option.qma` | rc=2 `期望类型` | rc=0 | ❌ |
| **`len([N]T)`** | `let a: [7]int` → `len(a)` | rc=2 `len() 只支持 str 与 vec` | rc=0 打 7 | ✅ **本轮修** |
| 多载荷 enum | `tests/t12.qma` | rc=2 `期望标点 #2` | rc=0 | ❌ |
| `arena { }` | `arena { mem_alloc… }` | rc=2 `期望表达式`（在第 3 行的 `arena`） | rc=0 打 42 | ❌ |
| **`map` 字段访问** | `s.m.set/get/has`（struct 字段） | rc=0，`42 / true / 7` | rc=0，同 | ✅ **过时条目**（v5.45 后已可用） |
| `@derive` | `tests/t115_derive.qma` | rc=2 `只支持 @ffi("dll", "Sym")` | rc=0 | ❌ |
| `macro` | `tests/t124_macro.qma` | rc=2 `顶层期望 fn / const / struct` | rc=0 | ❌ |
| `const fn` | `tests/t98_constfn.qma` | rc=2 `const 后期望名字` | rc=0 | ❌ |
| 泛型 struct | `tests/t99_generic_struct.qma` | rc=2 `期望标点 #3` | rc=0 | ❌ |

**6 条本轮解锁/更正的夹具都先跑过 `tools/dev/diff_sweep.py` 四格**
（stage-0 PE / qlmc PE / stage-0 ELF / qlmc ELF）：

```
$ python3 tools/dev/diff_sweep.py --dir tests --only t23_float --only t148_f64_xmm \
    --only t16_arrays --only t36_arrparam --only pit2_float_alias --only pit2_len_array \
    --qlmc build/qlmc.exe
  夹具 6 个 × 4 格 = 24 格；PE 判据 OK 6 / DIFF 0；ELF 判据 OK 6 / DIFF 0
  横向 stage-0 自身 PE/ELF：same 6 / diff 0；退出码 0
```

---

## 6. 门禁与回归

### 6.1 台账 / 文本门禁

| 门禁 | 结果 | 备注 |
|---|---|---|
| `backlog_gen.py --check` | **PASS** | 309 条（A=78 B=97 C=109 D=8 E=16 P0=1） |
| `backlog_status.py` | **PASS** | 总数/五元组/状态/commit/去重/已删除一节 |
| `check_docs.py` | **PASS** | 744 个 Markdown；修了 1 处 `PASS=NNN` 越界（07-gaps 里不许写） |
| `check_cases.py --strict --max-gap 108` | **PASS（棘轮 104 ≤ 108）** | 注册 6 条后缺口从 110 降到 104 |
| `check_bad.py` | **PASS** | 107 个负向 / 41 条两侧同文 / 0 单侧分叉（qlmc 编的 stage-2 编译器） |
| `check_frame_slots.py` | **PASS** | parse slots=346（frame 2800 B），剩 70 格 |
| `check_op_names.py` | **PASS** | 96 项 0..95 逐项对上 |
| `check_static_words.py` | **PASS** | std 66 槽 + qlmc 19 个 SW_* 无冲突 |
| `check_origin.py` | **PASS** | 仅依赖标准库 |
| `check_status_doc.py` | **PASS** | 06-status 机器生成区块无漂移（WARN：采集 commit 121f404 ≠ HEAD，既有） |
| `check_names.py` | **FAIL（既有红，非本轮）** | 4 处旧名 `rosoto` 残留，全在 `docs/reports/GFX-PRESENT-REPORT.md:255` 等 master 上就有的报告文本里（这些文件本轮未改）；与 task-51 无关 |  <!-- legacy-ok: 历史报告对旧名门禁结果的引用，非代码残留 -->

### 6.2 `qlmc_test`（CASES 差分，PE 侧）—— 732 通过 / 0 失败

```
$ python3 tests/qlmc_test.py --qlmc build/qlmc.exe      # stage-2 编译器 3a5df793…
----------------------------------------------------
通过 732 项 失败 0 项
```

（此前用 stage-0 编的 stage-1 跑过一次 719/1：唯一红是
`selfhost/s67_thread_elf` 的 rc 0 vs -11 —— 两侧 stdout 完全相同、只在退出时
偶发 SIGSEGV。压力复跑：qlmc 产物 0/60、stage-0 产物 1/60 同样偶发，
是**既有的线程收尾竞态**，与本轮改动无关；见 §6.7 的构建形态说明。）

CASES 从 283 条增到 **289 条**（新增 `pit2_float_alias`、`pit2_len_array`
与被两条能力解锁的 `t23_float`、`t148_f64_xmm`、`t16_arrays`、`t36_arrparam`），
六条都先过 `diff_sweep` 四格 24/24 OK。

### 6.3 `elf_diff`（CASES 派生的 ELF 对拍）—— 289 通过 / 4 跳过 / 0 失败

```
$ python3 tests/elf_diff.py
----------------------------------------------------
通过 289 项 SKIP=4 KNOWN-RED=0 失败 0 项（用例 293/293）
```

基线（v5.58 文档）是 279 通过 / 4 跳过 / 0 失败；本轮 +6 条 CASES 全部
进入 ELF 对拍并通过，4 条 SKIP 仍是两侧都编不出 ELF 的 `@ffi` 夹具。

### 6.4 A64 全量（本轮的 A64 死字节改动必须在这里过）

```
$ bash tools/dev/run_a64_gates.sh --qlmc build/qlmc.exe
[1/8] a64_mem      PASS 通过 41 项 失败 0 项 SKIP=0
[2/8] a64_arch     PASS 通过 22 项 失败 0 项
[3/8] a64_prologue PASS 通过 5 项  失败 0 项 SKIP=0
[4/8] gfx          PASS 通过 25 项 失败 0 项 SKIP=1   （Xvfb + wine + qemu）
[5/8] ucore_parity PASS 通过 10 项 失败 0 项
[6/8] a64_str2int  PASS 通过 48 项 失败 0 项 SKIP=0
[7/8] toml_serial  PASS 通过 64 项 失败 0 项
[8/8] a64_f64      PASS 通过 44 项 失败 0 项 SKIP=0
== 汇总：8 PASS / 0 FAIL / 0 SKIP ==   （40.76s）
```

另跑的 6 个 A64 专项：`a64_frame_slot` 12、`a64_iface` 7、`a64_fib` 28、
`a64_atomic` 29、`a64_xchg` 32+1 SKIP、`a64_elf_container` 7 —— 全 PASS。

### 6.5 x86 A/B（旧编译器 vs 新编译器，产物逐字节）

对 385 个带 `fn main` 的夹具（根 `tests/*.qma` + `tests/selfhost/*.qma`）
用旧/新编译器各编一次 `--target elf`，比 sha256：

```
两侧都编过：305 个 → 全部逐字节相同
两侧都拒绝：  …（平台/能力边界，同因）
单侧（旧拒新收）：仅 6 条 = pit2_float_alias / pit2_len_array /
                 t23_float / t148_f64_xmm / t16_arrays / t36_arrparam
DIFF（两侧都编过但字节不同）：0
```

**注意事项**：第一次用 6 线程并发跑出 14 条假 DIFF —— 并发 wine + 共享
`.qlmcache/` 会互相干扰；改为逐条串行后 0 条。这条写进报告是因为它本身
就是"门禁并行度污染测量"的一个实例（同 §7.65 的教训）。

### 6.6 冷编不动点（动过编译器，必须跑）

```
$ QLM_NO_CACHE=1 python3 tests/bootstrap_test.py --strict
[0] stage-1（stage-0 编 qlmc）：PASS  554.2s
[1] stage-2（qlmc 编自己，-j auto）：PASS  5.7s  1727488 字节
[2] stage-2 与 stage-1 产物一致：111/111 组  PASS，2 组按平台跳过
[2.5] stage-2 错误路径干净退 2：PASS（rc=2）
[3] 不动点 stage-2 == stage-3（-j auto）：PASS  5.2s
[3.5] -j auto 产物 == -j1 产物：PASS  (12.3s)
--------------------------------------------------------
PASS：stage-2 可用且与 stage-1 逐字节等价
```

| 产物 | 大小 | md5 |
|---|---:|---|
| stage-1（stage-0 冷编 = 本轮 `build/qlmc.exe`） | 11516416 B | `acdbab050b83f46d505ca6fbcdf537c3` |
| stage-2（qlmc 编自己） | 1727488 B | `3a5df79366935d34c52e3b7cea386b5a` |
| stage-3（stage-2 编自己） | 1727488 B | `3a5df79366935d34c52e3b7cea386b5a`（== stage-2） |

stage-1 与 stage-2 大小不同是既有口径：stage-0 的 PE 容器带 4 节/符号表，
qlmc 自己产出的 PE 是 3 节、1.7 MB（主树 `build/qlmc.exe` 也是 1.7 MB 量级）。
不动点判据是 **stage-2 == stage-3**，两侧都对上。

### 6.7 一次"看起来像回归"的红：并发下的 `Quelmara.toml` 读取瞬态（已定位为**既有**问题）

**现象**：`qlmc_test` / `elf_diff` / `check_bad` 在**机器被并发占满**时，偶发
`qlmc: 打不开 Quelmara.toml（文件存在但读取失败）` 或
`quelmara: read_text() failed (fail-fast)`（后者是 rdata 里那条 fail-fast 消息）。
一旦命中，那个用例就被判成"qlmc 编不出"，表现为 `能力分叉`/`输出不同`。

**四组对照实验**（同一份源 `tests/bad/return_missing.qma`，8 并发 × 6 轮 = 48 次，
每次看最后一行诊断是否为正确的"返回类型不匹配"）：

| 编译器 | 构建方式 | 48 次并发里的坏次数 |
|---|---|---:|
| 主树 `build/qlmc.exe`（master 源码） | **qlmc 编**（1.7 MB） | **0** |
| `/var/tmp/callrep/qlmc_base.exe`（**别人的** wt-base 工作树，master 源码） | **stage-0 编**（11.3 MB） | **5** |
| 本轮 stage-1（只含 `float`/`len` 两处修复，**不含** A64 改动） | stage-0 编（11.5 MB） | **9** |
| 本轮 stage-2（stage-1 编自己） | qlmc 编（1.7 MB） | **0** |

结论：**瞬态与"编译器由 stage-0 编出来"这个构建形态相关**，与本次代码改动无关
（只含 `float`/`len` 的 stage-1 同样 9/48；别人的 master stage-0 产物 5/48）。
这也解释了为什么仓库的官方产物一直"没问题"—— `build/qlmc.exe` 是
**qlmc 编出来的**（1.7 MB），而 stage-0 编出来的 stage-1（11.5 MB）只作为
自举链的第一节。task-46 的 `docs/reports/AUTOVEC3-REPORT.md` §5.8 记录过同一现象
（并发最重时的瞬态，独占串行复跑即消失），本轮把触发面收窄到"构建形态"。

**处置**：不假绿、也不硬改判据。所有最终门禁数字都用 **qlmc 编出的
`3a5df793…`（stage-2，与官方产物同链路）**、并且在没有其它 agent 抢 wine 的
窗口里跑：`check_bad` 107/0、`qlmc_test` / `elf_diff` 见 §6.8。stage-0 编出的
`acdbab05…` 保留在报告里作对照，不冒充最终产物。

### 6.8 长套件原始结果（stage-2 编译器 `3a5df793…`，独占窗口）

```
[qlmc_test]  通过 732 项 失败 0 项                                   (EXIT=0)
[elf_diff]   通过 289 项 SKIP=4 KNOWN-RED=0 失败 0 项（293/293）      (EXIT=0)
[check_bad]  PASS：107 个负向用例全部按预期编不过（41 两侧同文 / 0 单侧分叉）
[bootstrap]  QLM_NO_CACHE=1 --strict：stage-1 554.2s → stage-2 == stage-3
```

说明：中途在**并发占满**的窗口里出现过 `打不开 Quelmara.toml` 的瞬态红
（每套件 1–4 条），按 §6.7 的四组对照定位为"stage-0 编出来的编译器在
并发 wine 下读配置文件偶发失败"，改用 qlmc 编的 stage-2 后独占窗口复跑
全部 0 红。**没有靠改判据把它们变绿**。

---

## 7. 未修 / 边界（不假绿）

1. **§7.64 仍未复现**，保持 🟡 / D_RETAIN（§4）。触发集合未知，不转 ✅。
2. **§7.74 其余 11 行**（聚合字段、`[]T`/`[N]T`/`chan[T]` 字段、接口分发、
   闭包、`?`、`option`、多载荷 enum、`arena`、`@derive`/`macro`/`const fn`/
   泛型 struct）**全部保持 ❌**，本轮只做了逐条探针与文档更正。
   `[N]T` 字段在 stage-0 侧仍是"假支持"，不单方面修 qlmc。
3. **A64 产物 rdata 仍有 ~2 KB x86 IAT/诊断字符串**（§2.2 残留）：
   与 x86 ELF 共用 `build_rdata`，剥离会改变 x86 产物字节，本轮不做。
4. **`float` 只做别名，不做 `f32`**：stage-0 的 `f32` 是 32 位浮点，qlmc 没有；
   若将来要支持，是新增类型而不是别名。
5. **`len(g())`（数组表达式带调用）仍拒绝**：与 stage-0 同口径；qlmc 内部
   构造数组并返回的写法不在本轮范围。

---

## 8. 复跑命令

```bash
cd /root/Quelmara/wt-defects2
cp /root/Quelmara/Quelmara/build/qlmc.exe build/qlmc.exe        # 基线编译器
# 需要本轮新编译器时（改过 qlmc.qma）：
QLM_NO_CACHE=1 python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma \
    --target win -o build/qlmc.exe                              # 冷编 ~9–10 min

python3 tools/dev/backlog_gen.py --check                         # PASS
python3 tools/dev/backlog_status.py                              # PASS
python3 tools/dev/check_docs.py                                  # PASS
python3 tools/dev/check_cases.py --strict --max-gap 108          # RATCHET PASS 104
python3 tools/dev/check_bad.py                                   # PASS
python3 tests/qlmc_test.py --qlmc build/qlmc.exe                 # CASES 差分
python3 tests/elf_diff.py                                        # ELF 差分（从 CASES 派生）
QLM_NO_CACHE=1 python3 tests/bootstrap_test.py --strict          # 冷编不动点
bash tools/dev/run_a64_gates.sh --qlmc build/qlmc.exe            # A64/三端/统一核心 8 级
python3 tests/a64_frame_slot_test.py --qlmc build/qlmc.exe       # 7.73.1 的判据
python3 tools/dev/diff_sweep.py --dir tests --only t23_float \
    --only t148_f64_xmm --only t16_arrays --only t36_arrparam \
    --only pit2_float_alias --only pit2_len_array --qlmc build/qlmc.exe
```

---

## 9. 提交

见 `git log --oneline`（`fix(qlmc): …` 与 `docs(ledger): …` 两笔）。

---

# 附录 A（v5.67 / DEFECTS-ROUND3）—— 本轮三条

## A.1 D3：`sp_run` 超时判据是死代码（门禁自身的缺陷）

- 症状：全量门禁里 `slice_f64_cmp（win）` 在负载 9+ 的窗口报「运行超时」，
  单跑 20/20 全绿；无法判断是夹具死循环还是机器太慢。
- 根因：`tests/sp_run.py::run` 超时路径**自己**捕获 `TimeoutExpired`、杀进程组、
  返回 `rc=124 + timed_out=True`，**从不外抛**；`qlmc_test.py` 里 3 处
  `except subprocess.TimeoutExpired` 因此是死代码；且 81 个 `sp_run.run` 赋值点里
  有 66 个根本不看 `timed_out` → 超时被当成「算错」，或被空 stdout 骗成假绿。
- 修法：`sp_run._finish()` 带 `timeout_s`；`qlmc_test.run_timed()` /
  `timed_out_msg()` 统一口径；新增常备自检 `tools/dev/check_sp_timeout.py`
  （静态扫描 `tests/*.py`，对「参与判定的赋值点」要求 `timed_out` 检查在比较**之前**，
  并把 `try: sp_run.run ... except TimeoutExpired` 判红）。
- 判据：超时**永远 FAIL**（不是 PASS/SKIP），且诊断点名预算秒数。
  自检自测：`check_sp_timeout.py` → PASS（21 个判定点全覆盖，死代码 0 处）；
  `tests/sp_run_selfcheck.py` → SELFTEST: PASS。

## A.2 D1：`INT64_MIN / -1` 三端分叉（x86 #DE 崩溃 / wine 弹调试器 / A64 静默回绕）

- 修法：lowering 层 `_divmod_ovf_guard`（与零除数守卫共用冷路径），字面量 `-1`
  单独用 `_node_const_minus_one` 兜底；三端统一 fail-fast。
- 夹具：**运行期生成**到 `build/robust_gen_divmod_overflow.qma`（与 `_write_snip`
  同一约定；先验正常路径不被误伤，再触发溢出）。**刻意不落 `tests/*.qma`**：
  `check_cases --strict` 会把"被引用但未差分"记成新缺口，而这条是 qlmc-only
  判据（stage-0 无溢出守卫），不该进 CASES 差分表，也不该抬冻结的 `--max-gap 108`。
  三端口径（PE / ELF / arm64）的判定块在 `tests/qlmc_test.py`；完整证据见
  [`DEFECTS-ROUND3.md`](DEFECTS-ROUND3.md) §1。

## A.3 D2：台账门禁在 master 上是红的

- `python3 tools/dev/backlog_gen.py --check` → FAIL（BACKLOG.md 与真实枚举不一致）。
- 修法：`backlog_gen.py --write` 重生成；复跑 `--check` PASS。
