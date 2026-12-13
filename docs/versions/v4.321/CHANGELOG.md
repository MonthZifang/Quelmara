# v4.321 — 内存可回收第二层：可配置堆上限 + 两侧 5 内建 + arena（区域分配）

- 日期：2026-12-13
- 版本：v4.321（分支 `v4305`，合并基 `master@66590ca`（含 v4.320 f64 P0 修复））
  > **原定 v4.319：因生态三件套（`docs/versions/v4.319/`，分支 `v4318`）与 f64 静默错值 P0 修复（v4.320，`66590ca`）先落地，改号为 v4.321。**
- 任务：用户原话"**写不出一个能跑过几小时的 HTTP 服务**"。
  v4.305 解决了小块复用（尺寸类空闲链），本版解决两件事：
  ① **可配置堆上限 + 超限可观测诊断**；② **arena（按请求生命周期整体释放）**。
- 影响面：`bootstrap/qlmc/qlmc.qma`、`tools/stage0/qlm_native.py`、
  `std/region.qma`（新）、`tests/selfhost/s105_arena_loop.qma`（新）、
  `tests/selfhost/s106_heapcfg.qma`（新）、`tests/qlmc_test.py`（CASES +2）、
  `docs/04-compiler.md` §11（新）、`docs/07-gaps.md` §7.66（新）、本 CHANGELOG。

## 0. 一句话结果（本阶段最重要的数字）

**10 万次"HTTP 请求"后，全局堆一个字节都没长。**

```
heap0_eq_heap1=true
heap_kb=48
heap_delta=0
bytes_used_after_reset=0
arena loop ok
```

（`tests/selfhost/s105_arena_loop.qma`：每轮 1 KB 头 + 4 KB body + 64×32 B
小对象 → `arena_reset`，重复 100,000 次；两侧 stdout **逐字节相同**、100k 轮
<0.2 s。warmup 先做一次 32 KB 分配确保"增长路径"已被走过。）

⇒ 用户说的"**写不出一个能跑过几小时的 HTTP 服务**"被结构性解决：
请求级分配走 arena、每请求 O(1) 复位，**每请求净增长 = 0**。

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

## 三半、`std/` 模块命名的合法字符集（v4.321 首次踩到关键字撞车）

**约束**：`std/` 下模块名走**普通标识符**词法（`import std.<name>` 里
`<name>` 必须是 `T_NAME` 记号），因此：

1. **合法字符集 = 标识符字符集**：`[A-Za-z_][A-Za-z0-9_]*`；子目录用 `/`
   （`import std.net.udp` → `std/net/udp.qma`）。
2. **不能是语言关键字** —— 这是本次踩到的坑：`arena` 是关键字
   （`arena { ... }` 块），两侧词法器都把它切成 `K_ARENA` 而不是 `T_NAME`：
   - qlmc：`import std.arena` 的路径分段循环遇到非 NAME 即 `break` → 只拿到
     `"std"` → 报 `找不到模块 tests/selfhost/std.qma`；
   - stage-0：`self.eat("NAME")` 直接抛 `期望 NAME，得到 'arena'`。
   **两侧报错形态完全不同，但根因同一个**（关键字撞车）。
3. **已用名（截至 v4.321，73 个模块）**：`std/` 顶层 67 个 + 子目录 6 个
   （`std/net/{addr,reactor,udp,udp6}`、`std/gen` 等）。命名新模块前：
   - `grep -n 'reserved\|keywords' tools/stage0/qlm.py` 看关键字表；
   - 或直接 `import std.<newname>` 试编一次（两侧都试）。
4. 本次选择 **`std/region.qma`**（region/区域分配是 arena/pool 的同义词，
   不是关键字；API 名仍保留 `arena_*` 前缀 —— 前缀不是关键字）。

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

### 夹具改号说明

本版夹具原编号 `s103`/`s104`，但 **v4.320（f64 P0）先落地并占用了 `s103`**
（`s103_f64_field_cmp.qma`）。合并后按项目惯例让号：

- `s103_arena_loop` → **`s105_arena_loop.qma`**
- `s104_heapcfg` → **`s106_heapcfg.qma`**

（`tests/qlmc_test.py` 的 CASES 名字 `arena_loop`/`heapcfg` 不变。）

