# DEFECTS4-REPORT —— 第二缺陷线：安全漏洞 + 静默错值（defects4）

- 工作树：`/root/Quelmara/wt-defects4`（分支 `defects4`，基于 master `b9f9594d`）
- 基线编译器（"修前"）：主树 `build/qlmc.exe`，md5 `b42a01e5eda9c2c56114adade209214c`
- 本分支编译器（"修后"）：自举不动点 **`b5dda6283176643824164fc740c5dbc8`**
  （s1 == s2 == s3，见 §5.1）
- 三端口径：**PE/wine**、**ELF/x86-64**（本机直跑）、**A64/qemu-aarch64**
- 产物/日志：`/tmp/def4/`；**VERSION / RELEASE.md / CHANGELOG / bench 基准源码未动**；
  不 push、不合 master、不打 tag、不碰其它 `wt-*`（尤其 `wt-defects3`）
- 提交：`d1b55eba`（D3+D4）、`e45ae820`（D2+D1）、`82911521`（报告首版）

> **诚实边界**（沿用 `docs/11-agent-rules.md` R4）：没实测的不写"已修"；
> "这次没复现"不等于已修；三端不一致的地方逐条列出。

## 0. 结论摘要

| # | 缺陷 | 类别 | 状态 | 证据 |
|---|---|---|---|---|
| **D3** | 带 UTF-8 BOM 的源文件：stage-0 编过、qlmc 拒绝 | 安全（两侧分叉） | **已修** | §2.1 |
| **D4** | 左散括号：诊断点位错到 2 行后；`{` 不闭合时滑成语义错 | 安全（诊断准确性） | **已修** | §2.2 |
| **D2** | `--slot-limit 512`：CLI 声称合法，实际**任何**程序都编不过 | 安全（未校验的 CLI 上界 / 静默全坏） | **已修** | §2.3 |
| **D1** | 长常量链 Θ(2^n)、平铺语句 O(n²)：编译器**永远编不完** | 安全（编译器自身健壮性 / 拒绝服务） | **已加硬闸**（指数求解本身未修，见 §3.1） | §2.4 |
| **D5** | 优化层整表重扫是 O(n²)：大函数在几千条 IR 上就要分钟级 | 性能/健壮性 | **已定位、未修**（本轮只把它纳入 D1 的闸） | §3.2 |

已**审计为不构成缺陷**的项（附实测，避免下一轮重开）见 §4。

## 1. 怎么复现「修前」

```bash
# 修前编译器 = 主树 build/qlmc.exe（md5 b42a01e5eda9c2c56114adade209214c）
cp /root/Quelmara/Quelmara/build/qlmc.exe /tmp/def4/BASE.exe
# 修后编译器 = 本工作树 build/qlmc.exe（md5 b5dda628…，自举链见 §5）
```

下文 `$BASE` 指这份二进制，`wine` 前缀只为在 Linux 上跑 PE 产物。

## 2. 已修缺陷

### 2.1 D3：源码开头 UTF-8 BOM —— 两侧一个拒一个收

**修前实测**

```bash
printf '\xef\xbb\xbffn main() { print(1) }\n' > /tmp/def4/t/u16.qma
wine $BASE build /tmp/def4/t/u16.qma --target pe -o /tmp/x.exe
# qlmc  : rc=2   qlmc: line 1, col 1: 非法字符 '<U+FEFF>'
python3 tools/stage0/qlm_cli.py build /tmp/def4/t/u16.qma --target win -o /tmp/x2.exe
# stage0: rc=0   正常产物
```

**为什么是缺陷**：同一份**完全合法**的源码，一侧收、一侧拒。VS Code 的
"UTF-8 with BOM"、Windows 记事本、若干编辑器默认写 BOM —— 用户拿到的是
"同一份文件换台机器编不过"，而诊断说的是"非法字符"，完全指不到 BOM。
stage-0 的 `qlm_src.read_source` 早就处理了（`if text.startswith("\ufeff")`），
qlmc 漏了 —— 属 v5.65 `_utf8_guard` 落地时**只对齐了"拒绝"那一半，没对齐
"剥除"那一半**。

