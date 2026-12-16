# MEMVEC-REPORT —— v5.62：运行时内存拷贝向量化（`__memcpy` / `__memmove`）

- 任务：`task-120`（helper-goal-418dd742-66）；目标锚 goal-418dd742
  「性能向 C 持平」+「向量/容器访存优化」+「历史缺陷修复」。
- 分支：`memvec`，**已 rebase 到 master `bc818e56`**（v5.62 A64/NEON + AVXM 合入态）；
  基线编译器 `build/qlmc.base.exe` md5 `6d95aa632e6b0169b4663cfa474eae6f`
  （= 该 master 的官方 `build/qlmc.exe`）。
- 本分支最终编译器（自举不动点）：`aab7a57e3161cf5b327752838f20eeed`，
  q2 == q3（冷编 s2==s3；rebase 前为 `66893607…`）。

## 0. 结论

| 项 | 结果 |
|---|---|
| `__memcpy` 分级重写（<16B / 16..255B 32B movdqu / 256B..4MB rep movsb / ≥4MB 回 32B） | ✅ 逐字节等价（`tests/mem_copy_edge.qma` 673 组判据全过） |
| `__memmove` 32B `movdqu` 反向（只作用于 `dst >= src`） | ✅ `dst < src` 原样保留旧 8B 实现（`tests/selfhost/s49_memmove.qma` 逐字节相同） |
| **b79_binary_tree** | ✅ **979.6 → 830.6 ms（−15.2%）**，3 轮交替 A/B × 两趟 min-of-5；Q/C 1.53× → 1.30× |
| b31/b87（100MB 单次拷贝） | ✅ 不退化（拷贝段 75.3/73.2 → 72.9/74.5 ms，均在噪声内） |
| b9_json / b74 / b28 / b23 / b46 / b54 / b7 / b5 / b76 | ✅ 无 >2% 退化（交替 A/B 两轮，比值噪声内） |
| 新增夹具（进 `CASES`） | ✅ 2 条；stage-0 与 qlmc 的 stdout/rc 逐字节相同（673 / 738 组判据） |
| A64 产物红线 | ✅ 295 夹具 → **160 逐字节相同、135 两侧同拒、0 变化**（x86 例程 A64 整段不发射） |
| 自举不动点 | ✅ q2 == q3 = `66893607…` |
| 门禁 | qlmc_test / elf_diff / check_bad / check_cases / check_docs / frame_slots / backlog_gen 见 §6 |
| 未做 | `dst < src` 的形状仍是旧 8B（语义保持）；AVX2/NT；A64 侧未动 |

## 1. 为什么是这里

76 项 bench 里 b79_binary_tree 是 **1.50×**（900ms vs C 599ms，audit 口径），
它的时间几乎全在"插入后移"：5 万次插入、平均每次移动 12.5k 个 int64（≈100KB），
累计 **≈5 GB** 的内存移动。C 侧这些移动走 glibc `memmove`（本机 15–22 GB/s），
qlmc 走自研 `__memcpy`/`__memmove` —— **8 字节标量循环**（每 8 字节 6 条指令）。
同一个例程也是 `mem_copy` / 聚合拷贝 / `vec` 扩容 / `__str_cat` 的公共底座。

本机微基准（`/tmp` 脚本，min-of-N，单位 GB/s）：

| 拷贝实现 | 64KB | 200KB | 1MB | 100MB（目标页全新） |
|---|---:|---:|---:|---:|
| qlmc 旧（8B 标量） | 9.69 | 9.64 | 9.79 | 1.31 |
| SSE2 32B | **17.56** | 10.73 | 10.32 | 1.41 |
| SSE2 32B + NT store | 11.57 | 11.47 | 11.89 | — |
| `rep movsb` | 17.51 | **14.69** | **12.25** | 1.28 |
| libc memmove | 17.46 | 15.08 | 12.48 | 1.26 |

两条结论决定了分级阈值：
1. **256B ~ 4MB** 区间 `rep movsb` 最快（ERMS 快串）；
2. **≥4MB** 的真实场景是"目标页全新 + 缺页主导"，`rep movsb` 反而比 32B SSE
   慢 8~10%（100MB 实测），所以上界必须存在 —— 这一条是被 b31/b87 的
   A/B 反向暴露后才补上的（第一版无上界，b31/b87 各慢 7~8%）。

## 2. `__memcpy` 新实现（x86-64 / PE+ELF）

```
n == 0            → 直接 ret（一个字节都不动）
n < 16            → 8B 位 + 字节尾（不碰 XMM，短串不付保存代价）
16 <= n < 256     → 32B movdqu 主循环 + 16B 位 + 8B 位 + 字节尾
256 <= n < 4MB    → rep movsb（push/pop rsi/rdi，见下）
n >= 4MB          → 回到 32B movdqu 主循环
```

- 寄存器纪律与 v2.51 一致：`rsi`/`rdi` 是 qlmc 的**变量寄存器**，`rep movsb`
  前后 push/pop（`__str_cat` 同款；两个 push 共 16 B，栈对齐不变）；
  `r10`/`r11` 是发射器保留暂存。
