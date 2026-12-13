# v4.320 — f64 内存装载的静默错值（`§7.64` 从「潜伏」改判为**当前存在缺陷**）

> **版本号说明**：原定 v4.319，因生态三件套先落地，改号为 v4.320。

- 日期：2026-12-13
- 任务：**修产品编译器的静默错值**（不是加功能）
- 影响面：`bootstrap/qlmc/qlmc.qma`、新建 `tests/selfhost/s103_f64_field_cmp.qma`、`tests/qlmc_test.py`

## 一句话

**当前 qlmc 在 `v.x < v.y` 上返回 `false`（应为 `true`）** —— 不崩、不报错，只是比较结果反了。

## 根因 B（主因，新发现）：`_ty_maybe_f64` 的白名单漏掉全部**内存装载形态**

`_ty_maybe_f64` 的手写白名单只认字面量 / 变量 / 一元 / 二元，其余一律返回 `false`；
而它注释里写的「`_ty_of_expr` 会硬失败」**自 v3.73 起就过期了**（`E_VAR` 已改用 `_try_var`/`_let_ty`）。

于是 **`E_FIELD` / `E_INDEX` / `E_SLICE` / `E_CALL` / `E_METHOD` 全被当成 int**：

| 表达式 | 后果 |
|---|---|
| `if v.x < v.y` | `_lower_cond` 拿不到 f64 信号 → 走**整数 `OP_JCMP`**（比 XMM 槽 / 垃圾）→ 结果随机 |
| **`let d = v.x + v.y`** | **d 被推断成 int → 实测打出 `3`（应 `4`）** |

> **这就是 `§7.64` 原文「像按截断后的整数相加」的真相 —— 它本来就是整数相加。**

**修法**：`_ty_maybe_f64` 末尾兜底 `_ty_of_expr(...) == TY_F64`
（只向下递归、无环；`_ty_of_expr` 对未知名字安全）。

## 根因 A（§7.64 原文现象）：10 处 f64 发射点把 XMM0 硬编码成 scratch

`_vnew` 用 `vstart = len(ir)` 记起点；f64 临时值按 vstart 升序拿 **XMM0..3**。
而 `OP_LOAD` 的 f64 分支把 **XMM0 硬编码当 scratch**（`movsd xmm0,[rax]; _from_xmm(XMM0,dst)`）——
dst 也是 XMM0 时 `_from_xmm` 是 no-op → 下一条 f64 LOAD 的 scratch 直接踩掉上一条的结果。

**`XMM4/XMM5` 本来就是「恒空闲专用临时」（`XMM_SCR`），FCMP 路径已经在用它 —— 唯独 LOAD/STORE 忘了。**

### 审计表（10 处，逐点修）

| 位置（修前） | 写法 | 安全？ | 修法 |
|---|---|---|---|
| `OP_LOAD` f64 | `movsd XMM0` + `_from_xmm` | ❌ | dst 在 XMM 直装，否则 `XMM_SCR` |
| `OP_STORE` f64 | `_to_xmm(XMM0)` + `movsd` | ❌ | 源在 XMM 直存，否则 `XMM_SCR` |
| `OP_MOV`（任一侧 XMM） | XMM0 中转 | ❌ | 直搬 dst / 直出源 |
| `ITOF` dst 非 XMM | XMM0 中转 | ❌ | `XMM_SCR` |
| `FTOI` | `_to_xmm(XMM0,a)` | ❌ | a 在 XMM 直接用，否则 `XMM_SCR` |
| `FBIN` dst 非 XMM | `x = XMM0` | ❌ | `XMM_SCR` |
| `FBIN` b 从槽/GPR | `y = XMM1/XMM2` | ❌（XMM1/2 可分配） | 新增 **`XMM_SCR2`=5** |
| `F64IMM` dst 非 XMM | XMM0 中转 | ❌ | `XMM_SCR` |
| `FNEG` | XMM0 中转 | ❌ | dst XMM 或 `XMM_SCR` |
| `FCMP` b 从槽/GPR | `_to_xmm(XMM1)` | ❌ | `XMM_SCR2` |
| `FCMP` a | `XMM_SCR` | ✅ 既有约定 | 不改 |
| const XMM0-15 / SIMD imm 槽号 / `_gen_*` 运行库 / 序言尾声 | — | ✅（不在分配上下文） | — |

## 为什么 `s21_f64` 一直绿

**它只比较 f64 变量（住 XMM6-15），从不比较两个字段。**

## 验证

| 判据 | 结果 |
|---|---|
| `s103_f64_field_cmp`（28 行：6 种运算符 × 字段/数组/vec/切片、**同一表达式 4 个 f64 装载**的加强判据、对照组） | 四格**逐字节一致** |
| 加强判据（`if (a.x+a.y) < (b.x+b.y)`）修前 | **`0 1`**（stage-0 `1 0`） |
| `qlmc_test` | **PASS=301 FAIL=0** |
| `std -lib` | **71/71** |
| `bootstrap --strict` | `[2]` **99/99 逐字节**、**[3] 不动点 PASS 9.1 s** |
| `parallel_j4_gate --runs 100` | **100/100** |
| `s21_f64` 第 26 行 | **4** |
| `elf_diff` f64 组 | **5/5 PASS** |

**现场证据**：`build/impl/f64_764/`（trigger/fixed 二进制、IR diff、asm diff、全部门禁日志）。

## 教训

1. **「同一约定在多消费点没贯彻」是本次会话第 N 次**：
   v4.279 两份转义表 / v4.285 `use` 计数三 pass / v4.317 parfor 四收集器 / **v4.320 XMM scratch 十点**。
2. **注释会过期，而且过期的注释会阻止你发现 bug** —— `_ty_maybe_f64` 那句
   「`_ty_of_expr` 会硬失败」自 v3.73 起就不成立了，于是白名单的"漏"被当成"安全默认"。
   **凡注释断言"某处会失败"，都该有一条测试钉住它。**
3. **`§7.64` 原文「无法稳定复现」被推翻**：无需任何编译器扰动，当前 HEAD 编译器在 `s103` 上
   21 行里错 **8** 行。
