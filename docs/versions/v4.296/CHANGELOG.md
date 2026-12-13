# v4.296 — 扫 `tests/` 顶层差分缺口：修掉一个**静默错译**的分配器区间 bug

- 日期：2026-12-13
- 版本：v4.296
- 任务：`cases_cover` 报告 **120 条**未覆盖的可差分夹具，本版扫 6 条
  （纯计算优先：map/str/vec/math/set+deque/utf8）。
- 影响面：`bootstrap/qlmc/qlmc.qma`（`_rebuild_temp_ends` 区间起点）、
  `tests/selfhost/s98_interval_hoist.qma`（新夹具）、
  `tests/qlmc_test.py`（CASES +4）、本 CHANGELOG。

## 一、扫描结果（6 条，四格 `diff_sweep` 复验）

| 夹具 | 四格 | 判定 |
|---|---|---|
| `t64_math` | PE DIFF（ELF 是已知 f64 缺口） | **真 bug（已修，见 §二）** —— 其 stdout 含**墙钟时间戳**（`cases_cover` 已标"输出不确定"），所以不能直接进 CASES；由新夹具 `s98` 钉住 |
| `t40_mem` | PE+ELF 都 rc=1、stdout 空（`assert failed: free list reuse`） | **已知设计差异**：qlmc 分配器是 bump（`mem_free` 是 no-op，§7.20），夹具断言"释放后复用同一块"必然失败。不修、登记 |
| `t22_map` | qlmc 编不过：`line 153: 期望表达式` | **能力缺口**：`arena { ... }` 块 qlmc 未实现（子集限制）。不修、登记 |
| `t27_str` | PE OK + ELF OK | **干净** → 注册 CASES |
| `t34_vec` | PE OK + ELF OK | **干净** → 注册 CASES |
| `t75_utf8` | PE OK + ELF OK | **干净** → 注册 CASES |

⇒ `cases_cover` 缺口 **120 → 118**（3 条干净夹具 + 1 条新夹具）。

## 二、真 bug：分配器活跃区间起点没有"往前扩"→ 静默算错

### 现象与最小复现

`t64_math` 的日志时间戳把 **月份 12 打成 `b2`**：`2026-b2-13`。
（年份/日/时/分/秒全对，只有月份十位错 —— 不是格式化，是值被写脏。）

最小复现（纯计算、无时间、无随机，`m` 必须来自运行期值以避开常量折叠）：

```quelmara
fn f3(m: int) -> int { return ((48 + m / 10) << 40) | ((48 + m % 10) << 48) }
// m = 12：stage-0 = 14127624905293824
//         qlmc(改前) = 14181500975054848  ← 多出 49<<40
```

差值是 **49<<40**，即 `(48 + m/10) << 40` 这一项被**重复计入一次**。

### 根因（两道工序相加）

1. **`_opt_mod_fuse` 把定义提前**：`m % 10` 被融化成
   `MOV qdst, qnew`，插到 `DIVC/BINI/SUB` 三连的第 4 条（IR[6]），
   而 `qdst`（原 DIV 的结果）在 IR 里的定义位置本来是 IR[11]。
2. **`_rebuild_temp_ends` 只允许区间起点"往后"（收缩），不允许"往前"（扩大）**：
   条件写的是 `pos.get(v) >= fc.vstart.get(v)`。而 `_vnew` 初始化
   `vstart = len(fc.ir)`（**创建时的末尾**）。定义被提前到 6 之后，
   `pos=6 < vstart=11` → 收缩分支被跳过 → **区间仍从 11 开始**。

于是分配器认为 `v12`（`m/10` 的副本）"IR[11] 才活跃"，就把 **R9** 提前
分给了 IR[7] 的 `CONST v8, 48`；真正的 `MOV v12, v16` 在 IR[6] 写进 R9
的值被覆盖。反汇编实锤（f3 的代码）：

```asm
mov r9d, 0x30          ; 48
add r9, r11            ; r9 = 48 + (m%10)   ← 提前踩掉 m/10
mov r10, r9
shl r10, 0x30          ; (48+m%10)<<48
mov r11d, 0x30
add r11, r9            ; ← 本应是 (m/10)，却用了被踩后的 r9
shl r9, 0x28           ; 于是 (96+m%10)<<40 —— 多算 48<<40
```

IR 里 `v12` 的 `vstart` 打印出来正是 **11**（真实定义点 6），而 `v8` 是 [7,8]，
两个区间看似不重叠 —— 分配器没有错，错的是**区间输入**。

