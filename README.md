# Quelmara

> **原生编译 · 多核默认 · 网络原生 · 自研后端**
> x86-64 ELF ｜ PE32+（无 CRT）｜ AArch64 ｜ C99（仅交叉验证）

一门**从零自研的系统级编程语言**——语言、编译器、标准库、工具链全栈自有，
不依赖 LLVM / GCC / CRT：指令编码、ELF64 与 PE32+ 写出、AArch64 发射器全部手写，
产物是单文件可执行程序。设计取舍与项目定位见 [`docs/01-overview.md`](docs/01-overview.md)。

**[`docs/README.md`](docs/README.md) 是唯一文档入口**；本页只做导航与快速上手。

---

## 三十秒上手

Windows（仓库自带入口脚本 `quelmara.cmd`）：

```bat
quelmara build examples\hello.qma --target win -o build\hello.exe
build\hello.exe
```

任何有 Python 的平台（引导层等价入口）：

```bash
python tools/stage0/qlm_cli.py run examples/hello.qma --target win
python tools/stage0/qlm_cli.py version     # 版本、后端与优化/工具能力清单
```

`version` 是确认"这台机器能做什么"的最快方式：它直接打印当前版本、四个后端
目标（含各后端边界）以及已接入的优化 pass 与子命令。

---

## 四个后端目标

| `--target` | 产物 | 说明 |
|---|---|---|
| `native` | x86-64 ELF64 | Linux 默认，裸 syscall，无动态链接器 |
| `win` | x86-64 PE32+ | Windows 默认，无 CRT，只导入 `kernel32` / `ws2_32` |
| `arm64` | AArch64 ELF64 | 部分特性未接，遇不支持形态编译期报错 |
| `c` | C99 源码 | **仅交叉验证，不是产品链路** |

> 产品产物一律由自研后端产出。`c` 后端存在的意义是"另一套实现"用于对拍，
> 详见 [`docs/04-compiler.md`](docs/04-compiler.md) 的流水线说明。

---

## 设计取舍

| 取舍 | 选择 | 代价 |
|---|---|---|
| 后端 | 只允许自研后端进产品链路 | 无成熟优化器可借力，性能靠手写 pass |
| 并发 | 多核默认开启（`parfor` / `spawn` / `chan`） | 运行时自带线程管理，栈固定 512 KB |
| 网络 | 原生 `tcp_*` / `udp_*` 内建 + IOCP reactor | 目前仅 Windows 有 reactor，Linux 侧待补 |
| 依赖 | 零第三方运行时，标准库纯 Quelmara 实现 | 库的成熟度要自己长 |
| 表达力 | 有意收窄：泛型单参数显式实例化、`match` 必须穷尽 | 写通用代码时略啰嗦 |

---

## 仓库结构

```
./                       # 仓库根
├── Quelmara.toml          # 全局配置：核数/网络/内存/构建
├── quelmara.cmd           # Windows 命令入口
├── docs/                  # 全部文档（唯一文档目录）
├── examples/              # 可直接运行的示例
├── bench/                 # 基准 + 跨语言对照（11 种语言同题实现）
├── tests/                 # .qma 回归 + 负向夹具 + 对拍/回归脚本
├── std/                   # 标准库模块（.qma 源码，编译期合并）
├── bootstrap/             # 自举层：lexer / parser / driver / qlmc（Quelmara 写的）
├── tools/stage0/          # Python 引导层（当前唯一完整编译器）
└── fixtures/              # 端到端夹具
```

各模块的职责边界见 [`docs/04-compiler.md`](docs/04-compiler.md) §2；
夹具/基准数量见 [`docs/05-toolchain.md`](docs/05-toolchain.md) §5.1 —— 本页不复制这两类数字。

---

## 按用途导览

| 我想…… | 读这份 |
|---|---|
| 跑第一个程序 | [`docs/01-overview.md`](docs/01-overview.md) |
| 写代码：语法 / 类型 / 内建函数 | [`docs/02-language.md`](docs/02-language.md) |
| 用标准库：HTTP / JSON / 加密 / 容器 / 网络 | [`docs/03-stdlib.md`](docs/03-stdlib.md) |
| 改编译器：流水线 / QuIR / 优化 pass / 三后端 | [`docs/04-compiler.md`](docs/04-compiler.md) |
| 用 CLI / 改配置 / 装依赖 / 跑测试与门禁 | [`docs/05-toolchain.md`](docs/05-toolchain.md) |
| 看实测状态与跑分（**全部数字的唯一出处**） | [`docs/06-status.md`](docs/06-status.md) |
| 看还缺什么、下一步做什么 | [`docs/07-gaps.md`](docs/07-gaps.md) |
| **刚接手**：现在在哪、下一步、有哪些坑 | [`docs/08-handoff.md`](docs/08-handoff.md) |
| 看某个版本改了什么 | [`docs/versions/`](docs/versions/) |

---

## 现状速写

- **版本与能力清单**：`python tools/stage0/qlm_cli.py version`
- **缺口与路线**：语言层 / 标准库 / 工具链已逐项收口，剩余移植项与推进顺序见
  [`docs/07-gaps.md`](docs/07-gaps.md)
- **回归与跑分**：以 [`docs/06-status.md`](docs/06-status.md) 为唯一口径，本页不复制数字
- **改文档前先跑门禁**：`python tools/dev/check_docs.py`（文档漂移 / 数字单一来源）

---

## 文档约定

> 文档规则见 [`docs/00-convention.md`](docs/00-convention.md)：实测数字只出现在
> `06-status.md` 与各版本 `CHANGELOG.md`；能力断言须有文档证据；一次任务一个版本文件夹。
>
> ![Quelmara 仓库分析报告](https://raw.githubusercontent.com/MonthZifang/analyze/main/site/assets/analysis.svg)

## 许可证

本项目以 **MIT License** 发布，见 [`LICENSE`](LICENSE)。

> 选 MIT 的理由：仓库内**没有 vendored 第三方代码**（`Copyright`/`SPDX` 零命中），
> 许可可自由选择；MIT 最短、兼容性最广，**能立刻解除"法律上没人能用"的状态**。
>
> **待评估**：若后续需要专利授权与商标条款（编译器/语言项目常见诉求），
> 建议改为 **`MIT OR Apache-2.0` 双许可**（Rust 的做法）。Apache-2.0 含显式专利
> 授权与贡献者专利条款，对"鼓励企业采用"更友好；双许可保留 MIT 的易用性。
> 这需要全体贡献者同意，**不是单方面能改的事**，故本次只落 MIT 并记录决策点。
