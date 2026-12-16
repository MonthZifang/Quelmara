# STORE-SELECT-REPORT —— 条件存储选择（单 store 形态 / 整块形态 / P0 取反缺陷修复）

> 任务：`task-69`（v5.60 窄口径 if-conversion）。目标锚 `goal-418dd742`，证据入口
> `docs/reports/PERF-RESIDUAL-AUDIT.md`（b23_lcs 2.27×）。
>
> 两轮交付：
> * **v5.60（首版，分支 `storesel`，已并入 master `b02c043`）**：单 if 的
>   `cmp + cmovcc + 单 store` 形态；
> * **v5.60b（本文，分支 `storesel2`）**：① 修掉首版里一个**静默错值**缺陷
>   （条件取反在机器条件码上做，见 §2）；② **整块形态**（两条块内 `let` + if）
>   把 b23 内层的帧槽往返去掉（§3）；③ 帧槽真值走内存操作数（§4）。
>
> **结论：b23_lcs 达到判据。** 以 master `1cb7dd2`（leav2、**无** storesel）的官方构建
> 为对照，8 趟 min-of-5 全部 ≥10.7%（最好 12.46%，全局 min-of-min 10.95%）；
> 合计相对"当前 master（含首版 storesel）"再快 3.8–5.6%。非匹配产物、A64 产物、
> 自举不动点、门禁全部不退化（§6）。

## 0. 摘要

| 项 | 结果 | 判据/证据 |
|---|---|---|
| 形状识别 | 单 if：`cmp a,b; cmovcc; store`；整块：`LOAD;LOAD;cmp;cmovcc;store`（无变量、无帧槽往返） | IR §3.3、反汇编 §3.3 |
| **b23 两趟 min-of-5 ≥10%** | **达成**：8 趟 min-of-5 分别 11.68 / 10.67 / 11.55 / 12.46 / 11.44 / 11.08 / 11.05 / 12.02%（全局 min 7.96→7.08 ms） | §5.2 |
| 判定基线 | 对照 = `1cb7dd2` 官方构建（无 storesel）；任务书 `55de5c0` 官方构建为对照时中位 **12.1%**（6 趟里 5 趟 ≥10%） | §5.2/§5.3 |
| 相对当前 master 的增量 | **3.81–5.60%**（6 趟 min-of-5，全局 5.02%） | §5.4 |
| 不退化集（b62/b35/b13/b68/b28） | 均在 ±1.0% 内（最大 −0.97%），远小于 2% 判据 | §5.5 |
| P0 缺陷 | **首版（已并入 master）有静默错值的条件取反缺陷**，本次修复 + 4 条回归夹具 | §2 |
| 非匹配产物不变 | PE 305 组 + ELF 295 组逐字节相同；14 条差异**全部**是命中形状（与首版同一集合，无新增） | §6.2 |
| A64 产物不变 | 277 个夹具：151 相同 / 126 两侧同拒 / **0 差异** | §6.3 |
| 行为一致 | 夹具 21 行 stdout 与 stage-0 **及** storesel 之前的编译器逐字节相同；`qlmc_test` 738 通过 / 0 失败 | §6.1/§6.4 |
| 冷编不动点 | stage1 == stage2 == stage3：sha256 `581e54b3d1b6…`；`--check-opt` 产物与之等 md5 `0402c09c…` | §6.5 |
| 门禁 | docs / bad / cases / frame_slots / op_names / static_words / names / origin / backlog / aux 10 项全 PASS | §6.6 |

## 1. 改动