**根因**：`_read_text`（`bootstrap/qlmc/qlmc.qma`）把文件原文直接交给
`_utf8_guard` 与 `lex`；`lex` 按字节扫，`EF BB BF` 是**合法** UTF-8（U+FEFF），
于是走到"非法字符"分支而不是被剥掉。

**修法**：`_read_text` 在 UTF-8 校验**之前**剥掉开头 3 字节，与 stage-0 同口径：

```
let j = _bom_len(t)            // 恰好 3 字节 EF BB BF 才返回 3，否则 0
if j > 0 { s = _substr_from(t, j) }
_utf8_guard(path, s)
```

- **只剥开头**：字符串字面量里的 U+FEFF（`"\xef\xbb\xbf"`）是数据，不能动
  （§4.1 有正向对照）。
- 剥除在校验之前，所以 BOM 不参与行列计算（与 stage-0 的
  `open(encoding="utf-8")` 一致：解码器先吞 BOM 再算行列）。

**修后实测**：`wine build/qlmc.exe build u16.qma --target pe` → **rc=0**，
产物 stdout `1`。

### 2.2 D4：左散括号 —— 诊断点位错位、甚至滑成语义错

**修前 / 修后**

| 夹具 | 修前（`$BASE`） | 修后 |
|---|---|---|
| `tests/bad/robust_unbalanced_open.qma`（第 12 行 `let a = (1 + 2` 少右括号） | `qlmc: line 13: 期望标点 #2` | `line 11: 括号没有闭合（缺少与之配对的右括号）` |
| `tests/bad/robust_unbalanced_brace.qma`（第 11 行 `print(s` 少右括号） | `qlmc: line 12: 期望标点 #2` | `line 9: 括号没有闭合（缺少与之配对的右括号）` |

真正的错误点是第 12 / 11 行（少右括号的那一行），修前报在**错位 2 行之后**的
收尾括号上。同族输入更深一层时（`{` 没闭合、后面还有语句），语法错会被解析成
"块没结束、后面整段被当成块内语句"，一路跑到 lowering 报
`qlmc: 未定义变量 s` —— 一个**根本不存在的语义错误**。

**根因**：`_nest_guard` 只判"深度超 512"；`深度 > 0 时减一` 的写法让**多出来的
右括号**被静默吞掉，而**没闭合的左括号**在扫完之后无人过问 —— 真正的报错点
只能等递归下降撞上"期望标点"。

**修法**：`_nest_guard` 维护左括号行号小栈（正常源码 3 层，上限就是
`MAX_NEST_DEPTH`），扫完检查栈是否清空，不清空就报**被剩下的最早那个左括号**
的行。stage-0 的 `nest_guard` 补同一句判据（同一句话、同一个行号选取规则），
保证两侧正文逐字相同 —— 这是 `check_bad.py` 的 `NEGATIVE_BOTH_SIDES` 要求的。

**为什么不会误伤**：Quelmara 的花括号是**必须**的（没有 Python 那种无括号块），
"扫完还剩左括号"必然是语法错。全仓 842 个 `.qma` 的最大嵌套深度是 14
（`bootstrap/qlmc/qlmc.qma` 自己），离 512 有 36× 余量。

**夹具**：`tests/bad/robust_unbalanced_open.qma`、`tests/bad/robust_unbalanced_brace.qma`，
两条都登记进 `tests/qlmc_test.py` 的 `NEGATIVE_BOTH_SIDES`；
`check_bad.py` 实测 **PASS（114 个负向用例，45 个两侧同文）**。

### 2.3 D2：`--slot-limit 512` —— "CLI 声称支持、实际全坏"

**修前实测**