### 修法（`_rebuild_temp_ends`）

单定义 + 单块 + 非 pinned + 非聚合/非 f64 的标量临时值，活跃区间就是
**[定义点, 最后读]**，与"这个 vreg 是 lowering 建的还是优化器插的"无关：

```diff
         if fc.vpin.get(v) == 0 && defs.get(v) == 1 && block.get(v) >= 0 &&
            _ty_is_agg(fc.vty.get(v)) == 0 && fc.vty.get(v) != TY_F64 &&
-           pos.get(v) >= fc.vstart.get(v) {
+           pos.get(v) >= 0 {
             fc.vstart.set(v, pos.get(v))
             fc.vend.set(v, en)
         }
```

安全性：把起点**往前**扩只会让区间变大（分配更保守），不可能漏掉真实使用；
多定义 / 跨块 / use-before-def 的 vreg 本来就走 `block=-2` 分支不接受收缩。
（`_opt_licm` / `_opt_mod_fuse` 里那些"显式写 vstart"的补丁保留 —— 它们现在
只是冗余保险，不是必需。）

### 验证

* 最小复现 f3：改后 = stage-0 ✅（改前多 `49<<40`）；
* `t64_math` PE：月份恢复 `2026-12-13`（该夹具 stdout 含墙钟时间戳，不作 CASES）；
* **新夹具 `tests/selfhost/s98_interval_hoist.qma`**：同形状表达式（`pack`/`stamp`，
  `m` 从堆取以避开常量折叠）+ 多组 m（0/7/12/99/123/10 的倍数）+ 月份字节断言。
  **改前 cold qlmc → `assert failed: pack 区间起点`（rc=1）；改后 → `interval hoist ok`**；
  PE + ELF 两格与 stage-0 逐字节一致（`s98` 不需要 `elf_diff` KNOWN_RED）。
* `tests/selfhost/*.qma` 全量四格（修复版）：**仅 3 条已知项**
  （`s22_f64print` ELF f64 缺口、`s83_tcp_connect_fail` ELF 无网络、
  `s42_aggeq` **设计上不是差分用例** —— 它钉的是"stage-0 聚合判等本身错"的正确语义，
  见该夹具头注释与 `run_win_tests.py::case_aggeq`），**没有新增回归**。

### 配套说明 A：改前必红证据（**存档**）

这是这条 bug **唯一**的"改前"证据，必须留档（改后同形状就复现不到了）：

```bash
# 改前编译器 = 本版第一次 cold build 的产物（修复前源码）
#   build/impl/qlmc.exe  md5 88f53717389aac7785d2751963643c91
$ wine build/impl/qlmc.exe build tests/selfhost/s98_interval_hoist.qma -o /tmp/s98_pre.exe
$ wine /tmp/s98_pre.exe
assert failed: pack 区间起点
rc=1
```
（同一夹具：stage-0 → `interval hoist ok`、rc=0；修复版 → `interval hoist ok`、rc=0。）

最小复现（纯计算；`m=12`，运行期值）：

| 编译器 | `((48 + m/10) << 40) | ((48 + m%10) << 48)` |
|---|---|
| stage-0 | `14127624905293824` |
| **qlmc 改前** | **`14181500975054848`**（多 `49<<40`） |
| qlmc 改后 | `14127624905293824` ✅ |

### 配套说明 B：`t64_math` 为什么不能直接进 CASES

`t64_math` 的 stdout 里带 **墙钟时间戳**（`std/log` 的 `[ERROR] 2026-..-..T..:..:..mmm+00:00`），
同一侧连跑两次输出就不同：
- `cases_cover.py` 因此把它判为 **"输出不确定"**（本版 228 个里共 **8 个**这类夹具，
  与 v4.284 记录的 8 个一致）；
- `diff_sweep` 的 PE 格报"不同"也只是时间戳，**不是语义分叉**；
- 差分门禁 `CASES` 要求"两侧输出逐字节相同"，把它塞进去只会随机红。

⇒ 正确做法 = **另外造确定性夹具**：`s98_interval_hoist` 用同一形状但**固定输入**
（`m` 来自堆读，避免常量折叠；年/月/日固定），断言期望常量 —— 它承担了
"把这条 bug 钉死"的职责，`t64_math` 只作为**发现源**记录在案。

**手法备注（lead 点名）**：`t64_math` 的验证方式是"把时间戳归一化成 `<TS>` 后
再与 stage-0 逐字节比" —— 归一化从"处理噪声"升级成了"验证工具"：
先归一化掉实现定义/不确定字段，剩下的任何差异就是真差异。这条已同步写进
本 CHANGELOG §三 与 handoff 建议。

