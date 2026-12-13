# v5.15 — `check_cases` 棘轮版（51 条自测）+ qlmc 去 Win32 方案

- 日期：2026-12-14

## 一、`check_cases` 取优合并（替代 v5.14 的第一版）

v5.14 先合了一版（`--report`，15 条自测）。本版合入更完整的实现并取优：

| 项 | v5.14 | **v5.15** |
|---|---|---|
| `--self-test` | 15 条 | **51 条（15+ 类）** |
| CI 门禁 | `--report`（只报不红） | **`--strict --max-gap 205`（棘轮，只拦新增）** |
| 本地严格模式 | `--strict` rc=1 | 保留，并按原因分组列出 205 个缺口 |

**棘轮是关键**：`--strict --max-gap N` 让 CI **绿**（只拦新增缺口），
而本地 `--strict` 仍 rc=1 并给出完整清单。**既不假绿，也不让历史缺口挡住新提交。**

## 二、修前真实覆盖（精确到原因）

旧 `check_cases --strict` 打印 **`差分档覆盖：110 / 110` + PASS**。

**真实值**：selfhost **103/110**；全仓（含根 `tests/*.qma`）**134/339 = 39.5%**。

旧 110 里混入了：
- `CASES` 的 **3 个三元组** `s112/s113/s114`（第三元素是 qlmc 期望 stdout，**不是差分**）
- **4 个非 `CASES` selfhost**（`s42`/`s89`/`s110` qlmc-only；`s50` **仅靠 qlmc_test 注释文本被 substring 命中**）

## 三、修后分布

根 `tests/*.qma` **231 个纳入扫描**（此前可见 0，可见总数 **114 → 345**）：

| 覆盖状态 | 数量 |
|---|---:|
| 已注册（`CASES` 二元组真差分） | **31** |
| 已有夹具未注册 | **200**（直接可差分 147 + 需平台 53） |
| 无夹具 | 0 |
| 依赖模块 | 2 |

全仓：可执行 **339**，真差分 **134（39.5%）**；已引用未差分 **191**；零引用 **14**。

`--strict` 判红 **205** 个真实缺口，**按原因分组**：
`both 8 / stage0-win 123 / stage0-shell 10 / stage0-mixed 33 / qlmc 14 / other 3 / zero 14`

**已证明"真差分 ∩ strict 失败 = 0"**：136 个 `CASES` 二元组里作用域内 134 个全绿。

## 四、`--self-test` 51 条，覆盖 15+ 类关键回归

- `case_selfcheck` / `case_selfcheck_to` / `case_output` / `build()` **只算 stage-0，不算差分**（P0 本体）
- `CASES` 二元组 vs 三元组（三元组必须判 qlmc-only）
- `os.path.join` 拆路径、元组循环、**裸基名**、动态 `Path` 都能识别
- **注释/docstring 不算引用**；`t2 ≠ t27_str`、`t1 ≠ t10/t11` 精确路径
- `--report` 有缺口仍 exit 0；`--strict` exit 1；`--strict --max-gap N` 棘轮；`report+strict` exit 2
- 平台模式与 `backlog_gen.PLATFORM` **同源**；`HELPER_OK` 自检

## 五、文档与 CI

- `05-toolchain.md`：§5.1 夹具计数（231 顶层/228 子目录/bad 77 单文件、91 递归）、
  §5.2 `qlmc_test` 139 条、§5.3 check_cases 门禁行、§6 CI 四个 job（**补 `elfdiff`**）、§7 本地循环
- `08-handoff.md` §7.5 记录 P0；**§7.6 修正"elf_diff 无调用点"的过期断言**（v4.271 起 CI `elfdiff` job 在跑）
- `BACKLOG.md` §4.1/§8/§8.1：根 231 反查命令改 `check_cases --report -v`；P0 行转 ✅
- `backlog_gen.py` 同步，**防下次 `--write` 把手改回滚**
- `ci.yml`：两个 job 改 `--self-test` + `--strict --max-gap 205`

## 六、qlmc 去 Win32 方案

`docs/handoff/ELF-HOST-PORTABILITY-PLAN.md`（393 行）—— **M1 只需 3 个函数 / 10 个调用点 / 净 −105/+55 行，4–7 人日（中位 5）**。

**纠正 P4 一处事实**：第一个撞墙的不是文件 I/O，是 **`_die`**（槽 43 = `_GetCurrentProcess`）。

另外它证明了一批"已可移植、不要动"的东西（内存 mmap 分支、时间分派、控制台、线程、`file_exists`），
**这些负面证据让改动面从"看起来很多"缩小到 10 个调用点。**

### 重估

`P4` 的 44–68 应上修 **+1~+5 / +2.5~+8** ⇒ **A64 约 45–73 / 47–76 人日**。

### 三个风险

1. 第一个 ELF qlmc 由谁产出（stage-0 `--target native` 直出？退路是 PE+Wine 一次）
2. ELF 自举不动点 / `-j` 确定性（PE 侧才在 v4.323 收口，ELF 从未验证）
3. **8 MB 主栈**（PE 显式 16 MB，ELF 吃 `ulimit -s` 默认 8 MB，qlmc 编自己的递归深度没量过）
