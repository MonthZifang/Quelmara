# STAGE0-AGGEQ-REPORT —— stage-0 聚合判等收口（07-gaps §7.6 的 stage-0 侧）

- 任务：task-90（`helper-goal-418dd742-36`）；目标锚 `goal-418dd742`「所有 bug / 漏洞 / 缺陷全部修复」+
  统一核心两侧语义对等。
- 分支：`aggfix`，基于 master `1c7e9f2`；工作树 `/root/Quelmara/wt-aggfix`。
- 性质：**修复**（`tools/stage0/qlm_native.py`）+ 夹具升级 + 文档收口；**qlmc 一行未动**
  （`bootstrap/qlmc/qlmc.qma` 在本分支与 master 逐字节相同，md5 `5900a527…`）。
- 复核对象：v5.60 发布编译器 `build/qlmc.exe` md5 `3d4f1fbacf745ba3d775f6f5e5e741c8`（1,777,664 B）。
- 环境：Linux x86_64，24 逻辑核（Xeon D-1581），python 3.14.4，wine 10.0，qemu-aarch64 10.2.1。
  运行期间另有队友的 qlmc_test / 性能任务并发（loadavg 3–6），确定性判据（字节/rc/计数）不受影响，
  计时项单独标注。

## 0. 结论（先看这里）

| # | 项 | 修前 | 修后 |
|---|---|---|---|
| 1 | `s42_aggeq`（stage-0，PE/ELF） | 第一个聚合断言就失败（rc=1，stdout 空） | **`s42_aggeq ok` rc=0**，与 qlmc 逐字节相同 |
| 2 | `struct` 判等 `P{x:1} == P{x:1}`（stage-0） | `false`（比帧槽地址） | **`true`**（结构比较） |
| 3 | `enum` 带载荷判等 `Circle(5) == Circle(5)`（stage-0） | `false` | **`true`** |
| 4 | 定长数组判等 `[1,2,3] == [1,2,3]`（stage-0） | `false` | **`true`** |
| 5 | 切片判等 `a[0..2] == a[0..2]`（stage-0） | `false` | **`true`** |
| 6 | `diff_sweep` 四格（PE①/②、ELF③/④） | `DIFF`（设计上不能差分） | **4 格全 OK、0 分叉** |
| 7 | `s42_aggeq` 注册 | 不在 CASES（qlmc 单侧 assert） | **CASES 2 元组（真差分）**，`qlmc_test` **756 通过 / 0 失败** |
| 8 | 自举不动点 | s2==s3==`3d4f1fba` | **不变**：s2==s3==`3d4f1fba`==`build/qlmc.exe`（qlmc 未动） |
| 9 | 三端 A64（stage-0 arm64 vs qlmc arm64，qemu） | 判等分叉 | **相同**（`true/false/true`、`s42_aggeq ok`） |

**一句话**：`docs/07-gaps.md` §7.6 里"stage-0 侧未修"的最后一条语义分叉已收口——stage-0 的
`struct`/`enum`/定长数组/切片 `==`/`!=` 现在与 qlmc v3.78 起同口径（`__memcmp` 结构比较，
表达式与条件两条路径都接），`s42_aggeq` 从"qlmc 单侧断言"升级为真差分门禁用例；qlmc 与自举
不动点未受影响，全部静态/差分/A64/负向门禁通过。

## 1. 问题与修前证据

`docs/07-gaps.md` §7.6 记录：qlmc v3.78 起聚合 `==`/`!=` 走结构比较（`OP_ADDRV` + `RT_MEMCMP`，
`_lower_cond` 也接），而 **stage-0 侧一直未修**，比的是帧槽地址：

```quelmara
struct P { x: int }
let p1 = P { x: 1 }
let p2 = P { x: 1 }
print(p1 == p2)          # qlmc: true   stage-0(修前): false
enum Shape { Dot, Circle(r: int) }
print(Shape.Circle(r:5) == Shape.Circle(r:5))   # qlmc: true   stage-0(修前): false
print([1,2,3] == [1,2,3])                       # qlmc: true   stage-0(修前): false
```

实测（修前 stage-0，`tools/stage0/qlm_cli.py build <f> --target native` 后直接执行）：

