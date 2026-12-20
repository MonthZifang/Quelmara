# CALLARG-VERIFY —— MEMVEC4 §4.4「同一函数多次调用里中间那次条件判据被用反」独立复核

- 任务：对 `/root/Quelmara/wt-memvec4/docs/reports/MEMVEC4-REPORT.md` §4.4 报告的
  「静默错值（三端一致、可稳定复现）」做**独立复核**，成立则修，不成立则如实记录。
- 工作树：`/root/Quelmara/wt-verify1`，分支 `verify1`，起点 master `b9f9594d`（v5.68.0）。
- 编译器：`build/qlmc.exe`，md5 `b42a01e5eda9c2c56114adade209214c`
  —— 与 `wt-memvec4/build/qlmc.exe`、主树 `Quelmara/build/qlmc.exe` **三者 md5 相同**，
  即报告作者用的就是这颗编译器，不存在「编译器版本不同」的环境差异。
- 夹具：`wt-memvec4/docs/reports/memvec4-callarg-ldisp.qma.txt`（原样拷成 `.qma`）。

## 结论

**该报告不成立（不可复现）。** 在被报告为「实测错值」的那颗编译器、那三端、
那 12 种开关组合上，夹具 stdout **全部正确**：

```
c1 9 0 FAIL
c2 9 0 FAIL
c3 3 3 ok
```

即 `c2` 印的是 `FAIL`（`got=9`、`want=0`，9 ≠ 0，**判定正确**），
报告宣称的 `c2 9 0 ok` 在任何条件下都没有出现过。

**未做任何修复**：没有可修的缺陷。本提交只交付本报告 + `docs/README.md` 一行索引。

## 一、报告自身的证据链是自相矛盾的

这一点比"跑一遍不复现"更关键：报告**自己的**证据就已经否定了它的结论。

§4.4「三端实测」表的原文（同一行内）：

```
| x86 ELF | `c1 9 0 FAIL / c2 9 0 FAIL / c3 3 3 ok` | `c2` 判定行印 `ok`（**错**） |
```

可是 `c2 9 0 FAIL` 里 `c2` 的判定行是 **`FAIL`**，不是 `ok`。
该栏 stdout 与它右栏的「结论」互相矛盾；而产生「`ok`」这个字样的，全仓库只有
夹具文件头第 23 行的注释 `// 期望 FAIL —— 实测 **ok**`（把**期望值**和"实测"
并列写在同一行，数值 9 / 0 还是对的），见下面 §三.1 的沿革。

报告的「IR / 机器码证据」段同样自证不成立：

- 「`main` 的 IR：三次 `CALL ck` 的 `ARG` 序列都正确」（复核证实，见 §二.6）；
- 「`ck` 的 IR 与机器码都正确」（复核证实，见 §二.6）；
- 然后却得出「缺陷在调用方/调用的中间层」——**两侧都被自己判为正确，
  stdout 又有两行是对的**，那么"比较结果被用反"在数据上无处可发生。

## 二、逐条复核（每条都是命令输出的结论，不是推测）

统一的环境：`WINEDEBUG=-all`；ELF / PE 用 `wine build/qlmc.exe build <src> --target elf|pe`，
stage-0 用 `python3 tools/stage0/qlm_cli.py build <src> --target native`；
arm64 用 `wine build/qlmc.exe build <src> --target arm64` + `qemu-aarch64`。
下面所有 stdout 均为**把换行替换成空格后的原样输出**。

### 1. 原样编译（ELF / PE / stage-0）

命令：

```bash
cp wt-memvec4/docs/reports/memvec4-callarg-ldisp.qma.txt /tmp/v1/orig.qma
wine build/qlmc.exe build /tmp/v1/orig.qma --target elf -o /tmp/v1/mx/A.elf && /tmp/v1/mx/A.elf
wine build/qlmc.exe build /tmp/v1/orig.qma --target pe  -o /tmp/v1/mx/A.exe && wine /tmp/v1/mx/A.exe
python3 tools/stage0/qlm_cli.py build /tmp/v1/orig.qma --target native -o /tmp/v1/mx/A.s0 && /tmp/v1/mx/A.s0
```