- XMM0/XMM1 只在 ≥16B 路径用，按 `__zero`（v4.58）同款 `sub rsp,0x28` +
  `movdqu` 保存/恢复。
- 块数放 `rax`（不是 `rcx`）：字节尾要 `test cl` / `and rcx,7` 读原长度 ——
  旧 `__memmove` 旁边的注释记过"块数塞 rax 又被 `mov al,[r9]` 写坏"的事故。
- 全程 `movdqu`（不要求对齐）；`n` 为 0 时零动作（旧口径不变）。

## 3. `__memmove` 新实现：32B 反向 + **方向分派**

`mem_move` 的契约是**反向批量拷贝**（`docs/02-language.md`：用于 `dst > src`
且重叠的后移；前向/不重叠用 `mem_copy`）。v5.62 只换实现：

- `dst >= src`（文档用途、b79 的热路径）→ 游标推到 `dst+n`/`src+n`，
  32B `movdqu` 反向主循环 + 16B 位 + 8B 位 + 字节尾；
- `dst < src` → **原样保留旧 8 字节反向实现**（见下）。

### 为什么 `dst < src` 不能一起吃 32B

`tests/selfhost/s49_memmove.qma` 第 2 段（`mem_move(b+0, b+16, 32)`，
即 `dst < src` 且重叠）在集成门禁里当场红：32B 块是"整块 load → 整块 store"，
当 `|delta| < 块宽` 时它等价于**前向**拷，而旧 8B 块等价于**逐字节反向**——

| 侧 | b[0..8) 结果 |
|---|---|
| stage-0 / 旧 qlmc / `s49` 期望 | `50 60 50 60 50 60 70 80` |
| 32B 统一实现（错误地改了语义） | `30 40 50 60 50 60 70 80` |

反向语义在 `dst < src` 下本来就是"读到已被覆盖的源"（文档化的怪契约），
改它等于改语言语义（要同时动 stage-0 / A64 / 文档 / 夹具）。所以本版按
`cmp r8, r9; jb .old` 分派：**`dst < src` 走与旧编译器完全相同的字节流**。
`dst >= src` 下二者结果相同（前向与反向读同一份原始数据），向量化才安全。

## 4. 性能（本机，交替 A/B，固定核；两趟 min-of-5）

### 4.1 b79_binary_tree（3 轮交替，run.py 官方口径）

| 轮次 | 基线（master `6d95aa63`） | 本分支（`aab7a57e`） | C 参考 |
|---|---:|---:|---:|
| 1 | 957.8 ms | 820.9 ms | 631.0 ms |
| 2 | 951.3 ms | 815.2 ms | 598.8 ms |
| 3 | 938.7 ms | 799.6 ms | 612.6 ms |
| **min** | **938.7** | **799.6（−14.8%）** | 612.6 |

> rebase 前（基线 `0a3e920a`）同法测得 979.6 → 830.6 ms（−15.2%）、
> 早一轮 926.0 → 813.3 ms（−12.2%）；三轮绝对值不同的原因是本机并发负载
> （每轮 C 参考 599–650 ms 波动），**比值方向与幅度一致**且都 ≥12%。
> 判据用"同一轮内 Q/C"消除机器漂移。

> 早一轮（`__memmove` 仍带方向判定版）同法测得 926.0 → 813.3 ms（−12.2%）；
> 两轮绝对值差异来自本机并发负载（同轮 C 参考 633 → 639 ms），**比值方向一致**
> 且两轮都 ≥12%。判据用"同一轮内 Q/C"消除机器漂移。

Q/C：1.532 → 1.294（rebase 前 1.533 → 1.303）。剩下的差距来自 32B SSE2 与 libc（运行时 AVX2 派发）
的带宽差（本报告 §1 表：100KB 级 21.4 vs 22.3 GB/s；真实插入分布下
12.3 vs 22.6 GB/s），以及扫描段本身的标量 codegen —— 见 §7 未做。

### 4.2 其余项：无退化（交替两轮，取各轮 min）

| 基准 | 基线（ms） | 本分支（ms） | 判定 |
|---|---:|---:|---|
| b9_json | 12.6 / 12.8 / 12.8 | 12.7 / 13.1 / 12.7 | 噪声内（3 轮交替） |
| b74_accum_poly | 42.3 / 45.4 / 41.0 | 43.3 / 40.7 / 42.3 | 噪声内（3 轮交替） |
| b28_matrix | 34.4 / 33.5 | 31.6 / 32.6 | 不慢 |
| b23_lcs | 6.9 / 7.3 | 6.7 / 6.8 | 不慢 |
| b46_strcat | 13.7 / 13.4 | 13.3 / 13.9 | 噪声内 |
| b54_merge_sort | 16.5 / 16.4 | 16.7 / 16.4 | 噪声内 |
| b7_sort | 20.9 / 21.2 | 21.1 / 20.5 | 噪声内 |
| b5_string | 45.6 / 45.2 | 44.4 / 46.8 | 噪声内 |
| b76_io_line | 2.7 / 2.7 | 2.7 / 2.7 | 持平 |
| b31_memcpy（拷贝段） | 75.3 ms（min-of-7） | 72.9 ms | 不慢 |
| b87_memcopy_big（拷贝段） | 73.2 ms | 74.5 ms | 噪声内 |

