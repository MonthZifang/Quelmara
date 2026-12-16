# docs/reports/SCALAR-OPT-REPORT.md —— v5.59 标量 codegen：归纳变量强度削减 + 常量除数零守卫消除（task-47）

工作树 `/root/Quelmara/wt-scalaropt`（分支 `scalaropt`，基于 master `f00a341`），
**未合并 master**。两个子项各一个可独立回退的提交，另有夹具/报告提交。
判据全部为实测；没有收益或证不了安全的地方一律**回退成原样**（失败方向安全）。

## 0. 结论

| 项 | 结果 |
|---|---|
| (a) 归纳变量强度削减（`(i*C+K)%D` 模归纳扩展） | ✅ commit `9db6621`；b62 单独 −27%（15.6→11.4 ms） |
| (b) 常量除数零守卫消除 + 负模数归一化 | ✅ commit `4cba962`；b62 单独 −17%（15.6→13.0 ms） |
| **b62 两趟 min-of-5** | ✅ **16.8/16.2 → 8.5/8.6 ms（−49.4%/−46.9%）**，C 参考 8.8–9.1 ms |
| b13 / b23 / b79 不退化 >2% | ✅ b13 −8.8%（反而变快）；b23 0%；b79 +0.2%（噪声内） |
| 新夹具 `tests/scalar_opt_b62like.qma` | ✅ stdout+rc 与 stage-0 逐字节相同（PE 457 B、ELF 同 md5） |
| INT64_MIN/MAX、`% -5`、`/ -5`、除数 1/2/3/5/7/64 | ✅ 与 idiv 参数化参照逐位相同 |
| **复验发现并修掉一个错值形状** | ✅ 运行期负起点 + `C*s >= D`：修前 `f(-1,5)` 得 −6（stage-0 是 4），修后正确并锁进夹具 |
| 非匹配产物逐字节不变 | ✅ 573 夹具 A/B：**301 逐字节相同**、128 两侧同拒；144 差异全部命中两项优化，行为逐字节相同 |
| A64 产物 | ✅ 482 夹具 × arm64：237 相同、245 两侧同拒、**0 差异** |
| 冷编不动点 | ✅ ELF `95abe7e7…`（stage2==stage3）；PE `a4866508…`（stage2==stage3） |
| check_docs / check_cases / check_bad / static_words / frame_slots | ✅ PASS 740 / RATCHET 108 / PASS 107 / PASS / PASS |
| qlmc_test | ✅ **通过 714 项 失败 0 项**（含新夹具） |

## 1. 差距与目标

b62_pred_branch 的热循环是 `if (i*7+3) % 5 < 2 { acc+1 } else { acc-1 }`，
500 万轮。改动前每轮约 20 条指令（反汇编节选）：

```
mov    r8d,0x5                ; 常量除数的运行期零守卫
imul   r10,r13,0x7            ; i*7 —— 归纳变量强度削减缺失
mov    r9,r10
add    r9,0x3
test   r8,r8
je     <div0-fail>            ; 常量非零，守卫不可达
mov    rcx,r9
movabs rdx,0xcccccccccccccccd ; 魔数除法（每次都重新载入乘数）
mov    rax,rcx
mul    rdx
shr    rdx,0x2
imul   rdx,rdx,0x5
mov    rax,rcx
sub    rax,rdx
mov    r15,rax
```

C（gcc -O2）用魔数乘法且无守卫。两个子项分别打掉 imul 链与守卫：

```
cmp    r15,0x2                ; 改动后每轮 ~9 条
jge    ...
add    r12,0x1
...
add    r13,0x1                ; i += 1
add    r15,0x2                ; 随身累加器 v += (C*s)%D
mov    rdx,r15
mov    rax,rdx
sub    rax,0x5
mov    r15,rdx
cmovns r15,rax                ; 若 v-D >= 0 则 v -= D
```

## 2. 子项 A：归纳变量强度削减（`9db6621`）

v2.81 的 `_opt_mod_ind` 只认 `t = i*C` 且 `0<C<D`、`C*s<D`。b62 的
`(i*7+3)%D` 多一层常量加法，整条变换落空。

**新形状**：`t = u + K`（K 是 `>=0` 的字面量，`u = i*C` 且 u 在循环内单定义），
把 `(i*C+K)%D` 降成：

