# v4.259 — `map` 三条分叉：缺键 `get` / 容量字面量 / int 键 0

- 日期：2026-12-12
- 任务：**第一阶段「统一核心」**。收 `build/scout-builtins/FINAL.md` 侦察报告的
  D-4a / D-4d / D-4b 三条（stage-0 vs qlmc 的 `map` 行为分叉）。
- 影响面：`bootstrap/qlmc/qlmc.qma`（`_seed_reserved_strs` 新增保留串、
  `parse` 的 `map[K]V.new` 分支、`_map_*` 六个辅助、`for k in map` 遍历）、
  `tests/selfhost/s79_map_get_missing.qma`、`tests/selfhost/s80_map_cap_runtime.qma`、
  `tests/selfhost/s81_map_key0.qma`、`tests/qlmc_test.py`（CASES + 容量字面量独立段）。

## 怎么发现的

差分侦察（`build/scout-builtins/`）里对 `map` 逐项对拍，三条都是**同一份源码
在两个编译器上结果不同**：

| # | 探针 | stage-0（基准） | qlmc 改前（基线 v4.255） |
|---|---|---|---|
| D-4d | `map[int]int.new(0)` | **编译期拒绝** rc=1「容量必须是 2 的幂，得到 0」 | 编译通过 → 运行期 **page fault**（wine rc=5） |
| D-4d | `new(3)` | 编译期拒绝 rc=1 | 编译通过且能跑（内部按 2 的幂假设走） |
| D-4a | `m.get(缺键)`（int 值） | stdout 到缺键处为止，rc=1，stderr `quelmara: map key not found (fail-fast)` | stdout 继续并打出 **0**，rc=0（静默错值） |
| D-4a | `m.get(缺键)`（str 值） | 同上 rc=1 | **page fault**（NULL str 被下游 `print`/`len` 解引用） |
| D-4b | int 键 0（`set(0,42)` 后查/遍历） | `len=1 / has=true / get=42 / 遍历 1 次` | `len=1 / has=false / get=0 / 遍历 0 次`（**长度与遍历互相矛盾**） |

改前取证存盘：`build/impl/evidence/`（`*_s0.out` / `*_q1.out` / 编译日志 /
基线 qlmc md5 `84520bd75390064a1e5e0a5336b09d81`）。

## 修法

### 1）`map[K]V.new(cap)`：**字面量**容量必须是 2 的幂（对齐 stage-0）

根因：stage-0 在 parse 期用 `map_lit_cap`（`tools/stage0/qlm.py:5282`）只校验
**整数字面量**；qlmc 照收任何容量。`new(0)` 的 `cap*16 == 0` 让数据块分配成
0 字节，第一次 `set` 就写到堆外。

做法：`parse` 的 `map[T]K.new` 分支里，若容量节点是 `E_NUM`（整数字面量）
且 `< 1` 或不是 2 的幂，`_fail` 报 `map[K]V.new 容量必须是 2 的幂，得到 N`。
**运行期表达式放行**（stage-0 同样没有运行期检查，两侧口径逐字一致）；
一元负号（`-1`）在 stage-0 的 `map_lit_cap` 里也不算字面量，同样放行。

### 2）`map.get(缺键)`：**打诊断 + exit(1)**（对齐 stage-0）

根因：`_map_get` 的 `lmiss` 标签直接返回 0；表满那条冷路径虽然 `OP_EXIT 1`，
但**没有任何诊断输出**。str 值更糟：返回的 0 被标成 `TY_STR`，下游把它当
`NULL` 解引用。

做法：
- `_seed_reserved_strs` **末尾** push 第 7 条保留串
  `"quelmara: map key not found (fail-fast)"`（不带 `\n`，`RT_EPRINT` 补；
  既有 SID 0–6 一个没动）。新增 `const SID_MAP_KEY_FAIL = 7`。
