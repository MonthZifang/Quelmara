# v4.314 — TLS 安全：会话密钥改 OS CSPRNG + 默认证书链验证

> **版本号说明**：本条原定 v4.312，因 v4.313（`06-status` 数字脚本化）先落地，改号为 v4.314。

- 日期：2026-12-13
- 版本：v4.314
- 任务：**安全修复（优先级高于功能）**。用户原话：「TLS 服务端 + 默认验证书链
  （现在 https 客户端**默认不验证书链**、会话私钥来自 **xorshift64\***
  非 CSPRNG —— 这是**能出事的**）」。
- 影响面：
  - `std/rand_cs.qma`（新模块，OS CSPRNG）；
  - `std/tls_net.qma`（TLS 网络层：CSPRNG + 默认证书链验证）；
  - `std/rand.qma`（头注释升级为"非密码学安全"）；
  - `std/tls_client.qma`（头注释：策略层在 tls_net，cv 语义）；
  - `std/httpc_net.qma`（HTTPS 默认路径随之变安全；文档说明逃生口）；
  - `examples/https_get.qma`（改用默认安全连接 + 诚实处理验证失败）；
  - `tests/t175_rand_cs.qma`（新自检）、`tests/run_win_tests.py`（注册）；
  - `tools/dev/xorshift_recover.py`（历史漏洞的可复现证据，一次性工具）；
  - 文档：本文件 + `02-language.md` / `07-gaps.md`（TLS 安全口径）。
- **本版按风险拆两个 commit**：
  - commit 1（本文件上半）：**CSPRNG**（改动面小、先落地）；
  - commit 2：**默认证书链验证**（改 `tls_connect` 默认行为，需更多联网验证）。

> 不变量：`VERSION` 与 `tools/stage0/qlm_cli.py` 里的 VERSION 常量**未动**
> （主树合入时统一 bump）。`bootstrap/qlmc/qlmc.qma` **未改** —— 本版全部是
> `std/*.qma` 与测试/文档，编译器不需要重编（验证用 HEAD 冷编产物
> `build/impl/qlmc.exe`，md5 `6160117e129d01219c0f1e31a6445ffe`，321.2 s）。

---

## 0. 取证（修前现状，四条）

TLS 相关文件：`std/tls_client.qma`（握手核心）、`std/tls13.qma`（密钥调度/
记录层）、`std/tls_net.qma`（网络+握手胶水）、`std/x509.qma`（解析+验链）、
`std/x509roots.qma`（12 根锚）、`std/p256/p384/rsa/x25519/aes/sha256/512`、
`std/httpc*.qma`；测试 `t66/t69`（密码学向量自检）、`t159/t161`（真实链验证）。
`bootstrap/qlmc/qlmc.qma` 里只有引用注释，没有 TLS 逻辑。

### 0.1 证书链验证：默认**完全不验证**，且连"私钥持有证明"都不校验
- `std/tls_net.qma:12`：「不校验证书链/有效期/域名」；
- `std/tls_client.qma:5-6`「不做证书策略」；`:15-16`「不校验证书链 / 有效期 /
  域名 / 用途；调用方必须自己决定是否信任 cert_pub」；
- **`cv`（CertificateVerify）只是存字段**：`std/tls_client.qma:462-467`
  只在 `fin_ok == 1` 时置 `r.ok = 1`；`cv` 在 `:413-430` 算完就没人用；
- 验链机制**存在但没接线**：`std/x509.qma:874 pub fn x509_verify_chain`、
  `std/x509roots.qma:89/101 pub fn x509_trusted_anchor / x509_verify_stored`；
  `std/tls_client.qma:475 fn tls_verify_chain` 是**私有**函数、仓库里没有
  产品代码调用（唯一调用方是 `tests/t159_roots` / `t161_p384chain`）；
- 产品路径：`std/httpc_net.qma:479-501` https 分支直接 `tls_connect` →
  `tls_send_app`，零验证；`examples/https_get.qma:5` 自述未做。
- **联网实测（修前，wine 跑 stage-0 产物）**：`pypi.org` → `ok=1 cv=1` 且同链
  手工 `x509_verify_stored` = 1；`example.com` → `ok=1`，但
  `chain_stored=0`（桥锚不在 12 根表）→ **握手照样成功**；
  `www.cloudflare.com` 同样 `ok=1, chain_stored=0`。
  ⇒ 默认 HTTPS 客户端接受任何证书链。

### 0.2 随机源：xorshift64*（非 CSPRNG）
- `std/rand.qma:2-3`：「xorshift64*（Vigna）…种子默认取 `now_ns()`」；
  `:27-44 _rand_state()` 未播种时 `x = now_ns()` 再混合；状态在
  `static_word(8)`；`:45 rand_next()` 输出 `state * 2685821657736338717`。
