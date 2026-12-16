# v5.57 — A64 块 5、统一核心 G5/候选 B 半步、三端图形收口、ELF 运行时 f64

- 日期：2026-12-15
- 基线：v5.56.0

v5.56 之后继续按"三条轨道（统一核心 / A64 三端 / 三端图形）+ 已知红清零"
推进：A64 补上字符串转整数；统一核心补上 `Quelmara.toml` 单核开关与 parfor
块数收敛；图形补上 win 真窗口、大窗口 present 分块、窗口标题 WM_NAME；ELF
运行时补上手写 f64 解析并把 `elf_diff` 的**最后一条已知红**清零。

## 一、A64 块 5 —— `RT_STR2INT`（字符串 → 整数）

- `_a64_gen_str_to_int_a64`：按 P0/块 3 的"按需发射 + 用户函数之后"模式；
  接 `_a64_rt_supported` / `_emit_ir_a64_callrt` 白名单，失败路径带出
  `RT_EPRINT` 依赖，`_a64_check_rt_refs` 反查闸同步。
- 语义与 x86 `_gen_str_to_int` 逐条对齐：可选符号、十进制、非法/溢出
  fail-fast（rc=1、同文 stderr）、`INT64_MIN` 按 §7.60 同拒。
- 判据：`tests/a64_str2int_test.py` **48 通过 / 0 失败**（合法/非法字面量/
  运行期非法/INT64_MIN/MAX+1/空串/只有符号 7 组），elf 与 arm64 的
  stdout+stderr+rc 逐字节相同；`a64_mem_test` 41/41；A64 套件全绿；
  x86 A/B 28/28 same；冷编不动点与注释扰动通过。

## 二、统一核心 G5 —— qlmc 读 `Quelmara.toml` 的 `[core] multicore=false`

- `main` 在 `_scan_cli_flags(a)` 之后、`parse()` 之前调 `_apply_toml_serial()`：
  只认 cwd `Quelmara.toml` 的 `[core]` 段与 `multicore=false` / `threads=1`，
  等价 `--serial`（落 `SW_TARGET` bit16，parfor worker 在解析期合成）。
- 其余段/键/不认识语法忽略；文件不存在行为与旧版逐字节相同；认得的键非法值
  （`multicore="x"`、`threads=-1/"1"/1.0/0x4/2^64+1` 回绕）→ 明确诊断 + rc=2。
- 判据：`tests/toml_serial_test.py` 在 ELF 宿主、PE 宿主、CI 的 stage-0 产 PE
  三种链路上各 **64 通过 / 0 失败**；无配置 23 clone、`multicore=false` /
  `threads=1` 均 0 clone 且产物与 `--serial` 逐字节相同；旧编译器负对照
  30/64（证明夹具能抓缺失）；x86 A/B 28/28 same。

## 三、统一核心候选 B 半步 —— parfor 块数按 span 收敛

- `nch = clamp(ceil(span / PARFOR_GRAIN), 1, min(cores, 64))`，grain 取 **4096**
  （实测标定：65536 会让 `prime_parallel` 慢 4.3×）；未做动态领块/窃取。
- 效果：span=1000 的 parfor `clone` 从 23 降到 **0**，`200×span=1000` 148ms→0.93ms；
  span=2e6 仍 23 clone、结果逐位不变；`tests/unified_core_test.py` 20 组合
  0 失败；143 夹具 A/B 中 236 逐字节相同、20 条 parfor 夹具产物变化但
  ELF+WIN stdout 全同。

## 四、三端图形 —— win 真窗口 / 大窗口 present / 窗口标题

- **win 真窗口**（v5.56 后补）：`CreateWindowExW` + `GetDC(hwnd)` + `StretchDIBits`，
  失败回退屏幕 DC；`gfx_win_hwnd()` 暴露句柄。判据 `[2]`（回退）与 `[2c]`
  （Xvfb + 独立前缀下真窗口 `hwnd≠0`、`screen_pix=16711935`）都 PASS。
- **大窗口 present 分块**：X11 单请求 16 位 length 上限（65529 像素）→ 按行
  分块（320 列 → 204 行 = 65280 像素/块），每块带 `dst_y`，最后同步一次。
  320x240（76800 像素）在 elf 与 arm64 均 `present=0`、整窗
  `cpu_cs == dc_cs == 88660037`（旧实现 `-4`）；判据 `[7]/[7b]`。
- **窗口标题 WM_NAME**：建窗 + Map 后 `InternAtom(WM_NAME/STRING)` +
  `ChangeProperty`；独立纯 Python X11 客户端 `GetProperty` 读回，elf 与
  qemu arm64 均与传入 title 逐字节相同（`wm_name_hex=67667820776d6e616d65203536`），
  空标题跳过；判据 `[8]`。注意 ChangeProperty 头 24 字节、`data_len` 在 +20
  （漏了会 `BadLength(16)`）。