- 初值 `v0 = (k0*C+K) % D`（k0 为字面量上界时编译期算；形参初值时循环外算一次）；
- 每轮 `v += (C*s) % D`，若 `v-D >= 0` 则 `v -= D`（`OP_CSUBNS`，零新增 IR 临时值）；
- 循环体里 `%` 的 dst 换成 `MOV dst, v`。

**额外放宽**（都是 b62 必需或顺带）：`C` 不必 `< D`、`C*s` 不必 `< D`
（取模后的步长 < D 保证一次条件减够用）。

**失败方向安全（证不了就不做）**：

| 拒绝条件 | 原因 |
|---|---|
| `K < 0` / `C <= 0` / 步长非正 | 被除数可能为负，`%` 的截断余数不在 `[0,D)` |
| `C*s` 可能 int64 溢出 | 步长取模会建立在错值上（本次新增检查） |
| 常量初值 `k0*C+K > 2^62` | 编译期算 `r0` 会溢出（本次新增检查） |
| 运行期（形参）初值 + `C*s >= D` | **复验发现的真错值形状**，见 §3.2（本次新增检查） |
| 运行期上界 + 循环变量非形参/非常量初值、非 `i = i + s`、`s <= 0` | 无法证明 `i >= 0` 与步长恒定 |
| A64 目标 | 只放宽 x86-64；A64 保持 v2.81 窄形状（产物逐字节不变） |
| 新放宽形状 + `D` 是 2 的幂 | `% 2^k` 本来就只剩一条 `and`，换成累加器反而多 6 条（b23 实测 +11.9%，故排除） |

**约束**：`v` 必须始终在 `[0,D)`，且 `i >= 0` 后 `v` 与 `(i*C+K)%D` 同余 →
相等。b62 的循环上界是字面量 `5000000`（编译期可证 `i*C+K < 2^62`），
所以走**无守卫常量上界**版：`imul`/魔数除法/守卫全部消失（§3.1 IR 证据）。
运行期上界的循环保留运行期守卫版（`i <u (2^62-K)/C` 才走快路）。

## 3. 正确性

### 3.1 新夹具与 IR/反汇编证据

`tests/scalar_opt_b62like.qma` 每段用"命中新优化的写法"对"参数化标量参照"
（除数来自运行期变量/数组下标，编译器认不出常量形状）逐段比较，末尾
`print(bad)` + `SCALAR_OPT_B62LIKE`。CASES 判据是 stage-0 与 qlmc 的
stdout+rc 逐字节相同（PE 侧 457 B，`[PASS] scalar_opt_b62like`）。

`% -5` 归一化的 IR 证据（同一函数 `mn5(x) = x % -5`）：

```
改动前（base）                          改动后
0 PARAM                                0 PARAM
2 CONST  imm=-5                        2 NOP
3 JCMPI  a=4 b=0  imm=1   ← 零守卫     3 DIVC  dst=2 a=1 b=7(OP_MOD) imm=5
4 MOD    dst=2 a=1 b=4    ← idiv
6 LAB / LEA / ARG / CALLRT / ... ← fail 块
```

`m5(x) = x % 5` 同样从 17 条 IR（含守卫 + fail 块、frame 40B）降到 7 条
（frame 32B）。b62 主循环反汇编见 §1（无 imul/idiv/守卫）。

`sec_pos_constbound` 的 IR 里 `i*C`、`+K` 两条都被 DCE 掉，热循环只剩
`ADD acc,v` / `v += 2` / `CSUBNS v,5` / `i += 1` / 比较分支。

### 3.2 复验发现的错值形状（已修，本提交内）

**形状**：运行期（形参）初值 + `C*s >= D` + 负起点。

```quelmara
fn f(start: int, n: int) -> int {
    let mut acc = 0
    let mut i = start
    while i < n { acc = acc + (i * 3) % 5; i = i + 2 }
    return acc
}
// f(-1, 5)
```

| 编译器 | 输出 |
|---|---|
| stage-0 | **4**（正确） |
| 修复前 qlmc（草稿） | **−6**（静默错值） |
| 修复后 qlmc | **4** |

