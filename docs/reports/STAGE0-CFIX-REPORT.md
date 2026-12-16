# stage-0 C 后端 parfor 元组兼容修复（CFIX-2）

> 工作树 `wt-cfix2`，分支 `cfix2`，基线 master `70ac72e`（v5.56 合并后，即
> `gates2` 合并提交）。实现提交 `6bd30e6`；本报告单独一个 docs 提交。
> 范围：只改 `tools/stage0/qlm.py` 一处定长解包（+7/−1 行）；未改
> `qlmc`/`bootstrap`/`std`，未改 `VERSION`（仍 5.56.0），未 push。
> 复跑日志：`/tmp/cf2/`（会话临时目录；命令与原始输出都抄在下面）。

## 0. 结论

| 项 | 改前（70ac72e 完整树） | 改后（cfix2） |
|---|---|---|
| `tests/run_native_tests.sh` | **通过 166 项 失败 3 项** | **通过 169 项 失败 0 项** |
| `[8] t10 双后端不一致` | ❌ | ✅ |
| `[9] C 后端 game_loop 失败` | ❌ | ✅ |
| `[9] C 后端 prime_parallel 失败` | ❌ | ✅ |

三条红是**同一个根因**（C 后端 `gen_parfor` 按 5 元定长解包，v5.55/S2 已把
`for`/`parfor` AST 扩成 7 元）。**t10 没有第二根因**：它的 native 侧改前就是
正确输出，C 侧转译崩溃（空 stdout）才让 runner 判"双后端不一致"。

## 1. 复现（改前，完整树 + 原始输出）

用 `git archive HEAD` 把基线完整树铺到 `/tmp/cf2/base`（`tools/stage0/qlm.py`
md5 `82b831bbffd85dd604d8a6dba14bbacb`，与 70ac72e 一致），逐条单跑：

```bash
mkdir -p /tmp/cf2/base
cd /root/Quelmara/wt-cfix2 && git archive HEAD | tar -x -C /tmp/cf2/base
cd /tmp/cf2/base
for f in tests/t10.qma examples/game_loop.qma examples/prime_parallel.qma; do
  python3 tools/stage0/qlm.py run "$f"; echo "rc=$?"
done
```

三个文件**同一份 traceback、同一行、同一个 ValueError**，`rc=1`：

```text
Traceback (most recent call last):
  File "/tmp/cf2/base/tools/stage0/qlm.py", line 8730, in <module>
    main()
  File "/tmp/cf2/base/tools/stage0/qlm.py", line 8707, in main
    c_code, cfg = transpile(args.src)
  File "/tmp/cf2/base/tools/stage0/qlm.py", line 8691, in transpile
    c_code = cg.gen_program()
  File "/tmp/cf2/base/tools/stage0/qlm.py", line 8397, in gen_program
    body = self.gen_block(f["body"], env, 1, f["ret"])
  File "/tmp/cf2/base/tools/stage0/qlm.py", line 7860, in gen_block
    out.append(self.gen_stmt(s, env, ind, ret_t))
  File "/tmp/cf2/base/tools/stage0/qlm.py", line 8096, in gen_stmt
    return self.gen_parfor(s, env, ind, ret_t)
  File "/tmp/cf2/base/tools/stage0/qlm.py", line 8152, in gen_parfor
    _, var, lo_e, hi_e, body = s
    ^^^^^^^^^^^^^^^^^^^^^^^^
ValueError: too many values to unpack (expected 5, got 7)
```

整脚本基线（同一棵基线树，`bash tests/run_native_tests.sh`）只有这三条红：

```text
39:  ❌ t10 双后端不一致
44:  ❌ C 后端 game_loop 失败
50:  ❌ C 后端 prime_parallel 失败
----------------------------------------
通过 166 项 失败 3 项
```

## 2. 根因

v5.55（S2）在解析期给 `for`/`parfor` 语句元组**尾部加了 2 元**（第 6 元 =
区间源码行号，第 7 元 = 显式 `reduce v` 的变量名），`tools/stage0/qlm.py:3231`：

```python
return ("for" if t.kind == "for" else "parfor",
        var, first, hi, self._parse_loop_block(var), ln,
        red)
```

