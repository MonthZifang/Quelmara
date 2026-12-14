# P0（A64）：qlmc 自举产物"非确定性"的根因与修复

> **一句话**：不是未初始化内存，也不是"对源码字节/布局敏感"。根因是
> **A64 fix-kind 被二次编码** —— `_a64_adrp_add_seq` 内部已经做了一次
> `_a64_fixkind(2, tk)`，块 3 的 crash patch 在 12 个调用点又套了一层。
> 入口那一处把 `kind` 变成 **48**，`resolve_seq` 用 `(48-6)%8 = 2` 把它
> 解成 **FK_STR**，拿 bss 偏移 **1080** 去查字符串表（len=15）→
> `quelmara: vec index out of bounds (fail-fast)`。产物是确定性的；
> "注释/探针改变结果"不可复现（见 §2.3）。

- 工作树：`/root/Quelmara/wt-p0a`（分支 `p0a`，基线 `acb0516`）
- 复现源：`/tmp/a64p0/qlmc_with_block3_runtime.qma`（= `base.qma` + 3 个
  `_a64_gen_*` 调用 + `_start` 的 kind "修正"），md5 `f89e5e8c…`
- 冷编出的崩编译器：md5 `5a035ab6c53ec0797c79b474a3649923`（与 handoff §7 的
  `repro.exe` 同 md5）
- 最终修复产物：`/tmp/p0a/final2.exe`，md5 `d7991398f34e10d6a87f8bcfdf60a942`

---

## 1. 根因（静态链路，逐行可查）

1. `_a64_fixkind(form, tk) = FK_A64_BASE(6) + form*8 + tk`（`:21299`）。
2. `_a64_adrp_add_seq(ctx: Ctx, rd, id, tk)` 的第 4 参是**裸 `FK_*`**，
   函数体最后一行为 `_addfix(ctx.fixes, at, id, _a64_fixkind(2, tk))`
   （`:21577`）—— 即 **`_a64_fixkind` 只包一次**。
3. crash patch 把 `_start` 的调用改成
   `_a64_adrp_add_seq(ctx, 16, ARGC_BSS_OFF, _a64_fixkind(2, FK_BSS))`。
   于是一次编码套两次：`6 + 2*8 + (6 + 2*8 + 4) = 48`。
4. 块 3 的 12 个运行库发射点（memcpy/alloc/ncores/pbool/eprint/die）同样
   传了 `_a64_fixkind(2, FK_BSS/FK_STR)` → kind = **48 / 46**。
5. `resolve_seq`（`:36114`）对 `kind >= 6` 的 fix 做
   `tk = (kind - 6) % 8`：
   - `48 → 42 % 8 = 2 = FK_STR`（form = 42/8 = **5**，非法）；
   - `46 → 40 % 8 = 0 = FK_FN`。
   然后 `_target_of(ctx, id, tk, …)` 用错误的 tk 解释 id。
6. 入口 fix 是 `fixes[0]`（pos=0，id=`ARGC_BSS_OFF`=1080）。`FK_STR` 分支走
   `ctx.strpos.get(1080)`，而 `strpos` 只有 15 项 → 越界 → 编译器自己
   fail-fast（`_vec_check` 的 RT_EPRINT + exit(1)，rc=1）。

**为什么以前的对照会"像"布局敏感**：B/D 变体没有二次编码，所以正常；
C/E/H 保留了入口那一行（或 3 个调用点），所以必崩。见 §2.3/§2.2。

---

## 2. 证据（真实命令 + 原始输出）

### 2.1 崩溃瞬间的动态定位（无 gdb/valgrind，用 ptrace）

`/tmp/p0a/trace3.py`：`PTRACE_TRACEME` + `PTRACE_SYSCALL`，在
`write(2, "quelmara: vec index out of bounds…")` 的 syscall 停住，读寄存器、
`/proc/<pid>/mem` 与 `ctx`（`_target_of` 的 by-value 副本，位于 `rbp-0xa0`）。

