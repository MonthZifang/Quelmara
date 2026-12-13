# 交接文档（HANDOFF）

> 这份文档面向"接手继续做"的人，只写**现在在哪、下一步做什么、有哪些坑**。
> **实测数字一律不写在这里**，见 [`06-status.md`](06-status.md) —— 数字只允许
> 出现在 `06-status.md` 与各版本 `CHANGELOG.md`（`00-convention.md` §4）。

## 1. 现状

`bootstrap/qlmc/qlmc.qma`（用 Quelmara 写的 stage-1 编译器）能编译的
`std/**/*.qma` 模块数，是这条轨道唯一的硬指标。当前值、基线、剩余缺口
见 [`06-status.md`](06-status.md)；缺口清单与难度分级见
[`07-gaps.md`](07-gaps.md)。

门禁（会拦住退化的）：

```bash
python tools/dev/qlmc_coverage.py       # 覆盖率不得低于 BASELINE
python tests/bootstrap_test.py --strict # 自举五级链 + 不动点
python tests/qlmc_test.py               # stage-0 vs qlmc 逐字节差分
python tools/dev/check_docs.py          # 文档漂移 / 数字单一来源
```

## 2. 上手先跑这四条

> **v4.152 起：构建与性能测试一律交给 CI，本地不跑**（见 `05-toolchain.md` §6.1）。
> 下面这四条里，`bootstrap_test.py --strict` 与 `qlmc_coverage.py` **都要构建
> qlmc 并跑 wine**，本机会被压垮 —— **这两条改在 CI 上看结果**。

本地可跑的（纯文本扫描，秒级，不 fork 编译器）：

```bash
cd <repo>
git log --oneline -3                    # 确认接的是哪一版
python tools/dev/check_docs.py          # 文档门禁（最容易被忽略）
python tools/dev/check_names.py
python tools/dev/check_origin.py
```

CI 上的（push 之后自动跑）：

```bash
gh run list --limit 5                   # 看 ci / bench 最近几轮
# ci 的 windows job：PE 回归 + bootstrap --strict + qlmc_coverage（70/70）
# ci 的 linux job：对拍四件套 + C 后端 + 自研 ELF 回归（含 A64 模拟器）
# bench job：76 项 × 多语言的权威基准
```

全绿再动代码。**改 `std/` 之后 CI 的 linux job 会补跑**
`--target native` 与 `--target arm64` —— 主回归在 Windows 上，覆盖不到
ELF 后端（v3.15 就是这么把 CI 打红的，见 §4.6）。

## 3. 剩余缺口

**`std/` 模块覆盖率已全绿**（分母见 `06-status.md`）。`std/csv` 在 v3.71
解开（`vec[vec[T]]`，§7.18 收口），`std/gen` 在 v3.73 解开（泛型单态化，
§7.44 收口）—— **两个都已完成，不要再按"待做"排期**。

复核泛型可用（v3.73 起，qlmc 原生支持，不是只 stage-0）：

```bash
cat > /tmp/g.qma <<'EOF'
fn mx[T](a: T, b: T) -> T {
    if a > b { return a }
    return b
}
fn main() { print(mx(3, 7))  print(mx(2.5, 1.5)) }
EOF
wine build/qlmc.exe build /tmp/g.qma --target elf -o /tmp/g && /tmp/g
# 期望输出：7 / 2.5
```

`07-gaps.md` §7.18 与 §7.44 保留了当时的**难点分析与踩坑记录**（类型码
区间判断的静默失效、按 token 区间重新 parse 而不是复制节点），读它们是
为了**别再踩**，不是为了重做。

> `std/park_linux` **不在这个表里**（v3.63 修正）：它用 `syscall`，
> 在 Windows 目标是声明期硬失败，**stage-0 同样编不过** ——
> 它不是 qlmc 的缺口，而是"本来就不产出 Windows 产物"。
> 覆盖率工具的分母已排除它（见 `PLATFORM_SPECIFIC`），
> 那个排除表**带自检**，编得过的模块塞不进去。

### 已经打通的两种"跨模块"能力（别再重新踩）

