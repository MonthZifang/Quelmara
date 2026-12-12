# v4.282 — qlmc PE 的 `now_ns()` 每次调用泄漏 16 字节堆

- 日期：2026-12-12
- 版本：v4.282
- 任务：修 v4.281 examples 审计挖出的 `sse_demo` 真分叉 —— 根因是
  **qlmc PE `now_ns()` 在无 free 的 bump allocator 上做 per-call 分配**。
- 影响面：`bootstrap/qlmc/qlmc.qma`（`_bi_now_ns_pe`）、新增
  `tests/selfhost/s91_now_ns_heap.qma`、`tests/qlmc_test.py`（`CASES` 末尾追加）、
  `tests/run_win_tests.py`（新增 `case_now_ns_heap`）。

## 现象

`examples/sse_demo.qma` 的 pusher 线程用 `now_ns()` 自旋做 10×300 ms 节拍：

| | 默认堆 | `--heap-mb 1024` |
|---|---|---|
| stage-0 | 常驻（服务端，rc=124 超时） | 同左 |
| **qlmc（修前）** | **~3 s 后静默退出（rc=1）** | **常驻，与 stage-0 一致** |
| qlmc（修后） | **常驻，与 stage-0 一致** | 同左 |

最小复现（**单线程、无 spawn、无网络**）：

```quelmara
fn main() {
    let t0 = now_ns()
    while now_ns() - t0 < 5000000000 { }   // 5 s 自旋
    print("main end")                       // qlmc 修前：走不到这里，崩 rc=5
}
```

qlmc PE 崩：`page fault on read access to 0xFFFFFFFFFFFFFFFF`；主线程改用
`sleep_ms(5000)` 就正常 —— 只有"高频调用 `now_ns()`"才触发。

## 根因：不是"缺 free"，是「每次调用都分配」× 无 free 的 bump allocator

`_bi_now_ns_pe()`（`qlmc.qma:20186`）每次调用都：

```quelmara
let sz = CONST 16
ARG sz
let buf = CALLRT RT_ALLOC      // ← 每次调用向堆要 16 字节（QPC 计数 + QPF 频率两段）
```

而运行库分配器是 **bump allocator：只前进、无 free**（`mem_free` 是空操作，
见 §7.20）。于是：

```
每调用 now_ns() → 永久吃掉 16 字节堆
默认 HEAP_SIZE = 0x10000000 = 256 MB → 256MB / 16B = 16,777,216 次调用后耗尽
耗尽后：page fault read 0xFFFF…FFFF（不是干净的退 3 —— 见"遗留"一节）
```

**阈值证据**（qlmc PE，`acc += now_ns()` 计数循环）：

| 调用次数 | 默认 256 MB 堆 | `--heap-mb 512` | `--heap-mb 1024` |
|---|---|---|---|
| 15,000,000 | OK（3.4 s） | — | — |
| 17,000,000 | **崩（page fault）** | **OK** | — |
| 30,000,000 | — | — | **OK（6.2 s）** |

`sse_demo --heap-mb 1024` 重编后 qlmc 与 stage-0 行为完全一致 → 根因锁定。

**stage-0 为什么没这条**：`__now_ns` 一直是**帧槽**方案（QPC/QPF 结果落在
当前函数的帧槽里），**每次调用零分配**。

**这是 §7.50 的 PE 兄弟项，从未登记**：§7.50 只修了 **ELF** 侧
（v3.97/v4.224：`RT_CGT` 破坏 RSI/RDI、`RT_NOWN` 化），PE 侧的
"per-call 分配"潜伏到今天才被 examples 审计撞出来。
**教训：修一条分叉时，要问"另一个后端 / 另一条路径有没有同样的东西"** ——
否则兄弟项会一直躲着，直到某个不相干的 E2E 把它撞出来。

## 修法：QPC/QPF 的 8 字节结果槽改用帧槽（1 个槽，顺序复用）