```
$ cd /root/Quelmara/wt-p0a
$ python3 /tmp/p0a/trace3.py /tmp/p0a/crash.exe build /tmp/a64b/t15.qma --target arm64 -o /tmp/p0a/x.a64
quelmara: vec index out of bounds (fail-fast)
r12 id= 1080
fixes len 119
fix[0] pos=0 id=1080 kind=48
fix[1] pos=24 id=18446744073709551615 kind=6
fix[2] pos=56 id=18446744073709551613 kind=24
fix[4] pos=252 id=8 kind=48
…
strpos handle …: ptr=… len=15 cap=15
```

- r12 就是 `_target_of` 的 `id` 实参；`fix[0]` 的 `id` = 1080 = `ARGC_BSS_OFF`
  （`BSS_SIZE` 里 `32 + 128*8 = 1056`，+24 = 1080），`kind` = **48**。
- `strpos.len = 15`，索引 1080 必然越界。
- `fix[4]…` 的 `kind=48` 来自新挂的 3 个运行库发射点（同一个二次编码）。

### 2.2 变体二分（每行只改一处，全部用 `--target elf` 的本机编译器）

| 变体 | 源码 | 冷编 md5 | 编 t15（arm64） |
|---|---|---|---|
| 基线 | `/tmp/a64p0/base.qma` | `aa6c6ce2…` | ✅ rc=0，产物与 `/tmp/a64b/t15.a64` 逐字节相同 |
| **S1** | 基线 + **只改 `_start` 那一行**（`FK_BSS` → `_a64_fixkind(2, FK_BSS)`） | `5e758221…` | ❌ **rc=1，同一个 vec OOB** |
| **S2** | 基线 + **只挂 3 个调用**（`_start` 保持裸 `FK_BSS`） | `0db8b62c…` | ❌ rc=2 `qlmc: A64 编码器: 未知的 A64 fix 形式 5` |
| S4 | crash 源 + **只加一行注释** | `5a035ab6…`（**与 crash.exe 逐字节相同**） | ❌ rc=1，同一个 vec OOB |
| **S5** | crash 源 − 入口改动 + **12 个调用点改回裸 `FK_*`** | `d94b17cc…` | ✅ rc=0（5862 B），qemu 打出 `1` |

- **S1 单独就足以复现崩溃**：入口那一行是"充分条件"。
- **S2 证明 12 个发射点也各自二次编码**：form=5 在 `_a64_apply_fix` 里报
  "未知的 A64 fix 形式 5"。
- **S5 证明 crash 源里唯一的缺陷就是二次编码**：只把 kind 改对，不再崩。

### 2.3 反驳"未初始化内存 / 对源码字节敏感"

```
$ md5sum /tmp/p0a/crash.exe /tmp/p0a/s4_crash_comment.exe
5a035ab6c53ec0797c79b474a3649923  crash.exe
5a035ab6c53ec0797c79b474a3649923  s4_crash_comment.exe      # 注释被词法层丢掉，产物逐字节相同
```

即：**加注释后冷编产物与原来逐字节相同，崩溃也逐字节相同**。qlmc 的产物是
确定性的；同一份源码两次冷编相同、同一份产物行为恒定。handoff §4.2 的
"F（+6 行 eprint 探针）稳定过 / H（只改注释）有时崩有时过"无法复现为本缺陷
的性质 —— 最可能是变体在手工编辑时把入口/调用点也改了（或测的是另一份
源码）。这一点以本节的 md5 与 §2.2 的 S1/S5 为准。

### 2.4 静态对照（正确写法 vs patch 写法）

```
// 正确（HEAD/acb0516 与基线）：第 4 参为裸 FK_*
_a64_adrp_add_seq(ctx, 16, ARGC_BSS_OFF, FK_BSS)                  → kind = 26 = form2/FK_BSS
// crash patch（错）：再包一层
_a64_adrp_add_seq(ctx, 16, ARGC_BSS_OFF, _a64_fixkind(2, FK_BSS))  → kind = 48（form5，tk 解成 FK_STR）
```

`_a64_adrp_add_seq` 的 12 个块 3 调用点有同样问题（`_a64_gen_alloc_a64`
6 处、`_a64_gen_pbool_a64` 2 处、`_a64_gen_eprint_a64`/`_a64_gen_die_a64`
各 1 处等）。

---

## 3. 修法（提交 `ec999a4`；诊断文案与本报告见同批第二个提交）

