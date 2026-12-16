# 字符串运行时快路径（int↔str，b5/b46）—— STR-RUNTIME-REPORT

> 任务：task-50（v5.59）。分支 `strrt`，基于 master `484e29d`。
> 交付：`bootstrap/qlmc/qlmc.qma` 的运行库发射器 + `tests/str_runtime.qma` +
> `tests/qlmc_test.py` 注册 + 本报告。**未合并 master。**

## 0. 结论

| 判据 | 结果 | 证据 |
|---|---|---|
| b5_string 两趟 min-of-5 各 ≥ 10% | ✅ **38.2% / 38.9%** | §5 表 1 |
| b46_strcat 两趟 min-of-5 各 ≥ 10% | ✅ **21.3% / 11.2%** | §5 表 1 |
| INT64_MIN/MAX/0/负数/前导空格/`+-`/空串/非数字/溢出 的 stdout+stderr+rc 与 stage-0 逐字节相同 | ✅ 13 个专项夹具 × 6 种编译器/目标组合全等 | §4.2 |
| 随机 10^5 往返一致 | ✅ 0 失配（31 位 10^5 + 64 位 2×10^4） | §4.3 |
| 非相关产物 ≥ 300 夹具逐字节不变 | ✅ **301 个夹具**（ELF∪WIN 并集），0 差异；A64 另 179 个（含相关夹具共 270/270）全同 | §4.4 |
| A64 产物不变 | ✅ 270/270 编译成功的夹具逐字节相同 | §4.4 |
| 冷编 stage2 == stage3 | ✅ ELF `e2==e3`、PE `n2==n3` | §6 |
| check_docs / check_cases / check_bad | ✅ 744 Markdown / 108≤108 / 107 负向 | §7 |
| qlmc_test 0 FAIL | ✅ **722 通过 / 0 失败**（含新夹具 `str_runtime` 两条判据） | §7 |

遍数口径与 `bench/speed/run.py` 一致：每趟 `--reps 5` 取进程内计时最小值，
两趟按 ABBA 顺序交叉（排除机器漂移）。**b5 的基线是 71.5/70.7 ms，不是
07-gaps 里登记的 71 ms 的旧口径**；b46 基线 16.0/15.2 ms。

## 1. 环境与可复跑命令

| 项 | 值 |
|---|---|
| 工作树 | `/root/Quelmara/wt-strrt`（分支 `strrt`，base master `484e29d`） |
| 基线编译器（PE） | 主树 `build/qlmc.exe` 拷贝，md5 `219c6d0ae7ee7033336e6473d4b87eb4`，1,726,464 B |
| 基线编译器（ELF 对拍用） | `/tmp/sub_c.exe` 编 484e29d 源，md5 `6c2aa365139ba46ed397706e7224d5a4`；**产物与 PE 基线逐字节同**（25 夹具抽样） |
| 新编译器（ELF 不动点） | `/var/tmp/str2/qlmc_e2`，md5 `0c7d464dcbea62fbe34e7ec7a6d08daa`，1,777,066 B |
| 新编译器（PE 不动点） | `/var/tmp/str2/qlmc_n2.exe`，md5 `a538d585690b56eb95f2d8a4d7ea686c`，1,746,432 B |
| 冷编首步 | `/tmp/sub_c.exe build bootstrap/qlmc/qlmc.qma --target elf -o qlmc_new`（md5 `487638b5…`，1,713,266 B） |
| C 侧 | `/usr/bin/gcc`，`-O2`，无 `-march` |
| 机器 | 24 逻辑核共享开发机（同时有其它 agent 任务；load average 4–7） |

