# docs/reports/QLMC-AGGZERO-REPORT.md —— qlmc 聚合字面量缺省字段未初始化的修复（07-gaps §7.6b）

> 目标锚：goal-418dd742「所有 bug / 漏洞 / 缺陷全部修复」；task-93。
> 修复对象：qlmc 的聚合字面量只写**给出的**字段（struct）/ 只写 tag（无载荷 enum），
> 帧槽不保证为零 → PE 上缺省字段读回栈垃圾、v3.78 起的聚合结构比较（`RT_MEMCMP`）
> 可能为 false。**不是 task-90 引入的**：task-90（stage-0 聚合判等收口）只是用 `==`
> 把它暴露出来（`docs/reports/STAGE0-AGGEQ-REPORT.md` §6）。
> 基线：合并后的 master（`38b2ce0f`，含 task-83 b66fix 与 task-91 CSE P1 修复）；
> 本轮在**合并后的源码树**上重建编译器并重跑全部证据。
> 纪律：不改 `VERSION`、不碰他人写域、每步 commit、不假绿。

## 0. 结论摘要

| 验收项 | 结果 | 关键证据 |
|---|---|---|
| 最小复现（PE，修前） | **复现** | `Q { a: 7 }` 两副本的 `b` 读到 `8064` / `639`，`q1 == q2` = `false`（§1.2） |
| 最小复现（ELF，修前） | 干净栈**不显形** | 读回 `0 0 0 0 true`（§1.2；这是缺陷长期没被发现的直接原因） |
| 修后最小复现（PE + ELF） | **通过** | `0 0 0 0 true`、`s42_aggeq ok`；`tests/aggeq_defaults.qma` 两侧逐字节相同（§3） |
| 失败方向安全 | **成立** | 字段给满的字面量**零额外 IR / 零额外 vreg**：`irdump` 修前修后逐字节相同（§2.3） |
| 自举不动点（合并后源码树） | **成立** | 冻结编译器 md5 `0cadf0b8…`（1,780,224 B）；`mm3 == mm4`；stage-0 冷编 `t2 == t3 == build/qlmc.exe`；ELF 链 `ee1 == ee2 == ee3`（§4） |
| 76 项 bench ELF 产物 | **76/76 逐字节相同**（vs master 编译器） | 无命中 → 性能门禁结论沿用，**不需要重测**（§5.1） |
| 三端产物 A/B（422 夹具，vs master 编译器） | PE 349 同 / ELF 333 同 / A64 247 同；**变化全部归因** | 8 个变化夹具 = 本缺陷的目标形态；wine/ELF/qemu 行为逐字节相同（§5.2） |
| A64 产物红线（vs v5.59 基线 `94e85119`） | **changed = 0** | THREE-END-GATE §4 口径的 23 个现存夹具：same 22 / both-rejected 1 / **changed 0**；master 编译器同一组亦为 changed 0（§5.3） |
| 全量门禁（合并后重跑） | **18 项通过 / 0 失败 / 0 跳过** | `gate_all`（qlmc_test 762 通过 / 0 失败、elf_diff 301 通过 / 4 跳过 / 0 失败、gfx 25/0/1、std_elf_lib 65/65）；静态门禁全 PASS（§6） |
| 特性套件 | **不退化** | `test_qlmc_tail` PASS；`auto_vec` 82 通过 / 0 失败 / 5 跳过；`auto_vec_dot` 14/0/1；`run_a64_gates` 8 项全过（§6.3） |

一句话：**修复只影响"部分字段 struct 字面量 / 无载荷 enum 构造"这两类哑形态；
除这 8 个目标形态夹具外，其余夹具的三端产物逐字节不变（PE 349 / ELF 333 /
A64 247 双侧可编，其余为两侧同拒），76 项基准零变化，自举与全部门禁成立。**

## 1. 缺陷与修前证据

### 1.1 事实（最小复现）

```quelmara
struct Q { a: int, b: int, c: int }
enum Shape { Dot, Circle(r: int) }

fn main() {
    // 先构造若干聚合把主函数的帧槽垫高（干净栈上缺陷不显形）
    ...
    let q1 = Q { a: 7 }
    let q2 = Q { a: 7 }
    print(q1.b)          // 期望 0
    print(q1.c)          // 期望 0
    print(q1 == q2)      // 期望 true
}
```