| 端 | stdout |
|---|---|
| ELF | `c1 9 0 FAIL c2 9 0 FAIL c3 3 3 ok` |
| PE（wine） | `c1 9 0 FAIL c2 9 0 FAIL c3 3 3 ok` |
| stage-0（`--target native`） | `c1 9 0 FAIL c2 9 0 FAIL c3 3 3 ok` |
| arm64 + `qemu-aarch64` | `c1 9 0 FAIL c2 9 0 FAIL c3 3 3 ok` |

另外用 stage-0 编 `--target win` 的 PE 也跑了一遍：同上。
**三端（外加 arm64）全部正确。**

### 2. 去掉 `module callarg_ldisp` 行与开头注释块

命令：`sed -n '63,80p' orig.qma > body_only.qma`（只留 `fn ck` / `fn main`），再按 §二.1 三端编译。

| 端 | stdout |
|---|---|
| ELF | `c1 9 0 FAIL c2 9 0 FAIL c3 3 3 ok` |
| PE | `c1 9 0 FAIL c2 9 0 FAIL c3 3 3 ok` |
| stage-0 | `c1 9 0 FAIL c2 9 0 FAIL c3 3 3 ok` |

`module X` 在 Quelmara 里**不改代码生成、不改链接**：它的两组消费点都在 parser 之前
——`_prescan` 里 `K_MODULE` 分支是「吞掉本行剩余记号的 `continue`」
（`bootstrap/qlmc/qlmc.qma:5922`、`:6291`），第三处 `:52625` 只用于
在 `module util "1.2.3"` 里取**版本串**（供 `import` 的版本校验）。
`docs/05-toolchain.md` 也把 `module` 记作「跳过/忽略」。所以它既不是差异点，
也解释不了任何现象（去掉之后结果逐字节相同，已实证）。

### 3. 形态变体（打乱名字/实参顺序、2 参/4 参、删 print 只留 if、y 的初值/位置）

11 个变体 × 三端，判据都是**按源码语义写死的期望值**：

| 变体 | 形状要点 | ELF | PE | stage-0 | 与语义期望比 |
|---|---|---|---|---|---|
| V1 | 原件 | `c1 9 0 FAIL c2 9 0 FAIL c3 3 3 ok` | 同 | 同 | ✔ |
| V2 | `got`/`want` 实参顺序对调（`ck("c1",0,9)`） | `c1 0 9 FAIL c2 0 9 FAIL c3 3 3 ok` | 同 | 同 | ✔ |
| V3 | 调用顺序倒置（c3、c2、c1） | `c3 3 3 ok c2 9 0 FAIL c1 9 0 FAIL` | 同 | 同 | ✔ |
| V4 | 删掉三个 `print`，只留 `if got == want` | `c1 FAIL c2 FAIL c3 ok` | 同 | 同 | ✔ |
| V5 | 去掉 `name` 形参（2 参） | `9 0 FAIL 9 0 FAIL 3 3 ok` | 同 | 同 | ✔ |
| V6 | 2 参（`name`+`got`），判据 `got == 0` | `c1 9 FAIL c2 0 ok c3 0 ok` | 同 | 同 | ✔ |
| V7 | 4 参（`name,a,b,c`），判据 `a == b + c` | `c1 9 4 0 FAIL c2 9 4 0 FAIL c3 3 2 1 ok` | 同 | 同 | ✔ |
| V8 | `let y = 7`（中间那次确实相等） | `c1 9 0 FAIL c2 9 7 FAIL c3 3 3 ok` | 同 | 同 | ✔（9≠7 正确 FAIL） |
| V9 | `y` 定义在三次调用之后 | `c1 9 0 FAIL c3 3 3 ok c2 9 0 FAIL` | 同 | 同 | ✔ |
| V10 | 只保留中间那一次调用 | `c2 9 0 FAIL` | 同 | 同 | ✔ |
| V11 | 2 参 + 只留 `if` + 无 `print(got/want)` | `FAIL FAIL ok` | 同 | 同 | ✔ |

**`ck` 的名字、实参顺序、形参个数（2/3/4）、`print` 的有无、`y` 的初值与定义位置，
全都改过；三端恒正确、恒与语义期望一致。** 没有一种排列出现过「判定被用反」。

### 4. 开关矩阵（逐个 `--no-*`）

命令：`wine build/qlmc.exe build orig.qma --target elf <一个开关> -o ...` 后直接运行。