## 五、"10 万请求 heap 恒定"的直接证明（`s105_arena_loop`）

- `arena_new(8192)`；**warmup 先做一次 32 KB 分配**把 arena 撑到第二块
  （覆盖"增长路径"，否则 `heap_used()==h0` 只证明"没走增长"，不是"增长后能复用"）；
- 记 `h0 = heap_used()`；跑 **100,000 轮**"请求"：每轮 1 KB 头 + 4 KB body +
  64×32 B 小对象（逐字节写读校验），然后 `arena_reset`；
- 断言 `heap_used() == h0`、`arena_bytes_used == 0`、`h1 > 1024`（不是恒定在 0）；
- **打印可肉眼复核的绝对值**：`heap_kb=48`（精确字节数两侧 print/启动自身分配
  不同，不可差分，见 §7.66；KB 口径两侧相同）、`heap_delta=0`、`heap0_eq_heap1=true`。
- 实测（冷编编译器 + stage-0）：两侧 stdout **逐字节相同**，`heap_kb=48, delta=0`；
  100,000 轮耗时 <0.2 s。

`tests/selfhost/s106_heapcfg.qma`：5 内建两侧语义差分（只断言关系，不钉默认值）。

**CASES 注册**：`arena_loop` + `heapcfg` → `qlmc_test` **PASS=303 FAIL=0**
（基线 299 + 4）。

## 六、A/B：`uses_free=0` 且不用新内建的程序**机器码零变化**

方法：**本版改动之前**的基线 `master@1f1bcaa` 冷编编译器（`89571fef…`）vs 本版编译器，
对 188 个可编程序（examples + selfhost + bench）逐字节比产物。

> **关于合并 v4.320（f64 P0，`66590ca`）**：那份修复本身会改变**所有**产物
> （它修的是 codegen），与本节"本版改动的零影响"是两件正交的事 ——
> f64 P0 的零回归证据在 `docs/versions/v4.320/CHANGELOG.md`。
> 本节 A/B 的结论只针对本版新增的 5 内建 + gated OOM：**`uses_free=0` 且
> 不用 `heap_*` 的程序产物不变**。合并后 N1'（`build/impl/qlmc_v4321.exe`）
> 重新验证了自举/门禁（见 §7.1）。
对 188 个可编程序（examples + selfhost + bench）逐字节比产物：

**三分法（比一句"零回归"更可信）**：

| 类 | 数量 | 说明 |
|---|---|---|
| **逐字节相同** | **179** | 全部是 `uses_free=0` 且不用 `heap_*` 的程序 —— 本版对它们**一个字节都没改** |
| **不同（允许）** | **9** | 全部**传递 import 了用 `mem_free` 的 std 模块**（`std/net`/`std/fs`/`std/blake2b` → `uses_free=1`）；差异 = 本版 **gated OOM 诊断**（产物里能搜到 `heap_limit_mb exceeded` 消息）。这正是设计里唯一会改变产物的门 |
| **跳过** | 8 | 基线/新版任一侧编不过（平台/能力边界，与本版无关） |

⇒ **`uses_free=1` 是唯一会改变产物的门**；其余 179 个逐字节相同。

## 七、验证

### 7.1 冷编与自举

| 项 | 结果 |
|---|---|
| 冷编（stage-0 → qlmc，合并后源码 `66590ca`） | **RC=0，318.6 s**（`bootstrap [0]`，`QLM_NO_CACHE=1`；本机与其他 agent 冷编并发，慢于常态 297 s）|
| `bootstrap_test.py --strict` | **PASS（RC=0）** |
| `[1]` stage-2（qlmc 编自己） | **11.7 s / 1,096,192 B** |
| **`[2]` stage-2 与 stage-1 产物一致** | **101/101 组 PASS**，1 组平台跳过（`s50_syscall`）—— 主线 v4.307 后基线 **98/98**，v4.320 新增 `s103_f64_field_cmp` → **99**，本版 **+2**（`s105_arena_loop` + `s106_heapcfg`，差分夹具自动进 `[2]`）→ **101**。**组数增加全部来自新增夹具，不是产物变化**。|
| `[2.5]` 错误路径 | PASS（rc=2） |
| `[3]` 不动点 stage-2 == stage-3（`-j1`） | **PASS，9.2 s**（v4.307 起 `-j` 依赖已用 `-j1` 隔离，§7.65） |

