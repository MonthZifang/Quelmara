# v4.266 — `sleep_ms(负数)` 永不挂死：语言层语义定为「负数钳到 0」

- 日期：2026-12-12
- 版本：v4.266
- 任务：**第一阶段「统一核心」**，收 `sleep_ms(负数)` 的平台分叉
  （`scout-plat` 侦察报告 D 项：PE 永久挂死 / ELF 立即返回，**两个编译器都中**）。
- 影响面：
  - `bootstrap/qlmc/qlmc.qma`：新增 `_bi_sleep_ms_pe`（PE 侧 `Sleep` +
    钳位）、`_bi_sleep_ms_elf` 补钳位、`_lower_builtin` 的 `sleep_ms`
    分支改走两个 helper；
  - `tools/stage0/qlm_native.py`：`sleep_ms` 内建在**平台分叉之前**统一钳位；
  - `tests/selfhost/s87_sleep_negative.qma`（新夹具）、
    `tests/qlmc_test.py`（CASES 末尾追加）。

## 缺陷：同一份源码，PE 上永久挂死，ELF 上立即返回

`docs/02-language.md` §7.4 原来只写「睡眠」，**没有定义负数**。于是四条
路径各按自己的实现"自由发挥"：

| 路径 | 修前实现 | 负数行为 |
|---|---|---|
| qlmc → PE | `Sleep(ms)`（DWORD） | `-1` → `0xFFFFFFFF` = **`INFINITE` → 永久挂死** |
| qlmc → ELF | `nanosleep({ms/1000, (ms%1000)*1e6})` | `-1/1000` 截断成 0、`-1%1000` = -1 → 负 `tv_nsec` → `-EINVAL`，**立即返回** |
| stage-0 → PE | `Sleep(ms)`（同 qlmc） | **永久挂死** |
| stage-0 → ELF | 同 qlmc 的 `/1000`、`%1000` | **立即返回** |

最小复现（修前，`tests/selfhost/s87_sleep_negative.qma` 的第一条就是它）：

```quelmara
fn main() {
    print("before")
    sleep_ms(-1)
    print("after")
}
```

| 命令 | stdout | rc |
|---|---|---|
| stage-0 → PE（修前） | `before` | **超时（挂死）** |
| stage-0 → ELF（修前） | `before` / `after` | 0 |
| qlmc → PE（v4.264 基线） | `before` | **超时（挂死）** |
| qlmc → ELF（v4.264 基线） | `before` / `after` | 0 |

**为什么是最坏的失败模式**：挂死时不输出、不报错、也不占 CPU —— 既没有
诊断可抓，也没有崩溃栈可看，只能靠外部超时。而 ELF 侧的"立即返回"是
**靠整除截断碰巧正确**，不是有意语义：哪天有人把 `ms/1000` 改成四舍五入、
或把 timespec 换成纳秒精度，这条又会坏。

## 语义决定：负数钳到 0（不是 fail-fast）

1. **永不挂死**是最高优先级 —— 现状在 PE 上等价 `INFINITE`，进程永远醒不来；
2. `Sleep(0)` / `nanosleep(0)` 两侧都有明确定义（让出时间片、立即返回），
   **钳到 0 是最容易做到逐字节一致的口径**；
3. 不选 fail-fast：`sleep_ms` 是**时序原语**，负数在工程上通常表示"不睡"；
   "算出来的超时值为负"是正常边界条件，把它变成进程退出会让边界值变崩溃。
   （越界下标是用户错误；负数睡眠更像"没有等待"。）

> 文档同步见 `docs/02-language.md` §7.4（由主树合入时改；本分支只改代码与
> CHANGELOG，避免与文档轨冲突）。

## 修法

### 1）qlmc：两侧各一个 helper，钳位放在 helper 里

`_lower_builtin` 的帧**贴着 416 槽上限**（§4.1，本项目反复踩的坑），所以
钳位不能内联在那儿。`sleep_ms` 分支改成只做分派：

```quelmara
if bn == "sleep_ms" {
    let ms = _lower_expr(fc, nd.b)
    if fc.target == 1 { return _bi_sleep_ms_elf(fc, ms) }
    return _bi_sleep_ms_pe(fc, ms)      // v4.266：PE 侧移到独立函数
}
```

两个 helper 的共同形状（**先拷一份再条件清零**）：

```
m = ms
if m < 0 { m = 0 }        // OP_JCMP 0x8D(jge) + OP_MOV，与 parfor 的 nch 钳位同构
```

**必须拷一份**：`ms` 可能是调用方变量的 vreg；原地改会把
`let x = -5; sleep_ms(x)` 里的 `x` 也改成 0。

顺带：`_lower_builtin` 的 `sleep_ms` 分支比修前**少了两个局部变量**
（原来的 `sr` / `sd` 移进 helper），对 416 槽上限是净改善。

### 2）stage-0：平台分叉**之前**统一钳位，一处管两条后端

```python
ms = self.eval(e[2][0], fn, env)
if isinstance(ms, tuple) and ms and ms[0] == "imm":
    if ms[1] < 0:                       # 编译期常量：直接钳，零运行期指令
        ms = ("imm", 0)
else:
    mv = fn.new_v()                     # 先拷一份，别污染源变量
    fn.emit("mov", mv, ms)
    fn.emit("jcc", "ge", mv, ("imm", 0), l_neg)
    fn.emit("mov", mv, ("imm", 0))
    fn.emit("label", l_neg)
    ms = mv
```

然后才进 `if self.platform == "windows": Sleep(ms) / else: nanosleep(...)`。
这样 stage-0 的 PE 与 ELF **共用同一段钳位**，不会出现"修了一侧忘另一侧"。