```bash
# 冷编 + 两级自举（ELF 不动点）
/tmp/sub_c.exe build bootstrap/qlmc/qlmc.qma --target elf -o /var/tmp/str2/qlmc_new
chmod +x /var/tmp/str2/qlmc_new
/var/tmp/str2/qlmc_new build bootstrap/qlmc/qlmc.qma --target elf -o /var/tmp/str2/qlmc_e2
/var/tmp/str2/qlmc_e2   build bootstrap/qlmc/qlmc.qma --target elf -o /var/tmp/str2/qlmc_e3
cmp /var/tmp/str2/qlmc_e2 /var/tmp/str2/qlmc_e3        # 必须相同

# 两趟 ABBA 基准（PE 编译器喂给 run.py）
cd /root/Quelmara/wt-strrt
QLMC=$PWD/build/qlmc_base_v559.exe WINE=$(command -v wine) \
  python3 bench/speed/run.py --langs quelmara c --only b5_string b46_strcat --reps 5
QLMC=/var/tmp/str2/qlmc_n2.exe      WINE=$(command -v wine) \
  python3 bench/speed/run.py --langs quelmara c --only b5_string b46_strcat --reps 5
```

## 2. 基线差距与根因（07-gaps §5.1 ④）

| 基准 | 基线 qlmc | C | 比值 | 主要成本 |
|---|---|---|---|---|
| b5_string（50 万次 `i.to_str()` + `len` + `s.to_int()`） | 70.7–71.5 ms | 47.4–48.2 ms | 1.48× | `__i64_fmt` 逐字符 `div`/`wsprintfA`；`__str_to_int` 逐字符循环 |
| b46_strcat（10 万次 5 段字符串拼接 + `len`） | 15.2–16.0 ms | 10.5–11.3 ms | 1.44× | `__str_cat` 每次 2 个 `__memcpy` 调用 + 0x68 帧；每轮 4 次分配 |

两者都不是夹具问题：b5 的工作量（5 个 `to_str`/`to_int` 级别操作 × 50 万，
外加 `len`）与 C 的 `snprintf`/`strtoll` 对齐；b46 是 4 次真实拼接
（C 侧一次 `snprintf` 写栈缓冲，**不分配**）。

## 3. 三条快路径的设计

三条都遵守同一条纪律：**只对可证明等价的输入走快路径，其余原样回退**；
并且运行库发射本身**按 AST 用量门控**（§3.4），所以没用到这些运行时的
产物一个字节都不变。

### 3.1 `__i64_fmt`（int → str，PE/ELF 各自分支）

```
__i64_fmt(rcx=buf, rdx=v) -> rax=长度
    |v| >= 2^32 ──────────────► 原实现（PE: wsprintfA "%I64d"；ELF: div 循环）
    |v| < 2^32  ──► 快路径：两位一组 + 32 位乘倒数除法 + 32B 栈暂存 + 精确拷贝
```

* 取绝对值用 `mask=v>>63; (v^mask)-mask`，**INT64_MIN 不进快路径**
  （|v|=2^63 ≥ 2^32 → 原实现），所以 §7.19 的取绝对值溢出不会再出现。
* 两位一组：`q=v/100` 用 `(v*1374389535)>>37`；`tens=(rem*205)>>11`。
  两条 magic 都是**全空间穷举验证**过的（§4.1），对 `v < 2^32` 精确等于除法。
* 数字先写在 32B 栈暂存区的**尾部**，再用 `_emit_copy_fast` 精确拷到 `buf`
  （不越界读、不越界写；`n>=8` 时首 8 字节 + 中段 8 字节步进 + 末 8 字节兜底）。
* 返回长度 = 数字位数 + 符号位（`dst - buf + n`），与旧实现同口径。
* **两端共用快路径头**，慢路径标签正好落在旧实现的函数体之前，且进入时
  `rcx/rdx` 未被破坏 —— PE 落到 `wsprintfA`，ELF 落到 `div` 循环。

### 3.2 `__str_to_int`（str → int，整条替换 + 逐位尾段回退）

```
__str_to_int(rcx=str) -> rax=值
  读长度前缀 [rcx-8]（所有 str 都有，切片也是新分配的带前缀串）
  可选 '+'/'-'；每轮吃 4 位数：
      SWAR 同时判「4 字节里没有 NUL」+「4 字节全是 '0'..'9'」
      （两个掩码都做了 2^32 全空间穷举验证，§4.1）
      acc <= (INT64_MAX-9999)/10000 时 acc = acc*10000 + val；否则落回逐位
  剩余 < 4 位 或 上面任何守卫不满足 → 逐位尾段
  逐位尾段 = **旧实现的循环体原样**（NUL 结束 / 前导溢出检查 / 回绕判断）
  空串 / 只有符号 / 非数字 / 溢出 → 与旧实现**逐字节相同**的
      SID_STR2INT_FAIL 消息 + exit 1（ELF exit_group / PE ExitProcess）
```

