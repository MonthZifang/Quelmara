# INDUCT-LEA-REPORT —— 归纳变量强度削减 + LEA/内存操作数寻址（task-5）

> 目标锚：`goal-418dd742`（性能追平 C）。本文件是 **v5.63 施工报告**：
> 逐项两趟 A/B、76 项全表回归、根因、判据与反例。
>
> 分支：`licm-lea-17`（基于 master `01f17508`）　
> 基线编译器：`build/qlmc.exe`（1,828,864 B，
> sha256 `def795281dcd719572ea749d207dc598e72ba5395d6485fa9b8078f533756c32`，
> 与 `docs/reports/V562-PERF.md` 的测量用编译器逐字节一致；冻结副本
> `/tmp/licm-lea/base/qlmc_base.exe`）
> 测量环境：同 `V562-PERF.md`（Linux 7.0.0-44 x86_64，Xeon D-1581，gcc 15.2.0）
> 纪律：不改 `VERSION`（发版统一改）、不改 `tools/stage0/**`（stage-0 是差分
> 基线，本任务只让 qlmc 更强，不改参考实现）。

---

## 0. 方案（先写方案再改编译器，R2）

### 0.1 起点证据：差距是"每轮多 2–7 条"，不是算法

`PERF-RESIDUAL-AUDIT.md` §0 第 (2) 类"标量指令选择质量"。本任务开工前用
基线编译器把五个目标基准重新 `--target elf` 编出、`objdump` 逐条数内层循环
（`tools/dev/dumpasm.py` 不支持 ELF，本次用 `capstone` 按 program header
反汇编，脚本口径见 §7）：

| 基准 | qlmc 内层/轮 | C(-O2) 内层/轮 | 多出来的是哪几条 |
|---|---:|---:|---|
| `b28_matrix` | 9 | 6 | `mov r8,r12; add r8,rbx`（`ko+j` 每轮重算）+ `mov r9,[rbp-0x128]`（`av` 落槽后每轮重载） |
| `b14_fibiter` | 17 | 11 | `mov rbx,r13; add rbx,r14`（`t=a+b` 的 2-address 搬移）+ DIVC 序列的符号分离 |
| `b72_sort_insert` | 10 | 8 | `mov r12,r8`（`let ay = ap[y]` 的"临时值→变量"搬移） |
| `b18_insertion` | 10 | 8 | 同 `b72`（同一形状） |
| `b45_accumulate` | 7 | 5 | `mov r8,r14` / `mov r14,r8`（`s = s*n + k` 的两次搬移） |
| `b44_stack_sim` | 12 | 10 | `movabs magic` 在循环内（常数除法序列）+ `mov r15,r8` |

IR 层证据（`qlmc irdump <src> main`，与上表一一对应）：

```
b45: 36 MUL  dst=27(r8)  a=22(r14) b=19   ; t = s*n
     37 ADD  dst=22(r14) a=27     b=24   ; s = t + k     ← 消费者写的就是生产者读的变量
b72: 90 LOADX dst=67(r8) a=14 b=58        ; ay
     91 MOV   dst=65(r7) a=67             ; 变量 ← 临时值（单定义单使用）
b28: 303 ADD  dst=225(r8) a=210(r12) b=220(r3)   ; ko+j
     305 LOADX dst=227(r8) a=198 b=225
b14: 30 ADD  dst=25(r6) a=19(r13) b=21(r14)      ; t = a + b（dst≠a）
```

### 0.2 三条窄口径 pass + 一条发射器选择

按"**先证形状、再改一个字节**"的最小化原则，本任务只动四个点：

| # | 名字 | 位置 | 做什么 | 关掉它 |
|---|---|---|---|---|
| P-A | `_opt_inplace`（MOV 就地化 / 生产者重定向） | 优化期，`_opt_and_test` 之后 | `T = op ...` 后面紧跟 `MOV V = T`（T 临时值、单定义、单使用）→ 把生产者的 `dst` 直接改成 `V`，`MOV` 改 `NOP` | `--no-inplace` |
| P-B | `_opt_chain_add` 扩到 MUL | 优化期，链式累加融合 | `T = V * X` → `V = T + Y` 两条变 `V = V * X` → `V = V + Y`，零搬移 | `--no-inplace` |
| P-C | LEA 折叠 `base+index` | **发射期**，`_emit_binop` | `ADD d = a + b`（三者都在寄存器、`d != a`）→ `lea d, [a + b]` 一条 | `--no-lea` |
| P-D | `i*C` 累加器 | 优化期，`_opt_mod_ind` 之后 | 见 §0.3 | `--no-induct` |