| 能力 | 版本 | 做法 | 易错点 |
|---|---|---|---|
| 跨模块 **类型**可见 | v3.61 | import 图**拓扑排序**，被依赖的先 parse | Kahn 方向搞反**不会崩**，只会静默错序 |
| 模块**作用域**（同名私有声明） | v3.62 | `stt` 尾部三个模块号区 + 两趟解析 | **给 `P`/`Fn` 加字段是陷阱**（读出来是垃圾），见 §4.7 |

> 跨模块**同名但签名不同**的声明（`_fail` 有两种签名、`_Ck` 有两种布局）
> 是**静默错编**的形状：不崩不报错、只是结果错。改这块必须有差分夹具
> （`s38_modscope` 是样板）。

## 4. 必读：这个项目反复踩的六个坑

这些都是**用整版时间换来的教训**，接手时务必先读。

### 4.1 帧槽 416 上限

`_lower_builtin` 的带局部变量分支体已经抽成 `_bi_lower_*`，主函数只剩
`bn`/`tcpelf`/`epep`/`simd` 四个分派变量；`_emit_ir`、`build_rdata`、`main` 仍**贴着 416 槽上限**。往这些函数里
加任何代码，都可能让自举 stage-2 编不过自己。

**规则**：新增内建/逻辑按 `_lower_builtin` 现在的形状 —— 处理代码放独立函数，
分派行只留 `if bn == "..." { return _bi_xxx(fc, nd) }`。加完先跑
`python tools/dev/check_frame_slots.py`（秒级，需 `build/qlmc.exe`；Linux 走 wine）
看余量，再跑 `python tests/bootstrap_test.py --strict`。`_lower_simd_extra`
就是这么抽出来的。

### 4.2 常量编号撞车

- `I_CREATE` 其实是 `CreateThread`
- `_op_name` 表错位
- `S_FOREACH` 撞 `S_BREAK`

**规则**：加新 opcode / IAT 槽 / 语句编号后，用
`grep '^const S_'`（或 `OP_` / `I_`）**全表核一遍**。编号区间不连续，
"看着空"不等于真的空。`build/_opscan.py` 可以扫空缺。

### 4.3 静默错编（最难抓）

不崩、不报错、结果错。典型例子：

- `map.del` 直接清键 0 → 切断探测链 → 后面的键**找不到但数据还在**
- 端口字节序拆反 → `sendto` 返回正常但包发错端口
- `_len_of` 缺 SIB 字节 → 只在寄存器分到 R12 时崩
- SIMD 编码 map 写错（`0F 3A` 写成 `0F 38`）→ 完全是另一条指令，静默算错

**规则**：改语义的改动**必须有差分测试**（stage-0 vs qlmc 逐字节比），
"能编过"说明不了任何事。

### 4.4 `_ir_emit` 的 `a` / `b` 必须是合法 vreg

`_ir_emit` 里 `if a > 0 { fc.vend.set(a, i) }` —— 塞槽号 / 操作码 / 立即数
会直接 `vec index out of bounds`。

**规则**：额外数据全部塞 `imm`（它不参与 vend 写入）。

### 4.5 诊断粒度

怀疑某个函数时，**在函数体内逐句打点**，不要只在入口/出口打 ——
入口打点只能证明"进来了"，证明不了"哪一句炸的"。

### 4.6 验证矩阵少一格，那一格就烂掉

主回归全绿 ≠ CI 全绿。CI 的 `run_native_tests.sh`（Linux/a64）里有主回归
不跑的东西。**改 `std/` 里任何带 `@ffi` 或 `syscall` 的东西之后**，务必手动跑：

```bash
build <夹具> --target native
build <夹具> --target arm64
```

`@ffi` 是**后端专属的硬失败**：别往共享的 `std/` 模块里直接放 `@ffi`，
否则所有 import 它的非 PE 后端全部编不过。要么拆成独立模块让调用方显式
import（`std/park` / `std/park_linux`），要么用 `static_word` + 函数指针注入
（`std/sync` 的 `sync_set_park`）。

### 4.7 给核心 struct 加字段是最贵的改动（v3.62 实测）

