# v4.267 — 内建实参个数写错时，qlmc 编译期自己崩（编译器健壮性）

- 日期：2026-12-12
- 版本：v4.267（base `b967915` = v4.264）
- 任务：**编译器健壮性** —— `_lower_builtin` 读实参前不校验个数，
  少给实参时**编译器自己**崩在 vec 越界（不是语义分叉，stage-0 侧不需要改）。
- 影响面：`bootstrap/qlmc/qlmc.qma`、`tests/qlmc_test.py`、
  `std/ucore.qma`（连带发现的一处非法调用）、本文件。

## 现象

```
fn main() { print(tcp_recv(0)) }
```

| 编译器 | 结果 |
|---|---|
| stage-0 | `[qlm] 编译错误：tcp_recv 需要 2 个实参`，rc=1 |
| **qlmc（修前）** | **`quelmara: vec index out of bounds (fail-fast)`**，rc=1 —— **编译器自己崩了** |

同形态至少还有 `udp_recvfrom(0)`（需 2）、`tcp_send_n(0, "x")`（需 3）、
`substr("abc", 0)`（需 3）、`mem_copy(p, p)`（需 3）、`fs_mkdir("a","b")`（多给）、
`now_ns(1)`（0 参多给）。症状看起来像"运行期错误"（rc=1 + 运行库诊断），
实际发生在**编译期**：用户代码一句话就能让编译器挂掉。

## 根因

`_lower_builtin` 的几十条分派分支直接读 `nd.b` / `nd.c` / `nd.n`（实参节点号，
缺省 `-1`），**没有判空**。少给一个实参时那些字段是 `-1`，
`_lower_expr(fc, -1)` 拿 -1 当节点号去 `fc.nodes.get(-1)` → **vec 越界**。

`E_CALL` 的实参打包规则（`_call_node`）：前 4 个在 `b/c/n/slot`，第 5 个起挂
`nx` 链；所以"缺实参"与"多给实参"都不能只看前四个字段 —— 计数要用
**已有的 `_call_args(fc, nd)`**（b/c/n/slot + nx 链）。

## 排查：两步交叉验证（不是只按代码猜）

1. **静态扫**：对 `_lower_builtin` 每条 `bn ==` 分支，抽出它读了哪些实参字段
   （含跟进 `_bi_*(fc, nd)` 这类把整节点传下去的 helper），得到"最小实参"；
2. **用 stage-0 逐条对齐**：对每个当前无校验的内建各编一次 `NAME()`，
   读 stage-0 自己的 **"需要 N 个实参"** 诊断，回溯校验第 1 步。

第 2 步**纠正了 4 个推导错误**：`fs_mkdir` / `fs_remove` / `read_text` 一开始
按共用 helper `_lower_fs_builtin` 的字段读法推成 2，实际都是 **1**
（只有 `write_text` 是 2）—— 共享 helper 的字段读法不能按内建归并。

## 做法：一处收口（方案 A）

* 新增 `_builtin_arity(bn) -> int`：字符串 if 链表，返回期望实参个数；
  `-1` = 本表不管。**表放在独立函数里** —— `_lower_builtin` 贴
  `SLOT_TEMP(416)`（`08-handoff.md` §4.1），表不能是它的局部。
* 新增 `_check_builtin_arity(fc, nd, bn)`：用 `_call_args` 数个数，不等则
  `eprint("qlmc: 内建 " + bn + " 需要 N 个实参，给了 M 个")` + **`exit(2)`**
  （qlmc 编译期错误的约定，与 v4.86 用户函数实参检查同款）。
* `_lower_builtin` 顶部只加**一行**调用：`_check_builtin_arity(fc, nd, bn)`，
  **零个新局部变量** —— 416 帧用量不变（冷编实测通过，无"需要 N 个槽"报错）。

### 三个关键判据决定

1. **用 `!=`（双向）而不是 `>`**：stage-0 对"多给"同样拒绝
   （实测 `tcp_accept(1,2)` / `mem_alloc(1,2)` / `substr(s,0,1,9)` 全报错），
   只查"少给"会留下另一半分叉。
2. **`cores` / `spin_hint` 有意放过**：stage-0 **接受**多余实参
   （实测 `cores(1)` 编得过）。qlmc 若拒绝就是**反向新分叉**，比漏检更糟。
3. **rc=2**（qlmc 侧）：stage-0 是 rc=1，两侧 rc 本来就不同口径；
   qlmc 的编译期错误一律 2，与 v4.86 一致。

## 完整清单（91 个内建名 = 87 个公开 + 4 个内部）

**A. 本次补进表（68 项）**

| 期望实参 | 个数 | 内建 |
|---|---:|---|
| 0 | 9 | `now_ns` `thread_yield` `udp_open` `udp_open6` `wall_ms` `cpu_aes` `cpu_pclmul` `target_arch` `target_os` |
| 1 | 24 | `chr` `cstr` `eprint` `file_exists` `file_size` `fs_mkdir` `fs_remove` `mem_alloc` `mem_load_acq` `net_config` `read_text` `sleep_ms` `static_word` `str_alloc` `str_from_bytes` `str_ptr` `tcp_accept` `tcp_close` `tcp_listen` `tcp_listen6` `tcp_peer_raw` `to_f64` `to_float` `to_int` |
| 2 | 19 | `atomic_add` `mem_free` `mem_load32` `mem_load64` `mem_load8` `mem_ptr` `mem_store_rel` `mem_str` `mem_xchg` `mem_zero` `str_from_mem` `tcp_connect` `tcp_recv` `tcp_send` `thread_start` `udp_bind` `udp_recvfrom` `udp_recvfrom6` `write_text` |
| 3 | 13 | `atomic_cas` `mem_chr` `mem_cmp` `mem_copy` `mem_diff` `mem_move` `mem_store64` `mem_store8` `substr` `tcp_recv_to` `tcp_send_n` `udp_recvfrom6_to` `udp_recvfrom_to` |
| 4 | 3 | `tcp_send_n_to` `udp_sendto` `udp_sendto6` |