### 配套说明 C：`--check-opt` 扩到 `vstart` —— 评估结论：**本版不做，v4.297 做**

* **能不能做**：能。`_rebuild_temp_ends` 已经用"扫描 IR 得 `defs/pos/last/block`"
  的方式维护区间；只要把这段扫描抽成可复用的 helper，就能在 `_alloc` 入口
  做一次**独立重算 vs 维护值**的对比：
  对每个 vreg 用与收缩分支**同一判据**（`vpin==0`、单定义、单块、非聚合、
  非 f64）算出 `[def_pos, last_read]`，断言 `vstart==def_pos && vend==en`，
  不一致就打印 + `exit(2)`。
* **为什么本版不做**：① 本版收口只剩冷编+全量验收窗口，加自检要**再改编译器
  源码并再冷编一次**（~5 min），而这段扫描与 `_rebuild_temp_ends` 共用判据，
  改它有把"区间维护"本身改坏的风险；② 它不是本次 bug 的修复前提（修复是
  一行条件，自检只是"下次更早发现"的保险）。
* **风险/收益**：收益明确 —— 这类"区间输入错、分配器本身不报错"的 bug 会
  从"静默错值"变成"编译期红"；成本是 `--check-opt` 模式下每函数多一次
  O(IR+vregs) 扫描（正常路径零成本，因为只在自检开关下跑）。
* **落地方式（v4.297 建议）**：与 v4.287 的 `_opt_check_use` 对偶，
  新增 `_opt_check_vstart(fc)`（不塞进 `_locate_use` 那种热路径），
  在 `_alloc(fc, ...)` 之后、`_emit_fn` 之前调用；判据写进注释并注明
  "与 `_rebuild_temp_ends` 的收缩分支必须同步修改"。

## 三、教训

* **"优化器把定义提前"必须同步 `vstart`** —— 本版之前只有 `_opt_licm` 等
  少数 pass 手工写；`_opt_mod_fuse` 漏了 `qdst`。根本修法是让
  `_rebuild_temp_ends` **从最终 IR 重算**区间（本版做的），而不是继续
  靠每个 pass 记得补。**"让不变量由数据推导，而不是靠纪律维持"** ——
  与 v4.279 的"同一判据多处出现必须抽函数"同族。
* `_vnew` 的 `vstart = len(fc.ir)` 是**乐观假设**（"定义马上就来"）。
  一旦有 pass 把 def 往前挪，这个假设就破了；所以区间重建必须
  允许双向修正。
* **`cases_cover` 的清单是候选不是结论**：本批 6 条里只有 1 条是真 bug，
  2 条是设计差异/能力缺口，3 条干净 —— 四格复验 + 归一化（这里还要
  排除墙钟输出）一条都不能省。
* **这是"优化 pass 破坏 pass 外部不变量"的第 4 个实例**（lead 归档）：
  v4.285 `use` 减错 / v4.287 `_opt_copy_f64` 过计数 / v4.296 `vstart` 没提前 /
  `_opt_copy` 被证伪的同族。共同形态：**pass 改了 IR，但 IR 之外的派生表
  （`use`/`ndef`/`vstart`/`temp_ends`）没有同步**。

### 检查清单（每次动 IR 必须逐项过）

> 每次 `_ir_insert` / 移动定义 / 改写消费者之后，逐项确认
> **`use`、`ndef`、`vstart`、`temp_ends`** 是否需要同步。
>
> * `use` / `ndef`：目前有 `--check-opt` 自检（`_opt_check_use`，只覆盖这两张）。
> * `vstart` / `temp_ends`：**没有自检**。v4.296 就是这里漏的。
>   可评估的加强方向：在 `_alloc` 入口（`_rebuild_temp_ends` 之后）做一个
>   **"重扫描真实区间 vs 维护值"的一致性自检**（调试开关，只在 `--check-opt`
>   或 CI 开启时跑）—— 即用 `_temp_touched` + IR 扫描独立算一遍
>   `[def_pos, last_read]`，与 `vstart/vend` 对比，不一致就打印并 `exit(2)`。
>   这能把 v4.296 这类"区间输入错但分配器本身没报错"的 bug 变成**编译期红**。

## 四、验收