### 3）夹具 `s87_sleep_negative`：用 `wall_ms` 量**实际**耗时

只打印布尔值区分不出"钳到 0"和"钳成某个大值"，所以夹具对每条负数睡眠
都取 `wall_ms()` 前后差并断言 `< 100 ms`；另有一条 `let x = -5; sleep_ms(x);
print(x)` 钉住"钳位不污染源变量"。正数只测 `sleep_ms(0)` 与 `sleep_ms(10)`
（CI 计时不被拉长）。夹具继承 CASES 的差分判据（stdout + rc 逐字节）。

## 验证

（本分支基于 v4.264；验收命令与结果见下。）

| 项 | 结果 |
|---|---|
| 冷编（stage-0 编新 qlmc，`-o build/impl/qlmc.exe`） | **PASS，4m59.2 s**，6,505,984 字节，md5 `0f33382a535055d7993ce7f794254cf4`，PE32+ AMD64（4 节） |
| **改前必红**：v4.264 基线 qlmc 编同一夹具跑 PE | **HANG（timeout 124）**，一行输出都没有 —— 夹具确实钉住了缺陷 |
| 新夹具 `s87_sleep_negative` 四格（stage-0/qlmc × PE/ELF） | **四格 stdout 逐字节相同**（36 字节，md5 `b713e21cb719c3ee47a6636bdcf920dd`，四格 rc 全 0）；单格总耗时 s0-PE 60 ms / q-PE 101 ms / s0-ELF 22 ms / q-ELF 22 ms（**都 < 1 s**，PE 含 wine 启停） |
| `python3 tests/qlmc_test.py --qlmc build/impl/qlmc.exe` | **PASS=215 FAIL=0**（基线 213 + 新用例 2 项；CASES 103 条） |
| `std/**/*.qma` 全量 `-lib`（冷编 qlmc，分母 71−1 `park_linux`） | **70 / 70 PASS** |
| `tests/selfhost/s*.qma` 全编（PE，冷编 qlmc） | 可执行夹具 80 个：**79 PASS + 1 按设计拒绝**（`s50_syscall` 是 ELF 专属 `syscall()`，PE 上两侧都编译期拒绝）；4 个无 `main` 的依赖模块跳过 |
| 自举不动点 `bootstrap_test.py --strict` | **PASS**：stage-1 292.6 s / stage-2 7.0 s / 等价 **79/79**（+1 组按平台跳过 `s50_syscall`）/ 错误路径干净退 2 / **不动点 stage-2 == stage-3** 9.0 s |
| 热链自洽（冷编前预验证）：hot(stage2) 编自己 → stage3 | **stage-2 == stage-3 逐字节相同**（md5 `ceb2089239de354b7685d1454781c8b6`） |
| 冷/热两链收敛（可复现性交叉核对） | `bootstrap_test` 的 stage-1 与本次冷编 `build/impl/qlmc.exe` **逐字节相同**（md5 `0f33382a…`）；热链 hot 与 bootstrap 的 stage-2/stage-3 **逐字节相同**（md5 `ceb20892…`）—— 两条独立构建路径收敛到同一个编译器 |
| 正数不回归：`sleep_ms(0/10/50/200)` 四格 | PASS（50 ms / 200 ms 实测分别 ≥ 40 / ≥ 180 ms 且远小于上限） |
| 文本门禁 `check_names` / `check_origin` / `check_cases` | PASS（84 夹具、80 可执行全被门禁引用）；`check_docs` 只剩 **VERSION 未对齐**（本分支按分工不动 `VERSION` / `qlm_cli.py`，主树合入时统一 bump） |

## 本版不修：正整数 `≥ 2^32` 的 `sleep_ms` 也是 PE/ELF 分叉（登记 ⑭）

**现象**：`sleep_ms(4294967296)`（2^32 毫秒 ≈ 49.7 天）

| 路径 | 行为 |
|---|---|
| stage-0 → PE / qlmc → PE | `Sleep` 收 DWORD，2^32 截断成 **0** → **立即返回** |
| stage-0 → ELF / qlmc → ELF | `nanosleep` 真睡 2^32 ms → **约 49.7 天后才醒**（实测 `timeout 5` 返回 124） |

**为什么不在本版**：根因与负数不同 —— 负数是被当成 `INFINITE`（符号解释），
这里是无符号截断；而且**修法要先定义"上限"语义**（钳到多少？"49 天"和
"立即返回"都是错的，正确做法大概是两侧统一钳到一个文档化上限，比如
`INT32_MAX` 毫秒）。那是**语言层语义决定**，和本版"负数钳到 0"不是同一个
决定，夹带会重蹈"一个版本定义两条语义"的覆辙。已由 Lead 登记到
`docs/07-gaps.md` §7.61 ⑭，单独排期。

**两侧一致的部分**：负数在本版之后四格一致（钳到 0）；`[0, 2^31-1]`
毫秒的正数四格一致（`Sleep(DWORD)` 与 `nanosleep` 都精确）。

## 环境口径

- 冷编与四格验证都在 Linux 容器（12 逻辑核）+ wine 上做；PE 产物的 stdout
  判据含 wine 启动开销（约 0.7 s），**sleep 时长本身用 `wall_ms()` 在程序内量**，
  不受启动税影响。
- 负数实测：修后 PE 进程总时长约 0.7 s（几乎全是 wine 启动/退出），
  ELF 约 15 ms；夹具里的 `< 100 ms` 断言只量 sleep 那一段。
- `wall_ms()` 在 PE 上是 QPC 换算的墙钟毫秒、ELF 上是 `clock_gettime`；
  两者都只用于"是否接近 0"的粗判（< 100 ms），不做精度断言。
