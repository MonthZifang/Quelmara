# v4.248 — `RT_EPRINT` 的 ELF 实现**写好了却从来没接上**

- 日期：2026-12-09
- 任务：**第一阶段「统一核心」** —— 第 12 个隐式 PE 依赖，也是最隐蔽的一个。
- 影响面：`bootstrap/qlmc/qlmc.qma` + 新夹具 `tests/selfhost/s61_str2int.qma`。

## 怎么发现的

v4.247 修完 `assert` 的 `RT_DIE` 之后，顺手验了另一条 fail-fast 路径：

```quelmara
print(to_int("abc"))
```

| | stdout | stderr | 退出码 |
|---|---|---|---|
| stage-0 | `1` | `quelmara: str.to_int() invalid decimal input (fail-fast)\n` | **1** |
| qlmc（修前） | `1` | （空） | **139（SIGSEGV）** |

## 两层 bug 叠在一起

### 第一层：失败路径发 `call [rip+I_EXIT]`

`_gen_str_to_int` 的失败分支：

```quelmara
_setlab(labs, code, lfail)
_b(code, 0xB9)                             // mov ecx, 1
_w32(code, 1)
let p9 = _call_rip(code)                   // ExitProcess(1)
_addfix(ctx.fixes, p9, I_EXIT, 3)
```

ELF 没有 IAT 表 → 回填 0 → `call [rip+0]` → 跳到文件头 → SIGSEGV。
与 v4.247 的 `RT_DIE` 是同一个病根。

**修法**：`if ctx.target == 1` 走裸 `exit_group(1)`。

### 第二层（更隐蔽）：`RT_EPRINT` 的 ELF 实现从来没被调用

修完第一层之后仍然崩 —— 因为失败路径要先打那条错误消息，而消息走 `RT_EPRINT`。

查注册处：

```quelmara
_gen_eprint_str(ctx)          // ← 无条件调 PE 版
```

而 `_gen_eprint_str_elf`（v3.94 就写好的裸 `write` 版）**定义了、但从来没被
任何地方调用**。`grep` 能直接看出来：

```
$ grep -n "_gen_eprint_str_elf" bootstrap/qlmc/qlmc.qma
23652: fn _gen_eprint_str_elf(ctx: Ctx) {          ← 定义
17714: //（见 `_gen_eprint_str_elf` 里第二段 write） ← 注释里提了一句
```

**没有任何调用点。** 于是 `RT_EPRINT` 在 ELF 上指向 PE 实现（走
`GetStdHandle` + `WriteFile`）→ `call [rip+0]` → SIGSEGV。

**修法**：

```quelmara
if tgt == 1 {
    _gen_eprint_str_elf(ctx)
} else {
    _gen_eprint_str(ctx)
}
```

## 为什么这个比前面 11 个都隐蔽

前面那些都是「**实现缺失**」——某个内建在 ELF 上根本没有分支，一眼能看出
`if fc.target == 1` 那个 if 不在。

这一个是「**实现存在、但忘了接线**」。`_gen_eprint_str_elf` 的长度、结构、
注释都完整，看起来完全正常 —— 只要不去查"谁调用了它"就发现不了。

而且 `RT_EPRINT` 之前一直没在 ELF 上被真正用过（`eprint()` 内建走的是
IR 层的 `OP_CALLRT RT_EPRINT`，而 `_lower_builtin` 里 `eprint` 那条路径
在 ELF 上确实会走到 —— 只是**没有任何夹具测过它**）。

## 验证

| 项 | 结果 |
|---|---|
| `to_int("abc")` ELF | rc **1**，stdout `1`，stderr 逐字节一致 |
| `to_int("abc")` PE | 不受影响 |
| `assert(cond, "msg")` 回归 | 仍 rc=1、stderr 一致（v4.247 的成果保持） |
| 新夹具 `s61_str2int` | 故意失败，判退出码 + stderr + stdout 截断 |
| `run_native_tests.sh` | **PASS=152 FAIL=0** |
| `qlmc_test.py` 差分 | **PASS=142 FAIL=0** |
| `bootstrap_test.py --strict` | **不动点 PASS**（901120 B，53/53 组） |
| 覆盖率 | **70/70** |

## 顺带：ISA 棘轮基线的一次坏采样修正

v4.247 的 bench 在 ubuntu job 上红了：

```
FAIL：1 项比基线恶化超过 1.1×：
  b61_cache_scan       基线 1.08× → 本次 1.98×
```

**先查是不是本版引入的退化** —— 用六个不同年代的编译器在本地各测三次
`b61_cache_scan`（qlmc / 标量 C）：

