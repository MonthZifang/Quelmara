# DEFECTS4-REPORT —— 第二缺陷线：安全漏洞 + 静默错值（defects4）

- 工作树：`/root/Quelmara/wt-defects4`（分支 `defects4`，基于 master `b9f9594d`）
- 基线编译器（"修前"）：主树 `build/qlmc.exe`，md5 `b42a01e5eda9c2c56114adade209214c`
- 三端口径：**PE/wine**、**ELF/x86-64**（本机直跑）、**A64/qemu-aarch64**
- 产物/日志：`/tmp/def4/`；**VERSION / RELEASE.md / CHANGELOG / bench 基准源码未动**；
  不 push、不合 master、不打 tag、不碰其它 `wt-*`（尤其 `wt-defects3`）
- 提交：`a6a0ea98`（D3+D4，见 §2）

> **诚实边界**（沿用 `docs/11-agent-rules.md` R4）：没实测的不写"已修"；
> "这次没复现"不等于已修；三端不一致的地方逐条列出。

## 0. 结论摘要

| # | 缺陷 | 类别 | 状态 | 证据 |
|---|---|---|---|---|
| **D3** | 带 UTF-8 BOM 的源文件：stage-0 编过、qlmc 拒绝 | 安全（两侧分叉 / 坏数据被拒一侧拒） | **已修** | §2.1 |
| **D4** | 左散括号：诊断点位错到 2 行后；`{` 不闭合时滑成语义错 | 安全（诊断准确性） | **已修** | §2.2 |
| **D1** | 长常量链 `1+1+…+1` 与嵌套空块：编译时间 **Θ(2^n) / O(n²)**，穷举求解器（baseline 500 项链 >120 s 编不完） | 安全（编译器自身健壮性：挂死） | **修中**（CSE 写屏障已改成摊销 O(1)，另两处求解器已定位，见 §3.1） | §3.1 |
| **D2** | `--slot-limit 512` 时临时槽池 = 0，任何程序都报「活跃临时值超过 0 个」 | 安全（未校验的 CLI 上界） | **已定位、未修** | §3.2 |

已**审计为不构成缺陷**的项（附实测，避免下一轮重开）见 §4。

## 1. 怎么复现「修前」

```bash
# 修前编译器 = 主树 build/qlmc.exe（md5 b42a01e5eda9c2c56114adade209214c）
cp /root/Quelmara/Quelmara/build/qlmc.exe /tmp/def4/BASE.exe
# 修后编译器 = 本工作树 build/qlmc.exe（自举链见 §5）
```

下文 `$BASE` 指这份二进制，`wine` 前缀只为在 Linux 上跑 PE 产物。

## 2. 已修缺陷

### 2.1 D3：源码开头 UTF-8 BOM —— 两侧一个拒一个收

**症状**（实测）

```bash
printf '\xef\xbb\xbffn main() { print(1) }\n' > /tmp/def4/t/u16.qma
wine $BASE build /tmp/def4/t/u16.qma --target pe -o /tmp/x.exe
# 修前 qlmc  : rc=2   qlmc: line 1, col 1: 非法字符 '<U+FEFF>'
python3 tools/stage0/qlm_cli.py build /tmp/def4/t/u16.qma --target win -o /tmp/x2.exe
# 修前 stage0: rc=0   正常产物
```

**为什么是缺陷**：同一份**完全合法**的源码，一侧收、一侧拒。VS Code 的
"UTF-8 with BOM"、Windows 记事本、若干编辑器默认写 BOM —— 用户拿到的是
"同一份文件换台机器编不过"，而且诊断说的是"非法字符"，完全指不到 BOM。
stage-0 的 `qlm_src.read_source` 早就处理了（`if text.startswith("\ufeff")`），
qlmc 漏了 —— 属 v5.65 `_utf8_guard` 落地时**只对齐了"拒绝"那一半，没对齐"剥除"那一半**。

**根因**：`_read_text`（`bootstrap/qlmc/qlmc.qma`）把文件原文直接交给 `_utf8_guard`
与 `lex`；`lex` 按字节扫，`0xEF 0xBB 0xBF` 是合法 UTF-8（U+FEFF），于是走到
"非法字符"分支而不是被剥掉。

**修法**：`_read_text` 在 UTF-8 校验**之前**剥掉开头 3 字节，与 stage-0 同口径：