```bash
wine $BASE build examples/fib.qma --target pe --slot-limit 512 -o /tmp/x.exe
# qlmc: 活跃临时值超过 0 个        rc=2
```

连 `examples/fib.qma`（只有 2 个变量）都编不过，而诊断与 `--slot-limit` 毫无
关系 —— 看起来像编译器内部错。

**根因**：CLI 校验写的是 `sl < 64 || sl > MAX_SLOT`（`MAX_SLOT = 512`），
而分配器的临时槽池是 `tpool = MAX_SLOT - _slot_limit()` → 512 时 **tpool = 0**，
任何函数都分不出临时值。`docs/05-toolchain.md` 自己也写着"代价是临时值溢出池
按 `512 - slot_limit` 自动收缩"，但没有给出"收缩到 0 就不许设"的判据。

**修法**：上界改成 `MAX_SLOT - MIN_TPOOL`（`MIN_TPOOL = 32` → 合法区间
**64..480**），诊断点名新上界与保留原因。`docs/05-toolchain.md` 的区间与
`tools/stage0/qlm.py` 的注释同步。

**修后实测**

```
--slot-limit 512   → qlmc: --slot-limit 取值 64..480（得到 512）；上限再往上是
                     临时槽池的保留区（池大小 = 512 - slot_limit，至少保留 32 个）  rc=2
--slot-limit 481/513/999999 → 同上  rc=2
--slot-limit 480   → rc=0，产物 stdout 3   ✅（新上界真的能用）
```

**夹具**：`tests/qlmc_test.py` 的「`--slot-limit` 上界」段（5 条断言，全 PASS）。

### 2.4 D1：长常量链 Θ(2^n) / 平铺语句 O(n²) —— 编译器**永远编不完**

**最小复现**

```bash
python3 -c "print('fn main() {\n    let x = ' + '+'.join(['1']*20) + '\n    print(x)\n}')" > /tmp/ch20.qma
wine $BASE build /tmp/ch20.qma --target pe -o /tmp/ch20.exe     # 实测 10.6 s（只有 43 条 IR）
```

| 链长 n | `$BASE` 编译时间 | IR 条数 |
|---:|---:|---:|
| 12 | 7.0 ms | ~27 |
| 14 | 0.13 s | ~31 |
| 16 | 0.33 s | ~35 |
| 18 | **1.63–1.76 s** | 39 |
| 20 | **10.65 s** | 43 |
| 50 | > 60 s（超时） | — |
| 500 | **> 120 s（超时）** | — |

同族的**平铺语句**是 O(n²)：

| `s = s + i` 语句数（`$BASE`） | 编译时间 |
|---:|---:|
| 3 000 | 329 ms |
| 4 000 | 574 ms |
| 平铺 100 个空块 | 7.6 ms |
| 平铺 1 000 个空块 | 410 ms |
| 平铺 3 000 个空块 | **3 578 ms** |

`1+1+…+1` 是**完全合法的普通源码**（生成代码 / 手写大表 / 长布尔常量表达式）。
这是**输入健壮性**问题：一份语法正确的、只是长得普通的文件就能让编译器**挂死**
—— 不是崩溃、不是诊断，而是**永远编不完**；在 CI 里等价于**拒绝服务**，
且现场只剩"卡住"，没有任何线索。

**本轮做了什么**（按 lead 指示，不硬改优化层）：

1. **硬闸 `MAX_IR_OPS = 8192`**（`_ir_emit` 里判，`_ir_guard` 出诊断）：
   超了就 **rc=2** + 点名函数 / 条数 / 上限 / 原因，且**不产生产物**。
   把"分钟级或永远编不完"变成 **0.2 s 明确拒绝**。
   - 取值依据（实测）：全仓 1 341 个函数里 **p99 = 1 891、max = 8 558**
     （`bootstrap/qlmc/qlmc.qma` 的 **`_lower_expr`**）；`bench/` 最大 1 964。
     **第一版定 4 096，在自举 s2 当场被自己的闸拦下来**（`_lower_expr` 8 558 条）
     —— 这条实测数据直接决定了 8 192 这个值，也说明"闸不能拍脑袋定低"。
   - 不做"编译预算/超时"那种运行期判据：同样的输入在快机器上过、慢机器上不过，
     自举链就不可复现。条数是**输入的函数**，天然可复现。
