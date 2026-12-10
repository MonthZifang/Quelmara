# v4.251 — 三处 f64 缺口：一处**静默错误值**，两处两侧分叉

- 日期：2026-12-10
- 任务：**第一阶段「统一核心」** —— 扫内建/语言特性的语义分叉。
- 影响面：`bootstrap/qlmc/qlmc.qma`、`tools/stage0/qlm_native.py`、
  新夹具 `tests/selfhost/s65_f64_toint.qma` / `s66_f64const_slot.qma`、
  `tests/qlmc_test.py`、`docs/02-language.md`、`docs/05-toolchain.md`。

## 发现

三个独立问题，共同点是"f64 相关、两侧行为不一致"，且都不曾被夹具覆盖。
**没有一个是崩溃**：两个是编译期拒绝（另一侧能编），一个是运行期给出
看着完全正常的错误浮点。后一类最危险。

### 缺陷 1：f64 常量槽跨函数泄漏（**静默错误值**）

用混合用例扫 f64 的一元/二元运算时，`s65` 的最初版本报：

```
L3: stage-0='-3'   qlmc='-2.25'
```

`let a = -1.5  a * 2.0` 应该是 `-3`，qlmc 给 `-2.25`。而
**单独测 `let a = 1.5  a * 2.0` 时两侧都对**——差异取决于文件里
还有没有别的函数。

二分到最小复现：**`half` 函数定义存在、但不被调用**就错：

```qma
fn half(x: f64) -> f64 { return x / 2.0 }
fn main() { let a = -1.5  print(a * 2.0) }
```

再二分字面量：把 `half` 里的 `2.0` 换成 `9.0` → 对；把 main 里的
`2.0` 换成 `3.0` → 对。**只有两处都用 `2.0` 才错**。这指向"同一字面量在
两个函数间共用了某个状态"。

根因在 `_f64k_*`（v2.56）：它把编译期能精确表示的 f64 字面量登记成
**串 id → 帧槽号**，序言里写一次位模式，之后运算直接用内存操作数。
而 `_fc_reset` 清了 `C_FNUM_NF` / `C_FNUM_NC`，**漏了 `C_F64K_N`** ——
`FnCtx` 是跨函数复用的（`_new_fc` 建一次，每个函数 `_fc_reset`）。

**串表是全局去重的**，所以同一字面量在两个函数里 sid 相同。于是：

```
fn half(x) { x / 2.0 }      // 2.0 登记为 槽 5
fn main() { a = -1.5; a*2.0 }  // 命中 槽 5 → 读到 a 的位置 = -1.5
                                // -1.5 * 1.5 = -2.25
```

槽号在**上一个函数的帧**里是常量槽，在本函数帧里却可能是局部变量。
错值 `-2.25` 是个合法的 f64，没有任何诊断——`-6.375`、`3` 这种也一样。

### 缺陷 2：qlmc 缺一元负号的类型推断

`let n = -1.5` 之后 `n * 2.0` 走整数乘。查 `_ty_of_expr`：没有 `E_UN` 分支，
一元表达式一律落到末尾 `return TY_INT`。于是变量被推成 int——**值是 f64、
标注是 int**。同一份 `s65` 里 `n.to_int()` 也因此报"只用于 str / f64"。

lowering 里的一元负号本身是对的（按 `vty` 判 f64 走 `OP_FNEG`），
**只有类型推断这一处错**。

### 缺陷 3：`.to_int()` 方法形式两侧各缺一半

`02-language.md` §6.2 的方法表把 `to_int` 列在 `int` / `f64` 行里，
但实现各缺一半：

| 写法 | stage-0 | qlmc |
|---|---|---|
| `3.9.to_int()` | ❌ 编不过 | ✅ |
| `a.to_int()`（`a: int`） | ✅ | ❌ 报"只用于 str / f64" |
| `true.to_int()` | ✅ | ❌ 同上 |

stage-0 的 `_lower_method` 只认 str 接收者；qlmc 的 `to_int` 分支只判
`TY_F64` / `TY_STR`。函数形式 `to_int(x)` 两侧都一直支持——所以这是
**方法形式**的缺口，不是语义分歧。

## 做法

### 1. 常量槽：一行

`_fc_reset` 里加 `_cell_set(fc, C_F64K_N, 0)`。`_f64k_get` 按 `i < n` 遍历，
计数清零后旧条目自然不可见；`_emit_fn` 序言也按计数写，只写本函数的。

### 2. 一元类型推断：补 `E_UN` 分支

`_ty_of_expr` 里按运算符区分：

- `-`：用 `_ty_maybe_f64` 判操作数是否 f64（**不能**直接看字面量节点，
  `-f(1)` 这种也要正确）
- `~` → `TY_INT`
- `!` → `TY_BOOL`

### 3. `.to_int()` 两侧补齐

- **stage-0**：`_lower_method` 的 `to_int` 分支补 f64 路径，
  走 `conv_to(fn, obj, wf, None)` —— `f64i`，`cvttsd2si` 向零截断，
  与 qlmc 的 `OP_FTOI`、C 的 C 规则同口径。非浮点接收者走
  `conv_to(..., None, None)` 恒等（原有行为）。
- **qlmc**：`to_int` 对 `TY_INT` / `TY_BOOL` 恒等返回（`true` → 1），
  与 stage-0 的恒等一致；带实参仍报错。

## 验证

