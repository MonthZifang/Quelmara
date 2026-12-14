# v5.36 — CI 装上 aarch64 binutils：**5 个 A64 测试终于能在 CI 上跑**

- 日期：2026-12-14

## 一、为什么这件事重要

v5.33 的 agent 主动报告了一个 CI 缺口：

> 新测试 `a64_fn_prologue_test.py` 依赖 `aarch64-linux-gnu-objdump`；
> **CI 没装 aarch64 binutils，所以我没往 `ci.yml` 加这一步** —— 需要的话先给 CI 装。

**在此之前**：A64 的编码器对拍、序言反汇编**只在本地能跑**，CI 上**完全没有保护**。

## 二、装了什么、装在哪

**`binutils-aarch64-linux-gnu`**（apt，`--no-install-recommends`），装在两个 job：

| job | 位置 | 理由 |
|---|---|---|
| `linux` | setup-python 之后（`ci.yml:40`） | 跑纯 Python 的 GNU as 对拍 |
| `elfdiff` | wine 安装之后、**构建 qlmc 之前**（`ci.yml:214`） | 跑需要新鲜 qlmc 的 A64 测试 |

### 一个正确的判断：**没有装 qemu-user**

> 这五个测试**都不执行 AArch64 指令** —— `a64_emu.py` 是纯 Python 模拟器，
> 序言门禁只做 objdump/GNU as 字节比对，编码器差分跑的是 qlmc 的 x86 PE。
> **qemu 只有 `tests/at_abi_test.py` 用，不在本任务范围。**

**它没有为了"保险"多装一个依赖。**

## 三、接了 5 个 A64 测试

| job | 测试 | 结果 |
|---|---|---|
| `linux` | `tools/dev/a64_enc_gnu_as.py` | **42/42**（纯 Python EncA64 ↔ GNU as） |
| `elfdiff` | `tests/a64_fn_prologue_test.py` | **5/5**（新接） |
| `elfdiff` | `tests/a64_enc_diff.py --run build/qlmc.exe` | **180/180**（新接） |
| `elfdiff` | `tests/a64_arch_test.py` | **7/7**（保留） |
| `elfdiff` | `tests/a64_elf_container_test.py` | **7/7**（保留） |

**全部接在构建 qlmc 之后**（复用新 `build/qlmc.exe`，不是主树陈旧的 v4.260）。

**顺带修了 `a64_enc_diff.py --run`**：新增 `tool_cmd()`（`.py`→python / ELF→直接跑 / **PE→wine**），
并设 `WINEDEBUG=-all`。本地 **180/180**。

## 四、✅ 降级路径设计（这是本版最有价值的部分）

**apt 装不上时**：
- 安装步骤写 `A64_BINUTILS=0` 到 `$GITHUB_ENV`、打 `::warning`、写 job summary
- `linux` 的 `gnu_as` 门禁显式 `[SKIP] ...缺 aarch64-linux-gnu-as/ld/objcopy` 并 `exit 0`
- `elfdiff` 的 prologue 改用 `--no-objdump` 继续跑第 1/2/5 层
- **日志和 summary 都写清"不是绿色通过"**

### 实测降级行为

| 场景 | 行为 |
|---|---|
| 缺交叉工具，**不带** `--no-objdump` | **rc=2**，`"本机没有 … 不允许静默跳过"` |
| 缺交叉工具，**带** `--no-objdump` | **PASS=3 FAIL=0 SKIP=2**，逐条打印 `[SKIP] 3 第三方反汇编` / `[SKIP] 4 GNU as 交叉验证` |
| `a64_enc_gnu_as.py` 直接调用缺工具 | **rc=1**，`"缺少交叉 binutils"` |

> **核心原则：缺依赖时"明确报错或明确 SKIP"，不静默通过。**
>
> 这和本项目修过的五个门禁盲区是同一个纪律 ——
> **"CI 绿"必须真的意味着"验过了"，而不是"没验"**。

## 五、本地验证

用现成最新 qlmc（`wt-slg` 的 12-13 23:47 构建，A64 相关行改动数 **0**），未冷编：

```
arch self-test 8/8 · arch 7/7 · container 7/7 · prologue 5/5（SKIP=0）· enc_diff 180/180 · gnu_as 42/42
```

`python3 -c yaml.safe_load` 通过；所有 bash 块 `bash -n` 通过；文本门禁全 PASS；
`check_cases` self-test 51/0 + **ratchet 175≤175**；`backlog` self-test 8/0 + 404 条。

## 六、A64 现在的验证链

| 层 | 工具 | 能跑在 |
|---|---|---|
| **指令编码** | `a64_enc_gnu_as.py`（42 组） | **CI `linux`（纯 Python）** |
| **指令编码（Quelmara 侧）** | `a64_enc_diff.py`（180 组） | **CI `elfdiff`** |
| **序言/尾声** | `a64_fn_prologue_test.py`（5 项） | **CI `elfdiff`** |
| **ELF 容器** | `a64_elf_container_test.py`（7 项） | **CI `elfdiff`** |
| **arch 轴 / 拒绝路径** | `a64_arch_test.py`（7 项） | **CI `elfdiff`** |
| **执行级（qemu）** | `at_abi_test.py` / `a64_iface_test.py` | **仅本地**（需 qemu） |

**⇒ 除了"真跑指令"，其余 A64 正确性在 CI 上都有保护了。**

## 七、A64 进度

| 阶段 | 状态 |
|---|---|
| A64-0 地基（arch 轴） | ✅ v5.22 |
| A64-1 编码器（97 函数，三方对拍 180/180） | ✅ v5.25 |
| A64 ELF 容器（ET_DYN + 0x4000） | ✅ v5.30 |
| A64 序言/尾声 | ✅ v5.33 |
| **A64 测试上 CI** | ✅ **v5.36** |
| **A64 `_emit_ir_a64`（IR→A64）** | 🔜 设计中（真正的主体） |
| A64 最小 runtime | 🔜 |
