# v5.0 ⚠ BREAKING — 类型系统 P0：`let` 不可变绑定

- 日期：2026-12-13
- 版本：**v5.0**（里程碑；lead 已定版：breaking change 走 major）
- base：`3cf7658` = v4.296
- 状态：**实现中**（每步 commit；本文件先落证据与决定，防中断丢失）

## ⚠ BREAKING（v5.0 起 `let` 不可变生效）

从 v5.0 起，**`let` 绑定不可重新赋值**（必须写 `let mut x`）。以下三类代码
从"能编"变为"编不过"：

1. **`let` 重绑定** —— 本仓实测 **59 处 / 18 文件**（见 §四），编译器自己也中招
   （`bootstrap/qlmc/qlmc.qma` **8 处**）。修复 = 把声明改成 `let mut x`。
2. **依赖"类型注解不检查"的代码**（下一版 v5.1 生效，先登记）：`let x: int = "hello"`
   这类写法将报类型错误。
3. **依赖"返回值类型不检查"的代码**（下一版 v5.1 生效，先登记）：`fn f() -> int
   { return "hello" }` 这类写法将报类型错误。

**迁移方式**：`let x = ...; x = ...` → `let mut x = ...`。错误消息会直接给出改法：
```
error: line 12: 不可变绑定 x 不能重新赋值（若需重绑定请写成 `let mut x`）
```
**为什么是 major**：这不是 bugfix，是**语义契约变更** —— `02-language.md` §5 一直
写着"不可变绑定"，v5.0 是**首次让它生效**；外部依赖该漏洞的代码会从能编变编不过，
按 semver 属 major。原计划编号 v4.303 作废，排队中的 v4.31x 项顺延为 v5.1/v5.2。

## 〇、复现（两侧基线实测）

| 用例 | stage-0 | qlmc |
|---|---|---|
| `let x = 1  x = 2  print(x)` | `2` ❌ | `2` ❌ |
| `let x: int = "hello"` | `hello` ❌ | `hello` ❌ |
| `fn f() -> int { return "hello" }` | 打印指针 ❌ | 打印指针 ❌ |
| `add(1,2,3,4)` / `add(1)` | 忽略/补 0 ❌ | 编译期拒绝 ✓ |
| `10 / 0` | 运行期崩 ❌ | 运行期崩 ❌ |

**结论：两侧都没有类型检查器**；`let mut` 语义、类型注解、返回类型全是装饰性的。

## 一、版本号判断（要 lead 定，给建议）

**建议记为 v5.0 里程碑**，理由：
1. 这是**用户可见的 breaking change** —— 59 处既有代码 + 任何外部用户代码从"能编"变"编不过"；
2. `02-language.md` §5 早就承诺"let 不可变"，本版是**首次让承诺生效**，语义契约变了；
3. 阶段一"统一核心"已收口，阶段二第一项就是"类型系统不是装饰性的" —— 版本号应当反映这个转折；
4. 之后第 2/3 条（注解、返回类型）可作为 v5.0 的一部分或 v5.0.x 继续，主线已经跨过去。

**替代方案**：继续 `v4.303`（若仓库坚持 4.x 线性编号），把"类型系统生效"写进 CHANGELOG 里程碑小节。**两者都行，倾向 v5.0。**

## 二、`vpin` 消费点清单（决定：**加独立 vec `vmut`，不改 vpin**）

`grep -n 'vpin' bootstrap/qlmc/qlmc.qma` → **51 处引用 / ~20 个读点**，全部按**二值语义**使用：

| 读法 | 出现处（示例） | 语义 |
|---|---|---|
| `vpin.get(v) == 0` | `_opt_copy`(10302/10389)、`_opt_fuse`(10506-10522)、DCE(10728)、`_opt_ld_elim`(10623)、`_opt_hoist`(11280)、`_lower_call`(7163)、`_opt_chain`(9728) | "是临时值" |
| `vpin.get(v) != 0` | `_opt_writes` 相关(11238)、参数绑定(9811) | "是变量（位置固定）" |
| `fc.vpin.set(v, 1)` 写 | `_new_var` 变量路径(6679)、形参(9811) | 标记变量 |