```
let j = _bom_len(t)            // 恰好 3 字节 EF BB BF 才返回 3，否则 0
if j > 0 { s = _substr_from(t, j) }
_utf8_guard(path, s)
```

- **只剥开头**：字符串字面量里的 U+FEFF（`"\xef\xbb\xbf"`）是数据，不能动；
  §4.1 有正向对照。
- 剥除在校验之前，所以 BOM 不参与行列计算（与 stage-0 的
  `open(encoding="utf-8")` 行为一致：解码器先吞 BOM 再算行列）。

**修后实测**

```bash
wine build/qlmc.exe build /tmp/def4/t/u16.qma --target pe -o /tmp/x.exe   # rc=0，产物 stdout = 1
```

### 2.2 D4：左散括号 —— 诊断点位错位、甚至滑成语义错

**症状**（实测，两个夹具）

| 输入 | 修前（`$BASE`） | 修后 |
|---|---|---|
| `tests/bad/robust_unbalanced_open.qma`（`let a = (1 + 2` 少右括号） | `qlmc: line 13: 期望标点 #2` | `line 11: 括号没有闭合（缺少与之配对的右括号）` |
| `tests/bad/robust_unbalanced_brace.qma`（`print(s` 少右括号） | `qlmc: line 12: 期望标点 #2` | `line 9: 括号没有闭合（缺少与之配对的右括号）` |

真正的错误点分别是第 12 行与第 11 行（少右括号的那一行），修前报在**错位 2 行之后**
的收尾括号上。同族输入更深一层时（`{` 没闭合、后面还有语句），语法错会被解析成
"块没结束、后面整段被当成块内语句"，于是一路跑到 lowering 报出
`qlmc: 未定义变量 s` —— 一个**根本不存在的语义错误**。

**根因**：嵌套守卫 `_nest_guard` 只判"深度超 512"，`深度 > 0 时减一` 的写法让
**多出来的右括号**被静默吞掉、而**没闭合的左括号**在扫完之后无人过问；
真正的报错点只能等递归下降撞上"期望标点"。

**修法**：`_nest_guard` 维护左括号行号小栈（正常源码 3 层，上限就是
`MAX_NEST_DEPTH`），扫完检查"栈是否清空"，不清空就报**被剩下的最早那个左括号**的行。
stage-0 的 `nest_guard` 补同一句判据（同一句话、同一个行号选取规则），保证两侧
正文逐字相同 —— 这是 `check_bad.py` 的 `NEGATIVE_BOTH_SIDES` 不变量要求的。

**为什么不会误伤**：Quelmara 的花括号是**必须**的（没有 Python 那种无括号块），
所以"扫完还剩左括号"必然是语法错。全仓 842 个 `.qma` 的最大嵌套深度是 14
（`bootstrap/qlmc/qlmc.qma` 自己），离 512 有 36× 余量。

**夹具**

- `tests/bad/robust_unbalanced_open.qma`
- `tests/bad/robust_unbalanced_brace.qma`
- 两条都已登记 `tests/qlmc_test.py` 的 `NEGATIVE_BOTH_SIDES`
  （两侧 rc 按各自惯例 1/2，去掉 CLI 前缀后正文逐字相同）

## 3. 已定位、未完成的高优先级项

### 3.1 D1：长常量链 / 嵌套空块的**指数级**编译时间（编译器挂死）

**最小复现**

```bash
python3 -c "print('fn main() {\n    let x = ' + '+'.join(['1']*20) + '\n    print(x)\n}')" > /tmp/ch20.qma
wine $BASE build /tmp/ch20.qma --target pe -o /tmp/ch20.exe     # 实测 10.6 s
```

| 链长 n | `$BASE` 编译时间 | 备注 |
|---:|---:|---|
| 12 | 7.0 ms | |
| 14 | 0.13 s | |
| 16 | 0.33 s | |
| 18 | **1.63–1.76 s** | |
| 20 | **10.65 s** | |
| 50 | > 60 s（超时） | |
| 500 | **> 120 s（超时）** | |
| 4 000 | **> 120 s（超时）** | |
| 50 000 | （同为 `1+1+…`，与上同） | |

`1+1+…+1` 是**完全合法的普通源码**（生成代码 / 手写大表 / 长布尔常量表达式都会这样写）。
这是**输入健壮性**问题：一份语法完全正确的、只是长得普通的文件就能让编译器挂死
（不是崩溃、不是诊断，而是**永远编不完**）。同族的 `if 1 { }` 平铺嵌套块实测：