```text
$ /tmp/h36/dot_s0.elf        # Shape.Dot==Dot / Dot==Circle(5) / Circle(5)==Circle(5)
false
false
false
$ /tmp/h36/arr_s0.elf        # [1,2,3]==[1,2,3] / ==[1,2,4]
false
false
$ /tmp/h36/slc2_s0.elf       # s1==s2 / s1!=s2 / s1==s3 / if s1==s2
false
true
false
$ /tmp/h36/dirty_s0.elf      # 脏栈后 Q{a:1}==Q{a:1} / q.b / Dot==Dot / Circle(5)==Circle(5)
false
0
false
false
```

同一批源码在 qlmc 上是 `true / false`（数组、切片、枚举）与 `true`（结构体），所以这是
**两侧语义分叉**，不是"未定义"。夹具 `tests/selfhost/s42_aggeq.qma` 当时只能写成"qlmc 单侧
assert"（注释原话："拿已知错误的实现当基准只会把缺陷固化成契约"）。

## 2. 修法（`tools/stage0/qlm_native.py`，+84 行）

### 2.1 结构比较 `_agg_eq`（与 qlmc 窄口径对齐）

只对 `==` / `!=` 生效；不匹配返回 `None` → 原地址比较路径（失败方向安全）：

| 形状 | 判据 | 比较字节数 |
|---|---|---|
| `struct` / `enum` | 两侧同一个声明名（qlmc 是 `_ty_is_agg && tl == tr`） | `agg_size(name) * 8` |
| 定长数组 | 两侧同长度，且元素类别（f64 / 窄整型）元数据一致 | `n * 8` |
| 切片 | 两侧都是切片（qlmc 的 `TY_SLICE` 是 16 字节） | `16` |

实现：`call __memcmp(a, b, size)` → `cmpset e/ne d, diff, 0` → `_mark_bool`。`__memcmp` 是
stage-0 已有运行库（`uses_memcmp` 由 `resolve()` 按 IR 实扫 `call __memcmp` 自动置位，v5.42 的
"按事实兜底"），**不新增运行库、不新增 opcode、不新增寄存器类型**。

**不改**的形状：`closure`/接口这类伪聚合（不在 `structs`/`enums` 表里，保持地址比较）；
聚合的 `<`/`>`（没有自然定义，qlmc 也保持原状）。

### 2.2 两条路径都接（历史教训）

- `arith`：表达式位置（`let eq = p1 == p2`、`print(p1 != p3)`、`assert(p1 == p2)` 的 eval）。
- `branch`：`if` / `while` / 逻辑组合的条件跳转。

str 与 f64 都踩过"只修 arith 不修 branch"的双路径坑（v1.19/v1.66/v5.42 的注释留档），
聚合这次一次接全。条件路径的做法是 `jnz <bool 结果>, l_true; jmp l_false`，与 qlmc
`_lower_cond` 的 `is_agg → _emit_bin → JNZ` 同构。

### 2.3 未初始化帧槽防护（本轮实测发现的前置缺陷）

stage-0 native 的聚合字面量只写**给出的**字段（C 后端复合字面量天然零填充），未给出的
字段 / 未用的枚举载荷字是上一帧的栈垃圾。整块 `memcmp` 会把垃圾比进去：

```text
Q { a: 1 } == Q { a: 1 }        # 若 b/c 槽是垃圾 → 随机 false
Shape.Dot == Shape.Dot          # 枚举 Cricle 有载荷 → Dot 的载荷字未写 → 随机 false
```

修法（本轮一起做）：

- `lower_struct_lit`：对**未给出**的字段按其字宽显式写 0（给出的字段零额外指令）；
- `lower_enum_lit`：对本变体不占用的载荷字写 0。

修后 dirty-stack 夹具与 qlmc 完全一致（`true / 0 / true / true / true`）。

## 3. 夹具升级：`s42_aggeq` → 真差分用例

`tests/selfhost/s42_aggeq.qma`（原 15 条 assert，qlmc 单侧）升级为：

