# v4.297 — `read_text` 的固定缓冲上限：PE/ELF 后端读取策略分叉收口

- 日期：2026-12-13
- 版本：v4.297
- 任务：**第一阶段「统一核心」**，收 objective 待收口项 ④「`read_text` 1 MiB 上限」
  （实测阈值是 **4 MiB**；见下）。
- 影响面：
  - `tools/stage0/qlm_native.py`：`__read_text` 的 **POSIX 分支**改成
    `lseek` 量大小 + 按大小分配 + **循环 read 到 EOF**；
  - `bootstrap/qlmc/qlmc.qma`：`_bi_read_text_elf` 同口径重写（+ 过期的
    `_bi_read_text_dispatch` 注释同步）；
  - `tests/selfhost/s96_read_text_big.qma`（新夹具 ×1）、`tests/qlmc_test.py`；
  - `docs/02-language.md`（内建表 read_text 行）、`docs/07-gaps.md` §4.3（标已修）。

## 一、先复测：四格矩阵 + 确切阈值

**探针**只有一行 `print(len(read_text(文件)))`；文件是已知的 16 字节循环填充，
尺寸覆盖 1 MiB−1 / 1 MiB / 1 MiB+10 / 2 MiB / 4 MiB−1 / 4 MiB / 4 MiB+10 /
5 MiB+10 / 8 MiB+3 / 32 MiB / 64 MiB。四个格子 = {stage-0, qlmc} × {PE, ELF}。

| 文件大小 | stage-0 PE | stage-0 ELF | qlmc PE | qlmc ELF |
|---|---|---|---|---|
| 1,048,575（1 MiB−1） | 精确 | 精确 | 精确 | 精确 |
| 1,048,586（1 MiB+10） | 精确 | 精确 | 精确 | 精确 |
| 4,194,303（4 MiB−1） | 精确 | 精确 | 精确 | 精确 |
| 4,194,304（4 MiB） | 精确 | 精确 | 精确 | 精确 |
| **4,194,314（4 MiB+10）** | 4194314 | **4194304** ❌ | 4194314 | **4194304** ❌ |
| **5,242,890（5 MiB+10）** | 5242890 | **4194304** ❌ | 5242890 | **4194304** ❌ |
| 8,388,611（8 MiB+3） | 8388611 | **4194304** ❌ | 8388611 | **4194304** ❌ |
| 32 MiB / 64 MiB | 33554432 / 67108864 | **4194304** ❌ | 同左 | **4194304** ❌ |

- **确切阈值 = 恰好 4,194,304 字节（4 MiB）**。≤ 4 MiB 精确；> 4 MiB 在 ELF
  两侧**静默截断到 4,194,304**：`rc=0`、**stderr 0 字节**、无任何诊断；
  读回内容是文件前 4 MiB 的合法前缀（不是读坏）。
- **不是 1 MiB** —— objective 里写的「1 MiB 上限」是 v4.242 之前的旧口径；
  v4.242 把 ELF 固定缓冲抬到 4 MiB（所以这次要重新测阈值，不能照抄旧数字）。
- PE 两侧到 64 MiB 都完整（PE 无上限，至少到 64 MiB）。

## 二、判定：**不是平台 API 上限，是后端读取策略分叉 → 按规则要修**

- ELF 两侧实现（stage-0 `__read_text` POSIX 分支 / qlmc `_bi_read_text_elf`）
  都是：`openat` → `alloc(4 MiB+9)` → **单次 `read` 最多 4 MiB**。
  Linux `read(2)` 对普通文件**没有** 4 MiB 限制 —— 这个 4 MiB 是实现里写死的
  缓冲，不是平台能力。
- PE 两侧（stage-0 `__read_text` Windows 分支 / qlmc `_bi_read_text`）都是：
  `CreateFileA` → `GetFileSize` → `alloc(size+9)` → `ReadFile(size)` —— 按大小
  分配，所以无上限。
- 即：**同一平台上两个编译器口径一致（不是编译器分叉），但 PE/ELF 两个后端
  用了不同策略**（按大小 vs 固定缓冲）。按"差异来源是两侧读取策略不同 → 真
  分叉，要修，统一成循环读到 EOF"的判据，本版修掉。
- **风险方向**：这是"Windows 上跑得通、Linux 上悄悄出错"——比反过来危险。
  v4.242 的 `lexdiff`（`exit` 截成 `exi`）就是这条；而且 **qlmc ELF 读自己源码
  也走 `read_text`**（`_read_text` helper），源码涨过上限时编译器不会报错，
  只会基于被截短的文件工作。

## 三、修法：ELF 两侧统一为「lseek 量大小 + 循环 read 到 EOF」

```
openat(AT_FDCWD, path, O_RDONLY)
  → size = lseek(fd, 0, SEEK_END)        # 量大小（stage-0 self.sc["lseek"]、qlmc syscall 8）
  → lseek(fd, 0, SEEK_SET)               # 回卷
  → buf = alloc(size + 9)
  → while total < size:                  # 循环是必需的（read 允许短读）
        got = read(fd, dp + total, size - total)
        got <= 0 → fail-fast（rc=1）
        total += got
  → buf[0..8] = total（长度前缀）；dp[total] = NUL；close(fd)；return dp
```

- **PE 两侧不动**（`GetFileSize` + `ReadFile` 本来就无上限、无缺陷；不引入
  不必要风险）。
