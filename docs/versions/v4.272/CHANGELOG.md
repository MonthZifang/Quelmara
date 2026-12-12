# v4.272 — `t198` 的"空断言"改成真负例 + 全仓空断言普查

- 日期：2026-12-12
- 版本：v4.272
- 任务：把 v4.262 顺带发现的"`tcp_connect` 失败路径零覆盖"（`t198` 的
  `badhost_neg=1` 是夹具自己打的字符串）从**假断言**升级成**真负例**；
  并做一次全仓「空断言」普查。
- 影响面：`tests/t198_qlmc_tcp_connect.qma`、`tests/tcp_connect_e2e_test.py`；
  本 CHANGELOG。

## 缺陷：断言是空的

改前 `t198` 的第 5 段：

```quelmara
// ---- 5. 不存在的域名：getaddrinfo 返回非 0，必须 fail-fast ----
// 这里不能真调（fail-fast 会 exit），所以只验证"合法域名能连上"
// 已经说明 getaddrinfo 被正确调用了。负例由 Python 端单独验证。
print("badhost_neg=1")
```

而 Python 端所谓"单独验证"是：

```python
if "badhost_neg=1" in p.stdout:
    ok("不存在的域名被拦下（getaddrinfo 非 0 → fail-fast）")
```

夹具**无条件**打这行、驱动**只 grep 这行自己打的字符串** —— 什么都没验。
v4.262 修的 `tcp_connect` 失败被当成成功（qlmc `_sext32` 用 `OP_SHR`、
stage-0 把 WSA 错误码打到 stdout）能躲过门禁，根因就在这里：
**夹具在 ≠ 断言在**。

## 修法：同一份夹具用 `args()` 分流，驱动用子进程真断言

fail-fast 的语义是**进程 exit(1) + stderr 诊断**，不是返回值判断，所以负例
只能放在驱动侧用**独立子进程**验。修法是让同一份夹具支持一个负例模式：

```quelmara
fn _neg_mode() -> int {
    let a = args()
    if len(a) == 0 { return 0 }
    if a[0] == "badhost" { return 1 }
    if a[0] == "badlabel" { return 2 }
    return 0
}

fn main() {
    let mode = _neg_mode()
    if mode == 1 {
        tcp_connect("invalid.invalid", 39520)   // 真调；失败即 exit(1)
        print("neg_not_failfast=1")             // 能走到这里 = fail-fast 失效
        return
    }
    if mode == 2 {
        tcp_connect("<80 字节单标签>.invalid", 39520)
        print("neg_not_failfast=1")
        return
    }
    ... 原来的正向用例 ...
}
```

驱动（`tests/tcp_connect_e2e_test.py`）对 **qlmc 侧与 stage-0 侧**各跑两条
负例（共 4 条），每条断言三件事：

1. `rc == 1`（进程真被 fail-fast 终止；不是看返回值）；
2. stderr 含 `tcp_connect() failed`（有可读诊断，不是裸退出）；
3. stdout **没有** `neg_not_failfast=1`（出现即 fail-fast 没生效）。

超时（默认 20 s，DNS 可能慢）**单独判 FAIL**，不允许变成假绿。

**两个坏名字都保证解析失败、且不依赖真实网络**：

| 名字 | 为什么一定失败 |
|---|---|
| `invalid.invalid` | RFC 2606 保留 TLD `.invalid` → 永远 NXDOMAIN（不需要任何真实 DNS） |
| 80 字节单标签 + `.invalid` | 超过 DNS 单标签上限 63 字节 → `getaddrinfo` 直接返回格式错误 |

## 验证

| 判据 | 结果 |
|---|---|
| `python3 tests/tcp_connect_e2e_test.py` | **PASS=10 FAIL=0**（4 条负例：qlmc/stage-0 × 两个坏名字，全部 `rc=1` + stderr 诊断；6 条正向用例不变） |
| **改前必红**（用 v4.262 之前的 qlmc 源编出的编译器跑新驱动） | **`PASS=8 FAIL=2`，退出码 1**：qlmc 侧两条负例都 `rc=11`（旧自定义码、stderr 空）→ 被新断言抓住；stage-0 侧两条负例照常 PASS。**证明这条断言确实能抓住回归** |
| 假断言为什么以前一直是绿的 | 旧驱动只 grep 夹具自己 `print` 的 `badhost_neg=1`：新旧编译器都"通过"。改后同一个旧编译器变成 FAIL —— 差异全部来自"真跑 + 真断言" |
| `python3 tests/qlmc_test.py --qlmc build/qlmc.exe` | FAIL=0（基线 **232**，本版未改编译器，`t198` 属 PE-only E2E 不在此清单） |
| `run_win_tests.py` 兼容性 | 保持既有契约：rc=0 且输出含 `tcp_connect e2e: PASS=` 判绿；**端口占用时返回 rc=2**（该脚本按 SKIP 处理）——本版把"端口占用"从 traceback 改成显式 rc=2 |
| 平台 | 驱动补了 `_exe_runner()`（Linux 上 PE 必须走 wine，同 `qlmc_test.py` 口径），所以本机 Linux 也能真跑；Windows CI 行为不变（直接 exec） |

