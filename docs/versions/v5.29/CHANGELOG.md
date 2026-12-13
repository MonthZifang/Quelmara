# v5.29 — 清单第三批 12 项：**qlmc 落地两个语言特性** + 修掉 master 一个隐藏红

- 日期：2026-12-14

## 一、两个真的语言特性（不是夹具工作）

### ① 顶层 `test "名字" {}` 块（B015 / B042）

**qlmc 现在支持 SPEC §8 的顶层测试块**：
- token 层改写为 `fn __test_N` + 合成 `main`
- **与 stage-0 的 `with_test_runner` 同口径**
- 自带 `main` 时按 stage-0 语义替换
- `import` 模块**只剥块**

解锁 `tests/selftest.qma` + `tests/t119_doc.qma` 两个夹具的四格一致。

### ② `slice_of` 零拷贝内建（B016）

- 只支持**定长数组变量**，长度取编译期值
- **委托独立函数**，守住 `_lower_builtin` 的 416 槽预算

解锁 `tests/slice_bounds.qma`（rc=1 两侧同文）。

## 二、🔴 修掉 master 上一个隐藏红

> **B014 的 `CASES` 注册被 v5.27 判据作废**（stage-0 按设计拒绝裸 `return`）。
> **不移除的话 master 的 `qlmc_test` 本来 `FAIL=1`。**

已把它移出 `CASES`，证据改指 `tests/test_qlmc_tail.py`。

**这是"合并进来的红"** —— v5.27 加返回类型检查时，没有回头检查"已有 CASES 里有没有被新判据作废的项"。
**教训：加新语言级检查时，必须重跑一遍已有夹具清单，看有没有项被新判据变成非法。**

## 三、B009：给差分加**时间戳归一化**

`tests/log_streams.qma` 输出带 ISO 时间戳 ⇒ **四格逐字节差分必然假红**。

新增 `tests/qlm_stdout_norm.py`：
- **只抹 ISO 时间戳**（`YYYY-MM-DDTHH:MM:SS…`）
- **普通数字不抹**
- 自测 **9/9**

接到 `diff_sweep` + `qlmc_test` 的 stdout 判据。

> **"只抹该抹的"是关键** —— 如果连普通数字一起抹，就会掩盖真分叉。

## 四、8 条 B-diff 夹具注册

`t1` / `t2` / `t3` / `t5` / `t6` / `t7` / `t8` / `t28_toint` —— 逐条四格一致后批量注册进 `CASES`。

**最终 `diff_sweep` 12 夹具 × 4 格 = 48/48 OK。**

## 五、发现一个**语言能力缺口**（后经 v5.31 调研修正）

**12 条直接档夹具全部卡在同一个缺口** —— **这个说法在 v5.31 被推翻了，详见该版 CHANGELOG。**

实测只有 **2/12（`t9`/`t11`）** 唯一因"聚合字段"缺口；1 条部分（`t13`）；
**其余 9 条是 8 个各自独立的问题**（多载荷 enum / `len([N]T)` / `?` 传播算子 / `option[T]` 类型 /
**`t21_slice` 的 SIGSEGV 真 bug** / `arena {}` 块 / `float` 别名）。

**误判来源**：`tools/dev/diff_sweep.py:470` 的汇总只打「编译失败 rc=N（无产物）」，
诊断进日志目录，批量扫时**看起来"全一样"**。

> **教训：批量扫描的"同类失败"要逐条看诊断** —— 否则会把 8 个问题误读成 1 个。

## 六、验收

| 判据 | 结果 |
|---|---|
| `backlog_status` | **PASS**（404 行，**done 27→39**，META 同步）；`--self-test` 8/8 |
| `check_cases --strict --max-gap 205` | **RATCHET PASS 188≤205**（注册 12 条后从 205 **降到 188**） |
| `check_cases --self-test` | **51/51** |
| **`qlmc_test`（全量）** | **PASS=425 FAIL=0**（含 12 条新注册） |
| `check_docs` / `check_names` / `check_origin` / `check_builtin_arity` | 全 PASS |

**编译验证**：用 v5.27 产物**热编** master 源码两次得 fixed point（md5 `e70fb159…`），
**未用主树陈旧 v4.260**；另跑一次 stage-0 冷编验证 CI 自举路径（6m39s，队列空，成功）。

## 七、已知历史红（未碰，v5.24 已记录）

`backlog_gen.py --check` 仍红：
- 它按"当前未注册数"重算，B 实测 **181 ≠ 200**
- C 分派 **109 vs 声明 106**

## 八、进度

清单 404 项：**done 27 → 39**（本批 +12）。
`check_cases` 缺口 **205 → 188**（真实差分继续提升）。
