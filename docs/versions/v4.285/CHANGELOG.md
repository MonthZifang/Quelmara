# v4.285 — 取模归纳值直接作调用实参时，编译器产出的 PE 一启动就 page fault

- 日期：2026-12-12
- 版本：v4.285（base `7cdf034` = v4.282）
  > 版本号说明：本版原定 **v4.283**，因 v4.284（`tests/` 差分覆盖）先完成并推送，
  > 按推送顺序让位改成 **v4.285**；代码内容与原计划完全一致。
- 任务：**统一核心** —— 收 v4.280 CHANGELOG 里登记的那个 `_mod_ind_apply` 遗留缺陷。
- 影响面：`bootstrap/qlmc/qlmc.qma`（新增 `_opt_b_vreg`；`_opt_mark` /
  `_opt_dce` / `_opt_cse` 三处统一用它）、新夹具
  `tests/selfhost/s92_modind_arg.qma`、`tests/qlmc_test.py`（`CASES` 追加）。

## 现象

```quelmara
fn main() {
    let mut big = vec[int].new(3)
    let mut i = 0
    while i < 300 {
        big.push((i * 37) % 300)      // ← 取模归纳值直接作 push 的实参
        i += 1
    }
    print(big.get(299))
}
```

基线（v4.282）编译通过，但**产物一启动就崩**：

```
wine: Unhandled page fault on read access to FFFFFFFFFFFFFFFF
```

**不是运行期逻辑错，是编译产物带着一条"读未定义 vreg"的指令。**

## 根因：不是归纳变换插错位置，而是 `_opt_dce` / `_opt_cse` 的 use 计数判据与 `_opt_mark` 不一致

链条（每一步都有 `irdump` 证据）：

1. `vec[int].new(3)` 会先 `CALLRT` 分配 vec 头块，头块大小写在一条
   `CONST dst=5 imm=24` 里（**5 号 vreg**）；
2. 取模归纳把 `t = i*37; t % 300` 改写成「`v += 37`；`OP_CSUBNS v,v,0,300`」，
   原来的 `DIVC` 换成 `MOV r, v` —— **于是 `t = i*37` 这条 `BINI` 变成死代码**；
3. 第二次 `_opt_dce` 正确地把那条死 `BINI` 抹成 NOP，但递减 use 计数时
   **把 `b` 槽也当成 vreg** 减了一次 —— 而这条 `BINI` 的 `b` 是
   **子操作码 `OP_MUL = 5`**，不是 vreg；
4. 于是 **`use[5]` 被误减 1**（从 1 变 0），而 5 号 vreg 正是一条**仍被
   `ARG` 使用**的 `CONST 24`；
5. 同一个**倒序** `_opt_dce` 稍后扫到那条 `CONST`，看到 `use[5] == 0`，
   把它抹成 `NOP` —— `ARG a=5` 留着，读到一个垃圾寄存器 → 运行期 page fault。

`irdump` 各阶段对照（`irdump` + 临时插桩）的关键证据：

```
AFTER-LOADHOIST :  2  CONST dst=5 imm=24 ;  3  ARG a=5
AFTER-COPY2     :  2  CONST dst=5 imm=24 ;  3  ARG a=5     use[5]=1
AFTER-DCE2      :  2  NOP              ;  3  ARG a=5     ← CONST 被抹
```

**为什么"必须同时有 vec"**：判据是"子操作码的数字恰好等于某个**活跃 vreg**
的编号"。`OP_MUL = 5` 是固定的；只有当函数里存在 5 号 vreg 且它在归纳之后
仍然活跃时（vec 头块大小那条 CONST），误减才会落在一条真实的定义上。
所以：

* `print((i*37) % 300)`（无 vec）→ 不崩；
* `big.push(i)`（无 `%`）→ 不崩；
* `big.push((i*37) % 300)` → 崩。

## 修法：把"`b` 槽是不是 vreg"抽成**单一判据函数** `_opt_b_vreg(op)`

```quelmara
fn _opt_b_vreg(op: int) -> int {
    if op == OP_BINI || op == OP_CMPI || op == OP_DIVC ||
       op == OP_JCMPI || op == OP_CSUBNS { return 0 }   // b 是子操作码/立即数
    return 1
}
```

三处统一使用：`_opt_mark`（加法侧）、`_opt_dce`（减法侧）、`_opt_cse`
（复用已有结果时就地改 MOV 的减法侧）。第三处 `_opt_jcmpi` 的 `b` 递减
不需要改 —— `JCMP` 的 `b` **本来就是 vreg**。

