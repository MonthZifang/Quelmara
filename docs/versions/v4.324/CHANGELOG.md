# v4.324 — C 互操作：现状精确化 + 三路线权衡 + 回调 thunk 方案（**只出方案**）

- 日期：2026-12-13
- 版本：v4.324（**调研版：不改编译器、不改 `VERSION`、不写实现**）
- 分支：`v4326`；本工作树实际 HEAD 为 **`cbc0b7a`**（v4.322 收口提交）。
  任务书写的基线 `005c34f` 在本仓库**不是有效对象**（`git cat-file -t 005c34f`
  → `fatal: Not a valid object name`），见 §0.6。
- 任务来源（用户原话）：

  > 注定是孤岛。自研调用约定（RDI RSI RDX RCX，不是 Win64 也不是 SysV），
  > `@ffi` 只能声明式调 Win64 标量，没有回调 thunk —— 所以没法接
  > `EnumWindows` 这类 API，也没法被 C 调用。C 互操作是零。

- 本文所有**仓库内**结论都带 `文件:行号`；Win64 / SysV 属于外部标准，另注链接。
- **本版没有跑冷编**。§2.5 的探针用的是同基线提交的现成
  `wt-v4323/build/qlmc.exe`（首次 1,145,856 B / md5 `06629d1f…`；该文件
  随后被同机其他构建覆盖为 7,700,480 B，**两版复跑结果一致**）与
  `tools/stage0`（Python），编译各只花 0.1–1.6 s，**不是**自举冷编。

---

## 0. 先校正六条口径（这张表决定后面所有结论怎么读）