- `tests/gfx_test.py` 从 16 条扩到 **23 通过 / 0 失败 / 1 跳过**（SKIP = win
  无显示不可复现）：新增 [2d]/[2e]（win 标题 + 关闭消息循环）、[8]/[8b]
  （elf/arm64 WM_NAME 与 WM_DELETE_WINDOW）。

## 五、ELF 运行时 f64 解析 —— `elf_diff` 最后一条已知红清零

- x86-64 ELF 的 `RT_FPARSE` 换成手写 `__fparse`：`bootstrap/qlmc/fparse_elf.S`
  （672 B 机器码）嵌入 qlmc，按需发射在用户函数之后；E_FNUM 只对 AArch64
  继续拒绝。数值用 x87 80 位扩展精度（19 位尾数 + 精确 10^k 表 + 1e22 分块），
  语义 = msvcrt strtod 的"最长合法前缀"（PE 本就没有 fail-fast 诊断）。
- 判据：`s22_f64print` 的 stage-0 native / qlmc PE / qlmc ELF stdout md5
  全部 `2157a8acc9adac5375b7245da3e4ba7f`（173 B, rc=0）；`tests/elf_diff.py`
  全量 **253 通过 / 4 SKIP / 0 已知红 / 0 失败**（exit 0）；`check_bad` 102/102；
  product A/B：PE 0 差异、ELF 仅 2 条预期差异（s22、t64_math 从编不出→可编），
  其余 577 组产物逐字节相同；冷编不动点。
- 精度边界：80 位扩展二次舍入使 0.008–0.027% 的随机/边界对拍差 1 ulp
  （max ulp = 1；s22 字面量位模式与 strtod 完全一致）；>19 位有效数字截断；
  次正规边界可能 1 ulp；nan/inf/hex 浮点词法层不可达。

## 六、stage-0 C 后端 parfor 元组修复（3 条已知红清零）

- v5.55 把 for/parfor AST 扩成 7 元（行号 / reduce 名），C 后端 `gen_parfor`
  仍按 5 元解包 → `ValueError: too many values to unpack`。改为位置索引
  `s[1]..s[4]` 兼容 5/7/8 元。
- 判据：`tests/run_native_tests.sh` 从 166/3 变为 **169 通过 / 0 失败**；
  三条（t10、game_loop、prime_parallel）单跑 rc=0 且与 native 输出逐字节相同；
  check_bad --stage0-only 102/102、check_ucore_parity 10/10、check_docs PASS。

## 七、门禁与基准

- `tools/dev/run_a64_gates.sh` 扩到 **7 级**（a64_mem / a64_arch / a64_prologue /
  gfx / ucore_parity / a64_str2int / toml_serial），一次运行 7 通过 / 0 失败；
  `.github/workflows/ci.yml` 增 `a64gates` job。
- `benchspeed` ELF 与 win PE 两侧基准都验了"不许变慢"：76/76 基准四趟产物
  sha256 全同；ELF 终测最大 +2.6%、win PE 最大 +3.2%，都无项 ≥5%；
  win 与 ELF 的 stdout 校验和 76/76 相同。
- 项目记忆全量挖掘（两层 82124 条 / 1391 shards）产出 `MEMORY-BACKLOG.md`：
  16 条已解决（逐条给提交/报告/测试证据）、44 条仍缺、10 条无法判定 +
  top-15 决策清单。

## 七点五、A64 块 7 —— f64 标量全链路（编码器/D 寄存器/FBIN/FCMP/F64FMT）

- 14 个 FP 编码器（GNU as 逐条对拍）+ `vloc>=XLOC → d(loc-64)`（d0-3
  临时 / d4-5 scratch / d6-15 变量）+ 序言保存 d6-d15 与 f64 常量槽写入；
- `OP_F64IMM/FBIN/FCMP/ITOF/FTOI/FNEG` 全部发射；FTOI 用位模式阈值修正
  `fcvtzs` 饱和语义；FCMP 用专用条件表（GT/GE 不用 HI/HS）；
  `print(f64)`/插值/`.to_str()` 走移植的 `RT_F64FMT`（629 行算法）；
- 判据：5 条最小夹具（print(1.5)/1.5+2.5/1.5<2.5/to_int(1.5)/-1.5）在
  qemu-aarch64 与 `--target elf` 的 stdout/stderr/rc 逐字节相同；主夹具 64
  行 golden；`tests/a64_f64_test.py` **44 通过 / 0 失败**；x86 A/B 28/28；
  冷编不动点与注释扰动通过；
