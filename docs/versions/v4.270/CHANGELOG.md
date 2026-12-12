# v4.270 — `sleep_ms(正整数 ≥ 2^32)`：PE 分块睡满，不再截断成 0

- 日期：2026-12-12
- 版本：v4.270
- 任务：**第一阶段「统一核心」**，收 `sleep_ms` 大正整数的 PE/ELF 分叉
  （`scout-plat` 侦察报告 D 项；与 ⑬ `sleep_ms(负数)` 同源，但根因不同）。
- 影响面：
  - `bootstrap/qlmc/qlmc.qma`：`_bi_sleep_ms_pe` 在 v4.266 的负数钳位之后
    追加**分块睡满循环**（ELF 侧 `_bi_sleep_ms_elf` 一行不动）；
  - `tools/stage0/qlm_native.py`：`sleep_ms` 内建的 **Windows 分支**追加同一
    个循环（ELF 分支不动）；
  - `tests/selfhost/s89_sleep_huge.qma`（新夹具，**不进 CASES**）、
    `tests/qlmc_test.py`（新增「sleep_ms 大正整数」专门断言段）；
  - `docs/versions/v4.270/CHANGELOG.md`（本文）。

## 缺陷：同一份源码，PE 立即返回，ELF 睡满 49 天

```quelmara
fn main() {
    sleep_ms(4294967296)      // 2^32 ms ≈ 49.7 天
    print("done")
}
```

| 路径 | 修前实现 | 行为 |
|---|---|---|
| stage-0 → PE | `Sleep(ms)`（参数是 **DWORD 毫秒**） | `2^32` 被**截断**成 `Sleep(0)` → **立即打印 `done`、rc=0** |
| stage-0 → ELF | `nanosleep({ms/1000, (ms%1000)*1e6})`（`tv_sec` 是 **int64**） | 真睡 4294967 s → **timeout** |
| qlmc → PE | 同 stage-0 PE | **立即打印 `done`、rc=0** |
| qlmc → ELF | 同 stage-0 ELF | **timeout** |

同一份源码在 PE 上"不睡"、在 ELF 上"睡 49 天" —— 这是 **⑬ 的姊妹项**，
但根因不同：⑬ 是**符号**解释（负数 → `0xFFFFFFFF` = `INFINITE` 永久挂死），
本版是**无符号截断**（`> 0xFFFFFFFF` 按 DWORD 取模）。两条都必须在语言层
定义语义，但决定不同，所以分两版。

## 语义决定：**分块睡满**（不是钳位、不是 fail-fast）

调用方要睡 49 天，就睡 49 天 —— **"睡满"是正确的，PE 睡不了这么久是实现
限制**。

- **不钳位**（cap 到某个上限）：那会改变**合法调用**的语义 —— 等于用
  "另一个错"换"这个错"；
- **不分块循环的替代方案**（如把 `ms` 拆成秒/毫秒两次调用）也不必要：
  分块让两侧**语义完全一致**，且将来 SLEEP 的上限再变也不影响；
- 与 ⑬ 不冲突：⑬ 负数钳 0 是"负数没有等待语义"，本版正数是"真的要等"。

## 切块：`C = 0xFFFFFFFE`，且 `0xFFFFFFFF` **数学上不可能**到达 Sleep

PE 侧（两个编译器同一算法）：

```
C = 0xFFFFFFFE            # = INFINITE - 1 = 4294967294，常量
m = copy(ms)              # 沿用 ⑬：先拷一份，绝不污染调用方变量
if m < 0  { m = 0 }       # ⑬ 的负数语义（保持）
while m > C:              # 只有 m >= 0xFFFFFFFF 才进循环
    Sleep(C)              # 实参是常量 C，≠ INFINITE
    m -= C                # 循环携带
Sleep(m)                  # 出循环时 0 <= m <= C；m == 0 即立即返回
```