前 5 元位置不变。C 后端 `gen_stmt` 的普通 `for` 分支一直**按位置索引**
（`s[1]`..`s[4]`，`qlm.py:8019`），所以没事；只有 `parfor` 分支是
**定长解包**，直接撞上 7 元 → `ValueError`（改前 `qlm.py:8152`）。
原生后端早已按位置取（`qlm_native.py:7082` / `:7223`，注释还专门写了 v5.23
同类教训），所以同一份 AST 在 native 上完全正常 —— 这就是"只有 C 后端红"的
全部原因。

t10 的另一半证据（改前 native 侧输出正确，说明不是语言/降级问题）：

```text
$ python3 tools/stage0/qlm_native.py run tests/t10.qma   # 改前
11
461500
499500
3
rc=0
```

## 3. 修复

```diff
     # ---- parfor ----
     def gen_parfor(self, s, env, ind, ret_t):
-        _, var, lo_e, hi_e, body = s
+        # v5.55（S2）：`for`/`parfor` 的 AST 元组尾部多了第 6 元（区间源码
+        # 行号）与第 7 元（显式 `reduce v` 变量名，None = 没有），形状从
+        # 5 元变成 7 元。C 后端只用前 5 元，所以**按位置取**而不是按长度
+        # 解包：既兼容旧的 5 元形状（其它 pass/调试钩子可能重写），也接受
+        # 新的 7 元形状。行号/归约名目前 C 后端不用（诊断由 qlmc 负责），
+        # 按需读 `s[5]`/`s[6]` 即可，不要写成 `len(s) == 5` 的硬判。
+        var, lo_e, hi_e, body = s[1], s[2], s[3], s[4]
         lo, _ = self.gen_expr(lo_e, env)
         hi, _ = self.gen_expr(hi_e, env)
```

现在的定位：`tools/stage0/qlm.py:8151`（`gen_parfor`）、`:8158`（按位置取）。
`git show --stat 6bd30e6`：1 file changed, 7 insertions(+), 1 deletion(-)。

## 4. 验证（改后）

### 4.1 三条单跑

```bash
cd /root/Quelmara/wt-cfix2
python3 tools/stage0/qlm.py run tests/t10.qma            # rc=0
python3 tools/stage0/qlm.py run examples/game_loop.qma   # rc=0
python3 tools/stage0/qlm.py run examples/prime_parallel.qma  # rc=0
```

stdout 与"改前 native 侧"逐字节相同（`cmp`/`diff` 无输出）：

```text
t10            SAME   11 / 461500 / 499500 / 3                      （4 行）
game_loop      SAME   273 / -182 / 91 / 461500000 / 273 / 3         （6 行）
prime_parallel SAME   9592 / 24                                     （2 行）
```

CLI 形式也验了一遍（`--target c` 就是 C 后端）：

```text
$ python3 tools/stage0/qlm_cli.py build tests/t10.qma --target c -o /tmp/cf2/t10_c.exe
[qlm] tests/t10.qma -> /tmp/cf2/t10_c.exe  (16464 字节, target=c)
$ /tmp/cf2/t10_c.exe
11
461500
499500
3
```

### 4.2 整脚本：169/0

```text
$ bash tests/run_native_tests.sh
[8] ... ✅ t10 退出码 0 / ✅ t10 双后端输出全等
[9] ... ✅ C 后端 game_loop 自校验通过 / ✅ C 后端 prime_parallel 自校验通过
----------------------------------------
通过 169 项 失败 0 项          （退出码 0）
```

诚实记录一次**环境噪声**：首跑（`/tmp/cf2/native_after.log`）是
`通过 168 项 失败 1 项`，唯一红项为

```text
❌ TCP 发送超时 rc=1 [quelmara: tcp_bind() failed (fail-fast)]
```

这不是代码回归：同一产物单跑 `./build/nat_sendto` 输出 `send timeout ok`、
rc=0；当时机器上还有同会话其它工作树的任务在并行跑，端口被占。
复跑整脚本即 `通过 169 项 失败 0 项`（`/tmp/cf2/native_after2.log`）。

### 4.3 其它 stage-0 门禁（不退化）

| 命令 | 改前 | 改后 |
|---|---|---|
| `python3 tools/dev/check_bad.py --stage0-only` | — | rc=0（102 个负向用例全部按预期编不过） |
| `python3 tools/dev/check_docs.py` | — | PASS（705 个 md：无过期断言/索引完整/版本同源） |
| `python3 tools/dev/check_cases.py --strict --max-gap 108` | rc=1，`FAIL：109 个可执行夹具未进真差分级` | rc=1，与基线日志 `diff` 为空（逐字节相同） |
| `python3 tools/dev/check_static_words.py` | — | rc=0（128 个槽位一致） |
| `python3 tools/dev/check_type_annot.py` | — | rc=0（会红 0 处） |
| `python3 tools/dev/check_return_ty.py` | — | rc=0 |
| `python3 tools/dev/check_ucore_parity.py` | — | rc=0：A 表 5/5 + B 表单核 5/5，**10/10 PASS** |