- 根因：`_lower_into_agg` 对 `E_STRUCTLIT` 只写 nx 链里**出现**的字段，对无载荷
  `E_ENUMCTOR` 只写 tag；帧槽由 `_st_units` **单调分配**、不保证为零。struct 槽是
  nf × 8 字节、enum 槽是 16 字节（tag + 载荷字）；v3.78 起的 `==` 走整块
  `RT_MEMCMP`，缺省字/载荷字参与比较 → 可能为 false。
- 干净栈（ELF 首次运行、独立小程序）碰巧为零，所以这个缺陷自 v3.78 起一直潜伏；
  task-90 把 `Q { a: 7 }` 写进 `s42_aggeq` 做差分时才在 PE（wine）上暴露。

### 1.2 修前实测（旧编译器 `3d4f1fba` / 1,777,664 B）

`tests/selfhost/s42_aggeq.qma`（task-90 交付的版本 + 本轮补回的 [8] 段；等价于
`docs/reports/STAGE0-AGGEQ-REPORT.md` §6 的 `s42dbg.qma`）：

```text
$ wine build/qlmc.exe build tests/selfhost/s42_aggeq.qma --target win -o old_s42.exe
$ wine old_s42.exe
8064          ← qp1.b（栈垃圾）
0             ← qp1.c（碰巧为 0）
639           ← qp2.b（另一个槽的栈垃圾）
0             ← qp2.c
false         ← qp1 == qp2（应为 true）
rc=1          stderr: assert failed: 缺省字段读回 0（§7.6b）
```

同一份源码 `--target elf` 修前：`0 0 0 0 true`、rc=0（干净栈）。新增的专用夹具
`tests/aggeq_defaults.qma` 修前 PE 同样失败：

```text
$ wine build/qlmc.exe build tests/aggeq_defaults.qma --target win -o old_ad.exe
$ wine old_ad.exe
rc=1   stderr: assert failed: Q{q1}.b 缺省字段必须为 0
```

### 1.3 影响面

1. **语义**：缺省字段读回非 0 —— 语言/C 复合字面量语义要求零填充；
2. **聚合判等**：v3.78 起 `struct`/`enum` 的 `==`/`!=` 按字段/变体结构比较，
   缺省字参与 memcmp → 两个"同形字面量"可能不相等；
3. **无载荷 enum**：两个 `Shape.Dot` 的载荷字不同 → `==` 可能为 false；
4. **平台偏好**：PE 上必现（栈深、启动期残值），ELF 上大概率被干净栈掩盖 ——
   属于"换机器/换链接形态就变"的静默错值类缺陷。

## 2. 修法（`bootstrap/qlmc/qlmc.qma::_lower_into_agg`）

### 2.1 `E_STRUCTLIT`：缺省字段零填充

先做一遍**编译期**扫描（不产生 IR）：对每个字段号 `0..nf-1` 检查它是否出现在
`nd.b` 的 `E_FINIT` 链里。只要存在缺失字段：

- 共享一个 `CONST 0` 临时值 `z` 与一个 `ADDRV` 基址 `az`（**不是每个字段各发一份**）；
- 对每个缺失字段号 `k` 发 `ADDRF az, k*8` + `STORE 0, af, z, 8`（8 字节零；struct
  字段都是 1 个字，嵌套聚合字段在上面已 `_die(2)` 拒绝，无需递归；窄字段的 8 字节
  零就是它的零值）。

字段全部给满的字面量：**零额外 IR、零额外 vreg、零额外帧槽**（`miss` 预扫描短路）。

### 2.2 `E_ENUMCTOR`：无载荷变体的载荷字清零

`nd.c < 0` 时在 tag 之后补 `CONST 0` + `ADDRF a0, 8` + `STORE`（enum 布局
`[base+0]` = tag、`[base+8]` = 载荷字，整槽 16 字节参与 memcmp）。带载荷路径本来
就写满 16 字节，**零额外 IR**。

### 2.3 IR 证据（`qlmc irdump <src> <fn>`）

字段给满的字面量（含带载荷 enum）：修前修后 `irdump` **逐字节相同**（diff 空）。
部分字段字面量（`Q { a: 1 }` + `Shape.Dot`）：

