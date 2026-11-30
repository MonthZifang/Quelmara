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

`_lower_builtin`、`_emit_ir`、`build_rdata`、`main` 这些大函数**贴着 416 槽上限**。
往它们里面加任何代码，都可能让自举 stage-2 编不过自己。

**规则**：给这些函数加逻辑前，先抽独立函数。加完立刻跑
`python tests/bootstrap_test.py --strict`。`_lower_simd_extra` 就是这么抽出来的。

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