| 项 | 结果 |
|---|---|
| `tests/one_diff.py` 三个最小用例（`-0.9999` / `-1.5` / `-1.0e18`） | IDENTICAL |
| 混合用例（11 行：四则/比较/传参/`!`/`~`/双重负号） | IDENTICAL |
| `bootstrap_test.py` 不动点 stage-2 == stage-3 | **PASS** |
| stage-2 与 stage-1 产物一致 | **60/60 组**（1 组按平台跳过） |
| `qlmc_test.py`（含两个新夹具） | **PASS=146 FAIL=0** |
| 覆盖率门禁 | **70/70** |
| `doc_test.py` | PASS=31 FAIL=0 |

### 新夹具都反向验证过

回归防护必须"在修复前会红"，否则是假通过。用 `git stash` 回退到
v4.250 的 qlmc 重编，再跑：

- `s66_f64const_slot.qma`：11 行里**错 8 行**，且错值是
  `-6.920907e+18` / `-6.375` / `3`（后两个看着像正常浮点）。
- `s65_f64_toint.qma`：stage-0 直接编不过 f64 方法形式。

`s66` 刻意让**4 个函数共用同一批字面量**（`2.0` / `3.0` / `4.0`），
且 main 的局部变量 `a` 正落在 `half` 登记的第一个常量槽上——只修
"碰巧对齐"不够，必须让槽号真的撞上。

## 剩余的同类

- **`_ty_of_expr` 的其它一元/后缀分支**值得再扫一遍：这次是"末尾兜底
  `return TY_INT`"掩盖了缺分支。同类兜底还有几处，堆在 `_ty_maybe_f64`
  附近，是类型推断静默退化的高发区。
- **每个 `_fc_reset` 状态单元都要问一句"per-function 还是 per-thread"**。
  `FnCtx` 跨函数复用是性能设计（避免每函数堆分配），代价就是漏清一格
  就静默串味。`C_F64K_N` 是第 **2** 个这类 bug（第 1 个是 v4.250 的
  `I_USER` 参与槽位循环）。
- 插值字符串的性能（stage-0 一次分配 vs qlmc n-1 次 `RT_CAT`）留给第二阶段。

## 追加：让 Windows CI 全绿时挖出的第四处分叉 + 三处测试/基础设施

推送后发现 `windows` job 红，追日志（v4.250 起就红，一直在 `Windows PE 回归`
这步失败）。逐个定位是四个独立问题，其中**第一个又是真·语义分叉**——正好是
本阶段要找的东西。

### 缺陷 4：解释器把 `true` / `false` **字面量**算成 int（真分叉）

`tests/interp_test.py` 的 t151 第 11/12 行：解释执行给 `1` / `0`，编译执行
给 `true` / `false`。这是两个真相来源的直接冲突，也是本阶段最该抓的一类。

根因在 `bootstrap/interp/qlm_interp.qma` 的求值器：

```qma
if nd.k == E_BOOL {
    return v_int(nd.n)      // ← 错：造了个 K_INT 的 Val
}
```

`print_val` 对 `K_BOOL` 会打 `true`/`false`，但对 `K_INT` 打数字。于是
`print(true)` 走 K_INT 分支打 `1`；而 `print(1 < 2)` 因为比较走 `v_cmp`
→ `v_bool`，打的是 `true`。**同一个 bool 语义，两条来路两种渲染**。
规范（`02-language.md` §print / §Show）要求 bool 一律 `true`/`false`。

修法：`return v_bool(nd.n != 0)`。`as_int` 对 `K_BOOL` 已返回 `v.i`，
所以 `true == 1`、算术里当 0/1 用都不受影响——只改了"这个字面量是个 bool"
这一事实，而它本来就是。

### 三处测试 / 基础设施的过时期望（不是编译器 bug）

这三处都是 v4.241 把 bool 的 `to_str` 从 `1/0` 改成规范要求的
`true/false` 时，**测试侧没跟着改**。它们在 Linux job 不跑（Windows-only），
所以长期潜伏：

1. **`tests/run_win_tests.py` t77_cli**：`expect` 数组里第 5/6 项还写
   `"1" / "0"`，而 `cli_has(...).to_str()` 现在给 `true/false`（夹具自身的
   `assert` 一直是过的，只是外层硬编码期望过时）。改 `"true" / "false"`。

2. **`tests/tcp_connect_e2e_test.py`**：t198 的
   `(len(empty) == 0).to_str()` 现在给 `true`，断言还找 `v4_timeout_empty=1`。
   改找 `=true`。（失败分支打印的是字面量 `=0`，不会误判成通过。）

3. **`bench/speed/run.py` 的 `_peak_ws` 未定义**：v4.113 的坏重构把
   `_peak_ws` 的函数体误接在 `_bounds_enabled_for` 的 `return False` 之后
   （成了不可达代码），还丢了 `def` 头。于是 Windows 上
   `run_once(sample_mem=True)` 的内存采样线程调 `_peak_ws` 抛 NameError，
   `test_speed_run` 的一个用例红。本地 Linux 永远看不到（只在
   `IS_WIN and sample_mem` 分支）。修法：把那截不可达代码恢复成独立的
   `_peak_ws(handle)` 函数，放回 `_bounds_enabled_for` 之前。

### 验证（Windows 相关用 wine 本地预演）

| 项 | 结果 |
|---|---|
| `tests/interp_test.py` | **PASS=12 FAIL=0**（修前 11/1，t151 红） |
| `tests/test_speed_run.py`（本地） | 25 tests OK；`import run` 见 `_peak_ws` 已定义 |
| t77 用 wine 实跑输出 | 第 5/6 行 = `true` / `false`，与规范一致 |
| t198 重编 | 编译通过（3 处修复均为测试/基础设施，不动编译器） |

> 说明：这三处只改测试/bench 的期望与缺失函数，**不改代码生成**，
> 所以不自举、不影响前面 137 行描述的 f64 修复的不动点结论。
