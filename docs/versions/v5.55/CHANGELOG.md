# v5.55 — 统一核心 S1/S2+、三端图形 AGFX 首版、A64 P0 与块 3

- 日期：2026-12-14
- 基线：v5.54.0（`f6b14c3`）

本轮把项目记忆里登记的三条轨道各自推进到"可复跑的判据"：统一核心（S1 自动
并行提升、S2+ 归约形状拒绝扩宽）、A64 第三后端（P0 非确定性根因 + 块 3 运行
库接线）、三端图形（AGFX：win 有像素证据、elf 在 Xvfb 下建窗/像素打通）。

## 一、统一核心 S1 —— 普通归约 `for` 自动提升为 `parfor`（候选 A）

**语法字面量判定**（不依赖类型推断，失败方向永远是"不提升"）：

- `let mut acc = <整数字面量>` 紧跟 `for i in <整数字面量>..<整数字面量>`；
- span ≥ `AUTO_MIN_SPAN`（1048576）；
- 体是**单条** `acc = acc + <纯下标表达式>`，表达式只含 `i` / 整数字面量 /
  `+ - * & | ^`；
- `--serial` 与 `--target arm64` 在**解析期**就不提升（`_scan_cli_flags` 已
  在 `parse()` 之前落位，修掉 handoff §B-B）；`effect.qma` / 小 span 不提升。

显式 `parfor` 与自动提升共用同一条 `_make_reduction` 路径，避免造出第二种
AST 形状。

判据（`tests/unified_core_test.py --qlmc <new>`）：

| 夹具 | 默认 | `--serial` | `--target arm64` |
|---|---|---|---|
| `ordinary`（提升） | clone 23–29，stdout `2666664666667000007` | 0 clone，stdout 相同 | `dump` fns=1（不提升） |
| `explicit`（显式 parfor） | clone 23–31 | 0 clone | — |
| `spawn` | 1 clone | 0 clone | — |
| `effect` / `small` | 0 clone | 0 clone | fns=1 |

不匹配夹具的产物逐字节不变（elf/win 各 300/317 组 `cmp` 相同）；冷编不动点通过。

## 二、统一核心 S2+ —— 归约形状的响亮拒绝扩宽（两侧同文）

- 修掉 S2 v1 的**死分支**：判据查 `E_NUM`，浮点字面量实际是 `E_FNUM`；
- 覆盖"经函数返回 f64"（`Fn.ret_t` + token 预扫描，关掉 main 在前的盲区）、
  赋值/形参传播、`reduce v` 显式子句并入候选全集；
- 诊断顺序固定：f64 → 多归约 → 无归约，候选按名字典序；
- stage-0 侧同口径（`fn.f64vars` + 循环体静态扫描）。

判据：`check_bad.py` 102 个负向用例全绿（36 个两侧正文逐字相同、0 个单侧
分叉）；5 条新夹具正文含行号逐字相同；无关产物 12/12 逐字节相同；不动点通过。

## 三、A64 P0 —— 非确定性根因是 **fix-kind 二次编码**，不是未初始化内存

- `_a64_adrp_add_seq` 内部已经 `_a64_fixkind(2, tk)`，块 3 的 12 个运行库发射点
  又包了一层 → `kind=48`，`resolve_seq` 的 `(48-6)%8=2` 解成 `FK_STR`，拿 bss
  偏移 1080 去查长度 15 的字符串表 → **编译器自己** `vec index out of bounds`。
- 这解释了"同一份源码两次冷编产物相同，但一版稳定崩"的指纹：崩的是**产物里
  那条错 kind**，与布局/注释无关；加探针/改注释改变的是冷编产物的指令地址，
  才让现象看起来"布局敏感"。
- 修法：12 处调用点改回裸 `FK_*` + `_a64_adrp_add_*` 入口断言；`MEMCPY/ALLOC/
  NCORES/EPRINT` 改为按需发射并放到用户函数之后；另修 `__alloc` 的 bss 8 字节
  对齐/LDAXR、CBNZ 被换成 b.cond、释锁返回值、init 路径地址；中转寄存器
  `x9 → x13`（x9 是 vloc 临时池）。

判据：t15/fib/t_mem/vec 的 `--target arm64` 产物在 qemu-aarch64 上 stdout 与
`--target elf` 逐字节相同；x86 A/B 28/28 same；不动点；注释扰动门禁产物不变。

## 四、A64 块 3 —— 运行库全接线 + 反查闸

