# v4.284 — `tests/` 顶层 228 个纳入差分覆盖：工具 + 首批注册

- 日期：2026-12-12
- 版本：v4.284
- 任务：补结构性缺口 —— `tests/` 根目录那 228 个 `.qma` **从来没有和 qlmc
  对拍过**；这是 v4.279（`\r` 转义）/ v4.280（`OP_CSUBNS` 溢出退化）/
  `t129_ds` 三条真分叉能藏十几个版本的原因。
- 影响面：`tools/dev/diff_sweep.py`（+`--recursive`）、新增
  `tools/dev/cases_cover.py`、`tests/qlmc_test.py`（`CASES` 末尾追加 3 条）、
  本 CHANGELOG。

## 为什么是"工具 + 清单"，不是把 228 个塞进 `CASES`

228 个里**大多数**用 qlmc 不支持的 S2/S3 特性（实测：65 个子集边界 = 至少
一侧编不过），塞进 `CASES` 只会得到一堆 SKIP，还会把真正的差分信号淹掉。
所以本版做三件事：

1. `diff_sweep.py` 能扫 `tests/` 顶层（改 `--dir` 语义：**默认只扫顶层**，
   新增 `--recursive` 才进子目录 —— 不改默认行为，默认仍扫 `tests/selfhost/s*.qma`）；
2. 新增 `tools/dev/cases_cover.py`：算出**可差分清单**（两侧可编 + 输出确定
   + 跨编译器一致）并和 `CASES` 比对，输出**未覆盖清单 + 计数**，
   `--max-gap N` 供 CI 卡上限（防止清单无限增长）；
3. 把**已修但没进门禁**的三条真分叉注册进 `CASES`。

## 1) `diff_sweep.py`：`--dir` 默认只扫顶层，新增 `--recursive`

```bash
# tests/ 根目录 228 个（只扫顶层，不进 selfhost/ —— 那批由 CASES 管）
python3 tools/dev/diff_sweep.py --dir tests

# 递归（tests/ 全部 418 个 .qma，含 selfhost）
python3 tools/dev/diff_sweep.py --dir tests --recursive

# 默认行为不变：tests/selfhost/s*.qma
python3 tools/dev/diff_sweep.py
```

实测：`--dir tests --list` = **228**；默认 `--list` = 87（selfhost*s）；
`--dir tests --recursive --list` = 418。

## 2) 新工具 `tools/dev/cases_cover.py`

### 判据（逐文件，全部满足才算「可差分」）

1. **两侧都能编**：stage-0（`--target win`）与 qlmc 各编一次；
2. **输出确定性**：同一侧产物**跑两次**，stdout 逐字节相同且 rc 相同（两侧都要满足）；
3. **跨编译器一致**：stage-0 与 qlmc 产物的 stdout + rc 相同。

「已覆盖」只认 `tests/qlmc_test.py` 的 `CASES` —— 那是唯一把 stage-0 与
qlmc **放在一起逐字节对拍**的用例表。**只被 stage-0 门禁引用不算覆盖**
（`run_win_tests.py` 的 `case_selfcheck_to`、`run_native_tests.sh` 等对 qlmc
是盲区 —— 与 `check_cases.py` 的 WARN 档同一条纪律）。

### 在 HEAD 上的实测结果（228 个文件，`-j4 --timeout 8 --retry 1`）

| 分类 | 数量 |
|---|---|
| **可差分**（两侧可编 + 输出确定 + 跨编译器一致） | **141** |
| ⚠ 跨编译器不一致（真分叉候选，先用 `diff_sweep` 定位） | **10** |
| 子集边界（至少一侧编不过 —— qlmc 的 S2/S3 缺口） | 65 |
| 超时/常驻（需要服务器/交互） | 4 |
| 输出不确定（计时/随机等） | 8 |
| **已登记进差分门禁** | **26 / 141** |
| **未覆盖的可差分文件** | **115 条** |

覆盖口径（工具首次量化）：`tests/` 顶层 141 条可差分里，历史上因其他原因
碰巧登记在 `CASES` 的有 23 条（`s_inline`/`s_load_hoist`/`s_nonneg_sound`/
`t194`~`t203`/`t49`/`t85` 等），**本版新增 3 条** → **26 条**；
未覆盖从 **118 → 115**。

**下一批候选的生成命令**（这就是"留待后续"的清单，直接贴给下一位）：

```bash
# 1) 列表：未覆盖的可差分文件（当前 115 条）
python3 tools/dev/cases_cover.py --qlmc build/qlmc.exe -j 4

# 2) 挑一条用四格对拍确认（改一个，注册一个）
python3 tools/dev/diff_sweep.py --dir tests --only t1.qma --qlmc build/qlmc.exe

# 3) CI 若要卡"缺口上限"（比如锁死不许超过 115）
python3 tools/dev/cases_cover.py --qlmc build/qlmc.exe -j 4 --max-gap 115
```