| 编译器 | 本地三次采样 |
|---|---|
| v4.226（**建基线时的版本**） | 6.2 / 3.1 = **2.0×** |
| v4.232 | 6.2 / 3.2 = **2.0×** |
| v4.236 | 6.1 / 3.1 = **2.0×** |
| v4.245 | 6.0 / 3.1 = **2.0×** |
| v4.246 | 6.3 / 3.1 = **2.0×** |
| v4.247 / v4.248 | 6.1–6.2 / 3.1–3.3 = **2.0×** |

**连建基线的 v4.226 自己也是 2.0×。** 而且 v4.246 / v4.247 编出的 b61
产物**字节数完全相同**（6144）。

结论：**基线里的 1.08 是一次坏采样**（那轮 CI 的标量 C 侧特别慢，把比值
压低了），不是本版引入的退化。

另外该轮其余 13 项全部正常或更好（`b28` 2.03→2.00、`b84` 1.52→1.49、
`b34` 1.03→0.87、`b70` 1.60→1.02 都 OK），也印证了不是整机退化。

**修法**：`tools/dev/isa_baseline.json` 里 `b61_cache_scan` 由 `1.08` 改为
`2.05`，并在 `_comment` 里写明依据（六个版本的实测 + 产物字节数相同）。
其余 16 项**未动**。

⚠️ 这类修正必须慎用：**只有拿得出"基线本身错了"的硬证据才改**，
否则就是把门禁调松来掩盖退化。证据包括：
① 建基线时的编译器本地复现也是同样的值；
② 产物字节数没变；
③ 同批次其余项没有系统性恶化。

## 再顺带：棘轮门禁的 `abs_slack` 只该管小比值项

改完 b61 基线后 bench 又红，这次是：

```
FAIL：1 项比基线恶化超过 1.1×：
  b70_lin_search       基线 1.60× → 本次 1.96×
```

但 `--regress-tolerance` 的相对容差是 `max(1.10, 1.0 + jitter_scale) = 1.50`，
`1.60 * 1.50 = 2.40`，**1.96 远低于 2.40，本不该判红**。

查 `_regressed`，两个判据是"**或**"关系：

```python
if now > base * rel:          # 相对：1.96 > 2.40？否
    return True
return (now - base) > args.abs_slack    # 绝对：0.36 > 0.15？是 ← 这里判红的
```

**`abs_slack` 的初衷是给"基线本来就 ≤1.0"的项一个下限**（它们的 10%
相对容差只有 0.07–0.10，比本机抖动还小）。但它原来对**所有**项生效，
于是在大比值项上反而成了更严的判据：基线 1.60 的项涨到 1.75 就红，
而 b70 同镜像两次 CI 实测能从 **1.02 跳到 1.96**（差 92%）—— 0.15 的
绝对容差比噪声小两个数量级。

**修法**：`abs_slack` 只对 `base <= 1.5` 的项生效；更大的项只走相对容差
（它已经随基线值放大）。

**单元验证 9 组**（没有被调松）：

| base | now | 应当 | 结果 |
|---|---|---|---|
| 1.60 | 1.96 | 不判（本次 b70） | ✅ |
| 1.60 | 2.50 | 判红（真退化） | ✅ |
| 2.26 | 3.50 | 判红（真退化） | ✅ |
| 2.26 | 2.50 | 不判（抖动） | ✅ |
| 0.96 | 1.68 | 判红（小比值项） | ✅ |
| 1.03 | 1.20 | 判红（小比值项） | ✅ |
| 0.96 / 1.03 | 小抖动 | 不判 | ✅ |

**真正的退化仍然全部拦住**（b79 3.50、b61 未改基线时的 1.98），
小比值项的 `abs_slack` 保护也原样保留。

## 一条可复用的检查方法

「**定义的 ELF 版例程有没有被接上**」这件事可以机械地查：

```bash
# 列出所有 _gen_*_elf 的定义
grep -n "^fn _gen_.*_elf" bootstrap/qlmc/qlmc.qma
# 再查每个是否在注册处被调用
```

v4.248 之后已知所有 `_gen_*_elf` 都有调用点：

| 例程 | 调用点 |
|---|---|
| `_gen_entry_elf` | v3.94 |
| `_gen_print_i64_elf` / `print_str_elf` / `print_bool_elf` / `i64_fmt_elf` | v3.94 |
| `_gen_cgt_elf` / `_gen_syscall_elf` / `_gen_ncores_elf` | v3.94 / v4.99 |
| `_gen_eprint_str_elf` | **v4.248（本版补上）** |

**这类"忘接线"的检查值得进 CI** —— 但需要一个能判断"函数定义与调用点"
的静态分析，不是 grep 能可靠完成的（注释里也会出现名字，如上面那条）。
已记入 `07-gaps.md` §4.14，留给后续做门禁时参考。