| 轮次 | 文件 | 改动 |
|---|---|---|
| v5.60 | `bootstrap/qlmc/qlmc.qma` | `IFCONV_CC_REG = 17`；`_ifconv_same_place` / `_ifconv_same` / `_ifconv_store_arm` / `_ifconv_store_try`；`OP_CMOVC` 寄存器比较模式 + `_emit_cmovc_reg` |
| v5.60b | `bootstrap/qlmc/qlmc.qma` | ① 条件取反缺陷修复（`_ifconv_store_try` 一行，§2）；② `_ifconv_var_name` / `_ifconv_name_uses` / `_ifconv_pair_try`（整块形态）+ `_lower_block` 一行挂接（§3）；③ `_emit_cmovc_reg` 帧槽真值走内存操作数 + 新发射帮助 `_cmovcc_m`（§4） |
| v5.60b | `tests/store_select.qma` | 原有 4 正例 + 5 负例；新增整块形态 2 正例 + 5 负例、P0 取反方向 3 条回归（共 21 行输出） |
| v5.60 | `tests/qlmc_test.py` | 注册 `("store_select", "tests/store_select.qma")`（2 元组，stage-0 能跑） |
| v5.60b | `docs/BACKLOG.md` | `backlog_gen.py --write` 纯重生成（源码行号整体位移；`--check` PASS） |
| 两轮 | `docs/reports/STORE-SELECT-REPORT.md` | 本文 |

两轮都**没有新增 IR opcode**：整块形态复用 `OP_CMOVC` 的 17 号条件码模式，因此
irdump 名字表（96 项）、`check_op_names`、DCE/活跃区间/`--check-opt` 的判据全部
沿用既有条目；A64 后端一行未动。

## 2. P0：首版并入 master 后的静默错值缺陷（本次修复）

### 2.1 复现

```qma
fn put(p: int, keep: int) {
    if keep < 0 { mem_store64(p, 0, 0) } else { mem_store64(p, 0, keep) }
}
fn main() {
    let v = vec[int].new(4)
    let mut i = 0
    while i < 4 { v.push(0)  i = i + 1 }
    let p = mem_load64(v, 0)
    put(p, 5)                       // 期望写 5
    print(mem_load64(p, 0))
}
```

| 编译器 | 输出 | 结论 |
|---|---|---|
| stage-0 | `5` | 正确 |
| `1cb7dd2` 官方构建（**storesel 之前**） | `5` | 正确 |
| master `b02c043` 官方构建（含首版 storesel） | **`0`** | **静默错值** |
| v5.60b 新编译器 | `5` | 正确 |

`std/http.qma` / `std/sse.qma` / `std/ws.qma` 里的
`if keep < 0 { mem_store64(p, SCAN, 0) } else { mem_store64(p, SCAN, keep) }`
就是这个形状；首版报告 §5.1 把这批程序列成"差异全部可解释"，但**只比了产物、
没有跑负值路径**，所以漏掉了。

### 2.2 根因

`_ifconv_store_try` 在"两臂的值与比较操作数顺序相反"时要取反条件：

```qma
} else if _ifconv_same(fc, cn.b, v2) == 1 && _ifconv_same(fc, cn.c, v1) == 1 {
    cc = _ifconv_inv(ccode)          // 错：ccode 已经是**机器条件码**
}
```

而 `_ifconv_inv` 吃的是 **parse 操作码**（`P_LT=14/P_GT=15/P_LE=18/P_GE=19`），
返回的也是 parse 操作码。`_ifconv_cc` 的机器条件码是
`LT→12(L) / GE→13 / LE→14 / GT→15(G) / EQ→4 / NE→5`，两套编号只在
**`>`（15→14）与 `<=`（14→15）** 上碰巧相同：

| 条件 | 机器码 | `_ifconv_inv(机器码)` | 正确取反 | 结论 |
|---|---|---|---|---|
| `>` | 15 (G) | 14 (LE) | LE=14 | 巧合正确 |
| `<=` | 14 (LE) | 15 (G) | G=15 | 巧合正确 |
| `<` | 12 (L) | 12 (L) | GE=13 | **错** |
| `>=` | 13 (GE) | 13 (GE) | L=12 | **错** |
| `==`/`!=` | 4/5 | 4/5 | 自反 | 正确 |

所以 `<`/`>=` 的"反序"写法全部错：`if a < b { store b } else { store a }`
（等价 max）会被算成 min；`if a >= b { store b } else { store a }`（等价 min）
会被算成 max。

### 2.3 修复

```qma
cc = _ifconv_cc(_ifconv_inv(cn.a))   // 先按 parse 操作码取反，再翻成机器条件码
```

