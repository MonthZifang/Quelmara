# v4.290 — `mem_zero` 清 2n 字节 / `mem_copy` 多搬 n 字节（尾部掩码被跳过）

- 日期：2026-12-12
- 版本：v4.290（base `b612a55` = v4.287）
  > 版本号说明：本版原定 **v4.290**，因 v4.289（并行编译 P0 止血）先推送，
  > 按推送顺序让位改成 **v4.290**；代码内容与原计划完全一致。
- 任务：**统一核心** —— 扫 v4.284 `cases_cover.py` 的下一批候选，修真分叉。
- 影响面：`bootstrap/qlmc/qlmc.qma`（`_gen_zero` / `_gen_memcpy` 的标签顺序）、
  新夹具 `tests/selfhost/s94_zero_copy_len.qma`、`tests/qlmc_test.py`（`CASES` 追加）、
  `docs/07-gaps.md`（新增 §7.62 登记 mem_free 设计差异）。

## 〇、开工前先发现的一个坑：**预置编译器是旧的**

`build/qlmc.exe`（标称 v4.287，md5 `2f7d1131…`）**不含 v4.286 的 map 修复** ——
最小探针 `m.set("a"+"b",7); m.has("ab")` 返回 `false`（源里的修法在、`git log`
也有 `aa15a6f`，但二进制行为是修复前的）。后果：`cases_cover` 报的 8 条
"跨编译器不一致"**全部**是拿这个旧二进制扫出来的，不可信。

**处理**：先冷编当前 HEAD 源码当基线（`build/impl/qlmc_head.exe`），重扫 ——
8 条里 `t110_session` / `t127_kv` 立刻变成 OK（v4.286 已修），剩 6 条真候选。

> **教训**：`cases_cover` / `diff_sweep` 的输入是**二进制**。拿到"N 条不一致"
> 第一件事应是**确认二进制与源码同代**（一个最小已知修复探针即可），否则
> 会把已修过的 bug 重新"发现"一遍。

## 一、这批的定位结论

| 夹具 | 结论 | 根因 |
|---|---|---|
| `t41_mem_lib`（PE+ELF） | ✅ 真分叉，**已修** | `__zero` 尾部掩码被跳过 → 清 2n 字节 |
| `t40_mem`（PE+ELF） | 🟡 **部分真分叉**：`mem_copy` 越界（已修）+ `mem_free` 设计差异（登记 §7.62） | 见下 |
| `t192_qlmc_udp_send` / `t193_qlmc_udp6_send` | ⏳ 未定位（本版未动） | UDP 发送语义，需单独一版（与 t167 同批） |
| `win_assert`（PE） | ⏳ 已定位但未修 | assert 失败时**多写一个 `\n` 到 stdout**；只在断言消息长度 ∈ {12,13,14} 时出现（疑似 `RT_DIE` 的"补换行"rdata fix id 与消息长度耦合） |
| `t167_sendtimeout` | ⏳ 已知（v4.286 登记） | `SO_SNDTIMEO` 对零窗口无效 + 超时应返回短写；需 select-then-send |

## 二、根因：三级循环的**尾部掩码被跳过**

`__zero` 与 `__memcpy` 都是「16B/8B 块 → 尾字节」三级实现：

```
qwords = n / 16 (或 n / 8)
尾部   = n & 7          ← 按字节
```

两处都把 `and rcx,7`（尾部掩码）写在了标签 `lb` **之后**，而"没有整块"的
分支 `jz .bytail` 的目标正是 `lb` —— **跳过掩码**，尾部按 `rcx`（= 剩余全部
字节数）而不是 `rcx & 7` 循环：

* `__zero`：**n 是 16 的倍数时清 2n 字节**（n=32 清 64）。实测抹掉了
  `std/mem` slab 下一个槽的自由链 next 指针 → `slab_alloc` 第三次就返回 -1
  （`t41_mem_lib` 的「slab 顺序分配」）。
* `__memcpy`：**n ≥ 8 时尾部多搬 n 字节**（37 → 搬 69），越界踩坏相邻堆块。
  这是 `t40_mem` 里「free list reuse」之前的隐形破坏源（虽然那条断言本身
  还受 §7.62 的 bump 分配器影响）。

修法：把 `_setlab(..., lb)` 挪到掩码**之前**。两处各一行位置调整。

## 三、`t40_mem` 剩下的差异是**设计差异**，已登记 §7.62

`mem_free` 在 qlmc 里是**空操作**（bump 分配器不回收），stage-0 有真正的
空闲链。`t40_mem` 的 `assert(b == a, "free list reuse")` 因此必然红，而其余
断言全过。**这不是新回归**，是 qlmc 侧有意的实现选择 —— 所以 `t40_mem`
**不进** `CASES`；要修就得给 `RT_ALLOC` 加尺寸类空闲链（动所有分配路径），
写进 §7.62 当下一版候选。

## 四、验证

冷编 `build/impl/qlmc.exe`：md5 `599b6d66fd50`（基线 `2f7d1131…` 未覆盖）。

| 项 | 结果 |
|---|---|
| s94_zero_copy_len（新夹具） | PE **IDENTICAL**、ELF **IDENTICAL** |
| t41_mem_lib | PE **OK**、ELF **OK**（改前：`assert failed: slab 顺序分配`） |
| 改前必红 | 基线 v4.287 跑 s94 → `assert failed: zero 只清 n 字节` |
| 清零/拷贝边界探针 | `mem_zero` 在 n=16/32/48/64/80/96 上全部**只清 n 字节**（此前清 2n）|
| `tests/qlmc_test.py --qlmc build/impl/qlmc.exe` | **PASS=260 FAIL=0**（本 worktree 基线 258 + s94 的 2 条） |
| `std/**/*.qma -lib` | **70/71**（唯一失败 `std/park_linux`，按设计） |
| `tests/selfhost/s*.qma` 全量 PE 编译 | **91 个**，失败集合不变（仅 `s50_syscall`） |
| `--check-opt` 全量（lead 要求） | **PASS=90 FAIL=1**（唯一 `s50_syscall`，平台跳过项） |
| `bootstrap_test.py --strict` | **PASS**（含不动点 `stage-2 == stage-3`；`[2]` **90/90 组**） |

## 五、一般化

> **"三级/分块循环的尾部要与块循环共用入口时，掩码必须在标签之前。"**
> 这类实现（16B→8B→尾字节）在本仓出现了至少三份（`__zero` / `__memcpy` /
> `__memmove`）。前两份的"没有整块"分支 `jz` 到尾部标签，把掩码放在标签后
> 就**静默跳过**它 —— 而"没有整块"正是空拷贝/小拷贝路径，单测很容易只测
> "能拷进去"，测不到"多拷了"。
>
> **夹具写法**：钉"第 n 字节必须**原样保留**"（哨兵字节），比只钉"前 n 字节
> 内容正确"强 —— 越界破坏只有在哨兵/相邻结构上才看得见。
