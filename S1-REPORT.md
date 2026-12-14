# S1 轨道交付：`--serial` 单核编译开关（统一核心候选 0）

> 基线 `master f6b14c3`（v5.54.0）。本文数字基于 **当前提交里的 `bootstrap/qlmc/qlmc.qma`**
> 冷编出的产物（md5 `0179d1f808c9e8b9018021a09dd44631`，1417216 B）实测。
> 该源码已通过**冷编 + 不动点**双重确认，本文所有判据都在这个产物上复跑过（s1-dev 与 Lead 各一遍，
> 结论一致）。**第 2 步（默认自动提升）未交付**，原因见 §4。

## 1. 修法（对应 `handoff/S1-BLOCKERS.md` 的 B-B）

| # | 改动 | 解决什么 |
|---|---|---|
| 1 | `_scan_cli_flags(a)`：`main` 在 `_read_text` **之前**扫命令行，把 `--serial` 写进 `SW_TARGET` bit 16、`--target` 写容器/架构轴 | B-B：原来 `_set_target` 在 parse **之后**才执行 → 解析期读恒为 0 |
| 2 | `_serial_mode()` = bit16；`_cur_arch()` 加 `& 255`；`_set_target/_set_arch` 保留别位段 | 不加掩码会把 bit16 读进架构轴（`--serial` 一开架构就变 34） |
| 3 | **parfor**：解析期合成 worker **之前**分叉（`if red < 0 \|\| _serial_mode()` 走既有的"无归约串行降级"分支） | 单核产物里**根本没有 worker 函数** |
| 4 | **spawn**：`_lower_spawn` 里 `if _serial_mode() { return _serial_spawn(...) }` —— 同步内联 + 兼容句柄 | parfor **和** spawn 两个并行入口都被覆盖 |
| 5 | `_serial_join_prefix`：`join` 里 `[0]==0 → mov rax,[rax]; ret`；真线程（`thread_start`）句柄非零仍走原生等待 | 不误伤真线程 |
| 6 | `--serial` 且 AST 无 `thread_start` 时**不生成** `_gen_spawn` / `_gen_spawn_elf_caller` | 连 `clone` 调用点代码都不存在（负向判据） |

## 2. 判据实测

测试源码：
```quelmara
// pf.qma
fn main() { let mut a = 0
    parfor i in 0..2000000 { a += i }
    print(a) }
// sp.qma
fn sq(n: int) -> int { return n * n }
fn main() { let h = spawn sq(12)
    print(join(h)) }
```

```bash
$ WINEDEBUG=-all wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/q1.exe
[qlmc] -> /tmp/q1.exe  (1417216 字节, 子集 S12)  编译 4001326 us  后端 3041215 us  -j4
$ md5sum /tmp/q1.exe → 0179d1f808c9e8b9018021a09dd44631

$ strace -f -e trace=clone,clone3 -o t.tr ./<bin>
pf_def: rc=0 stdout='1999999000000' clones=26    # 6521 B
pf_ser: rc=0 stdout='1999999000000' clones=0     # 5666 B
sp_def: rc=0 stdout='144'           clones=1     # 6072 B
sp_ser: rc=0 stdout='144'           clones=0     # 5874 B

$ cmp pf_def.out pf_ser.out && echo SAME   → SAME
$ cmp sp_def.out sp_ser.out && echo SAME   → SAME
```

> clone 数在默认侧是 **26**（pf）/ **1**（sp）；早前一次测量得 23，差值来自 `cores()` 实际看到的
> 可用核数，与 `--serial` 判据无关（`--serial` 侧始终是 0，这才是要钉的数）。

| 判据 | 结果 |
|---|---|
| a. `--serial` **零 clone**（parfor / spawn 各一） | ✅ 0 / 0 |
| b. stdout + rc 逐字节相同（C1） | ✅ `cmp` SAME |
| c. 默认产物**有** clone（负向判据：不是"程序太小没并行"） | ✅ 26 / 1 |
| d. `tests/single_core/` 行为不变 | ✅ **3 个能编的夹具**（`parallel_sum` / `parfor_sum` / `t13_spawn`）默认产物与基线 stdout 逐字节相同，且各自 `--serial` 版与默认版也逐字节相同（0 clone）；第 4 个 `t15_chan_seq` 基线本就编不过，见下 |
| e. `thread_start` **不被**误串行化 | ✅ `--serial` 下仍 6 clone，stdout 与默认相同（`a1=111…thread-arg-ok`） |
| f. **普通构建（不带 `--serial`）产物逐字节不变**（C5） | ✅ **42/42 SAME，差异 0**（见 §6） |

`--target win` 同样验证：`pf`/`sp` 的 def 与 ser 都跑对（`1999999000000` / `144`）。
`--usage` 已列出 `[--serial]`（本次实测确认输出里有这一段）。