`P`、`Fn`、`FnCtx`、`Node` 这些是 qlmc **自身**的高频 struct。
往它们里面加字段，症状可能完全不像"字段问题"：

```
fe.mod   = 131151930794504     ← 一个地址值
p.mod_id = 131151930794504     ← 同一个地址，而且同一函数里两次读还不一样
```

排查顺序（照这个走，别跳）：

1. **8 字段 / 16 字段的普通 struct** —— 正常；
2. **`vec[Struct]`** —— 正常；
3. **15 个形参** —— 正常；
4. 加打印才看见 `fe.name=0` 但 `mod` 是地址 → **不是字段值错，是整条记录错位**。

**结论**：换成"不动任何既有 struct、把新数据塞进已有容器的空余区"
（v3.62 用的是 `stt` 尾部三个区）之后一次通过。

**规则**：要在核心 struct 上加字段前，先问"能不能塞进已有 vec 的尾部"。
省下的不是一次重建（约 10 分钟），是**十几次重建的排查时间**。

## 5. 工作流约定

### 5.1 一个版本 = 一次完整流程

> **v4.152 起的分工**：本地只做「改代码 + 文本类门禁」，**构建/回归/基准全部
> 由 push 后的 CI 跑**。下表里标 ☁ 的在 CI 上做。

```
改代码（本地，编辑器 / read+edit）
  → 本地跑文本类门禁：check_docs / check_names / check_origin
  → 写 CHANGELOG + 改 VERSION + 更新 06-status.md（本地）
  → 提交 + 推送（本地）
  → ☁ CI 自动跑：ci.yml（门禁 + 对拍四件套 + PE 回归 + bootstrap --strict
                        + qlmc_coverage + C 后端 + ELF/A64）
  → ☁ CI 自动跑：bench.yml（76 项 × 多语言权威基准）
  → 看 gh run list；红了就按日志改，绿了才算这版完成
  → 需要补夹具时：写 tests/*.qma + 注册进 tests/qlmc_test.py（本地可写，
    验证交给 CI 的 qlmc_test 步骤）
```

**不再在本地做的事**（会压垮本机，见 `05-toolchain.md` §6.1）：
重建 qlmc、`bootstrap_test.py --strict`、`run_win_tests.py`、
`qlmc_coverage.py`、全量 `bench/speed/run.py`。

### 5.2 数字的单一出处

**实测数字只能写在两处**：`docs/06-status.md` 与 `docs/versions/*/CHANGELOG.md`。
其它文档（包括本文）必须写"见 `06-status.md`"。`check_docs.py` 会拦住违规。

### 5.3 提交与推送

提交时用 `git -c core.safecrlf=false commit`，否则 LF/CRLF 警告刷屏。

**推送有三条路，按可用性选**：

| 方式 | 命令 | 前置 |
|---|---|---|
| SSH | `git push` | 仓库里配了对应私钥 |
| HTTPS + 凭据助手 | `git push https://github.com/<owner>/<repo>.git master:master` | `gh auth setup-git` 或 credential helper 已配 |
| Git Data API | `build/push_via_api.py <parent_sha> HEAD` | `gh auth token` 可用 |

API 建的 commit SHA 与本地不同（committer 由服务端填）**是正常的**，
只要 tree 一致就对 —— 用 `build/_verify_push.py` 验证。

**诊断推送为什么失败（别被退出码骗了）**：

```bash
git ls-remote https://github.com/<owner>/<repo>.git master    # 拉：无需认证
curl -s -o /dev/null -w "%{http_code}\n" \
  "https://github.com/<owner>/<repo>.git/info/refs?service=git-receive-pack"
```

第二条返回 **401 就是缺凭据**（拉能成功、推不行）。另外：

- `git push` 挂住不返回、`timeout` 给出 **124** —— 是在等凭据输入，
  **不是网络问题**。`GIT_TERMINAL_PROMPT=0` 也拦不住 credential helper。
- `git push ... | tail -5; echo EXIT=$?` 里的 `$?` 是 **`tail` 的**退出码，
  永远是 0。**必须把 git 单独重定向到文件再取 `$?`**，否则会误以为推送成功。
