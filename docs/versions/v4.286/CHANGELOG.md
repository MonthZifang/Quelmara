# v4.286 — `map[str]V` 的键按指针比较：运行期拼的键永远查不到

- 日期：2026-12-12
- 版本：v4.286（base `ca2283a` = v4.285）
- 任务：**统一核心** —— 定位并修 v4.284 `cases_cover.py` 挖出的 `tests/` 顶层分叉。
- 影响面：`bootstrap/qlmc/qlmc.qma`（`_map_slot_of` 的键比较分派、`_map_set`/`_map_del`
  传未 pin 的键、`_bi_tcp_recv` 增加容忍模式）、新夹具
  `tests/selfhost/s93_map_str_key.qma`、`tests/qlmc_test.py`（`CASES` 追加）。

## 一、5 条候选分叉的定位结论

| 夹具 | 结论 | 根因 |
|---|---|---|
| `t110_session`（PE+ELF） | ✅ 真分叉，已修 | `map[str]V` 键**指针比较**（见下） |
| `t127_kv`（PE） | ✅ 真分叉，已修 | **同一个根因**（重放时 `del` 用的键是运行期 `substr` 拼的 → 删不掉 → len 多 1） |
| `t165_recvtimeout`（PE） | ✅ 真分叉，已修 | `tcp_recv_to` 把**超时当致命错误** fail-fast（rc=6），stage-0 返回空串 |
| `t167_sendtimeout`（PE） | ⏳ 真分叉，**本版不修** | `tcp_send_n_to` 用 `SO_SNDTIMEO` + fail-fast；stage-0 是 select-then-send（见"本版不修"） |
| `t132_timer` | ❌ **不是分叉**（v4.285 上连跑两次都 `timer ok`，PE/ELF 四格全等） | 疑似 v4.285 之前的一次性/已被 v4.285 修掉的形态 |
| `t165/t167` 的 ELF 格 | ❌ 不是语义分叉 | qlmc ELF **本来就没有网络**（§7.61 / v4.235 的 IAT 编译期拒绝），stage-0 ELF 有；属**已知能力缺口**，不是本版引入 |

> 教训：`cases_cover.py` 给出的"可疑清单"是**候选**，必须逐条用四格复核 ——
> 这次 5 条里 2 条（t132、ELF 格）复核后不是分叉。

## 二、根因：`map[str]V` 的键是**指针相等**，不是内容相等

qlmc 的 map 是线性探测表，`_map_slot_of` 里比较键用的是 `OP_JCMP je`：

```
  key = LOAD slot+0        ; 槽里的键（句柄）
  JCMP je key, k → lfound  ; 相等就命中
```

对 **int/bool 键**这是正确的（值相等）；对 **str 键**就是**指针相等** ——
只有互相内联的**同一个字面量**才匹配。实测（`irdump` + 最小探针）：

```
let m = map[str]int.new()
m.set("a" + "b", 7)      // 运行期拼出来的键（新对象）
print(m.has("ab"))       // qlmc: false        stage-0: true
print(len(m))            // 两边都是 1（确实写进去了）
```

于是整条链都坏：`has` 查不到、`get` 走 fail-fast（`map key not found`）、
`set` 为内容相同的键**重复插入**、`del` 删不掉。

stage-0 的口径是**内容比较**：`docs/07-gaps.md` §1 写着「map[K]V … str 走内容
语义」，`tools/stage0/qlm_native.py` 的 `__map_set/__map_get` 也是按内容。

`t110_session` 的键是 `session_key = sid + "\x1f" + key`（运行期拼），
`t127_kv` 重放时 `del` 的键来自 `substr` 解析 —— 两条都是运行期键，
而普通字面量键的用例一直是对的，所以这个 bug 藏了很久（v1.41 起）。

### 修法

1. `_map_slot_of` 增加键类型分派：`kty == TY_STR` 时走 `RT_EQ`（内容比较，
   返回 0/1）再判非零；标量键保持整数比较。判据取**键表达式自己的** `vty`。
2. **`set`/`del` 必须传未 pin 的键**：`_pin` 只搬值不搬类型（新 vreg 一律
   `TY_INT`），传 pin 过的键会让类型分派退化成指针比较 —— 这是修完第一处后
   `t127` 仍然红的原因（`del` 走 `_map_del` 的 `kp`）。`get`/`has` 原本就传
   未 pin 的键，所以它们先好了。

## 三、`tcp_recv_to`：超时必须当"0 字节"，不是致命错误