- TLS 专用：`std/tls_net.qma:20-31 fn tls_random(n)`：
  `rand_seed(now_ns() ^ (now_ns() >>> 7))` + `n` 次 `rand_next() & 0xFF`。
  注释自述「不是 CSPRNG，握手临时密钥够用」。

### 0.3 关键问题：TLS 会话密钥**是**由它生成的 —— 且不只是"种子弱"
- `std/tls_net.qma:45-50`：`rnd = tls_random(64)`；
  `priv = rnd[0:32]`（**X25519 临时私钥**）、`crnd = rnd[32:64]`
  （**ClientHello.client_random，明文发送**）。
- `std/tls_client.qma:326 shared = x25519(priv, server_pub)`；`:328-345`
  派生握手流量密钥；`:432-441` 派生应用流量密钥 —— **全部会话密钥只来自
  `shared`**。
- **结构性可预测（本版最重要的发现）**：`priv` 与 `crnd` 来自**同一次
  `tls_random(64)` 的连续输出**。xorshift64* 是 GF(2) 上的线性递推，
  64 位状态；`rand_next()` 的乘数 `M` 是奇数 ⇒ 每个公开字节给出状态低 8 位的
  线性方程。**32 字节公开的 client_random = 256 个线性方程 > 64 个未知数**
  ⇒ 唯一解出状态 → 反向递推 → **直接算出临时私钥**，不需要知道种子、
  不需要猜时间。证据：`tools/dev/xorshift_recover.py`（见 §1.3 输出）。

### 0.4 降级面：现状已经很小（无需改代码）
- `std/tls_client.qma:235` supported_versions **只发 TLS 1.3（0x0304）**；
  `:243` cipher suites **只发 0x1301（AES-128-GCM-SHA256）**；
  `:286-289` 校验 ServerHello `suite == 0x1301`；`:311-321` 校验服务器选中
  版本必须 0x0304 ⇒ **无法降级到 TLS1.0/1.1/1.2，也没有弱套件**。
  唯一缺口是 `cv` 不校验（见 0.1，commit 2 修）。

## 1. commit 1：TLS 会话密钥改用 OS CSPRNG

### 1.1 缺陷
`std/tls_net.qma` 的 `tls_random(64)` 用 `std/rand` 的 xorshift64*；`priv`
与明文发送的 `crnd` 同源 ⇒ 会话密钥可被第三方计算（§0.3）。

### 1.2 修法
1. **新增 `std/rand_cs.qma`**：Windows `advapi32!SystemFunction036`
   （RtlGenRandom，OS CSPRNG）。**API 失败 → stderr + exit(1)，绝不回退弱随机**
   （"随机源坏了但继续跑"会把密钥静默变可预测）。
2. `std/tls_net.qma`：`tls_random` 改为 `rand_cs_bytes(n)`；删除
   `import std.rand`（TLS 路径不再有任何 xorshift 依赖）。
3. **代码注释里写死"公开值与私钥无代数关联"**（给下一个改这里的人）：
   `rand_cs_bytes(64)` 的两半是**同一次 CSPRNG 调用的独立输出**——公开一半
   推不出另一半；**不要为了省一次调用把公开值和私钥改成任何确定性关系**。
4. `std/rand.qma` 头注释升级：**非密码学安全**，密钥/会话密钥/nonce/token
   禁用；安全随机用 `std/rand_cs`。
5. 平台边界：`@ffi` 仅 PE 可编译，而 TLS 网络路径本身只在 Windows 可用
   （`tcp_connect` 依赖 getaddrinfo）。Linux 将来要 CSPRNG 时**另建
   `std/rand_cs_linux.qma`**（getrandom(2) 走 `syscall`），不混进同一模块
   （`@ffi` 与 `syscall` 在对方后端都是声明期硬失败）。

### 1.3 验证："改前可预测 / 改后不可预测"
**改前（xorshift）**——`python3 tools/dev/xorshift_recover.py`：
它先复刻修前的 `tls_random(64)`（同一个 seed），然后**只拿公开的 client_random
（后 32 字节）**恢复状态并反推前 32 字节；实测与真实私钥**逐字节相同**：

```
priv (secret)      = 0c1c…（略）
client_random (公) = …
仅凭公开 client_random 恢复出的 priv = <与 priv 完全相同>
✅ 证据成立：只凭明文发送的 client_random 就能算出 X25519 临时私钥
   （不需要知道种子、不需要猜时间；xorshift64* 的公开输出线性可逆）
```

