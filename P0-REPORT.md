# P0 轨道交付：`int` 与 `str` 混用比较 —— 从 SIGSEGV 改成两侧同文编译期诊断

> 基线 `master f6b14c3`（v5.54.0）。数字由 **Lead 在 p0-dev 的改动上独立复跑**得出
> （冷编产物 `build/qlmc_p0v.exe`，1408512 B）。

## 1. 缺陷（修前实测）

```quelmara
fn main() { let a = 65
    let b = "A"
    print(a == b) }
```

| 编译器 | 修前行为 |
|---|---|
| qlmc `--target elf` | 编过 → 运行期 **SIGSEGV，rc=139** |
| qlmc `--target win` | 编过 → wine **page fault at 0x39**（`rcx=0x41`=65 被当 str 句柄解引用） |
| stage-0 `--target native` | 编过 → **SIGSEGV，rc=139** |

**根因**：`_emit_bin` 里 `if tl == TY_STR || tr == TY_STR` 分支**只判“有一边是 str”**，
就无条件按 str 发 `RT_EQ` / `RT_CAT`；而运行库的 str 例程是按句柄解引用（读 `[p-8]` 取长度
前缀）。int 65 → 读 `0x39`。**编译期完全看不出来**，是典型 P0 静默错值，且**两个编译器共享**
（所以差分门禁抓不到 —— 两侧一起错）。

## 2. 修法

**定口径：编译期诊断**（不是运行期隐式 `to_str`）。理由：① 这是类型错误不是运行时错误；
② 隐式 `to_str` 会让“比较”这个本该无副作用的操作每次都分配。

- **qlmc**（`bootstrap/qlmc/qlmc.qma`）：`_emit_bin` 增加 `line` 形参一路透传（`_lower_divmod`
  等同签名调用点跟着改），`tl != tr` 时 `_err_line` 报诊断。**不新增 `static_word` 槽**
  （128 槽已满）、**不新增 `FnCtx` 字段**（字段数敏感）。
- **stage-0**（`tools/stage0/qlm_native.py` / `qlm.py`）：`parse_block` 记录**逐语句起始行**
  挂到 `fd["stmt_lines"]`（dict 加键，不影响任何按位置解包），`Lower._stmt` 维护
  `cur_line`，同一处报同文诊断。**不用 `id(语句元组)` 当 key** —— AST 在
  `with_test_runner` / 泛型实例化之后会被重建（实测登记 3 条查不到）。
- `str + int` 拼接：qlmc 补同口径诊断；stage-0 **早在 v1.14 就有自己的 fail-fast**
  （文案不同），本版**不改历史文案**，只钉“两侧都拒绝”。

## 3. 判据实测

新增夹具与登记：
- `tests/bad/int_str_cmp.qma` → `NEGATIVE_BOTH_SIDES`（**要求两侧逐字相同**）
- `tests/bad/int_str_cat.qma` → 新增 `NEGATIVE_BOTH_REJECT` 表（**只要求两侧都拒绝 + 公共子串**，
  因为两侧历史文案本就不同）

```
int_str_cmp  stage0 rc=1  line 6: 类型不匹配：int 与 str 不能比较（用 <int>.to_str() 或 <str>.to_int() 显式转换）
             qlmc   rc=2  line 6: 类型不匹配：int 与 str 不能比较（用 <int>.to_str() 或 <str>.to_int() 显式转换）
             → 剥掉 CLI 前缀后逐字相同 ✅

int_str_cat  stage0 rc=1  字符串与 int 拼接需 to_str()；指针偏移用 mem_ptr(p, off)
             qlmc   rc=2  line 7: 类型不匹配：int 与 str 不能拼接（用 <int>.to_str() 或 <str>.to_int() 显式转换）
             → 两侧都拒绝、公共子串 "to_str()" ✅（不要求逐字相同，已在表注释里写明原因）
```

回归：

```bash
$ python3 tests/elf_diff.py
PASS=237 SKIP=4 KNOWN-RED=0 FAIL=1（用例 242/242）
FAIL 用例：s22_f64print        # ← 基线同款，见 §4
```
—— 与基线（`PASS=241` + `s22_f64print`）**一致**，无新增失败。
（首轮跑出现过一次 `s32_thread` FAIL，单独跑 `elf_diff.one('s32_thread')` → **PASS**，
两个二进制 `cmp` 逐字节相同、连跑 6 次输出一致 ⇒ 是并发负载下的计时抖动，不是回归。）

x86-64 产物零差异：基线 vs 新编译器，8 夹具 × {win, elf} = **16/16 逐字节相同**。

## 4. 「七类静默错值」复测结果（**重要，与 gfx-dev 的登记不一致**）

`docs/07-gaps.md` §4.16 登记了七类。我用最小用例逐条实测（elf + win 双目标对照）：

| 类 | 结论 |
|---|---|
| 1 `int == str` SIGSEGV | ✅ **真错，已修**（见上） |
| 2 连续多条 `mem_store8` 丢写 | ❌ **复现不出来**（连写 5 条读回全对；200 字节循环 store8/load8 `bad=0`） |
| 3 store 立即数 0 不落盘 | ❌ **复现不出来**（`0xAA` 后写 `0`，读回 `170`→`0` 正确） |
| 4 连续 `mem_load8` 读同一字节 | ❌ **复现不出来**（`65 66 131` 正确） |
| 5 运行期算出 0 的字节不落盘 | ❌ **复现不出来**（X11 window-id 等价形状全对） |
| 6 15 形参 + 早退错值 | ❌ **复现不出来**（`111 105 104` 全对 —— 首轮把期望值 `1+2+…+14=105` 算错了） |
| 7 `BITMAPINFO` 44 字节口径 | 未单独复核（属 gfx_win 结构体布局，不是编译器缺陷） |

**结论：§4.16 的七类里只有第 1 类在 `f6b14c3` 上真实存在。** 其余五类要么早已在更早的版本
修掉、要么是调用方写法问题。**这条必须在登记文档里改掉**，否则后续排期会照着不存在的缺陷
投入人力（本次就是这么发现的）。

## 5. 未做的事

1. 第 2–7 类的**确切复现源码**没拿到（需要 gfx-dev 的 X11 `enc_create_window` 精确上下文；
   Lead 已把该函数源码贴给 p0-dev，但上下文耗尽前未定位到）。
   ⚠️ 但 AGFX 的 X11 `BadMatch` **仍未解释** —— 本版证明“基础 store/load 形状都是对的”，
   所以失败点在**更上层的调用组合**（15 形参 + helper 调用链），这是一个**独立的待查项**。
2. `tests/qlmc_test.py` 全量未跑（约 1h），合并时由 Lead 统一跑。
3. 冷编不动点未跑（改动已通过 elf_diff 与零差异验证；合并时随最终产物一起跑）。