1. **12 个调用点改回裸 `FK_*`**，并给 `_a64_adrp_add_ph` /
   `_a64_adrp_add_seq` 加入口断言：`tk >= FK_A64_BASE` → 编译期
   `_a64_fail` 点名（把"二次编码"从运行时 OOB 变成编译期诊断，防回归）。
2. **3 个运行库例程按需发射**（`RT_MEMCPY/RT_ALLOC/RT_NCORES`，另加
   `RT_EPRINT`——vec 下标的 fail-fast 冷路径要它）：
   - 为什么**不能**在 `_a64_gen_runtime` 里无条件挂：
     ① 运行库在用户函数之前发射，多 3 个例程会让 t15/fib 的 A64 产物
     整体平移（"现有产物逐字节不变"红线）；
     ② `_gen_memcpy`/`_gen_alloc` 这两个 **x86 共享例程在 A64 上也跑**
     （死字节），它们会把 `rt_pos[RT_MEMCPY/RT_ALLOC]` **覆盖**成 x86
     位置 —— 早发等于白做。实测 t_mem 的 `bl __alloc` 落进 x86 指令流，
     qemu 报 SIGILL（`si_addr` 是 alloc 中段）。
   - 实现：`_a64_rt_used(arb, nfunc, rt)` 扫每个函数在 arena 里的 fix 表
     （与 `resolve_fn` 同口径；**不扫 `ctx.fixes`**，否则 `_gen_str_cat`
     等 x86 顺序例程的 RT_ALLOC/MEMCPY 引用会让每个程序都白塞 3 个例程，
     t15 产物 +288 B）。在**用户函数拼接之后**发射，`rt_pos` 最后写入者
     就是 A64 例程。
3. **`__alloc` 的 3 个真 bug**（块 3 运行库，t_mem 验收时才暴露）：
   - `LDAXR/STLXR` 要求自然对齐，而 A64 的 ELF bss 紧跟 rdata（`filesz`
     常非 8 对齐）；只在**真的发射 `__alloc`** 时把 bss 起点对齐到 8，并
     把 pad 计入 `memsz`（`build_elf(..., bss_sz + real_bss - rdata_rva - len(rdata), ...)`；
     x86/无 pad 时表达式恒等，产物逐字节不变）。
   - 自旋用 `_a64_bcond_to` 收口 `_a64_cbnz` —— 它把整字换成 `b.cond`
     （看 NZCV 标志），`ldaxr x2` 之后等于看调用方残留标志 → **死循环**。
     新增 `_a64_cbnz_to`（只换 imm19，保留 0xB5 opcode）。
   - 释锁后 `mov x0, x2` 时 x2 已被清零 → 永远返回 0；init 路径 `.have`
     用的 x2 是 `&bss.cursor`（地址）不是值 → 新游标算成"地址+n"。
4. **中转寄存器从 x9/x10/x11 改为 x13/x14/x15**（`LOADX/STOREX/LOAD8X/
   STORE8X/STOR8D/ADDRX/ADDRXN/COPY/MEMCPYN/ZERO`）：x9-x12 是 `vloc`
   的临时池，基址可能正住在 x9，先写 x9 会把基址踩掉 —— `v.get(0)` 实测
   读到 NULL（si_addr=NULL）。x13-x15 是"不进 vloc"的发射器 scratch。
5. `_a64_unsupported_rt` 的文案更新为当前真实已生成清单（PINT/PSTR/
   MEMCPY/ALLOC/NCORES/EPRINT）。

---

## 4. 验收（全部用冷编 `final2.exe`，md5 `d7991398…`）

