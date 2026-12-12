# v4.289 — P0：stage-2/3 的并行编译会崩**且会静默产出错产物**

- 日期：2026-12-12
- 版本：v4.289
- 任务：查清 v4.287 登记的「`-j>1` + `--check-opt` 偶发内部异常」到底是什么。
- 影响面：`tests/bootstrap_test.py`（stage-2 编译全部改 `-j1`）、
  新增 `tests/parallel_j4_gate.py`、`tests/run_win_tests.py`
  （`case_parallel_j4_gate`）、`docs/06-status.md`（显著警告）、本 CHANGELOG。
  **没有修改编译器源码**（root-cause 未定位，见 §4）。

## 一、归属修正（v4.287 的结论是错的）

v4.287 CHANGELOG 记的是「`--check-opt` 自检在 `-j>1` 下不安全，已强制 `-j1`」。
**错的**：不给任何 flag、连自检代码都不参与的情况下，**stage-2 在 `-j4` 下
同样复现**（见下）。自检的额外分配只是**改变时序、把触发概率抬高**，
不是原因。`--check-opt` 的强制 `-j1` 保留，但注释已改成真实原因。

## 二、失败率与症状（P0 实锤：**能静默产出错产物**）

**判定方法**：同一份源码用 **stage-2**（qlmc 自举的不动点编译器）在 `-j4`
下编 100 次，每次"没崩"的产物与 **`-j1` 参考产物**比 md5（编译必须是确定性的）。

| 结果 | 次数 |
|---|---|
| 正确（md5 == `-j1` 参考） | 79 / 100 |
| 崩溃（`vec index out of bounds` / `内部错误：值 N 未分配位置` / `OP 的 a=<堆指针> 超出 vreg 表`） | 7 / 100 |
| **"成功"但产物 md5 ≠ 参考 = 静默错产物** | **14 / 100** |

⇒ **21% 的编译要么崩、要么静默错产物。**
抽测 3 个错误产物**运行**：rc=1 / rc=8 / rc=124（参考 `sse_demo` 应常驻 → rc=124）
—— 即**错产物不仅字节不同，运行行为也已损坏**。这不是无害差异。

**不对称性（关键）**：

| 编译器 | 由谁生成 | `-j4` × 100 编 sse_demo |
|---|---|---|
| **stage-1** | stage-0（Python 后端） | **0 坏**（另 `-j8` 0/60） |
| **stage-2/3** | qlmc 自己（不动点） | **21 坏**（7 崩 + 14 静默错） |

同源码、同 IR（9 个关键函数 `irdump` 逐字节相同）、同运行库字节
（`_gen_*` 是字节常量发射）、`-j1` 下两者产物 md5 相同、`--trace` 1721 行逐行相同。
**唯一差异 = 谁编译的编译器** ⇒ **qlmc 为自己源码生成的机器码在并行场景下有缺陷**，
且缺陷在 `-j1` 下不可观测。

## 三、止血 + 门禁（已落地）

1. **`bootstrap_test.py` 里所有 stage-2 的编译调用改 `-j1`**：
   `[2]` 的 88 组产物对拍、`[2.5]` 错误路径、`[3]` 不动点（本来就是 `-j1`）。
   之前 `[2]` 用默认并行 → **门禁自己有 21% 概率随机红/绿**，现在稳定。
2. **新增门禁 `tests/parallel_j4_gate.py`**：参考 = stage-2 `-j1` 产物；
   然后 stage-2 `-j4` 重复 `--runs` 次，要求 **不崩 + 产物 md5 == 参考**。
   默认 `--runs 60`（按 21% 坏率 → 抓到概率 ≈ 100%），负载
   `examples/sse_demo.qma`（实测 21% 坏率）。
   已接进 `run_win_tests.py::case_parallel_j4_gate`（`test_qlmc()` 之后，
   此时 `build/bootstrap/stage2.exe` 已由自举链产出；不存在则 SKIP）。
   本地实测：stage-2 → **FAIL 5/30**（全是静默错产物）；stage-1 → PASS 30/30。
3. **`docs/06-status.md` 顶部加显著警告**：修好前所有"产物字节"断言
   （bootstrap `[2]` / qlmc_test 逐字节 / bench 校验和）**必须 `-j1`**；
   并写明"CI 绿 ≠ 产物对"这一洞。
4. **`s3_manyfns` 不敏感（0/120）已记**：200 个小函数的夹具抓不到这个缺陷 ——
   **"用错夹具等于没门禁"**（与 v4.269 的"两连 parfor 被 print 切开危险块"同族）。

## 四、Root-cause 调查（**未定位**，限时交付：排除清单 + 线索）