```quelmara
let s = _st_units(fc, 1)                 // 编译期为该调用点借 1 个 8 字节帧槽
let a1 = ADDRV s ; ARG a1 ; QPC(r1)      // 计数写进槽
let a2 = ADDRV s ; c = LOAD [a2]         // 读出计数
let a3 = ADDRV s ; ARG a3 ; QPF(r2)      // 频率复用同一槽（计数已在 c 里）
let a4 = ADDRV s ; f = LOAD [a4]         // 读出频率
… 原数学不变 …
```

- **运行时每次调用零分配**；帧槽在编译期按**调用点**预留、运行时每次调用复用。
- **多线程安全**：帧是每次函数调用各自的（每线程自己的栈），不同线程并发调
  `now_ns()` 不共享缓冲 —— 与 stage-0 同口径。
- 每个 `now_ns()` 调用点 +1 个帧槽（不是每次调用 +1），可忽略。
- **没有改分配器**：改分配器是全局性改动（影响所有分配路径的性能与正确性），
  风险面比这条 bug 大一个数量级；而且 stage-0 已经是帧槽方案 ——
  **选分配器方案反而制造新分叉**。

## 排查：还有没有别的高频内建是 per-call 分配？

全仓 `RT_ALLOC` 生产点共 9 处（`qlmc.qma`）：

| 位置 | 属主 | 性质 |
|---|---|---|
| `_bi_now_ns_pe` | **now_ns** | **纯临时缓冲 → 本版改帧槽** |
| `_bi_interp_str` | 插值字符串 | 分配的是**返回值**（字符串本身），arena 语义，非泄漏 |
| `_bi_tcp_recv` / `_bi_udp_recvfrom{,_to}` | 收包 | 分配的是**返回的 str**，同上 |
| `_bi_read_text{,_elf}` | 读文件 | 分配的是**返回的 str**，同上 |
| `_lower_stmt` | f64 打印（`__print_f64` 的 96 B 格式化缓冲） | 每次 print 一次，非高频内建 |
| `_lower_method` | 方法调用里的临时 | 按次分配返回值/临时，非纯 temp |

`wall_ms` / `thread_yield` / `sleep_ms` / `now_cycle`(ELF) / `cpu_ns` **没有**
per-call 堆分配。**结论：目前"纯临时缓冲"类里只有 `now_ns` 一处**；
未来新增任何"每次调用都要一块临时内存"的内建，必须用帧槽，不能用 `RT_ALLOC`
（可复用判据：**问这块内存是不是"值的一部分"** —— 是才允许分配）。

## 判据：用小堆参数加速泄漏类测试（可复用）

**不要等默认堆自然耗尽**（16.7M 次调用要好几十秒）。用 `--heap-mb 8` 编译：
16 B/次 → 第 **524,288** 次调用就把堆吃光：

| | `--heap-mb 8` + 100 万次调用 |
|---|---|
| 修前 qlmc | **page fault，0.23 s 必红** |
| 修后 qlmc | **rc=0，0.25 s 全绿**（默认堆下 1700 万次也 OK） |

落地：

1. `tests/selfhost/s91_now_ns_heap.qma`：100 万次调用 + 单调性断言；
   注册进 `tests/qlmc_test.py` 的 `CASES` 末尾 → 默认堆下做**语义差分**
   （两编译器 stdout 逐字节一致）。
2. `tests/run_win_tests.py::case_now_ns_heap`：用 `--heap-mb 8` 编同一份夹具、
   跑 100 万次、断言 `rc=0` 且出现 `s91 now_ns_heap ok` —— **泄漏本身的门禁**，
   修前 0.1 s 内必红。

## 验证