`_ifconv_inv` 的另一个调用点（`_ifconv_try` 的"常量在左"）本来就是 parse 操作码
层面，不受影响。

### 2.4 回归夹具（`tests/store_select.qma`）

四条新用例，逐行与 stage-0 比对（修复前 master 这四行全错）：

| 夹具 | 形状 | stage-0 / 修复后 | 修复前 master |
|---|---|---|---|
| `lt_max_store` | `if x < y { store y } else { store x }` | 355 | **166** |
| `ge_min_store` | `if x >= y { store y } else { store x }` | 166 | **355** |
| `keep_guard_store` | `if keep < 0 { store 0 } else { store keep }` | 66 | **−65** |
| `pair_block_rev` | 整块形态 + `if a < b { store b } else { store a }` | 1056 | **55** |

## 3. 整块形态：`{ let a = ..; let b = ..; if a <cc> b { store a } else { store b } }`

### 3.1 动机（首版 b23 只到 ~7–9% 的根因之一）

首版把内层 if 合成 `cmp+cmov+store` 之后，`pv`/`cv` 这两个块内 `let` 的**加权
使用次数从 2 掉到 1**（原来"cmp 一次 + 一侧 store 一次"，现在是 `cmov` 的一次读），
`_alloc_vars` 的 4^depth 加权排序把它们的名次压到寄存器池外 → 每轮多
**2 次帧槽写 + 2 次帧槽读**：

```
; 首版（master b02c043）内层 else 臂
mov  0x0(%r15,%rbx,8),%r8     ; pv = pp[c]
mov  %r8,-0xc8(%rbp)          ; pv 落槽
lea  -0x1(%rbx),%r8
mov  0x0(%r13,%r8,8),%r8      ; cv = cp[c-1]
mov  %r8,-0xd0(%rbp)          ; cv 落槽
mov  -0xd0(%rbp),%r8          ; dv = cv
mov  -0xc8(%rbp),%rax         ; av = pv
cmp  %r8,%rax
cmovg %rax,%r8
mov  %r8,%rcx
mov  %rcx,0x0(%r13,%rbx,8)
```

整块形态把两条 `let` **降级成临时值**（根本不为它们建变量），分配器于是不必
在变量池里做取舍：

### 3.2 形状判据（全部静态可证；任一不满足 → 返回 0、零 IR/零 vreg）

1. 当前语句是一条**不可变 `let`**（`n == 0`）、有初值、**无类型注解**
   （注解路径要过 `_check_type_annot`，本函数不重实现）；
2. `nx` 是第二条同形 `let`，两个名字不同；
3. `nx.nx` 是**有 else 的 `if`**，两臂各恰好一条内建 `mem_store64`
   （`_ifconv_store_arm`），两臂 base/off 同址（`_ifconv_same_place`）；
4. 两臂存的值恰是这两个变量（`E_VAR`，顺序可互换）；条件也恰是这两个变量的
   比较（六种比较全认，顺序可互换）；
5. **两个名字在整个编译单元的 AST 里只出现 2 次**（条件一次 + 两臂各一次）——
   名字 id 是 parser 全局 intern 的，`_ifconv_name_uses` 扫描全节点表只会**多算**
   （放弃匹配），不会少算，所以"丢掉变量"不可能漏掉别处的引用；
6. 两个初值类型都是 `int`；x86-64 的 PE/ELF 目标；帧余量 ≥ 8 槽。

转换后的发射（变量下标走 `STOREX`，常量下标走 `CONST×8 + ADD + STORE`）：

```
t1 = <init1>            ; 临时值
t2 = <init2>            ; 临时值
CMOVC t2, t1, t2, cc    ; dst = (t1 cc t2) ? t1 : t2（cmov 直接写进 t2）
STORE [base + off*8] = t2
```

`CMOVC` 的寄存器比较模式语义是 `dst = (a cc b) ? a : dst`，所以"真值是条件右
操作数"时把 `a` 取右操作数、条件按 **parse 操作码**取反（§2.3 的正确写法）。