| 空块数 n | `$BASE` 编译时间 |
|---:|---:|
| 100 | 7.6 ms |
| 300 | 42 ms |
| 1 000 | 410 ms |
| 3 000 | **3 578 ms** |

即 **O(n²)**。100 000 块跑满 5 分钟超时。

**为什么是安全类**：编译器是 CI 与发布链上的必过关卡；一份合法输入让它挂死，
等价于**拒绝服务**——而且现场只剩"卡住"，没有任何诊断。

**已定位的三个 Θ(2^n) 求解器**（都在优化层，`--no-inplace --no-scalar2 --no-binrec
--no-licm --no-unroll` 全关后仍然复现，所以不是某一条优化）：

1. **`_opt_cse` 的写屏障**（`for k*4+3 < len(keys)` 线性压缩整表）—— **已修**
   成"逻辑删除（`op=-1`）+ 摊销压实（dead*2 > len(vals) 时一次摊还）"，
   正确性口径与原实现逐条相同（被作废的键在任何时刻都查不到）。
   这一处与指数无关但同样 O(n²)，是后面两处的地基。
2. **`_opt_var_temp` / `_opt_chain_into_var` 的 `csc`/`cdp` 统计未排除"已删除"的
   指令** —— 整个优化期只统计**一次**，而 DCE/就地化/链融合会把那一趟统计
   已经看到的指令删掉（改成 NOP 或改 dst），于是后来的 pass 按**陈旧的单使用
   计数**继续改写，导致"改写→产生新形状→再改写"来回振荡。链长 20 时恰好进入
   长周期振荡。**未修**。
3. **同一批 pass 的"整表重扫"**：`_opt_chain_add`（三处独立 while）、`_opt_copy`、
   `_opt_inplace` 都是"对每条指令扫一遍全表找唯一使用者 + `j < i + 8` 窗口"，
   在链上形成**几何级数的候选**。**未修**。

**下一步（有明确判据）**：

- 在 `_opt` 的每个会改 IR 的 pass 之后**增量维护** `use`/`ndef`（已有
  `_opt_check_use` 可以在 `--check-opt` 下交叉验证），让所有"单定义/单使用"
  判据看到的都是**当前**状态；这是把指数压回线性的最小改动。
- 压回线性之后，再加一条 `MAX_IR_OPS`（或"编译预算"）硬闸：超了就 `rc=2` +
  点名"函数太大 / 表达式太深"，**而不是挂死**。判据口径参考 v5.65 的
  `MAX_NEST_DEPTH`（在递归下降之前判，不碰 parser 结构）。
- 验收：`1+1+…+1`（n=4 000、50 000）与 100 000 层平铺空块都能在 **< 5 s**
  编完并给出**逐位正确**的常量（`4000` / `50000` / `1`），或给出 rc=2 诊断。

### 3.2 D2：`--slot-limit 512` 是"合法取值但必然失败"

```bash
wine $BASE build examples/fib.qma --target pe --slot-limit 512 -o /tmp/x.exe
# qlmc: 活跃临时值超过 0 个     rc=2
```

**根因**：CLI 校验写的是 `sl < 64 || sl > MAX_SLOT`（`MAX_SLOT = 512`），
而分配器的临时槽池是 `tpool = MAX_SLOT - _slot_limit()` → 512 时 **tpool = 0**，
任何函数都分不出临时值。实测 `examples/fib.qma`（只有 2 个变量）都直接红。
`docs/05-toolchain.md:1343` 自己也写着"调大它可以少拆函数；代价是临时值溢出池
按 `512 - slot_limit` 自动收缩"，但没有给出"收缩到 0 就不许设"的判据。

**修法（下一步）**：上界改成 `MAX_SLOT - MIN_TPOOL`（建议 `MIN_TPOOL = 32`），
诊断正文写"`--slot-limit` 取值 64..480（给临时槽池留 ≥32 个）"，并把
`[build] slot_limit` 的文档表格同步。**没修的原因**：它牵动 `check_frame_slots.py`
与 `Quelmara.toml` 的文档口径，属"配置契约"改动，需要与文档/门禁同一批落地。

## 4. 审计通过、**不构成缺陷**的项（附实测，避免重开）

### 4.1 BOM 只剥开头（正向对照，D3 的边界）