**结论：不把 1 扩成 1/2。** 理由：
- 有 20 个读点依赖"0 = 临时"这个二分；再加一态（2 = immutable）虽可让 `==0/!=0` 继续正确，但**任何未来写成 `==1` 的读点都会静默错判**；
- v4.279/v4.285 的教训正是"同一结构多处消费，改语义要过一遍所有消费点"—— **新增独立 vec 的代价（4 处构造/grow 点）远小于审计 20 个读点的风险**。
- 具体：`FnCtx` 加 `vmut: vec[int]`（与 `vval`/`vmap` 平行：0/不存在 = 可写或非 let 绑定，1 = `let` 不可变）；只在 `_check_immutable` 与 `S_LET` 写入处消费。

## 三、检查的实现位置（两侧都做）

| 侧 | 位置 | 做法 |
|---|---|---|
| stage-0 | 共享语义层（`qlm_native.py` 语句 lowering + 符号表） | 记录 mut 位；赋值时查；报错消息与 qlmc 同格式 |
| qlmc | `_lower_stmt` 的 `S_LET` / `S_ASSIGN` | `S_LET` 写 `vmut`；赋值处调**独立函数** `_check_immutable(fc, nid, line)`（守住 416 帧） |

**错误消息（两侧统一）**：
```
error: line 12: 不可变绑定 x 不能重新赋值（若需重绑定请写成 `let mut x`）
```

## 四、59 处修复清单（不做白名单，全修）

| 目录 | 处数 | 主要文件 |
|---|---|---|
| `bootstrap/qlmc/qlmc.qma` | **8** | `_rex2`(r/b)、`_try_var` 调用(vi0)、`vb`、`useR11`、`want_fn`、`real_bss`×2 —— 逐条核实全真 |
| `std/` | 21 | `regex`(5)、`rand`(5)、`str`(2)、`sse`/`ws`/`logfile`/`json`… |
| `tests/` | 29 | `t158_chunk`(24)、`t171_syscall`(3)… |
| `bench/speed/quelmara` | 1 | — |

**修复顺序**：`bootstrap`(8) → `std`(21) → `tests`(29)+`bench`(1)。
理由：qlmc 自己编不过自己 = 最真实的判据；`std -lib` 70/70 依赖 std；tests/bench 改 `mut` 不改行为。

## 五、夹具与验收

- **夹具**：`tests/selfhost/s96_immutable.qma`（**预期两侧都编译失败**，走 `diff_sweep` 的"两侧都拒绝"比较）；另加 `run_win_tests.py` 驱动式用例（断言两侧报错、消息含 `line N` 与变量名 —— 不要求逐字节一致，理由：两侧文风/行号格式不同，已登记）。
- **验收**：`bootstrap --strict` 不动点成立；`std -lib` 70/70；`qlmc_test` FAIL=0；每步 commit（防中断丢工作）。

## 八、接手者指引（从 `d50ede7` 接步骤②；本段优先级最高）

### 8.0 当前状态（勿重复做）
- 步骤①已完成：`bootstrap/qlmc/qlmc.qma` 的 7 个声明已补 `mut`（`_rex2` 的
  `r`/`b`、`vi0`、`vb`、`useR11`、`want_fn`、`real_bss`）；合并主线后再抓到
  `mem_free` 降级里的 `nv`，也已补 —— **合并后全仓 `qlmc.qma` 非 `mut` 重绑定 = 0 处**
  （这是②的前置条件，已满足）。
- 主线已合入（`68cca51`），自动合并无冲突；`fmt --check` 解析通过。
- **主线 v4.305 已独立实现 `mem_free` 的 `uses_free` + 空闲链**（`_uses_free_now()`），
  **不要重复实现**；它同时**独立验证了**"运行库在 lowering 之前发射 ⇒ 必须扫 AST
  判定"这条架构约束（与 v4.295 方案文档的结论一致）。

### 8.1 要改的函数（按顺序）

