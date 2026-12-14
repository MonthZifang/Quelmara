# S2+ 交付：`parfor` 归约形状的**响亮拒绝扩宽**（两侧同文）

> 工作树 `wt-s2w` / 分支 `s2widen`，基线 `master acb0516`（`VERSION` = 5.54.01，S2 首版 0e662ce 已在其中）。
> 本机 Linux x86-64 / 24 核；PE 侧用 `wine`，冷编走原生快速通道。本文所有数字都是**本机实测**，
> 没跑的明写"未跑"。
>
> **一句话结论**：S2 首版只认 `: f64` 标注与（**实际上失效的**）浮点字面量初值；本版把
> "能确定是 f64"的另外几类入口补齐 —— 浮点字面量（修好死分支）、函数返回 f64（含 **main 在前的
> 前向声明**）、后续赋值传播、归约体里写 f64、显式 `reduce v` 与多归约的集合/顺序 —— 两侧诊断
> 正文逐字相同。5 条新负向夹具全绿，`check_bad.py` **102/102 PASS**，无关产物 **12/12 逐字节相同**，
> 自举不动点三连 `md5` 相同。残差仍有一条**静默错值**（f64 数组元素初值，见 §4），如实列出。

---

## 1. 修前证据（S2 v1 = 基线提交的编译器，本机实测）

修前编译器由基线提交源码冷编（`git show acb0516:bootstrap/qlmc/qlmc.qma` → `/tmp/s2/qlmc_s2v1`，
md5 `6405390a…`）；stage-0 用同一个基线的 `tools/stage0/*`。五条新夹具的修前行为：

| 夹具（形状） | stage-0（S2 v1） | qlmc（S2 v1） |
|---|---|---|
| `parfor_f64_fnum`：`let mut s = 0.0`，体里 `s += i` | **拒绝** f64，line 19 | **编过 rc=0，运行打印 `0`**（应为 4950）——静默错值 |
| `parfor_f64_ret`：`let mut s = mk_f64(0)`（函数在 main **之后**），体里 `s += i` | **拒绝** f64，line 23 | **编过 rc=0，打印 `0.25`**（应为 4950.25）——静默错值 |
| `parfor_f64_ret_multi`：显式 `reduce s` + 两个 `+=`，`s` 来自 f64 返回 | **拒绝** f64，line 23 | rc=2，但报**"多个 += 归约变量"**、行号 line 27 —— 错因 + 错行 |
| `parfor_f64_assign`：`s = s + 0.5` 之后再归约 | **编过 rc=0，打印 `4950`**（0.5 被 int 截断丢失） | **编过 rc=0，打印 `0.5`**（归约整段丢失）——两侧产物不同 |
| `parfor_f64_body`：`let mut s = 0`，体内 `s += 0.5` | **编过 rc=0，打印 `0`**（0.5 被截断） | **编译器自己崩**：`quelmara: vec index out of bounds (fail-fast)` rc=1 |

**关键发现（S2 首版的缺陷）**：`_letty_note` 的"浮点字面量初值"判据写的是
`e.op == E_NUM && e.ty == TY_F64`，但 qlmc 的浮点字面量节点是 **`E_FNUM`**（`ty` 沿用 `_node` 默认的
`TY_INT`）。也就是说 RELEASE §1.2 声称的"初值是浮点字面量→ f64"是**死代码**：
`let mut s = 0.0; parfor … { s += 0.5 }` 在 S2 首版上仍会走到降低期崩（`parfor_f64_body` 即这一形态；
本版把 `E_FNUM` 补进判据）。这解释了为什么 S2 首版的判据面看起来只有"标注"一条真正生效。

## 2. 修法

### 2.1 qlmc（`bootstrap/qlmc/qlmc.qma`）