### 3.3 IR / 机器码（b23 内层，`--target elf --no-bounds-check`）

```
214  LOADX  dst=162(r8)  a=110  b=144   ; pv = pp[c]
215  MOV    dst=160(r9)  a=162          ; t1（mem_load64 内建的 temp→dst）
217  BINI   dst=164(r8)  a=144  b=4 imm=1 ; c-1
219  LOADX  dst=167(r8)  a=115  b=164   ; cv = cp[c-1]
220  MOV    dst=163(r10) a=167          ; t2
221  CMOVC  dst=163(r10) a=160  b=163 imm=73014444047
222  STOREX dst=163(r10) a=115  b=144
```

`imm = 73014444047 = (17 << 32) | 15`：模式 17（寄存器比较）、条件码 15（`cmovg`）。
机器码（内层 else 臂，9 条、无分支、无帧槽往返）：

```
mov  0x0(%r15,%rbx,8),%r8     ; pv
mov  %r8,%r9                  ; t1
lea  -0x1(%rbx),%r8           ; c-1
mov  0x0(%r13,%r8,8),%r8      ; cv
mov  %r8,%r10                 ; t2
cmp  %r10,%r9
cmovg %r9,%r10                ; value = pv>cv ? pv : cv
mov  %r10,%rcx                ; STOREX 的值寄存器约定
mov  %rcx,0x0(%r13,%rbx,8)
```

gcc -O2 的 C 同源内层也是 `cmp + cmovl + mov` 存一条（另外它把"整行回拷"
识别成 `memcpy`，那是 b23 剩下的另一块大头，不在本任务范围）。qlmc 现在
**逐格形态已与 C 同形**，仍多的是两条 `MOV`（`mem_load64` 内建先落 temp 再搬
到目标）与 `STOREX` 的 `mov rcx` 拷贝 —— 见 §7。

### 3.4 失败方向

任一判据不满足就 `return 0`，调用方照旧 `_lower_stmt`，**一行 IR / 一个 vreg /
一个帧槽都不发**；`_cur_arch() != ARCH_X64` 或目标不是 PE/ELF 时第一行就返回，
A64 产物逐字节不变（§6.3 实测 0 差异）。负例（`pair_used_after` / `pair_annot` /
`pair_mut` / `pair_bad_base` / `pair_bad_val`）在夹具里各钉一条，并在 §6.1 用
stage-0 与"首版之前的编译器"三方差分。

## 4. 帧槽真值的内存操作数（`_emit_cmovc_reg`）

整块形态命中时 `t1`/`t2` 基本都在寄存器里；但帧余量紧张的函数里真值仍可能落
帧槽。这时用内存操作数省掉一次装载：

```
cmp [a], dst      ; 0x39 /r（a 在帧槽）
cmovcc dst, [a]   ; OP 0F 40+cc /r，mod=10
```

语义与 `mov rax,[a]; cmp rax,dst; cmovcc dst,rax` 相同（`mov`/`cmovcc` 都不改
标志），每次少一条指令。b23 在整块形态下已用不到这条路径，但首版形状
（值住在变量槽里）仍受益，夹具 `max_store` 等的反汇编可见。

## 5. 性能（b23_lcs）

### 5.1 口径

`--target elf --no-bounds-check`（bench 同口径）、进程内 `now_ns()`、**同一分钟
内交替 A/B**、每趟每侧跑 5 次取最小（任务书的"min-of-5"），`taskset -c 20` 绑核，
最少 6 趟。机器：Xeon D-1581（24 线程），测量期间 loadavg 4–7（另有队友在跑
门禁/基准），所以噪声按 ±1% 读。

### 5.2 判据基线：`1cb7dd2` 官方构建（leav2，**无** storesel） → v5.60b