- 推送后**一定用 API 或 `ls-remote` 核实远端 SHA**，不要相信本地退出码。

> 2026-11-01：本机环境（Linux 容器）**没有任何 GitHub 凭据**
> （`gh` 未安装、`~/.ssh` 无 GitHub key、无 `GITHUB_TOKEN`），
> 所以 v3.60 / v3.61 两个提交**只落在本地**。接手时先 `git log` 对一下
> 远端 SHA，缺的用上面任一条路补推。

### 5.3.1 推送环境实测（v4.81 之后，覆盖上面的旧断言）

上面的"无凭据"描述已过时。**当前本机实际状态**（2026-11-08 实测）：

- `gh` **已安装且已登录** MonthZifang 账号（token scopes 含 `repo`/`workflow`），
  `gh auth setup-git` 可写入 credential helper。`GITHUB_TOKEN` 环境变量虽未必设置，
  但 `gh` 的 stored credential 可用。
- `~/.ssh/id_ed25519_1panel` 存在（ed25519，注释 `root@monthzifang`）。**它尚未登记到
  GitHub 账号**，所以裸 `ssh -T git@github.com` 仍是 `Permission denied (publickey)`。
- **网络层的关键事实**：到 `github.com` 的 **git HTTPS TLS 被中段代理间歇阻断**
  （TCP 443 通，但 TLS 握手被砍，报 `GnuTLS recv error (-110)`）；而
  `api.github.com` 的 TLS **正常**（返回 200），`ssh.github.com:443`（SSH over 443）
  握手也正常。**拦截是按主机/协议做的，不是全封**。

**可用的推送路径（按可靠度）**：

1. **HTTPS + gh token（间歇可用）**：`git remote` 用
   `https://github.com/MonthZifang/Quelmara.git`，并设
   `git config --local credential.https://github.com.helper '!gh auth git-credential'`。
   **这条会偶发被 TLS 中段打断，重试几次通常能过**（v4.73–v4.80、v4.81 都是这么推的）。
2. **SSH over 443（最稳，待登记 key）**：在 `~/.ssh/config` 加
   `Host github.com / HostName ssh.github.com / Port 443 / IdentityFile ~/.ssh/id_ed25519_1panel`，
   remote 用 `git@github.com:MonthZifang/Quelmara.git`。通道已验证通，**只要把
   `~/.ssh/id_ed25519_1panel.pub` 加到 GitHub 账号的 SSH keys，就能稳定推送**，彻底绕开
   `github.com` 的 TLS 中段。公钥内容见本机 `~/.ssh/id_ed25519_1panel.pub`。

**诊断口诀**：`git push` 卡住超 60s 或报 `GnuTLS recv error (-110)` 不是凭据问题，是
`github.com` TLS 被中段——换上面路径 1 重试，或走路径 2（需先登记 key）。不要反复
`gh auth setup-git`（凭据本来就在），那解决不了 TLS 中段。

### 5.4 已知的偶发失败

`tests/debugger_test.py` 的"[3] 调试信息不改变程序行为"偶尔 FAIL
（`r1.stdout != r2.stdout`）。根因是 `build_demo(dbg=True)` 可能回退到
`_build_dbg_direct()`（两条构建路径）。**与编译器改动无关**，重跑通常就好。

**v4.260 新增一条**：Windows runner 上的 `tests/sse_e2e_test.py` 偶尔抛
`ConnectionResetError: [WinError 10054] An existing connection was forcibly
closed by the remote host`（server 端提前关连接）。表现为
`run_win_tests.py` 恰好只有一条 FAIL（**具体数字见 `06-status.md` 对应版本**），
而**同一版本的其它 CI 跑是绿的**。

**判断是不是这条 flake 的方法**：看失败 traceback 的最后几帧是不是
`sse_e2e_test.py` 的 `sock.recv(4096)`。是 → `gh run rerun <id> --failed`
重跑即可，不要去查编译器。**注意 `gh run rerun` 走 `api.github.com`，
所以在 `github.com:443` 被阻断时仍然可用**（v4.260 实测）——
这也是那种情况下唯一能推进 CI 的手段。