```text
修前: === fn main  ir=29  vregs=19  frame=72B ===
修后: === fn main  ir=38  vregs=25  frame=72B ===
```

+9 条 IR / +6 vreg = struct 的 2 个缺失字段（CONST+ADDRV+ADDRF+STORE ×2 → 优化层把
`ADDRV+ADDRF+STORE` 折成带位移的 `STORED`） + enum 载荷字（CONST+ADDRF+STORE）。
帧字节数不变（`frame=72B`）。

### 2.4 qlmc 源码自身的 4 处命中（诚实记录）

任务书预计"编译 qlmc.qma 时零命中"——**实测不是零**，是 **4 处**
（`struct P` 17 字段的 3 个缺省字段：`letty` / `f64fnname` / `f64fnmod`）：

| 位置（合并后 `bootstrap/qlmc/qlmc.qma`） | 函数 |
|---|---|
| L5588 | `_prescan_imports` |
| L5653 | `_prescan_consts` |
| L6011 | `parse` |
| L46474 | `_chk_all_bound_bodies` |

后果：**"旧编译器编新源"与"修后编译器编新源"的产物不同**（旧编译器不补这 3 个
零、修后的编译器补）——这是**预期**：旧编译器编出的编译器自身仍带未初始化字段，
必须用修后编译器再编一轮拿到干净产物。于是冻结编译器取**不动点后**的产物
（§4 的 `mm3`），不是第一轮产物。这 4 处字段在这几个 prescan/driver 上下文里本就
不读，旧编译器产物工作正常（qlmc 自举链在本轮修前一直成立），所以不是新回归。

## 3. 夹具

### 3.1 `tests/aggeq_defaults.qma`（新增，132 行）

- 先构造 40 个 3 字聚合把 main 的帧槽垫高（干净栈上缺陷不显形），再构造：
  部分字段 struct（首字段缺 / 中字段缺 / 4 字段只给末两个）、无载荷 enum
  （`Shape.Dot` / `Color.Red`）、带载荷 enum、整体拷贝后 `==`、`!=` 反例、match 读 tag；
- assert 缺省字段 `== 0`、同形字面量 `==`、不同字段/不同变体 `!=`；
- 注册进 `tests/qlmc_test.py` 的 `CASES`（2 元组 → `elf_diff` 自动也跑 ELF 形态）。
- 实测（修后，PE + ELF 两形态、stage-0 与 qlmc 两侧）：

```text
0 0 true 0 0 true true true true 11 0 aggeq_defaults ok
```

### 3.2 `tests/selfhost/s42_aggeq.qma`：[8] 形态补回差分判据

task-90 的版本把"部分字段字面量"从差分夹具里排除（避免已知 qlmc bug 长期染红门禁）。
本轮修掉后补回 [8] 段：`qp1/qp2 = Q { a: 7 }`，打印 `b/c` 与 `==`，assert 缺省字段
为 0。**这段在修前 PE 上正是 8064/639/false 的探针**（§1.2），修后与 stage-0 逐字节
相同。s42 文件头的"边界"段同步更新。

### 3.3 两夹具的修前/修后

| 夹具 | 目标 | 修前（旧编译器） | 修后（新编译器） | stage-0 对照 |
|---|---|---|---|---|
| `s42_aggeq` | PE | `8064 0 639 0 false`，rc=1 | `0 0 0 0 true`，rc=0 | 相同 |
| `s42_aggeq` | ELF | `0 0 0 0 true`，rc=0（干净栈） | 相同 | 相同 |
| `aggeq_defaults` | PE | rc=1（缺省字段非 0） | 全 PASS | 相同 |
| `aggeq_defaults` | ELF | rc=0（干净栈） | 全 PASS | 相同 |

## 4. 自举链（合并 master 后重建）

> 合并 master `60d5dc51`（task-83 b66fix + task-91 CSE P1 + winwine）后，源码树与
> 编译器的 md5 都变了；以下数字全部是**合并后树**上重测的。合并前分支内的
> 中间值（`53b87e04…`）只在 §4.5 作过程记录。

### 4.1 master 基线的冻结编译器（对照）

用「任一正确编译器 → 两轮收敛」得到 master 源码的冻结产物：

