# PARFOR-GRAIN-REPORT

> 统一核心候选 B 的**最小半步**：`parfor` 块数按 span 收敛（grain），不做动态领块/窃取。
> 工作树 `/root/Quelmara/wt-grain`（分支 `grain`，基线 master `3825ac8`）。
> 本报告的数字全部是本机实测（24 核 Linux，`strace` + `wine`），不是估算。

## 1. 结论

- **改了**：`bootstrap/qlmc/qlmc.qma` 的 `_lower_stmt` / `S_PARFOR` 降低处，把
  `nch = cores()`（1:1 分块，v4.99 起的形状）改成
  `nch = clamp(ceil(span/PARFOR_GRAIN), 1, min(cores,64))`，grain 取编译期常量
  **4096**（与 stage-0 的默认 grain 同值）。既有的 `max(1, min(nch,64))` 守卫原样保留。
- **只改块数**：动态领块 / 原子计数器窃取（候选 B 的后半步）**没有做**；块仍是静态划分，
  最后一块仍由父线程算，归约仍是"每块独立累加 → 父线程逐个 join 再相加"。
- **行为不变**：区间、归约变量、worker 合成、spawn/join 结构都没动。span ≤ grain 时
  `nch = 1`：**一次 spawn 都不发**，父线程按串行顺序算完整个区间 —— 结果与串行逐位相同
  （连"非交换运算"的求值顺序都不变）。
- **经济性**：`parfor i in 0..1000` 这类小循环不再白开 23 个线程。实测 200 次 span=1000 的
  显式 parfor：**148 ms → 0.93 ms**（串行 0.55 ms）；`tests/selfhost/s57_parfor.qma`
  **4.10 ms → 0.47 ms**（8.7×）；`s88_parfor_twice` **14.3 ms → 0.62 ms**（23×）。
- **没有可复现的变慢**：16 个跨量级/跨体重的夹具 A/B 对比，块划分与基线相同的那些
  荷载差异都在 ±5% 噪声内；块划分变少的荷载实测更快或持平。

## 2. 改动（`bootstrap/qlmc/qlmc.qma`）

```text
+const PARFOR_GRAIN = 4096        // 2^12，stage-0 默认 grain 同值

 S_PARFOR 降低（wfi>=0 && slot>=0 分支）：
   lo = lower(nd.b); hi = lower(nd.c)
   span = hi - lo                              // 提前算（块数依赖它）
   nch  = (span + GRAIN - 1) / GRAIN           // ceil(span/grain)
   ncl  = call RT_NCORES                       // 运行期 cores()
   if nch > ncl { nch = ncl }                  // min(nch, cores)
   if nch < 1   { nch = 1  }                   // 既有守卫
   if nch > 64  { nch = 64 }                   // 既有守卫
   per  = span / nch                           // 以下与原实现逐行相同
```

`span<=0`（空区间）时 ceil 结果非正，被 `max(1, …)` 兜成 1，与串行空循环一致。
`GRAIN-1` 与 `GRAIN` 都是编译期常量，机器码里分别是一条 CONST（除法会被既有
`OP_DIVC` 优化成移位/常量除），**没有新增运行库例程**。

## 3. 判据逐条实测

### 3.1 `tests/unified_core_test.py`：20 组合 0 失败

`WINEDEBUG=-all python3 tests/unified_core_test.py --qlmc /tmp/grain/qlmc_final`

```text
PASS elf ordinary default clone calls=23      PASS elf ordinary --serial clone calls=0
PASS elf explicit default clone calls=23      PASS elf explicit --serial clone calls=0
PASS elf spawn default clone calls=1          PASS elf spawn --serial clone calls=0
PASS elf effect default clone calls=0         PASS elf effect --serial clone calls=0
PASS elf small default clone calls=0          PASS elf small --serial clone calls=0
PASS win ordinary default                     PASS win ordinary --serial
PASS win explicit default                     PASS win explicit --serial
PASS win spawn default                        PASS win spawn --serial
PASS win effect default                       PASS win effect --serial
PASS win small default                        PASS win small --serial
0/20 failed
```

- `ordinary`（自动提升）默认仍 **23 次 clone** —— 改动没有把小 span 的自动并行关掉；
  它的 span=2,000,000，`ceil(2e6/4096)=489 > 24`，块数仍取满 24。
- 同一脚本在基线编译器（主树 PE `f8e81148…`）上也是 `0/20 failed`；
  用 §3.5 的自举产物 `q1.exe`（PE，走 wine）再跑一遍同样是 `0/20 failed`。

### 3.2 clone 计数表（ELF，`strace -e trace=clone,clone3`）