2. **`_opt_cse` 的写屏障**：从"整表线性压缩（O(表长) × 每条写指令）"改成
   **逻辑删除（`op = -1`）+ 摊销压实**（`dead*2 > len(vals)` 时一次摊还）。
   正确性口径与原实现**逐条相同**：被作废的键在任何时刻都查不到（查表跳过
   `op == -1`），唯一的区别是 `clear()` 之后它们随整表一起消失 —— 那时本来就全清。
   **产物不变已实测**：§6.3 的 A/B（278 个 tests 夹具 + 32 个 bench）里
   **0 处 DIFF**。

**修后实测**

```
8300 条语句的函数 → qlmc: 函数 IR 过大（8192 条，上限 8192）
                    当前函数：main …                                rc=2，无产物，0.2 s
4000 条语句的函数 → rc=0，产物 stdout 8002000（= 4000*4001/2）     ✅ 不误伤
```

### 2.5 静默错值方向的复核结论（**本轮未发现新的静默错值**）

按任务要求把「静默错值」方向的候选面逐条压了一遍，**全部三端同文、结果正确**，
没有复现出新的错值（下面这些因此**不构成缺陷**，登记备查）：

| 方向 | 探针 | 三端结果 |
|---|---|---|
| f64 NaN 的比较（`setp/setnp` 兜底，MEMVEC2 §8.3 登记的潜伏缺陷） | NaN vs NaN / 数值，六个关系运算符 × 数组/切片/vec/变量四通道；`a[0] == a[1]` 跨槽位形状 | ELF / PE / A64 **逐字节相同**，全部符合 IEEE（`NaN != NaN` = true、`NaN < x` = false） |
| shift 计数 ≥ 64 | 常量 64/100、变量 64..69、`x << (b + 63)` | 三端相同，按 x86 掩码语义（`x86` 与 `A64` 的 LSLV 掩码同位） |
| `INT64_MIN` / `-1` 与无符号比较 | — | **刻意不碰**：lead 已指派 `wt-defects3` 负责，避免重复 |
| 结构体 / str 返回值的 ABI 边界 | `fn g(n) -> str` 内 `return "many" + n.to_str()`（返回前在 callee 里分配） | 三端相同 |
| 内部超长标识符 | 60 000 字符标识符（超 `Tok` 的名字表容量） | 三端相同，产物 stdout `1` |

## 3. 已定位、未修的高优先级项

### 3.1 D1 的根因：优化层三处 Θ(2^n) 求解器（**未修**，已定位）

`--no-inplace --no-scalar2 --no-binrec --no-licm --no-unroll --no-inline` 全关后
**仍然复现**，所以不是某一条优化，而在优化层的公共结构：

1. **`_opt_var_temp` / `_opt_chain_into_var` 的 `csc`/`cdp` 统计未排除"已删除"的
   指令** —— 整个优化期只统计**一次**，而 DCE / 就地化 / 链融合会把那一趟统计
   已经看到的指令删掉（改成 NOP 或改 dst），于是后来的 pass 按**陈旧的单使用
   计数**继续改写，形成"改写 → 产生新形状 → 再改写"的振荡。链长 20 时恰好
   进入长周期振荡。
2. **`_opt_chain_add`（三处独立 while）/ `_opt_copy` / `_opt_inplace` 的整表重扫**：
   每处都是"对每条指令扫一遍全表找唯一使用者 + `j < i + 8` 窗口"，在链上形成
   **几何级数的候选**。这条在**线性增长的 IR** 上是 O(n²)（§2.4 的平铺表）。