```text
M1 = n3(master 源码)          md5 2c4fc2af…  1,777,664 B（第一轮，非不动点）
M2 = M1(master 源码)          md5 90fd904b…  1,778,176 B
M3 = M2(master 源码)          md5 90fd904b…  1,778,176 B   == M2
```

`M2 == M3 == 主仓 build/qlmc.exe`（`90fd904b…`）——master 源码的不动点。

### 4.2 合并后源码树的冻结编译器

```text
mm  = M2(合并后源码)          md5 f4fa5c82…  1,780,224 B（第一轮：旧编译器不给源码自身
                                                4 处 P 字面量补零，mm 自身带残值）
mm3 = mm(合并后源码)          md5 0cadf0b8…  1,780,224 B
mm4 = mm3(合并后源码)         md5 0cadf0b8…  == mm3   ← 不动点
```

**`mm3 == mm4 == build/qlmc.exe`**（新冻结编译器：md5
`0cadf0b848520317cfe031dad69ae267`，sha256
`a826baa2…`，1,780,224 B）。第一轮 `mm != mm3` 是 §2.4 的预期现象
（"旧编译器编新源"与"修后编译器编新源"不同），第二轮起收敛。

### 4.3 stage-0 冷启动链（独立种子）

```text
$ python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o t1.exe
  [qlm] … 11,810,304 字节；重编 608,685 ms（冷编，缓存 miss）
$ wine t1.exe build bootstrap/qlmc/qlmc.qma --target win -o t2.exe
$ wine t2.exe build bootstrap/qlmc/qlmc.qma --target win -o t3.exe
```

| 产物 | 说明 | 大小 | md5 |
|---|---|---:|---|
| t1 | stage-0 冷编合并后源码（naive 种子） | 11,810,304 | `3a5f9178…` |
| **t2** | t1 编源码 | 1,780,224 | **`0cadf0b8…`** |
| t3 | t2 编源码 | 1,780,224 | `0cadf0b8…` == t2 |

**判据**：`t2 == t3 == build/qlmc.exe`（`0cadf0b8…`）。即：Python 引导层冷编 →
自举产物 → 再自举，与冻结编译器在同一个 md5 上会合。

### 4.4 ELF 链（额外旁证）

```text
ee1 = wine build/qlmc.exe build qlmc.qma --target elf   md5 4ad2b3fe…  1,811,579 B
ee2 = ./ee1 build qlmc.qma --target elf                  md5 4ad2b3fe…  == ee1
ee3 = ./ee2 build qlmc.qma --target elf                  md5 4ad2b3fe…  == ee2
```

### 4.5 过程记录（合并前分支，已被上面的合并态取代）

分支内（基于 `17e54cd2`，未含 b66fix/CSE）的中间链：旧冻结 `3d4f1fba` → n2
`390ba541`（旧编译器编新源）→ n3 `53b87e04` → n4 == n3；stage-0 冷编 s1 `f7bd58ef`
（11,809,792 B）→ s2 == n3。合并 master 后源码变化，故最终交付以 §4.1–4.4 为准。

### 4.6 帧槽预算

`python3 tools/dev/check_frame_slots.py --qlmc build/qlmc.exe` → **PASS**：
`_lower_builtin` 69 / `_emit_ir` 271 / `lex` 74 / `parse` 346 槽（上限 416），
清单共 1207 个函数；本轮新增代码所在 `_lower_into_agg` 为 128 槽
（`ir=1269 frame=1056B`），全函数清单最大为 `_lower_stmt` 358 槽。

## 5. 产物 A/B 与性能

### 5.1 76 项 bench ELF 产物（性能门禁沿用）

```text
$ python3 tools/dev/product_ab.py --base M2.exe --new build/qlmc.exe \
      --targets elf --glob 'bench/speed/quelmara/*.qma'
[elf] 逐字节相同 76 组、两侧同拒 0 组、差异 0 组
product_ab: PASS（x86 产物逐字节不变）
```

**76/76 相同**（对照组 = master 冻结编译器 `90fd904b…`）：bench 夹具里没有部分字段
字面量 / 无载荷 enum 构造 → 本修法不产生任何 bench 产物变化，v5.60 的性能门禁结论
（`docs/reports/PERF-V560-GATE.md` / `docs/reports/PERF-V560-RECFIX-VERIFY.md`，含 task-83 的 b66 修复）
**直接沿用，无需重测**。