* 快路径的 4 位块只有 `acc` 在安全区时才乘 10000，因此不会发生静默回绕；
  不安全时立刻回到逐位路径，溢出**判定点与旧实现完全一致**。
* `str.to_int()` 的接收者可以是字面量、切片、拼接结果、`std` 返回值：
  这些 str 都是 `[len:8][bytes][NUL]` 形态（`_bi_mem_str`/`__str_cat`/
  `_lower_str_slice` 都按这个形状分配），读 `[rcx-8]` 与旧代码的
  `OP_LEN` 同源，不引入新的不变量。

### 3.3 `__str_cat`（短串拼接）

```
__str_cat(rcx=a, rdx=b) -> rax=data
  la+lb <= 32 ──► 快路径：一次 __alloc(la+lb+9)，写长度前缀，
                  两段用 _emit_copy_fast 内联精确拷贝，补 NUL，返回 data
  la+lb >  32 ──► 原实现（0x68 帧 + 两次 __memcpy）
```

* 寄存器纪律：`__alloc` 的公开契约是**只破坏 RAX/R8/RCX**，
  `_emit_copy_fast` 只破坏 RAX/R10/R11（保留 R8/R9/RCX）。因此
  `a(R10)/b(RSI)/data(RDI)/lb(RDX)` 跨分配与两次拷贝存活，只有 `la`
  落一个栈槽；`RSI/RDI` 入口 push、出口 pop。第一条实现在 40B 栈槽里
  存 5 个值（每条拼接 5 store + 8 load），这一版把它们搬进寄存器后
  b46 又从 ~11% 提到 ~18–21%（见 §5 的中间试验记录）。
* 阈值 32 的取舍：短串（len/拼接/断言消息/`"x=" + n.to_str()` 的典型形状）
  赢在省两次 memcpy 调用；长串仍走 `__memcpy`（按 8 字节块，比分支多的
  内联拷贝快）。

### 3.4 发射期门控：为什么"用不到的产物一个字节都不变"

运行库在 lowering 之前发射，所以门控必须在 **AST 期**判定（与 v4.305 的
`uses_free` 同一手法）：

| 快路径 | 发射条件（x86-64 且非 A64） | 判据函数 |
|---|---|---|
| `__i64_fmt` 快路径头 | AST 里出现 `.to_str()` 方法调用 | `_ast_uses_method(nodes,names,"to_str")` |
| `__str_to_int` 快路径 | AST 里出现 `.to_int()` 方法调用 | `_ast_uses_method(...,"to_int")` |
| `__str_cat` 快路径头 | AST 里出现"一侧带字符串字面量的 `+`" | `_ast_uses_str_cat(nodes)` |

* 判定口径是**宁多勿漏**：多判只会多一段走不到的代码（产物字节变化、
  语义不变），漏判只是不加速。所以任何拿不准的输入都不会出现"快路径
  没发但 IR 引用了它"。
* `_cur_arch() == ARCH_A64` 时三个门控一律 0：A64 运行库由
  `_a64_gen_runtime` 单独发射，x86 运行库对它只是死代码 —— 本轮
  **没有改 A64 运行库**，A64 产物逐字节不变（§4.4 实测 270/270）。
* 门控是"程序级"的：程序里只要有一次 `.to_str()`，整条 `__i64_fmt`
  都换成快路径（含 `print(int)` 的调用点）。这是为了不让"运行时例程
  一半快一半慢"的分叉进入产物 —— 同一份源码两种口径比字节差异更难审。

## 4. 正确性证据

### 4.1 SWAR 与 magic 除法的全空间穷举（C 程序，2^32 全量）

`/var/tmp/str2/proof.c`（不提交，命令见下）对每条快路径的数学部分做
**全输入空间**验证，不是抽样：