`check_cases` 的 109>108 是 **master 70ac72e 既有**（基线树同命令同输出，
`diff` 为空；STAGE0-UCORE-REPORT 记录的 c2810c2 上曾是 rc=0，之后新增夹具
把缺口顶到 109，与本次改动无关——本修只碰 C 后端转译，扫描对象不动）；
要让这条转绿需在 `tests/qlmc_test.py` 的 CASES 补登记，超出本任务写面。

## 5. 全仓"5 元假设"审计

改动面只有 C 后端一处；对所有读 `for`/`parfor` 元的路径逐一核对：

| 位置 | 访问方式 | 7 元兼容 |
|---|---|---|
| `qlm.py:3231` 解析期 | 构造 7 元 | 源头 |
| `qlm.py:8019` `gen_stmt` 的 `for` | `s[1]`..`s[4]` 索引 | ✅ |
| `qlm.py:8158` `gen_parfor` | 索引（本次改） | ✅ |
| `qlm.py:8339` `_assign_op` | `s[4]` | ✅ |
| `qlm.py:8546` `walk_stmts` | `s[1]`..`s[4]` | ✅ |
| `qlm.py:4628` `_walk_stmt` | `s[1]`/`s[4]` | ✅ |
| `qlm.py:8633` 自动提升判定 | `cur[1]`..`cur[4]`，并按 `cur[6]` 排除显式 reduce | ✅ |
| `qlm_native.py:7082`/`:7223` lower | 位置索引（既有写法） | ✅ |
| `qlm_dbinfo.py` 行号钩子 | 尾部再追加 `("__line__", n)`（第 8 元） | ✅ 按位置取仍安全 |

固定 5 名解包的扫描（`grep -nE "^\s+X, X, X, X, X = "`）在 `tools/stage0/*.py`
里只剩 `qlm.py:2805` 的 `_, what, ty, args, line = node`，不是 for/parfor
（v5.55 未改其形状）。`qlm_fmt/qlm_lsp/qlm_index` 只把 `for`/`parfor` 当
关键字/Token，不构造语句元组。

## 6. 未做到 / 边界（如实）

1. **`check_cases --strict --max-gap 108` 仍 rc=1**：109>108，基线即如此。
   不退化成立（改前/改后日志逐字节相同），但要转 0 需补登 CASES，
   属 `tests/qlmc_test.py`，不在本任务写面（也未被禁止改，只是不归这里）。
2. **文档口径未同步**：`docs/06-status.md:10666` 与 `docs/reports/STAGE0-UCORE-REPORT.md:128`
   仍写 "166 通过 / 3 失败"。本次写面限定 `tools/stage0` + 本报告，没有动
   文档；建议后续 docs 任务把这两处改成 169/0 并指向本报告。
3. **C 后端仍不消费 `s[6]`（显式 `reduce v`）**：`parfor i in 0..n reduce v`
   在 C 后端只被解析器吃掉、语义仍只认 `+=`；native/qlmc 的显式归约与
   f64 归约诊断没有搬过来。这是既有分叉，本修只做形状兼容，未扩大也未收敛。
4. **没有新增防回归静态检查**：现有 `t10`/`game_loop`/`prime_parallel` 已覆盖
   `parfor` 的 C 交叉验证路径；"未来再引入定长解包"仍只能靠人/评审发现。
5. 未跑 win/PE 全量回归（改动只在 C 后端；`check_bad --stage0-only` 的 102 例
   PE 侧已复跑）；未 push（纪律）。

## 7. 复跑清单

```bash
# 单条
python3 tools/stage0/qlm.py run tests/t10.qma
python3 tools/stage0/qlm.py run examples/game_loop.qma
python3 tools/stage0/qlm.py run examples/prime_parallel.qma

# 整脚本（≥169 通过）
bash tests/run_native_tests.sh

# 门禁
python3 tools/dev/check_bad.py --stage0-only
python3 tools/dev/check_docs.py
python3 tools/dev/check_cases.py --strict --max-gap 108
python3 tools/dev/check_ucore_parity.py
```