**B. 本来就有校验（17 项，表里返回 -1，不动它们）**

`xmm_load` `xmm_store` `xmm_mov` `xmm_pxor` `aesenc` `aesenclast` `pclmulqdq`
`pshufb` `pand` `por` `pslldq` `psllq` `psllw` `psrldq` `psrlq` `psrlw`
（校验在 `_bi_xmm_*` 里，另外还要求槽号是**字面量**）、`syscall`（1..6 变长）。

**C. 按 stage-0 有意放过（2 项）**：`cores`、`spin_hint`（见上）。

**D. 内部/预置（4 项）**：`args`（已有"不接受实参"检查）、`_qlm_argc`、
`_qlm_argv_at`、`_qlm_interp_str`（由预置代码按正确个数生成）。

## 连带发现并修复：`std/ucore.qma` 的非法调用

新校验一上线就把这一处暴露出来：

```
std/ucore.qma:150:    mem_free(ctx)          ← 只给 1 个；契约是 mem_free(ptr, n)
```

**stage-0 一直拒绝它**（`mem_free(ptr, n) 需要两个实参`），只是从来没人用
stage-0 编过这个模块 —— qlmc 因为"没校验"把它编过了，于是这个非法调用被
掩盖至今（"qlmc 更宽松"本身就是分叉，只是方向相反）。

修法：`mem_free(ctx, UCORE_CTX_WORDS * 8)` —— 与 `ucore_ctx_new()` 里
`mem_alloc(UCORE_CTX_WORDS * 8)` 配对。修后**两侧都能编过**。

全仓（`std/` `tests/` `examples/` 共 200+ `.qma`）重新扫描后，**只有这一处**
非法调用。

## 验证

冷编：`python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma
--target win -o build/impl/qlmc.exe` → 成功，**4m57s**，6527488 字节，
md5 `3b97f391c03a`（基线 `afb16543d05a` 未覆盖）。**无 416 帧超限报错**。

| 项 | 结果 |
|---|---|
| 三个形态（`tcp_recv(0)` / `udp_recvfrom(0)` / `tcp_send_n(0,"x")`） | qlmc **rc=2** + `qlmc: 内建 X 需要 N 个实参，给了 M 个`；stage-0 rc=1 + 诊断 |
| 7 个拒绝型断言（含 `mem_copy` / `substr` / 多给实参 / 0 参多给） | 全部两边都拒绝 + qlmc 诊断点名内建与个数 |
| 合法调用（0/1/2/3 参各一） | 两个编译器都接受（不误伤） |
| `tests/qlmc_test.py --qlmc build/impl/qlmc.exe` | **PASS=228 FAIL=0**（本分支基线 213；新增 15 条断言 = 7×2 + 1） |
| 同一套用例跑**基线**编译器 | 新断言段**全红**（qlmc 崩在 vec 越界、rc=1 不是 2）—— 改前必红 |
| `std/**/*.qma` 全量 `-lib` | **70/71**，唯一失败是 `std/park_linux.qma`（按设计排除，与基线一致） |
| `tests/selfhost/s*.qma` 全量 PE 编译 | 79 个，失败集合与基线一致（仅 `s50_syscall`，PE 上按设计拒绝 syscall） |
| `bootstrap_test.py --strict` | 交 CI（本地要再冷编两次，按 `05-toolchain.md` §6.1 不在本机跑） |

## 为什么一直没发现

1. 崩溃消息是**泛化的** `vec index out of bounds`，看起来像运行期错误，
   不像"少了一个断言"那么显眼；
2. 没有任何用例覆盖"实参给错"这条**编译失败**路径（它也进不了 CASES：
   拒绝型用例本身编不过，产不出可执行文件）；
3. stage-0 一直是对的 —— 所以"两侧差分"完全看不到它（分叉是"一边崩、
   一边干净报错"，而差分测试只跑**能编过**的用例）。

## 待办（本版不做）

1. **门禁：「`_lower_builtin` 的分派内建数 == `_builtin_arity` 表项数」**。
   现在靠 `_builtin_arity` 函数头那句强制性注释提醒"新增内建必须加一行"，
   但这正是 v4.256 §7.58 的教训 —— **纪律不写进门禁就会重犯**。
   建议加进 `tools/dev/check_cases.py` 或新开一个文本门禁（纯文本扫，秒级）：
   扫 `bn == "..."` 的名字集合 vs `_builtin_arity` 里的名字集合，差集即报 FAIL。
2. 其余 0 参内建（`cores` / `spin_hint`）在 stage-0 侧也不校验 ——
   要么两侧一起收紧，要么维持现状，留待"统一核心"后续版本决定。
3. `bootstrap --strict` 不动点由 CI 确认。