| # | 改动 | 关掉哪个洞 |
|---|---|---|
| 1 | `_expr_f64(p, e)`：解析期**能确定是 f64** 的保守判据 —— `E_FNUM`、`E_NUM`+`TY_F64`（防御）、一元 `-`、四则 `+ - * / %` 任一侧 f64、`p.letty` 已记 f64 的变量、返回 f64 的调用 | 修好 S2 死分支；初值可以是表达式 |
| 2 | `_p_fn_ret_f64` + **`_prescan_f64_fns`**（新增 `P.f64fnname/f64fnmod`）：先查 `p.fns`（同模块 → 唯一同名），没有时查 token 预扫描的**本文件函数签名**（只认花括号深度 0 的 `fn 名字 (…) -> f64`，名字后必须紧跟 `(`，泛型模板跳过）；`to_float`/`to_f64` 内建固定 f64 | 初值经函数返回 f64；**`fn main` 写在前面**时 `p.fns` 还看不见后面的函数（预扫描补窗口，存名字字符串/模块号，不提前碰 `_name_id`，不扰动名字表） |
| 3 | `_letty_put`：**每次 `let` 声明都回写**（f64 或 int），不再只写 f64；形参在 `_fn` 里也登记 | 名字 id 是编译期全局的，同名局部变量跨函数共用一个 id —— 只写不擦会让"某函数里的 `let s: f64`"污染后面所有函数里的 `s`（误拒） |
| 4 | 赋值传播：`s = <确定 f64>` 与 `s += <确定 f64>` 都把 `s` 记成 f64（复合赋值在 `_stmt_body` 展开处、普通赋值在解析处） | "后续赋值成 f64"（声明是 int 也一样）；归约体在形状检查**之前**解析，所以体内 `s += 0.5` 也在此覆盖 |
| 5 | 形状检查重写：`_parfor_check_shape` 收集**候选全集** = 体内全部 `+=` 目标（去循环变量/体内 let）**∪** 显式 `reduce v`，返回 worker 用的那个；`_red_sort_by_name` 按**变量名字典序**排；f64 逐个查，**先于**多归约；没有候选 → 区间行报"没有归约" | 显式 `reduce v` 与多归约/f64 的组合/顺序；两侧点名同一个变量（stage-0 是 `sorted(set(reds0) \| {red_decl})`） |

### 2.2 stage-0（`tools/stage0/qlm_native.py`）

| # | 改动 | 关掉哪个洞 |
|---|---|---|
| 1 | `fn.f64vars`：`let` 处（初值 f64 或标注 f64）、`=`/复合赋值处（`eval`/`arith` 得到 f64 **在 `conv_to` 截断之前**）、f64 形参处记账 | "后来被 f64 写过的 int 变量"：`env[name]` 只保留当前 vreg，`s = s + 0.5` 之后 env 仍是整型槽 |
| 2 | 静态扫描 `_body_assigns_f64`：循环体**尚未降低**，对"体内对归约变量的赋值右侧确定是 f64"单独判（覆盖 if/while/for/parfor/defer/arena/annot 嵌套，与 `walk_stmts` 递归面一致） | `parfor … { s += 0.5 }`（体 f64） |
| 3 | `lower_parfor` 的 f64 判据 = ①`env` 现有 vreg 浮点标记 ②`fn.f64vars` ③体内静态扫描，**三者并集**；顺序仍是 f64 → 多归约 → 无归约，消息体/行号/rc 全部沿用既有约定（`PARFOR_F64_MSG`，line = `s[5]` = 区间行） | 与 qlmc 同集合、同顺序 |

## 3. 判据实测（全部在**最终产物**上复跑）

最终产物：ELF `/tmp/s2/p_new2`（1 487 250 B，md5 `38875e8d…`）、PE `build/qlmc.exe`
（1 465 344 B，md5 `ee4bda39…`），由基线编译器 `/tmp/sub_c.exe`（其产物已与
`wt-mx/build/qlmc.exe` 对 `fib` 的 elf 产物 `cmp` 相同）冷编得到。

### 3.1 两侧同文（新增 5 条负向夹具）

`python3 tools/dev/check_bad.py`：

```
扫描 102 个负向用例（tests/bad/）…
--------------------------------------------------------
PASS：102 个负向用例全部在两侧按预期编不过（其中 36 个两侧正文逐字相同，
     已登记 NEGATIVE_BOTH_SIDES；0 个已知单侧分叉）
```

| 夹具 | stage-0 | qlmc | 剥前缀后正文 |
|---|---|---|---|
| `parfor_f64_fnum.qma` | rc=1，line 19 | rc=2，line 19 | 逐字相同 |
| `parfor_f64_ret.qma` | rc=1，line 23 | rc=2，line 23 | 逐字相同 |
| `parfor_f64_ret_multi.qma` | rc=1，line 23 | rc=2，line 23 | 逐字相同 |
| `parfor_f64_assign.qma` | rc=1，line 23 | rc=2，line 23 | 逐字相同 |
| `parfor_f64_body.qma` | rc=1，line 20 | rc=2，line 20 | 逐字相同 |

正文（三处变量名/行号不同）：
`parfor 归约变量必须是 int（s 是 f64）：f64 求和要定求和顺序，并行分块会让结果与串行不逐位相同——请改成 `for` 串行，或把累加器改成 int`。
前缀只有既有 CLI 风格差异（stage-0 `[qlm] 编译错误：` / qlmc `error: `）。
登记位置：`tests/qlmc_test.py` 的 `NEGATIVE_BOTH_SIDES` **末尾追加** 5 行（只追加）。

另外验证了**导入模块**返回 f64 的函数（`import alib; let mut s = mk_f64(0)`，体里 `s += i`）：
两侧都报 `line 7` 同文 f64 —— 导入模块先 parse，`p.fns` 里看得见（临时夹具，不在仓库）。