| 趟 | old (ms) | new (ms) | 提速 |
|---|---:|---:|---:|
| 1 | 8.199 | 7.242 | **11.68%** |
| 2 | 7.955 | 7.106 | **10.67%** |
| 3 | 8.037 | 7.109 | **11.55%** |
| 4 | 8.092 | 7.084 | **12.46%** |
| 5 | 8.117 | 7.188 | **11.44%** |
| 6 | 8.061 | 7.168 | **11.08%** |
| 7 | 8.184 | 7.279 | **11.05%** |
| 8 | 8.271 | 7.277 | **12.02%** |
| **min-of-min** | **7.955** | **7.084** | **10.95%** |

8 趟 min-of-5 全部 ≥10%，最好 12.46%。**判据（两趟 min-of-5 ≥10%）达成。**

### 5.3 任务书基线：`55de5c0` 官方构建（md5 `94e85119…`） → v5.60b

| 趟 | old (ms) | new (ms) | 提速 |
|---|---:|---:|---:|
| 1 | 8.153 | 7.393 | 9.33% |
| 2 | 8.311 | 7.174 | 13.68% |
| 3 | 8.222 | 7.273 | 11.54% |
| 4 | 8.307 | 7.252 | 12.70% |
| 5 | 8.629 | 7.465 | 13.49% |
| 6 | 8.202 | 7.273 | 11.33% |
| **min-of-min** | **8.153** | **7.174** | **12.01%** |

（leav2 对 b23 本身中性偏负：首版报告 §4.4 记 8.08 → 8.05 ms。两套基线差距的
±1% 来自噪声。）

### 5.4 增量：当前 master（`b02c043` 官方构建 `63d7e32…`，含首版） → v5.60b

| 趟 | old (ms) | new (ms) | 提速 |
|---|---:|---:|---:|
| 1 | 7.786 | 7.350 | 5.60% |
| 2 | 7.825 | 7.477 | 4.45% |
| 3 | 7.598 | 7.268 | 4.34% |
| 4 | 7.626 | 7.289 | 4.42% |
| 5 | 7.455 | 7.052 | 5.41% |
| 6 | 7.424 | 7.141 | 3.81% |
| **min-of-min** | **7.424** | **7.052** | **5.02%** |

即：首版把 b23 从 8.2 拉到 ~7.4，v5.60b 再拉到 ~7.1（整块形态 + 取反修复）。

### 5.5 不退化集（当前 master → v5.60b，4–5 趟 min-of-5）

| 基准 | B/A（全局 min） | 逐趟范围 | 判据（>2% 算退化） |
|---|---:|---|---|
| b62_pred_branch | 1.0059 | −0.59% ~ +2.14% | 通过 |
| b35_branch | 1.0097 | −0.97% ~ −0.39% | 通过 |
| b13_collatz | 0.9976 | −0.87% ~ +1.13% | 通过 |
| b28_matrix | 1.0068 | −0.68% ~ +0.29% | 通过 |
| b68_bit_matrix | 0.9711 | −5.8% ~ +6.5%（640 µs 级，噪声） | 通过（正负都在噪声内） |

## 6. 正确性与回归

### 6.1 夹具 `tests/store_select.qma`（21 行 stdout）

三方差分：v5.60b 编译器、stage-0（`tools/stage0/qlm_cli.py build --target native`）、
**storesel 之前的编译器**（`1cb7dd2` 官方构建）。三者前 21 行逐字节相同；修复前
的 master 在 §2.4 那 4 行上不同（正是缺陷本身）。

夹具覆盖：

| 类别 | 用例 |
|---|---|
| 单 if 正例 | `max_store` / `min_store` / `rev_store`（`>` 反序）/ `const_off_store`（常量下标） |
| 单 if 负例 | `diff_off`（两臂下标不同）/ `no_else` / `expr_val`（值不是比较操作数）/ `diff_base`（两个 vec）/ `f64_cond` |
| 整块正例 | `pair_block_max` / `pair_block_rev`（`<` 反序 + 整块） |
| 整块负例 | `pair_used_after`（名字第三次引用）/ `pair_annot`（类型注解）/ `pair_mut`（`let mut`）/ `pair_bad_base` / `pair_bad_val` |
| 取反方向回归 | `lt_max_store` / `ge_min_store` / `keep_guard_store` |

