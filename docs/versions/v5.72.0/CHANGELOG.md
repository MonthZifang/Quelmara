# v5.72.0 CHANGELOG —— stage-0 展开器提前出口崩溃 + 门禁盲区修正 + LICM 退出决策

> 日期：2026-12-21　基线：v5.71.0 → 本版 `VERSION` = **5.72.0**

## 一、版本定位

本版修 2 条真缺陷（**stage-0 展开器对"体内含提前出口的循环"生成悬空跳转 → 编译期
`KeyError`**、`cstr_read` 上界两侧不同口径），修正 1 处**门禁口径缺陷**
（`check_bad` 只剥一层 CLI 前缀，把本来就同文的诊断判成不同文），并做出一个重要
**性能决策**：`_loadhoist_*`（`LOADD` 基址外提）对真实语料**没有杠杆**，性能投入应当转出。
**性能收益：0。**

## 二、缺陷修复

| # | 缺陷 | 修前 | 修后 |
|---|---|---|---|
| DH1 | **stage-0 循环展开器对"副本里的提前出口标签不在重建段内"生成悬空跳转** | `tests/cstr_read_bound` 一类形状在 stage-0 上 **rc=1 + `KeyError: 'main.cstrd.5.u1'`**（编译期崩溃）；另一种情形**静默少跑最多 3 次** | 保守闸 `_drop_unrenamed_exits`：候选里只要有一条提前出口就**放弃这次展开**（不展开只有性能损失，语义严格不变）。修后 `rc=0` + 产物 `rc=7` + `stdout "alloc ok"` |
| DH2 | `cstr_read` 上界两侧不同口径 | stage-0 产物扫 64 MiB 无 NUL → `rc=0`（无上界）；qlmc → `rc=7` | stage-0 补 `CSTR_READ_MAX = 67108864` / `CSTR_READ_EXIT = 7`，与 qlmc 同码同指纹；两侧 `rc=7` + `stdout "alloc ok"` |

DH1 的关键数字（全量 A/B，483 个 `.qma`，stage-0 `--target native`）：
编得过 **446 → 447**、**0 回归**、产物 md5 相同 430 / 不同 16（16 个全部是"基线崩溃中断
→ 闸后正常展开"的效应）。**闸的代价**：基线展开接受 2 次 → 闸后 75 次、闸后放弃 10 次
（基线那 2 次里 1 次正是编不过的那条）—— **没有一次是基线成功且正确的展开被牺牲**。
另记一条隐形陷阱：`marks` 必须在 `_apply_rename` **之前**取证（改名会消费 `__renameset__`，
第一版闸就这样失效），已写进代码注释 + `07-gaps.md` §7.89。

## 三、门禁盲区修正（不是"改出口"，而是改口径）

分类了 **85 处**编译期诊断出口（`_fail` 77 + `qlmc: line` 8）：语法错 74 / stage-0 更宽松 3 /
平台词法 4 / **已对齐 14**。结论：**77 处 `_fail` 没有一处能靠"改出口"进两侧同文**
（stage-0 的对应机制是 `Parser.eat()` 的统一 `line N: 期望 {X}，得到 {Y}`），
所以**编译器零改动**。

真正修的是门禁口径：`check_bad.norm()` 与 `qlmc_test.neg_msg_body()` 现在按**显式白名单
循环剥离到稳定**（不用宽松正则、剥完断言不残留前缀、两侧 ast 对拍）。
收益是实测的 —— **`NEGATIVE_BOTH_SIDES` 46 → 55（+9）**：
`substr_utf8_cut`（v4.323 就有、**从来没登记过**）+ 3 个带列号的新词法夹具 +
**5 条被旧口径藏起来的**（`scope_leak_*` ×3、`type_annot_*` ×2）。
`check_parse_diag_prefix --strict` 的三条不变量（生产出口棘轮只减不增 / 分类表不重不漏 /
已对齐出口形态不得漂移）**rc=0**、`--self-test 11/11`，已接进 `gate_all` **aux 第 12 项**。

## 四、性能决策：`_loadhoist_*` 退出投资

按 v5.70 纪律先做入口判据统计（**误杀数 = 0**，两种口径都是 0），因此**不写 pass**。
三个数字钉死了这条路径：