| 判据 | 结果 |
|---|---|
| 冷编（stage-0 → `build/impl/qlmc.exe`，`QLM_NO_CACHE=1`） | **RC=0，297.7 s，MAXRSS 534 MB**；md5 `9ac3b623…` |
| stage-1 可复现性 | 两次独立冷编（`build/impl/qlmc.exe` 与 bootstrap 的 `build/bootstrap/stage1.exe`）md5 **相同** = `9ac3b623…` |
| **改前必红**（小堆门禁本体） | 旧 qlmc（v4.278，md5 `2bc64924…`）+ `--heap-mb 8` + 100 万次：**rc=5 `page fault read 0xFFFF…FFFF`，0.23 s**；`run_win_tests.py::case_now_ns_heap` 用旧编译器实测输出 **`[FAIL]`** |
| 修后（小堆门禁） | 新 qlmc + `--heap-mb 8` + 100 万次：**rc=0，0.25 s**，`s91 now_ns_heap ok`；`case_now_ns_heap` 实测 **`[PASS]`** |
| 修后默认堆 1700 万次 | **rc=0，3.0 s**（修前在 16,777,216 次处崩） |
| `sse_demo` 默认堆（端到端源头） | **rc=124 常驻**，与 stage-0 行为一致（修前 ~3 s 静默 rc=1） |
| `tests/qlmc_test.py --qlmc build/impl/qlmc.exe` | **PASS=242 FAIL=0**（本分支基线 240；s91 贡献 +2） |
| `std/**/*.qma -lib` | **70/70**（71 个文件；`std/park_linux` 按 `PLATFORM_SPECIFIC` 不计分母） |
| `tests/selfhost/s*.qma` 全编 | **85 个文件，84 编过**；仅 `s50_syscall` 平台性拒绝（基线行为） |
| `bootstrap_test.py --strict` | **PASS（RC=0）**：stage-1 296.7 s；**stage-2 7.0 s / 1054720 字节**；**stage-2 与 stage-1 产物 84/84 组逐字节一致**（`s50_syscall` 按平台跳过）；错误路径干净退 2；**不动点 stage-2 == stage-3 PASS**（8.5 s） |

### “零影响”的判据：stage-1 md5 会变，但**程序产物**只在 now_ns 调用点变

**stage-1（编译器二进制）md5 对比**：旧 `2bc64924…` → 新 `9ac3b623…`，**变了**。
这不是意外：`_bi_now_ns_pe` 是 **qlmc 自己的源码**（编译器二进制由它编译而来），
函数体改了二进制必然变。**真正要证明的是"程序产物只在 now_ns 调用点变"**：

| 证据 | 结果 |
|---|---|
| **codegen A/B**（旧 qlmc vs 新 qlmc，85 个 selfhost 夹具产物 md5） | **81 个逐字节相同**；仅 **3 个不同 = 恰好是全部调用 `now_ns()` 的夹具**（`s20_mem` / `s52_rtelf` / `s91_now_ns_heap`） |
| bootstrap 不动点 | stage-2 == stage-3 PASS；stage-2 与 stage-1 产物 84/84 一致 |
| `case_now_ns_heap` 实跑（wine） | 新编译器 `[PASS]`、旧编译器 `[FAIL]` —— 门禁本身能抓回归 |

补充：qlmc 自身源码里有 9 处 `now_ns()`（CLI 计时统计），但 **stage-1 是 stage-0
编译的**（stage-0 的 now_ns lowering 未改）→ stage-1 自身的计时行为不变；
stage-2/3 由新 qlmc 编译时这些调用点才改用帧槽 —— 与不动点结论一致。

## 遗留（不在本版范围）

- 堆耗尽时的行为不干净：本应从 `loom` 走 `ExitProcess(3)`，实测却是
  `page fault read 0xFFFF…FFFF`（rc=5）。可能和并发/线程栈或 OOM 路径有关，
  建议单独立项（不影响本版判据：本版让"不再耗尽"成立）。
- `_gen_alloc` 的 `--heap-mb` 上限 2 GiB（imm32 传播），更长运行仍需
  `mem_free`/复用式分配器（§7.20）。

## 文件

- `bootstrap/qlmc/qlmc.qma`
- `tests/selfhost/s91_now_ns_heap.qma`（新增）
- `tests/qlmc_test.py`（`CASES` 末尾追加 `now_ns_heap`）
- `tests/run_win_tests.py`（新增 `case_now_ns_heap`，`--heap-mb 8` 门禁）