**改后（OS CSPRNG）**——同一个攻击打在 `rand_cs_bytes(64)` 的输出上：
```
$ python3 tools/dev/xorshift_recover.py --check-hex <64B hex>
✅ 攻击失败：这 32 字节不满足 xorshift 的线性关系（方程组不一致）
   ⇒ 公开一半推不出另一半；CSPRNG 两半是独立输出。
```
另：`tests/t175_rand_cs.qma` 钉住"两次调用输出不同 / 长度 / 非全零 / n=0 空串"，
stage-0 与 qlmc 两个编译器各编一遍并实跑 **PASS**（输出 `t175_rand_cs ok`）。

### 1.4 编译验证
- `qlmc build std/rand_cs.qma -lib` / `std/tls_net.qma -lib` / `std/rand.qma -lib`
  → 全 PASS（冷编 qlmc `6160117e…`）；
- `stage0 qlm_cli.py build <module> --target win --lib` → 全 PASS。
  （TLS 网络路径只在 Windows 后端，两个编译器在 PE 后端口径一致。）

---

## 2. commit 2：默认证书链验证（fail-closed）+ `cv` 参与判定

### 2.1 缺陷
- 默认**完全不验证**：`tls_connect` 只看握手成功；`std/tls_client.qma:462-467`
  设置 `r.ok = 1` 的条件只有服务器 Finished（`fin_ok`），**`cv`
  （CertificateVerify）只存字段、不参与判定** ⇒ 连"服务器持有证书私钥"都不校验；
- 验链机制存在但不接线：`std/x509.qma:874 x509_verify_chain`、
  `std/x509roots.qma:101 x509_verify_stored` 只有测试在用；
  `std/tls_client.qma:475 fn tls_verify_chain` 是私有函数；
- 产品路径 `std/httpc_net.qma:479-501` https 分支直接 `tls_connect` → 零验证。
- 联网实测（修前）：`example.com` / `www.cloudflare.com` 都能握手成功
  （`ok=1`），而同一条链 `x509_verify_stored = 0` —— **接受自己验不过的证书链**。

### 2.2 修法
1. `std/tls_net.qma` 新增 **`pub fn tls_policy_err(r, host) -> str`**（默认信任策略）：
   - `r.ok != 1` → `"not-handshaked"`
   - **`r.cv != 1` → `"cert-cv"`**（cv 必须通过；-1 算法不支持也拒绝）
   - 证书数 < 1 → `"cert-none"`
   - `x509_verify_stored(leaf, inters, host, wall_ms()/1000) != 1` → `"cert-verify"`
     （链验到 `std/x509roots` 内置 12 根 + 主机名 + 有效期）
   - `""` = 通过。**fail-closed**：验不过就失败，绝不做假验证。
2. `tls_connect(host, port)` 改为 `tls_connect_mode(host, port, verify=1)`：
   握手成功后先跑策略，**验不过不发 client_finished、不进入应用数据阶段**，
   返回 `ok=0` 且 `err` 为上述错误码。
3. 新增 **`tls_connect_insecure(host, port)`**（显式逃生口）：**命名即风险**；
   每次调用**打一行 stderr 警告** `warning: TLS certificate verification disabled`
   （不验证证书的 HTTPS 与正常连接看起来完全一样，只有日志能留痕）。
4. `std/httpc_net.qma`：`httpc_get`/`httpc_get_tls` 走默认安全连接；新增显式
   `httpc_get_tls_insecure(url)`（同样打警告）。
5. `std/tls_client.qma` 头注释澄清：**本层不做证书策略**（策略在 tls_net），
   `r.ok=1` 不等于证书可信；`r.cv` 语义写明。
6. `examples/https_get.qma` 改为默认安全连接（host 换成可验的 `pypi.org`），
   验不过就打印 `err` 并退出 —— 不给"看起来成功"的示例。
7. 新增测试：
   - `tests/t176_tls_policy.qma`：策略单元判据（not-handshaked / **cert-cv** /
     cert-none 三条都拒绝）；
   - `tests/t177_tls_cv_gate.qma`：**"改前接受 / 改后拒绝"的封闭证据** ——
     用 RFC 8448 §3 真实向量解密服务器 flight，翻转 CertificateVerify 签名
     最后一字节，再用篡改后 transcript 重算 Finished 并重新加密；此时
     `tls_client_handshake` 仍返回 `ok=1`（Finished 合法）但 `cv=0`：
     **v4.314 前 tls_connect 会接受（它只看 ok）**；v4.314 策略返回
     `"cert-cv"`、`trusted=0`（拒绝）。
     同时断言 RFC 测试证书（不在 12 根表）→ `"cert-verify"`（链验不假通过）。
   - 两者注册进 `run_win_tests.py` 自检档。

### 2.3 验证（"改前 / 改后"对照，全部实测）
`tools/dev/tls_state` 探针（打印 ok/cv/err + 手工 `x509_verify_stored`）：