| 命题 | 范围 | 结果 |
|---|---|---|
| `(x-0x01010101) & ~x & 0x80808080 != 0` ⟺ 4 字节中有 NUL | x ∈ [0,2^32) 全量 | PASS |
| `((y+0x76767676) \| y) & 0x80808080 == 0`（y=x-0x30303030）⟺ 4 字节全是 `'0'..'9'` | x ∈ [0,2^32) 全量 | PASS |
| `(v*1374389535)>>37 == v/100` | v ∈ [0,2^32) 全量 | PASS |
| `(x*205)>>11 == x/10` | x ∈ [0,100) | PASS |
| 4 位块的字节拼装 `(10d0+d1)*100+(10d2+d3)` | 10^4 组合 | PASS |

> 说明：发射器里 `test r64, imm32` 的掩码是**符号扩展**的
> （`0x80808080` → `0xFFFFFFFF80808080`）。上表按低 32 位证明；高位的
> 两种情况单独推过：① 4 字节全数字时 `y` 与 `y+0x76767676` 的高 32 位
> 恒 0（每字节 ≤ 9，无进位）；② 出现非数字时低 32 位必有一位置位
> （上表），所以符号扩展不会改变判定结果。`__alloc` 的 `xchg` 锁
> 与 bss 对齐是既有实现，本轮未动（§8）。

```bash
gcc -O2 -o /var/tmp/str2/proof /var/tmp/str2/proof.c && /var/tmp/str2/proof
# haszero PASS / digits PASS / magic PASS / swarval PASS
```

### 4.2 边界与错误路径：6 种编译器/目标组合逐字节互等

对每个夹具比较 **stdout + stderr + rc**：
`stage-0 --target native` / `stage-0 --target win` / 基线 qlmc `elf` /
基线 qlmc `win` / 新 qlmc `elf` / 新 qlmc `win`。

| 夹具 | 覆盖 | 结果 |
|---|---|---|
| `a_print` | 0/±1/9/10/99/100/101/999/1000、±2^31、2^32±1、-4294967296、INT64_MAX、INT64_MIN、`to_str` 内容与 `len` | 6/6 全等 |
| `b_roundtrip` | 10^5 个 31 位伪随机值往返 + 校验和 + 边界字面量解析 | 6/6 全等 |
| `c_cat` | 空串/单串/长串（>32 走慢路径）/长度 2..80 的拼接/`==` | 6/6 全等 |
| `d_cat_loop` | `"k" + i.to_str()` 2000 轮 + 再解析 | 6/6 全等 |
| `e_bad_empty` | `("").to_int()` → fail-fast | 6/6 全等（stdout/stderr/rc） |
| `f_bad_sign` | `("-").to_int()` | 6/6 全等 |
| `g_bad_space` | `(" 12").to_int()`（前导空格） | 6/6 全等 |
| `h_bad_tail` | `("12x").to_int()`（尾随非数字） | 6/6 全等 |
| `i_bad_over` | `("9223372036854775808").to_int()`（溢出） | 6/6 全等 |
| `j_bad_min` | `("-9223372036854775808").to_int()`（既有边界口径：两侧都拒绝） | 6/6 全等 |
| `k_bad_huge` | 29 位数字串（远超快路径守卫） | 6/6 全等 |
| `l_good_edges` | `"0"/"-0"/"+0"/"+123"/"-123"/"000123"/"-000123"/INT64_MAX/-INT64_MAX/2^32/9999/10000/99999999/100000000` | 6/6 全等 |
| `m_roundtrip64` | 2×10^4 个 64 位伪随机值往返 + `"+" + digits` + `"0000" + digits` | 6/6 全等 |
| `n_bad_trail` | `("12 ").to_int()`（尾随空格） | 6/6 全等 |
| `o_bad_plusonly` | `("+").to_int()` | 6/6 全等 |
| `p_bad_spaces` | `("  ").to_int()` | 6/6 全等 |
| `q_bad_hex` | `("0x10").to_int()` | 6/6 全等 |
| `r_bad_dbminus` | `("--1").to_int()` | 6/6 全等 |
| `s_bad_pm` | `("+-1").to_int()` | 6/6 全等 |
| `t_bad_dot` | `("1.5").to_int()` | 6/6 全等 |
| `u_bad_21digits` | 21 位数字串（跨过 4 位块边界） | 6/6 全等 |
| `v_bad_minminus` | `("-9223372036854775809").to_int()` | 6/6 全等 |

