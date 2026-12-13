# v4.317 — stage-0 的 `parfor` 多归约变量静默错值（收判据地基污染）

- 日期：2026-12-13
- 任务：**修参考实现的静默错值**（不是加功能）
- 影响面：`tools/stage0/qlm_native.py`、`bootstrap/qlmc/qlmc.qma`、新建
  `tests/bad/parfor_multi_red.qma` / `parfor_capture.qma` / `tests/selfhost/s102_parfor_nested.qma`、
  `tests/qlmc_test.py`

## 为什么要修

```quelmara
parfor i in 0..100 { s += i  t += 1 }
```

| | 结果 |
|---|---|
| **stage-0** | **`s=100 t=100`**（应 `4950 / 100`），连跑 3 次相同，**无诊断** |
| qlmc | `rc=2`「不能引用外部变量 `s`」 |

**错值的那一侧是 stage-0 —— 而 stage-0 是「与 stage-0 对拍」这条判据的 oracle。**

阶段一的 47 个版本、118 条 CASES、`bootstrap [2]` 的 91/91 组逐字节一致，
**全部建立在这个会静默错值的参照实现上**。

## 真因：不是"最后一条归约语句的右值"

`lower_parfor`（`qlm_native.py:6571`）拿到**全部**归约变量 `reds`，每个在 worker 里
确实有**自己的累加器** `accs[r]`，累加本身是对的。

错在**回写布局**：

```python
out_gid = self.intern_array(T)          # 只有 T 个槽（每线程一个），没有"归约变量"这一维
...
for r in reds { store out[p_tid] = accs[r] }   # 所有 red 写同一个槽
```

⇒ `sorted(reds)` 里**最后一个**活下来；父侧再把它加进**每一个**变量。

**改名实验钉死**：变量改成 `z`,`b`（`b` 是最后一条语句）→ 赢家是 **`z`**（字典序最后），
不是语句序的 `b`；三个变量 `b,c,z` → 仍是 `z`。

**原始设计意图**：`lower_parfor` 的 docstring 从 v0.1 就写着
「**仅支持 `+=` 归约变量（避免共享可变量竞态）**」——
**"单归约"不是优化，是那版共享内存布局（T 槽 out 数组）的容量**。
v4.244 的隐式 `+=` 识别把 `reds` 从 1 个扩到 N 个，**但 out 数组没有跟着加"归约变量"这一维**。

真正的修法是 T×R 双维 out 数组 / 每线程返回结构体，属并行归约语义设计阶段。

## 顺带挖出的第二条静默错值：只读外部捕获

```quelmara
let base = 7
parfor i in 0..10 { s += base }        // stage-0 实测 55（应 70），qlmc 一直拒绝
```

根因：worker 的 `env2 = dict(env)` 把**父函数的 vreg 号原样留给非归约名字**，
worker 帧里那些槽未初始化 → 读垃圾。

## 修法（两侧都改，否则制造新分叉）

**stage-0**：`:168/:171` 新增两条消息（与 qlmc 逐字相同，注释写明双向同步）；
`:6642` `len(reds) > 1` → `SyntaxError`；`:6655` `frees = sorted((referenced-declared-reds) ∩ env)` 非空 → `SyntaxError`。
用 `env` 作判据（const 已 parse 期内联、函数名/内建不在 `env`）⇒ **不误伤 `total += heavy(i)`**。

**qlmc**：`_rename_in_list:1984`、`_collect_stmt_names:2107`、`_collect_pluseq:2158`、
`_collect_let_names:2190` 都只递归 `nd.n`（`S_IF` 的 **else**、`S_WHILE` 恒 -1）——
**`then` 体在 `nd.b`、`while` 体在 `nd.b`，全被漏掉**。补上递归；
新增 `_parfor_check_multi_red:2245`，在 parfor 解析 `:3748` 于捕获诊断**之前**调用。

> 这是「**同一结构多处消费**」家族的又一次：`S_IF` 的布局是
> `a=cond, b=then头, c=then数, n=else头, slot=else数`，
> 四个收集器/改名器全都假设"子节点在 `nd.n`"。
> 与 v4.279（两份转义表）、v4.285（`use` 计数三 pass 各自判据）同族。

## 验证

| 判据 | 结果 |
|---|---|
| 冷编 | 307.3 s + 一次返工 304.7 s（补 `_rename_in_list` 后），md5 `72ec15b4…` |
| `qlmc_test` | **PASS=291 FAIL=0** |
| `check_bad` | **77/77**（含新增 2 条负向用例） |
| `std -lib` | **70/70** |
| `bootstrap --strict` | `[1]` PASS、`[2]` **98/98 逐字节**、`[2.5]` PASS |
| 负向探针 5 组 | **两侧都拒绝且消息体逐字相同** |
| 正向探针 | PE **8/8**、ELF **3/3** 逐字节相同 |
| `elf_diff` parfor 组 | **4/4** PASS |

## ⚠ 同时确认：`bootstrap --strict` 的 `[3]` 不动点是**结构性必红**

`tests/bootstrap_test.py:106` 的 `stage2` 是 `build(stage1, SELF_SRC, stage2)` —— **`j=0`（auto，多线程）**；
而 `:191` 的 `stage3` 是 `j=1`（单线程）。

**同一份源码 `-j1` 与 `-j2..8/auto` 的产物差 5 个字节**（某函数一个临时值 `r8` vs `r9`，大小/语义不变），
且 `-j1`、`-j≥2` **各自确定性**；**同 `-j` 下不动点成立**。

⇒ **`[3]` 拿「`-j auto` 编的 stage2」比「`-j1` 编的 stage3」= 结构性必红。**

**这是既有缺陷，与本版零关系**（改前基线对每个 `-j` 与改后逐字节相同）。
疑似 `_compile_range` 跨函数复用的 `ucnt`/`baked` 未清干净；附加线索：`-j16` 直接不产出。
**必须单开一条线修**，且 `parallel_j4_gate` 的负载要加「编 `qlmc.qma` 自身」（`sse_demo` 对它不敏感）。

> 又一次「**用错夹具等于没门禁**」：`parallel_j4_gate` 60/60 PASS，
> 但它是拿小夹具测的；换成编译器自身就暴露了 `-j` 依赖。