夹具在 `/tmp/grain/fx/`，源码形如 `let mut acc = 7; parfor i in 0..S { acc += i * i }`
（`p1000_rep` 是外层 `for r in 0..200` 里反复跑 span=1000 的 parfor）。

| 夹具 | span | `nch = clamp(ceil(span/4096),1,24)` | 基线 clone | 新 clone | stdout 与基线 | 新 == `--serial` |
|---|---|---:|---:|---:|---|---|
| p8 | 8 | 1 | 23 | **0** | 相同 | 相同 |
| **p1000** | **1000** | **1** | **23** | **0** | **相同**（`332833507\n`） | 相同 |
| p65536 | 65536 | 16 | 23 | 15 | 相同 | 相同 |
| p65537 | 65537 | 17 | 23 | 16 | 相同 | 相同 |
| p300k | 300000 | 24 | 23 | 23 | 相同 | 相同 |
| p2m | 2000000 | 24 | 23 | 23 | 相同 | 相同 |
| p1e7 | 10000000 | 24 | 23 | 23 | 相同 | 相同 |
| p1000_rep | 1×200 次 | 1/次 | **4600** | **0** | 相同（`99900000\n`） | 相同 |

`p1000` 的 stdout 是 `7 + Σi² = 332833507`；`p300k` 的 stdout 是 `8999955000050007\n`，
与基线**逐字节相同**（任务要求的"另一条 0..300000 的 parfor"）。

### 3.3 span=2e6 仍并行

`p2m` / `tests/unified_core/explicit.qma` / `ordinary.qma` 的 ELF 产物都是 **23 次 clone**
（24 块，最后一块父线程），与基线一致；`--serial` 产物 0 次，stdout 与默认逐位相同。

### 3.4 x86 A/B 产物（不匹配夹具逐字节相同）

做法：同一份 143 条夹具清单（`tests/unified_core/*`、`tests/selfhost/*`、`examples/*`、
`tests/parfor_serial.qma`、`tests/t167_sendtimeout.qma`、`tests/s1_basics.qma`）× `elf`/`win`
两目标 × `-j1`，共 **286 个产物**。

- 基线编译器：主树最终 PE `/root/Quelmara/Quelmara/build/qlmc.exe`
  （md5 `f8e81148bd2c3fad0d9fe998b5a77a54`，`master` 的自举不动点）；
- 新编译器：`/tmp/sub_c.exe` 冷编本工作树 `bootstrap/qlmc/qlmc.qma` →
  `/tmp/grain/qlmc_final`（ELF，md5 `bb23b23d96732348b78e996a8b157bc9`，1514560 字节）。

结果（按产物 md5 比）：

| 类别 | 数量 |
|---|---:|
| 两侧 rc=0 且产物**逐字节相同** | **236 / 286** |
| 两侧 rc=0 但产物不同（全部是 parfor 夹具） | 20（= 10 条夹具 × 2 目标） |
| 两侧 rc≠0（目标不支持 / 负向夹具，rc 也相同） | 30 |

**不是 parfor 的夹具，产物一个字节都没变**（含 `tests/unified_core/small.qma`、
`effect.qma`、`spawn.qma` 与全部自举夹具）。

产物变化的 10 条夹具（允许变化；stdout 全部相同，ELF 与 WIN 都验过）：

| 夹具 | 基线 clone | 新 clone | stdout |
|---|---:|---:|---|
| `tests/unified_core/ordinary.qma`（自动提升，span=2e6） | 23 | 23 | 相同（`2666664666667000007`） |
| `tests/unified_core/explicit.qma`（span=2e6） | 23 | 23 | 相同（同上） |
| `examples/parallel_sum.qma` | 23 | 23 | 相同（`match = true`） |
| `examples/parfor_sum.qma` | 23 | 23 | 相同 |
| `examples/prime_parallel.qma`（span=1e5） | 23 | 23 | 相同（`9592\n24`） |
| `tests/parfor_serial.qma` | 23 | 23 | 相同 |
| `tests/selfhost/s57_parfor.qma` | 115 | **0** | 相同（`45\n20\n30\n10\n0\n7`） |
| `tests/selfhost/s85_cores.qma`（span=10） | 23 | **0** | 相同（`cores ok\n45`） |
| `tests/selfhost/s88_parfor_twice.qma` | 369 | **1** | 相同（`s88 parfor_twice ok`） |
| `tests/selfhost/s102_parfor_nested.qma` | 69 | **0** | 相同（`1683\n30\n60`） |

> 产物字节为什么会变：parfor 降低路径多了一条 `span/grain` 的除法与一次
> `min(nch, cores)` 比较；这是**预期变化**，不是别的 pass 改动。`s57/s85/s88/s102`
> 的循环上下界是编译期字面量，`nch` 被常量折叠成 1，机器码里甚至没有除法。