> 这与 v4.279 的教训是同一个形状：**同一个判据出现在多处时，必须抽成
> 单一函数**，否则改一处忘一处。这次是"加法侧排除了、减法侧没排除"。

## 一般化：归纳类 pass **插入指令**时的安全边界（给下一个人看的规则）

这轮排查最初的假设是"`_mod_ind_apply` 把指令插进了调用实参序列"，
**实测否定了这个假设** —— 归纳插入的位置是对的（循环头前 preheader +
回边前的循环尾），坏在**插入之后仍按旧下标/旧计数工作的 pass**。
所以规则要写两层：

### A) 插入位置本身：哪些安全、哪些不安全

| 位置 | 安全？ | 理由 |
|---|---|---|
| 循环头 `LAB` **之前**（preheader） | ✅ 安全 | 只在入口执行一次；不影响体内求值顺序 |
| 循环体**末尾、回边 JMP 之前** | ✅ 安全 | 紧邻回边，体内后续无读者 |
| 两条**语句**之间（IR 的语句边界：上一条语句 dst 全部已消费） | ✅ 安全 | 求值序列在这里天然有屏障 |
| **调用实参序列中间**（`ARG` 链 / `CALL*` 之前） | ❌ 不安全 | 实参按序求值，插入会插进"求值-摆放"的中间；Win64 ABI 下还压 shadow space/栈参布局 |
| **一条指令与其消费者之间**（如 `BINI t=i*C` 与用 `t` 的 `DIVC`） | ❌ 不安全 | 该值还没算完；换成别的消费者语义就变 |
| 条件跳转/分支的**两侧之间**（跨基本块） | ❌ 不安全 | 破坏基本块边界，后续按基本块扫描的 pass（CSE/divmod fuse）全部失准 |

### B) 插入之后：**任何依赖下标/计数的数据结构都必须重算**

插入会让 `>= at` 的所有下标后移。必须重算的：`use[]` / `ndef[]` /
`vstart[]` / `vend[]`（`_ir_insert` 只负责 `vstart`/`vend`，**不碰 use/ndef**），
以及任何**按指令下标做键的缓存**。

**硬规则：一个 pass 里只要调用过 `_ir_insert`，它自己之后就不能再用
插入前算出的下标**；而 `_opt` 里后续的 pass 若依赖 `use`/`ndef`，必须在
插入 pass 之后重算一次（本仓的做法：`_opt_mod_ind` / `_opt_licm` /
`_opt_load_hoist` 之后统一重算 use/ndef，再跑第二次 DCE）。

## 验证

冷编：`build/impl/qlmc.exe`，**4m52s**，6557184 字节，md5 `632d6fd44839`
（基线 `9ac3b623…` 未覆盖）。

| 项 | 结果 |
|---|---|
| s92_modind_arg（新夹具） | PE 两侧 **IDENTICAL**（`modind arg ok`）、ELF 两侧 **IDENTICAL** |
| 改前必红 | 基线 v4.282：产出的 PE **page fault on read 0xFFFFFFFFFFFFFFFF**（rc=5） |
| 回归：v4.279/v4.280 的夹具 | `s90_str_escapes` / `s91_csubns_spill` / `t129_ds` / `t44_str` / `t46_json` 全绿 |
| `tests/qlmc_test.py --qlmc build/impl/qlmc.exe` | **PASS=248 FAIL=0**（本 worktree 基线 246 + s92 的 2 条断言 = 248）。合并进含 v4.284 的 HEAD 后，按"HEAD 基线 252"应为 **254** |
| `std/**/*.qma -lib` | **70/71**（唯一失败 `std/park_linux`，按设计排除） |
| `tests/selfhost/s*.qma` 全量 PE 编译 | **88 个**，失败集合与基线一致（仅 `s50_syscall`） |
| `bootstrap_test.py --strict` | **PASS**（含不动点 `stage-2 == stage-3`；`[2]` 是 **87/87 组**逐字节 + 1 组按平台跳过） |

## 附：发现但**不修**的相邻问题

`_opt_copy`（相邻拷贝传播）把消费者的 `b` 从 `d` 换成 `a` 时，只做了
`use.set(d, 0)`，**没有 `use.set(a, use.get(a)+1)`** —— `a` 的使用计数会少 1。
理论上可能让 `a` 的定义被 DCE 误删（与本次同类，但触发条件是"`a` 只有这一处
用且恰好被计数成 0"）。现有 243 条差分夹具没有触发它；按范围纪律不夹带，
下一版可以连同"计数增删必须成对"的检查一起看。