**不变量**：送给 `Sleep` 的实参只有两种 —— 常量 `C`，或余数
`m ≤ C = 0xFFFFFFFE`。循环条件 `m > C` 保证余数**严格 ≤ C**，所以
**`0xFFFFFFFF` 在数学上不可能到达 `Sleep`**。

**为什么 `C` 不取 `0xFFFFFFFF`**：`Sleep` 的实参里 `0xFFFFFFFF` 是
**`INFINITE` 特殊值** —— 不是"睡 49.7 天"，而是**永久挂死**（无输出、
无诊断、不占 CPU）。这与 ⑬ 是**同一个坑**：任何"把用户值直接喂给
`Sleep`"的实现都必须先排除 `0xFFFFFFFF`。取 `C = INFINITE - 1` 同时满足
"最大非 INFINITE 值"（块数最少：`2^32 = C + 2` 只多 2 轮）与"永不撞
INFINITE"。

**边界序列**（`m` 为钳位后的值）：

| `sleep_ms(x)` | 实际调用序列 |
|---|---|
| `0 … 0xFFFFFFFE` | `Sleep(x)`（不循环） |
| `0xFFFFFFFF`（INFINITE 值） | `Sleep(0xFFFFFFFE)` + `Sleep(1)` |
| `2^32` | `Sleep(0xFFFFFFFE)` + `Sleep(2)` |
| `2^32 + 50` | `Sleep(0xFFFFFFFE)` + `Sleep(52)` |
| `INT64_MAX` | 约 2.1e9 轮（每轮 49.7 天，实际无限） |

## 只改 PE：ELF 的 `tv_sec` 是 int64，没有分叉可修

ELF 的 `nanosleep` 参数是 `timespec`（`tv_sec` int64 + `tv_nsec`）：
`2^32 ms = 4294967 s` 合法、`0xFFFFFFFF ms = 4294967.295 s` 也合法 ——
**一次就能睡满**，不存在截断。所以 `_bi_sleep_ms_elf` / stage-0 ELF 分支
**一行不动**（v4.266 的负数钳位已在那两处）。本版只把 PE 从"立即返回"
改成"睡满"，四格由此一致。

## qlmc 侧必须做对的一点：`_pin`

`m`（循环携带，回边上活跃）与 `chunk`（循环内 `CALLIAT` 之后还要用）
**都必须 `_pin`**。`Sleep` 是 `OP_CALLIAT`（Win64 ABI 调用，会 clobber
调用者寄存器），而 qlmc.qma 里 `_pin` 的注释写着：

> 跨循环回边的临时值不 pin，分配器会把槽位复用掉（v2.21 实测：map 的
> cap16 被复用成 slot 地址）。

实现形状（`_bi_sleep_ms_pe`）：

```
mp = _pin(m);  cp = _pin(_const_v(fc, 0xFFFFFFFE))
LAB ltop
JCMP 0x8E(mp, cp) → ldone        # jle：m <= C 出循环
ARG 0, cp, 0, 0
CALLIAT I_SLEEP
SUB mp, mp, cp                    # 循环携带：m -= C
JMP ltop
LAB ldone
ARG 0, mp, 0, 0
CALLIAT I_SLEEP
```

## 测试：**行为判据不够，必须静态核对**

### 为什么不能真等

`sleep_ms(2^32)` 要睡 49.7 天，**不能真的等**。判据用**超时断言**：

```
probe:   fn main() { sleep_ms(4294967296)  print("done") }
判据:    timeout 5 <exe>  →  必须超时（rc=124、无 "done"）
```

- 改前：PE 立即打印 `done`（rc=0）、ELF 超时 → **两侧不一致**；
- 改后：四个格子**全部超时** → 一致。

这条判据同时验证"睡满"与"两侧一致"，而且 5 秒就跑完。

### 但超时判据**区分不出**下面两种实现

| 实现 | `timeout 5` 的结果 |
|---|---|
| 正确：`Sleep(0xFFFFFFFE) + Sleep(1)`（49.7 天） | **超时** |
| 错误：直接把 `0xFFFFFFFF` 传给 `Sleep`（= `INFINITE`，永久挂死） | **超时** |