| 项 | 结果 |
|---|---|
| **改前必红** | `s98_interval_hoist`：改前 cold qlmc（`88f53717…`）→ `assert failed: pack 区间起点`、rc=1；最小复现 f3 与 stage-0 差 `49<<40` |
| **改后绿** | `s98`：`interval hoist ok`、rc=0；**PE + ELF 两格与 stage-0 逐字节一致**（无需 `elf_diff` KNOWN_RED） |
| `t64_math`（触发源，非 CASES） | 归一化墙钟时间戳后与 stage-0 **逐字节相同**（月份恢复 `2026-12-13`；该夹具 stdout 含时间戳 → `cases_cover` 标"输出不确定"，不作差分用例） |
| 冒烟（规则） | `m.set("a"+"b",7); m.has("ab")` → `true`；`s94_zero_copy_len` → `zero/copy len ok` |
| 冷编（stage-0 → qlmc，修复版） | **RC=0，297.59 s，MAXRSS 535160 KB**，md5 **`a484cd3417897b668ff18418f91ac6b7`**（与上一次修复版冷编 309.12 s 那次**逐字节相同**，说明该源码下冷编确定） |
| `qlmc_test.py --qlmc` | **PASS=272 FAIL=0**（基线 264 + 本版新增 4 条 ×2 = 272） |
| `std/**/*.qma -lib` | **70/70**（`std/park_linux` 平台性不计分母） |
| `tests/selfhost/s*.qma` 全编 | **93 个，92 编过**；仅 `s50_syscall` 平台性拒绝（基线行为） |
| `tests/selfhost/*.qma` 全量四格（修复版） | 仅 3 条**已知项**：`s22_f64print`（ELF f64 缺口）、`s83_tcp_connect_fail`（ELF 无网络）、`s42_aggeq`（**设计上非差分**，stage-0 聚合判等本身错）；**无新增回归** |
| `parallel_j4_gate --runs 60` | **PASS 60/60**（用修复版 stage-1 自举出 stage-2 后跑；`-j4` 产物必须 == `-j1`） |
| `bootstrap_test.py --strict` | **PASS（RC=0）**：stage-1 **297.7 s**；stage-2 **6.6 s / 1063936 B**；**[2] 92/92 组产物逐字节一致**（1 组平台跳过：`s50_syscall`）；[2.5] 错误路径 rc=2；**[3] 不动点 PASS**（8.5 s） |
| 文本门禁 | `check_names` / `check_origin` / `check_cases --strict` **PASS**；`check_docs` 仅红"版本号同源"（VERSION 4.294.0 vs 本目录 v4.296，按口径本分支不动 VERSION，合并时主树对齐） |

## 五、下一轮冷编窗口恢复后要跑的命令（按序）

```bash
cd /root/Quelmara/wt-v4296
export WINEDEBUG=-all
# 0) 确认没有别人的冷编在跑
pgrep -f 'qlm_cli[.]py build bootstrap/qlmc/qlmc[.]qma'   # 必须为空
# 1) 冷编修复版（~5 min）
QLM_NO_CACHE=1 python3 tools/stage0/qlm_cli.py build \
    bootstrap/qlmc/qlmc.qma --target win -o build/impl/qlmc.exe
# 2) 冒烟
printf 'fn main() {\n  let mut m = map[str]int.new(16)\n  m.set("a" + "b", 7)\n  print(m.has("ab"))\n}\n' > /tmp/sm1.qma
wine build/impl/qlmc.exe build /tmp/sm1.qma -o /tmp/sm1.exe && wine /tmp/sm1.exe   # true
wine build/impl/qlmc.exe build tests/selfhost/s94_zero_copy_len.qma -o /tmp/s94.exe && wine /tmp/s94.exe
# 3) 全量差分 + 自举 + P0 门禁
python3 tests/qlmc_test.py --qlmc build/impl/qlmc.exe          # 期望 PASS=272 FAIL=0
python3 -u tests/bootstrap_test.py --strict                     # stage-2/[2]/[2.5]/[3]
python3 tests/parallel_j4_gate.py --runs 60 --stage2 build/bootstrap/stage2.exe
# 4) 文本门禁
python3 tools/dev/check_names.py
python3 tools/dev/check_origin.py
python3 tools/dev/check_cases.py --strict
python3 tools/dev/check_docs.py
```

## 文件

- `bootstrap/qlmc/qlmc.qma`（`_rebuild_temp_ends` 区间起点条件 + 注释）
- `tests/selfhost/s98_interval_hoist.qma`（新夹具）
- `tests/qlmc_test.py`（CASES：`interval_hoist` / `t27_str` / `t34_vec` / `t75_utf8`）