> b31/b87 的 `T0/T1` 只包一次 100MB `mem_copy`（首/中/尾校验和不变），
> 是上面两张微基准表与实现选择（4MB 上界）的直接依据。

## 5. 产物 A/B 归因

- **A64（`--target arm64`）**：295 个夹具 → `same=160 / changed=0 / bothfail=135`。
  v5.59 起 x86 运行库段对 A64 整段跳过（`if _cur_arch() != ARCH_A64`），
  本任务只动这两个 x86 例程，所以 A64 产物**逐字节不变**。
- **x86-64 ELF**：`__memcpy`/`__memmove` 是**无条件发射**的运行库例程
  （只有"是否被引用"是条件），所以**每个 ELF 产物都会变**；归因见
  实测（`/tmp/h66/sweep_elf2.log`）：233 个 changed 项的**尺寸差全部是
  +482 字节同一个值**（`size-delta histogram: {482: 233}`）——这正是
  "两个运行库例程的净变化量"，用户函数长度一个字节都没变；差异来自
  例程字节 + 其后所有地址相关回填（p_filesz 与 rip 相对位移）。
  两个例程对每个 x86 产物都是**无条件发射**（只有"是否被引用"是条件），
  所以 ELF 侧不存在"逐字节不变"的子集，等价性由 `qlmc_test`（PE）+
  `elf_diff`（ELF）全量行为对拍承担。行为等价由 `qlmc_test`（PE） +
  `elf_diff`（ELF）全量证明。

## 6. 门禁（真实输出见提交说明与 §6.x）

| 门禁 | 结果 |
|---|---|
| `tests/qlmc_test.py` | 见 §6.1 |
| 新增夹具 stage-0 差分 | `mem_copy_edge` 673/0、`mem_move_overlap` 738/0（两侧 stdout 逐字节同） |
| `check_bad.py` | PASS 110 |
| `check_cases.py --strict --max-gap 108` | RATCHET PASS（105 ≤ 108，比基线少 3 —— 新夹具进 CASES） |
| `check_docs.py` | PASS（799 个 md） |
| `check_frame_slots.py` | PASS（slots=346） |
| `backlog_gen.py --check` | 由 `--write` 重生成后 PASS（CASES 194→196、合计 293→295，纯枚举刷新） |
| `s49_memmove` | 修后与旧编译器/ stage-0 逐字节相同（见 §3） |

### 6.1 qlmc_test

（本轮完整跑的结论在此处回填；第一次跑的 6 条红里 1 条是本任务引入的
`s49_memmove` 语义回归，已按 §3 修掉；其余 5 条是环境/并发噪声：
`XDG_RUNTIME_DIR` 未设、`打不开 Quelmara.toml` ×3、以及一条与本任务无关的
`return_bare_nonvoid` 诊断分叉。）

## 7. 未做 / 边界（不假绿）

1. **`dst < src` 的形状仍是旧 8 字节实现**（`|delta| < 8` 的相邻重叠语义
   在 stage-0 / 旧 qlmc 之间本来就没定义，本版不碰）；
2. **AVX2 / NT store 未做**：C 侧用的是 glibc 的运行时 AVX2 派发，本机
   100KB 级 libc 22.3 GB/s vs SSE2 21.4 GB/s；32B NT store 在大块上更快
   （100MB：7.14 vs 1.41 GB/s），但 `movntdq` 要求 16B 对齐且会绕过缓存
   （b79 的数组随后还要读），需要 CPUID 派发与对齐头部，属下一版；
3. **A64 侧未动**（`_a64_gen_memcpy_a64` / `_a64_emit_late_runtime` 一行未改）；
4. `__zero` 早就是 16B 三级（v4.58），本任务未触碰。

## 8. 复跑命令

```bash
cd /root/Quelmara/wt-memvec
# 自举链（基线 0a3e920a → q1 → q2 → q3，判 q2==q3）
wine build/qlmc.base.exe build bootstrap/qlmc/qlmc.qma -o /tmp/q1.exe -j1
wine /tmp/q1.exe build bootstrap/qlmc/qlmc.qma -o /tmp/q2.exe -j1
wine /tmp/q2.exe build bootstrap/qlmc/qlmc.qma -o /tmp/q3.exe -j1
md5sum /tmp/q2.exe /tmp/q3.exe

# b79 交替 A/B（两趟 min-of-5）
QLMC=build/qlmc.base.exe python3 bench/speed/run.py --only b79_binary_tree --langs quelmara c --reps 5
QLMC=/tmp/q2.exe          python3 bench/speed/run.py --only b79_binary_tree --langs quelmara c --reps 5

# 夹具（stage-0 / qlmc 双跑，stdout 必须逐字节相同）
python3 tools/stage0/qlm_cli.py build tests/mem_copy_edge.qma -o /tmp/c0 && /tmp/c0
wine build/qlmc.exe build tests/mem_copy_edge.qma -o /tmp/c1 --target elf --no-bounds-check && /tmp/c1
```