在 5 秒窗口里两者表现完全相同 —— 这正是本版最容易"测过但没修对"的地方。
所以**必须加静态核对**：编译 `sleep_ms(4294967295)` 的 IR，确认
`CALLIAT ... (Sleep)` 的实参只有**常量 `4294967294`** 和**循环变量**，
而 `4294967295` 只作为初始值出现：

**qlmc `irdump`**（`sleep_ms(4294967295)`，`main` 27 条 IR）：

```
0  CONST imm=4294967295      ← 字面量只出现在"初值"
6  MOV   dst=4   a=2         ← 循环变量 m（_pin）
8  CONST imm=4294967294      ← chunk = 0xFFFFFFFE
13 ARG   a=6                 ← Sleep(chunk)
14 CALLIAT imm=15(Sleep)
15 SUB   dst=4 a=4 b=6       ← m -= chunk
17 JCMP  a=4 b=6 → lend      ← jle：m <= chunk 才出循环
19 ARG   a=4                 ← Sleep(m)，此时 m <= 0xFFFFFFFE
20 CALLIAT imm=15(Sleep)
```

**stage-0 `--dump-ir`** 同形：

```
('mov', 0, ('imm', 4294967296))     ; ms（0xFFFFFFFF 探针是 4294967295）
('mov', 1, ('imm', 4294967294))     ; chunk
('label', 'main.sleepchunk.1')
('jcc', 'le', 0, 1, 'main.sleepdone.2')
('winapi', None, 'Sleep', [1])      ; Sleep(chunk)
('bin', 'sub', 0, 0, 1)
('jmp', 'main.sleepchunk.1')
('winapi', None, 'Sleep', [0])      ; Sleep(m)，m <= chunk
```

**一般性教训**：当一个 bug 的两种形态（"睡 49 天"与"永久挂死"）在**测试
窗口内不可区分**时，行为判据只能证明"没有立即返回"，证明不了"修对了"。
这时必须补**静态判据**（IR / 反汇编 / 常量核对），并在 CHANGELOG 里
写明"为什么行为判据不够" —— 否则下一个人会把 `C` 改成 `0xFFFFFFFF`、
测试照样绿。

### 夹具放置

`s89_sleep_huge.qma` 按设计会睡满（超时），**不能进 `CASES`**
（CASES 的判据是"跑完 + stdout 逐字节相同"，超时即 FAIL）。所以：

- 夹具留在 `tests/selfhost/`（保持 `check_cases.py` 的"每个可执行夹具
  必须被门禁引用"纪律）；
- 由 `tests/qlmc_test.py` 的「sleep_ms 大正整数（会睡满，不能进 CASES）」
  专门断言段跑：**两个编译器各编 PE 产物**，`subprocess.run(timeout=5)`
  断言两边都 `TimeoutExpired` 且 stdout 无 `done`；
- 同一段还覆盖 `sleep_ms(0xFFFFFFFF)`（INFINITE 边界，内联临时源）；
- `qlmc_test.py` 里出现 `s89_sleep_huge` 引用 → `check_cases` 记为
  **差分档**覆盖。

## 验证

（本分支基于 v4.269；验收命令与结果见下。）

