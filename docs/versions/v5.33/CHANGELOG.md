# v5.33 — 🎯 **A64 序言/尾声落地：qlmc 第一次发出真正的 aarch64 代码**

- 日期：2026-12-14

## 一、`_emit_fn_a64` 不再是 stub

**从「rc=2 + 诊断」变成「发真正的 AAPCS64 序言/尾声」**（IR→A64 未做，函数体为空）。

### 16 条指令 / 64 B，保存区 96 B（12 regs），天然 16 B 对齐

**序言 8 条**：
```
sub  sp, sp, #96          0xd10183ff
stp  x29, x30, [sp, #0]   0xa9007bfd
mov  x29, sp              0x910003fd   ← 必须编成 add x29, sp, #0
stp  x19, x20, [sp, #16]  0xa90153f3
stp  x21, x22, [sp, #32]  0xa9025bf5
stp  x23, x24, [sp, #48]  0xa90363f7
stp  x25, x26, [sp, #64]  0xa9046bf9
stp  x27, x28, [sp, #80]  0xa90573fb
```

**尾声 8 条**（成对反序）：`ldp` × 6 → `add sp, sp, #96` → `ret 0xd65f03c0`

保存 **x19–x28 + x29/x30 全集** —— A64 还没有分配器（`_alloc` 填的是 x86 池），
不能按 `vloc` 收紧；**下一步接 `_emit_ir_a64` 时再收**。

## 二、🔴 一个隐蔽的编码陷阱（值得记）

> **`mov x29, sp` 必须编成 `add x29, sp, #0`。**
>
> 如果用 `_a64_mov(29, 31)`（寄存器形式），它是 `ORR → mov x29, xzr`，
> **fp 会变成 0**。

**这类"别名指令的语义和预期不同"的问题，只有 objdump 反汇编能发现** ——
4 字节字节码看起来完全合法。

## 三、objdump 反汇编验证（`aarch64-linux-gnu-objdump`）

```
400078: d10183ff 	sub	sp, sp, #0x60
40007c: a9007bfd 	stp	x29, x30, [sp]
400080: 910003fd 	mov	x29, sp
400084: a90153f3 	stp	x19, x20, [sp, #16]
...
4000b0: 910183ff 	add	sp, sp, #0x60
4000b4: d65f03c0 	ret
```

**容器**：`qlmc a64-fn-selftest --elf` 产出 184 B，
`readelf` 认 `Type: DYN` / `Machine: AArch64`，`e_entry=0x400078`，
单 LOAD `p_align=0x4000`，**代码从 0x78 起与裸字节逐字节相同**。

产物**不可执行**（无入口/运行库，函数体空）—— 这是 A64-1 后半的正常中间状态。

## 四、x86 产物 0 差异

`product_ab.py --targets pe,elf`：

| | 相同 | 两侧同拒 | 差异 |
|---|---:|---:|---:|
| PE | 109 | 6 | **0** |
| ELF | 106 | 9 | **0** |

`qlmc_test` 旧/新都是 **425/0**。

## 五、帧不变

`_emit_ir` **298**、`_lower_builtin` **65**、`lex` 58、`parse` 335 **全不变**；
`_emit_fn_a64` 272 B、`main` 2080 B 不变。`check_frame_slots.py` PASS。

## 六、验收

| 判据 | 结果 |
|---|---|
| `a64_arch_test` | **7/7** —— `--target arm64` 仍 rc=2 + 无产物 |
| `a64_elf_container_test` | **7/7** |
| **`a64_fn_prologue_test`（新）** | **5/5**（64 B/16 条逐字、逐字段+保存集+对齐、objdump、GNU as 逐字节、`--elf` 容器） |
| `a64_enc_diff` | **180/180** |
| `bootstrap --strict` | **[2] 109/109** + `[3]` 不动点 + `[3.5]` auto==j1 全 PASS |
| 文本门禁 | 全 PASS |

**冷编 418.7 s**，PE `9,312,768 B`，sha256 `057301f8…`；**bootstrap 的 stage1 与之逐字节相同**。
不动点 stage2==stage3：`314c0f96…`。

## 七、CI 缺口（它主动报告，没有擅自加）

> **新测试依赖 `aarch64-linux-gnu-objdump`；CI 没装 aarch64 binutils，
> 所以我没往 `ci.yml` 加这一步 —— 需要的话先给 CI 装 `binutils-aarch64-linux-gnu`。**

**缺了会显式报环境错误**（有 `--no-objdump` 降级），不会静默跳过。

> **这是对的做法**：发现 CI 缺依赖时**报告并询问**，而不是
> ① 静默跳过 ② 擅自给 CI 加一个可能装不上的依赖。

## 八、A64 进度

| 阶段 | 状态 |
|---|---|
| A64-0 地基（arch 轴） | ✅ v5.22 |
| A64-1 编码器（97 函数，180/180 三方对拍） | ✅ v5.25 |
| A64 ELF 容器（ET_DYN + 0x4000） | ✅ v5.30 |
| **A64 序言/尾声** | ✅ **v5.33** |
| **A64 `_emit_ir_a64`（IR→A64）** | 🔜 **真正的下一步** |
| A64 最小 runtime（entry/print/exit） | 🔜 |
| A64-2/3/4 | 后续 |

**现在 qlmc 能产出"有正确 aarch64 栈帧的空函数"了** —— 剩下的就是往里面填 IR 的翻译。