| # | 位置（`bootstrap/qlmc/qlmc.qma`） | 改什么 |
|---|---|---|
| 1 | `struct FnCtx`（`vpin: vec[int]` 之后，约 5757 行） | 加 `vmut: vec[int]`，注释：`1 = let 不可变绑定；0 = 可写（let mut / 形参 / for 变量 / 临时值）` |
| 2 | `_new_fc` 构造（`vpin: vec[int].new(32)` 附近，约 6394 行） | `vmut: vec[int].new(32)` |
| 3 | `_fc_reset`（`fc.vpin.clear()` / `push(0)` 附近，约 6337/6349 行） | `fc.vmut.clear()` + 与 `vpin.push(0)` 配对的 `vmut.push(0)`（**所有 `vpin.push` 处都要配平**，全仓 `grep -n 'vpin.push'` 只有 2 处） |
| 4 | `_new_var`/`_vnew` 增长处（`vpin.set/push` 附近，约 6496/6679 行） | 保证 `vmut` 与 `vreg` 等长（push 0）；若 vreg 由 `len(fc.vloc)` 推出来，则同步扩 `vmut` |
| 5 | **新增** `fn _check_immutable(fc: FnCtx, nid: int, line: int)` | 独立函数（416 帧）：查 `fc.vmut.get(v) == 1` → `eprint("error: line " + line.to_str() + ": 不可变绑定 " + fc.names.get(nid) + " 不能重新赋值（若需重绑定请写成 `let mut " + fc.names.get(nid) + "`）")` + `exit(2)` |
| 6 | `_stmt` 的 `S_LET` 解析（约 3552 行） | 已把 `m` 存进 `Node.n`；**不改解析**，改 lowering 时写 `vmut` |
| 7 | `S_LET` 降级（`_lower_stmt`，`grep -n 'S_LET'` 找降级分支） | 声明后：`if 该 vreg 变量 且 无 mut → fc.vmut.set(v, 1)`；**有 `mut` 则 set 0** |
| 8 | `S_ASSIGN` 降级（`_lower_stmt`）与**复合赋值**（`+=`/`-=`…：走 `_collect_names` 的那批 op） | 写值前调 `_check_immutable(fc, nid, line)`；**每个赋值形态都要接**（含 `S_ASG_FIELD`/`S_ASG_INDEX` 的基址变量只在"整体重绑定"时报，`x.y = ...` 不算重绑定 `x`） |
| 9 | `struct P`（parse 状态） | 加 `stmtline: vec[int]`（与节点 id 平行），在 `_stmt` **唯一写者**处：`p.stmtline.push(当前 token 行号)`；**不放进 Node** |
| 10 | 新增 `fn _node_line(p: P, nid: int) -> int` | 查 `p.stmtline`；`nid < len` 取到值；**若值为默认 0 且该节点需要行号 → `eprint("qlmc: 内部错误：节点 " + nid + " 缺少行号")` + exit(2)**（debug 自检，禁止静默 `line 0`） |

### 8.2 判据与验证（必须按顺序）
```bash
# 0) 解析
python3 tools/stage0/qlm_cli.py fmt --check bootstrap/qlmc/qlmc.qma
# 1) 冷编（队列须空：pgrep -f 'qlm_cli[.]py build bootstrap/qlmc/qlmc[.]qma' 无输出）
time python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc.exe
md5sum build/qlmc.exe         # 报给 lead
# 2) **qlmc 能编自己**（这是 v5.0 第一次成立；会跑 stage-1 编 qlmc）
python3 tests/bootstrap_test.py --strict    # 判据：[2] 98/98 逐字节 + [3] 不动点
# 3) 错误消息实测（用新编译器编一个违例程序，捕获 stderr 原文）
printf 'fn main() {\n    let x = 1\n    x = 2\n    print(x)\n}\n' > /tmp/imm.qma
wine build/qlmc.exe build /tmp/imm.qma -o /tmp/imm.exe 2>&1 | tail -2
#   期望：error: line 3: 不可变绑定 x 不能重新赋值（若需重绑定请写成 `let mut x`）
# 4) 两侧都得拒绝：stage-0 同款检查做完后对比（步骤④）
# 5) 回归基线（本分支已升）：std -lib 71/71、qlmc_test FAIL=0（基线 299）
```