**v4.300 新增一条（本地 Linux/wine 专属，不要误判成分叉）**：
`tests/qlmc_test.py` 加了 **stderr 诊断判据**之后，wine 自己的调试行会写进
子进程 stderr，而且**两侧线程号不同**（例如 `02dc:err:winediag:nodrv_CreateWindow ...`
的 `02dc:` 前缀）—— 表现为"stdout+rc 完全相同、只有 stderr 不同"的假红。
v4.300 首跑就命中过（唯一 FAIL 是 `s12_ffi` 的 wine 行；计数见 `versions/v4.300/CHANGELOG.md`）。
**两层处理**（缺一不可）：① 比较用的子进程加 `WINEDEBUG=-all`（与
`qlmc_coverage.py` / `elf_diff.py` 同口径）；② `tests/qlm_diag_norm.py`
归一化兜底（路径 / `0x` hex / 十进制数 / wine 噪声行，含线程号前缀）。
**CI 在 Windows 原生跑，没有这一层**；本地遇到"仅 wine 行不同"先按这两层
判断，不要当编译器分叉。真要逐字节排查时用 `QLM_DIAG_STRICT=1` 关掉归一化。

**v4.307 新增一条（时间敏感断言，v4.297+ 主线上偶现）**：
`tests/selfhost/s52_rtelf.qma` 的 `dt >= 10`（`sleep_ms(10)` 用 `now_ns`
量是否 ≥10 ms）在机器负载高时可能测到 9.x ms → 输出 `true`/`false` 分叉，
表现为 stderr 扫描/差分里"s52_rtelf 行为不同"。**连跑多次两边全同即判定 flake**
（v4.302 合并验证时命中 1 次，重跑 5/5 一致）。不是编译器回归；要修应把夹具
改成不依赖墙钟（例如只断言 `dt > 0`），但那是夹具口径改动，需单独评估。

## 6. 有用的脚本（`build/` 下，都是临时工具）

| 脚本 | 用途 |
|---|---|
| `push_via_api.py` | 推送（SSH 不通时的备选） |
| `_verify_push.py` | 验证远端 tree == 本地 tree |
| `_opscan.py` | 扫 OP 编号空间，找空缺（避免撞车） |
| `_opnames_check.py` | 检查 `_op_names_str` 条目数 |
| `_fnuse3.py` | 量每个函数的 arena 用量（查"编译缓冲不够"） |
| `_scan_args2.py` | 定位源码里所有 `args(` 命中 |

这些都是**一次性诊断脚本**，可以随时删或重写。

## 7. v4.255–v4.260 这一轮新增的七条（2026-12-12）

一轮里连收六个版本（v4.255 parfor/PE、v4.256 substr+to_int+夹具门禁、
v4.257 槽位回归+fs_mkdir、v4.258 f64 字面量、v4.259 map 三条、
v4.260 defer）。下面七条都是**用整版时间换来的**，接手时先读。

### 7.1 槽位是**按 vreg 逐个分配、不复用**的

给任何内建加逻辑，都要算 **"每个调用点多占几个槽" × "最密的调用者有多少处调用"**
—— 不是问"编译器自己会不会超帧"。

v4.256 给 `substr` 加了 6 个 vreg 的越界检查，而 `std/tls_net` /
`std/tls_client` / `std/httpc_net` 各有 **4 处** `substr` 调用 →
累计 +24 槽，把已贴上界的函数顶过 `SLOT_TEMP(416)`，**覆盖率从 70/70
掉到 67/70**。而当时 `qlmc_test`（60 多个**小**夹具）全绿 —— 因为没有一个
夹具贴着上限。

**所以"本地什么判据能替代 CI"的答案不是"qlmc_test 全绿就行"**，而是
要挑**最接近上限的**那批输入：`std/tls_*` 与 `std/httpc_net`。
改完内建先用它们试编一遍，比跑全套夹具便宜得多。

### 7.2 给**聚合形参的 struct** 加字段 = 给每个收它的函数帧加槽