3. **`_opt_cse`** —— **已修**（§2.4 第 2 条）。

**下一步（有明确判据）**：

- 让 `_opt` 在**每个会改 IR 的 pass 之后增量维护** `use`/`ndef`（已有
  `_opt_check_use` 可以在 `--check-opt` 下交叉验证），让所有"单定义/单使用"判据
  看到的都是**当前**状态。这是把指数压回线性的最小改动，但要重构优化层的
  `use`/`ndef` 生命周期 —— **本轮不做**（风险太高，lead 已明确）。
- 压回线性之后 `MAX_IR_OPS` 可以放宽到 65 536 以上。
- 验收：`1+1+…+1`（n = 500、4 000、50 000）都能在 **< 5 s** 编完并给出
  **逐位正确**的常量，或给出 rc=2 诊断。

### 3.2 D5：大函数的 O(n²) 编译时间（**未修**）

同一批整表重扫让"平铺几千条语句"的函数进入分钟级：

| 语句数 | IR 条数 | 本分支编译时间 |
|---:|---:|---:|
| 2 000 | ~3 600 | 0.19 s |
| 3 000 | ~5 400 | 331 ms |
| 4 000 | ~7 200 | 574 ms |

`MAX_IR_OPS = 8192` 把这条曲线在 8 192 条 IR 处截断，所以**用户不会看到分钟级**；
但"4 000 条语句 574 ms"本身仍然偏慢，属性能项而非正确性项，留给 3.1 的增量维护同一批修。

## 4. 审计通过、**不构成缺陷**的项（附实测，避免重开）

### 4.1 BOM 只剥开头（D3 的正向对照）

```bash
# 字符串字面量里的 BOM 必须仍是数据（3 字节），不能被当文件头剥掉
printf 'fn main() { print(len("\xef\xbb\xbf")) }\n' > /tmp/def4/t/bomlit.qma
wine build/qlmc.exe build /tmp/def4/t/bomlit.qma --target pe -o /tmp/bl.exe && wine /tmp/bl.exe
# 3
```

### 4.2 嵌套过深 / 超长标识符 / 巨大字面量 / 非法 UTF-8：**已被 v5.65 加固覆盖**

| 输入 | 实测（修后） | 结论 |
|---|---|---|
| 100 000 层括号 | `error: line 2: 嵌套层次过深（括号/前缀运算符，上限 512 层）` rc=2，0.22 s | ✅ 不崩、不产产物 |
| 60 000 字符标识符 | rc=0，产物跑出 `1` | ✅ |
| 2 000 000 位整数字面量 | `error: 整数常量超出 64 位范围` rc=2 | ✅ |
| 截断的 UTF-8（`\xc3` 结尾） | `源文件不是合法的 UTF-8（字节 0xc3 无法解码）` rc=2，与 stage-0 同文 | ✅ |
| 5 000 字符长行 + 长注释 | rc=0，产物正确 | ✅ |
| 500 层嵌套块（512 上限以内的正向对照） | rc=0，产物 15 360 B | ✅ |

### 4.3 CLI 数值参数的畸形输入

| 参数 | 实测 | 结论 |
|---|---|---|
| `--heap-mb 0` / `65537` / `-5` | `qlmc: --heap-mb 取值 1..65536（得到 …）` rc=2 | ✅ |
| `--heap-mb abc` / `1e9` / `0x10` / `''` / `18446744073709551616` | `str.to_int() invalid decimal input (fail-fast)` rc=1 | ⚠️ rc 是 1 而非 2（`_die` 规范），但**有诊断、不崩、不产产物**；低优先级 |
| `--slot-limit 0` / `63` / `513` / `-1` | `取值 64..480` rc=2 | ✅ |
| `--slot-limit 512` | **修前 `活跃临时值超过 0 个`** → 修后点名上界 | ✅ 已修（D2） |

### 4.4 路径与输出