### 8.3 陷阱清单（前几次踩过的，逐条看）
1. **`Node` 没有行号字段** —— 别复用 `slot`/`c`（它们已有语义），用 `p.stmtline` 平行表。
2. **`_stmt` 是唯一写者**：所有语句都经 `_stmt`；行号在进入时取 `_cur(p,pos)` 的 token 行号。
3. **`vmut` 与 `vreg` 必须等长**：allocator/opt 会按 `len(fc.vloc)` 扫，`vmut.get(v)` 越界会炸；
   在 `_new_var` 统一 push 0（与 `vpin` 同处配平）。
4. **`let` 的 vreg 才算变量**：`_pin`/临时值不进 `vmut`（保持 0）。
5. **形参/`for` 变量可写**：不进 `vmut`（或写 0）。
6. **`x.y = ...` / `x[i] = ...` 不检查 `x` 的不可变性**（那是字段/元素写，不是重绑定）；
   只检查"名字整体重绑定"（`S_ASSIGN` 且 `E_VAR` 直接就是该名字）。
7. **416 帧**：`_check_immutable`/`_node_line` 独立成函数；`_lower_stmt` 里只加**一行调用**。
8. **别只在 qlmc 侧加**（会制造新分叉）；步骤④ stage-0 同款，消息格式与判据对齐。

### 8.4 步骤②落地记录（`v4303`，2026-12-13，已完成并停在这里）

**实现**（§8.1 的 10 条全部落地；commits `f6c49c0`/`b908666`/`970e6e4`/`307e6d8`/`fa66289`）：

| # | 落地 |
|---|---|
| 1–4 | `FnCtx.vmut` **独立 vec**（`vpin` 未动）+ `_new_fc`/`_fc_reset`/`_vnew` 三处配平（与 vreg 等长） |
| 5–8 | 独立 `_check_immutable`（`_lower_stmt` 里只有一行调用）+ `S_LET` 写 vmut + `S_ASSIGN` 接线；复合赋值与 `defer x = ...` 同路径；`S_ASG_FIELD`/`S_ASG_INDEX` 不查（trap #6） |
| 9–10 | `P.stmtline` 平行表（**唯一 push 点 `_node`**）+ `_stmt` 拆薄壳（唯一写者，递归返回时恢复外层行号）+ `_node_line` 缺行号 → `qlmc: 内部错误：节点 N 缺少行号` + rc=2 |

**两处必要偏离（都有实测理由，不是随手改）**：

- `_node_line(fc: FnCtx, nid)` 而不是指引里的 `(p: P, nid)`：`_lower_stmt` **拿不到 P**
  （lowering 只有 FnCtx）。行号表仍由 `P.stmtline` 在 parse 期建好，经 `_new_fc`
  传入 FnCtx（只读、跨线程共享、`_fc_reset` **不清空**）。
- "当前语句行号"用 static_word 槽 60（`SW_STMTLINE`），不给按值传的 `P` 再加字段
  （每加一个字段 = 每个收它的函数帧 +1 槽，§4.7）。实测 FnCtx +2 字段仍过 416，
  但行号状态不再额外占帧。
- 诊断退出用 `_die(2)`（TerminateProcess）而不是裸 `exit(2)`：stage-0 产物在
  lowering 深调用 `exit` 实测**稳定挂死**（诊断已打印、rc=124，loader 自旋；
  `WINEDEBUG=+relay` 改时序才退）。顺手把源码里其余 **124 处**裸 `exit(2)`
  统一成 `_die(2)`（`fa66289`）；负向用例（未定义变量/内建参数个数）由挂死变 rc=2。

**自举时抓到的漏网违例**：`_match` 的 `want_v`（v4.249 引入，`qlmc.qma:2483`）
上轮审计漏掉，已改 `let mut want_v` —— 审计口径"qlmc.qma 0 处"实际是 **1 处**。