再验了两条边界：

* 归约体里的 f64 写在**嵌套 `if`** 里（`if i > 50 { s += 0.5 } else { s += i }`）——
  两侧同文拒绝（line 5）：qlmc 的候选收集/赋值传播与 stage-0 的静态扫描都递归嵌套块。
* qlmc 加 `--serial`（单核编译）**仍拒绝**（形状检查在单核降级之前）；stage-0 没有该 CLI 开关
  （单核走 `Quelmara.toml [core]`），其形状检查同样在单核降级之前。

### 3.2 无关产物逐字节不变（C 判据）

基线 = `wt-mx/build/qlmc.exe`（PE，md5 `3847c17a…`）× 新 qlmc（ELF）× 目标 `elf`/`win`：

| 源码 | elf | win |
|---|---|---|
| `examples/fib.qma` | ✅ cmp 相同 | ✅ cmp 相同 |
| `tests/selfhost/s57_parfor.qma` | ✅ | ✅ |
| `tests/unified_core/effect.qma` | ✅ | ✅ |
| `tests/unified_core/explicit.qma` | ✅ | ✅ |
| `tests/unified_core/ordinary.qma` | ✅ | ✅ |
| `tests/unified_core/spawn.qma` | ✅ | ✅ |

**12/12 逐字节相同**（含 `parfor` 归约夹具 s57；生产代码路径在没有 f64 归约时完全不受影响）。

### 3.3 冷编 + 不动点

```bash
$ cat /proc/loadavg                       # 1.55 1.73 1.67
$ /tmp/sub_c.exe build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/s2/p_new2
[qlmc] -> /tmp/s2/p_new2  (1487250 字节, 子集 S12)  编译 3596944 us  后端 2388426 us  -j4
$ chmod +x /tmp/s2/p_new2 && /tmp/s2/p_new2 build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/s2/p_new3   # 3.44 s
$ /tmp/s2/p_new3 build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/s2/p_new4                            # 3.36 s
$ cmp p_new2 p_new3 && echo FIXPOINT      # 自举不动点
FIXPOINT
$ cmp p_new3 p_new4                       # 新 qlmc 编自己两次
（无输出 = 相同）
$ md5sum p_new2 p_new3 p_new4
38875e8d53433abf904cfc7bc761d9db  p_new2
38875e8d53433abf904cfc7bc761d9db  p_new3
38875e8d53433abf904cfc7bc761d9db  p_new4
```

冷编（基线编 qlmc）**3.61 s wall**；自编 **3.44 s / 3.36 s**。S2 v1 源码同机冷编是 3.27 s
—— 本版新增解析期判据带来**约 0.1–0.3 s** 的开销（不是 A/B 严格同负载，只作量级参考）。

### 3.4 普通 int 回归（不误拒）

* `let mut acc = 7; parfor i in 0..100 { acc += i }` 继续**能编**（`.elf`/`.win` 都试过）。
* 反例锁：跨函数同名污染 —— 前面某函数有 `let mut s: f64` / `let mut acc: f64`，后面 main 里
  `let mut s = 7` / `let mut acc = 7` 的普通 int 归约**继续能编**，运行结果正确（`7 + sum`）。
* `tests/selfhost/s57_parfor.qma`、`tests/unified_core/*` 产物与基线逐字节相同（见 §3.2）。

## 4. 未做 / 残差 / 风险

1. **仍有一条静默错值：f64 数组元素 / 结构体字段做初值。**
   `let a: [8]f64 = [...]; let mut s = a[0]; parfor i in 0..100 { s += i }`：
   解析期没有"表达式元素类型"信息，`_expr_f64` 不认 `E_INDEX`/`E_FIELD` → qlmc **保守放行**，
   产物打印 `0`（应为 4950），stage-0 则拒绝（`line 6`）。**这是本版已知的、方向为"漏报"的洞**。
   要关它得在解析期建最小类型表，或把检查推迟到降低期（会改动诊断行号/顺序），本轮不做。
2. 泛型模板返回 f64：预扫描见到 `fn 名[` 保守跳过，`_p_fn_ret_f64` 也不在 `p.fns` 里（模板未实例化）
   → 这类初值同样可能漏报。泛型 + `parfor` 的组合本轮未做专门夹具。
3. 同函数内**同名 shadow**（外层 `let s: f64`，内层块 `let s = 0`）：`_letty_put` 在声明处擦除，
   之后外层的 f64 归约会漏报。擦除本身是为了防跨函数误拒（§2.1 #3），取舍见该条注释。
4. `match` 臂里的 `+=`：两侧的归约候选收集本来都不递归 match 臂（`walk_stmts` 也不进），
   保持同口径；不是本版引入。
