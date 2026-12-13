# v5.11.1 — Android（aarch64）平台可行性调研

- 日期：2026-12-13
- 任务：只出方案与工作量，不实现；核对 Android ABI/Bionic/PIE/裸 syscall 约束，给出 aarch64 syscall 对照表、三条路线权衡、分阶段计划与最小可行性验证计划
- 影响面：文档（`docs/10-platforms.md`、`docs/README.md`）；**不改代码、不改 `VERSION`、不冷编**

## 改动

| 文件 | 改了什么 |
|---|---|
| `docs/10-platforms.md` | 新增：Android 技术约束逐条（带官方文档/AOSP 源码依据）、aarch64 syscall 对照表、A/B/C 三路线人日与版本数、推荐路线与 P0–P6 阶段、adb/qemu/GitHub Actions 验证路径、L0–L4 最小验证计划、未决实测清单 |
| `docs/README.md` | 索引新增 `10-platforms.md` |

## 关键结论

- 阶段 0 已有 `--target arm64`（805 行发射器）与独立 A64 编码器/165 B `ET_DYN` 静态 PIE hello；AArch64 裸 syscall 在 qemu 下已跑通；并发轨的 88 行 PoC 已证明旧后端可迁 PIE，27 程序 stdout 逐字节一致。**真正缺口是 qlmc 的 A64 发射层与 Android 真机验证，不是指令编码从零开始。**
- 推荐 **A（aarch64 裸 syscall）**：A0 真机 go/no-go 5–8 人日（含 88 行 PIE PoC + 42 行模拟器补丁）；qlmc A64 子集 15–22 人日；全量 + JNI 另计。B（NDK/C）最快但违背 `00-convention.md` §0，只做 CI 对拍。C（动态 Bionic）仅在“必须 APK/JNI”时考虑。
- 纠正三处 syscall 常见误读：aarch64 的 22 是 `epoll_pwait`（非 `epoll_wait`）；没有 `poll`（用 `ppoll=73`）；没有 `mkdir/unlink/access`（用 `mkdirat=34`/`unlinkat=35`/`faccessat=48`，且参数顺序不同）。

## 验证

| 命令 | 结果 |
|---|---|
| `python3 tools/dev/verify_arm64_enc.py` | 23/23 条编码与 GNU as 逐字节一致；165 B `ET_DYN` hello 在 `qemu-aarch64` 下输出 `hello, arm64`、rc=0 |
| `python3 tools/stage0/qlm_cli.py build examples/hello.qma --target arm64` + `tests/a64_emu.py` | 模拟器输出 `Hello, Quelmara`、rc=0（当前 `--target arm64` 产物仍是 `ET_EXEC`） |
| `python3 tools/dev/check_docs.py` | 见本次提交后的门禁结果 |

## 已知边界 / 遗留

- **未上真机/Android 模拟器**：本机没有 `adb`/Android SDK；文档中的 `/data/local/tmp` 结论来自 AOSP SELinux 规则与官方行为变更，仍需 P0 实测。
- 未验证静态 `ET_EXEC` 与静态 PIE 在具体 OEM Android 10+/15 上的差异；未验证 16 KB 页设备；未验证 app 域 seccomp 对 `clone` 的行为。
- 本版本不包含任何代码改动；`VERSION` 与 `tools/stage0/qlm_cli.py` 的 `VERSION` 常量保持 5.11.0。