- 保留 struct 自等/多字段/enum 有载荷/`!=`/if/while 全部原形态；
- 新增：**定长数组判等**（相同/末元素不同）、**切片判等**（同底同界/不同界）、
  **无载荷枚举重复构造**（`Shape.Dot == Shape.Dot`，专门锁"未用载荷字清零"）；
- 头部说明改写：不再说"不能差分"，明确两侧现在是同一口径、这是**真差分用例**。

`tests/qlmc_test.py` 的 CASES 增加 `("s42_aggeq", "tests/selfhost/s42_aggeq.qma")`（2 元组 =
stage-0 与 qlmc 各编一次、stdout+stderr+rc 逐字节比）。`check_cases` 的已知缺口从
**104 降到 103**（棘轮只降不升）。

> 边界：`Q { a: 7 }` 这种"部分字段字面量"**没有**放进差分夹具 —— 见 §6 新发现的 qlmc 侧
> 未初始化缺陷；那种形态只在本报告 §5 做 stage-0 侧证明。

## 4. 验证（全部真跑）

### 4.1 四格差分（`diff_sweep`，stage-0 ↔ qlmc）

```text
$ python3 tools/dev/diff_sweep.py --qlmc build/qlmc.exe tests/selfhost/s42_aggeq.qma
[1/1] tests/selfhost/s42_aggeq.qma        PE OK    ELF OK      1.3s
== 四格结果 ==
文件                          PE①  PE②  PE 判  ELF③  ELF④  ELF 判  横①↔③
tests/selfhost/s42_aggeq.qma  rc0  rc0  OK     rc0   rc0   OK      same
== 分叉详情 == （无分叉）
== 汇总 == 格状态：ok 4 ｜ 编译失败 0 ｜ 超时 0 ｜ 无法执行 0 ｜ 跳过 0
  PE 判据 OK 1 ｜ DIFF 0 ｜ SKIP 0      ELF 判据 OK 1 ｜ DIFF 0 ｜ SKIP 0
  退出码 0（全一致）
```

### 4.2 主差分门禁 `qlmc_test` 全量

```text
$ python3 tests/qlmc_test.py --qlmc /root/Quelmara/Quelmara/build/qlmc.exe
  [PASS] s42_aggeq: qlmc 产物是 PE32+ AMD64（11264 字节，3 节）
  [PASS] s42_aggeq: 与 stage-0 输出逐字节相同（13 字节, rc=0）
PASS=756 FAIL=0
```

（修前 754；新增 s42 的 PE 结构判据 + 差分判据两条。）

### 4.3 自举不动点（qlmc 未改，**不动点不变**）

用**改后的 stage-0** 冷编：

```text
python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o s1.exe
wine s1.exe build bootstrap/qlmc/qlmc.qma --target win -o s2.exe
wine s2.exe build bootstrap/qlmc/qlmc.qma --target win -o s3.exe
cmp s2 s3

s1  11,799,040 B  e0712dc668743dcf9f846fea0075c8c1   （stage-0 自身代码变了，s1 允许变）
s2   1,777,664 B  3d4f1fbacf745ba3d775f6f5e5e741c8
s3   1,777,664 B  3d4f1fbacf745ba3d775f6f5e5e741c8
build/qlmc.exe    3d4f1fbacf745ba3d775f6f5e5e741c8   ← s2==s3==仓库产物
```

s1 比基线（11,798,528 B，`cd277867…`）大 512 B、耗时 640,283 ms（基线报告 618 s，本轮共享机
负载更高）：这是 stage-0 清零指令带来的正常体积/时间变化，s2/s3 与 master 现成编译器逐字节相同
⇒ 产品编译器与不动点不受影响。

### 4.4 三端：A64 执行级（qemu-aarch64）

```text
# stage-0 arm64 后端与 x86-64 共享同一套 lowering（qlm_arm64.py import lower_and_optimize），
# 所以本轮改动自动覆盖 A64；qemu 实跑与 qlmc arm64 对照：
stage-0 arm64 dot.qma → true / false / true      qlmc arm64 → true / false / true
stage-0 arm64 s42     → s42_aggeq ok (rc=0)      qlmc arm64 → s42_aggeq ok (rc=0)
```

### 4.5 回归面