qlmc 的 `_bi_tcp_recv_to` 先 `setsockopt(SO_RCVTIMEO)`，再调用**普通** recv，
而普通 recv 对 `SOCKET_ERROR` 一律 `_net_fail_if_neg1(..., 6)`。
Windows 上超时正是返回 `SOCKET_ERROR + WSAETIMEDOUT(10060)` —— 于是
**超时一到就把进程 `exit(6)`**，`t165` 的 `rc=6` 就是这条。

stage-0 的 `__tcp_recv_to` 注释写得很清楚：

> 超时后 recv() 返回 -1（EAGAIN/EWOULDBLOCK），这里返回**空串**而不是
> fail-fast：调用方（recv_all 系列）靠 len==0 停循环。真正的连接错误
> （ECONNRESET 等）同样返回空串 —— TCP 上区分"超时"和"连接断了"对循环
> 语义没有区别，都要停。

修法：`_bi_tcp_recv` 增加 `tol` 参数。`tol==1`（`tcp_recv_to`）时先符号扩展
（Win64 的 int 返回只写 eax，-1 在 rax 里是 `0x00000000FFFFFFFF`），
`se < 0` 归零 → 长度头写 0，返回空串；`tol==0`（普通 `tcp_recv`）保持 fail-fast。

## 四、本版不修：`t167_sendtimeout`（下一版）

`tcp_send_n_to` 现在用 `setsockopt(SO_SNDTIMEO)` + 普通 send（fail-fast），
两处都不对齐：

1. **`SO_SNDTIMEO` 对阻塞 send 不可靠** —— stage-0 的注释实测过：
   「它只对"第一次" send 生效，对端窗口关死后（零窗口）阻塞中的 send
   **完全不理会**这个超时 —— 设 5 s 也照样挂 40 s 以上」；
2. 超时/失败应返回**已发送字节数（可为 0）**，不是 fail-fast（t167 断言
   `send_all_to` 短写、`send_to` 返回 0）。

stage-0 的做法是「**先等可写、再发**」：每轮 `select`（Windows）/`poll`
（Linux）等 `ms` 毫秒，确认可写再 send。qlmc 要做等价实现需要一个
select 内建 + 循环，属独立改动，按范围纪律单独一版（v4.287）。
`t167` 的 ELF 格是已知能力缺口（qlmc ELF 无网络），不在修复范围。

## 五、结构与教训

> **"两张表"的又一次变体：同一个比较点要按类型分派，而类型信息在链路上被
> 抹掉了。** `_pin` 造的新 vreg 只搬值不搬类型（一律 `TY_INT`），于是"按
> 键类型选比较方式"这种逻辑只要某一处传了 pin 过的值，就会**静默退回**
> 到标量比较。修的时候不能只改比较点，还要把**调用链上每个传参点**都过一遍。
>
> 推论（判据写法）：这种"按类型分派"的判据不要从**被传进来的值**上取类型
> （它会经过 pin/copy 掉类型），要么在**类型还在的最早位置**取、要么显式
> 传一个 `kty` 参数。本版选的是前者（在 `_map_slot_of` 里读 `k0` 的 vty，
> 并保证调用方传未 pin 的键）。

## 六、验证

冷编 `build/impl/qlmc.exe`：4m58s，6574592 字节，md5 `e478385089cd`
（基线 `632d6fd4…` 未覆盖）。

| 项 | 结果 |
|---|---|
| s93_map_str_key（新夹具） | PE **IDENTICAL**、ELF **IDENTICAL** |
| t110_session | PE 四格 **OK**（`session ok`） |
| t127_kv | PE 四格 **OK**（`kv ok`） |
| t165_recvtimeout | PE 四格 **OK**（`recv timeout ok`，改前 `rc=6`） |
| t132_timer | PE/ELF 全 OK（**确认不是分叉**） |
| 改前必红 | 最小探针 `m.set("a"+"b",7); m.has("ab")` → 基线 `false`；`t165` 基线 `rc=6` |
| `tests/qlmc_test.py --qlmc build/impl/qlmc.exe` | **PASS=256 FAIL=0**（本 worktree 基线 254 + s93 的 2 条） |
| `std/**/*.qma -lib` | **70/71**（唯一失败 `std/park_linux`，按设计） |
| `tests/selfhost/s*.qma` 全量 PE 编译 | **89 个**，失败集合不变（仅 `s50_syscall`） |
| `bootstrap_test.py --strict` | **PASS**（含不动点 `stage-2 == stage-3`；`[2]` **88/88 组**） |