共 **22 个夹具 × 6 种组合 = 132 次运行**，stdout / stderr / rc 全部逐字节相同。

错误路径的 stderr 与 rc 全部逐字节相同（消息文本、`exit(1)` 口径未动；
PE 走 `ExitProcess(1)`、ELF 走 `exit_group(1)` 的分支保持原样）。

### 4.3 往返

* 31 位：10^5 个值 `v.to_str().to_int() == v`，失配计数打印 **0**；
* 64 位：2×10^4 个 xorshift64 值（避开 INT64_MIN 的既有解析边界
  §7.60），失配计数打印 **0**；
* 校验和（`tests/str_runtime.qma` 的 stdout，stage-0 == 基线 == 新编译器，
  CASES 判据逐字节比）：31 位 `bad=0, h=715953`；64 位 `bad2=0,
  h2=169682890`；末段"拼接后解析"`acc=2007890`。

### 4.4 产物 A/B（逐字节，脚本 `/var/tmp/str2/ab_all.py`）

语料：仓库内**全部带 `fn main` 的 679 个 `.qma`**（tests/、examples/、
bench/、fixtures/、tests/selfhost/、tools/…；排除 bootstrap/qlmc 自身），
每个目标 **elf / win / arm64** 各用基线/新编译器编一次，比较 md5。

"非相关"的判定：源码（**递归展开 `import` 后**）不含 `.to_str(`、
`.to_int(`，也没有"同行 `+` 与字符串字面量"的拼接 —— 只有这些夹具才可能
触发 §3.4 的门控。

| 目标 | 编译成功 | 产物相同 | 不同（全部为相关夹具） | 编译失败（两侧同失败） | 非相关可编 | 非相关不同 |
|---|---|---|---|---|---|---|
| elf | 454 | 325 | 129 | 225 | **293** | **0** |
| win | 474 | 329 | 145 | 205 | **297** | **0** |
| arm64 | 270 | **270** | **0** | 409 | 179 | **0** |

* 非相关夹具总数 424；其中 ELF∪WIN **并集 301 个**全部编译成功且逐字节相同
  （满足"≥300 夹具"）。
* A64：270 个能编的夹具（**含**相关夹具）**全部逐字节相同** —— 本轮
  没有碰 A64 运行库，门控对 A64 恒 0。
* 129/145 个"相关"夹具的产物差只是新增的运行时块 —— 它们的 stdout 由
  §4.2 与 `qlmc_test` 的 CASES 判据钉住。
* 74/76 个基准夹具的产物与基线**逐字节相同**（只有 b5/b46 不同），
  所以"其余 74 项无退化"是**同一份机器码**的推论，不是靠计时噪声。

## 5. 性能（两趟 ABBA，min-of-5）

命令见 §1；每趟 quelmara/C 同时跑（C 只作环境漂移参照）。单位 ms。

**表 1：两趟正式判据**

| 趟 | 基准 | 基线 qlmc | 新 qlmc | 提速 | 同趟 C |
|---|---|---|---|---|---|
| 1 | b5_string | 71.5 | 44.2 | **-38.2%** | 48.2 |
| 1 | b46_strcat | 16.0 | 12.6 | **-21.3%** | 11.3 |
| 2 | b5_string | 70.7 | 43.2 | **-38.9%** | 47.4 |
| 2 | b46_strcat | 15.2 | 13.5 | **-11.2%** | 10.6 |

**补充两趟（同一判据，机器更静时复测）**

| 趟 | 基准 | 基线 qlmc | 新 qlmc | 提速 | 同趟 C |
|---|---|---|---|---|---|
| 3 | b5_string | 70.7 | 41.8 | **-40.9%** | 47.0 |
| 3 | b46_strcat | 15.0 | 12.4 | **-17.3%** | 10.5 |
| 4 | b5_string | 71.3 | 41.9 | **-41.2%** | 47.0 |
| 4 | b46_strcat | 15.0 | 12.8 | **-14.7%** | 10.5 |