**实测（最终冷编 md5 `6ec27a56b9c40d5e346e231243cdb842`，7 032 832 B）**：

| 项 | 结果 |
|---|---|
| 错误消息 | `error: line 3: 不可变绑定 x 不能重新赋值（若需重绑定请写成 \`let mut x\`）`，rc=2 |
| `bootstrap --strict` | `[1]` PASS 6.0 s；`[2]` **96/96** PASS（3 组跳过：s45_aesmain / s50_syscall / s90_str_escapes）；`[2.5]` PASS rc=2 |
| `[3]` 不动点 | **未达成（字节不同）—— v4.317 已判定的结构性必红**：stage2 是 `-j auto`、stage3 是 `-j1`。**同 -j 下不动点成立**：stage2 == stage2(-j8)（`361fc467…`），stage3 == stage4(-j1)（`998c41da…`） |
| `qlmc_test --qlmc build/impl/qlmc.exe` | PASS=285 **FAIL=4**（4 例全部是 std 未修：s45_aesmain / str_escapes / t44_str / t46_json） |
| `qlmc_coverage.py` | **41 / 71**（30 个失败全部是 std 的 let 重绑定，见下） |
| 文本门禁 | check_names / check_origin / check_cases --strict / check_static_words 全 PASS |
| `fmt --check` | NEED —— **改前基线同样 NEED**（不是本次引入） |

**顺带修复（分支既有问题，不修则门禁必红）**：`v4303` 的合并 `1b87210` 在
`tools/stage0/qlm_cli.py` 上丢了 v4.306 的 Darwin 平台门禁（master 有、测试也在），
已按 master 逐字恢复（`6066574`），恢复后与 master 只差 VERSION。

**step③ 精确入口（留给下一个 agent）**：std 的根因文件（首个报错）：
`std/str:326(w)`、`std/aes:24(v)`、`std/rand:23(x)`、`std/httpdate:54(s)`、
`std/json:704(root)`、`std/logfile:69(m)`、`std/sse:58(st)`、`std/tls_client:309(start)`、
`std/ws:163(st)`、`std/uuid:23(x)`；其余 20 个失败模块是 import 传染。
非退出式 collector 扫出 std 根因声明 **22 处**（含 regex/log/tls13/x509/url/sha512/
net/c /rand_cs 里的次级违例）。修完 std 后覆盖率应回到 71/71、`[2]` 回到 98/98、
`qlmc_test` 回到 FAIL=0。**不要再改 qlmc 侧**（本步已对齐格式）。

**遗留边界（既有缺陷，非本版引入）**：qlmc 的 `vmap` 不随块出栈（v4303 之前就如此），
跨块遮蔽时 `_var_id` 会取到内层绑定，新检查继承该边界；gated 用例未触发。

### 8.5 步骤③落地记录（`v4303`，2026-12-13）

**合并主线**：`master` = `cbc0b7a`（v4.322）。任务书写的 `005c34f` 在本仓库
**不存在**（`git cat-file -t 005c34f` → not a valid object）；`master` 最新即
`cbc0b7a`，已含 `80ffe65`（stage-2 改 `-j1`）与 v4.320–v4.322。合并 commit
`b611573`，无残留冲突。

唯一冲突在 `bootstrap/qlmc/qlmc.qma` 的 `_compile_range`：两侧取并集 ——
保留 v4.306 的 `SW_HEAPSET`/`SW_HEAPRES` 常量，同时保留 v5.0 的
`stmtline: vec[int]` 形参。合并后 64 个静态字槽全满，`SW_STMTLINE` 与
`SW_HEAPSET` 都是 60；已在 `SW_STMTLINE` 注释写明这是**有意别名**
（qlmc 自己从不调用 heap 内建，两个语义不会同时活跃），`[2]`/`[3]` 实测通过。