> 说明：本工具默认**不 FAIL**（115 条缺口是现状，不是红）；只有显式
> `--max-gap N` 且缺口 > N 才退 1。CI 是否接线由 lead 定。

### ⚠ 10 条跨编译器不一致的分类（本版不修，登记）

| 文件 | 性质 |
|---|---|
| `t40_mem` / `t41_mem_lib` | **已知设计差异**：qlmc 的分配器是 bump（`mem_free` 不回收，§7.20 已登记），stage-0 是 free-list → 这两条断言"复用"的夹具在 qlmc 上按设计过不了 |
| `t192_qlmc_udp_send` / `t193_qlmc_udp6_send` | 输出里打印 **socket 句柄值**（`opened=48` vs `opened=80`），实现定义，不是语义分叉 |
| `win_assert` | Windows 断言输出格式（平台专属夹具） |
| `t110_session` / `t127_kv` / `t132_timer` / `t165_recvtimeout` / `t167_sendtimeout` | **待定位**：qlmc 侧 assert 失败（如 `t110`：`assert failed: 读 a.user`），`diff_sweep` 复跑 `t110_session` 在 **PE 与 ELF 都是 DIFF** → 真分叉候选，建议下一批处理 |

## 3) 首批注册：`t44_str` / `t46_json` / `t129_ds`

这三条是 v4.279/v4.280 修好的**真分叉**，但修完仍不在任何差分门禁里
（等于白修）—— 与 `s51_fs`/`s57_parfor`/`s90_enum_ret` 是同一条失败形态。
已追加到 `CASES` 末尾：

| case | 夹具 | 钉住的修复 |
|---|---|---|
| `t44_str` | `tests/t44_str.qma` | v4.279 字符串转义表（`\r` 等 7 项） |
| `t46_json` | `tests/t46_json.qma` | v4.279 的 `\r`/`\f`（JSON 空白判定路径） |
| `t129_ds` | `tests/t129_ds.qma` | v4.280 `OP_CSUBNS` 累加器溢出退化（扩容后升序） |

## 验证

| 判据 | 结果 |
|---|---|
| `tests/qlmc_test.py --qlmc <HEAD 编译器>` | **PASS=252 FAIL=0**。三条新 case 各贡献 2 条 PASS（PE 校验 + 与 stage-0 逐字节相同），共 +6。**说明**：HEAD 当前基线是 **246**（不是 242 —— HEAD 已含 v4.279/v4.280 新增的 `str_escapes`/`csubns_spill` 两条夹具，基线又 +4），246 + 6 = **252** |
| 三条夹具四格 | `diff_sweep --dir tests --only t44_str --only t46_json --only t129_ds` → **PE/ELF 四格全 OK**（零分叉） |
| 新工具在当前 HEAD | `cases_cover.py --qlmc build/impl/qlmc_head.exe -j4` → **RC=0**，输出上表清单（228 判定、141 可差分、115 未覆盖） |
| `diff_sweep` 新用法 | `--dir tests --list` = 228；`--recursive` = 418；对 `t110_session` 四格复跑 → PE/ELF **双 DIFF**（工具确实能抓） |
| `check_cases.py --strict` | **PASS**（差分档覆盖 87/87） |
| 文本门禁 | `check_names` PASS、`check_origin` PASS；`check_docs` 仅红"版本号同源"（VERSION 4.282.0 vs 新目录 v4.284，按口径未动 VERSION，合并时由 lead 一起 bump） |

## 关于 `bench/`（32 个）：本版不碰，只记一句

`bench/` **不适合 stdout 差分**：28/32 打的是计时数字，输出天然不确定
（本工具会把它们判成"输出不确定"）。要扫 `bench/` 必须用
`bench/speed/run.py` 的**校验和**机制：

```bash
QLMC=$PWD/build/qlmc.exe python3 bench/speed/run.py \
    --langs quelmara c --only <id> --reps 5
```

## 教训

1. **"夹具存在" ≠ "进门禁"**：v4.254（`s51_fs`）、v4.255（`s57_parfor`）、
   v4.278（`s90_enum_ret`）和本版的 `t44_str`/`t46_json`/`t129_ds` 是同一形状 ——
   夹具写好了、修好了，但没进任何**两侧对拍**的门禁，缺陷照样复发。
2. **覆盖要可度量**：靠"记得注册"是留不住覆盖率的。本版把缺口变成
   **工具能算的数字**（141 可差分 / 26 已覆盖 / 115 未覆盖），并支持
   `--max-gap` 让 CI 卡上限 —— 下限会随着后续版本收紧。
3. **"可差分"必须先过确定性**：口径是"两侧可编 + 同产物跑两次一致 +
   跨编译器一致"，否则注册进 `CASES` 的就是随机红。

## 文件

- `tools/dev/diff_sweep.py`（`--dir` 顶层语义 + `--recursive`）
- `tools/dev/cases_cover.py`（新增）
- `tests/qlmc_test.py`（`CASES` 末尾追加 `t44_str` / `t46_json` / `t129_ds`）