### 5.2 三端产物 A/B（422 个夹具，对照组 = master 编译器）

`tests/*.qma` + `tests/selfhost/*.qma` + `examples/*.qma`

| 目标 | 逐字节相同 | 两侧同拒 | 差异 |
|---|---:|---:|---:|
| pe | 349 | 65 | 8 |
| elf | 333 | 81 | 8 |
| arm64 | 247 | 167 | 8 |

8 个变化夹具（三端同一批，与合并前完全一致）：

| 夹具 | 变化原因 | 行为（旧 vs 新，三端） |
|---|---|---|
| `tests/aggeq_defaults.qma` | **新增夹具**（目标形态） | 旧 PE 失败（缺省字段非 0）/ 新全过；ELF、A64 相同 |
| `tests/selfhost/s42_aggeq.qma` | [8] 部分字段段（目标形态） | 旧 PE 8064/639/false → 新 `0 0 0 0 true`；ELF、A64 相同 |
| `tests/t14.qma` | 无载荷 enum 构造 | stdout/rc 逐字节相同（三端） |
| `tests/t156_interp_enum.qma` | 无载荷 enum 构造 | 相同 |
| `tests/selfhost/s5_enum.qma` | 无载荷 enum 构造 | 相同 |
| `tests/selfhost/s62_optres.qma` | enum（无载荷变体） | 相同 |
| `tests/selfhost/s90_enum_ret.qma` | enum 返回（无载荷） | 相同 |
| `examples/traffic_light.qma` | 无载荷 enum 状态机 | 相同 |

即：**除这 8 个目标形态夹具外，414 个夹具中凡两侧可编者（PE 349 / ELF 333 /
A64 247）的三端产物逐字节不变，其余为两侧同拒**；8 个变化夹具里 6 个是
"无载荷 enum 载荷字清零"（行为逐字节相同，PE/ELF/qemu 三端实跑均验证），
2 个正是本缺陷的修复对象。

### 5.3 A64 产物红线（vs v5.59 基线 `94e85119`）

**红线口径**（`docs/reports/THREE-END-GATE.md` §4 的夹具体 + 方法）：现存的 23 个夹具
（原表的 `selfhost/s180_gfx_unicode.qma` 已不在仓库），vs v5.59 基线
`/var/tmp/calls2/qlmc_base.exe`（md5 `94e85119…`）：

```text
[arm64] 逐字节相同 22 组、两侧同拒 1 组（tests/copy_coalesce.qma）、差异 0 组
changed = 0 / 单侧失败 = 0        ← 红线 PASS
```

同一组夹具用 **master 冻结编译器**对照也是 `same 22 / both-rejected 1 / changed 0`，
即本修法没有改变红线夹具的 A64 产物。

扩展对照（诚实披露）：对 `tests/*.qma` 全量夹具做 A64 A/B（基线 v5.59），
`same=153 / both-rejected=127 / changed=3`——3 个 changed = 新增夹具
`aggeq_defaults` + `t14` + `t156_interp_enum`，全部是**本修法的目标形态**，
qemu-aarch64 实跑行为逐字节相同（§5.2）。红线夹具集不含这些形状，故红线仍
`changed=0`；除此之外 A64 产物零变化。

## 6. 全量门禁（合并后源码树重跑）

### 6.1 `tools/dev/gate_all.py`（18 项，编译器 md5 `0cadf0b8…`）

```text
$ python3 tools/dev/gate_all.py --compiler build/qlmc.exe --workdir <dir>
compiler: build/qlmc.exe (md5 0cadf0b848520317cfe031dad69ae267)
… 18 项逐项 PASS …
== 汇总：18 PASS / 0 FAIL / 0 SKIP ==
```