### 已排除（都有实跑证据）

| 假设 | 证据 |
|---|---|
| 自检代码/额外分配是原因 | 无 flag 的 stage-2 也 5/60；自检函数缩成空函数仍 1/30 |
| 堆分配器竞态 | 8 线程 × 240k 次 / 16 线程 × 320k 次并发 vec 分配压测 **0 失败**；`--heap-mb 64/512/1024` 失败率不变 |
| OOM / 堆布局 | 同上；无 allocator OOM 退出（rc=3 从未出现） |
| lowering 逻辑差异 | stage-1/2 对 `_compile_range`/`_opt`/`_lower_spawn`/`_alloc`/`_emit_fn` 等 9 个函数 `irdump` **逐字节相同** |
| 运行库字节差异 | `_gen_*` 全是字节常量发射，两编译器产出相同 |
| **泛型全局状态 `SW_GT_*`**（lead 候选） | 给 `_gt_set_bind` / `_gt_add` / `SW_GT_EXPANDING` 写点加 eprint 后编 `sse_demo`：**GTW 写入 0 次**（qlmc 子集 S20 不支持泛型 → 这些写点是死代码）；且 `_expand_all` 在并行段之前（parse/expand 阶段） |
| 简单 spawn/join 语义 | 8 参 spawn（含 6 个 vec 实参）、spawn-in-loop、join 等 worker、共享 arena 写 + join 后校验：各 0/100、0/20 失败 |

### 有效线索

* **`spawn` 之间加 `sleep_ms(3)` → 0/60**（worker 仍全程并发，只错开启动时刻）
  ⇒ 竞态窗口在「**连续快速 spawn / 线程启动窗口**」，不是 worker 稳态执行。
* **错产物 vs 参考产物字节 diff**：文件大小不同（如 24064 / 26624 vs 27136，
  差值是 512 的倍数）⇒ **输出里有些函数整段缺失/长度不同**（PE 头 section size
  字段同步变化）—— 指向**主线程组装阶段读到的 `hdr`（每函数代码偏移/长度表）
  不完整或错位**，而不是某一条指令被错编。
* 失败症状跨所有阶段（`lower`/`opt` 各 pass/`alloc`/`emit` 都有），
  且 IR 操作数里出现**堆指针**（`OP 16 的 a=16878768`）⇒ 编译器自己的数据
  被写脏，与"组装表被写坏"一致。

### 建议的下一步（未做，时间盒到）

1. 在 `_compile_range` 主循环里对 `hdr` 的每函数槽做**写后自检**（fi 单调、
   `coff/len/loff/nloff/foff/nfix` 落在 arena 内、`coff` 与预期递增一致），
   在 `-j4` 下跑：能把"哪一层写坏/哪个 fi 的槽被覆盖"直接打出来。
2. 用错产物的 section 尺寸差反推"丢了哪些函数"（按 `--trace` 的 fn idx
   与实际代码尺寸对齐），再对照该函数被哪个 worker 写。
3. 在 `spawn` 后与 worker 首次分配处插桩，确认"启动窗口"里哪个共享结构
   （`hdr` 控制字 / `arb` / 分配器游标）被并发写。

## 五、影响与纪律

* **产线 `stage-1` 目前干净（0/100）**，所以历史上 "CI 绿" 的产物断言
  仍然可信；但 **bootstrap 链的 `[2]` 之前默认并行**，已改 `-j1`。
* **修好之前禁止**用 `-j>1` 的 stage-2/3 产物做任何字节断言或性能基准。
* 这个 P0 的性质是：**"编译器在并行下可能产出错产物"** —— 它意味着
  "CI 绿" 不再等价于 "产物对"。新增的 `parallel_j4_gate` 把"偶发"变成
  "每次 CI 必测"，是本版最重要的产出。

## 六、复现（脚本化）

```bash
# 直接门禁（Linux/wine 需指定 stage-2 路径；Windows 默认 build/bootstrap/stage2.exe）
python3 tests/parallel_j4_gate.py --stage2 /path/to/stage2.exe --runs 30

# 手工最小复现（100 次采样）
python3 tests/parallel_j4_gate.py --stage2 build/bootstrap/stage2.exe --runs 100
# 预期（v4.289）：FAIL，约 20% 失败；其中多数是"产物不同"（静默错产物）
```

## 文件

- `tests/bootstrap_test.py`（stage-2 的 3 处编译调用 → `-j1` + 原因注释）
- `tests/parallel_j4_gate.py`（新增，独立门禁脚本）
- `tests/run_win_tests.py`（`case_parallel_j4_gate`）
- `docs/06-status.md`（§0 显著警告）