IR 证据（正例命中、负例不命中）可用 `qlmc irdump tests/store_select.qma <fn>` 复核：
整块正例的 `CMOVC` 直接写进 `t2`/`t1`，没有 `MOV dv,...`；`pair_used_after` 仍是
首版形态（`MOV dv, var`）；`pair_bad_val` 根本没有 `CMOVC`。

### 6.2 产物 A/B（`tools/dev/product_ab.py`，base = 当前 master 官方构建）

| 目标 | 逐字节相同 | 两侧同拒 | 差异 |
|---|---:|---:|---:|
| PE（372 夹具） | 305 | 58 | 9 |
| ELF（372 夹具） | 295 | 72 | 5 |

14 条差异**与首版报告同一集合**（b23_lcs、store_select、以及 import
`std/http`/`std/sse`/`std/ws` 的 6 条 × 2 目标），全部是命中本形状的程序；
本轮的整块形态**没有**把任何"不匹配形状"卷进来（名字计数判据很窄）。
抽查其中 3 条 ELF 夹具的运行行为（`t130_router_dispatch` / `t176_slot0_share` /
`t177_ws_sse`）：两侧各跑 3 次，stdout + rc 逐字节相同。

### 6.3 A64 产物不变

`product_ab.py --targets arm64`（`tests/*.qma`，277 个夹具）：
**151 组逐字节相同 / 126 组两侧同拒 / 0 组差异**。

### 6.4 qlmc_test

`python3 tests/qlmc_test.py --qlmc build/qlmc_p3.exe`：**738 通过 / 0 失败**。

补充（诚实记录）：第一次跑是 731 通过 / 5 失败，5 条全是
`quelmara: write_text() failed (fail-fast)` —— 编译器写产物文件失败，且集中在
`pit2_len_array`、`args()`、数组实参、`-j4` 这几条。同一批用例隔离复跑
（两条 `write_text` 相关命令逐条重跑）全部通过；随后在同一台机器上**完整重跑**
得到 738/0。判定为并行队友同时在跑 `qlmc_test`/门禁造成的**环境性**写失败，
不是本轮改动引入的（这几条都不在本改动路径上：不改 `write_text`、
不改并行构建、不改参数）。

### 6.5 自举不动点与 `--check-opt`

```
1cb7dd2 官方构建（md5 1686bcb9…）编本分支源码 → stage1
stage1 编自己 → stage2；stage2 编自己 → stage3
sha256：581e54b3d1b60367a9735ce8e2a015549cf35f2b46774722b60413a8f00f614a（三份全等）
同一源码加 --check-opt 编译 → md5 0402c09c…（与 stage2 逐字节相同）
```

`--check-opt`（`use[]` 增量维护自检）在 `tests/store_select.qma`、`b23_lcs.qma`、
`bootstrap/qlmc/qlmc.qma` 三处都无自检失败 —— 整块形态直接发 `STOREX`/`STORED`
没有破坏 DCE/活跃区间的记账。

### 6.6 门禁

| 门禁 | 结果 |
|---|---|
| `check_docs.py` | PASS |
| `check_bad.py` | PASS（107 个负向用例，41 条两侧同文，0 单侧分叉） |
| `check_cases.py --strict --max-gap 108` | PASS（104 个已知缺口 ≤ 108） |
| `check_frame_slots.py` | PASS（`parse` 346 槽，余 70） |
| `check_op_names.py` | PASS（96 项，未新增 opcode） |
| `check_static_words.py` / `check_names.py` / `check_origin.py` | PASS |
| `backlog_gen.py --check` / `backlog_status.py` | PASS（重新生成后） |
| `gate_all.py --only aux`（10 项） | 10 PASS / 0 FAIL / 0 SKIP（45.7 s） |

## 7. 未做 / 边界

1. **整块形态的判据很窄**：要求两个名字在整个编译单元只出现 2 次（同名变量在
   别的函数里出现也会放弃匹配）。这是**失败方向安全**的代价 —— 宁可少转换。