| 开关 | stdout |
|---|---|
| 默认 | `c1 9 0 FAIL c2 9 0 FAIL c3 3 3 ok` |
| `--no-inline` | 同 |
| `--no-rec-inline` | 同 |
| `--no-licm` | 同 |
| `--no-unroll` | 同 |
| `--no-scalar2` | 同 |
| `--no-binrec` | 同 |
| `--no-bounds-check` | 同 |
| `--no-avxv` | 同 |
| `--no-avxm` | 同 |
| `--no-avxf` | 同 |
| `--no-avx2` | 同 |
| **11 个一起关** | 同 |
| `--no-unroll --no-licm` / `+--no-inline` / `+--no-scalar2` | 同 |

报告说「8 种全复现，一个都没能消除」——本复核的实测是**12 个开关的全部 15 种组合
一律正确**。报告那条矩阵不可能来自这颗编译器。

另附一条 IR 证伪：`qlmc irdump orig.qma main` 与
`qlmc irdump orig.qma main --no-unroll --no-licm` 的 IR **逐行相同**（`diff` 无输出），
说明这份夹具根本走不到 `--no-unroll` / `--no-licm` 会改动的形状上
（没有循环、没有可外提的地址），"8 种开关全复现"在结构上就不合理。

### 5. 「三端逐字节相同」这条判据本身

报告用「stage-0 与 qlmc 错得一模一样 ⇒ stdout 对拍恒绿」解释「为什么门禁抓不到」。
这条解释**只在这两座机错成同一个值时**成立；复核实测两座机都**没有**错，
所以该解释同样不成立。

### 6. IR 与机器码（正面确认报告自己列出的证据）

```
$ wine build/qlmc.exe irdump orig.qma main
  1  CONST  dst=1(r3)   imm=0        ; y
  3  LEA    dst=3(r8)   imm=15       ; "c1"
  4  CONST  dst=4(r9)   imm=9
  6  ARG    a=3 imm=0 / 7 ARG a=4 imm=1 / 8 ARG a=6 imm=2     ; ck("c1", 9, 0)
  9  CALL
 10  LEA    dst=8 imm=16 / 11 CONST dst=9 imm=9
 12  ARG    a=8 imm=0 / 13 ARG a=9 imm=1 / 14 ARG a=1 imm=2   ; ck("c2", 9, y)  ← y 的 vreg
 15  CALL
 16  LEA    dst=11 imm=17 / 17 CONST dst=12 imm=3
 20  ARG    a=11 / 21 ARG a=12 / 22 ARG a=14 imm=2            ; ck("c3", 3, 3)
 23  CALL
$ wine build/qlmc.exe irdump orig.qma ck
  6  JCMP   a=2(got) b=3(want) imm=1      ; 比较两个 PARAM，正确
$ objdump -D -b binary -m i386:x86-64 --adjust-vma=0x400000 A.elf   # 400d80 起是 ck
  400d90: mov %rcx,%rbx        ; name
  400d93: mov %rdx,%r12        ; got
  400d96: mov %r8,%r13         ; want
  400d99: mov %rbx,%rcx ; call ; print(name)
  400da1: mov %r12,%rax ; call ; print(got)
  400da9: mov %r13,%rax ; call ; print(want)
  400db1: cmp %r13,%r12        ; got vs want
  400db4: jne 0x400dd9         ; 不等 → 跳到 "FAIL"
  400dd9: lea 0xc7f(%rip),%rax # 0x401a5f = "FAIL"
```

机器码与 IR 一致：`cmp %r13,%r12` + `jne → FAIL` 支路，分支方向正确；
`0x401a5f` 处确实是 `FAIL\0`、`0x401a4f` 处是 `ok\0`（二进制里按字节查到）。
报告 §4.4 抄的就是这张反汇编，却把它读成了「这一条是对的 —— 缺陷不在 `ck` 里」。

## 三、为什么报告会这样？能/不能复现的最可能解释

按可能性排序，**全部是报告侧的问题，不是编译器的问题**：

