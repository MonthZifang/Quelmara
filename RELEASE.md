# v5.56 交付总览 —— 统一核心 / A64 三端 / 三端图形

> 日期：2026-12-14　基线：v5.54.0（`f6b14c3`）→ 本版 `VERSION` = **5.56.0**
>
> 本文是**集成后的总览**；每条轨道的完整证据在各自的交付报告与
> `docs/versions/v5.55/CHANGELOG.md`、`docs/versions/v5.56/CHANGELOG.md`。
> 只写实测；没做的在"未做到"里逐条列出。

## 一、三条轨道的结论

| 轨道 | 结论 | 证据入口 |
|---|---|---|
| **统一核心 S1**：普通归约 `for` 自动提升为 `parfor` | ✅ 交付（语法字面量判定；`--serial`/arm64 不提升；`effect`/小 span 不提升） | `S1-REPORT.md`；`tests/unified_core_test.py` 20 个组合 0 失败 |
| **统一核心 S2+**：归约 f64/多归约的响亮拒绝 | ✅ 交付（修掉 `E_FNUM` 死分支；函数返回/赋值/形参传播；两侧同文） | `S2-WIDEN-REPORT.md`；`check_bad` 102 个负向用例全绿 |
| **A64 P0**：qlmc 非确定性 | ✅ 根因定位并修复（fix-kind 二次编码，非未初始化内存） | `P0-A64-ROOTCAUSE.md` |
| **A64 块 3**：运行库接线 | ✅ 交付（8 个例程 + `print(bool)` + 反查闸；`a64_mem_test` 41/41） | `A64-BLOCK3-REPORT.md` |
| **A64 块 4**：栈形参/窄化/清零 | ✅ 交付（x0–x7、PARAMSTK、TRUNC、ZERON、SYSCALL 等；gfx 三端可编） | `A64-BLOCK4-REPORT.md` |
| **三端图形 elf**：X11 建窗 BadMatch | ✅ 修复 5 处协议错；Xvfb 下建窗 + PutImage→GetImage 像素证据 | `gfx/REPORT.md`、`docs/13-gfx.md` |
| **三端图形 arm64** | ✅ qemu 下 7 行 stdout 与 x86-64 逐字节相同；像素校验和相等；绘图原语（clear/fill_rect/line/circle）三端校验和一致 | `docs/13-gfx.md` §3 矩阵 |
| **stage-0 对等** | ✅ 自动提升同口径；`check_ucore_parity.py` 10/10 | `STAGE0-UCORE-REPORT.md` |
| **门禁基线/工具** | ✅ `tools/dev/gate_all.py`；18 条基线红项逐条归类 | `GATE-BASELINE.md` |

## 二、合并后的自举与红线

- 冷编（原生 ELF 通道）与 PE 通道的**不动点都通过**：新 qlmc 编自己两次逐字节相同。
- x86-64 产物红线：A64 的全部改动在 A/B 上 28/28 逐字节相同；
  自动提升只对**匹配形状**生效，不匹配夹具 300（elf）/317（win）组逐字节相同。
- 新增门禁可复跑：
  - `python3 tools/dev/gate_all.py --compiler build/qlmc.exe`（全套）
  - `python3 tools/dev/check_ucore_parity.py`（统一核心两侧对拍）
  - `python3 tests/a64_mem_test.py`（A64 块 3）
  - `python3 tests/gfx_test.py`（三端图形，16 通过 / 0 失败 / 1 跳过；缺 Xvfb/qemu 时 SKIP）
  - `python3 bench/speed/ab_compare.py --base <v5.54> --new <v5.56>`（统一核心基准门禁：
    76/76 基准四趟产物逐字节相同、无一 ≥+5% 慢项）

## 三、诚实边界（未做到 / 未实测）

1. 自动提升只覆盖"纯索引归约"一种形状；运行期 span 守卫未做；`@serial` 函数级
   与 `[core] multicore` 未接进 qlmc（stage-0 已对等）。
2. S2+ 对"f64 来自数组元素 / struct 字段 / 泛型实例"的初值仍保守放行
   （qlmc 解析期无类型信息），见 `S2-WIDEN-REPORT.md §4`。
3. A64：f64（块 7）、线程/原子（块 8）、SIMD（块 9）、`RT_STR2INT`/网络/交叉自举
   （块 10）仍为编译期点名拒绝；`str_cat` 每次 mmap 一页不回收；A64 的 sret 走 x0
   而非 AAPCS64 的 x8（同源自洽，不与 C 互操作）。
4. win 端图形仍不是真窗口：本机 wine 拒绝 `CreateWindowEx`（`GetLastError=1400`，
   mingw C DLL 同样 1400），像素证据是内存 DC 的 `GetDIBits`；屏幕可见像素、
   "无显示设备"负向判据都无法在本机复现。
5. elf 端只支持默认 visual/depth（本环境 24bpp TrueColor），标题 WM_NAME、
   WM_DELETE 协商、单次 present > 65529 像素都未接。
6. 全套 `qlmc_test` 的已知红项（版本差 5 条 + wine `XDG_RUNTIME_DIR` 环境噪声
   最多 9 条 + `s22_f64print`）**不是本轮引入**；逐条归类见 `GATE-BASELINE.md`。
