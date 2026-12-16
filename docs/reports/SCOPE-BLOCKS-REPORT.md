# SCOPE-BLOCKS-REPORT —— qlmc 块作用域缺失（P0 静默错值 / M12 根修）

- 任务：`task-103`（helper-goal-418dd742-46）；目标锚 `goal-418dd742`「所有 bug / 漏洞 / 缺陷全部修复」。
- 分支：`scope`（基于 master `83b17e21`；worktree `/root/Quelmara/wt-scope`）。
- 修复后编译器（官方冷编链）：s1 = `93f46002…`，**s2 = s3 = `99f0fde1ebd3a3780db0ce0f99ae75c3`**
  （1,783,808 B）→ **不动点 s2 == s3 成立**。
- 性质：修 lowering / stage-0 解析器作用域；不动 VERSION；每步 commit。

## 0. 结论（先看这里）

| 项 | 结果 |
|---|---|
| 缺陷 | `let` 绑定的作用域按规范应止于块尾、循环变量属循环语句；qlmc 的 `vmap` 只压不弹 → 块内遮蔽后**静默错值**、循环变量泄漏、接受非法程序；`let x = x+1` 初值读到未赋值的自己 |
| 影响 | 所有 v5.60 及更早的 qlmc 产物（PE/ELF/A64 共用 lowering）；v5.6–v5.60 的 stage-0 `_ImmutCheck` 为对齐 qlmc 也照抄了错误语义 |
| 修法 | qlmc：`_scope_pop` 接入 `_lower_block` / `_lower_for_range`（3 条路径）/ `S_FOREACH`（2 条路径）/ v4.119 内联体；`S_LET` 改成"先降初值、后登记名字"（`_new_var_pre` + `_var_bind`）。stage-0：`_ImmutCheck` 改块栈 `decl_scopes` + 循环变量独立作用域 |
| 夹具 | 新增 `tests/scope_blocks.qma`（21 段 assert + print，进 `CASES`）、`tests/bad/scope_leak_{if,while,forvar}.qma`；`let_rebind_shadow.qma` 换成反例（行号 16） |
| 行为判据 | `qlmc_test` **768 / 0 FAIL**；`elf_diff` **304 PASS / 0 FAIL**；`check_bad` **110/110**；`check_cases` 103 缺口无新增；`check_docs`/`check_frame_slots`/`backlog_gen --check` PASS；冷编 s2==s3 |
| 产物红线 | 76 项 bench **75/76 逐字节相同**（唯一变化 `b13_collatz`：同 stdout/同 checksum，min-of-13 中位 **127.95→125.85 ms，更快**）；425 夹具 ELF A/B：同 321 / 变 22 / 两侧同拒 81 / 单侧 1（本夹具，旧编译器误拒）；A64：同 232 / 变 13 / 两侧同拒 179 / 单侧 1。变化的 22 个 **4 格差分 23/23 全一致、0 分叉** |

**一句话**：这是 M12「循环变量作用域」的根修 —— 真正缺的是**整个 lowering 的块作用域**；
修完后规范里的作用域语义在 qlmc 与 stage-0 两侧一致，且 `let x = x + 1` 这一独立初值顺序
缺陷一并收口。代价是通用内联的"同名碰撞"判据变准（旧判据被泄漏名字误导而误拒），
产物变化 22/425 已逐条用四格差分证明**只有内联接受度变化、没有行为变化**。

## 1. 症状与最小复现（修前 / 修后）

修复后编译器 = s2（`99f0fde1`）；修前 = master `build/qlmc.exe`（`f678bbb4`）。
所有探针用同一份 `stage-0 native` 作参考（正确值）。