1. **判据被工件自带的注释污染（最可能）。**
   夹具文件 `memvec4-callarg-ldisp.qma.txt` 是在 `60eadf3c` 一次性建成的，
   文件头把**期望值**和"实测"并列写在同一行（两侧数值 9 / 0 仍然是对的）：

   ```
   22:  ck("c1", 9, 0)   // 期望 FAIL —— 实测 FAIL        ✔
   23:  ck("c2", 9, y)   // 期望 FAIL —— 实测 **ok**      ✘  ← 错在这一处
   61:  （期望当前编译器在 `c2` 那行打出 `ok` = 缺陷复现）
   ```

   即"`c2` 实测 `ok`"这半句从落地那一刻起就是**注释**、不是 stdout（第 61 行
   甚至反过来把 `ok` 写成"缺陷复现的判据"）；同一提交把 §4.4 整段改写成
   "`c1 9 0 FAIL / c2 9 0 FAIL / c3 3 3 ok`"，而右栏结论
   「`c2` 判定行印 `ok`（**错**）」忘了跟着改 —— 文档于是在**同一张表的同一行**
   里自相矛盾。另外夹具第 1 行的 `// tests/qlmc_test.py --only-tail-plan-arg 的夹具`
   也是陈的：`--only-tail-plan-arg` 这个选项在今天的 `tests/qlmc_test.py` 里
   **不存在**（`grep -c` = 0），说明整个文件头的"说明"段落不是从这次实测里长出来的。
2. **把"c2 与 c1 打同一种判定"读成"判定被用反"。**
   `c1` 与 `c2` 的 `got`/`want` 数值都是 (9, 0)，所以 `c2` 与 `c1` **一样**打印 `FAIL`。
   这是**正确**的；把它当成"c2 错了"就会自然冒出"中间那次被用反"的叙述。
3. **§4.4 的"证据"整段是抄反汇编后读出来的**，而它自己的读法就否定了它：
   `400db4: jne 0x400dd9` 跳向 `FAIL` 支路（`0x401a5f` 处确为 `FAIL\0`），
   方向正确；报告却写「这一条是对的」然后又断言"分支判据被用反"。
   同理 `main` 的 IR 三次 `ARG` 序列（`c2` 用的是 `y` 的 vreg `r3`）也全对。
   两侧都对、stdout 又对，报告给出的"缺陷"在数据上无处落脚。
4. **排除了报告列的"环境差异/夹具差异"两个方向。**
  编译器 md5 三树相同（`b42a01e5…`）；夹具去掉 `module`/注释后结果不变；
  stage-0 换 `--target win` / `--target native` 结果不变；arm64 端也正确。
  所以不可能是「编译器的版本/开关/端」差异导致的，只能是**记录**出了错。

## 四、门禁（本树 HEAD `b9f9594d` + 本报告）

本提交只加文档，未改编译器源码、未动 `CASES`、未动棘轮基线：

| 门禁 | 结果 |
|---|---|
| `tests/qlmc_test.py --qlmc build/qlmc.exe` | 889 条断言全过、0 条失败，`EXIT=0` |
| `tests/elf_diff.py`（stage-0 native vs qlmc elf） | 355 个用例：351 逐字节一致 + 4 SKIP，0 失败、0 已知红 |
| `tools/dev/check_docs.py` | PASS（861 个 Markdown 文件） |
| `tools/dev/check_cases.py --strict --max-gap 108` | RATCHET PASS（108 个已知缺口 = 基线 108，没有新增） |
| `tools/dev/check_bad.py` | PASS（112 个负向用例两侧按预期编不过） |
| 自举 | 未跑（源码零改动；`build/qlmc.exe` 仍是 `b42a01e5eda9c2c56114adade209214c`，与 master 相同） |

## 五、给 lead 的建议

1. **§4.4 应当撤回或改写**：把「静默错值、三端一致、可稳定复现、最高优先级」
   改成「不可复现，原文为误判（判据取自夹具头过期注释）」。
2. `wt-memvec4/docs/reports/memvec4-callarg-ldisp.qma.txt` 的头部注释
   （第 1 行的 `--only-tail-plan-arg`、第 23 行的「实测 **ok**」、第 61 行的
   "期望当前编译器在 c2 那行打出 ok = 缺陷复现"）应当删除或更正 ——
   它是这次误判的唯一源头，留着会继续误导下一个人。
3. 该夹具**不需要**登记进 `tests/qlmc_test.py`：它的行为在四端都正确，
   已由 `qlmc_test` / `elf_diff` 的既有夹具覆盖，登记只会消耗棘轮余量。
4. 报告 §4.4 提到的另一个候选（`_tail_plan` / `_binrec` 常量实参折错，
   即 `6c8043f4` 的初版 §4.4）与本次复核**不是同一件事**：
   本轮未复核那一族；若要追，请另立夹具（`f(vec,int,int)` + `show(name, f(...), 0)` 形状）。