| 指标 | 值 |
|---|---|
| `_opt_load_hoist` 执行次数 | **6637 次 / 369 文件**（pass 不是死代码） |
| `_loadhoist_base_ok` 被调用 | **197 次 / 3 文件**（bench 78 项 **一个都没进**） |
| `HOIST base` 命中 | **0 条** |
| `callish` 循环级否决 | **1,228,032 次 / 369 文件**，其中 `_ff_cold_at` 放行 **0 次** |

**判断句**：`_loadhoist_*` 对真实语料没有杠杆，即使把 `q>d` 修到完美、把 CFG 建起来，
`HOIST base` 仍然是 0 —— 挡在前面的是 `callish` 的 `MEMCPYN` 一票否决与 `memsafe` 的 vec
头块写，修法都要求别名分析 + 扩容证明。**不要通过放宽 `callish` 打开入口，那是把正确性交出去**；
`memsafe` 对 vec 头块写的拒绝是**正确的**（b37 是 `vec[map[str]int]` + `push`）。
建议转向：`_opt_cse` 的 `LOADX` 口径、`b69/b89` 的帧槽问题。

另交付一份**插桩规约**（`docs/reports/LICM-R7-REPORT.md` §10，后续每轮派活直接引用）：
S1 探针 helper 不带循环 / S2 计数用 `atomic_add` 而非 `mem_*` 自增 / S3 不在优化期用
`now_ns()` 计时 / S4 只信"只差一个开关常量"的双编译器墙钟差分 / S5 事后用未插桩编译器复核。
其中 S3 来自一次**实测假数据**：某文件报 `hoist=8397 ms` 而整体编译只有 636 ms（1319%）。

## 五、门禁与三端

### 5.1 主门禁（`tools/dev/gate_all.py`，编译器 md5 `79e867f8`）

- `gate_all`：**26 PASS / 0 FAIL / 0 SKIP**（main 8 / aux 12 / feat 6 —— aux 因本版
  接进 `check_parse_diag_prefix` 而由 11 项增加到 12 项，主门禁 8 项不变）。
- `qlmc_test` 全量：**947 通过 / 0 失败**（净增 `cstr_read` 上界 2 条 + DH1 2 条 + 本轮
  新增的两侧同文登记）。
- `check_bad`：**118 夹具 / 55 两侧同文 / 0 单侧分叉**（v5.71.0 是 46 两侧同文）。
- 轻门禁：check_docs（882 md）/ check_cases（**RATCHET PASS 108≤108，基线未动**）/
  check_static_words（128 槽）/ backlog_gen --check / check_sp_timeout /
  check_parse_diag_prefix --strict 全 PASS。

### 5.2 自举与三端

- 自举：**`w1 == w2 == w3 == 79e867f8`**（2,051,072 B）。
- A64 12 级：**12 PASS / 0 FAIL / 0 SKIP**（128.45s）。
- A64 执行级 sweep：**DIFF=0**（退出码 0，无分叉）。
- `elf_diff`：361/361、0 FAIL（subagent 实测）。
- `cstr_read_bound` / `dh1_break_unroll`：stage-0 native 与 qlmc ELF 都 `stdout="alloc ok\n"`
  + `rc=7`，逐字节一致。

### 5.3 性能回归门禁

- **PASS**：`total=78 ok=70 improved=5 suspect=1 fail=0 retested=1 size_fail=0`；
  中位 **1.038×**、几何 **1.038×**；**真实回归 0 项**。


## 六、已知问题

1. 性能收益仍为 0；b37/b89 的真实缺口（别名分析、帧槽、callee-saved 耗尽）均需独立一轮。
2. DH1 的**更优修法**（给每份副本补自己的出口 label，让含提前出口的循环也能展开）未做。
3. `read_text` 4 MiB 是历史条目（v4.297 起已是 `lseek` + 循环读、无固定上限），本轮未改，
   下一轮补"不可 seek 输入 fail-fast"判据。
4. `vec.new(1<<40)` 的 `n*8` 乘法溢出路径未量（与 D5 同族）。
5. D6 `.pdata/.xdata` 维持方案级。
