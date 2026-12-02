# v4.179 — 基准的逐项策略表从"写死的 Python 集合"改成可在 `Quelmara.toml` 自定义

- 日期：2026-12-02
- 任务：用户要求"遇到限制性问题时，把它改为可以在配对文件中自定义、
  获得更多自定义槽位、或局部钩子"。本轮收口的是**基准驱动里两张写死的表**。
- 影响面：`bench/speed/run.py`（新增 `[bench.<id>]` 解析 + 决策函数）、
  `Quelmara.toml`（新增说明段）。**编译器零改动。**

## 问题：两张"经验值表"被焊在脚本里

`bench/speed/run.py` 里原来有：

```python
KEEP_BOUNDS_BENCH = set()                                  # 哪些基准强制保留越界检查
NO_BOUNDS_BENCH   = {"b18_insertion", "b72_sort_insert", "b23_lcs"}  # 哪些强制关
```

这两张表都来自**某台机器上的实测**（`docs/perf/ANALYSIS.md` 附录 2：
循环内 ≥2 次 vec 访问的基准关检查稳赚，只有 1 次的会被代码布局效应吃掉）。
问题有三：

1. **换 CPU/微架构就该重测** —— 而写死在脚本里，重测完还得改 Python 再提交；
2. **不透明** —— 看文档的人不知道某个基准为什么和别的口径不一样；
3. `NO_BOUNDS_BENCH` 定义了却**没有任何地方读它**（死表），是个更容易误导的坑。

按用户要求，把它变成配置文件里能写、也能留空的**逐基准槽位**。

## 改动

| 位置 | 改动 |
|---|---|
| `run.py` `_toml_sections()` | 新增：把 toml 解析成 `{section: {key: value}}`（与既有 `_toml_int` 同一套词法，不追求完整 TOML） |
| `run.py` `bench_overrides_from_toml()` | 新增：读 `[bench.<id>]` 段，只认 `bounds = "on"/"off"`，其余值忽略 |
| `run.py` `_bounds_enabled_for()` | 新增：单一决策点，优先级 `--bounds-check` > `[bench.<id>]` > 默认（关） |
| `run.py` 构建循环 | 原来的 `(NO_BOUNDS or b not in KEEP_BOUNDS_BENCH) and not KEEP_BOUNDS_FORCE` 换成 `_bounds_enabled_for(b)` |
| `run.py` 全局量 | 删掉死表 `NO_BOUNDS_BENCH`；`KEEP_BOUNDS_BENCH` 改由配置填充（保留 JSON 字段兼容） |
| `run.py` JSON | `build_options` 新增 `bench_overrides`，记录本轮实际生效的覆盖 |
| `Quelmara.toml` | 新增 `[bench.<id>]` 说明段（注释形式，默认不留实际条目） |
| `docs/05-toolchain.md` | §2.1 表加一行 |

配置写法：

```toml
[bench.b70_lin_search]
bounds = "on"      # 这个基准强制保留越界检查
```

## 必须说清楚的口径

**默认值仍然是"关检查"**。v4.49 起 `KEEP_BOUNDS_BENCH` 就是空集，
所以历史上所有基准构建一直是关检查的（`--no-bounds-check`）。本版
**没有改变默认口径** —— 改了会让 76 项数字整体漂移、与历史 JSON 不可比。
`[build] bounds_check` 也不再隐式打开基准检查（要开就显式
`--bounds-check` 或写 `[bench.<id>] bounds = "on"`）。

优先级（高 → 低）：`--bounds-check` / `--no-bounds-check` > `[bench.<id>]` > 默认关。

## 验证

| 项 | 结果 |
|---|---|
| `python -m unittest tests/test_speed_run.py` | **Ran 25 tests … OK** |
| 空配置 | `bench_overrides_from_toml()` 返回 `{}`；构建命令仍带 `--no-bounds-check` ✅ |
| `[bench.b61_cache_scan] bounds = "on"` | 打印 `[bench] 逐基准覆盖 1 条`；构建命令**不带** `--no-bounds-check` ✅ |
| `--bounds-check` | 构建命令不带 `--no-bounds-check`（强制保留）✅ |
| 非法值 `bounds = "whatever"` | 被忽略，回到默认 ✅ |
| 未知键 / 未知段 | 忽略，不报错 ✅ |
| `python -c ast.parse(run.py)` | 语法 OK |
| 三套门禁 | check_docs / check_names / check_origin 全 PASS |

## 已知边界

- 只支持 `bounds` 一个键。将来要加 `loop_align` / `hoist_dcnt` 的逐基准覆盖，
  在 `bench_overrides_from_toml()` 里加一个键即可，**不用再改决策逻辑**。
- 这是**测量口径**开关，不影响任何编译器产物。
