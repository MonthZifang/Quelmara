# v4.265 — `for x in vec[T]` 的元素类型：按类型分派 + 补齐 stage-0「第四条读取路径」

- 日期：2026-12-12
- 版本：v4.265
- 任务：**第一阶段「统一核心」**，收分叉 ⑨（`scout-types` 侦察报告：`for x in vec[T]` 只支持 int/str）。
- 影响面：
  - `bootstrap/qlmc/qlmc.qma`：`S_FOREACH` 的元素装载改为按类型分派；新增
    `_foreach_load_elem`；
  - `tools/stage0/qlm_native.py`：`lower_foreach` 的标签链补 `f64` / `bool`
    两个分支（**v4.261 的依赖修复**，见下）；
  - `tests/selfhost/s86_foreach_elem.qma`（新夹具 ×1）；
  - `tests/qlmc_test.py`（`CASES` 末尾追加）。

## 一、qlmc 侧：`for x in vec[T]` 原来只支持 int / str

`S_FOREACH` 的 lowering 把**元素步长硬编码成 8**、并且只放行 `TY_INT` / `TY_STR`：

```quelmara
struct P { x: int, y: int }
let mut v = vec[P].new(1)
v.push(P { x: 1, y: 2 })
for p in v { print(p.x) }
```

| | 结果 |
|---|---|
| stage-0 | 编过，输出 `1` |
| qlmc（修前） | **编译期**：`qlmc: for k in vec 目前只支持 int / str 元素`（rc=2） |

其余元素类型同样被拒：`vec[bool]` / `vec[f64]` / `vec[u8]` / `vec[vec[int]]`。

**为什么判定是"未实现"而不是设计边界**（五条依据，本版据此立项）：

1. `docs/05-toolchain.md` §1.11 的 **S20 支持表里根本没有 `for x in vec` 这一行**
   （只有 `for i in lo..hi`），连"只支持 int/str"都没写；
2. `docs/02-language.md` §5 写的是 `for x in v { }  // vec / 切片，按值取元素` ——
   **没有元素类型限制**；
3. 源码文案是"**目前**只支持"，不是"设计上只支持"；
4. `vec[T]` 的其它操作早就按 `_ty_size` 支持任意元素类型：`vec[struct]`（v2.31）、
   `vec[vec[T]]`（v3.71，收 §7.18）、`vec[u8]`（v3.92，收 §7.46）——
   `push/get/set/pop` 全支持，**唯独 for-in 不支持**；
5. 唯一的技术原因就是 `S_FOREACH` 里那句硬编码 `stride=8` ——
   `_ty_size` / `_ty_is_agg` / `_vtypes_elem` 全是现成的（`vec.get` 早就在用）。

## 二、修法（qlmc）：抽出 `_foreach_load_elem`

单轮元素装载与 `vec.get` 同一套口径：

| 元素类别 | 处理 |
|---|---|
| 标量（`int` / `bool` / `f64` / `str` / 窄整 / `vec`·`map` 句柄） | 8 字节 `OP_LOAD` + `OP_MOV`（`str` 元素值就是数据指针） |
| 聚合（`struct` / `enum`） | `stride = _ty_size(elem)`（`_vec_elem_addr` 自动选 `ADDRXN` 的 imul 形态）+ `OP_COPY` 整块拷进循环变量的帧区（`_new_var` 已按 `_ty_size` 分配好区域） |

**为什么抽成独立函数**：`_lower_stmt` 贴着 `SLOT_TEMP(416)` 的帧槽上限（§4.1）。
原来的实现里 `ea` / `ev` 两个局部变量就在 `_lower_stmt` 内；搬进
`_foreach_load_elem` 之后，**S_FOREACH 分支反而少占 2 格**。
代价是新函数自己成了一个帧上下文 —— 冷编后 `std -lib`（70/70）与
`bootstrap --strict` 都必须过；若 bootstrap 报某函数超 416，第一个要查的就是它
（实测：没有超，见「验证」）。

另外把 `elem != TY_INT && elem != TY_STR` 的拒绝分支整个删掉；`stride` 也不再
硬编码 8，改为 `_ty_size(fc, elem)` 作为实参传给装载函数（不在 `_lower_stmt`
落局部变量）。

## 三、依赖修复：v4.261 的「第四条读取路径」（stage-0 侧）

**这条是本版新发现，也是 v4.261 的遗漏。**

v4.261（收 D-3）修了 vec 元素读取的**三条**路径：`v[i]` / `.get()` / `.pop()`，
给 f64/bool 补了元素标记。但 `_vec_tag_of` 的标签消费方其实有**四处** ——
第四条是 **`for x in vec[T]`**（`tools/stage0/qlm_native.py` 的 `lower_foreach`），
它的标签链只认 `str / ("agg",…) / ("vecinner",…) / ("mapinner",…)`，
`"f64"` / `"bool"` 两个字符串标签**没有分支**。修前实测（同一份源码）：

| 读取路径 | stage-0 输出（修前） |
|---|---|
| `v.get(0)`（f64 1.5） | `1.5` ✅（v4.261 修了） |
| `v[0]`（f64 1.5） | `1.5` ✅ |
| **`for f in v { print(f) }`** | **`4609434218613702656`**（IEEE 位模式）❌ |
| `v.get(0)`（bool true） | `true` ✅ |
| **`for b in v { print(b) }`** | **`1`** ❌ |