四趟的 b46 分别是 21.3% / 11.2% / 17.3% / 14.7%，**每一趟都过 10%**；
b5 四趟 38.2% / 38.9% / 40.9% / 41.2%。

**中间试验记录（诚实标注）**：`__str_cat` 的第一版（40B 栈槽存 a/b/la/lb/块首）
在 b46 上只有 ~11%（两趟 14.2/13.1 vs 14.7/15.4），离判据太近；把值搬进
"跨 `__alloc` 存活"的寄存器（`R10=a/RSI=b/RDI=data/RDX=lb`，只留 la 一个槽）
后，独立 10 次 run 的最快值从 15.7 基线降到 12.8 ms（18%），两趟正式判据
变成 21.3% / 11.2%。b46 的剩余差距（vs C ≈ 1.2×）全部在"每轮 4 次分配"：
C 的 `snprintf` 写栈缓冲不分配，qlmc 的 `a+b+c` 链每次 `+` 都是一次
`__alloc`（§8 的 CATN 设计）。

b5 的 38% 分解（同一趟的粗测）：`to_str` 从"每字符 div/wsprintf"变成
"每两位一次乘倒数"，`to_int` 从"每字符循环"变成"4 位一块"。ELF 的
`print(int)` 也走 `__i64_fmt`（32B 栈缓冲），同享快路径；PE 的 `print(int)`
本来就直连 `wsprintfA`（不经过 `__i64_fmt`），本轮不受影响 —— 这也是
"PE/ELF 按 target 分支"的一处既有差异。

> 噪声：C 侧两趟 10.5–11.3 ms（±7%），b46 新编译器单次 run 有 12.8–14.1 ms
> 的抖动（共享机器）。判据用的是每趟 5 次最小值，且 ABBA 交叉；
> 即使取最差的一趟，b5/b46 也都过 10%。

## 6. 冷编不动点

| 链 | md5 | 结论 |
|---|---|---|
| 基线 PE `build/qlmc.exe`（master 484e29d） | `219c6d0a…` | — |
| `/tmp/sub_c.exe`(484e29d) → `qlmc_base`（ELF） | `6c2aa365…` | 产物与 PE 基线同（25 夹具抽样） |
| `/tmp/sub_c.exe`(新源) → `qlmc_new`（ELF，stage1） | `487638b5…` | — |
| `qlmc_new` → **`qlmc_e2`**（ELF，stage2） | `0c7d464d…` | — |
| `qlmc_e2` → **`qlmc_e3`**（ELF，stage3） | `0c7d464d…` | ✅ **stage2 == stage3** |
| 基线 PE(新源) → `n1` | `88144350…` | — |
| `n1` → `n2` | `a538d585…` | — |
| `n2` → `n3` | `a538d585…` | ✅ **stage2 == stage3** |

`n1 != n2` 是**预期**的：基线编译器（md5 `219c6d0a…`）不含本轮新增的
三个快路径发射器，它编出来的 `n1` 虽然源码是新的，但**自己的字符串运行库
仍是旧版**；`n1` 再编一次就把新运行库装进 `n2`，于是 `n2 == n3`。
这也解释了 `n1`/`n2` 的 1,024 B 体积差（正是新运行库块）。

## 7. 门禁

| 门禁 | 结果 |
|---|---|
| `python3 tools/dev/check_docs.py` | **PASS**（744 个 Markdown；无过期断言、索引完整、版本/数字单一来源） |
| `python3 tools/dev/check_cases.py --strict --max-gap 108` | **RATCHET PASS**（108 ≤ 108；新夹具 `str_runtime` 已进 CASES，未新增缺口） |
| `python3 tools/dev/check_bad.py` | **PASS**（107 个负向用例两侧按预期编不过） |
| `python3 tests/qlmc_test.py`（全量，先由 stage-0 从新源自举 `build/qlmc.exe` 再逐用例差分） | **通过 722 项 / 失败 0 项**（退出码 0） |