- **不可 seek 的输入**（管道 / `/dev/stdin`）：`lseek` 返回负 errno →
  **明确 fail-fast**（stage-0 打 `read_text() failed (fail-fast)` 到 stderr 并
  `exit 1`；qlmc 是既有的静默 `exit 1` 口径 —— 两个编译器在 stdout/rc 上一致，
  stderr 差异是既有行为）。**行为收紧**：以前这类输入能读前 4 MiB，现在直接
  明确失败。**宁可失败，也不产出截断数据。**
- **帧槽风险**：qlmc 的 `_bi_read_text_elf` 是**每调用点内联**的 IR，这次多了
  循环与几个 `_pin`。实测 `read_text` 调用点只有 3 处（`std/staticfile`、
  `std/net/dns`、qlmc 自身 `_read_text` helper），`std -lib` **70/70** 与
  `bootstrap --strict` 均通过 —— 没有函数被顶过 416 槽。

## 四、夹具 `s96_read_text_big`：自包含，不提交大文件

程序内用字符串倍增造内容（`16 → 32 → …`，切到目标长度）→ `write_text` 落盘
→ `file_size` 校验 → `read_text` 读回 → 校验 `len` / 首字节 / 末字节 /
**旧 4 MiB 墙两侧的字节**（`back[4194303]`、`back[4194304]`）/ 整体 `==` →
`fs_remove` 清理。两档尺寸：

- `1 MiB + 10` —— 旧「1 MiB」口径的边界；
- **`5 MiB + 10`** —— 越过旧 ELF 4 MiB 硬墙（本夹具的核心档）。

路径用 `build/_s96_read_text_big.tmp`（两平台都有 `build/`，避免 `/tmp` 在
Windows runner 上不存在 —— v4.254b 的教训）。夹具注册进 `CASES`，因此自动进
`elf_diff.py`：**PE 与 ELF 都跑**（这个分叉在 PE 上根本看不见）。

## 五、验证

| 项 | 结果 |
|---|---|
| **改前必红**（HEAD 两编译器 × ELF + 本夹具） | stage-0 ELF 与 qlmc ELF 均输出 `1048586 / 0 / 4194304 / -4 / 0`（5 MiB 档 len 被截成 4194304、断言 -4 失败）；**两侧改后均** `1048586 / 0 / 5242890 / 0 / 0 / s96 ok` |
| `qlmc_test --qlmc <修改后编译器>` | **PASS=266 FAIL=0**（本分支基线 **264** 实测确认；新增夹具 +2）。**热编链**（`qlmc_new`）与**冷编产物**（`build/impl/qlmc.exe`）各跑一遍，两遍都是 266/0 |
| `std/**/*.qma` 全量 `-lib` | **70 PASS + 1 平台排除**（`std/park_linux`）= **70/70**，无帧槽退化 |
| `tests/selfhost/*.qma` 全编 | 97 个夹具 / **93 可执行**：**92 PASS + 1 按设计拒绝**（`s50_syscall`）+ 4 个无 main 依赖模块跳过 |
| 自举不动点（热链） | `stage2 == stage3` 逐字节相同（md5 `a226d948be18cd4a4d1d5a40124edb7a`，1,065,984 字节） |
| 冷编（stage-0 编修改后的 qlmc） | **PASS**，304.8 s，6,692,864 字节，md5 `873fef090dc9bbe3c6ba1f7046325449`（=`build/impl/qlmc.exe`；由**修改后的 stage-0** 冷编） |
| `python3 tests/bootstrap_test.py --strict` | **PASS 全绿**：`[0]` stage-1 303.4s / `[1]` stage-2 7.0s（1,065,984 B）/ `[2]` stage-2 与 stage-1 产物一致 **92/92 组**（+1 平台跳过 `s50_syscall`）/ `[2.5]` 错误路径 rc=2 / `[3]` 不动点 **PASS** |
| `python3 tests/parallel_j4_gate.py --stage2 build/impl/stage2.exe --runs 60` | **PASS：60 次 `-j4` 编译全部成功且产物 == `-j1` 参考**（累计失败 0） |
| `tests/elf_diff.py --allow-known-red`（修改后编译器，119 例含 s96） | **PASS=115 SKIP=1 KNOWN-RED=3 FAIL=0（119/119）**；新夹具 `read_text_big` **逐字节一致**。3 条 KNOWN-RED = 既有 ELF 能力缺口（`s22_f64print` 的 f64 字面量 / `tcp_connect_fail` / `sendtimeout` 的 ELF 无网络），非本版引入 |

## 六、边界与未做

- **不可 seek 输入不再支持**（行为收紧，已在 `02-language.md` 与 §4.3 写明）。
  如果将来需要 `/dev/stdin`，应走"分块读到 EOF + 不可增长缓冲"的独立设计，
  而不是回到固定上限。
- **文件在"量大小"与"读"之间变化**：变小 → 循环遇到意外 EOF → fail-fast；
  变大 → 只读 `size` 字节（与 PE 的 `GetFileSize` 口径一致）。
- **上限仍受堆**：qlmc 默认 256 MB、stage-0 默认 512 MB；超堆是既有的
  `heap_limit_mb exceeded` fail-fast，不是静默截断。
- stage-0 的 **arm64 目标**同样适用（`self.sc["lseek"]` 在两张 syscall 表里
  都有：x86-64=8、aarch64=62）。本机没有 arm64 运行环境，未做实跑验证。