| 探针 | stage-0 | qlmc 修前（ELF） | qlmc 修后（ELF） |
|---|---|---|---|
| `let x=1; if true { let x=2 print(x) }; print(x)` | `2 1` | **`2 2`** | `2 1` |
| `let x=10; while n<2 { let x=20 print(x) }; print(x)` | `20 20 10` | **`20 20 20`** | `20 20 10` |
| `let k=100; for i in 0..2 { let k=i+1; s+=k }; print(k)` | `100 3` | **`2 3`** | `100 3` |
| `let x=1; if true { let x=2 } else { let x=3 }; print(x)` | `1` | **`0`** | `1` |
| `let mut i=99; for i in 0..3 {}; print(i)` | `99` | **`3`** | `99` |
| `for i in 0..3 { for i in 0..2 {} print(i) }` | `0 1 2` | **`2 2 2`** | `0 1 2` |
| `if true { let x=7 }; print(x)` | 编译错误 `未定义变量 x` | **rc=0，打印 7** | 编译错误 `未定义变量 x` |
| `while n<1 { let y=5 print(y) n++ }; print(y)` | 编译错误 `未定义变量 y` | **rc=0，打印 5** | 编译错误 `未定义变量 y` |
| `let x=1; let x=x+1; print(x)` | `2` | **`1`** | `2` |

四个后端一致性（同一探针 `let mut i=99; for i in 0..3 {}; print(i)`）：

| 编译器 / 后端 | 输出 |
|---|---|
| stage-0 native | `99` |
| qlmc 修前 ELF / PE | `3` / `3` |
| qlmc 修后 ELF / PE / arm64（qemu） | `99` / `99` / `99` |

## 2. IR 证据

### 2.1 `let x = x + 1`：修前 RHS 读到自己

`fn main(){ let x = 1  let x = x + 1  print(x) }` 的 irdump（修前 / 修后各 8 条 IR）：

```text
修前: 1 CONST dst=1(r3) imm=1        ; 外层 x = 1
      3 BINI  dst=3(r12) a=3 b=3 imm=1   ; ← RHS 的 x 解析成**刚分配的 dst=3**（自加未初始化值）
      4 PRINT dst=0 a=3
修后: 1 CONST dst=1(r3) imm=1
      3 CONST dst=3(r12) imm=2       ; ← RHS 看到外层 x=1，1+1 折成 2
      4 PRINT dst=0 a=3
```

根因：`S_LET` 先 `_new_var(fc, nd.a, ty)`（此时就往 `vmap` 压名字）再
`_lower_into(初值)`。修法：`_new_var_pre` 只分配、`_var_bind` 在初值降完后再登记。

### 2.2 循环变量泄漏：修前块后的 `print(i)` 读循环 iv

`fn main(){ let mut i = 99  for i in 0..3 {}  print(i) }`：

```text
修前: 1 CONST dst=1(r3) imm=99       ; 外层 i
      ...
      6 CONST dst=6(r13) imm=0       ; 循环变量 iv（绑定名 i）
      ...
      16 PRINT dst=0 a=6             ; ← 块后 print(i) 命中**泄漏的循环变量**
修后: 16 PRINT dst=0 a=1             ; ← 命中外层 i（99）
```

同一泄漏对**所有块**成立（`if` / `while` / `for` / `match` 分支体）；
`_lower_block` 从不 pop `vmap`，只有 v5.59 的内联 v1 自己截断过（`_inline_v1_do` 的
`vbase`）。`_new_var` 的注释"（与 vval 平行）"也说明它是栈形结构，只是没人收尾。

### 2.3 stage-0 的镜像错误语义

`tools/stage0/qlm.py` 的 `_ImmutCheck` 在 v5.6 明确写了"作用域必须照抄 qlmc，
而不是按直觉的块作用域写"，并据此把 `tests/bad/let_rebind_shadow.qma` 钉成：

```qma
let mut x = 1
if true { let x = 5 }
x = 7          // 旧口径：内层不可变 x 覆盖外层 mut → 拒绝（两边都拒绝）
```