根因：形参可能是负数，`v0 = (i0*C+K)%D` 是**负余数**；`stepm = (C*s)%D`
与 `C*s` 不相等时，负数段的累加漂移无法证明在 `i` 变成非负那一轮回到
`[0,D)`，快路把负值直接当余数用（`-2` vs 真值 `3`）。
`C*s < D` 时 `stepm == C*s`，可证明首个非负迭代处 `v`
（`= i*C+K-qD`）恒 ≥ 0，所以只拒绝 `C*s >= D`。

修复方式：`k0_rt == 1 && step >= dd` → 整条不做（原 DIVC 路径），b62 的
字面量上界不受影响。新夹具 `sec_runtime_step/_k/_step0`、
`sec_const_neg_start` 锁住这些形状（正/负起点、`stepm==0`、常量负初值）。

另外用一个小整数穷举（D,C,K≤200、s≤3、start≥−200）核对了
`stepm = (C*s)%D` 的累加器在负起点下与真余数的一致性，只找到
`stepm != C*s` 一类反例，与上面的拒绝条件吻合。

### 3.3 边界

- `INT64_MIN/MAX` 作为形参传入 `%5`、`%7`、`%-5`、`/5`、`/ -5`、`%1`、
  `%2`、`%64`：全部与 idiv 参数化参照逐位相同（夹具 `sec_bounds`）。
- `% -1` 刻意不归一化（`INT64_MIN % -1` 的 #DE 边缘维持现有口径）。
- 负除数 `x / -k` 仍走 idiv（需要额外取负，不在本窄口径内）。
- 两个子项**各自单独**编译同一个夹具，stdout 与 stage-0 也逐字节相同
  （only-a `7175f3f1…`、only-b `699216a6…` 源码各编一次验证）——
  证明单独回退任一项都不会带回错值。

## 4. 性能（本机 min-of-5，两趟交替 A/B，`--langs quelmara c`）

基线编译器 = master `f00a341` 源码冷编的 fixed-point 编译器
（md5 `8b5bf64e…`，与主树 `build/qlmc.exe` 相同）；新编译器 =
`p3_p2`（md5 见 §6）。两趟都从同一源码树各编一次。

| 基准 | 基线 A1 | 基线 A2 | 新 B1 | 新 B2 | 结论 |
|---|---|---|---|---|---|
| b62_pred_branch | 16.8 | 16.2 | **8.5** | **8.6** | **−49.4% / −46.9%**（C: 8.8–9.1） |
| b13_collatz | 137.8 | 138.0 | 133.3 | 124.3 | 最优 −8.8%（9-rep 复核 136.3→124.3） |
| b23_lcs | 7.8 | 7.5 | 7.7 | 7.7 | 最优 7.5→7.5，**不退化**（9-rep 复核同值） |
| b79_binary_tree | 925.9 | 908.6 | 923.9 | 910.2 | +0.2%（噪声内，9-rep 未复测） |

**分项贡献**（同一 stage-1 冷编链的四个编译器，两轮）：

| 编译器 | b62 r1/r2 (ms) | b13 r1/r2 (ms) |
|---|---|---|
| 基线 | 15.6 / 15.7 | 136.7 / 137.2 |
| 只有 A（模归纳） | **11.4 / 11.4（−27%）** | 135.9 / 136.0（无变化） |
| 只有 B（零守卫+负模） | **13.0 / 12.9（−17%）** | **124.8 / 124.9（−8.7%）** |
| A+B（最终） | **8.7 / 8.8（−44%）** | 124.3 / 126.9 |

两项都有独立收益，没有"无收益应回退"的子项。b13 的收益来自
`n % 2` 的零守卫消除（与模归纳无关）；b23 的 `%4` 走 `and` 快路径、
新放宽形状对 2 的幂被排除，所以不退化。

噪声：共享开发机，b62 单趟有 ±4% 漂移；结论以两趟 + 交替 + 分项对照为准。
测试期间机器上还有其它 agent 的 qlmc_test 在跑，绝对值仅同表可比。

## 5. 产物 A/B（非匹配产物逐字节不变）

两套编译器（基线 `base_e2` vs 新 `p3_e2`）对同一批夹具各编一次
`--target elf` / `--target arm64`（`tools/dev/product_ab.py` + 补充脚本）：

