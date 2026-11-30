# v4.155 — 编译器自身的硬上限改为可配置（帧槽上限 + 堆上限）

- 日期：2026-11-30
- 任务：用户要求"遇到限制性问题时把它改为可以在配套文件中自定义"。
  本版把 qlmc 里两处**硬编码**的资源上限变成可配：
  `Quelmara.toml` 里声明，`bench/speed/run.py` 读出后按命令行参数传给 qlmc。
- 影响面：编译器（stage-1 `qlmc.qma` 的 `_st_units` / `_alloc` / CLI）、
  基准驱动（`bench/speed/run.py`）、配置（`Quelmara.toml`）、文档。

## 背景：帧槽上限 416 是个反复咬人的硬约束

`SLOT_TEMP = 416` 是编译期常量，`_st_units` 一旦超了直接 `exit(2)`：

    qlmc: 局部变量/聚合超出帧（416 个 8 字节槽）

历史上至少三处代码为了不撞它而被迫变形：

| 函数 | 变形 |
|---|---|
| `_emit_ir` | `_emit_csubns` / `_emit_trunc` / `_emit_binop` / `_emit_jcmpi` 都被**抽成独立函数**，因为内联会让 `_emit_ir` 需要 417 个槽（v3.90 CI 红灯） |
| `_lower_builtin` | 同样被迫拆分（注释里写明"贴着 SLOT_TEMP(416)"） |
| `_emit_f64` | 同上 |

用户的要求正好指出这类"硬约束"应该可配 —— 现在可以了。

## 改动

| 位置 | 改动 |
|---|---|
| `SW_SLOTLIM = 7`（新增静态槽） | 存运行期可调的帧槽上限；0 = 用编译期默认 |
| `_slot_limit()`（新增） | 读静态槽并夹到 `[64, MAX_SLOT]`；所有"用 SLOT_TEMP 的地方"改走它 |
| `_st_units` | 上限改查 `_slot_limit()`，报错文案附"可用 --slot-limit 放宽" |
| `_alloc` 的 `tpool` | 由 `MAX_SLOT - SLOT_TEMP` 改为 `MAX_SLOT - _slot_limit()` —— **临时槽池按上限自动收缩**，保证最深槽号仍 <= MAX_SLOT |
| qlmc CLI | 新增 `--slot-limit N`（64..512，越界 exit 2）；`_usage()` 同步 |
| `Quelmara.toml` | `[build]` 新增 `slot_limit = 0` 并注释说明 |
| `tools/stage0/qlm.py` | `DEFAULT_CONFIG["build"]` 补 `slot_limit: 0` |
| `bench/speed/run.py` | 抽出通用 `_toml_int()`；新增 `slot_limit_from_toml()`、`--slot-limit`、全局 `SLOT_LIMIT`，与既有 `--heap-mb` 同一条接线 |

`--heap-mb`（堆上限）本来就可配，本版把它与 `slot_limit` 在文档里并列成
"编译器自身的可调限制"一张表。

## 一个踩到的坑（值得记）

第一版把 `SW_SLOTLIM` 写成 **11**，而 StaticWord 表里 `8..55` 是**泛型模板表**
（`SW_GT_BASE=8`，`GT_STRIDE=4`，`GT_MAX=12`）。11 正好落在第 0 个模板的
第 3 槽（`tname`）上 —— 泛型展开时名字 id 被 slot_limit 覆盖，
**自举不动点当场 FAIL**（stage2 != stage3，体积从 821760 掉到 482304）。

改成空闲的槽 **7** 后恢复。教训与项目里既有的"常量编号撞车"三次事故同类：
**加静态槽/opcode 前必须把整张表列出来核一遍**。已在源码注释里写明区间。

## 验证

| 项 | 结果 |
|---|---|
| 自举不动点（stage2 == stage3） | **PASS**（821760 B 两代逐字节相同） |
| `python tests/qlmc_test.py` | **PASS=136 FAIL=0** |
| `python tools/dev/qlmc_coverage.py` | **PASS：70 / 70** |
| `--slot-limit` 真实生效 | 300/320/340/360/380 都报"超出帧"（qlmc 自己最深函数约 380–400 槽）；400/512 正常编过 |
| `--slot-limit 900` | 正确拒绝：`取值 64..512（得到 900）` |
| 三套文档/命名/原创性门禁 | 全 PASS |

## 已知边界

- 上限仍封顶 `MAX_SLOT = 512`：`_alloc` 的 `baked`/`send` 表按 512 开，
  再大要同步放大这两处，并做栈探测（§7.17 红线是"帧 > 4 KB"）。
- 本机为共享小机，**权威性能数字一律以 CI 的 `bench` job 为准**（v4.152 约定）。
  本版是"把硬约束变成开关"，不改任何生成的机器码（默认 `slot_limit = 0`
  时行为与 v4.154 完全一致）。