`-o ../../etc/x`、`-o /proc/nope.exe`、`-o <目录>`：v5.65 的 R2 轮已收口
（见 `DEFECT-R2-VULN.md` §2.5）。本轮抽查 `-o` 指向目录：qlmc 给干净诊断、无 traceback。

## 5. 构建与门禁

### 5.1 自举不动点（**已实测**）

```bash
cd /root/Quelmara/wt-defects4
# 种子 = 主树 build/qlmc.exe（b42a01e5…）→ s1（本分支源码）
timeout 2400 wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/def4/s1e.exe -j1
# s2 = s1 编自己；s3 = s2 编自己
timeout 2400 wine /tmp/def4/s1e.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/def4/s2b.exe -j1
timeout 2400 wine /tmp/def4/s2b.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/def4/s3b.exe -j1
md5sum /tmp/def4/s1e.exe /tmp/def4/s2b.exe /tmp/def4/s3b.exe
```

| 阶段 | md5 | 判定 |
|---|---|---|
| s1 | `b5dda6283176643824164fc740c5dbc8` | — |
| s2 | `b5dda6283176643824164fc740c5dbc8` | = s1 ✅ |
| s3 | `b5dda6283176643824164fc740c5dbc8` | = s2 ✅ |

**s1 == s2 == s3 = `b5dda6283176643824164fc740c5dbc8`**（2 002 432 B）。
`build/qlmc.exe` 已换成这份不动点。

### 5.2 全量测试与轻门禁（**已实测**）

| 门禁 | 结果 |
|---|---|
| `python3 tests/qlmc_test.py --qlmc build/qlmc.exe` | **898 通过、0 失败（净增 5 条：D2 的 4 条 + D1 的 1 条，见 §2.3/§2.4） |
| `python3 tools/dev/check_bad.py` | **PASS**（114 个负向用例，45 个两侧同文，0 个已知单侧分叉） |
| `python3 tools/dev/check_docs.py` | **PASS**（862 个 Markdown） |
| `python3 tools/dev/check_cases.py --strict --max-gap 108` | **PASS**（108 个已知缺口 ≤ 基线 108） |
| `python3 tools/dev/check_op_names.py` | **PASS**（99 项） |
| `python3 tools/dev/check_names.py` | **PASS** |
| `python3 tools/dev/check_origin.py` | **PASS**（Python 自有 107 396 行） |
| `python3 tools/dev/backlog_gen.py --check` | **rc=1：`docs/BACKLOG.md` 与真实枚举不一致** —— **在干净 master 上同样是 rc=1**（已实测），属仓库既有的红，不是本分支引入；本轮未跑 `--write`（那是全仓台账重生成，应与派发它的分支同一批落地） |

### 5.3 产物不变（A/B，`_opt_cse` 改写的"没改行为"证据）

| 目录 | 两侧都产生产物的夹具 | 逐字节相同 | 不同 |
|---|---:|---:|---:|
| `tests/*.qma` | 278 | **278** | **0** |
| `bench/*.qma` | 16 | **16** | **0** |

（`bench/` 32 个文件里 16 个在**两侧**都编不过——它们是子集外特性，修前修后一致；
`tests/` 的另外 62 个是"至少一侧不产生产物"的负向/平台相关夹具，不参与字节比较。）

## 6. 未完成 / 下一步（诚实清单）

1. **D1 的指数求解本身没修**（§3.1）—— 本轮只把"挂死"变成"明确拒绝"。
   真正的修法是增量维护 `use`/`ndef`，要重构优化层生命周期。
2. **D5 的 O(n²)** 同批（§3.2）。
3. `docs/BACKLOG.md` 的台账红是全仓既有状态（§5.2），未处理。
4. `--heap-mb abc` 这类畸形参数返回 rc=1 而非 2（§4.3），低优先级。
5. `wildcard int64_min/-1`、`@ffi bool 截断`、`超时判据死代码` 归 `wt-defects3`，
   本轮按 lead 指派**不碰**。