| 项 | 结果 |
|---|---|
| 冷编（stage-0 编新 qlmc，`-o build/impl/qlmc.exe`） | **PASS，4m55.2 s**，6,570,496 字节，md5 `00494018be5b7e8e7bdc0b4b5727d69a` |
| 改前必红：v4.269 基线 qlmc 编 `s89` 跑 PE | **`done`、rc=0、立即返回**（`Sleep(2^32)` = `Sleep(0)`） |
| 四格：`sleep_ms(2^32)` | stage-0 PE **124** / qlmc PE **124** / stage-0 ELF **124** / qlmc ELF **124**（全部超时、无 `done`） |
| 四格：`sleep_ms(2^32+50)` | stage-0 PE **124** / qlmc PE **124** / stage-0 ELF **124** / qlmc ELF **124** |
| 四格：`sleep_ms(0xFFFFFFFF)`（INFINITE 值） | stage-0 PE **124** / qlmc PE **124** / stage-0 ELF **124** / qlmc ELF **124** |
| 四格：`sleep_ms(0x100000000)` | 与 `2^32` 同值（同一用例），四格 **124** |
| 静态核对（qlmc `irdump` + stage-0 `--dump-ir`） | PASS：`Sleep` 实参 = 常量 `4294967294` + 循环变量；`0xFFFFFFFF` 从未进入 `ARG` |
| 热链不动点（hot 编自己 → stage3） | **stage-2 == stage-3 逐字节相同**（md5 `da8fb6ad1cece74108fba12e79b2a249`） |
| 不回归：s87（负数 / 0 / 10ms / 源变量不污染）四格 | stdout 逐字节相同（md5 `b713e21cb719c3ee47a6636bdcf920dd`，与 v4.266 完全一致） |
| 不回归：`sleep_ms(0/10/50/200)` + `sleep_ms(-1)` 四格计时 | `true ×8 + ok`；50/200 ms 实测 ≥ 40 / ≥ 180 ms |
| `python3 tests/qlmc_test.py --qlmc build/impl/qlmc.exe` | **PASS=238 FAIL=0**（分支基线 234 = Lead 记的 232 + v4.267「内建实参个数」2 项；本版新增 4 项：`s89_sleep_huge` 两编译器 + `sleep_infinite` 两编译器） |
| `std/**/*.qma` 全量 `-lib`（冷编 qlmc，分母 71−1 `park_linux`） | **70 / 70 PASS** |
| `bootstrap_test.py --strict` | **PASS**：stage-1 291.6 s / stage-2 8.0 s（1,054,208 B）/ 等价 **82/82**（+1 组按平台跳过 `s50_syscall`）/ 错误路径干净退 2 / **不动点 stage-2 == stage-3** 10.5 s |
| 冷/热两链收敛（可复现性交叉核对） | `bootstrap_test` 的 stage-1 与冷编 `build/impl/qlmc.exe` **逐字节相同**（md5 `00494018…`）；热链 hot 与 bootstrap 的 stage-2/stage-3 **逐字节相同**（md5 `da8fb6ad…`）—— 两条独立构建路径收敛到同一个编译器 |
| `tests/selfhost/s*.qma` 全编（PE，冷编 qlmc） | 可执行夹具 83 个：**82 PASS + 1 按设计拒绝**（`s50_syscall`，ELF 专属 `syscall()`）；4 个依赖模块跳过 |
| `check_cases.py --strict` | **PASS**：87 个夹具、83 个可执行**全部**被差分档引用（`s89_sleep_huge` 因 `qlmc_test.py` 的专门断言段算差分档） |
| 文本门禁 `check_names` / `check_origin` | PASS；`check_docs` 只剩 **VERSION 未对齐**（按分工不动 `VERSION` / `qlm_cli.py`，主树合入时统一 bump） |

## 环境口径 / 未做

- 冷编与四格都在 Linux 容器（12 逻辑核）+ wine 上；PE 的 `timeout 5` 含
  wine 启动开销，但 5 s 远大于启动税，判据无歧义。
- **未做**：`sleep_ms` 的其它极端值（如 `INT64_MAX`）只做"实际无限"的
  代码走读，不加入自动门禁（任何"睡满"用例都只能靠超时，重复覆盖同一
  语义没有收益）。
- **未做**：`Sleep` 的**其它** DWORD 截断点（如 `sleep_ms` 之外是否有
  别的内建直接收毫秒）—— 本版只收 `sleep_ms`。
- `VERSION` / `tools/stage0/qlm_cli.py` 按分工不动（主树合入时统一 bump）。