| # | 门禁 | 结果 |
|---|---|---|
| 1 | docs | PASS（775 个 Markdown 文件；无过期断言/索引完整/版本目录完整/数字单一来源/版本号同源） |
| 2 | cases（`--strict --max-gap 108`） | PASS：**103 个已知缺口 ≤ 108**（没有新增） |
| 3 | static_words | PASS |
| 4 | bad | PASS：**107 个负向用例全部两侧按预期拒绝**（其中 41 个两侧正文逐字相同） |
| 5 | **qlmc_test** | **762 通过 / 0 失败 / 0 跳过**（含 `aggeq_defaults` / `s42_aggeq` 差分行） |
| 6 | **bootstrap** | PASS：`q1 == q2`（md5 均 `0cadf0b8…`） |
| 7 | **elf_diff** | **301 通过 / 4 跳过 / 0 失败**（用例 305/305，0 已知红） |
| 8 | gfx_test（三端图形） | **25 通过 / 0 失败 / 1 跳过** |
| 9 | names | PASS |
| 10 | origin | PASS |
| 11 | ledger（`backlog_gen --check`） | PASS |
| 12 | ledger_status | PASS |
| 13 | stdlib_doc | PASS |
| 14 | builtin_arity | PASS |
| 15 | op_names | PASS |
| 16 | status_doc（`check_status_doc` 结构档） | PASS |
| 17 | std_import | PASS |
| 18 | std_elf_lib | PASS：必过 **65/65**、已声明缺口 13 ≤ 13（本轮无环境 FAIL） |

原始日志：`/root/Quelmara/aggzero-work/gate4/logs/`（`gate4.json` 为机器摘要；
HEAD `c27b3938`、工作树干净、`dirty=0`、编译器 md5 `0cadf0b8…`、总耗时 9m28.1s）。

> 环境项说明：过程中一次全量重跑（并发负载下）出现 `std_elf_lib` 的
> `std/aes.qma` 单模块编译 >60s 超时（`docs/reports/GATE-BASELINE.md` 记录过的已知环境项）；
> **单跑 `python3 tools/dev/check_std_elf_lib.py --strict --max-gap 13` → PASS
> （必过 65/65、已声明 13 ≤ 13）**；负载降下来后再次全量重跑即本表的 18 项全过。

### 6.2 其余显式门禁

| 门禁 | 结果 |
|---|---|
| `python3 tools/dev/check_docs.py` | PASS：无过期断言、索引完整、版本目录完整、数字单一来源、版本号同源 |
| `python3 tools/dev/check_cases.py --strict --max-gap 108` | RATCHET PASS：103 个已知缺口 ≤ 108 |
| `python3 tools/dev/check_bad.py` | PASS：107 负向用例全部两侧拒绝 |
| `python3 tools/dev/backlog_gen.py --check` | PASS（行号位移后已 `--write` 重生成 `docs/BACKLOG.md`） |
| `python3 tools/dev/gen_status_doc.py --check --run --tier fast` | PASS：3 个机器生成区块与 `status-results.json` 一致（真跑 fast 档） |
| `python3 tools/dev/check_status_doc.py` | PASS（gate_all #16） |
| `python3 tools/dev/check_frame_slots.py --qlmc build/qlmc.exe` | PASS（`_emit_ir` 271 / `parse` 346 / 上限 416；`_lower_into_agg` 128） |
| `python3 tools/dev/check_static_words.py` | PASS：std 66 个 + qlmc 19 个 SW_* 槽位无冲突 |

### 6.3 特性套件不退化

| 套件 | 结果 |
|---|---|
| `python3 tests/test_qlmc_tail.py` | PASS（全部 tail 回归检查；stage0 RET0 按既有口径 SKIP） |
| `python3 tests/auto_vec_test.py` | **82 通过 / 0 失败 / 5 跳过**（首次在 gate 负载下 `--no-bounds-check` 点积比值 0.82x 触发回归守卫；复跑 1.36–1.40x、全套绿。该夹具新旧编译器产物**逐字节相同**——见下注） |
| `python3 tests/auto_vec_dot_test.py` | **14 通过 / 0 失败 / 1 跳过** |
| `tools/dev/run_a64_gates.sh --qlmc build/qlmc.exe` | **8 项通过 / 0 失败 / 0 跳过**（a64_mem 41/0、a64_arch 22/0、a64_prologue 5/0、gfx 25/0/1、ucore_parity 10/0、a64_str2int 48/0、toml_serial 64/0、a64_f64 44/0） |

> 注：`auto_vec_test` 首次失败的 `点积（--no-bounds-check）` 性能守卫是**同一
> 二进制的自比值**（向量段 vs 标量段）；`tests/auto_vec_dot.qma` 用旧/新编译器
> 编出的 ELF 与 PE 产物 sha256 均**完全相同**（`445365be…` / `9e94f1d6…`），
> 所以失败只可能是并发负载下的测量噪声（实测复跑 5 次 1.36–1.40x，阈值 1.2x）。