**合并带进来的第二个回归（不属于 std 的 let）**：v4.307 的常量除零诊断与
v4.322 的 ELF UDP6 拒绝在主线里用裸 `exit(2)`。v4303 的 `fa66289` 已把本分支
的 124 处统一为 `_die(2)`，但新合入的这 4 处不在其中 —— wine 下
`print(10 / 0)` 会**先打印 `qlmc: integer division by zero` 再挂死**（rc=124），
`qlmc_test` 直接卡死。已把这 4 处改回 `_die(2)`（`cbe22ce`），实测 rc=2。

**修复口径**：**22 个赋值点 / 16 个 `let` 声明 / 13 个根因文件**。
上轮入口清单的 10 个位置里有 2 个是**纯 import 传染**
（`uuid` → `rand`、`tls_client` → `x509`）；`logfile` 既自己有一处
（`:57`，首个报错是 `log:69` 是因为它先 import `std.log`）。真正漏掉的
根因是 `log`、`regex`、`tls13`、`x509`，以及合并新增的
`std/region.qma`（v4.320 新模块，上轮扫描时还不存在）。

| # | 根因文件 | 声明（`let` → `let mut`） | 重绑定行（共 22 处） |
|---|---|---|---|
| 1 | `std/str.qma` | `:320 w` | `:326`、`:329` |
| 2 | `std/aes.qma` | `:22 v` | `:24` |
| 3 | `std/rand.qma` | `:22 x` | `:23`、`:24`、`:25`、`:26`、`:28` |
| 4 | `std/httpdate.qma` | `:52 s` | `:54` |
| 5 | `std/json.qma` | `:699 root` | `:704` |
| 6 | `std/log.qma` | `:67 m` | `:69` |
| 7 | `std/logfile.qma` | `:57 m` | `:59` |
| 8 | `std/sse.qma` | `:55 st` | `:58` |
| 9 | `std/tls13.qma` | `:70 s` | `:72` |
| 10 | `std/ws.qma` | `:157 st` | `:163` |
| 11 | `std/x509.qma` | `:306 start` | `:309` |
| 12 | `std/regex.qma` | `:280 lo`、`:281 open_ended`、`:282 hi`、`:316 close` | `:285`、`:286`、`:288`、`:289`、`:318` |
| 13 | `std/region.qma` | `:165 v` | `:167` |

**根因 vs import 传染**（合并后基线 **41/72**，31 个失败模块）：

- **13 个根因文件**：上表 13 个（`region` 由合并新增）。
- **18 个传染模块**（本身没有违例，只是 import 了根因）：

| 传染模块 | 首个报错（来自根因） |
|---|---|
| `std/cookie`、`std/csv`、`std/http`、`std/httpc`、`std/kv`、`std/mime`、`std/multipart`、`std/net/addr`、`std/net/udp6`、`std/path`、`std/router`、`std/staticfile`、`std/url` | `line 326 w`（`str:326`） |
| `std/httpc_net` | `line 326 w`（`str:326`；还间接受 `aes`/`tls13`/`x509`） |
| `std/tls_client` | `line 309 start`（`x509:309`；还间接受 `aes`/`tls13`） |
| `std/tls_net` | `line 309 start`（`x509:309`；还间接受 `aes`/`tls13`） |
| `std/x509roots` | `line 309 start`（`x509:309`） |
| `std/uuid` | `line 23 x`（`rand:23`） |

`std/regex` 与 `std/logfile` **既是根因、又 import 另一个根因**
（regex ← str，logfile ← log）；它们记在根因表，不重复计入 18 个传染模块。

**逐处判断的两个例子**（不是批量 sed）：

- **真重绑定**：`std/str.qma:320 w` 是 `str_join` 的输出游标 —— 每轮先
  `w = w + pn`，分隔符分支再 `w = w + sl`，下一轮 `mem_copy` 必须读到新值。
  写成 `let w2 = w + pn` 只会得到"本轮的新值"，下一轮循环仍读旧 `w`；
  要真用新变量就得复制循环/改递归，不是换个名字能解决的。
- **同文件对比**：`std/x509.qma` 有三处 `let start`，只有 `:306` 是
  `while` 游标（`:309` 递增）→ 改 `mut`；`:116`、`:549` 只算一次切片
  起点 → **保持不可变、一个字节没动**。这条对比说明是按声明逐个判断的。