- 8 个已实现例程（memmove/zero/str_cat/str_eq/strcmp/memcmp/pbool/die）按
  P0 的"按需发射"模式接线；`print(bool)` → `RT_PBOOL`；补 `OP_ZERON`。
- `CALLRT` 白名单与 `_a64_rt_supported`、`_a64_check_rt_refs` 反查闸三者对齐：
  未接线的 `RT_*` 一律编译期点名，不再静默 `bl` 进 x86 死字节。
- 修 3 个"从未执行过所以没暴露"的指令级 bug：`_a64_stp/_a64_ldp` signed-offset
  不写回 sp、memmove 必须与 x86 同为无条件反向、late runtime 覆盖 `rt_pos`。

判据：`tests/a64_mem_test.py` 41/41（8 夹具 × {elf,arm64} 的 stdout/stderr/rc
逐字节相同，含 assert rc=1 与 eprint）；22 个 selfhost 夹具 same / 0 diff /
19 显式拒绝；既有 A64 门禁（hello 12/12、fib 28/28）保持。

## 五、三端图形 AGFX —— elf 端 X11 协议修复

v5.55 的 BadMatch/-3 实测是 **5 处 X11 协议错**，不是 qlmc 的字节写路径：

1. 资源 id 固定 `0x00100000`，不在 server 的 resource-id-base 空间（IDChoice）；
2. `CreateWindow` 把 title 写进请求体（核心协议没有 window-name 字段，
   `length` 口径错 → BadLength/请求错位）；
3. "SelectInput" 用 opcode 43（实为 GetInputFocus）→ 真正发法是
   ChangeWindowAttributes(opcode 2)+CWEventMask；
4. `GetImage` Reply 头没有 size 字段，读 `p+20` 恒 0 → 读回必失败，
   改用 `reply.length*4`；
5. `PutImage` 把 8 字节/像素按 4 字节连续拷贝 → 4×4 方块漂移，
   改为逐像素取低 4 字节。

判据（Xvfb 320x200x24）：`gfx_hello` rc=0、`client=64x48`、`present=0`；
PutImage → GetImage 的 `cpu_cs == dc_cs == 3375135557`（X server 是裁判）；
`DISPLAY` 指向不存在 socket → rc≠0 且 0.00s 明确失败；`tests/gfx_test.py`
6 PASS / 0 FAIL / 2 SKIP（win 无显示不可复现、arm64 待块 4）。

## 六、门禁工具与 stage-0 对等

- `tools/dev/gate_all.py`：一条命令跑全套门禁（docs/cases/static_words/bad/
  qlmc_test/bootstrap/elf_diff/gfx），统一摘要 + `--json`，失败项打印尾部；
- `docs/reports/GATE-BASELINE.md`：v5.54 基线 18 条红项逐条归类（版本差/环境噪声/已知缺陷/
  未实现），无一为源码回归；
- stage-0 对等：`auto_pure_index` / `auto_reduction_candidate` / `AUTO_MIN_SPAN`
  与 qlmc 同口径，命中后走既有 `lower_parfor`；单核/arm64 不提升；
  `tools/dev/check_ucore_parity.py` 10/10 PASS；`run_native_tests.sh` 166 PASS /
  3 FAIL（3 条红在基线即存在：t10 与 C 后端 `gen_parfor` 五元解包）。

## 七、诚实边界（未做 / 未实测）

- 自动提升只覆盖"纯索引归约"一种形状；运行期 span 守卫未做（字面量边界已在
  编译期判定，更严格）；`@serial` 函数级开关与 `Quelmara.toml [core]` 未接进
  qlmc；循环变量作用域既有缺陷（`for i` 之后仍可读 `i`）未修。
- S2+ 仍放行"f64 来自数组元素/struct 字段/泛型实例"的初值（qlmc 解析期无类型
  信息时会保守放行），已写进 `docs/reports/S2-WIDEN-REPORT.md §4`。
- A64：f64（块 7）、线程/原子（块 8）、SIMD（块 9）、`RT_STR2INT`/网络/交叉自举
  （块 10）仍为编译期点名拒绝；`str_cat` 每次 mmap 一页不回收；A64 的 sret 走
  x0（不与 AAPCS64 的 x8 互操作）；`__alloc` 原子语义未在多线程 A64 上验证。
- win 端仍不是真窗口（本机 wine 拒绝 `CreateWindowEx`，`GetLastError=1400`，
  mingw C DLL 同样 1400）；屏幕可见像素无证据，像素证据是内存 DC 的 GetDIBits。