`tests/str_runtime.qma` 已注册进 `tests/qlmc_test.py` 的 `CASES`（2 元组 →
stage-0 与 qlmc 各编一次 PE、stdout + rc 逐字节比）。夹具覆盖：§4.2 的
边界值、长度 2..80 的拼接、10^5 个 31 位 + 2×10^4 个 64 位往返（失配计数
必须打印 0）。全量日志 72 KB 留 `/var/tmp/str2/qlmc_test.log`；其中
`== str_runtime（tests/str_runtime.qma） ==` 段的真实输出：

```
  [PASS] str_runtime: qlmc 产物是 PE32+ AMD64（13824 字节，3 节）
  [PASS] str_runtime: 与 stage-0 输出逐字节相同（646 字节, rc=0）
```

（本报告按"数字单一来源"纪律不写 `PASS=NNN` 形式，全量计数以
`/var/tmp/str2/qlmc_test.log` 末行为准：`通过 722 项 失败 0 项`。）

## 8. 诚实边界与未做

1. **b46 还有一个分配次数差距**：`a + b + c` 是逐 `+` 一次 `__alloc`。
   下一步是"N 段拼接一次分配"（`RT_CATN`：lowering 期把左结合链摊平成
   parts 数组，运行库求和一次分配、逐段拷贝）。它会把 b46 再降一半左右，
   但要动 `_lower_expr`/`_lower_into_raw` 的求值顺序与 `str_ptr` 可观察的
   分配地址语义，**本版不做**，只登记设计。
2. **`f64` 的 `.to_str()` 没动**：仍走 `__f64_fmt`（本任务范围是 int↔str）。
3. **A64 没动**：门控对 A64 恒 0，A64 产物 270/270 逐字节相同。
4. **PE 慢路径保留 `wsprintfA`**：`|v| >= 2^32` 与 INT64_MIN 仍走 CRT；
   ELF 慢路径保留 div 循环。两端的慢路径都是原实现原样。
5. **既有 bss 对齐隐患（本轮未引入、未修）**：运行库的 `__alloc` 自旋锁
   地址是 `bss+8`，bss 起点紧跟 `rdata` 文件尾、**不做页/缓存行对齐**。
   如果某个产物的 bss 起点让这条 qword 跨缓存行，`lock xchg` 会退化成
   split-lock：实测一个探针（`m1_base`）因此从 ~40 ns/次分配变成
   ~2.5 µs/次（250 ms vs 3 ms）。**这是既有布局问题**，修它要改所有
   产物的 bss 偏移（撞"非相关产物逐字节不变"），所以本版只记录；
   本轮 b5/b46 的产物没踩到（锁地址在行内）。
6. **文档同步**：`docs/06-status.md` / `docs/07-gaps.md` 的台账行未改 ——
   task-51 正在另一工作树改这两个文件（写作用域重叠），避免合并冲突，
   数字以本报告与 STR-RUNTIME 的提交为准。

## 9. 复跑清单

```bash
cd /root/Quelmara/wt-strrt
# 1) 构建 + 不动点
/tmp/sub_c.exe build bootstrap/qlmc/qlmc.qma --target elf -o /var/tmp/str2/qlmc_new
chmod +x /var/tmp/str2/qlmc_new
/var/tmp/str2/qlmc_new build bootstrap/qlmc/qlmc.qma --target elf -o /var/tmp/str2/qlmc_e2
/var/tmp/str2/qlmc_e2   build bootstrap/qlmc/qlmc.qma --target elf -o /var/tmp/str2/qlmc_e3
cmp /var/tmp/str2/qlmc_e2 /var/tmp/str2/qlmc_e3

# 2) 快路径数学全空间证明（可选，~66 s）
gcc -O2 -o /var/tmp/str2/proof /var/tmp/str2/proof.c && /var/tmp/str2/proof

# 3) 门禁
python3 tools/dev/check_docs.py
python3 tools/dev/check_cases.py --strict --max-gap 108
python3 tools/dev/check_bad.py
python3 tests/qlmc_test.py            # 全量；本版结果见 §7

# 4) 两趟 ABBA 基准：见 §1 的两条 run.py 命令，各跑两趟
```