## 空断言普查（本版主要新增价值）

扫描面：`tests/**/*.py` 递归 + `tests/**/*.qma`（含 `selfhost/`），
用以下判据 + 逐条人工复核：

- 源码字符串 grep 型：`assert ... in ...(.qma | read_text | src_text)`、
  `re.search(...read_text())` 参与断言；
- "自认不能真调"型注释：`不能真调 | 无法真调 | 这里不能 | 不能实际 | 无法实际`；
- "夹具无条件打印成功标记、驱动把它当行为断言"型：按缩进回溯判断 print
  是否在 `if/else/while/for/match` 块内，再取"驱动断言的字面量"交集；
- 恒真断言：`assert True/1`、只有 `ok()` 没有 `bad()` 的驱动。

### 结论

| 类别 | 命中 | 位置 / 处置 |
|---|---|---|
| ① 源码字符串 grep 当判据 | **0 处** | `tests/**/*.py` 递归全 0（`assert.*in.*src` / `re.search(.*read_text)` 等形状都没有） |
| ② 「自认不能真调」的注释 | **1 处** | `tests/t198_qlmc_tcp_connect.qma:54` —— **本版修正**（改为 argv 负例模式） |
| ③ 「夹具无条件打印成功标记 + 驱动当行为断言」 | **1 处** | `t198` 的 `badhost_neg=1` —— **本版修正**。其余候选经逐驱动核对是"完成哨兵"（`done`，如 t186/t187/t188/t192/t193 与 net/udp/peer E2E 驱动）：驱动另有**真实网络断言**（服务端收到报文、fd 合法等），`done` 只表示程序跑到结尾 → 合法用法，不动 |
| ④ 恒真断言 / 无失败路径的驱动 | **0 处** | 无 `assert True/1`；无"只有 `ok()` 没有 `bad()`"的驱动 |
| ⑤ 「诚实登记部分覆盖」的注释（**不是空断言**） | **5 处** | `t47_gzip.qma:48`（1MB 输入只验证不崩+能产出）、`t132_timer.qma:4`（不测未到期的精确边界，VBS 噪声）、`t176_slot0_share.qma:23`（只验槽位读写）、`t185_qlmc_winsock.qma:25`（不调 accept，只到 listen）、`t194_qlmc_syntax.qma:75`（只验变量形态，下标形态由别处覆盖）。都**明确写出了边界且另有断言**，不冒充行为 → **不改**，仅登记 |
| ⑥ 「打印成功标记但文件内无 assert」的夹具 | **22 个** | 全部是**差分用例**（`CASES`/`elf_diff`/E2E 驱动把 stdout 当判据）或由驱动断言 → 合法；其中唯一的假断言是 `t198`（本版修） |

**普查结论：真正的空断言只有 `t198` 一处**，本版已修；另有 5 处"诚实登记
部分覆盖"的注释（不是缺陷，登记留档）。第 ③ 类是最值得警惕的形状 ——
它不是 grep 源码，而是**夹具自己打一个"成功标记"、驱动 grep 这个标记**，
看起来既有输出又有断言，实际上断言的是夹具的常量。

## 教训

1. **"夹具在"不等于"断言在"**：一个夹具可以跑得很欢、输出很漂亮，但断言
   的是自己写的常量。判据要问"这条断言在**被测物坏掉**时会不会红" ——
   本版用"改前必红"（旧编译器 → 2 FAIL）回答了这个问题。
2. **失败路径（fail-fast）的断言必须用子进程**：进程退出/退出码/stderr
   是行为的一部分，在夹具内部 `print` 一个标记等于没验。负例模式用
   `args()` 分流是低成本方案（不用拆第二个夹具文件）。
3. **坏输入的用例要"保证失败"**：用 RFC 2606 保留 TLD（`.invalid`）和
   超长标签，而不是真实域名 —— 不依赖网络与 DNS 状态，CI 上稳定。
4. 普查方法可复用：`源码 grep 型` 用正则扫；`无条件标记型` 用"缩进回溯 +
   驱动断言字面量交集"扫；其余靠关键词 + 人工复核。

## 文件

- `tests/t198_qlmc_tcp_connect.qma`（新增 argv 负例模式，删掉假 `badhost_neg=1`）
- `tests/tcp_connect_e2e_test.py`（真负例断言 + wine runner + 超时/端口占用语义 + 两侧编译）
