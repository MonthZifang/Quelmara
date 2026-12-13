# v4.312 — TLS 安全：会话密钥改 OS CSPRNG + 默认证书链验证

- 日期：2026-12-13
- 版本：v4.312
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