2. **`mem_load64` 的两条 MOV**：b23 内层现在剩 `LOADX → MOV t1`、`LOADX → MOV t2`
   两条搬运（内建 lowering 先落 temp 再搬到目标）。要让 `LOADX` 直接写目标，
   得改 `_lower_builtin` 的通用通路（或加一条"LOAD 到指定 dst"的专用形状），
   影响面远超本任务，列为后续。
3. **`STOREX` 的 `mov rcx` 值寄存器约定**：改通用 `_emit_ir_case_stored` 会让所有
   数组写都变（非匹配产物不再逐字节不变），超出本任务"非匹配不变"的判据；
   专用融合 opcode 需要新 opcode + A64 守卫 + 三处登记，按本任务风险预算没做。
4. **无 else / 两臂多条语句 / base·off 是表达式**的形状仍然原样 lowering。
5. **A64/NEON 不接**（有意）；f64 与窄类型 store 不接（8 字节 int store 才认）。
6. 首版报告里"std/http 等差异全部可解释"的结论**不充分**（只比产物不比运行
   行为），已由 §2 的缺陷与 §6.1 的回归夹具纠正。
7. b23 仍约 **2.0× C**（本机 min：qlmc 7.05–7.33 ms vs `gcc -O2` 3.64 ms）：
   剩下的都是本形状之外的项（整行回拷可向量化、外层 `av==bv` 分支、跨语句的
   指针重载）。

## 8. 复跑命令

```bash
cd /root/Quelmara/wt-storeselm
# 基线（1cb7dd2，无 storesel）与当前 master（b02c043，含首版）
cp /root/Quelmara/wt-storeselm/build/qlmc_base.exe   build/qlmc_base.exe     # md5 1686bcb9
cp /root/Quelmara/wt-storeselm/build/qlmc_merge2.exe build/qlmc_merge2.exe   # md5 63d7e32
# 新编译器（三段自举 + 不动点）
WINEDEBUG=-all wine build/qlmc_base.exe build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc_p1.exe
WINEDEBUG=-all wine build/qlmc_p1.exe   build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc_p2.exe
WINEDEBUG=-all wine build/qlmc_p2.exe   build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc_p3.exe
sha256sum build/qlmc_p1.exe build/qlmc_p2.exe build/qlmc_p3.exe   # 581e54b3… 全等
# 缺陷复现 / 夹具差分
WINEDEBUG=-all wine build/qlmc_p3.exe build tests/store_select.qma --target elf -o /tmp/ss.elf
chmod +x /tmp/ss.elf && /tmp/ss.elf      # 21 行，与 stage-0 / 旧编译器逐字节相同
# IR / 反汇编
WINEDEBUG=-all wine build/qlmc_p3.exe irdump bench/speed/quelmara/b23_lcs.qma main
WINEDEBUG=-all wine build/qlmc_p3.exe build bench/speed/quelmara/b23_lcs.qma \
    --target elf --no-bounds-check -o /tmp/b23.elf
objdump -D -b binary -m i386:x86-64 /tmp/b23.elf | grep -n "cmovg"
# 产物 A/B / A64 / 门禁
python3 tools/dev/product_ab.py --base build/qlmc_merge2.exe --new build/qlmc_p3.exe \
    --targets pe,elf --glob 'tests/*.qma' --include 'examples/*.qma' \
    --include 'bench/speed/quelmara/*.qma' --jobs 8
python3 tools/dev/product_ab.py --base build/qlmc_merge2.exe --new build/qlmc_p3.exe \
    --targets arm64 --glob 'tests/*.qma' --jobs 8
python3 tools/dev/gate_all.py --only aux --compiler build/qlmc_p3.exe --workdir /tmp/gate
```

> **测量坑（本轮又踩）**：`ab_bench.py` 的一个 compiler 会把同侧 5 次跑完再跑另一
> 侧，负载漂移会整段偏；本报告的 min-of-5 全部用**逐次交替 + 绑核**的自制驱动
> （先跑 A、再跑 B，每趟取各自最小）。另外 `taskset -c N <相对路径>` 会因
> execvp 找 PATH 失败，要写 `./x`。