| 门禁 | 结果 |
|---|---|
| `tests/run_native_tests.sh`（stage-0 native/C 双后端） | **PASS=169 FAIL=0**（基线 169/0） |
| `check_bad.py` | **PASS：107 个负向用例两侧按预期编不过，0 个已知单侧分叉** |
| `check_cases.py --strict --max-gap 108` | **RATCHET PASS：103 个已知缺口 ≤ 108**（修前 104） |
| `check_docs.py` | PASS：770 个 Markdown（含本报告；无过期断言/索引完整/版本同源） |
| `backlog_gen.py --check` / `backlog_status.py` | PASS（BACKLOG 为生成器 `--write` 重生成） |
| `gen_status_doc.py --check --run --tier fast` / `check_status_doc.py` | PASS（3 个 GENERATED 区块真跑刷新） |
| `check_frame_slots.py` | PASS（`_lower_builtin` 69 / `_emit_ir` 271 / `lex` 74 / `parse` 346 槽） |
| `check_names` / `check_origin` / `check_builtin_arity` / `check_op_names` / `check_std_import` / `gen_stdlib_doc --check` / `check_static_words` | 全 PASS |
| 聚合判等旧行为 A/B（158 个夹具：118 个 `tests/selfhost/*.qma` + 40 个 `tests/*.qma` 顶层抽样） | same 143 / both-rejected 12 / both-timeout 1 / **DIFF 2**：`s42_aggeq`（预期：修前失败的夹具现在通过）+ `tests/log_streams.qma`（仅时间戳毫秒差，归一化后相同——测量脚本未归一化时间戳，非语义差异） |

`diff_sweep` 的"横向 stage-0 PE↔ELF" 对 s42 也是 `same`：清零/结构比较在 stage-0 两个
x86-64 产物形态（PE/ELF）上一致。

## 5. stage-0 侧"部分字段字面量"证明（不进差分夹具）

```text
# /tmp/h36/dirty.qma（先调两个函数把栈弄脏，再构造聚合）
struct Q { a: int, b: int, c: int }
enum Shape { Dot, Circle(r: int) }
...
let q1 = Q { a: 1 }; let q2 = Q { a: 1 }
print(q1 == q2); print(q1.b)
let s1 = Shape.Dot; let s2 = Shape.Dot
print(s1 == s2)

修前 stage-0:  false / 0 / false
修后 stage-0:  true  / 0 / true
qlmc:          true  / 0 / true     （qlmc 在干净栈上同样为零；见 §6）
```

## 6. 新发现：qlmc 侧聚合字面量未初始化字段（**未修**，已登记）

修后把 `Q { a: 7 }` 两副本写进 `s42` 做差分时，**qlmc PE 失败**；插桩打印证实是未初始化帧槽：

```text
$ wine build/qlmc.exe build s42dbg.qma --target win   # 在大函数里、前面已构造多个聚合
修后 stage-0:  qp1.b=0      qp2.b=0      qp1==qp2 true
qlmc PE:       qp1.b=8064   qp2.b=639    qp1==qp2 false
qlmc ELF:      qp1.b=0      qp2.b=0      qp1==qp2 true   （干净栈，碰巧为零）
```

根因：qlmc 的 `_lower_into_agg` 对 `E_STRUCTLIT` 只写**给出的字段**、对无载荷
`E_ENUMCTOR` 只写 tag；帧槽是 `_st_units` 单调分配的栈内存，不保证为零。影响：缺省字段读回
栈垃圾（`Q { a: 7 }.b` 非 0）；结构比较（v3.78 起）因此可能为假。**这是 qlmc 的产品缺陷，
不是本轮 stage-0 修复引入的**（修前 qlmc 就已经这样，只是没被 `==` 暴露）。

本轮**不改 qlmc**：

1. 改动会变自举不动点与全量性能门禁（v5.60 已发布，需整轮 re-gate），超出本任务范围；
2. 当时另一任务（task-83）正在改 `bootstrap/qlmc/qlmc.qma`，写域冲突。