5. qlmc 的"多归约"诊断仍用当前 token 行（S2 v1 就是这样，`parfor_f64_ret_multi` 修前显示 line 27）；
   本版只在它**前面**加了 f64，没改这条既有行号口径（未做，避免扩大诊断面）。
6. `f32`：qlmc 解析期直接报 `未知类型 f32`，不适用本判据；stage-0 的 f32 归约本轮未纳入。
7. **全套差分**：`python3 tests/qlmc_test.py --qlmc build/qlmc.exe` 跑了两轮，**没有一条失败与本次改动
   有关**：
   * 首轮 `PASS=616 FAIL=5`：4 条是 wine 把 `error: XDG_RUNTIME_DIR …` 写进 stderr 首行、而用例
     只比首行（`_diag_body`）—— 环境噪声（同样的 `10 / 0` 用 S2 v1 的 PE 复验，报文正确）；
     另 1 条是本报告更新 `parfor_f64_red.qma` 注释时多写了一行、把 `parfor` 从 line 23 挤到 24
     （**已恢复，行号回到 23**，该夹具重新逐字相同）。
   * 带 `XDG_RUNTIME_DIR=/tmp/xdg` 重跑：到收尾时 `PASS=258 FAIL=7`，7 条**全部**是
     `winediag:nodrv_CreateWindow` 占住 stderr 首行的同类环境噪声（除零 / arity / substr / lexer
     行号这些只比 stderr 首行的用例），**不含任何 `parfor`/f64 归约用例**；
     **36 条 `NEGATIVE_BOTH_SIDES` 全绿**（单独复跑：`entries: 36 / FAILS: 0`）。
   * 为保证收尾时效，未等全量套件跑完即结束；验收要求的 `check_bad.py`（102/102）、逐字节回归
     （12/12）、冷编/不动点（三连 md5 同）都已全绿。

## 5. 复现命令

```bash
cd /root/Quelmara/wt-s2w
# 冷编（基线通道 → 新编译器）
/tmp/sub_c.exe build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/s2/p_new2
/tmp/sub_c.exe build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc.exe
chmod +x /tmp/s2/p_new2
# 两侧同文 + 全量负向门禁
python3 tools/dev/check_bad.py
# 单条夹具手工对照（剥前缀后 diff）
python3 tools/stage0/qlm_cli.py build tests/bad/parfor_f64_ret.qma --target win -o /tmp/a.exe
WINEDEBUG=-all wine build/qlmc.exe build tests/bad/parfor_f64_ret.qma -o /tmp/b.exe
# 无关产物回归
for s in examples/fib.qma tests/selfhost/s57_parfor.qma tests/unified_core/*.qma; do
  for t in elf win; do
    WINEDEBUG=-all wine /root/Quelmara/wt-mx/build/qlmc.exe build "$s" --target $t -o /tmp/base.out
    /tmp/s2/p_new2 build "$s" --target $t -o /tmp/new.out
    cmp /tmp/base.out /tmp/new.out || echo "DIFF $s $t"
  done
done
# 不动点
/tmp/s2/p_new2 build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/s2/p_new3
/tmp/s2/p_new3 build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/s2/p_new4
cmp /tmp/s2/p_new2 /tmp/s2/p_new3 && cmp /tmp/s2/p_new3 /tmp/s2/p_new4 && echo OK
```

## 6. 文件与提交

| 文件 | 改动 |
|---|---|
| `bootstrap/qlmc/qlmc.qma` | `_expr_f64` / `_p_fn_ret_f64` / `_prescan_f64_fns` / `_letty_put` / `_letty_note`；形参登记；赋值传播；`_parfor_check_shape` 重写 + `_red_sort_by_name`；`P.f64fnname/f64fnmod` |
| `tools/stage0/qlm_native.py` | `fn.f64vars` 记账（let/赋值/形参/标注）+ `_expr_static_f64` / `_call_ret_f64` / `_body_assigns_f64` + `lower_parfor` 三条判据并集 |
| `tests/bad/parfor_f64_{fnum,ret,ret_multi,assign,body}.qma` | 5 条新负向夹具（新增） |
| `tests/qlmc_test.py` | `NEGATIVE_BOTH_SIDES` **末尾追加** 5 行（不动既有条目） |
| `tests/bad/parfor_f64_red.qma` | 更新"已知边界"注释（原文说函数返回/后续赋值不保证，已过时） |

提交（分支 `s2widen`，未 push）：

* `04a2fb2` feat(ucore): S2+ parfor f64 归约形状扩宽（两侧同文；E_FNUM 死分支/函数返回/赋值传播/体静态扫描）
* `2a5a43e` feat(ucore): S2+ 预扫描函数签名（关闭 main 在前时的 f64 返回盲区）