| 判据 | 命令 | 结果 |
|---|---|---|
| "崩源"等价修正版不再崩 + t15 逐字节¹ | 连跑 10 次 `build /tmp/a64b/t15.qma --target arm64` | 10 份产物 md5 全为 `c463800a…`，且 `cmp` `/tmp/a64b/t15.a64` **相同** |
| t15 执行 | `qemu-aarch64 t15.a64` | stdout `1`，rc=0 |
| fib | `build examples/fib.qma --target arm64` | 产物与基线编译器**逐字节相同**；qemu stdout `75025` |
| t_mem | `build /tmp/a64b/t_mem.qma × {arm64, elf}` | 两侧 stdout 均 `65\n66\n`，`cmp` 相同；qemu rc=0 |
| vec 小程序 | `vec[int].new(4)` + `push` + `get`/下标/`len` | qemu stdout `2\n10\n20\n`，与 `--target elf` **逐字节相同** |
| 加餐：`s6_vec` | `tests/selfhost/s6_vec.qma` × {arm64, elf} | 两侧输出 `3 10 20 60 2 cde 2 0` **逐字节相同** |
| x86 A/B 零差异 | `/tmp/a64b/ab.sh final2.exe` | `{'same':28,'different':0,…}` |
| 冷编 + 不动点 | `final2 → self1 → self2` | `self1 == self2 == final2`（md5 `d7991398…`） |
| 扰动门禁（P0 指纹） | qlmc 源尾加一行注释 → `sub_c` 冷编 | 新编译器 md5 仍 `d7991398…`；t15/t_mem 产物 `cmp` 相同 |
| hello（对照，未通过） | `build examples/hello.qma --target arm64` | rc=2：`尚未实现运行库例程 RT_13`（I64FMT，属块 4） |

¹ "崩源等价修正版" = **wt-p0a 源码谱系**（`ec999a4`）+ 按块 3 意图接入
MEMCPY/ALLOC/NCORES（按需发射）。**不是** `/tmp/a64p0/qlmc_with_block3_runtime.qma`
那份文件本身 —— 它带着 12 处二次编码，见 §5.1。

关键复现命令（自查用）：

```bash
cd /root/Quelmara/wt-p0a
/tmp/sub_c.exe build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/p0a/final2.exe
chmod +x /tmp/p0a/final2.exe
for i in $(seq 1 10); do /tmp/p0a/final2.exe build /tmp/a64b/t15.qma --target arm64 -o /tmp/p0a/t15_$i.a64; done
cmp /tmp/p0a/t15_1.a64 /tmp/a64b/t15.a64 && echo 相同
```

---

## 5. 未做到 / 剩余风险（如实）

1. **`/tmp/a64p0/qlmc_with_block3_runtime.qma` 本身仍会崩**（如实）：它是"含二次
   编码的源"，用**任何**编译器编出来都带着错的 kind —— 实测用它 + 本次修好的
   `final2.exe` 冷编得到的编译器，编 t15 仍然 `vec index out of bounds`。这不是
   编译器二进制层面的补丁能修的：错误在**那份源**的 12 个调用点里。本任务的
   "修好"指 wt-p0a 的源码谱系（`ec999a4`）：按块 3 意图接上 3 个例程后
   t15/fib 产物逐字节不变、t_mem/vec/s6_vec 通过。若要让旧源也通过，最小改动
   是 S5 那 13 处（只改 kind，不动逻辑）。
   本次新增的入口断言只能保护**本谱系**不再被二次编码：将来有人在本树源码里
   再套一层 `_a64_fixkind`，新产物编 A64 夹具时会**编译期点名**
   `ADRP+ADD: tk 必须是裸 FK_*`（rc=2），而不是产出一个"平时正常、编 A64 才
   vec OOB"的编译器。
2. **块 3 运行库只接了 4 个**（MEMCPY/ALLOC/NCORES/EPRINT）。源码里还有
   memmove/zero/str_cat/str_eq/strcmp/memcmp/pbool/die 的 A64 发射器，
   但**未接线**；用到它们的程序会在编译期点名 `RT_*`（不是静默错码）。
3. `hello.qma` 卡 `RT_13`（I64FMT，整数→十进制），属块 4；`print(bool)`
   在 `_emit_ir_a64_print` 里仍显式拒绝（`RT_PBOOL` 发射器存在但不可达）。
4. `__alloc` 的自旋/对齐按单线程 A64 目标验证（A64 的 spawn/join 属块 8）；
   多线程下的原子语义未验证。
5. bss 的 8 字节对齐只在"发射了 `__alloc`"时生效（为了不动 t15/fib 产物）；
   将来若有别的 A64 例程要求对齐 bss，需并到同一口径。
6. 未跑全量 `tests/qlmc_test.py` / CI（按任务只跑点名门禁）：x86 侧用
   `/tmp/a64b/ab.sh` 的 28 组逐字节对照兜底。