修复方向（已写进 `07-gaps.md` §7.6，另开任务跟踪）：`_lower_into_agg` 对缺省字段 / 无载荷
enum 的载荷字发 `OP_STORE 0`；qlmc 源码自身不用 enum、且结构体字面量都写满，预计对
`qlmc.qma` 的编译零额外 IR。已把该形态从 `s42` 差分夹具中移除（避免 qlmc 侧已知 bug 把新门禁
长期染红），只在本报告 §5 做 stage-0 侧证明。

## 7. 文档同步

| 文件 | 改动 |
|---|---|
| `docs/02-language.md` | §4.5.1：`Eq` 不含聚合的理由改为"约束表契约"（不再说"== 是地址比较"）；陷阱 12 改为"结构比较（按字段/变体）"，注明 qlmc v3.78 / stage-0 2026-12-15 |
| `docs/07-gaps.md` | §7.6 标题/正文更新（stage-0 侧收口 + 验证 + 边界）；新增 §6 的 qlmc 未初始化字段发现；§1 宏/反射行的"原生 `==` 仍是地址比较"更正 |
| `docs/BACKLOG.md` | `backlog_gen.py --write` 重生成（CASES 注册数 + 行号位移，纯生成器输出） |
| `docs/06-status.md` + `docs/status-results.json` | `gen_status_doc.py --run --tier fast` 真跑刷新（Python stage-0 40,352 → 40,436 行）；三个 GENERATED 区块以外的文字 0 字节变化（占位符归一化后 diff 为空） |
| `tests/run_win_tests.py` | `case_qlmc_aggeq` 的 docstring 更新（stage-0 已同口径；夹具已是差分用例） |

## 8. 边界与未覆盖

1. **qlmc 未改**：本轮只收 stage-0；§6 的 qlmc 未初始化字段缺陷仍开（另开任务）。
2. `closure` / 接口值这类伪聚合仍按地址比较（不在 `structs`/`enums` 表里；qlmc 侧是否结构比较
   未在语言层定义，本轮不扩口径）。
3. 聚合的 `<` / `>` 仍无定义（两侧都保持地址比较）。
4. stage-0 的 **C99 交叉验证后端**（`tools/stage0/qlm.py`）本就只覆盖子集，聚合 `==` 生成 C
   复合字面量比较会编不过（实测）；它不在产品链路/差分门禁里，本轮未动（与修前一致）。
5. 计时只有 bootstrap 一项（640,283 ms）；共享机负载 3–6，只作量级参考，不是性能结论。
6. 本报告未重跑 `tests/elf_diff.py`/`tests/gfx_test.py` 等 qlmc 侧套件——qlmc 与产物均未变
   （s2/s3/md5 全同），它们的结论不受本轮影响。

## 9. 复跑命令

```bash
cd /root/Quelmara/wt-aggfix

# 1) 四格差分
python3 tools/dev/diff_sweep.py --qlmc /root/Quelmara/Quelmara/build/qlmc.exe \
        tests/selfhost/s42_aggeq.qma

# 2) 主差分门禁（含 s42 两条）
python3 tests/qlmc_test.py --qlmc /root/Quelmara/Quelmara/build/qlmc.exe

# 3) 自举不动点（改后 stage-0 冷编）
python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o /tmp/s1.exe
WINEDEBUG=-all wine /tmp/s1.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/s2.exe
WINEDEBUG=-all wine /tmp/s2.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/s3.exe
cmp /tmp/s2.exe /tmp/s3.exe && md5sum /tmp/s2.exe /tmp/s3.exe

# 4) 静态门禁
python3 tools/dev/check_docs.py
python3 tools/dev/check_cases.py --strict --max-gap 108
python3 tools/dev/check_bad.py
python3 tools/dev/backlog_gen.py --check
python3 tools/dev/gen_status_doc.py --check --run --tier fast
python3 tests/run_native_tests.sh

# 5) A64（stage-0 arm64 与 qlmc arm64 各编一次，qemu 跑）
python3 tools/stage0/qlm_arm64.py build tests/selfhost/s42_aggeq.qma -o /tmp/s42_a64_s0
wine build/qlmc.exe build tests/selfhost/s42_aggeq.qma --target arm64 -o /tmp/s42_a64_q
qemu-aarch64 /tmp/s42_a64_s0; qemu-aarch64 /tmp/s42_a64_q
```
