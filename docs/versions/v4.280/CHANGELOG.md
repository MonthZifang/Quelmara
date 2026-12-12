# v4.280 — `OP_CSUBNS` 在累加器溢出到帧槽时退化成"无条件减"

- 日期：2026-12-12
- 版本：v4.280（base `71f3518` = v4.277）
- 任务：**统一核心** —— 收 `tests/t129_ds` 的「扩容后升序」分叉（取模归纳的代码生成）。
- 影响面：`bootstrap/qlmc/qlmc.qma`（`_emit_csubns` 一个函数）、
  新夹具 `tests/selfhost/s91_csubns_spill.qma`、`tests/qlmc_test.py`（`CASES` 追加）。

## 现象

```
tests/t129_ds.qma : qlmc rc=1 [assert failed: 扩容后升序]   stage-0 rc=0 [ds ok]
```

插桩后看到真正错的是 **`(i * 37) % 300`**：qlmc 得到 `0, -263, -526, -789…`
（= `37i - 300i`，**每一轮都减了 300**），而不是 `0, 37, 74, …`。

## 根因

v3.90 起，循环里的 `(i * C) % D` 会被**取模归纳**（`_opt_mod_ind`）改写：

```
前导：      v = (k*C) % D          ← 编译期常量
循环体尾：  v += C
            OP_CSUBNS v, v, 0, D   ← ">= D 才减 D"（无分支条件减）
```

而 `_emit_csubns` 的旧实现是：

```
mov rax, src ; sub rax, imm ; cmovns d, src
```

`_cmovns(dst, src)` 的语义是「**src** 非负则 `dst = src`」，所以 `src` 必须是
**减完**的值。但 **`a` 溢出到帧槽时 `src` 就是 RAX 本身**（`src` 默认值 RAX，
而 `_to_reg(fc, RAX, ins.a)` 就地装入）—— `cmovns RAX, RAX` 是**空操作**，
条件减**退化成无条件减**。

`irdump` 证据：同一个循环在"正确版"里累加器在 `r13`（寄存器）、在"错误版"里
在 `s31`（帧槽）——**同一条 IR 序列，只因溢出与否而一个对一个错**。

## 修法

**原值先落 RDX**（发射器保留、永不持有 vreg 的暂存），两条路径都覆盖：

```
_to_reg(rdx, a)                 ; rdx = 原值
mov rax, rdx ; sub rax, imm     ; rax = 减完（SF 反映"减完是否为负"）
[寄存器 dst]  mov d, rdx ; cmovns d, rax
[帧槽   dst]  cmovns rdx, rax ; store [rbp-off], rdx
```

**RDX 保留的依据已写进函数注释**：① `OP_RETAGG` 分支的 v2.51 注释
「必须先落到 RAX/RDX 再搬 —— 它们发射器保留、永不持有 vreg」；② 分配器两个池
都不含它们（临时池 R8–R11、变量池 RBX/R12–R15/+RDI/RSI）。并显式写了
⚠️「若将来把 RDX 加进分配池，这里会静默错编」。

## 一般化：这类 bug 的夹具必须"实测红过"，不能靠推理

> **`_emit_csubns` 属于"只在特定寄存器分配结果下发作"的 bug**（与 v4.269 的
> `opt_schedule` 同类）：触发条件是"某操作数溢出"，而溢出与否取决于分配器，
> **跟源码里的写法无关**。
>
> 构造夹具时踩到的事实：**"靠加大函数逼溢出"不是可靠手段** —— 我试了
> 10 / 14 / 18 个局部变量 + 循环内 12 次调用等**6 种"制造压力"的写法，
> 基线全部不红**；同一份代码换个形状（把 `%` 的结果从"作函数实参"改成
> "累加"）就不进溢出路径。
>
> **可靠办法：从"已知红的形状"出发（t129 的 RingBuf 压力段 + 堆扩容 + LCG），
> 只做最小改动，并且每次改动后重新验证"仍然红"。** 本夹具就是这么做的 ——
> 加一行末尾标记后重验基线，确认仍 `assert failed: 扩容后升序`。

## 零回归

改动只落在 `_emit_csubns`（一个函数），`qlmc_test` 242 条差分为 0 失败
（= 242 个夹具产物与 stage-0 逐字节相同），`std -lib` 70/71 与基线一致，
`bootstrap_test.py --strict` 的**不动点 PASS**（改了代码生成，这条必跑）。

## 验证

| 项 | 结果 |
|---|---|
| t129_ds | PE 两侧 **IDENTICAL**（rc=0，`ds ok`）；ELF 两侧 **IDENTICAL** |
| s91_csubns_spill（新夹具） | PE **IDENTICAL**、ELF **IDENTICAL**（`csubns ok`） |
| 改前必红 | 基线 qlmc：`assert failed: 扩容后升序`，rc=1（`37i % 300` 得 `-263i`） |
| `qlmc_test --qlmc build/impl/qlmc.exe` | **PASS=242 FAIL=0** |
| `std/**/*.qma -lib` | **70/71**（仅 `std/park_linux`，按设计） |
| `tests/selfhost/s*.qma` 全量 | 85 个，失败集合不变（仅 `s50_syscall`） |
| `bootstrap_test.py --strict` | **PASS**（stage-1/2/3 + 不动点 `stage-2 == stage-3`） |

## 本版不修（下一版直接用）

同一轮排查里发现**第三个独立缺陷**：**取模归纳的值直接作调用实参时，编译器
崩在 page fault（read -1）**。最小复现：

```quelmara
fn main() {
    let mut big = vec[int].new(3)
    let mut i = 0
    while i < 300 {
        big.push((i * 37) % 300)
        i += 1
    }
    print(big.get(299))
}
```

基线 qlmc 与修后 qlmc 都崩（`vec index out of bounds` / page fault on
`0xFFFFFFFFFFFFFFFF`）→ **与 `_emit_csubns` 无关**，属 `_mod_ind_apply` 在
"调用实参序列"里的插入位置问题（同一条 `(i*37)%300` 改成累加或经函数调用
就正常）。

**本版不修（范围纪律）**：一版里已带了两件语义分叉 + 一件工具链，再夹第四件
会让 CHANGELOG 变流水账、回滚粒度散掉。下一版直接从这个最小复现开始。
