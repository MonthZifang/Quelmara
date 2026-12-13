# v5.12 — aarch64 转 ET_DYN（PIE）+ `a64_emu` 从"假绿"变"真红"

- 日期：2026-12-14
- 影响面：`tools/stage0/qlm_arm64.py`、`tests/a64_emu.py`、`tools/dev/pie_sweep.py`

## 一、aarch64 后端转 ET_DYN —— **P1 落地，+170/−58，3 文件**

按 v5.11.1 的判定（88 行后端 + 42 行模拟器）实施：

| 文件 | 改动 |
|---|---|
| `tools/stage0/qlm_arm64.py` | **+74/−29**：`EncA64` 加 `adrp_add_placeholder`/`adrp_add_words`；5 个地址发射点换 **2 字占位**；global/code 回填改镜像内偏移；`_start` 调 `__qlm_pie_init`（`ADR` 取运行期地址−链接地址 = `load_bias`，逐 vtable 槽 `+= bias`）；`e_type 2→3` |
| `tests/a64_emu.py` | **+79/−13**：解析 `e_entry`/`PT_LOAD`、**ET_DYN 随机 4K 对齐 bias**、**BSS 零填**；`ADRP`/`ADR`/`LDR-literal`；`ADD/SUB/SUBS imm` 补 **`LSL#12`**；`write` 非法 buffer 返 `-EFAULT`；`QLM_A64_BIAS` 可固定 bias 复现 |
| `tools/dev/pie_sweep.py` | +17/−16：P1 后后端本身产 ET_DYN，改为"复制当前后端只翻 `e_type`"产 ET_EXEC 对照（判据不变） |

## 二、验证：27 SAME / 0 DIFF / 0 SKIP

| 判据 | 结果 |
|---|---|
| `pie_sweep --all` | **27 SAME / 0 DIFF / 0 SKIP**（合并 master 后复跑仍 27/0/0） |
| qemu 实跑 | **6/6 rc=0**：`hello` `fib` `collatz` `t52_iface` **`t54_iface_dyn`（真动态分发 7 槽）** `t104_generic_enum_impl` |
| stdout 逐字节 | 与旧 ET_EXEC **全部一致** |
| **`hello` stdout sha256** | `c8abc255…` —— **旧 ET_EXEC / 新 e_type=2 对照 / 新 PIE 三者完全一致** |
| `readelf -h` | 所有产物 `Type=DYN (Shared object file)`、`Machine=AArch64`、`e_entry=0x400078` |

### 体积收益（旧 ET_EXEC → 新 PIE）

| 程序 | 减少 |
|---|---:|
| hello | −504 B |
| fib | −240 B |
| collatz | −312 B |
| t52 | −216 B |
| t54 | **−2,092 B** |
| t104 | **−2,500 B** |
| t118 | **−3,356 B** |

纯地址点"4 字→2 字"的收益是 fib 272 B / t54 2,232 B / t118 3,408 B；
**净收益少掉的正是 `__qlm_pie_init`**（固定 32 B + 8 B/表 + 12 B/槽）。

## 三、🔴 `a64_emu` 从"假绿"变"真红"（本版最重要的安全改动）

**改前**：`a64_emu.py` 固定从 `0x400078` 装载、**不读 `e_type`、不零填 BSS、无重定位**
⇒ **PIE 的绝对地址/vtable 槽 bug 全部假绿**。

**实测（改前）**：只翻 `e_type` 的 `t1` —— qemu `rc=139 @0x401c60`，**模拟器判 `rc=0`**。

**改后：三个坏样本与 qemu 同址失败，逐字节一致**

| 样本 | qemu `si_addr` | 模拟器 |
|---|---|---|
| `abs`（绝对地址） | `0x40029c` | ✅ 同址 |
| `vtable`（数据段函数槽） | `0x40025c` | ✅ 同址 |
| `t1`（旧后端只翻 `e_type`） | `0x401c60` | ✅ 同址 |

**并且**：`QLM_A64_BIAS=0` 能复现旧的固定基址假绿（`abs` rc=0）；**默认随机 bias 下变红**。

> **这比"修好一个 bug"重要** —— 它把一条**永远假绿的验证链**变成了真判据。
> 这是本次会话发现的**第五类门禁盲区**（门禁以为在验 X，实际只验了 Y）的修复。

## 四、其他验证

| 判据 | 结果 |
|---|---|
| `tests/a64_iface_test.py` | **7/7 PASS** |
| `tests/run_native_tests.sh` | **PASS=168 FAIL=0**（含 `[7]` a64 t1/dbg/fib/divmod/t97/t122/t171、`[10]` t9/t11、`[21]` str 段） |
| vtable 启动修正 | 实测 7 个槽全部 = 链接地址 + bias |
| **x86-64 零改动** | `git diff master..HEAD` 只有上述 3 文件；`qlm_native.py` / `VERSION` / `qlm_cli.py` **零 diff** |

## 五、collatz 模拟器收口（原「未收口」项现已关闭）

`collatz` 用纯 Python 模拟器约 **3.8 亿条指令**，默认 2 亿步上限不够；
**已用 6 亿步上限跑完（约 25 分钟）：rc=0，stdout 与 qemu 完全一致。**

另：合并主线后 `bash tests/run_native_tests.sh` **PASS=169 FAIL=0**
（含 `[7]`/`[10]`/`[21]` 全部 a64 段 + 新 `[28]` `*at` ABI）。

## 六、意义

**aarch64 现在产的是 Android 要求的 `ET_DYN`（PIE），而且有能抓住 PIE bug 的模拟器。**

这是 Android 路线的 **P3 完成**（原计划 2–4 人日）。
剩下的是 P2（`*at` ABI 修复，在跑）、P0（真机 go/no-go，需设备）、P4+（qlmc A64 发射层）。