| 目标 | 改前（HEAD 产物） | 改后 `tls_connect`（默认安全） | 改后 `tls_connect_insecure` |
|---|---|---|---|
| `pypi.org` | ok=1 cv=1 chain_stored=1 | **ok=1**（策略通过） | — |
| `example.com` | **ok=1**，chain_stored=**0**（接受不可验证链） | **ok=0 err=cert-verify** | ok=1 + stderr `warning: TLS certificate verification disabled` |
| `www.cloudflare.com` | **ok=1**，chain_stored=**0** | **ok=0 err=cert-verify** | ok=1 + 警告 |

- **cv=0 封闭证据**：`tests/t177_tls_cv_gate` 在 **stage-0 与 qlmc 两个编译器
  产物上都 PASS**（`t177_tls_cv_gate ok`）：篡改 CV 的向量 → `rb.ok=1, rb.cv=0`
  （改前接受）、`tls_policy_err="cert-cv"`（改后拒绝）。
- `tests/t176_tls_policy` 两个编译器产物都 PASS（`t176_tls_policy ok`）。
- **真实 HTTPS GET 端到端**：`examples/https_get`（改为 pypi.org）用
  **stage-0 产物与 qlmc 产物分别跑真实网络**，两边都：
  `handshake ok (cv=1)` → `cert chain=2 host_ok=1 time_ok=1` →
  `sent 75 bytes` → `got 1378 bytes` → `HTTP/1.1 200 OK`。
- 回归：`t66_tls13` / `t69_tls_client` 自检 PASS；`std -lib` 全量
  **PASS=71 FAIL=1**（唯一 FAIL 是平台排除的 `std/park_linux`；分母 72 模块，
  含新增 `rand_cs`）= **71/71**（基线 70 是下限，现已高于下限）；
  stage-0 `--lib` 编 `rand_cs/tls_net/tls_client/httpc_net/rand/x509roots` 全 PASS。

---

## 3. 降级面（不改代码，现状已最小）
- `std/tls_client.qma:235` supported_versions **只发 TLS 1.3（0x0304）**；
  `:243` cipher suites **只发 0x1301（AES-128-GCM-SHA256）**；
  `:286-289` 校验 ServerHello `suite == 0x1301`；`:311-321` 校验服务器选中
  版本必须 0x0304 ⇒ **结构上无法降级到 TLS1.0/1.1/1.2，也没有弱套件可谈**
  （TLS1.3 只允许 AEAD）。本版不改代码，只把口径写进文档。

## 4. 残余风险（如实登记，不要为了让文档好看而少写）
1. **内置根只有 12 个**（演示级信任集，非完整 Mozilla bundle）：
   `example.com` / `www.cloudflare.com` 这类桥锚不在表内的链**会被默认策略
   拒绝**（有意 fail-closed）。扩大根库是后续工作，不是本版能顺手收的。
2. **无 OCSP/CRL 吊销检查**：证书被吊销仍会验过（`07-gaps §2 TLS` 已登记）。
3. **验不动的算法**：SHA-1 证书签名、Ed25519/Ed448（CertificateVerify 只实现
   ECDSA P-256/P-384 与 RSA-PSS）；此类服务器会被 `cert-cv` 拒绝（fail-closed，
   不是假通过）。
4. **Windows-only**：`tcp_connect` 依赖 getaddrinfo，Linux 侧 TLS 网络未实现；
   CSPRNG 因此也只在 Windows 落地（Linux 将来另建 `std/rand_cs_linux`，getrandom）。
5. **`tls_connect_insecure` / `httpc_get_tls_insecure` 逃生口存在**：显式命名 +
   每次 stderr 警告，但代码仍可能误用 —— 代码评审与日志是唯一防线。
6. **会话票据/PSK/0-RTT 未实现**（TLS1.3 只用 1-RTT ECDHE+证书），因此不存在
   票据恢复的前向保密问题；但也没有 OCSP stapling 处理。
7. `cv` 的算法支持面窄（Ed25519 服务器会被拒），这是"fail-closed 而不是静默
   接受"的取舍。

## 5. 不变量 / 交付清单
- `VERSION`、`tools/stage0/qlm_cli.py` 的 VERSION 常量：**未动**（主树合入时 bump）。
- `bootstrap/qlmc/qlmc.qma`：**未改**；验证使用 HEAD 冷编产物
  `build/impl/qlmc.exe`（md5 `6160117e129d01219c0f1e31a6445ffe`）。
- 本版两个 commit：CSPRNG（`70584b3`，前半）+ 证书链默认验证（本 commit）。
- 新增 std 模块 `std/rand_cs` 后按门禁要求重生成 `docs/03-stdlib.md`
  （`tools/dev/gen_stdlib_doc.py` 的 DESC 表补一条；`check_docs.py` 只剩
  "VERSION 未对齐" 一项 —— 那是本分支分工内由主树合入时统一 bump）。