- 边界：`RT_FPARSE` 按设计不做（`1e300` 与 `import std.f64` 的 A64 路径仍
  编译期拒绝）；编码器未进 a64-enc-selftest；f64 性能未测。

## 七点六、块 8 后续与其它收口

- **A64 原子加/原子 CAS**（块 8a）：`ldaxr/stlxr` 循环、按需发射；
  `tests/a64_atomic_test.py` **29 通过 / 0 失败**；边界：A64 spawn 未接，
  原子只保证单线程语义。
- **std/f64 去 19 位字面量残差**：`_decompose` 阈值改 `2^32 * 2^31`
  （编译期精确折叠、位模式不变），IR `RT_FPARSE` 调用点 0；`tests/f64_elf_test.py`
  12 通过 / 1 SKIP；ELF/PE 与 stage-0 golden 18/18 行相同。
- **std 门禁两条长期红清零**：`check_std_elf_lib` 78 = 65 必过 + 13 已声明
  （floor 62→65，CI --max-gap 12→13）；`check_std_import` 78/78（`pub const`
  与跨模块 const 初值口径修正）。
- **S2 残差 M01**：容器来源的 f64 归约初值在解析期同文拒绝；
  `check_bad` 107/107（41 条两侧同文）。
- **门禁**：`run_a64_gates.sh` 扩到 8 级；项目记忆全量挖掘产出
  `MEMORY-BACKLOG.md`（16 已解决 / 44 仍缺 / 10 无法判定 + top-15）。

## 七点七、qlmc f64 临时值跨循环活区间（XMM 0 复用）修复

- 根因：`_rebuild_temp_ends` 只算 f64 临时值到"线性最后一次读"，忽略回边再次读；
  `_alloc` 于是把同一 XMM0 复用给循环体临时值 → 阈值被改写、循环不终止（PE/ELF 同病）。
- 修法：收集回边 `(h,e)`，定义在 `h` 前且最后读落在 `[h,e]` 的 f64 临时值 `en=e`
  （嵌套循环不动点）；只动 f64 的 XMM 临时池。
- 判据：最小复现 ELF/PE `-1`→`934`（=stage-0），嵌套变体 `312`；262 夹具 × ELF/PE
  **520/520 产物逐字节相同**；冷编不动点；`f64_elf_test` 12/1；`check_bad` 107/107。
- 残余：f64 临时值落 XMM6-15 时无保存槽（调用方 XMM6+ 被踩），报告 §6 单列、未修。

## 八、A64 块 8 最小面 —— 原子加 / 原子 CAS

- `_a64_gen_aadd_a64` / `_a64_gen_acas_a64`：`ldaxr/stlxr` 循环（按需发射 + 用户
  函数之后），语义按 x86 同口径：`atomic_add` 返回**旧值**、`atomic_cas` 返回
  旧值（cmpxchg rax 口径，不是 1/0 成功位）；扩 `_a64_rt_supported` /
  CALLRT 白名单 / `_a64_check_rt_refs`。
- 判据：`tests/a64_atomic_test.py` **29 通过 / 0 失败**（合法/失败两阶段
  stdout+stderr+rc 三通道逐字节相同）；A64 既有套件（mem 41、str2int 48、
  arch 11、fn_prologue 5、container 7、hello 12、iface 7、fib 28、frame_slot 12）
  全绿；x86 A/B 28/28 same；冷编不动点与注释扰动通过。
- 边界：A64 spawn 未接，原子只保证单线程语义；qemu-user 单线程下 stlxr 恒成功，
  LL/SC 重试分支只有反汇编证据（`cbnz` 回边），无竞争动态证据；
  `mem_xchg(26)`/fence/acquire-release 属块 8 后续。

## 九、诚实边界

- A64：f64（块 7）只有施工图（`docs/reports/A64-F64-DESIGN.md`），未实现；线程/原子（块 8）、
  SIMD（块 9）、网络/交叉自举（块 10）仍为编译期点名拒绝。
- parfor 块数收敛只做"防空块"，动态领块/窃取未做；`nch==1` 时仍分配 512B
  句柄数组。
- win 端：真窗口只在有 X 会话时成立；无边框（无 WM 时 overlapped 客户区计算
  异常）；标题与关闭消息循环见 v5.57 的 `docs/reports/GFX-WINTITLE-REPORT.md`。
- elf 端：只支持默认 visual/depth；无 BIG-REQUESTS；无窗口管理器时
  "标题栏可见"无视觉证据；WM_DELETE 见 `docs/reports/GFX-WMDELETE-REPORT.md`。
- fparse 的 1 ulp 差异与 >19 位截断见 §5 边界。