块作用域下这条是**合法程序**（外层 `let mut` 可写，内层 `let` 只在块内可见，块后
打印 `5 7`）。因此本任务把该夹具改成**反例**（外层 `let x`、块内 `let mut x`、块后
`x = 7` → 两侧仍拒绝且同文），合法方向收进 `tests/scope_blocks.qma` 的
`sec_rebind_after_shadow`（断言 + 打印 `5 7`）。

## 3. 根因（三处）

1. **lowering 无块作用域**：`_new_var` 只 `vmap.push(nid); vval.push(v)`；`_lower_block`
   收尾只跑 `_emit_defers`。于是块内 `let` 覆盖外层同名变量直到函数结束。
2. **`let` 的初值顺序**：`S_LET` 先登记名字再降初值 → `let x = x + 1` 自引用。
   （与块作用域无关的独立缺陷，任何位置都成立。）
3. **stage-0 镜像**：v5.6 的 `_ImmutCheck` 为了"两侧同口径"照抄了函数级绑定语义，
   并把它固化进负向夹具 —— 修 qlmc 必须同时改 stage-0，否则反向分叉。

## 4. 修法

### 4.1 qlmc（`bootstrap/qlmc/qlmc.qma`）

- 新增 `_scope_pop(fc, base)`：`while len(vmap) > base { vmap.pop(); vval.pop() }`。
- `_lower_block`：进入记 `vbase`；**在 `_emit_defers(fc, base, ep)` 之后**截回
  （顺序反了会打破 defer：defer 体在块退出点执行，必须仍能解析块内变量）。
- `_lower_for_range`：三条路径（`_unroll_try_varhi` / `_unroll_try` / 普通循环）出口
  都截回 → 循环变量与 -2（上界）变量不泄漏。
- `S_FOREACH`：map / vec 两条路径出口都截回（-2 句柄、-3 下标、循环变量）。
- `S_LET`：`_new_var_pre(fc, ty)`（分配 vreg/槽，不登记名字）+ `_var_bind(fc, nid, v)`
  （初值降级完再登记）；`vmut` 置位顺序不变。
- v4.119 通用内联体：内联前记 `vbase`，内联完 `_scope_pop`（被内联函数的顶层 `let`
  不再残留在调用方 `vmap` 里）。v5.59 内联 v1 原本就有 vbase 截断，无需改。
- **不改**：`bind` 栈（match 模式绑定）、`_avx_try`（不创建名字绑定）、`S_PARFOR`
  （worker 是独立函数，父函数不创建循环变量）。

### 4.2 stage-0（`tools/stage0/qlm.py`）

- `_ImmutCheck.func_decls` → `decl_scopes`（块作用域栈，内层优先；`push_block`/
  `pop_block` 与 defer 队列同栈深）。
- `_parse_loop_block`：循环变量压独立 `push_block`/`pop_block`，循环结束后不可见。
- 类文档与 `parse_block` 注释同步改写（v5.61 更新；旧的"照抄 qlmc 函数级"说明保留
  为历史账并指向本条）。

### 4.3 夹具

- `tests/scope_blocks.qma`（新增，21 段）：if/else 遮蔽、while 体内遮蔽、for 体内遮蔽、
  for 变量不覆盖外层、嵌套同名循环、循环体局部逐轮独立、0 次循环、defer 块内变量、
  defer + break、match 臂内遮蔽、形参块内遮蔽、结构体块内变量、循环后 re-let、
  多层遮蔽链、块内 mut 不覆盖外层 let、`let x = x+1`（同名初值）、foreach 遮蔽、
  while 条件变量、for 体内 `let i = i+10`、循环变量可写。
- `tests/bad/scope_leak_if.qma` / `scope_leak_while.qma` / `scope_leak_forvar.qma`：
  块内绑定/循环变量在块外引用 → 两侧都拒绝。