| # | 用户口径 | 实查 | 证据 |
|---|---|---|---|
| 0.1 | 调用约定是 `RDI RSI RDX RCX`，不是 Win64 也不是 SysV | **只对 stage-0（`./quelmara build`，Python 后端）的整数参数顺序成立**。qlmc（stage-1，自举编译器）的整数参数是 `RCX/RDX/R8/R9`。**项目现在有两套约定，不是一个。** | `tools/stage0/qlm_native.py:44`；`bootstrap/qlmc/qlmc.qma:6181-6195` |
| 0.2 | `@ffi` 只能声明式调 Win64 标量 | **对 stage-0 成立**（形参/返回白名单 `int/bool/f64/f32/void`，编译期拒绝 `str`/struct）。**对 qlmc 不成立**：qlmc 的 `@ffi` **没有任何类型闸**，`str`/struct/聚合返回都能编过，其中 `f64` 会被静默错编。 | `tools/stage0/qlm.py:997-1005`；`bootstrap/qlmc/qlmc.qma:4096-4119`、`4737-4762` |
| 0.3 | C 互操作是零 | **不是零，是两个后端各有一半，且互补**：stage-0 的「调出去」是对的（`@ffi` 真 Win64，含 XMM 类），但「被 C 调」是错的（Windows 用 `RCX` 传参，它读 `RDI`）；qlmc 反过来（整数回调已可用，`f64` 调出去静默错）。 | §2.5 的 6 个探针；§1.2/§1.3 |
| 0.4 | `bench/speed/run.py` 有 79 个基准 | **本树 76 个**。`BENCHES` 列表 76 项，`run.py` 自己的注释也写「全量 76 项」。 | `bench/speed/run.py:312-398`、`run.py:1136`、`run.py:1261` |
| 0.5 | `EnumWindows(hwnd, callback, lparam)` | `EnumWindows` 是 **2 参**（`lpEnumFunc, lParam`）；3 参的是 `EnumChildWindows(hWndParent, lpEnumFunc, lParam)`。回调 `WNDENUMPROC` 也是 2 参（`HWND, LPARAM`）。 | [MS: EnumWindows](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-enumwindows)、[MS: EnumChildWindows](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-enumchildwindows)、[MS: EnumWindowsProc](https://learn.microsoft.com/en-us/previous-versions/windows/desktop/legacy/ms633498(v=vs.85)) |
| 0.6 | 基线 `005c34f` | 不存在。本树 HEAD `cbc0b7a`；相邻工作树 `wt-v4323` 同为 `cbc0b7a`，`wt-v4325` 为 `8a30417`。 | `git rev-parse HEAD`；`git cat-file -t 005c34f` |

> 一句话：用户的直觉（"自研 ABI"）**在 stage-0 的浮点/聚合细节上是对的**，
> 但"寄存器顺序不是 Win64 也不是 SysV"只在把两套编译器混着说时成立。
> 分开看，**stage-0 的整数 GPR 约定就是 SysV 形状，qlmc 的整数 GPR 约定就是 Win64 形状**；
> 真正两边都"自研"的是 **f64 走通用寄存器位模式** 与 **聚合按地址+拷贝**。

---

## 1. 现状：两套调用约定（精确表）

### 1.1 先分清"谁编的产物"

| 入口 | 驱动器 | 代码生成 | 产物 ABI |
|---|---|---|---|
| `./quelmara build` / `quelmara.cmd` | `tools/stage0/qlm_cli.py`（Python） | `qlm_native.py` + `qlm_pe.py`（Win）/ `qlm_native.py`（ELF） | **stage-0 约定** |
| `build/qlmc.exe build` | `bootstrap/qlmc/qlmc.qma`（Quelmara 写的 stage-1） | 同一文件里的 `_emit_*` | **qlmc 约定** |
| `bench/speed/run.py` | 优先 `$QLMC`，否则 `build/qlmc.exe` | 同上 | **qlmc 约定** |

- `./quelmara` 只是 `python3 tools/stage0/qlm_cli.py "$@"`：`quelmara:1-8`。
- 基准默认用 qlmc：`bench/speed/run.py:698-701`。
- 所以**性能数字（76 基准）衡量的是 qlmc 约定**；普通用户敲 `quelmara build`
  拿到的是 **stage-0 约定**。两者不同，这是本文最重要的上下文。

### 1.2 stage-0 的约定（Python 后端）

| 维度 | 规则 | 源码 |
|---|---|---|
| 前 6 个整数/指针实参 | `RDI, RSI, RDX, RCX, R8, R9` | `tools/stage0/qlm_native.py:44` |
| 第 7 个起 | 调用方 `sub rsp, 8n`，写 `[rsp+8j]`；被调方读 `[rbp+8*(2+nsaved)+8j]`。**方向：高地址、按出现顺序递增**（无 shadow） | `qlm_native.py:12881-12888`、`12893-12903`、`13724-13731` |
| shadow space | **内部调用没有**。只有调 Win32 / `@ffi` 时临时 `sub rsp, 32+8n` 并补齐 16 | `qlm_pe.py:124`、`162` |
| 16 字节对齐 | 序言按 `rbp_mod = (8-8*(n+1))%16` 补偿，函数体 `rsp≡0`；**但栈实参区只 `sub 8n`、不补齐 16** → 奇数个栈实参时 `call` 点 `rsp≡8`。本版用 7 参探针反汇编确认：`sub rsp,8` 后直接 `call`，call 点确实是 `rsp≡8`；Wine 10.0 上仍能跑通（Wine 容忍），真实 Windows 不保证 | `qlm_native.py:13975-13982`、`12881`；探针反汇编 `14000115e-14000119b` |
| 标量返回 | `RAX`；**f64 也按位模式走 RAX**，不是 XMM0 | `qlm_native.py:13531-13539`、`12696-12707` |
| 聚合返回 | 调用方开出参槽；隐藏指针作**第 0 个实参（RDI）**，其余实参顺延；**返回时 RAX=0，不是出参指针** | `qlm_native.py:4840-4852`、`6959-6972`、`6170-6182` |
| 被调用者保存 | `RBX, RBP, R12-R15`；`POOL` 里的 `RSI/RDI` **不在** `CALLEE_SAVED` → 易失 | `qlm_native.py:42-43`、`13964-13967` |
| 调用者保存 | `RAX, RCX, RDX, RSI, RDI, R8-R11`（+ `XMM0-5`） | `qlm_native.py:42-45`、`50-55` |
| XMM 约定 | `XMM0-3` 临时池、`XMM4/5` 编码临时、**`XMM6-15` 非易失**（Win64 形状，SysV 不是） | `qlm_native.py:50-55`、`13976-13982` |
| 线程入口 | Win32 `ThreadProc` 参数在 `RCX`；wrapper 用 `winargs` 读进来，再按**内部 ABI** 调用户函数 | `qlm_native.py:4453-4461`、`6838-6849` |

> **结论 A**：stage-0 的**整数标量**约定 = **SysV**（参数顺序、易失集合、
> callee-saved 集合、无 shadow、栈实参在返回地址之上）。
> 偏离 SysV 的是：**f64 走 GPR 位模式**、**XMM6-15 非易失**、
> **聚合返回 RAX=0**、无变参 `AL`。
> 注意："SysV 形状"只对 **Linux C** 的整数调用有意义；本项目的 `@ffi`
> 只在 Windows PE 上实现，而 Windows C 用 Win64 → stage-0 产物**仍然不能**
> 被 Windows C 直接调用（P1 的页故障就是证据）。

### 1.3 qlmc 的约定（stage-1，自举编译器）

| 维度 | 规则 | 源码 |
|---|---|---|
| 前 4 个整数/指针实参 | `RCX, RDX, R8, R9` | `bootstrap/qlmc/qlmc.qma:6181-6195` |
| 聚合返回占位 | sret 隐藏指针占第 0 个实参（`RCX`），其余实参顺延；此时 `nreg=3` | `qlmc.qma:7254-7256`、`10097-10103`、`8283-8292` |
| 第 5 个起 | `[rsp+32+8k]`；`stk=32+8n` 补齐 16；**32 字节 shadow 恒在帧里**（`fb=units*8+32`）。方向：高地址、按出现顺序递增 | `qlmc.qma:7258-7296`、`17346-17365` |
| 16 字节对齐 | `call` 点 `rsp≡0`；序言按入口 `rsp≡8` 推导，`(nsaved+1)` 为偶数时多补 8 | `qlmc.qma:17378`、`17406-17421` |
| 标量返回 | `RAX`；**f64 位模式也在 RAX**（`movq xmm→rax` / `movq rax→xmm`） | `qlmc.qma:16443-16448`、`14028-14038` |
| 聚合返回 | sret 隐藏指针在 `RCX`；`RETAGG` memcpy 到 `[sret]` 后 **RAX=sret** | `qlmc.qma:16917-16939` |
| 被调用者保存 | `RBX, RBP, RSI, RDI, R12-R15`（用到才 push）；`XMM6-15` 用到才存 | `qlmc.qma:6209-6243`、`17378-17435` |
| 调用者保存 | `RAX, RCX, RDX, R8-R11`；`XMM0-5` | `qlmc.qma:6246-6251`、`5702-5706` |
| 聚合形参 | 按**地址**传，被调方 `COPY` 进自己的帧（不是 C 的按值） | `qlmc.qma:10157-10168`、`8560-8590` |
| ELF 特例 | `RSI/RDI` 不进变量池 → 变量寄存器 7→5 | `qlmc.qma:6227-6243` |
| 帧上限 | `>4096 B` 编译期 fail-fast（没有栈探测） | `qlmc.qma:17366-17373` |
| `sub rsp,8` 的记录 | 手写运行库从 `rsp≡8` 的入口直接 `call` 会让被调方错位 8，必须先补 8；与本文的 `rsp≡0` 口径同源 | `docs/04-compiler.md:555-563` |

> **结论 B**：qlmc 的**整数标量**约定 = **Win64**（参数寄存器、shadow、
> 栈实参位置、callee-saved 集合、`call` 点对齐全部对上）。
> 偏离 Win64 的是：**f64 走 GPR 位模式**、**小聚合不按值**、
> **结构体布局不是 C 布局**（字段一律 8 字节）、无变参 `AL`、无 `.pdata`。

### 1.4 与 Win64 / SysV 的逐项差异

Win64 规范见 [MS x64 calling convention](https://learn.microsoft.com/en-us/cpp/build/x64-calling-convention?view=msvc-170)；
SysV 见 x86-64 psABI。下表 `✅` = 一致，`⚠️` = 部分/有条件，`❌` = 不一致。

| 维度 | qlmc | stage-0 | Win64 要求 | SysV 要求 |
|---|---|---|---|---|
| 整数参数顺序 | ✅ `RCX RDX R8 R9` | ✅ `RDI RSI RDX RCX R8 R9` | `RCX RDX R8 R9` | `RDI RSI RDX RCX R8 R9` |
| 浮点参数 | ❌ 走 GPR 位模式 | ❌ 走 GPR 位模式 | `XMM0-3`，与整数**独立计数** | `XMM0-7` |
| 浮点返回 | ❌ `RAX` | ❌ `RAX` | `XMM0` | `XMM0` |
| 第 5+ 栈实参位置 | ✅ `[rsp+32]` 起 | ✅ `[rsp+0]` 起（SysV 口径） | `[rsp+32]` 起 | `[rsp+0]` 起 |
| shadow space | ✅ 32 B 恒留 | ❌ 无（仅 Win32/@ffi 临时开） | 32 B | 无 |
| `call` 前 `rsp≡0` | ✅ | ⚠️ 奇数栈实参时不保证 | ✅ | ✅ |
| callee-saved GPR | ✅ `RBX RBP RDI RSI R12-R15` | ✅ `RBX RBP R12-R15`（`RDI/RSI` 易失） | 同 qlmc | 同 stage-0 |
| `XMM6-15` | ✅ 非易失 | ✅ 非易失 | 非易失 | ❌ **全部易失** |
| 大聚合返回 | ✅ `RCX` 隐藏指针 + `RAX=sret` | ⚠️ `RDI` 隐藏指针，但 `RAX=0` | `RCX` + `RAX=sret` | `RDI` + `RAX=sret` |
| 小聚合按值 | ❌ 一律按地址 | ❌ 一律按地址 | ≤8 B 按整数寄存器 | ≤16 B 按 `RAX:RDX`/XMM |
| 结构体布局 | ❌ 字段一律 8 B | ❌ 字段一律 8 B | C 自然布局 | C 自然布局 |
| 变参 `AL` | ❌ | ❌ | 需要 | 需要 |
| `.pdata`/unwind | ❌ 无异常目录 | ❌ 无异常目录 | 非叶子函数需要 | 需要 `.eh_frame` |

补充：qlmc 的结构体大小是 `字段数 × 8`（`qlmc.qma:6743-6767`），
C 的 `struct { int x, y; }` 是 8 B、Quelmara 是 16 B——**这不是 ABI 细节，是数据布局**。

**一分钟版（把两张表压成一段）**：

- **stage-0**：N=**6**（`RDI,RSI,RDX,RCX,R8,R9`）；第 7+ 个在 `[rsp+0+8j]`
  （高地址、按出现顺序递增），**无 shadow**；标量返回 **RAX**（f64 也是 RAX），
  聚合返回走 **RDI 隐藏指针**（返回时 RAX=0）；被调保存 **RBX/RBP/R12-R15**
  （+XMM6-15），其余易失；函数体 `rsp≡0`，`call` 点只在"没有奇数个栈实参"时
  `rsp≡0`。
- **qlmc**：N=**4**（`RCX,RDX,R8,R9`；聚合返回时 sret 占 `RCX`，N=3）；
  第 5+ 个在 `[rsp+32+8k]`，**32 B shadow 恒留**；标量返回 **RAX**，
  聚合返回 **RCX 隐藏指针且 RAX=sret**；被调保存 **RBX/RBP/RDI/RSI/R12-R15**
  （+XMM6-15），其余易失；`call` 点 `rsp≡0`。

### 1.5 判断：换寄存器还是换整个栈帧协议？

| 迁移 | 要改什么 | 量级判断 |
|---|---|---|
| **qlmc → Win64（精确）** | 只补 **f64 寄存器类**（`XMM0-3`，与整数独立计数）、**f64 返回 XMM0**、`bool` 返回截断、小聚合按值、C 布局、变参 `AL` | **不是换栈帧协议**：参数/栈/shadow/对齐/callee-saved 已全对。是"补寄存器类 + 补数据布局" |
| **qlmc → SysV** | 换参数寄存器、去掉 shadow、`RDI/RSI` 变易失（变量池 **7→5**）、聚合 `RAX:RDX`/`RDI` 返回、`XMM6-15` 全易失（f64 变量跨调用必须落槽） | **换寄存器 + 换 callee-saved 语义 + 换返回协议 = 换整个栈帧协议** |
| **stage-0 → Win64** | 换参数寄存器、**每次调用加 32 B shadow**、栈实参 `[rsp+0]→[rsp+32]`、`RDI/RSI` 变非易失（用到要保存）、sret `RDI→RCX`、`RAX=sret`、f64 寄存器类 | **换寄存器 + 换栈帧协议**（shadow/栈实参位移是结构性的） |
| **stage-0 → SysV** | 整数 GPR 已经对；补 f64 走 `XMM0-7`、`XMM6-15` 改易失、聚合返回 `RAX=sret`、修奇数栈实参对齐 | **换寄存器类 + 换 XMM 保存语义 + 返回协议**，比 qlmc→SysV 小 |

**一句话**：把 qlmc 改成"Win64 精确"是**补丁级**；把任一后端改成 SysV 或把
stage-0 改成 Win64 都是**协议级**。而 SysV 对 Windows C 互操作**没有收益**
（Win32 是 Win64），见 §3.2。

### 1.6 syscall ≠ 函数调用（避免再次混用）

- qlmc 的 **ELF syscall** 参数顺序是 `RDI/RSI/RDX/R10/R8/R9`：
  `bootstrap/qlmc/qlmc.qma:25410-25416`。
- stage-0 的 **raw syscall** 同样用 `[RDI, RSI, RDX, R10, R8, R9]`：
  `tools/stage0/qlm_native.py:13718-13722`。
- 这是**内核入口约定**，与本文的函数调用 ABI 无关；`RCX` 被 `syscall`
  指令本身占用，所以第 4 参是 `R10`。用户提醒的这一点是对的。

---

## 2. `@ffi` 现状精确化

### 2.1 声明语法 + 最小例子

两个后端都只认这一种形态（`@ffi` 后必须紧跟 `fn` 原型，**无函数体**）：

```quelmara
// 符号名 = 函数名
@ffi("kernel32.dll")
fn GetTickCount64() -> int

// 符号名与函数名不同：第二个字符串是导出名（大小写敏感）
@ffi("user32.dll", "MessageBoxA")
fn msg_box(hwnd: int, text: int, caption: int, flags: int) -> int

// 返回 void
@ffi("ntdll.dll", "RtlMoveMemory")
fn rtl_move(dst: int, src: int, n: int)
```

- qlmc 解析：只支持 `@ffi("dll", "Sym")`，其它 `@xxx` 一律拒绝
  （`qlmc.qma:4737-4762`；实测 `@extern("C")` → `qlmc: line 1: 只支持 @ffi("dll", "Sym")`，rc=2）。
- stage-0 解析：`@ffi` 1–2 个字符串参数 + 形参/返回白名单
  （`tools/stage0/qlm.py:976-1008`）。
- 调用点：qlmc 走 `OP_CALLIAT`（`call [rip+IAT]`，槽号 = `I_USER + ffi_idx`，
  `qlmc.qma:8399-8401`、`I_USER=38` 在 `5034`）；stage-0 发 `('ffi', ...)`，
  由 `WinCodegen.gen_ffi` 编码（`qlm_native.py:3160-3197`、`qlm_pe.py:92-146`）。

### 2.2 类型能力矩阵（**两套编译器必须分开看**）

| 声明形态 | stage-0 | qlmc | 说明 / 证据 |
|---|---|---|---|
| `int` 形参/返回 | ✅ | ✅ | 两边的正常工作路径 |
| `bool` 形参/返回 | ✅（返回按 32 位零扩展） | ⚠️ 能编；**返回不截断** | stage-0：`qlm_pe.py:143-147`；qlmc：`_store_rax` 存整个 RAX（`qlmc.qma:14028-14038`） |
| `f64` 形参/返回 | ✅（`XMM0-3`，独立计数） | ❌ **静默错**：形参进 `RCX` 位模式、返回读 `RAX` | stage-0：`qlm_pe.py:92-146`；qlmc：`_to_reg` 的 `movq r,xmm`（`qlmc.qma:13915-13921`）+ `OP_ARG`（`16427`）+ `OP_CALLIAT`（`16910-16915`） |
| `f32` | ✅ | ❌ 类型系统没有 `f32`（`_type` 只认 `int/bool/str/f64/uN/iN/struct/enum/...`，`qlmc.qma:1748-1772`） | — |
| `void` 返回 | ✅ | ✅ | — |
| `str` 形参 | ❌ **编译期拒绝**（负向夹具 `tests/bad/ffi_str_param.qma`） | ⚠️ **能编**，把 str 当指针传 | qlmc 的 str 是 `[len][bytes][NUL]`，值即数据指针（`qlmc.qma:21381-21387`）；实测 `lstrlenA("hello")` = 5 |
| `str` 返回 | ❌ 拒绝 | ⚠️ 能编，但 C 返回的 `char*` 被当成长度前缀 str 读 | qlmc 没有 `cstr_read`（全文 grep 0 命中；内建串分支只有 `cstr`/`chr`/`mem_str`，`qlmc.qma:21381-21405`） |
| struct/enum/数组 形参 | ❌ 拒绝（负向 `tests/bad/ffi_struct_param.qma`） | ⚠️ 能编；按**地址**传，不是按值 | 聚合值约定：`qlmc.qma:8560-8590`、`10157-10168` |
| struct/enum 返回 | ❌ 拒绝 | ⚠️ 能编；走 sret（`RCX` 隐藏指针），但**布局不是 C 布局** | `qlmc.qma:8283-8292`、`6743-6767` |
| 函数指针形参 | ✅ 作为 `int` 传（无类型检查） | ✅ 作为 `int` 传（无类型检查）；裸函数名 → 代码地址 | 函数名作值：`qlmc.qma:8047-8057`；stage-0：`qlm_native.py:1678-1689` |
| 变参 | ❌ | ❌ | 不实现 `printf` 族的 `AL` 约定（`docs/02-language.md:717-719`） |

> **结论 C**：`@ffi` 的"标量白名单"是 **stage-0 的边界**，不是项目的边界。
> qlmc 的 `@ffi` 是**未设防的**：它接受任意类型，只在 `int/bool/指针` 上正确；
> `f64` 静默错、`str` 出向可用但入向无法安全转回、struct 语义与布局都不兼容。

### 2.3 它现在调的是 Win64 吗？

| 参数类别 | stage-0 | qlmc |
|---|---|---|
| `int`/指针/`bool` | ✅ Win64：`RCX/RDX/R8/R9`，第 5+ 个 `[rsp+32+8k]`，32 B shadow，`rsp≡0` | ✅ 同一套（`_emit_call_args` 是 Win64 布局） |
| `f64`/`f32` | ✅ Win64：浮点**独立计数**进 `XMM0-3`，第 5 个浮点落栈 | ❌ 与整数共用 `RCX/RDX/R8/R9`（位模式），不认 XMM 类 |
| 返回值 | ✅ `RAX`（整数）/ `XMM0`（浮点）/ `bool` 截断 32 位 | ⚠️ 一律读 `RAX`；`bool` 不截断 |
| shadow/对齐 | ✅ 恒留 32 B + 补齐 16（`qlm_pe.py:124`） | ✅ 帧里恒留 32 B + 栈区补齐 16（`qlmc.qma:7258-7273`） |

所以准确说法是：
- **stage-0 的 `@ffi` 是"Win64 标量子集"的完整实现**；
- **qlmc 的 `@ffi` 是"Win64 整数类"的实现，浮点类缺失**。

### 2.4 导入表与平台闸

- 每个 DLL 一组 `{ILT, IAT}`，IAT 槽按 `(dll, 符号)` 回填
  `call [rip+disp32]`（`docs/04-compiler.md:317-338`；qlmc 的 `build_rdata`
  在 `qlmc.qma:28257+`，PE 写出在 `28840+`）。
- 用户 `@ffi` 槽从 `I_USER=38` 起（`qlmc.qma:5034`）。
- **仅 Windows PE**：qlmc 在发射期对 ELF 目标硬失败
  （`_fail_iat_on_elf`，`qlmc.qma:16891-16905`；实测 `@ffi` 探针 `--target elf`
  → `内部错误：ELF 目标上出现了 IAT 调用（槽 38）`）；stage-0 在 lowering
  前按平台拒绝（`qlm_native.py:11797-11810`）。
- ELF 产物是静态 ET_EXEC，没有 `PT_INTERP`/动态链接器，**Linux 上 C 互操作
  本来就没有加载路径**（`docs/04-compiler.md:299-305`）。

### 2.5 实测探针（行为证据，补源码结论）

环境：Wine 10.0；qlmc 用 `wt-v4323/build/qlmc.exe`（该工作树与 `wt-v4326`
同为 `cbc0b7a`；先跑 1,145,856 B 版本，后因同机并发构建变成 7,700,480 B，
P1/P4 复跑结果相同）；stage-0 用 `wt-v4326/tools/stage0/qlm_cli.py`。探针放在
`/tmp/qprobe/`，**不进仓库**。

| # | 探针 | qlmc 结果 | stage-0 结果 | 说明 |
|---|---|---|---|---|
| P1 | `CreateThread(..., worker, p, ...)`，`worker(p: int)` 写 `p[0]=123` | `80 / 0 / 123 / 1`（handle/等待/值/关闭） | handle `48` 后**页故障**（写 0） | qlmc 的回调从 `RCX` 读参（反汇编 `mov %rcx,%rbx`）；stage-0 从 `RDI` 读（反汇编 `mov %rdi,%rsi`）→ Windows 给的是 `RCX`，`RDI=0` |
| P2 | `RegisterWaitForSingleObject(..., wait_cb, p, 1000, 0)`，`wait_cb(ctx:int, fired:int)` | `80 / 1 / 1 / 789 / 0` | 未跑（P1 已证） | **2 参回调**在 qlmc 上正确：`ctx` 在 `RCX`、`fired` 在 `RDX` |
| P3 | `CreateTimerQueueTimer(ph, q, timer_cb, p, 100, 0, 0)`，7 参 + 2 参回调 | `17084928 / 1 / 456 / 1` | 未跑 | 同时验证 **7 参出向 @ffi 的 3 个栈实参** + 2 参回调 |
| P4 | `@ffi("ucrtbase.dll","sqrt") fn c_sqrt(x: f64) -> f64; print(c_sqrt(4.0))` | **`0`**（应为 2） | **`2`** | qlmc 把 double 位模式放 `RCX`，`sqrt` 读 `XMM0` → 静默错值；stage-0 的 XMM 类是对的 |
| P5 | `@ffi("kernel32.dll","lstrlenA") fn lstrlen(p: str) -> int; print(lstrlen("hello"))` | `5` | **编译期拒绝**（"FFI 只接受 int/bool/f64/f32"） | qlmc 接受 str 且因 str 带 NUL 而碰巧可用；同一份源码 stage-0 编不过 |
| P6 | `@ffi("user32.dll","MessageBoxA") fn box(p: Point) -> int` + `-> Point` | 编译通过（6656 B） | 编译期拒绝 | qlmc 对 struct 传参/返回"能编"，语义是地址/sret，不是 C 的按值 |

P4 的反汇编证据（`objdump -d ffi_f64.exe`，`main` 在 `0x140001b50`）：

```text
140001b5b: movabs $0x4010000000000000,%rax   ; 4.0 的位模式
140001b65: mov    %rax,-0x8(%rbp)
140001b6c: mov    -0x8(%rbp),%rcx            ; ← double 放进 RCX
140001b73: call   *0x7bf(%rip)               ; sqrt
140001b79: movq   %rax,%xmm0                 ; ← 从 RAX 取 double 返回
```

P1 的反汇编证据（qlmc 的 worker）：

```text
140001b60: push %rbx
140001b62: mov  %rsp,%rbp
140001b6c: mov  %rcx,%rbx        ; ← 参数来自 RCX（Win64）
140001b78: mov  %r8,%rcx
140001b7b: mov  %rcx,0x0(%rax)   ; p[0] = 123
```

stage-0 的同函数：

```text
140001016: push %rbp
140001017: mov  %rsp,%rbp
14000101a: mov  %rdi,%rsi        ; ← 参数来自 RDI（SysV 形状）
140001024: mov  %rax,0x0(%rsi)   ; RDI=0 → 写 0 页故障
```

### 2.6 `@ffi` 的精确边界（一句话）

> **stage-0**：能声明式调用 Win64 **标量**（含 f64/f32 的 XMM 类），
> 但不能传 `str`/struct，也不能拿 struct 返回；字符串必须 `cstr()`/`cstr_read()`。
> **qlmc**：能调用 Win64 **整数/指针**标量，`str` 出向碰巧可用；
> **f64 与 struct 是"编得过、语义错"**，`bool` 返回不截断，且没有 `cstr_read`。
> 两者都没有回调 thunk、没有变参、没有导出表。

---

## 3. 三条路线的权衡（必须带数字）

### 3.1 口径与数字源

| 项 | 数字 | 来源 |
|---|---|---|
| 基准总数 | **76**（不是 79） | `bench/speed/run.py:312-398` |
| 定义了用户函数（有调用面）的基准 | **28/76** | 本次脚本按顶层 `fn` 去注释扫描 |
| 自递归基准 | **9/76**（b3,b7,b9,b10,b11,b50,b54,b58,b77） | 同上 |
| >4 形参的基准 | **2/76**（b54_merge_sort、b75_fib_matrix） | 同上 |
| 含 f64 的基准 | **2/76**（b2_float、b16_leibniz）；**0 个有 f64 形参/返回的用户函数** | 同上 + `grep "fn .*f64"` 0 命中 |
| 含 struct/enum 的基准 | **0/76** | `struct` / `enum` 关键字在 `bench/speed/quelmara/*.qma` 0 命中 |
| 含 spawn/parfor 的基准 | **1/76**（b8_threads4） | 同上 |
| `bootstrap --strict` | stage-1 **315.9 s** / stage-2 **5.6 s**（1,082,368 B）/ 等价 **98/98** / 不动点 **8.7 s** | `docs/versions/v4.322/CHANGELOG.md:142` |
| qlmc 差分 | **PASS=292**（本分支基线；合并后 309） | 同上 `:141` |
| PE 主回归 | **367** 项 | `docs/06-status.md:84` |
| ELF 差分 | **128** 例（124 PASS + 1 SKIP + 3 KNOWN-RED） | 同上 `:145` |
| std 模块 | **71**（PE 70/71、ELF 55/71） | 同上 `:140` |
| `parallel_j4_gate` | 100 次 | 同上 `:146` |

### 3.1b 一张表先看结论（任务书要求的四列）

| 路线 | 描述 | 成本 | 风险 |
|---|---|---|---|
| **A1** qlmc→Win64 标量 | 补 f64 寄存器类 + `bool` 截断；整数/栈/shadow/对齐已经对 | **4–8 人日 / 1–2 版** | 调用布局静默错值；struct/布局仍不做 |
| **A2** →SysV | 参数/栈/返回/callee-saved 全换 | **15–26 人日 / 5–8 版** | 变量池 7→5；b9/b22/b79 回退；Windows 上无收益 |
| **B** 边界适配层 | `@c_abi` + 编译期桩（int 可恒等） | **2–4 人日（int）/ 8–15 人日（f64+stage-0）** | 双约定；桩/本体两个入口；stage-0 要保 `RDI/RSI` |
| **C** 只解决"调出去" | 只改 `@ffi` 发射 | **1–2 人日 / 0.2–0.5 版** | 接不了回调、不能被 C 调 ⇒ **两个场景都不满足** |

### 3.2 路线 A：改成标准 ABI

#### A1 —— qlmc 补成"Win64 精确"（只补标量）

**要改什么**（qlmc 侧）：

| 触碰点 | 数量 | 位置 |
|---|---|---|
| 参数寄存器映射 | 2 个函数（`_arg_reg_of` / `_out_arg_reg`） | `qlmc.qma:6181-6195` |
| 调用布局（f64 类、栈实参按类计数） | 1 个函数、26 个调用点 | `_emit_call_args` `7254-7303`；`grep -c "_emit_call_args("` = 27（含定义） |
| 直接发 `OP_ARG` 的降级点 | **191 处**（都经上面的映射，改类不改点位） | `grep -c "_ir_emit(fc, OP_ARG"` = 191 |
| `OP_ARG`/`OP_PARAM`/`OP_PARAMSTK` 发射 | 3 个 handler | `16427`、`16564`、`16568` |
| f64 返回 / `bool` 截断 | `OP_RET`、`OP_CALLIAT`、`_store_rax` | `16443-16448`、`16910-16915`、`14028-14038` |
| 手写运行库例程 | **45 个 `_gen_*`**、39 个 `RT_*` ID | `grep -c "^fn _gen_"` = 45；`RT_COUNT=39` |
| 聚合按值 / C 布局 | 更大的一块（见下） | `6743-6767`、`10157-10168` |

- **如果只补 f64/`bool`**：不碰参数寄存器、不碰栈协议、不碰 callee-saved；
  运行库的 f64 例程都是**取指针**（如 `_gen_fop` 读 `[rdx]/[r8]`，`qlmc.qma:18844-18865`），
  不受 f64 寄存器类影响。估计 **4–8 人日 / 1–2 个版本**。
- **如果要把"小聚合按值 + C 布局"也算进来**：结构体布局从"字段×8"改成 C 布局
  会波及 vec 元素步长、map 键、所有字段偏移（`6743-6767` 是唯一布局入口，
  但下游假设 8 字节的地方很多），**这不是 ABI 补丁，是数据模型迁移**。
  本版建议**不做**：C 侧结构体用 `mem_alloc` + `mem_store` 手工编组
  （`docs/02-language.md:719-720` 已是这个口径）。

**字节变化**：
- 只补 f64/`bool`：**只影响带 f64 形参/返回或 `@ffi bool` 返回的程序**。
  本树 76 个基准里**0 个**有 f64 用户函数签名，所以基准产物预计逐字节不变；
  但 **qlmc 编译器自身的代码变了**（多了发射逻辑），stage-2/stage-3 必须重建。
- 若同时改参数寄存器/callee-saved（A2 或完整协议迁移）：
  **"路线 A 的代价是接受所有产物字节变化 + 不动点重建"** —— 这句话对
  A2/完整协议版**完全成立**；对 A1（只补 f64 类）**不成立**，必须分开说。

**性能影响（可估）**：
- f64 类：2/76 基准含 f64，但都**不跨函数边界**（b2 全在 `main`，
  b16 只用 `to_float` 内建），所以**直接基准影响 ≈ 0**。
- `bool` 截断：每个 `@ffi bool` 调用多 1 条 `mov eax,eax`/`and`，可忽略。
- 真正可能受益的是"f64 参数函数调用"这种形态（本树基准没有），
  收益是省掉调用点 `movq xmm→gpr` + 被调方 `movq gpr→xmm` 两条。

**成本结论（A1）**：**4–8 人日，1–2 个版本**；1 次 `bootstrap_test.py --strict`
（内部 3 次自举编译 + 98 组等价）+ `qlmc_test` 292/309 + PE 367 + ELF 128。
风险中等：调用布局是历史上最容易出静默错值的区域（v2.33/v2.34 的
`ReadFile` 第 5 参、`f(a,b,c,4)` 第 4 参，见 `qlmc.qma:7276-7283`），
必须有"5+ 混合整/浮点实参"的新差分夹具。

#### A2 —— 改成 SysV

**为什么先否决**：Windows C 互操作要的是 **Win64**；SysV 在 PE 上没有用户。
而且 qlmc→SysV 要付：

- 参数寄存器全换、去 shadow、sret/返回协议换；
- `RDI/RSI` 从"变量寄存器"变成"易失"→ **变量池 7→5**；
- `XMM6-15` 从非易失变全易失 → f64 变量跨调用必须落槽。

**性能数字**：`docs/07-gaps.md:4137-4160` 已经测过"ELF 下只有 5 个变量寄存器"
的代价：剩余三项差距 `b9_json 1.33×`、`b22_knapsack 1.32×`、`b79_binary_tree 1.10×`
的共同根因就是它；同文还记录"把 RSI/RDI 加回变量池"在 ELF 上**三个并发夹具
SIGSEGV**。PE 一旦按 SysV 把 RSI/RDI 降为易失，等于自愿回到 5 寄存器状态，
这三项（以及 28 个有调用的基准）都进入受影响面。

**成本结论（A2）**：qlmc 侧 **10–18 人日**、stage-0 侧 **4–8 人日**，
合计 **15–26 人日 / 5–8 个版本**；**所有产物字节变化 + 不动点重建**；
`b9/b22/b79` 有明确回退风险。**结论：A2 严格劣于 A1，不建议。**

### 3.3 路线 B：保留自研 + `extern "C"` 边界适配层

两种做法：

| 做法 | 形状 | 优点 | 缺点 |
|---|---|---|---|
| **B1 编译期桩** | 给 `@c_abi` 函数生成一个 C ABI 小桩：重排寄存器/栈 → `call` 内部函数；`&fn` 指向桩 | 内部 ABI 一字不改；无 W^X；字节确定 | 每个签名一个桩；函数指针身份要统一（调用/取址都走桩） |
| **B2 注解直编 C ABI** | 被注解的函数**整体按 C ABI 编译**，所有调用点也按 C ABI 调 | 零桩开销；最干净 | 双约定并存；每个调用点都要知道 callee 的 ABI；函数值要带 ABI 标签 |

**已有先例**（说明"桩"不是从零造）：
- stage-0 给 `CreateThread` 生成过 `win_thread` wrapper：`winargs` 读 `RCX`，
  再按内部 ABI 调用户函数（`qlm_native.py:4453-4461`、`6838-6849`）。
- qlmc 的 `_gen_spawn` 也是手写 C ABI→内部 ABI 适配：`RCX` 拿块指针、
  把第 5+ 实参从 `[rbx+32+8k]` 搬到 `[rsp+8k]`、补 32 B shadow、`call [rbx+8]`
  （`qlmc.qma:17675-17810`）。

**成本**：

- **B1 的最小形态（int/指针，qlmc）**：桩是**恒等**——qlmc 的整数 ABI 已经
  与 Win64 相同（§1.3、P1/P2/P3 实测），所以只需
  "注解 + 签名守卫 + 地址规范化 + 夹具"。**2–4 人日 / 0.5–1 个版本**。
- **B1 完整形态（f64/聚合/stage-0）**：每个签名生成真桩。
  qlmc f64 桩约 8–15 条指令/签名；stage-0 的整数桩约 10–20 条（含
  `push rdi/push rsi` 与栈实参下移），f64 还要做 `XMM→GPR` 重排。
  **8–15 人日 / 3–4 个版本**。
- **B2**：等同"按函数粒度的 A1"，还要调用点分派；
  比 B1 多 **3–5 人日**，且双约定长期存在。

**风险**：
- "两套约定并存"不是抽象风险：`&fn` 的地址必须指向桩，而内部直接调用应走
  本体；一旦漏掉一处就是"同一个函数两个入口、一个错 ABI"。
- 调试信息/闭包/`spawn` 的目标函数都要带 ABI 标签，否则 `spawn` 会按内部
  ABI 调一个 C ABI 函数。
- stage-0 的桩要额外保存 `RDI/RSI`（C 期望非易失，stage-0 内部把它们当易失），
  这是最容易漏的一条（`qlm_native.py:13957-13963` 的线程 wrapper 就是为这个加的）。

### 3.4 路线 C：只解决"调出去"

- 只在 `@ffi` 发射侧做桥：`int/指针` 已经对；`f64` 改 `XMM` 类（C+）。
- **不回填"被 C 调"**：C 拿到的函数指针仍然是 Quelmara 内部 ABI；
  stage-0 上会像 P1 一样崩，qlmc 上只有 int 标量碰巧对。
- 回调方向是 **C → Quelmara**，出向桥一行都帮不上。
- 成本最低：**1–2 人日 / 0.2–0.5 个版本**；但用户的两个场景
  （EnumWindows 回调、被 C 调用）**一个都不满足**（除了 qlmc 已有的
  int 标量"意外可用"，那不是路线 C 的功劳）。

### 3.5 横向对比

| 路线 | 改什么 | 触碰点（数字） | 工作量区间 | 产物字节 | 不动点 | "调出去+回调" | "被 C 调" | 主要风险 |
|---|---|---|---|---|---|---|---|---|
| **A1** qlmc→Win64 标量 | f64 类 + bool 截断（+可选聚合/布局） | 3 handler + 26 调用点 + 45 运行库（多数不动） | **4–8 人日 / 1–2 版** | 仅 f64/`@ffi bool` 产物 | 必须重建 | ✅（标量） | ✅（标量） | 调用布局静默错值；聚合/布局不做则 struct 仍不行 |
| **A2** →SysV | 参数/栈/返回/callee-saved 全换 | 191 OP_ARG + 26 调用点 + 45 运行库 + 8 处 stage-0 ARG_REGS | **15–26 人日 / 5–8 版** | **全部** | 必须重建 | ✅（但 PE 无收益） | ✅（但 PE 无收益） | 变量池 7→5，b9/b22/b79 回退；Windows 上白改 |
| **B1** 编译期桩 | 注解 + 桩 + 地址规范化 | 1 个桩发射器 + 1 个调用点分派 + stage-0 已有 wrapper 可复用 | **2–4 人日（int）/ 8–15 人日（f64+stage-0）** | 仅注解函数及其调用点 | 必须重建（编译器变了） | ✅ | ✅ | 双约定；桩/本体入口不一致；stage-0 桩要保 `RDI/RSI` |
| **B2** 注解直编 | 按函数 C ABI | 同 A1 + 调用点分派 | **7–12 人日 / 2–3 版** | 注解函数及其调用点 | 必须重建 | ✅ | ✅ | 同 B1 + 双约定长期化 |
| **C** 只出向 | `@ffi` 发射 | 1–2 个发射点 | **1–2 人日 / 0.2–0.5 版** | 仅 @ffi 程序 | 必须重建 | ❌（回调不解决） | ❌ | 满足不了需求 |
| **C+** 出向 f64 | `@ffi` 的 f64 类 | `_emit_call_args` + 3 handler | **2–4 人日 / 0.5–1 版** | 仅含 f64 @ffi 的程序 | 必须重建 | ⚠️ 出向对、回调仍错 | ❌ | 同上 |

### 3.6 推荐（及为什么不是"纯粹 B"）

**推荐：A1 + B 的"注解"（记作 A1+B0），C 作为兜底，不做 A2、不做运行时 thunk。**

1. **A1 是唯一"消除差异"而不是"桥接差异"的路线。** qlmc 的整数标量 ABI
   已经与 Win64 对上（§1.3；P1–P3 实测），剩下的是 f64 类和 `bool` 截断，
   **4–8 人日**。做完之后：
   - 出向：`@ffi` 的 f64 不再静默错（P4 的 `sqrt` 会返回 2）；
   - 入向：C 回调的 f64 参数/返回也自动正确。
2. **B0（注解）只承担"声明与守卫"**，不承担寄存器重排：
   - 新增 `@c_abi` 标记（或把 `@extern("C")` 扩展成可带函数体），
     编译期检查"签名是 C 可表达的标量子集"；
   - `&fn` 的地址规范化：无桩（int 标量）时就是本体地址，
     有 f64/聚合时按 B1 生成桩；
   - 这样注解是"契约"，不是"第二套调用约定"。
3. **stage-0 不跟进**：对 `@c_abi` 直接 fail-fast，并在文档里写明
   "C 互操作只在 qlmc 产物上保证"。理由：
   - stage-0 是 Python 引导层，最终会被 qlmc 替换（`quelmara:1-8` 的注释）；
   - 把 stage-0 改成 Win64 要 **10–18 人日**（协议级迁移），且 367 项 PE 回归全部重跑；
   - 维持两套约定正是用户担心的"容易搞混"。
   - **入口要配套**：`quelmara build` 遇到含 `@c_abi` 的源码时，若
     `build/qlmc.exe` 存在就转交它，否则明确 fail-fast，不能静默退到 stage-0
     生成一个不能回调的产物。
4. **为什么不做 A2**：Windows 上 C 互操作要 Win64；SysV 没有收益，
   还要付变量池 7→5 的已知代价（`07-gaps.md:4137-4160`）。
5. **为什么不做纯 B**：纯 B 要长期维护"桩/本体"两个入口和每个调用点的
   ABI 标签；A1 做完后这个复杂度就消失了。B 只在"必须支持 stage-0"时才有意义。

**分期与工作量（推荐路径）**：

| 阶段 | 内容 | 工作量 | 前置 |
|---|---|---|---|
| **M0** | 把探针 P1–P3 注册成门禁（**本版不写**，只登记） | 0.5–1 人日 | 无 |
| **M1** | `@c_abi` 注解 + 签名守卫 + 文档 + 负向夹具；int 标量零桩；`quelmara build` 入口转交/拒绝 | **2–4 人日 / 0.5–1 版** | M0 |
| **M2** | qlmc f64 参数/返回寄存器类 + `bool` 截断 + 5+ 混合实参差分 | **4–8 人日 / 1–2 版** | M1 |
| **M3** | PE 导出目录 / DLL 输出（按名字被 C 链接） | **4–8 人日 / 1–2 版** | M1 |
| **M4（可选）** | stage-0 Win64 移植 或 stage-0 桩 | **5–10 人日 / 2–3 版** | 仅当必须支持 stage-0 |

**总计（M1–M3）：10–20 人日 / 3–5 个版本。**

---

## 4. 回调 thunk 的最小可行方案

### 4.1 先按签名分类：哪些需要 thunk

| C 回调签名 | qlmc 现状 | stage-0 现状 | 需要什么 |
|---|---|---|---|
| 纯 `int`/指针，≤4 参 | **已可用**（P1/P2 实测：`RCX/RDX` 正确、callee-saved 正确、`rsp≡0`） | ❌ 读 `RDI`（P1 崩） | qlmc：**零指令**，只需契约；stage-0：真桩 |
| 纯 `int`/指针，5+ 参 | ⚠️ 栈实参 `[rsp+32]`（P3 的 7 参**出向**已证；回调**入向**按同一布局推断，未单测） | ❌ 参数寄存器错 + 栈实参在 `[rsp+0]` | qlmc 零指令；stage-0 真桩 |
| `f64` 参数/返回 | ❌ 走 GPR（P4） | ❌ 走 GPR + 参数寄存器错 | qlmc：A1/P2 修好后零指令；否则每签名桩 |
| `str`（`char*`） | ⚠️ 出向可用（P5）；入向是裸指针，`len(s)` 会读 `[p-8]` | ⚠️ 出向用 `cstr`，声明层拒绝 str | 入向需 `cstr_read`（qlmc 没有）或手工扫 NUL |
| struct ≤8 B 按值 | ❌ 按地址 | ❌ 按地址 | 桩 + C 布局；建议暂不支持 |
| struct >8 B（指针） | ⚠️ 寄存器层面像 Win64（`RCX` 指针），但布局不是 C | ⚠️ 同上 | 布局问题，不是 thunk 问题 |
| 变参 | ❌ | ❌ | 不做 |

**关键结论**：thunk 的唯一必要性来自 **stage-0** 和 **f64/聚合**；
qlmc 的 int/指针回调**今天就不需要 thunk**。

### 4.2 方案 1：编译期生成 C ABI 小桩（**推荐**）

**形状**（概念，不写实现）：

- **恒等桩（qlmc，int/指针）**：不生成任何字节；`&fn` 就是函数本体地址。
  编译期证明：签名只含 `int/bool/指针`；返回是标量；无聚合形参。
- **真桩（stage-0，或 qlmc 的 f64/聚合）**：
  1. **保存**：C ABI 要求桩保存 `RDI/RSI/RBX/RBP/R12-R15/XMM6-15`；
     stage-0 内部把 `RDI/RSI` 当易失，所以桩必须先 `push rdi; push rsi`
     （两次 push 共 16 B，不破坏 `rsp≡0`）。
  2. **参数重排**（C→内部）：
     - stage-0：`RCX→RDI, RDX→RSI, R8→RDX, R9→RCX`（并行搬移，需
       `RAX/R10/R11` 做临时）；C 的 arg5/arg6 在 `[rsp+40]/[rsp+48]`
       （shadow+ret 之后），要分别搬进内部 `R8/R9`；arg7+ 才下移到内部栈
       实参 `[rsp+0+8(k-6)]`，再按 16 对齐。
     - qlmc f64：把 `XMM0-3` 的浮点按"独立计数"取出来，与整数一起
       重新按**位置**排进 `RCX/RDX/R8/R9/[rsp+32]`；返回时
       `RAX→XMM0`（f64）。
  3. **调用 + 返回**：`call` 本体；标量 `RAX` 原样，f64 `movq rax,xmm0`；
     `bool` 截断 `EAX`；聚合按 sret 约定。
  4. **恢复**：`pop rsi; pop rdi`；`ret`。
- **桩的地址**：`&fn` 必须返回桩地址；内部直接调用走本体。
  建议在符号表里给每个 `@c_abi` 函数记两个地址（body / stub），
  调用点按"是否跨 C 边界"选择。

**成本**：
- qlmc int 标量：**2–4 人日**（只有注解/守卫/测试，无桩字节）。
- qlmc f64/聚合 + stage-0：**8–15 人日**（桩发射器 + 每签名布局 + 测试）。
- 代码体积：一个 int 桩约 10–20 B；f64 桩约 30–60 B；可忽略。

**优点**：字节确定（`-j1`/`-jN` 仍逐字节相同）、无 W^X、无运行时依赖、
ASLR 安全、与现有 `win_thread`/`RT_SPAWN` 的思路一致。

### 4.3 方案 2：`extern "C"` 函数直接用 C ABI

- 被注解的函数**整体按 C ABI 编译**（B2）：没有桩，调用点也按 C ABI。
- 这等于"A1 按函数粒度落地"；如果最终目标就是 A1，方案 2 是"顺路"，
  但**在 A1 完成前**它要求每个调用点知道 callee 的 ABI，双约定更重。
- 成本：**7–12 人日 / 2–3 版**；风险同 §3.3 的 B2。
- **适用**：当"被 C 调用"的函数是热点、不想付桩的几条指令时。
  对本项目（EnumWindows 这类回调频率极低）**没有必要**。

### 4.4 方案 3：运行时 trampoline

- 做法：`VirtualProtect` 一页 RWX，写入 `mov`/`jmp` 机器码，再改回 RX；
  每个闭包/签名一份。
- **什么时候才需要**：回调是**带捕获的闭包**（需要隐藏 env 指针），
  或签名在运行时才确定。
- 成本：**5–10 人日**，外加长期风险：
  - W^X / 杀软 / CFG（Control Flow Guard）可能拒绝动态代码；
  - 产物不再字节确定（trampoline 依赖运行时地址），破坏"`-j1`/`-jN` 逐字节相同"
    与不动点的验证口径；
  - 生命周期/缓存/线程安全都要自己管。
- **本项目不需要**：EnumWindows/ThreadProc 这类回调都是**具名函数**，
  编译期就能生成桩。

### 4.5 推荐与验收

**推荐方案 1，且优先走"恒等桩"**：

1. **M1（本版只登记）**：给 qlmc 加 `@c_abi` 注解 + 签名守卫；
   int/指针签名**不生成桩**。用探针 P1–P3 做门禁
   （`CreateThread`、`RegisterWaitForSingleObject`、`CreateTimerQueueTimer`）。
2. **M2**：qlmc 补 f64 类 + `bool` 截断；此后 f64 回调也不需要桩。
3. **M3**：需要"按名字被 C 调用"时，再加 PE 导出表/DLL 输出；
   这与 thunk 是正交的。
4. **只有 stage-0 必须支持时**，才做真桩（或直接把 stage-0 移植到 Win64）。

**验收（可执行、可复现）**：

- P1：`CreateThread` 回调写 `p[0]=123`，主线程读到 123（qlmc）；
- P2：`RegisterWaitForSingleObject` 的 2 参回调读到 `ctx` 与 `fired`；
- P3：`CreateTimerQueueTimer` 的 7 参出向 + 2 参回调；
- P4：`sqrt(4.0) == 2.0`（qlmc 当前是 0，修好后必须变 2）；
- P5：同一份 `@ffi fn f(p: str)` 源码，stage-0 必须继续**编译期拒绝**
  （保持边界清晰），qlmc 可选支持；
- P6：`@ffi fn box(p: Point)` 在 qlmc 上**编译期拒绝**（在没做 C 布局前，
  不要让它"编得过、语义错"）。

### 4.6 明确不做（本版建议）

- **不做 SysV 迁移**（A2）：Windows 无收益，变量池 7→5 有实测回退。
- **不做运行时 trampoline**：具名函数不需要，破坏确定性。
- **不做 C 结构体按值/布局**：收益低、波及面大；继续用
  `mem_alloc` + 逐字段编组。
- **不做 stage-0 的 C 互操作**：fail-fast，文档写明 qlmc-only。

---

## 5. 风险与未决（按优先级）

| # | 风险 | 影响 | 证据/现状 |
|---|---|---|---|
| 5.1 | **没有 `.pdata`/unwind 信息** | C++ 异常或 SEH 展开穿过 Quelmara 回调帧时行为未定义（Windows 要求非叶子函数有 pdata/xdata） | qlmc `build_pe` 只写 `.text/.rdata/.bss` 三节（`qlmc.qma:28840-28847`），数据目录除 import 外全 0（`28907-28918`）；MS 文档明确要求 pdata |
| 5.2 | **`bool` 返回不截断** | `BOOL` 高位脏时可能把 false 读成 true（概率低但真实） | qlmc `_store_rax` 存整个 RAX（`14028-14038`）；stage-0 在 `qlm_pe.py:143-147` 做了截断 |
| 5.3 | **qlmc 没有 `cstr_read`** | C 返回的 `char*` 无法安全转 `str`；只能手工 `mem_load8` 扫 NUL | 全文 grep 0 命中；内建串分支只有 `cstr`/`chr`/`mem_str`（`qlmc.qma:21381-21405`） |
| 5.4 | **文档口径过期** | `docs/02-language.md:721`、`docs/07-gaps.md:28` 说"Quelmara 用自研 ABI（RDI/RSI...）"，只描述 stage-0；qlmc 实际是 Win64 形状，读者会得出相反结论 | 本文 §1.2/§1.3 |
| 5.5 | **stage-0 是默认入口** | 用户敲 `quelmara build` 得到的是**不能回调**的产物；C 互操作能力与入口强相关 | `quelmara:1-8`、`qlm_native.py:44` |
| 5.6 | **现有门禁没钉住 qlmc 回调** | P1–P3 能过是"现状"，但没有测试；任何调用约定改动都可能静默破坏 | `tests/qlmc_test.py:88` 只有 `s12_ffi`（纯 int）；`tests/run_win_tests.py:1373-1403` 的 t120 只跑 stage-0 |
| 5.7 | **f64 静默错值** | `sqrt` 返回 0 这类错误没有编译期诊断，只有运行期错值 | P4；`_to_reg`/`OP_ARG` 路径（`13915-13921`、`16427`） |
| 5.8 | **回调可能跑在别的线程** | qlmc 分配器有自旋锁（`_gen_alloc`，`qlmc.qma:27670+`；锁语义见 `docs/04-compiler.md:532-552`），但回调里的语言级运行时（`vec` 扩容等）没有线程安全承诺 | 本文未审计；建议回调只做标量/内存写，或先做线程安全审计 |

---

## 6. 附录

### 6.1 探针与运行记录（可复现）

```text
# 环境：Wine 10.0；QLMC=wt-v4323/build/qlmc.exe（同 cbc0b7a；两版构建复跑一致）
QLMC="wine /root/Quelmara/wt-v4323/build/qlmc.exe"

# P1：1 参线程回调
$QLMC build /tmp/qprobe/cb_thread.qma --target win -o /tmp/qprobe/cb_thread.exe
wine /tmp/qprobe/cb_thread.exe
  80
  0
  123
  1

# P2：2 参 wait 回调
$QLMC build /tmp/qprobe/cb_wait.qma --target win -o /tmp/qprobe/cb_wait2.exe
wine /tmp/qprobe/cb_wait2.exe
  80
  1
  1
  789
  0

# P3：7 参出向 + 2 参 timer 回调
$QLMC build /tmp/qprobe/cb_timer.qma --target win -o /tmp/qprobe/cb_timer2.exe
wine /tmp/qprobe/cb_timer2.exe
  17084928
  1
  456
  1

# P4：f64 @ffi
$QLMC build /tmp/qprobe/ffi_f64.qma --target win -o /tmp/qprobe/ffi_f64.exe
wine /tmp/qprobe/ffi_f64.exe
  0          ← 应为 2
  false

# P4 对照：同一源码 stage-0
python3 tools/stage0/qlm_cli.py build /tmp/qprobe/ffi_f64.qma --target win -o /tmp/qprobe/ffi_f64_s0.exe
wine /tmp/qprobe/ffi_f64_s0.exe
  2
  false

# P1 对照：同一源码 stage-0 → 回调页故障
python3 tools/stage0/qlm_cli.py build /tmp/qprobe/cb_thread.qma --target win -o /tmp/qprobe/cb_s0.exe
wine /tmp/qprobe/cb_s0.exe
  48
  Unhandled exception: page fault on write access to 0x0000000000000000
  ... rip:0000000140001024 ... rcx:00007e47ce4f0000 rdi:0000000000000000
```

### 6.2 引用索引（本文引用的仓库位置）

| 主题 | 位置 |
|---|---|
| stage-0 参数寄存器/寄存器池 | `tools/stage0/qlm_native.py:42-45` |
| stage-0 调用布局/栈实参 | `qlm_native.py:12857-12891`、`12893-12903`、`13724-13731` |
| stage-0 序言/对齐/尾声 | `qlm_native.py:13915-13927`、`13956-13995` |
| stage-0 返回（含 f64） | `qlm_native.py:12696-12707`、`13531-13539` |
| stage-0 聚合返回/lowering | `qlm_native.py:4840-4852`、`6959-6972`、`6170-6182` |
| stage-0 `@ffi` 白名单 | `tools/stage0/qlm.py:976-1008` |
| stage-0 Win64 FFI 编码 | `tools/stage0/qlm_pe.py:92-146` |
| stage-0 Win32 调用/shadow | `qlm_pe.py:152-171`、`124`、`162` |
| stage-0 线程 wrapper | `qlm_native.py:4453-4461`、`6838-6849` |
| stage-0 ELF 平台闸 | `qlm_native.py:11797-11810` |
| qlmc 参数映射 | `bootstrap/qlmc/qlmc.qma:6181-6195` |
| qlmc 调用布局/shadow/栈实参 | `qlmc.qma:7254-7303`、`17346-17365` |
| qlmc 序言/对齐/callee-saved | `qlmc.qma:6209-6243`、`17378-17435` |
| qlmc 发射 handler | `qlmc.qma:16427`、`16443`、`16564`、`16568`、`16891`、`16917` |
| qlmc 返回/store | `qlmc.qma:14028-14038`、`16917-16939` |
| qlmc `@ffi` 解析/槽位 | `qlmc.qma:4737-4762`、`5034`、`8399-8401` |
| qlmc 聚合布局/形参拷贝 | `qlmc.qma:6743-6767`、`8560-8590`、`10157-10168` |
| qlmc `cstr`/内建串 | `qlmc.qma:21381-21405` |
| qlmc syscall ABI | `qlmc.qma:25410-25416` |
| qlmc PE 写出（三节/无导出） | `qlmc.qma:28840-28918` |
| qlmc spawn 的 C→内部 thunk | `qlmc.qma:17675-17810` |
| 基准 76 项 | `bench/speed/run.py:312-398`、`1136`、`1261` |
| 自举数字 | `docs/versions/v4.322/CHANGELOG.md:140-146` |
| ELF 5 变量寄存器根因/回退数字 | `docs/07-gaps.md:4137-4160` |
| 现有 FFI 边界文档 | `docs/02-language.md:699-728`、`docs/07-gaps.md:28`、`docs/04-compiler.md:317-338` |

### 6.3 本版**没有**做

- 没有改 `bootstrap/qlmc/qlmc.qma`、`tools/stage0/*`、`VERSION`、
  `tools/stage0/qlm_cli.py` 的 VERSION 常量。
- 没有跑冷编/自举；探针只用了现成 qlmc 与 stage-0。
- 没有新增门禁；§4.5 的验收项只是方案，留给实现版本。
- 没有改 `docs/02-language.md` 的过期表述（5.4）；本版只在本文登记。
