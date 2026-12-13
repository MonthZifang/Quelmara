# v4.291 — P0 根因修复：RT_ALLOC 自旋锁把 `mov r8, 1` 编成了 `mov rax, 1`

- 日期：2026-12-13
- 版本：v4.291
- 任务：收掉 v4.289 登记的 P0 ——「stage-2/3 在 `-j>1` 下会崩**且会静默产出错产物**」。
- 影响面：`bootstrap/qlmc/qlmc.qma`（`_gen_alloc` 的锁获取）、
  `.github/workflows/ci.yml`（P0 门禁恢复阻断）、`docs/06-status.md` §0
  （改"已修 + 历史"）、本 CHANGELOG。

## 一、根因（一行编码 bug，爆炸半径是全产物）

`_gen_alloc` 生成运行库 `__alloc` 的自旋锁时，手写了：

```
_b(code, 0x4C)   // 注释写的是 mov r8, 1
_b(code, 0xC7); _b(code, 0xC0); _w32(1)
```

实际编码出来的是 **`mov rax, 1`**：

* `C7 /0` 的 **ModRM.reg 是 opcode 扩展**（必须为 0），**REX.R 不会扩展它**；
* r8 是 `r/m` 目标，需要 **REX.B**（`0x49`），不是 REX.R（`0x4C`）。

于是 **`r8` 从未被初始化**，而拿锁的序列是：

```
mov rax, 1              ; ← 本以为在写 r8
xchg [lock], r8         ; 把「调用方残留的 r8」写进锁，r8 = 旧锁值
test r8, r8
jnz .lock
```

残留 `r8` 恰好为 0 时 → **锁被写成 0 = 等于没锁** → 两个 worker 同时进入
bump 分配器临界区 → **两次分配拿到同一块内存** → 编译器自己的 `Ir`/`vec`
数据被另一个线程写脏（实测症状：IR 操作数里出现堆指针、`值 N 未分配位置`、
`vec index out of bounds`、worker 线程"消失"）。

## 二、为什么"只有 stage-2/3 崩、stage-1 0/100"

| 二进制 | 自己的 `__alloc` 由谁发射 | 并行编译安全？ |
|---|---|---|
| stage-1 | **stage-0**（Python 后端，独立的正确锁） | ✅ 0/100 坏 |
| stage-2/3 | **qlmc 自己**（`_gen_alloc`，坏的锁） | ❌ ~21% 坏 |

也就是说：**qlmc 编译出来的每一个程序都带着这个坏锁** —— 只是 stage-2/3
恰好是"多线程 + 大量分配"的极端负载，才把它暴露成 P0。用户程序里的
多线程 + 分配场景（server / parfor / spawn 里建 vec）同样在风险面内，
CI 的顺序夹具不适合触发它。

这也解释了 v4.289 排除清单里"堆分配器压力测试 0 失败"为何误判：
压测程序里 `__alloc` 的调用点固定，调用方残留的 `r8` 在那些点是稳定的
非零值 —— 坏锁在那条路径上"恰好"还能互斥；编译器不同调用路径下 `r8`
会取到 0，才暴露。

## 三、定位链（每一步的排除证据）

1. **worker → 主线程的数据交接**（v4.289 的 hdr 线索）：确认 `hdr` 每函数槽
   在没完成时会读到全 0 → 产物里整段函数缺失（文件大小差 512 倍数）。
2. **自检/额外分配**：无 flag 的 stage-2 同样复现 → 归属修正（v4.289 已做）。
3. **join 是否等到了所有 worker**（lead 假设）：给每个 worker 加完成标志 +
   `WSTART/WEND` 落 stderr → 失败轮次里 **有 worker 打了 WSTART 却没 WEND**，
   但 `WaitForSingleObject` 确实在等（`joinms` 数百 ms–数秒）→ **线程不是
   没等，而是"中途消失了"**。
4. **栈溢出**：把 CreateThread 的栈参数改成 16 MB（两阶段自举构建测试）→
   失败率不变 → **排除栈**。
5. **spawn 参数块/句柄**：对 block 前 10 字做 spawn 时快照、join 后逐字对比
   `blkdiff=-1`，句柄记录/OS 句柄/`hs` 索引全一致 → **排除句柄与参数传递**。
6. **堆大小/布局**：`--heap-mb 64/512/1024` 失败率不变 → 排除 OOM。
7. **反汇编产物**：把 qlmc 编出的 `.text` 抽出来 `objdump`，在分配器入口处
   直接看到 `rex.WR mov rax,0x1` 后跟 `xchg ... , r8` → **锁的 r8 从未初始化**。