- **为什么没有一处改成"新变量"**：本轮 22 处都是"同一逻辑值在循环/分支/
  懒初始化里连续更新"，不是"旧值已死、换个名字"那种可替换形态。最接近的
  候选是 `std/log.qma:67 m` / `std/aes.qma:22 v`（早返回可以绕开重绑定），
  但那样会改控制流 → 产物字节必变；本轮的硬判据是"根因文件产物 md5
  改前改后相同"（下表 13/13 相同），所以统一用 `let mut`。若下一版允许
  产物变化，这两处可以再按不可变风格重写。

**产物逐字节证明**（同一 `qlmc`；改前用去掉 `_check_immutable` 退出、只报告的
collector 编，改后用正常 `qlmc` 编，均 `-lib`；collector 对无违例模块与正常
`qlmc` 的产物逐字节相同，已用 `std/sha256.qma` 实测）：

| 根因文件 | 字节 | 改前 md5 = 改后 md5 |
|---|---:|---|
| `std/aes.qma` | 28 160 | `272c00839fe36f6e3f85d4ae155c8b57` |
| `std/httpdate.qma` | 16 384 | `5514875b3eb34845e5b2243edf00e7b1` |
| `std/json.qma` | 36 864 | `16aef6e0410be9e62899c98c4908d7f9` |
| `std/log.qma` | 17 920 | `6c8099d5750605f78baa53c255b55772` |
| `std/logfile.qma` | 25 600 | `17336569e612f72f36453180b27be7e2` |
| `std/rand.qma` | 7 168 | `8702895f143c5b72fe8de4cd8fba4ff7` |
| `std/regex.qma` | 40 448 | `cd820fb636defbaeabc31882d6072522` |
| `std/region.qma` | 8 192 | `ab99ad9d98aecb3fa2306d393d1493ff` |
| `std/sse.qma` | 26 624 | `67a3da3fe202c9183f907ba8ad268304` |
| `std/str.qma` | 24 064 | `54e5e18a8e748fb1f53567324b18c332` |
| `std/tls13.qma` | 60 928 | `22386aa8a4353ee44b98e572e51064af` |
| `std/ws.qma` | 36 864 | `c1437b3a4dc074371f70e685ece56a1f` |
| `std/x509.qma` | 120 320 | `4bae8fdd86dca0c368712fb7837300bd` |

**最终 qlmc 冷编**：`build/impl/qlmc.exe` 7 427 072 B，
md5 `c059cfbe86b8c2dcad3ebffc73447500`（`QLM_NO_CACHE=1`，343 s）。

**验收实测**（合并后口径；主线 v4.322 比任务书的 v4.321 多一个
`tests/selfhost/s107_udp_loopback.qma`，所以 `[2]` 组数是 102 不是 101）：

| 项 | 结果 |
|---|---|
| `bootstrap_test.py --strict` | `[0]` PASS 345.7 s；`[1]` PASS 11.6 s；**`[2]` 102/102 PASS**（1 组 `s50_syscall` 平台跳过）；`[2.5]` PASS rc=2；**`[3]` 不动点 PASS** 9.7 s |
| `qlmc_coverage.py` | **72 / 72** PASS（排除 `std/park_linux.qma` 平台模块 → 72/73） |
| `qlmc_test.py --qlmc build/impl/qlmc.exe` | **PASS=311 FAIL=0**。首次并行跑（与 bootstrap/coverage 同时）唯一失败是 `s67_thread_elf`：stdout 逐字节相同、退出码 rc=-11（wine 线程收尾）；空载单跑 20/20 全过，全套重跑 PASS=311 FAIL=0 —— 记为 wine 负载下的线程收尾 flake，与本步改动无关 |
| `std -lib` | **72/73**（72 可编 + `park_linux` 平台排除） |
| 文本门禁 | `check_names` / `check_origin` / `check_cases --strict` 全 PASS（107 夹具，103 可执行 / 4 依赖模块，差分覆盖 103/103） |
| `fmt --check` | NEED —— 改前基线同样 NEED（不是本步引入） |
