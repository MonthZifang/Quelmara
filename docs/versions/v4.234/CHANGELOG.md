# v4.234 — 统一核心（第三步）：qlmc 补齐 `target_os()`

- 日期：2026-12-08
- 任务：**第一阶段「统一核心」** 继续 —— 补齐 `target_os()`。
- 影响面：**只有 `bootstrap/qlmc/qlmc.qma`**。

## 结果

| 目标 | stage-0 | qlmc（v4.234） | 期望 |
|---|---:|---:|---:|
| ELF | 111 | **111** | 1 = Linux |
| PE | 222 | **222** | 2 = Windows |

两侧语义一致。`target_arch()` 也已核对（恒 1 = x86-64，qlmc 只产 x86-64）。

## 为什么必须有它

同一份源码要调不同 OS 的系统调用（或不同的库实现），而 Quelmara
**没有条件编译**。`target_os()` 返回**编译期常量**，于是
`if target_os() == 1 { ... }` 的比较会在编译期折叠 —— 运行期根本不走错分支。

它**救不了**"这段代码在这个目标上根本编不过"：`@ffi` 在 ELF 上是声明期
硬失败、`syscall` 在 PE 上是声明期硬失败，那种情况仍然要拆文件
（见 `docs/02-language.md` §7.6）。

## 实现细节

`target_os` 读 `fc.target`（0 = PE / 1 = ELF / 2 = Mach-O）：

```quelmara
let mut osv = 2                     // 默认按 Windows
if fc.target == 1 { osv = 1 }       // Linux
_ir_emit(fc, OP_CONST, d, 0, 0, osv)
```

**必须抽成独立函数 `_bi_target_os`**：加进 `_lower_builtin` 会让它多两个
局部变量（`d` / `osv`），而那个函数的帧贴着 `SLOT_TEMP`(416) 上限 ——
实测「需要 417 个槽」，编不过自己。这与 v3.90 / v4.232 / v4.233 是
**同一个坑**，第五次遇到了。

## 验证

| 项 | 结果 |
|---|---|
| ELF 目标 `pick()` | 111（Linux 分支） |
| PE 目标 `pick()` | 222（Windows 分支） |
| `target_arch()` | 1（x86-64，与 stage-0 一致） |
| `tests/bootstrap_test.py --strict` | **不动点 PASS**（868864 B，44/44 组，2 组跳过） |
| `tests/qlmc_test.py` | **PASS=142 FAIL=0** |
| 三套文档门禁 | 全 PASS |

## 边界

- Mach-O 目标（`--target macho`）返回 2（按 Windows）。qlmc 只产
  PE / ELF，Mach-O 路径未在 qlmc 上启用；stage-0 也不支持。
- `target_os()` 不能用在 `const` 右值里（parser 不知道 target）。
  它只帮"选对常量"，`@ffi` / `syscall` 的声明期硬失败仍需拆文件。