### 3.5 冷编不动点

```bash
# q1：新 ELF 编自己 → PE
/tmp/grain/qlmc_final build bootstrap/qlmc/qlmc.qma --target win -o q1.exe   # 1491968 字节
# q2：q1（wine）再编自己 → PE
wine q1.exe build bootstrap/qlmc/qlmc.qma --target win -o q2.exe
cmp q1.exe q2.exe && md5sum q1.exe q2.exe
```

```text
53d3787b890ed4ed38b6f093b406e5b5  q1.exe
53d3787b890ed4ed38b6f093b406e5b5  q2.exe
FIXPOINT OK
```

额外交叉验证：用**基线 PE**（`f8e81148…`）编同一份修改后源码，得到的 `q1_pe.exe`
与上面的 `q1.exe` **同 md5**（`53d3787b…`）—— 新编译器不是"只有 sub_c 能造出来"的假产物。

### 3.6 AArch64 行为不变

`explicit.qma --target arm64`：基线 rc=2、新编译器 rc=2，诊断日志逐字节相同
（A64 侧线程运行库尚未落地，两侧都在同一闸门拒绝；grain 改动没有改变这条路径）。

## 4. GRAIN 标定（为什么最终取 4096，而不是任务里先给的 65536）

grain 按**迭代次数**计，但循环体单次代价可以差两个数量级；标定必须在"轻体"和"重体"上同时看。
下表是显式 parfor 的实测（min-of-N，ELF，24 核；`A` = 基线 24 块）：

| 夹具（span / 体重） | 基线 A | grain=4096 | grain=8192 | grain=16384 | grain=65536 |
|---|---:|---:|---:|---:|---:|
| `prime_parallel`（1e5，体里调 `is_prime`） | 2.91 ms | 3.07 | 3.73 | 4.44 | **12.44** |
| prime-like（5e4，同上） | 1.93 ms | 1.99 | 2.15 | 3.14 | **8.01** |
| prime-like（2e4，同上） | 1.41 ms | 1.26 | 1.57 | 1.94 | 2.69 |
| span=1000 × 200 次（轻体） | 145.4 ms | 0.91 | 0.72 | 0.73 | 0.75 |
| 1e7 `i*i`（轻体） | 1.69 ms | 1.63 | 1.73 | 1.70 | 1.56 |
| 3e5 `i*i`（轻体） | 1.33 ms | 1.24 | 1.28 | 1.12 | 0.76 |

读法：

- **65536 的问题**：`prime_parallel`（仓库自带示例，span=1e5、体里是素数测试）只切 2 块，
  **比基线慢 4.3×**；更小的 span 直接退化成 1 块串行（2e4 时慢 1.9×）。这不是"少开线程
  省 overhead"，是**把并行度砍掉了**。按项目"不许变慢"的口径，这个取值不能交付。
- **4096 的好处**：span ≥ ~98k（=24×4096）时块数与基线相同（24），重体并行度一点没丢；
  span 更小时每块至少 4096 次迭代，spawn 开销（每次 mmap `THREAD_STACK_BYTES`=16 MB
  栈 + clone，实测约 20–30 µs）开始回本，**少开的线程是纯赚**。
- **8192 及以上**在 2e4–1e5 的重体上出现 1.1×–4.3× 的退化；4096 是"修掉空线程"和
  "不动重体并行度"的分界点。stage-0 的默认 grain 也正好是 4096（`docs/09-unified-core.md`
  的 G4 一条），两个编译器口径一致。
- `prime_parallel` 的 g4096 与基线**块划分完全相同**（`ceil(1e5/4096)=25 → 24`），上表
  ±5% 的差是采样噪声；真正把并行度砍掉的是 grain≥8192 的几列。

**结论：`PARFOR_GRAIN = 4096`。** 任务原话"先取 65536，可实测调整"，这里按实测下调。

## 5. 性能（A/B，min-of-9 交错采样，24 核，load≈2；±5% 噪声）

`A` = 基线（24 块），`B` = 本改动，`serial` = 同一份源码 `--serial`。