## 7. 复跑命令

```bash
cd /root/Quelmara/wt-aggfix

# 1) 最小复现（修前/修后）
wine build/qlmc.exe build tests/selfhost/s42_aggeq.qma --target win -o /tmp/s42.exe
wine /tmp/s42.exe                       # 修后：0 0 0 0 true / s42_aggeq ok
wine build/qlmc.exe build tests/aggeq_defaults.qma --target elf -o /tmp/ad.elf
chmod +x /tmp/ad.elf && /tmp/ad.elf      # 修后：aggeq_defaults ok

# 2) 夹具差分
python3 tests/qlmc_test.py --qlmc build/qlmc.exe
python3 tests/elf_diff.py

# 3) 自举（合并后源码树）
python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o t1.exe
wine t1.exe build bootstrap/qlmc/qlmc.qma --target win -o t2.exe
wine t2.exe build bootstrap/qlmc/qlmc.qma --target win -o t3.exe
cmp t2.exe t3.exe && md5sum t2.exe t3.exe build/qlmc.exe

# 4) 产物 A/B / bench / A64 红线
python3 tools/dev/product_ab.py --base <master 冻结编译器> --new build/qlmc.exe \
        --targets elf --glob 'bench/speed/quelmara/*.qma'
python3 tools/dev/product_ab.py --base <master 冻结编译器> --new build/qlmc.exe \
        --targets pe,elf,arm64 --glob 'tests/*.qma' --glob 'tests/selfhost/*.qma' \
        --include 'examples/*.qma'
python3 tools/dev/product_ab.py --base /var/tmp/calls2/qlmc_base.exe --new build/qlmc.exe \
        --targets arm64 --glob 'tests/a64_*.qma' ...   # THREE-END-GATE §4 的 23 夹具清单

# 5) 全量门禁
python3 tools/dev/gate_all.py --compiler build/qlmc.exe --workdir <dir>
python3 tools/dev/check_docs.py
python3 tools/dev/check_cases.py --strict --max-gap 108
python3 tools/dev/check_bad.py
python3 tools/dev/backlog_gen.py --check
python3 tools/dev/gen_status_doc.py --check --run --tier fast
python3 tools/dev/check_frame_slots.py --qlmc build/qlmc.exe
python3 tests/test_qlmc_tail.py
python3 tests/auto_vec_test.py
python3 tools/dev/run_a64_gates.sh --qlmc build/qlmc.exe
```

## 8. 边界与未覆盖

1. **数组字面量的"声明长度 > 元素数"**（`let a: [4]int = [1, 2]`）是另一类
   未初始化问题：qlmc 允许该写法且不补零缺省元素，stage-0 把 `a` 当成 `[2]int`
   （`a[2]` 运行期越界 fail-fast）——两侧对"声明长度"的口径本身不一致，属
   **语言层待定**问题（不是本任务窄口径），本轮未动，建议另开任务先定语义。
2. `closure` / 接口值这类"伪聚合"仍按地址比较（不在 struct/enum 表里，沿用
   §7.6 的边界）；聚合的 `<` / `>` 仍无定义。
3. 缺省字段的"读回"只覆盖本仓夹具能构造的字段类型（int/bool/str/f64/窄整数、
   1 字字段）；嵌套聚合字段在 qlmc 侧本来就不支持（`_die(2)`）。
4. 自举链的"第一轮 != 不动点"是设计事实（§2.4/§4.2），不是回归；报告同时给出
   stage-0 冷启动链（t2 == build/qlmc.exe）作为"源码 ↔ 冻结编译器"的密闭证据。
5. 三端 A/B 的 A64 侧"行为相同"用 qemu-aarch64 实跑 8 个变化夹具验证；未做 A64
   原生硬件验证（本环境无 AArch64 主机，与既有 A64 门禁同边界）。
6. 性能只做了"产物同一性"判定：76 项 ELF 产物 76/76 相同，故不重测墙钟；
   若后续评审要求绝对数字，可直接沿用 `docs/reports/PERF-V560-GATE.md` 的口径复跑。
