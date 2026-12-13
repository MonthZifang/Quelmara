# v4.319 — 内存可回收第二层：可配置堆上限 + 两侧 5 内建 + arena（区域分配）

- 日期：2026-12-13
- 版本：v4.319（分支 `v4305`，合并基 `master@1f1bcaa`）
- 任务：用户原话"**写不出一个能跑过几小时的 HTTP 服务**"。
  v4.305 解决了小块复用（尺寸类空闲链），本版解决两件事：
  ① **可配置堆上限 + 超限可观测诊断**；② **arena（按请求生命周期整体释放）**。
- 影响面：`bootstrap/qlmc/qlmc.qma`、`tools/stage0/qlm_native.py`、
  `std/region.qma`（新）、`tests/selfhost/s103_arena_loop.qma`（新）、
  `tests/selfhost/s104_heapcfg.qma`（新）、`tests/qlmc_test.py`（CASES +2）、
  `docs/04-compiler.md` §11（新）、`docs/07-gaps.md` §7.66（新）、本 CHANGELOG。

## 一、5 个堆内建 —— **两侧都实现**（项目铁律）

> 只在一侧加内建会制造新分叉。本版 qlmc 与 stage-0 **同时**实现同一组语义，
> 并用四格差分夹具钉住。

| 内建 | 语义（两侧一致） |
|---|---|
| `heap_used()` | 已用字节数（首次分配前 0） |
| `heap_used_mb()` | 已用 MB（向下取整） |
| `heap_limit_mb()` | 当前**生效上限**（MB） |
| `heap_reserved_mb()` | 当前**编译配置的预留总量**（MB） |
| `heap_set_limit_mb(n)` | 运行期把生效上限改成 n MB，返回实际生效值；`n<=0` = 恢复预留量；**clamp 到预留量**（运行期只能收紧） |

实现要点：

- **qlmc**：全部 **inline IR**（`OP_BSSADDR/LOAD/STORE` + 算术/分支），
  读 bss 现有 4 槽（0 游标 / 16 基址 / 24 上限 / 8 锁）+ 静态字
  `SW_HEAPSET=60`（运行期请求）、`SW_HEAPRES=61`（首次初始化后记录预留量）。
  **不发新运行库、不加 IAT、不动 bss 布局**；没调用它们的程序机器码逐字节不变。
- **stage-0**：新增 `heapcap` gid（0 = 未设置 → 回退配置值）；allocator 的
  上限判断从 `imm heap_sz` 改为"先读 gid、0 则回退"；内建 lowering 用 IR
  `load/store/shl/jcc` 实现；`heap_sz_bytes()` 统一配置口径（默认 512 MB）。
- **默认预留量不同**（qlmc 256 MB / stage-0 512 MB）：**编译配置差异，
  不是语义分叉**，见 `docs/07-gaps.md` §7.66；夹具只断言关系、不钉绝对值。

## 二、超限诊断：从"静默 exit 3"到"消息 + exit 1"（gated）

`__alloc` 的 OOM 路径原来是 `ExitProcess(3)`（无任何消息）。本版：

- 新增运行库 `RT_OOM`（**gated**：只有 `uses_free=1` 或调过 `heap_*` 的程序才发射）；
- 消息/退出码与 stage-0 **逐字节一致**：
  `quelmara: heap_limit_mb exceeded (fail-fast)\n`（46 B，含结尾 NUL）+ **exit 1**；
- 实测：同一"set limit 1MB 后狂分配"探针，两侧 **rc=1、stderr `cmp` 逐字节相同**。

> 没碰内存管理的程序（`uses_free=0` 且不用 `heap_*`）**一个字节都不变**，
> 因此保留原来的静默 exit 3 —— 这是"零变化"约束的直接后果，已在下文 A/B 验证。

## 三、三个实现期坑（已写进 `docs/04-compiler.md` §11）

1. **`__alloc` init 夹取块踩 RAX/RCX**：`.have` 把 `RAX` 当 bump 游标
   （初值=堆基址）、`RCX` 当请求字节数；第一版写 `mov rax, heap_mb` →
   初始化后第一次分配的游标变成 256 → **page fault**。改成只用 R9/R10/R11。
   §11.1 立了"`__alloc` 体内隐式寄存器语义表"。
2. **RT_OOM 栈对齐**：`__alloc` 的 OOM 点 `rsp≡8`，直接 `call` 让被调方入口
   `≡0`，内部 `WriteFile` 调用链错位 8 → **崩在深一层的 ucrtbase/user32**
   （不崩在调用点）。修法：`_sub_rsp(8)` 再 `_call_rt`。§11.2 立规。