| 集合 | 夹具 | 逐字节相同 | 两侧同拒 | 差异 |
|---|---|---|---|---|
| 主集合 ELF（bench/speed/quelmara/tests/tests/selfhost/examples） | 482 | **272** | 85 | 125 |
| 主集合 arm64 | 482 | **237** | 245 | **0** |
| 追加 ELF（bench/*、tools/*、tests 子目录、fixtures/**） | 91 | **29** | 43 | 19 |
| **合计 ELF** | **573** | **301** | **128** | **144** |

- **301 个非匹配产物逐字节相同**（>300 判定线），两侧同拒 128 个 rc 也一致。
- 144 个差异**全部可归因**到两个子项：
  - 含**字面量非零除数**的 `/`、`%` 站点（零守卫 + fail 块的 IR/机器码消失）；
  - `% -k` 站点（改走 `% k` 的 DIVC 快路径）；
  - `(i*C+K)%D` 的模归纳命中函数（b62 同形）。
- 144 个差异产物**两两运行**：stdout + rc + 归一化 stderr **144/144 相同**
  （`tests/qlm_stdout_norm.py` / `qlm_diag_norm.py`）。
  其中 `t164_sendall` 首次对比出现 rc 0 vs 3，是夹具固定端口 18094/18095
  的顺序复用问题（两个编译器产物分别运行都稳定 rc=3），非代码差异；
  第二次全量复跑 144/144 相同。
- A64 0 差异：所有新逻辑都在 `_cur_arch() == ARCH_X64` 分支内，或对 A64
  维持 v2.81 窄形状门禁。

## 6. 自举与门禁

**冷编不动点**（`/tmp/sub_c.exe` = stage-0 C 后端的 ELF 编译器，产物全部
在 `/var/tmp/sc2/`；`/tmp` 是 4.9 GB tmpfs 且被其它任务占满，故改用
`/var/tmp`）：

| 链 | 命令 | 结果 |
|---|---|---|
| ELF | `sub_c → p3_e1`；`p3_e1 → p3_e2`；`p3_e2 → p3_e3` | **p3_e2 == p3_e3**，sha256 `95abe7e7ef70f13e72db5c3d2505d9d34c15e1dc4ad34700f3661ed659fb85a5`（1,647,279 B） |
| PE | `sub_c → p3_p1`；`p3_p1 → p3_p2`；`p3_p2 → p3_p3` | **p3_p2 == p3_p3**，sha256 `a486650873b35e728183eff22610f57ff879803ab0fe11d2636557fc84363a3d`（1,622,528 B） |
| 基线对照 | `base_p2 == base_p3` | `b01bda6c…`（ELF `c9fa3512…`） |

`p3_e1`/`p3_p1` 由 stage-0 编出，与 stage2 不同是预期的（后端不同）。

**门禁**（新编译器 `p3_p2`）：

| 门禁 | 结果 |
|---|---|
| `tests/qlmc_test.py --qlmc <p3_p2>` | **通过 714 项 失败 0 项**（含 `scalar_opt_b62like`；PE 产物 + stage-0 差分） |
| `tools/dev/check_docs.py` | PASS（740 个 Markdown） |
| `tools/dev/check_cases.py --strict --max-gap 108` | RATCHET PASS（108 ≤ 108） |
| `tools/dev/check_bad.py` | PASS（107 个负向用例，41 个两侧正文逐字相同） |
| `tools/dev/check_static_words.py` | PASS（std 66 / qlmc 19 个槽） |
| `tools/dev/check_frame_slots.py` | PASS（`parse` 342 槽，余 74） |

`VERSION` 未改（`git diff f00a341 -- VERSION` 为空）。

## 7. 提交与回退

分支 `scalaropt`（基于 `f00a341`，**未合并 master**）：

| commit | 内容 |
|---|---|
| `9db6621` | perf(scalaropt): 归纳变量强度削减 —— 模归纳扩展 `(i*C+K)%D`（含负起点拒绝修正） |
| `4cba962` | perf(scalaropt): 常量除数零守卫消除 + 负模数归一化 |
| `fb4e400` | test(scalaropt): `tests/scalar_opt_b62like.qma` + CASES 注册 |
| 本报告 | docs(scalaropt): docs/reports/SCALAR-OPT-REPORT.md |

两个子项改动的源码 hunk 完全不相交（A 在 `_opt_mod_ind`/`_mod_ind_apply`，
B 在 `_node_const_nonzero`/`_lower_divmod`/`_opt_strength`），可单独
`git revert 4cba962` 或 `git revert 9db6621`；两者各自冷编的编译器都
通过新夹具的 stage-0 差分。
（接手时工作树里的草稿提交 `a8ee4b6` 已拆成上述 4 个可回退提交，
原草稿保留在本地分支 `scalaropt-wip-checkpoint`，没有丢。）

## 8. 未做 / 边界

1. **负除数 `x / -k` 仍 idiv**：`x / -k == -(x / k)` 需要一条取负；本任务
   的窄口径只做 `%` 的负模数归一化，没有扩展 `/`（失败方向安全：不改就是原路径）。
2. **运行期（形参）初值 + `C*s >= D` 不优化**（§3.2 的修正）。这类循环仍
   正确，只是没有加入累加器快路；b62 与绝大多数基准都是常量上界，不受影响。
3. **`const` 名 / 常量传播后的除数保留零守卫**：`_node_const_nonzero` 只认
   字面量节点，不认折叠结果（折叠后由 `_opt_strength` 换 DIVC，但守卫已经
   在 lowering 发过）；多一条不可达守卫只是慢，不会错。要消掉需要在优化期
   证明"这个 vreg 恒为非零常量"，属下一轮。
4. **A64 完全没有启用**两项优化（产物逐字节不变的代价）；如果后续要给
   A64 也做，需要 qemu A/B 并重跑 `run_a64_gates.sh`。
5. `ceil`/更一般的 `i*C`（不喂 `%D`）的强度削减没有做；本任务只覆盖
   b62 的 `(i*C+K)%D` 形状。纯 `acc += i*C` 的循环仍是每轮 imul。
6. 只测了 ELF 计时；PE 只做行为门禁（qlmc_test 全量），未做 Windows 计时。
7. 共享机噪声：绝对值只做同表横向比较（§4 已给两趟与分项数据）。

## 9. 复跑命令

```bash
cd /root/Quelmara/wt-scalaropt
export TMPDIR=/var/tmp TMP=/var/tmp TEMP=/var/tmp   # /tmp 是满的 tmpfs

# 新编译器（固定点 stage2）
/tmp/sub_c.exe build bootstrap/qlmc/qlmc.qma --target elf -o /var/tmp/sc2/e1
chmod +x /var/tmp/sc2/e1
/var/tmp/sc2/e1 build bootstrap/qlmc/qlmc.qma --target elf -o /var/tmp/sc2/e2
chmod +x /var/tmp/sc2/e2
/var/tmp/sc2/e2 build bootstrap/qlmc/qlmc.qma --target elf -o /var/tmp/sc2/e3
sha256sum /var/tmp/sc2/e2 /var/tmp/sc2/e3        # 必须相同

# 基线编译器（f00a341 源码）
git show f00a341:bootstrap/qlmc/qlmc.qma > /var/tmp/sc2/base.qma
/tmp/sub_c.exe build /var/tmp/sc2/base.qma --target elf -o /var/tmp/sc2/b1   # 需 cwd 有 std 可寻址

# 性能（两趟交替）
QLMC=/var/tmp/sc2/base_p2 WINE=$(command -v wine) python3 bench/speed/run.py \
  --langs quelmara c --only b62_pred_branch b13_collatz b23_lcs b79_binary_tree --reps 5
QLMC=/var/tmp/sc2/p3_p2   WINE=$(command -v wine) python3 bench/speed/run.py \
  --langs quelmara c --only b62_pred_branch b13_collatz b23_lcs b79_binary_tree --reps 5

# 产物 A/B（基线 vs 新）
python3 tools/dev/product_ab.py --base /var/tmp/sc2/base_e2 --new /var/tmp/sc2/p3_e2 \
  --targets elf,arm64 \
  --glob 'bench/speed/quelmara/*.qma' --glob 'tests/*.qma' \
  --glob 'tests/selfhost/*.qma' --glob 'examples/*.qma' --jobs 8

# 夹具（stage-0 差分）
python3 tests/qlmc_test.py --qlmc build/qlmc.exe    # 或任意 fixed-point PE 编译器

# 门禁
python3 tools/dev/check_docs.py
python3 tools/dev/check_cases.py --strict --max-gap 108
python3 tools/dev/check_bad.py
python3 tools/dev/check_frame_slots.py
```
