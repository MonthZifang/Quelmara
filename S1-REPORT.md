# S1 轨道交付：`--serial` 单核编译开关（统一核心候选 0）

> 基线 `master f6b14c3`（v5.54.0）。本文数字全部由 **Lead 在 s1-dev 的改动上独立复跑**得出
> （`bootstrap/qlmc/qlmc.qma` 冷编 → `build/qlmc_s1v.exe`，md5 `0179d1f8…`）。
> **第 2 步（默认自动提升）未交付**，原因见 §4。

## 1. 修法（对应 `handoff/S1-BLOCKERS.md` 的 B-B）

| # | 改动 | 解决什么 |
|---|---|---|
| 1 | `_scan_cli_flags(a)`：`main` 在 `_read_text` **之前**扫命令行，把 `--serial` 写进 `SW_TARGET` bit 16、`--target` 写容器/架构轴 | B-B：原来 `_set_target` 在 parse **之后**才执行 → 解析期读恒为 0 |
| 2 | `_serial_mode()` = bit16；`_cur_arch()` 加 `& 255`；`_set_target/_set_arch` 保留别位段 | 不加掩码会把 bit16 读进架构轴（`--serial` 一开架构就变 34） |
| 3 | **parfor**：解析期合成 worker **之前**分叉（`if red < 0 \|\| _serial_mode()` 走既有的"无归约串行降级"分支） | 单核产物里**根本没有 worker 函数** |
| 4 | **spawn**：`_lower_spawn` 里 `if _serial_mode() { return _serial_spawn(...) }` —— 同步内联 + 兼容句柄 | parfor **和** spawn 两个并行入口都被覆盖 |
| 5 | `_serial_join_prefix`：`join` 里 `[0]==0 → mov rax,[rax]; ret`；真线程（`thread_start`）句柄非零仍走原生等待 | 不误伤真线程 |
| 6 | `--serial` 且 AST 无 `thread_start` 时**不生成** `_gen_spawn` / `_gen_spawn_elf_caller` | 连 `clone` 调用点代码都不存在（负向判据） |

## 2. 判据实测（Lead 独立复跑）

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
$ strace -e trace=clone,clone3 -o /tmp/x.tr ./<bin>
pf_def: stdout='1999999000000' clones=23     # 6521 B
pf_ser: stdout='1999999000000' clones=0      # 5666 B
sp_def: stdout='144'           clones=1      # 6072 B
sp_ser: stdout='144'           clones=0      # 5874 B

$ cmp <(./pf_def) <(./pf_ser) && echo SAME   → SAME
$ cmp <(./sp_def) <(./sp_ser) && echo SAME   → SAME
```

| 判据 | 结果 |
|---|---|
| a. `--serial` **零 clone**（parfor / spawn 各一） | ✅ 0 / 0 |
| b. stdout + rc 逐字节相同（C1） | ✅ `cmp` SAME |
| c. 默认产物**有** clone（负向判据：不是"程序太小没并行"） | ✅ 23 / 1 |
| d. `tests/single_core/` 行为不变 | ✅ 四个夹具 stdout 与基线逐字节相同 |
| e. `thread_start` **不被**误串行化 | ✅ 默认/`--serial` 都真起线程，stdout 相同 |
| f. **普通构建（不带 `--serial`）产物逐字节不变**（C5） | ✅ **16/16 SAME，差异 0** |

`--target win` 同样验证：`pf`/`sp` 的 def 与 ser 都跑对（`1999999000000` / `144`）。

> ⚠️ 已知既存限制（**不是本次引入**）：`tests/single_core/t15_chan_seq.qma` 在基线 qlmc 上就编不过
> （`qlmc: line 4: 期望表达式`）—— qlmc 侧没有 `chan`，见 `docs/09-unified-core.md` §1 表。

## 3. 冷编与不动点

```bash
$ WINEDEBUG=-all wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc_s1v.exe
[qlmc] ... -> build/qlmc_s1v.exe  (1417216 字节, 子集 S12)  编译 4013892 us  后端 3113015 us  -j4
$ md5sum build/qlmc_s1v.exe → 0179d1f808c9e8b9018021a09dd44631
```
**不动点：通过**（Lead 独立复跑）：

```bash
$ cp build/qlmc_s1v.exe /tmp/fp/q1.exe
$ wine /tmp/fp/q1.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/fp/q2.exe
[qlmc] ... -> /tmp/fp/q2.exe  (1417216 字节)  编译 3356331 us  后端 2230854 us  -j4
$ cmp /tmp/fp/q1.exe /tmp/fp/q2.exe && echo FIXPOINT OK
FIXPOINT OK (byte-identical)
```

## 4. 第 2 步（默认自动提升）：**未交付**

- s1-dev 已按"独立 AST 改写 pass（`_expand_all` 之后、lowering 之前，读 `p.nodes` 后立即 `set` 回）"
  的方向开始，**在写完之前耗尽上下文**，代码**已整体回退**，未进入本提交。
- 阻塞记录（供下一轮）：`handoff/S1-BLOCKERS.md` 的 **B-A**（lowering 手里是 `Node` **值快照**）与
  **B-C**（qlmc 自编时的三个静默错形状：同块 `get→set→get` 吞 `eprint` / `fns.push` 后再读 /
  `nodes.push` 与 `stmtline.push` 顺序）。第 2 步必须同时避开这三条。
- 因此 `tests/unified_core/` 的四个夹具在**默认构建下仍然不提升**
  （`strace` 零 clone）—— `tests/unified_core_test.py` 依赖 `--serial` 真生效 + 默认真提升，
  **在第 2 步落地前跑必然红**，本版**不注册进 CASES**。

## 5. 未做的事

1. 第 2 步自动提升（见 §4）。
2. ~~冷编不动点~~ —— 已通过（§3）。
3. `--target arm64` 下的"不提升"判据 —— A64 发射器仍是 toy 子集，`--serial` 与自动提升都触及不到；
   等 `wt-a64e`/`wt-a64b` 的块 3 落地后再测。
4. 全量 `tests/qlmc_test.py` / `tests/elf_diff.py` 未在本改动上重跑（S2 那边的 `wt-uc` 跑过 607 PASS，
   与本次改动无关的路径不受影响；合并时由 Lead 统一跑）。