**为什么 P-C 在发射期而不是 IR 期**：IR 是 3 地址的，`ADD d,a,b` 本身没错；
多出来的那一条是"x86 是 2 地址"造成的。在发射期选 `lea` 既不改 IR、不改
寄存器分配、也不改 `use/ndef`，是这条优化唯一不引入新风险的位置
（与 `_emit_bini_peephole` 同一先例）。

**P-C 的对齐口径**（LEA-V2 的血泪）：task-68 实测 `disp8` 短编码把 b13 的
循环尾推过 16 字节边界，慢 12–14%。但本条的 `lea [base+index]` 是
**3–5 字节 vs `mov`+`add` 6 字节**，缩短是必然的；缓解手段是仓库默认
`[build] loop_align = 16`（`run.py` 逐基准传给 qlmc），循环头仍按 16 对齐
填充。实测定论见 §3：**全表无 >2% 真实回归**才收，否则回退。

### 0.3 P-D：`i*C` → 累加器（窄口径）

只认这一形状（就是审计点名的 `i*2+1`）：

```
LAB head
  q : BINI t = i, OP_MUL, C          ; t = i*C        （t 临时值/单定义/单使用）
  q2: BINI u = t, OP_ADD, K          ; u = t + K      （u 临时值/单定义）
  ...   u 的全部使用都在 [head, backedge)
      BINI i = i, OP_ADD, S          ; 归纳变量自增（S 常量）
      JMP head                       ; 回边
```

→

```
CONST acc, i0*C + K                  ; i0 = i 在 head 之前的 CONST 定义值（编译期算）
LAB head
  q : BINI acc = acc, OP_ADD, C*S    ; 一条顶原来两条
  ...
```

`i0` 由 `_const_before(ir, i, head)` 取 —— 只认"循环前最后一条定义 i 的指令是
`CONST`"，否则不做（保守）。**安全闸**（任一不满足就不做）：

① 回边 `JMP` 的目标标签**只能被这一条回边引用**（与 `_rotate_one` ③ 同一判据）
   —— 有 `continue` 时会多一条 `JMP head`，那条路径上累加器没被加过，
   会静默错值；
② `i` 在整个循环里**只被 `BINI i += S` 这一处写**（循环内写 `i` 的负向夹具靠这条拒绝）；
③ `i*C` 的溢出语义不可等价的情形不做：`C*S`、`i0*C+K` 必须都在
   `[-2^62, 2^62)` 内（乘 4 之后仍不越 64 位，编译期可判）；
④ `t`/`u` 都是临时值（`vpin==0`）、单定义、`u` 的使用全在循环内；
⑤ 循环内**没有调用/`MEMCPYN`/`STORE*` 写别名**需要重算的依赖（本 pass 只改
   纯算术的 vreg，不碰内存，故这条只用于排除"`u` 被跨迭代保存"的情形：
   要求 `u` 的 `vend` 落在回边之前）。

### 0.4 负向（必须逐字节不变）

`tests/loop_induct_neg_*.qma` 覆盖审计里点名的三类不可等价：

1. **循环内写 i**：`while ... { t = i*2; i = i + (j % 3) }` —— i 的步长不是常量；
2. **别名**：`i*2` 的结果跨迭代存进数组（`u` 的 `vend` 越过回边），累加器
   会少加一次；
3. **溢出语义**：`C*S` 或 `i0*C+K` 越界（`C` 极大 / `S` 为负）；
4. **回边多入口**：`continue` 直接跳 `head`。

负向夹具的判据是 **`--no-induct`/`--no-lea`/`--no-inplace` 全关时产物与基线
逐字节相同**，且**默认开启时这些夹具的产物也与基线逐字节相同**（= pass 真的
拒绝了它们，而不是悄悄改了语义）。

---

## 1. 实现

（见 §2 之后的逐 pass 说明；每子步一个 commit）

---

## 2. 逐项两趟 A/B

（待填：测量结果）

---

## 3. 76 项全表回归

（待填）

---

## 4. 根因结论

（待填）

---

## 5. 三端夹具

（待填）

---

## 6. 门禁

（待填）

---

## 7. 复跑命令

（待填）