**修法**（只改 `lower_foreach` 的标签链，按 lead 授权的最小范围）：

```python
        elif elem == "f64":
            self._mark_float(fn, item, "f64")
        elif elem == "bool":
            self._mark_bool(fn, item)
```

**教训（比修复本身重要）**：`_vec_tag_of` 的标签消费方有**四处**，改标签体系时
必须把四处全找出来。v4.261 当时按"三条读取路径"想，是因为侦察报告的矩阵只有三列
（`v[i]` / `.get()` / `.pop()`）—— **矩阵没列到的地方不会有人去改**。这与
v4.264 的「IAT 表尾追加」、v4.256 的「槽位乘数」是同一族问题：
**改一个共享的底层约定时，消费方清单必须穷举**，而不是"按已知用例"想。

## 四、验证

| 项 | 结果 |
|---|---|
| 冷编（stage-0 编新 qlmc） | **PASS**，295.2 s，6,498,816 字节，md5 `c2ab13ac32b9f352b35b638ed0beb7a7`（=`build/impl/qlmc.exe`） |
| 自举不动点（热链：冷编 stage-1 → stage-2 → stage-3 `-j1`） | `stage2 == stage3` 逐字节相同（md5 `a14d78dcba30a552031af0678154b00e`，1,048,064 字节） |
| **`python3 tests/bootstrap_test.py --strict`** | **PASS 全绿**：`[0]` stage-1 290.1s / `[1]` stage-2 7.9s（1,048,064 B）/ `[2]` stage-2 与 stage-1 产物一致 **79/79 组**（+1 平台跳过 `s50_syscall`）/ `[2.5]` 错误路径 rc=2 / `[3]` 不动点 **PASS** —— **`_foreach_load_elem` 没有把任何函数顶过 416 槽** |
| `python3 tests/qlmc_test.py --qlmc build/impl/qlmc.exe` | **PASS=215 FAIL=0**（本分支基线 213 + 新用例 `foreach_elem` 2 项；CASES 由 102 → 103） |
| `std/**/*.qma` 全量 `-lib` 编译（新 qlmc） | **70 PASS + 1 平台排除**（`std/park_linux.qma`，`syscall` 在 Windows 目标声明期拒绝）= **70/70**，无帧槽退化 |
| `tests/selfhost/*.qma` 全编（PE，新 qlmc） | 84 个夹具中 **80 个可执行**：**79 PASS + 1 按设计拒绝**（`s50_syscall` 是 ELF 专属）+ 4 个无 main 的依赖模块跳过 |
| 新夹具 `s86_foreach_elem`（PE） | 七种元素类型 + struct 值拷贝 + 空 vec + 聚合 break/continue：stage-0 与 qlmc **stdout/rc 逐字节一致** |
| 新夹具 `s86_foreach_elem`（ELF） | stage-0 native 与 qlmc `--target elf` **逐字节一致** |
| stage-0 依赖修复回归 | 77 个夹具逐个跑修前/修后 stage-0：**唯一输出变化是 `s86_foreach_elem`**（bool/f64 那 6 行 —— 正是本修复的目标）；其余 74 个 stdout/rc **逐字节不变**（另外 2 个 `s45_aesmain` / `s67_thread_elf` 的差异是「从 /tmp 外拷副本运行找不到 `std/`」的路径伪差异，仓库内 stage-0 编它们正常） |
| 额外边界（对照 stage-0 实测） | 3 字段 struct（stride 24 走 `imul` 形态）、**enum 元素**（16 字节聚合拷入）都逐字节一致；`s57_parfor` / `s82_vec_elem_types` / `s84_struct_pop` 在 `qlmc_test` 内全绿（不回归） |

## 五、S20 支持表应补的那一行（供 `docs/05-toolchain.md` §1.11 直接照抄）

**位置**：`测试/语句` 那一行（`| 语句 | … **`for i in lo..hi`**、**`break`/`continue`** … |`），
在 `**`for i in lo..hi`**` 之后插入：

```markdown
**`for x in vec[T]`**（按值遍历；元素类型 int / bool / f64 / str / 窄整 / struct / enum / `vec[vec[T]]` 全支持，聚合元素整块拷进循环变量）、
```

（只加这一行即可；表里原来**完全没有** for-in-vec 这一项，所以不存在"改旧行"。）

顺带（不在本版改动范围，建议下一版清理）：同一段 §1.11 末尾的
「**能用但差分测不到的**（stage-0 那边丢类型，见 §7.28）：`vec[f64]` /
`map[K]f64` 的元素……」在 v4.261 + 本版之后，`vec[f64]` 的 `v[i]` / `.get()` /
`.pop()` / **for-in** 四条路径都已可差分（`s82_vec_elem_types` 与
`s86_foreach_elem` 钉住），这句话对 `vec[f64]` 已过期（`map[K]f64` 尚未核实）。

## 六、未做

- `for x in <切片 []T>`：qlmc 的 `S_FOREACH` 仍然只接受 `vec` / `map`（切片是
  `{ptr,len}` 两字聚合，走另一条装载路径）。`docs/02-language.md` §5 把
  `for x in v` 描述成 "vec / 切片"，切片这一半仍是既有缺口 —— 本版没动。
- 泛型 `for x in vec[T]`（T 为泛型实参）：单态化展开后应自然可用（元素类型码
  在展开时已具体化），但本版没有专门夹具；`std -lib` 70/70 里隐含覆盖。