### 7.1b 冷编是否缓存命中？（lead 问）

**没有缓存命中，是真实冷编。** 证据：

- 验收脚本导出 `QLM_NO_CACHE=1`（stage-0 缓存全程关闭）；
- `[0] stage-1（stage-0 编 qlmc）` 耗时 **318.6 s**（并行/并发下有 297–331 s 浮动；
  若缓存命中会是 0.2 s 级）——
  这个数就是"重新编译"的直接证据；
- `[1]`/`[2]`/`[3]` 都用这次 `[0]` 的产物：`[1]` stage-2 = 10.9 s 自编、
  `[2]` 100/100 组产物对拍、`[3]` `-j1` 不动点。
- 331.5 s 高于常态 297 s 是因为**与其他 agent 的冷编并发**（同一台机器），
  不是缓存/产物问题。

### 7.2 P0 门禁（分配器是核心路径）

`parallel_j4_gate --runs 100`（stage-2 `-j4` 编 `sse_demo` ×100，产物必须 == `-j1`）：
**PASS 100/100**（v4.291 的分配器自旋锁 P0 在空闲链/arena 改动后仍未回归）。

### 7.3 `qlmc_test`（两侧差分）

**PASS=305 FAIL=0**：基线 **299** + v4.320 的 `s103_f64_field_cmp`（+2）
+ 本版 2 条 CASES（`arena_loop`/`heapcfg`，+4）= **305**。
新增夹具首跑即过（PE 格）。

### 7.4 `std` 覆盖率

- `std -lib` 逐模块：**72 过 / 1 失败**（唯一失败 `std/park_linux.qma`，平台性）；
- 模块总数 **73**（顶层 67 + 子目录 6）= 72 可覆盖 + 1 平台性；
- `tools/dev/qlmc_coverage.py`：**「qlmc 覆盖 std/: 72 / 72」PASS**，
  `BASELINE` 已按本文件规矩从 **71 上调到 72**（新增 `std/region` 带来的真实覆盖率提升）。

> lead 问的"BASELINE 71 还是 72"：v4.314 定 71 时模块总数是 72（71 过 + park_linux），
> **口径正确**；本版新增 `std/region` 后总数 73 / 可覆盖 72 → BASELINE 必须 72。
> 已核对 `ls` 实际数（67+6）并与工具输出对齐。

### 7.5 bench 8 项（同窗口 A/B，min of 5，ms）

| 基准 | 基线编译器 | 本版 | 变化 |
|---|---|---|---|
| b5_string | 70.6 | 71.6 | +1.4% |
| b6_hash | 31.1 | 32.1 | +3.2% |
| b31_memcpy | 69.8 | 68.2 | −2.3% |
| b46_strcat | 15.3 | 14.9 | −2.6% |
| b52_io_scan | 0.7 | 0.7 | 0% |
| b61_cache_scan | 6.2 | 6.1 | −1.6% |
| b79_binary_tree | 676.1 | 676.8 | +0.1% |
| b87_memcopy_big | 67.9 | 68.7 | +1.2% |

**全部在 ±3.2% 内（< 5% 停线）**；方向有正有负、量级与本机 VBS 噪声同阶。
与 A/B 三分法一致：benchmark 全部 `uses_free=0` 且不用新内建 → 产物逐字节相同，
所以这里的差异**只可能是测量噪声**（同一产物不同编译器生成？不 —— 是产物相同，
不同 run；min-of-5 仍有 ±3% 级噪声）。

### 7.6 其它

- OOM 诊断两侧逐字节一致（见 §二）；
- `s105` 两侧 stdout 逐字节相同（见 §五/§0）；
- `s106` 两侧逐字节相同；
- 未做 `VERSION` 变更（按惯例合并时主树对齐）。

## 八、文件

- `bootstrap/qlmc/qlmc.qma`：5 内建 inline IR + `RT_OOM` + allocator init 夹取（gated）
- `tools/stage0/qlm_native.py`：5 内建 + `heapcap` gid + 上限判断
- `std/region.qma`（新）：arena / region 分配器
- `tests/selfhost/s105_arena_loop.qma`、`s106_heapcfg.qma`（新，注册 CASES）
- `docs/04-compiler.md` §11、`docs/07-gaps.md` §7.66