- `tests/bad/let_rebind_shadow.qma`：换成反例（行号 16）；`tests/qlmc_test.py` 的
  `NEGATIVE_BOTH_SIDES` 条目同步改行号与注释。

## 5. 门禁与不动点（真实输出）

官方冷编链（`stage-0 → s1 → s2 → s3`，全部 EXIT=0）：

```text
s1 = 93f46002b7627ad6209498b259c24ca3   (stage-0 产出，11.8 MB 级)
s2 = 99f0fde1ebd3a3780db0ce0f99ae75c3   (s1 编 qlmc.qma)
s3 = 99f0fde1ebd3a3780db0ce0f99ae75c3   (s2 编 qlmc.qma)
cmp s2 s3 → 相等 ⇒ FIXEDPOINT OK
```

| 门禁 | 结果 |
|---|---|
| `tests/qlmc_test.py` | **768 通过 / 0 失败**（≈18 min，含负数/诊断/结构断言） |
| `tests/elf_diff.py` | **304 通过 / 4 跳过 / 0 失败 / 0 KNOWN-RED（用例 308/308）** |
| `tools/dev/check_bad.py` | **110/110 两侧都拒绝**（新增 3 条；41 条同文） |
| `tools/dev/check_cases.py --strict --max-gap 108` | 缺口 **103 ≤ 108**（无新增） |
| `tools/dev/check_docs.py` | PASS（782 个 Markdown） |
| `tools/dev/check_frame_slots.py` | PASS（`parse` 余 70 格等，新增函数均在上限内） |
| `tools/dev/backlog_gen.py --check` | PASS（已按新行号重生成 `docs/BACKLOG.md`：CASES 190→191） |
| `tools/dev/gate_all.py --compiler build/qlmc.exe --workdir /tmp/scope/gate_s2` | 见 §6（24 项） |

## 6. 产物与性能红线