- `_map_get`：表满（`slot==0`）与"扫到空位"两条缺键路径都走
  `_bounds_fail_ir(fc, SID_MAP_KEY_FAIL)`（与 vec/切片越界同一套「诊断 +
  `OP_EXIT 1`」冷路径，PE/ELF 共用 `RT_EPRINT`）。命中路径只多一条 `jne`。
- 已确认 qlmc 自身源码在运行期不使用 `map`（只有注释里出现 `map[`），
  所以这条语义变化不影响自举链里 qlmc 自己的行为。

> **合并注意**：本分支从 `c3fef42`（v4.255）拉出，`SID_MAP_KEY_FAIL = 7`
> 不冲突；主树 v4.256 已有 `SID_SUBSTR_FAIL = 7`，**合并时本常量要改成 8**，
> 并把新串的 push 排到 `substr` 那条之后（顺序必须与常量编号一致）。

### 3）int 键 0：从「`key==0` 哨兵」改成「`count` 当边界」（收 D-4b）

根因：qlmc 用「键 == 0」当空槽标记（`_map_slot_of` 线性扫描一遇键 0 就判定
空位）。而 `set(0, v)` 写进去的键正是 0 → 该槽看起来仍是空槽：后续插入覆盖它、
`get(0)` 查不到、`for k in map` 跳过它，但 count 已经 +1 —— `len()` 与遍历
互相矛盾。stage-0 用独立 state 数组（0 空/1 占用/2 墓碑），键 0 完全正常。

**关键观察**：qlmc 的 map 本来就是**稠密前缀** —— 插入永远落在第一个空位
（`_map_slot_of` 返回第一个空位）、`del` 会把后面的槽整体左移，所以占用槽
恒为 `[0, count)`。「空」就是「下标 >= count」，`count` 本身就是边界，
`key==0` 哨兵从来不是必需的。**改判据，不改布局**（不动头布局/ABI/额外分配）。

| 辅助 | 改法 |
|---|---|
| `_map_slot_of` | 只扫 `[0, count)` 找键；未命中返回末尾空位 `base+count*16`；**满表仍返回 0**（保留 v2.41 约定，调用方据此扩容/走冷路径） |
| 新增 `_map_hit` | 命中 ⟺ `slot != 0` 且 `slot != base+count*16`。**不再读键判空**（键 0 是合法值） |
| `_map_put` → `_map_put_new` / `_map_put_over` | 追加（写键 + count++ + 写值）/ 覆盖（只写值），由 `_map_hit` 决定 |
| `_map_del` | 命中后**整体左移**：`memcpy(slot, slot+16, (count-1-i)*16)` + **末槽清零** + `count--`（一条 memcpy 取代原来的"逐条摘下重插"） |
| `for k in map` | 遍历上限从 `cap` 改成 `count`，删掉「键为 0 跳过本轮」 |
| `_map_grow` | **不变**（拷贝旧数据 + 清零新槽位；count 不变、容量翻倍） |

## 验证

冷编（stage-0 编 `bootstrap/qlmc/qlmc.qma`，`-o build/impl/qlmc.exe`，**未覆盖**
仓库里的 `build/qlmc.exe`）：

| 项 | 值 |
|---|---|
| build rc / 产物 | `0` / **6 429 696 B** |
| md5 | `54c3e4694f011410ed984e3c21043e3f` |
| 墙钟 | **292.76 s**（含一次"诊断行号"小修的第二次冷编；MAXRSS 528 MB） |
| 基线 `build/qlmc.exe` | md5 `84520bd7…`，全程未动 |

**改前 → 改后**（同一批探针，两侧 rc + stdout 逐字节判据）：