```bash
# 字符串字面量里的 BOM 必须仍是数据（3 字节），不能被当文件头剥掉
printf 'fn main() { print(len("\xef\xbb\xbf")) }\n' > /tmp/def4/t/bomlit.qma
wine build/qlmc.exe build /tmp/def4/t/bomlit.qma --target pe -o /tmp/bl.exe && wine /tmp/bl.exe   # 3
```

### 4.2 嵌套过深 / 超长标识符 / 巨大字面量 / 非法 UTF-8：**已被 v5.65 加固覆盖**

| 输入 | 实测（`$BASE`） | 结论 |
|---|---|---|
| 100 000 层括号 | `error: line 2: 嵌套层次过深（括号/前缀运算符，上限 512 层）` rc=2，0.22 s | ✅ 不崩、不产产物 |
| 60 000 字符标识符 | rc=0，产物跑出 `1` | ✅ |
| 2 000 000 位整数字面量 | `error: 整数常量超出 64 位范围` rc=2 | ✅ |
| 截断的 UTF-8（`\xc3` 结尾） | `源文件不是合法的 UTF-8（字节 0xc3 无法解码）` rc=2，与 stage-0 同文 | ✅ |
| 5 000 字符长行 + 长注释 | rc=0，产物正确 | ✅ |

### 4.3 `--heap-mb` / `--slot-limit` 的越界与畸形参数

| 参数 | 实测 | 结论 |
|---|---|---|
| `--heap-mb abc` / `1e9` / `0x10` / `''` / `18446744073709551616` | `str.to_int() invalid decimal input (fail-fast)` rc=1 | ⚠️ rc 是 1 而不是 2（`_die` 规范），但**有诊断、不崩、不产产物**；低优先级 |
| `--heap-mb 0` / `65537` / `-5` | `qlmc: --heap-mb 取值 1..65536（得到 …）` rc=2 | ✅ |
| `--heap-mb 16\n` / `16 ` / ` 16` | rc=0（clamp 语义） | 见 4.4 |
| `--slot-limit 0` / `63` / `513` / `-1` | `取值 64..512` rc=2 | ✅ |
| `--slot-limit 512` | **`活跃临时值超过 0 个` rc=2** | ❌ 见 §3.2 D2 |

### 4.4 路径与输出

`-o ../../etc/x`、`-o /proc/nope.exe`、`-o <目录>` 在 v5.65 的 R2 轮已收口
（见 `DEFECT-R2-VULN.md` §2.5，stage-0 由 traceback 改成一条诊断）。
本轮抽查 `-o` 指向目录：qlmc 给干净诊断、无 traceback。

## 5. 构建与门禁

### 5.1 自举链（D3/D4 修复后）

```bash
cd /root/Quelmara/wt-defects4
timeout 2400 wine build/qlmc.exe build bootstrap/qlmc/qlmc.qma --target win -o /tmp/def4/s1.exe
```

阶段一（含 D3/D4，**CSE 写屏障改动之前**）：

| 阶段 | md5 | 大小 |
|---|---|---|
| s1（种子 → 新源码） | `24796882b037a97dfc369af91657cc3e` | 1 999 360 B |

加上 CSE 写屏障改动后的 s1：`458dc83873c2f90cde051c944c8a60d9`（1 999 872 B）——
**自举不动点（s1 == s2 == s3）与全量 `qlmc_test.py` 在 §6 补**。

### 5.2 已跑的门禁

| 门禁 | 结果 |
|---|---|
| `tests/bad/robust_unbalanced_*.qma` 两侧正文逐字相同 | ✅（`line 11` / `line 9`，各三条） |
| 500 层嵌套块（`MAX_NEST_DEPTH` 以内的正向对照） | ✅ rc=0，产物 15 360 B |
| 60 000 字符标识符（新编译器） | ✅ rc=0，产物 stdout `1` |

## 6. 待补（本轮未完成）

- 自举 s1/s2/s3 三方 md5（§5.1）
- `tests/qlmc_test.py --qlmc build/qlmc.exe` 全量 PASS/FAIL
- 轻门禁：`check_docs` / `check_cases --strict` / `backlog_gen --check` /
  `check_op_names` / `check_names` / `check_origin` / `check_bad`
- D1（§3.1）的增量 `use`/`ndef` 维护 + `MAX_IR_OPS` 闸
- D2（§3.2）的 `--slot-limit` 上界