> ⚠️ 已知既存限制（**不是本次引入**）：`tests/single_core/t15_chan_seq.qma` 在基线 qlmc 上就编不过
> （`qlmc: line 4: 期望表达式`）—— qlmc 侧没有 `chan`，见 `docs/09-unified-core.md` §1 表。

## 3. 冷编与不动点

```bash
$ WINEDEBUG=-all wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/s1b/q1.exe
[qlmc] -> /tmp/s1b/q1.exe  (1417216 字节, 子集 S12)  编译 4001326 us  后端 3041215 us  -j4
$ md5sum /tmp/s1b/q1.exe → 0179d1f808c9e8b9018021a09dd44631
```
**不动点：通过**：

```bash
$ wine /tmp/s1b/q1.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/s1b/q2.exe
[qlmc] -> /tmp/s1b/q2.exe  (1417216 字节)  编译 3185931 us  后端 2109428 us  -j4
$ cmp /tmp/s1b/q1.exe /tmp/s1b/q2.exe && echo FIXPOINT OK
FIXPOINT OK
$ md5sum /tmp/s1b/q1.exe /tmp/s1b/q2.exe
0179d1f808c9e8b9018021a09dd44631  /tmp/s1b/q1.exe
0179d1f808c9e8b9018021a09dd44631  /tmp/s1b/q2.exe
```

> ⚠️ **产物命名提醒**：`build/qlmc_s1.exe`（md5 `7c99e4ac…`）是 s1-dev 在本版源码上
> **最后一次 `--usage` 文案改动之前**的产物，**已过期**，不要拿它当本提交的对照物。
> 本提交对应的正确产物是 md5 **`0179d1f8…`**（冷编 + 不动点都对齐）。

## 4. 第 2 步（默认自动提升）：**未交付**

- s1-dev 已按"独立 AST 改写 pass（`_expand_all` 之后、lowering 之前，读 `p.nodes` 后立即 `set` 回）"
  的方向开始，**在写完之前耗尽上下文**，代码**已整体回退**，未进入本提交。
- 阻塞记录（供下一轮）：`handoff/S1-BLOCKERS.md` 的 **B-A**（lowering 手里是 `Node` **值快照**）与
  **B-C**（qlmc 自编时的三个静默错形状：同块 `get→set→get` 吞 `eprint` / `fns.push` 后再读 /
  `nodes.push` 与 `stmtline.push` 顺序）。第 2 步必须同时避开这三条。
- 因此 `tests/unified_core/` 的四个夹具在**默认构建下仍然不提升**
  （`strace` 零 clone）—— `tests/unified_core_test.py` 依赖 `--serial` 真生效 + 默认真提升，
  **在第 2 步落地前跑必然红**，本版**不注册进 CASES**。

## 6. x86 产物零差异（C5）：42/42 逐字节相同

同一批夹具分别用**基线** `build/qlmc.exe`（`3847c17a…`）与**本次源码的冷编产物**（`0179d1f8…`）
在 `--target win` 与 `--target elf` 下各编一次，逐字节 `cmp`：

```
{'same': 42, 'different': 0, 'skip': 0}
```

覆盖 21 个夹具 × 2 目标：`t1 t2 t3 t5 t6 t7 t8 t27_str t31_logic t32_bits t34_vec t35_iter
t37_vecagg t48_aes t49_width s_thread_arg t197_qlmc_thread single_core/{parallel_sum,parfor_sum,
t13_spawn} examples/parfor_sum`。

结论：**不带 `--serial` 的所有既有产物与基线逐字节相同** —— 开关的实现没有泄漏到默认路径
（`_scan_cli_flags` 在无 `--serial` 时写入的是 0 位，`_gen_*` gating 恒真，降级分支恒假）。

## 7. 未做的事

1. 第 2 步自动提升（见 §4）。
2. ~~冷编不动点~~ —— 已通过（§3）。
3. `--target arm64` 下的"不提升"判据 —— A64 发射器仍是 toy 子集，`--serial` 与自动提升都触及不到；
   等 `wt-a64e`/`wt-a64b` 的块 3 落地后再测。
4. 全量 `tests/qlmc_test.py` **未跑完**：启动后 10 分钟仍在运行，为腾出机器给收尾而终止
   （不是失败，是**未完成**）。合并时由 Lead 统一跑。
5. `tests/unified_core_test.py` 与 `tests/unified_core/` 夹具未注册进 CASES —— 它们依赖"默认真提升"，
   第 2 步落地前必然红。下次做第 2 步时与 pass 一起提交。
6. `--serial` 只接在 `qlmc` 的 CLI 上；`Quelmara.toml` 的 `[core] multicore = false` **仍未**被 qlmc 读取
   （`docs/09-unified-core.md` §1.3 的 G5 只解决了一半：有了开关，还没有配置解析器）。