| 场景 | 改前 qlmc（v4.255） | 改后 qlmc | stage-0（基准） |
|---|---|---|---|
| `map[int]int.new(0)` | 编译通过 → 运行期 **page fault**（wine rc=5） | **编译期拒绝** rc=2，`qlmc: line 2: map[K]V.new 容量必须是 2 的幂，得到 0` | 编译期拒绝 rc=1，`line 2: …得到 0` |
| `map[int]int.new(3)` | 编译通过、能跑 | 编译期拒绝（同上） | 编译期拒绝 |
| `let c = 4; new(c)` | 放行 | 放行（与 stage-0 同口径） | 放行 |
| `m.get(缺键)` int 值 | rc=0，stdout 打出 `0`（静默错值） | **rc=1**，stdout 停在缺键前，stderr `quelmara: map key not found (fail-fast)` | 同改后 |
| `m.get(缺键)` str 值 | **page fault**（NULL str 解引用，wine rc=5） | **rc=1** + 同上诊断 | 同改后 |
| int 键 0（`set(0,42)` 后） | `len=1 / has=false / get=0 / 遍历 0 次` | `len=1 / has=true / get=42 / 遍历 1 次` | 同改后 |

其它验证：

| 项 | 结果 |
|---|---|
| `build/impl/verify_v4259.py`（6 条专项探针：容量×3、缺键×2、键 0×1） | **PASS=6 FAIL=0** |
| `tests/qlmc_test.py --qlmc build/impl/qlmc.exe` | **PASS=159 FAIL=0**（73.5 s；含新注册 `map_get_missing` / `map_cap_runtime` / `map_key0` 与「map.new 容量字面量」段） |
| `tests/selfhost/s*.qma` 全编（PE，新 qlmc） | **65 个文件：64 ok / 1 fail**，唯一失败是 `s50_syscall`（`syscall` 在 Windows 目标按设计编译期拒绝，基线一致） |
| 压力探针（**额外自测，不在验收清单**） | 全 IDENTICAL：40 键扩容 → 删每第 3 个 → 重插 → 再删（len/遍历次数/取值）；满表缺键 get；del 后 get；str 键缺键 get；`map[str]` del/遍历。**PE 与 ELF 都跑了** |
| ELF 专项（cap_var / getmiss_int / getmiss_str / key0） | 全 IDENTICAL（rc + stdout） |
| `tools/dev/check_docs.py` | **1 FAIL**：`VERSION = "4.255"` 与最新版本目录 `v4.259` 不同源 —— **预期内**，按分工由 lead 合并时统一改 `VERSION` / `qlm_cli.py`，本分支刻意不动这两个文件 |

**本分支未跑**：`tests/bootstrap_test.py --strict`（需要二级冷编 + 不动点，约 20 分钟；
留给 CI）、`tests/elf_diff.py`（脚本把 `build/qlmc.exe` 写死，本分支不覆盖该文件；
合并后 CI 用合并版 qlmc 跑，自动覆盖新夹具）。

## 本版不碰 / 已知仍分叉

- **`for k in map` 遍历顺序**：stage-0 是 hash 槽序、qlmc 是插入序，两侧不同。
  `02-language.md` 已声明"遍历顺序未定义"，`t199` 夹具也只断言集合内容 ——
  属**文档/测试策略**问题（侦察报告 D-4c），单独处理。
- `map.get` 的键比较对 **str 键**仍是**指针相等**（不是内容比较），依赖字符串
  驻留；这是既有行为，不在本版范围。
- `map.new(cap)` 的**运行期**非 2 的幂仍无检查（与 stage-0 同口径：stage-0 也
  没有运行期检查）。
- `vec[Struct].pop()` 的 let 绑定垃圾值（D-5）与 stage-0 的 vec 元素类型丢失
  （D-3）等侦察报告里的其它条目，不在本版范围。

## 教训

**「哨兵值」与「合法值域」重合时，缺陷是静默的。** `key == 0` 当空槽标记，
在有符号整数键上等于把 0 从语言里删掉 —— 不崩、不报错，`len()` 还会说键在。
修法不必加字段：qlmc 的 map 本来就是稠密前缀，把"空"的判据从**键值**换成
**计数边界**就够，改动面反而比加状态数组小一个数量级。