3. **OOM 消息不能走 `FK_STR`**：`strpos` 是按 main 里"当时的 `len(strs)+1`"
   预分配的，运行库阶段再 push 的串下标不可靠（实测打印出相邻的 `%I64d`）。
   改成**消息字节内联进 `.text`** + `_patch32` 算 rip 位移。§11.3 立规：
   运行库字符串要么内联，要么 main 早期登记；**禁止** `_gen_*` 里 push 后
   `FK_STR` 引用。

## 四、arena（`std/region.qma`）：按请求生命周期整体释放

**模块名不叫 `std.arena`**：`arena` 是语言关键字（`arena { ... }` 块），
词法器在两侧都会把它切成关键字 —— `import std.arena` 编译失败。API 名保留
`arena_*` 前缀（`arena` 作标识符前缀不冲突）。

在 **bump 分配器之上**实现（不需要空闲链）：

| API | 语义 |
|---|---|
| `arena_new(chunk)` | 建 arena；首块数据容量 chunk（<64 按 64，8 对齐） |
| `arena_alloc(a, n)` | 8 对齐分配；当前块满则沿块链找足够大的后续块复用，都没有才追加块 |
| `arena_reset(a)` | **O(1)**：指针回卷到首块，块**保留跨请求复用** ⇒ 稳态 heap 恒定 |
| `arena_free(a)` | 只归还 7 字头（`mem_free` 进尺寸类）；**chunk 大块不归全局**（bump 限制，见 §7.62.2） |
| `arena_bytes_used(a)` | 自上次 reset 起分配字节数（每请求水位观测） |
| `arena_debug(a, on)` | 每 arena 独立调试开关；reset 时把所有块数据区填 `0xDD` |

- **每 arena 独立 debug**（不是全局）：服务器通常每 worker 一个 arena，全局开关
  会拖慢无关 arena —— 与原设计"`arena_debug(on)`"不同，理由写进模块头。
- **推荐用法**：每 worker/连接建一个 arena，**每请求 `arena_reset`**；线程安全：
  不（每线程自己的 arena，同 nginx per-worker pool）。
- reset 后旧指针立即失效（UB）；debug 毒值让 use-after-reset 立刻暴露。

## 五、"10 万请求 heap 恒定"的直接证明（`s103_arena_loop`）

- `arena_new(8192)`；**warmup 先做一次 32 KB 分配**把 arena 撑到第二块
  （覆盖"增长路径"，否则 `heap_used()==h0` 只证明"没走增长"，不是"增长后能复用"）；
- 记 `h0 = heap_used()`；跑 **100,000 轮**"请求"：每轮 1 KB 头 + 4 KB body +
  64×32 B 小对象（逐字节写读校验），然后 `arena_reset`；
- 断言 `heap_used() == h0`、`arena_bytes_used == 0`、`h1 > 1024`（不是恒定在 0）；
- **打印可肉眼复核的绝对值**：`heap_kb=48`（精确字节数两侧 print/启动自身分配
  不同，不可差分，见 §7.66；KB 口径两侧相同）、`heap_delta=0`、`heap0_eq_heap1=true`。
- 实测（冷编编译器 + stage-0）：两侧 stdout **逐字节相同**，`heap_kb=48, delta=0`；
  100,000 轮耗时 <0.2 s。

`tests/selfhost/s104_heapcfg.qma`：5 内建两侧语义差分（只断言关系，不钉默认值）。

**CASES 注册**：`arena_loop` + `heapcfg` → `qlmc_test` **PASS=303 FAIL=0**
（基线 299 + 4）。

## 六、A/B：`uses_free=0` 且不用新内建的程序**机器码零变化**

方法：合并基 `master@1f1bcaa` 冷编基线编译器（`89571fef…`）vs 本版编译器，
对 188 个可编程序（examples + selfhost + bench）逐字节比产物：

- **179 / 188 逐字节相同**；
- 9 个不同 = 都因**传递 import 了用 `mem_free` 的 std 模块**（`uses_free=1`），
  差异 = 本版 gated OOM 诊断（产物里出现 OOM 消息）；**属于允许变化**；
- 8 个跳过 = 基线/新版任一侧编不过（平台/能力边界）。
⇒ "零变化"约束在**允许变化的集合之外**成立。

## 七、验证（跑完后填）

## 八、文件

- `bootstrap/qlmc/qlmc.qma`：5 内建 inline IR + `RT_OOM` + allocator init 夹取（gated）
- `tools/stage0/qlm_native.py`：5 内建 + `heapcap` gid + 上限判断
- `std/region.qma`（新）：arena / region 分配器
- `tests/selfhost/s103_arena_loop.qma`、`s104_heapcfg.qma`（新，注册 CASES）
- `docs/04-compiler.md` §11、`docs/07-gaps.md` §7.66