| 夹具 | A | B | serial | B/A |
|---|---:|---:|---:|---:|
| span=1000 × 200 次 | 147.6 ms | **0.93 ms** | 0.55 ms | 0.006× |
| s57_parfor | 4.10 ms | **0.47 ms** | — | 0.11× |
| s88_parfor_twice | 14.31 ms | **0.62 ms** | — | 0.043× |
| s102_parfor_nested | 2.66 ms | **0.45 ms** | — | 0.17× |
| s85_cores | 1.26 ms | **0.46 ms** | — | 0.37× |
| prime_parallel（1e5） | 3.02 ms | **2.77 ms** | 19.8 ms | 0.92× |
| prime-like（2e4） | 1.36 ms | **1.22 ms** | 2.65 ms | 0.90× |
| 1e7 `i*i` | 1.66 ms | 1.59 ms | 7.67 ms | 0.96× |
| 2e6 `i*i` | 1.26 ms | 1.18 ms | 1.78 ms | 0.94× |
| 2e6 重体（`(i*i)%1000003`） | 1.57 ms | 1.64 ms | 4.54 ms | 1.04×（重复 20 次：1.71 vs 1.52，噪声） |
| 1e5–5e5（轻/重体，块数与基线相同） | — | — | — | 0.96–1.01× |

> §4 与 §5 是两次独立的 A/B 采样（交叉跑、取 min），同一夹具的数字有 ±5% 噪声；
> 判断"变慢"看的是可复现的差距（如 grain=65536 的 4.3×），不是单次 ±5% 内的抖动。

**已知边界（本次没修，如实列出）**：span 在 1e5–5e5 时 24 块的 spawn 总成本约 0.5 ms，
轻体下并行仍不如串行（基线也是这个行为，本改动只让块数 = 24 不变，所以既没改善也没恶化）。
要治它需要"按工作量的开销模型"或动态领块，属于候选 B 的后半步。

## 6. 未做 / 边界

- **动态领块 / 窃取**（候选 B 后半）：未做。`nch` 仍是启动时一次算定，块划分仍按
  `per = span/nch` 均分，慢核拖尾仍可能出现。
- **每块工作量无法静态估计**：grain 以迭代次数计，重体循环拿不到"每块至少 X µs"的保证。
  上面 4096 的标定是在"spawn ≈ 20–30 µs、体代价 2–20 ns/迭代"的实测下取的；换机器/换负载
  应重测（报告里所有数字都是本机、本版本的）。
- span ≤ 4096 时 `nch=1`：**不 spawn，但降低仍会 `RT_ALLOC` 512 字节的句柄数组**（父线程
  全程用不到它）。200 次 span=1000 的循环因此比纯串行多 ~0.4 ms（0.93 vs 0.55 ms）。
  进一步可以"nch==1 时跳过 alloc"，但那要改控制流形状，不属于"只改块数"的最小半步。
- **不改 `AUTO_MIN_SPAN`**（仍是 2^20）：自动提升的门槛与 grain 独立；本改动不改变
  "哪些 for 会被提升"。
- 没改 VERSION（`5.56.0` 未动），没 push，没碰主树与其它 `wt-*`。

## 7. 复现

```bash
cd /root/Quelmara/wt-grain
cp /root/Quelmara/Quelmara/build/qlmc.exe build/qlmc.exe      # 基线 PE，md5 f8e81148…
/tmp/sub_c.exe build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/grain/qlmc_final

# 20 组合
WINEDEBUG=-all python3 tests/unified_core_test.py --qlmc /tmp/grain/qlmc_final

# clone 计数（/tmp/grain/fx/p1000.qma 等夹具源码见报告 §3.2）
/tmp/grain/qlmc_final build /tmp/grain/fx/p1000.qma --target elf -o /tmp/p1000 && chmod +x /tmp/p1000
strace -e trace=clone,clone3 -o /tmp/p1000.trace /tmp/p1000

# 不动点
/tmp/grain/qlmc_final build bootstrap/qlmc/qlmc.qma --target win -o /tmp/q1.exe
WINEDEBUG=-all wine /tmp/q1.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/q2.exe
cmp /tmp/q1.exe /tmp/q2.exe
```

夹具源码（`/tmp/grain/fx/`，未入库）：

```quelmara
// p1000.qma（p8/p65536/p65537/p300k/p2m/p1e7 同形，只换上界）
fn main() {
    let mut acc = 7
    parfor i in 0..1000 { acc += i * i }
    print(acc)
}

// p1000_rep.qma（量"小循环开线程"的固定开销）
fn main() {
    let mut tot = 0
    for r in 0..200 {
        let mut acc = 0
        parfor i in 0..1000 { acc += i }
        tot += acc
    }
    print(tot)
}

// p1m_heavy.qma（重体）
fn main() {
    let mut acc = 7
    parfor i in 0..1000000 { acc = acc + (i * i) % 1000003 }
    print(acc)
}
```

## 8. 文件

| 文件 | 说明 |
|---|---|
| `bootstrap/qlmc/qlmc.qma` | +`PARFOR_GRAIN=4096`；S_PARFOR 块数公式；其余不变 |
| `docs/reports/PARFOR-GRAIN-REPORT.md` | 本报告 |

提交：`feat(qlmc): parfor 块数按 span 收敛（grain=4096，消除小 span 白开的空线程）`