## 四、修法

```quelmara
_mov_imm(code, R8, 1)      // mov r8, 1（用统一助手，别再手写 REX）
```

并在原处写清编码陷阱（`C7 /0` 的 reg 是 opcode 扩展、需要 REX.B）。

**同类手写编码审计**：全仓 `// mov r8..r15, imm` 手写点逐一核对——
`49 B8/B9 imm64`（`mov r8/r9, imm64`）✓、`49 C7 C3/C1`（`mov r11/r9, imm32`）✓，
**只有这一处用错 REX**。教训与 v4.279（"同一判据多处出现必须抽成函数"）
同族：**手写机器码也必须走统一助手，不能靠人肉记 REX 位**。

## 五、验证（P0 判据 + 全量回归）

| 判据 | 结果 |
|---|---|
| **P0 门禁**（stage-2/3 `-j4` 编 `sse_demo` × 60，产物必须 == `-j1`） | **60/60 PASS**（修前 v4.289 实测同负载 ~21% 坏：7 崩 + 14 静默错产物 / 100） |
| 修复后 100 次采样 | **0 崩 / 0 静默错产物**（修前 79 对 / 7 崩 / 14 错） |
| **P0 门禁**（修后 stage-2：`bootstrap` 产出） | **-j4 × 60 = 60/60 PASS**；追加 **100/100 PASS**；`-j2` 30/30、`-j8` 30/30 全部 PASS（修前同门禁 ~21% 坏） |
| 冷编（stage-0 → qlmc，`QLM_NO_CACHE=1`） | **RC=0，296.8 s，MAXRSS 535160 KB**；md5 `8b886a598f2fd63f64dd9401a57bd34c` |
| `bootstrap_test.py --strict` | **PASS（RC=0）**：stage-1 295.2 s；**stage-2 10.5 s / 1058816 字节**；**[2] 90/90 组产物逐字节一致**（1 组平台跳过）；[2.5] 错误路径干净退 2；**[3] 不动点 stage-2 == stage-3 PASS**（8.8 s） |
| `qlmc_test.py --qlmc build/impl/qlmc.exe` | **PASS=260 FAIL=0** |
| `std/**/*.qma -lib` | **70/70**（`std/park_linux` 按 `PLATFORM_SPECIFIC` 不计分母） |
| `tests/selfhost/s*.qma` 全编 | **91 个文件，90 编过**；仅 `s50_syscall` 平台性拒绝（基线行为） |
| **修前/修后对照（同一门禁）** | 修前 v4.289 实测：100 次 -j4 = **79 对 / 7 崩 / 14 静默错产物**；修后 100 次 = **0 崩 / 0 错产物** |
| 产物字节变化 | 唯一语义差异是分配器锁获取 `mov r8d,1`（新，6 字节）替换 `mov rax,1`（旧，7 字节）→ 代码长度 −1 导致后续偏移整体平移，故**不能按字节逐位比较旧/新产品**；等价性由 **[2] 90/90 + qlmc_test 260 + std/selfhost 全量**证明 |
| 文本门禁 | `check_names` / `check_origin` PASS；`check_cases --strict` PASS（91/91）；`check_docs` 仅红"版本号同源"（VERSION 4.290.0 vs 新目录 v4.291，按口径未动 VERSION） |

## 六、遗留（本版发现、未修）

* **qlmc 产物 PE 头的 `SizeOfStackReserve` 是 1 MB，stage-0 产物是 16 MB**
  （`tools/stage0/qlm_pe.py` 显式写 16 MB 的原因正是"编译器自己递推超过
  Windows 默认 1 MB"）。qlmc 的 `build_pe` 写 `0x100000`。实测把 stage-2 头
  改成 16 MB 不改变本 P0 的失败率（栈不是本次根因），但这是一个**独立的
  产物头分叉**，建议另开一版统一（顺带补 `tests/test_stage0_pe_stack.py`
  的 qlmc 侧对拍）。
* P0 修复前 v4.289 的"所有 stage-2/3 产物断言必须 `-j1`"纪律**现在可以解除**
  （06-status §0 已改成"已修 + 历史"），但**并行编译门禁保持常跑**。

## 文件

- `bootstrap/qlmc/qlmc.qma`（`_gen_alloc` 锁获取改用 `_mov_imm(code, R8, 1)` + 编码陷阱注释）
- `.github/workflows/ci.yml`（P0 门禁从"非阻断 + 主 job 跳过"恢复为**阻断**）
- `docs/06-status.md`（§0 改成"已修 + 历史"）