§4.7 说"给核心 struct 加字段是最贵的改动"，这一轮把代价说清楚了：
**`FnCtx` 是聚合形参，按值拷进 callee 帧** —— 给它加一个 vec 字段，
等于给**每一个收 `fc` 的函数**的帧 +1 槽。

v4.260 第一版就是这么炸的：冷编 293 s **成功**，但 `bootstrap_test --strict`
的 stage-2 当场红 —— `_lower_builtin` 需要 **417** 槽（上限 416）。

**正解**：塞进已有容器的**高位空余索引区**（v4.260 用
`cells` 的 `C_LDBASE = 300`，`_cell_set` 自动扩容）。零 struct 改动。

### 7.3 判据有三个层级，第三级只在改"编译器自己用的 struct"时不可省

```
单元（探针） → 差分（qlmc_test） → 自举（bootstrap_test --strict）
```

前两级全绿只能说明"新代码对**目标程序**是对的"；**只有第三级**能说明
"新代码对**编译器自己**是对的"。修改 `FnCtx` / `P` / `Fn` / `Node` /
`cells` 这类被编译器自身使用的数据结构时，**第三级不是可选项**。

而且这个代价**冷编时看不出来** —— 因为编译器和被编译的代码是同一份源码。

### 7.4 失败路径的夹具，**一个文件只能钉一个失败**

失败会 `exit(1)` **中断程序**，两条放进同一个文件时，第二条永远跑不到
—— 夹具会**假绿**。v4.256 的 `s72`–`s78` 因此拆成 7 个文件。

同理，**"夹具存在" ≠ "夹具覆盖了该覆盖的路径"**：v4.257 的 `s51_fs`
引用了、跑着、绿着，但 `fs_mkdir` 的失败分支**一行都没测**（只有成功/幂等
两条断言），真失败返 0 的缺陷从 v4.233 活到 v4.257。**写夹具时把"路径"列一遍**
（成功 / 幂等 / 各类失败），不要只写"主要功能"。

### 7.5 `tools/dev/check_cases.py` 与 `tools/dev/diff_sweep.py`（v4.256 新增；v5.14 修口径）

- **`check_cases.py`**（CI 两个 job 跑 `--self-test` + `--report`）：扫
  `tests/selfhost/*.qma` 与根 `tests/*.qma`，**有 `fn main` 的必须被
  至少一个夹具门禁引用**。差分档只认 `tests/qlmc_test.py` 的 `CASES`
  （`elf_diff.py` 从同一张表派生）；`run_win_tests.py` **只按调用点解析**：
  `case_selfcheck*` / `case_output` / `build` 走 `qlm_pe.transpile_win`，
  是 **stage-0**，不是差分；`case_qlmc_*` / `_build_with_qlmc` 是 qlmc
  单侧档。根目录历史 B-diff 大量未注册，`--strict` 会如实判红；CI 用
  `--report` 每轮打印真实分布（只报不红），本地注册棘轮用 `--strict`。
  `--self-test` 用伪造回归钉住判定：case_selfcheck-only 必须判红（不能
  记差分）、注释里的路径不算引用、删掉唯一的引用后必须变零引用。
  v4.254（`s51_fs` 从未注册）与 v4.255（`s57_parfor` 只在 stage-0 脚本里跑）
  连着两版翻车是同一个根因 —— **两版 CHANGELOG 都写了"值得加一个门禁"，
  一直没人加**。现在有了。**结论：凡是"值得加门禁"的结论，当版就加。**