### 6.1 76 项 bench ELF 产物（同参数 `--target elf --heap-mb 512 --loop-align 16
--hoist-per-head 1 --hoist-dcnt 5 --no-bounds-check`）

- **75/76 逐字节相同**。
- 唯一变化 `b13_collatz`（6189 → 6297 B）：`let c = clen(i)` 的初值顺序修正后，
  v4.119 通用内联的"调用方同名碰撞"检查不再误命中 `clen` 的局部 `c` → 多了一次
  **合法**内联。同 stdout（`4420230631`）；min-of-13 交替 A/B（taskset 单核）：
  中位 **127.95 → 125.85 ms（−1.6%）**、最小 124.98 → 123.67 ms。

### 6.2 425 夹具产物 A/B（旧编译器 `f678bbb4` vs 修后 s2）

| 目标 | 同 | 变 | 两侧同拒 | 单侧（旧只/新只） | 超时 |
|---|---:|---:|---:|---:|---:|
| ELF | 321 | 22 | 81 | 0 / **1**（`tests/scope_blocks.qma`） | 0 |
| arm64 | 232 | 13 | 179 | 0 / **1**（同上） | 0 |

- 22 个 ELF 变化夹具：`b66_regression`、`call_codegen2`、`copy_coalesce`、
  `s_inline_gen`、`s_nonneg_sound`、`scalar_opt_b62like`、`t130_router_dispatch`、
  `t143_parshard`、`t176_slot0_share`、`t177_ws_sse`、`t178_phi_copy`、`t41_mem_lib`、
  `t42_crypto`、`t47_gzip`、`t62_pool_log`、`t63_inflate`、`t64_math`、
  `selfhost/s27_modind`、`selfhost/s3_manyfns`、`selfhost/s48_csub`、
  `selfhost/s93_opt_copy_use`、`examples/collatz`。
- 逐条归因：全部是**通用内联判据变准**（旧 `_inline_gen_walk` 用"调用方当前可见的
  名字"判断碰撞，而块作用域修好后，先前块里已泄漏的名字不再可见 → 同一个调用点
  从"误拒"变"接受"）。例：`copy_coalesce` 某函数 lower IR 123 → 337（多组内联），
  `t64_math`/`t63_inflate` 等 ±几十字节是同一函数内多次内联的累计。
- **行为验证**：这 22 个 + `scope_blocks` 共 23 个夹具跑 `diff_sweep` 四格
  （stage-0/qlmc × PE/ELF）：**23/23 全一致、0 分叉**（输出逐字节 + rc）。
- 单侧变化 `tests/scope_blocks.qma`：旧编译器在 `line 192: 不可变绑定 x 不能重新
  赋值` 处误拒（§1 的 `sec_rebind_after_shadow`），新编译器两侧都接受 —— 正是本
  修复要的语义。

### 6.3 A64

- A64 产物变化 13 个（ELF 变化的子集：A64 的 lowering 共用，只有含内联变化的函数
  才变）；其余逐字节相同。
- 三端实测：`let mut i=99; for i in 0..3 {}; print(i)` 在 ELF / PE / qemu-aarch64
  三端均 `99`（修前两 x86 端为 `3`）。
- `run_a64_gates.sh`（9 级，含 `a64_exec` 420 夹具执行级扫描）见 §7（独立跑）。

## 7. 门禁全量（`gate_all`，s2）

命令：`python3 tools/dev/gate_all.py --compiler build/qlmc.exe --workdir /tmp/scope/gate_s2`
（原始输出 `/tmp/scope/gate_s2.log` 与 `gate.json`、逐项日志 `/tmp/scope/gate_s2/logs/`）。
**23 PASS / 1 FAIL / 0 SKIP，总 9m10.8s**：

| 层 | 项 | 结果 |
|---|---|---|
| main | docs / cases / static_words / bad | PASS（1.85 / 6.80 / 1.02 / 6.52 s） |
| main | qlmc_test | **768 通过 / 0 失败**（3m56.3 s） |
| main | bootstrap | PASS：q1 == q2 == `99f0fde1`（10.81 s，两次自编都 1783808 B） |
| main | elf_diff | **304 通过 / 4 跳过 / 0 失败**（2m59.2 s） |
| main | gfx_test | PASS（31.70 s，三端矩阵含 win/elf/arm64） |
| aux | names / origin / ledger_status / stdlib_doc / builtin_arity / op_names / status_doc / std_import / std_elf_lib | PASS |
| aux | ledger | **FAIL（见下）** |
| feat | irdump / bench_gate / qlmc_tail / autovec_dot / autovec / ucore | PASS（6/6） |

- **ledger 的唯一失败是时序问题，不是代码问题**：gate 启动时 `docs/07-gaps.md` 的
  §7.79 已追加，而 `docs/BACKLOG.md` 还是追加前重生成的那版；`backlog_gen --check`
  报不一致。**重生成后** `python3 tools/dev/backlog_gen.py --write && --check` PASS
  （07-gaps 78 节 → 保留 8 / 删除 70），`backlog_status.py` PASS（声明总数 309 /
  A=78 B=97 C=109 D=8 E=16 P0=1），`check_docs.py` PASS（783 个 Markdown）。
  本次提交包含重生成后的 `docs/BACKLOG.md`。
- 已知历史红 `elf_diff s32_thread`（夹具竞态）在本次运行中**没有出现**（task-99 的
  夹具去竞态补丁已在本 worktree 之外合入 master；本 worktree 基线是 `83b17e21`，
  其 `tests/t197_qlmc_thread.qma` 尚未修，但本次 `elf_diff` 未复现该竞态 —— 结果
  为 304/0/4 skip，按"没复现就不算红"记录，不代替 task-99 的结论）。

## 7.1 A64 九级门禁（`run_a64_gates.sh`，s2）

命令：`bash tools/dev/run_a64_gates.sh --qlmc build/qlmc.exe --workdir /tmp/scope/a64_gates`
→ **9 PASS / 0 FAIL / 0 SKIP，总 152.20 s**：

| 级 | 项 | 结果 | 耗时 |
|---|---|---|---|
| 1 | a64_mem（A64 运行库接线，qemu 对拍） | 41 通过 / 0 失败 | 48.00 s |
| 2 | a64_arch（A64 指令/arch 轴） | 22 / 0 | 1.79 s |
| 3 | a64_prologue（序言/尾声，objdump + GNU as） | 5 / 0 | 0.47 s |
| 4 | gfx（三端图形矩阵） | 25 通过 / 0 失败 / 1 跳过 | 32.61 s |
| 5 | ucore_parity（统一核心两侧对拍） | 10 / 0 | 8.67 s |
| 6 | a64_str2int（块 5 字符串转整数） | 48 / 0 | 1.65 s |
| 7 | toml_serial（G5 单核） | 64 / 0 | 2.24 s |
| 8 | a64_f64（块 7 f64） | 44 / 0 | 1.57 s |
| 9 | a64_exec（执行级两格差分，425 夹具） | **243 同 / 0 DIFF / 0 TIMEOUT / 0 EXEC_ERR**；A64_REJECT 98、两侧同拒 81、SKIP_TIMEOUT 1、ENV_DIFF 2（既有环境类，不计红） | 55.06 s |

- gfx 的 1 个 SKIP 是既有环境边界（win「无显示设备负向」本机 wine 复现不出）。
- a64_exec 的 `ENV_DIFF=2` 是扫描器既有的"环境相关差异"分类（路径/时序类），
  `DIFF`/`TIMEOUT`/`EXEC_ERR` 三项红判据全 0。

## 8. 未覆盖边界

1. `let x = <含 match / 闭包 / 聚合字面量的初值>` 的**同名遮蔽**没有逐形状探针：
   这些初值在解析期走独立结构；`_new_var_pre` 的登记时机对它们同样成立，但本轮只
   用 `let x = x+1` / 形参遮蔽 / 循环变量遮蔽钉住。失败方向安全（登记晚 = RHS 看到
   外层，符合规范）。
2. `match` 模式绑定的 `_bind_push/_bind_pop` 机制本任务不动；块作用域与 bind 栈的
   交互只用 `sec_match_shadow` 一条覆盖（臂内 `let` 遮蔽 + 臂外恢复）。
3. M12 的其它两半（函数级 `@serial`、`Quelmara.toml`）不在本条范围。
4. 22 个产物变化夹具的**运行期性能**没有逐项做 A/B（行为已由四格差分与
   `qlmc_test` 覆盖；性能只在 76 项 bench 上做门禁，其中唯一变化的 b13 已 A/B）。
5. `check_status_doc --run-fast` 报既有 WARN（结果采集于 `c18f8336`，HEAD 已前进；
   与本次改动无关）。

## 9. 复跑命令

```bash
# 冷编不动点（约 11 min + 13 s）
python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o /tmp/s1.exe
wine /tmp/s1.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/s2.exe
wine /tmp/s2.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/s3.exe
cmp /tmp/s2.exe /tmp/s3.exe            # 不动点

# 行为
python3 tests/qlmc_test.py             # 768/0
python3 tests/elf_diff.py              # 304 PASS / 0 FAIL
python3 tools/dev/check_bad.py         # 110/110
python3 tools/dev/check_cases.py --strict --max-gap 108
python3 tools/dev/diff_sweep.py --dir tests --qlmc build/qlmc.exe   # 可选全扫

# 产物/性能
QLMC=<旧编译器> python3 bench/speed/run.py --langs quelmara --reps 1 --output-dir /tmp/ab/old
QLMC=build/qlmc.exe python3 bench/speed/run.py --langs quelmara --reps 1 --output-dir /tmp/ab/new
# 逐项 cmp /tmp/ab/{old,new}/qlm_*
```