- **check_cases v2 差分口径修正（v5.13 P0，第四个门禁盲区）**：初版把
  `tests/run_win_tests.py` 列进 `DIFF_GATES`，但它的 `case_selfcheck` /
  `case_selfcheck_to` / `case_output` 只走 `build()` →
  `qlm_pe.transpile_win`，**只编 stage-0，从未调用 qlmc**。于是
  `--strict` 的"差分档覆盖"把 stage-0 自检记成了差分。同一形状的第二个
  盲区是扫描范围只到 `tests/selfhost/`，根 `tests/*.qma` 完全不可见。
  现在：
  * `DIFF_GATES` 只认 `tests/qlmc_test.py` 的 `CASES`（`elf_diff.py`
    从它派生），`run_win_tests.py` 的引用按函数体分 stage-0 / qlmc 轨；
  * 扫描范围 = `tests/selfhost/*.qma` + 根 `tests/*.qma`；
  * 判据分四档：差分 / 已引用但未差分（仅 stage-0 / 仅 qlmc / 两侧引用
    未对拍 / 仅其它脚本）/ 零引用 / 依赖模块；
  * `--report` 只报不红；`--strict` 在**真实缺口**上红；CI 用
    `--strict --max-gap <已知缺口数>` 做棘轮（只拦新增缺口，全量清单在
    `--report` 里可见）；
  * `--self-test` 用 AST 伪造的夹具注册状态覆盖
    "case_selfcheck-only 必须判红"等回归，不再是只测常量表。
  **口径边界**：其它脚本里的两侧对拍（如 `tests/args_e2e_test.py` 对
  `t200_qlmc_args.qma`）也不计差分 —— 只有 `CASES` 是统一入口，想被记为
  差分就登记进去；本门禁只做"注册状态"判定，不猜脚本内部的比较语义。
  **教训：门禁的"档位"必须与它实际调用的编译器对齐 —— 一个文件出现在
  某个脚本里，不等于被那个脚本两侧对拍过。**
- **`diff_sweep.py`**：一个文件跑**四格**（stage-0/qlmc × PE/ELF），
  比 stdout 逐字节 + 退出码。`--only`/`--dir`/`-j` 都支持。

### 7.6 `tests/elf_diff.py` 曾"没有任何调用点" —— v4.271 起由 CI 的 `elfdiff` job 调用

"进 `CASES` = 自动有 ELF 覆盖"**是错的**。`elf_diff.py` 的用例表从
`CASES` 抓（非二元组/三元组写法会被静默漏掉），所以它的覆盖上限就是
`CASES`；v5.13 的 `check_cases.py` 只把它算差分档的**派生**，不单独扫文本
（它有 0 个字面夹具引用）。

**现状**：v4.260 的"全仓零调用点"结论在 v4.271 已失效 ——
`.github/workflows/ci.yml` 的 `elfdiff` job 跑
`python tests/elf_diff.py --allow-known-red`。它仍是重工具（要
`build/qlmc.exe` + wine），但 **ELF 侧运行时差分在 CI 里不是缺席的**。
**写 CHANGELOG 时要写清"这个工具在哪个 CI 步骤里被执行"，不要只写
"它支持什么"。**

### 7.7 `github.com:443` 被阻断时的推送法（v4.260 实测）

`git push` 会连续超时（实测 6 次全挂），而 **`api.github.com` 正常**。
用 `build/push_via_api.py <base_sha> HEAD`。

**但它只支持线性链、处理不了合并提交**（会在
"链断了：X 的父 Y 与远端 Z 的树不一致" 处停下；注意它的 `PATCH ref`
在最后，中断时远端不会被改坏）。

**遇到合并提交时的做法**：把待推的多个提交**压成一条**再走 API ——

```bash
cat > /tmp/msg.txt <<'MSG'
...（完整叙述，压平的事实要写进去）
MSG
tree=$(git rev-parse master^{tree}); ae=$(git log -1 --format=%ae)
newc=$(GIT_AUTHOR_NAME=... GIT_AUTHOR_EMAIL="$ae" \
       GIT_COMMITTER_NAME=... GIT_COMMITTER_EMAIL="$ae" \
       git commit-tree $tree -p <远端当前sha> -F /tmp/msg.txt)
python3 build/push_via_api.py <远端当前sha> $newc
```

**注意**：`-m` 里的长文本若含反引号或特殊字符，用 `-F 文件` 而不是 `-m`，
否则会被 shell 解释（实测 `bash: defer: command not found`）。

**推完必须核 tree**（不要信退出码）：
```bash
# 远端 commit 的 tree vs git rev-parse master^{tree}，必须相等
```
