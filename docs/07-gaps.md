# 能力缺口与路线

> 本文只登记**做不到什么**和**先做什么**。实测数字见 [`06-status.md`](06-status.md)，
> 不在此重复。每条尽量给出复核方式或前置条件。
>
> 标记：✅ 已可用 ｜ 🟡 部分可用（边界见右栏） ｜ 🚧 规范已定、实现未做 ｜ ❌ 未做

## 1. 语言层

| 能力 | 状态 | 缺什么 | 影响 |
|---|---|---|---|
| 用户泛型 | ✅ v1.36 | 多类型参数 + 调用点推导（流不敏感、尽力而为）；显式实例化仍在 | 调用点不再啰嗦；推不出编译期报错并提示显式 |
| 泛型 struct / 泛型方法 / 泛型 enum | ✅ v1.63 | **泛型 struct**（解析期单态化 `Box[int]` → `Box__int`）；**泛型方法**（`impl Box[int] : Iface` 具体实例 + `impl Box[T] : Iface` 模板按实例展开成 `Box__X__m`，静态派发与 vtable 都通）；**泛型 enum**（`Opt[int]` 现场合成枚举，构造/模式/穷尽性按实例检查，嵌套实例与容器元素可用）。边界：实参须具名类型；泛型函数里 `Box[T]`/`Opt[T]` fail-fast；泛型 impl 泛型 enum 未做 | 通用容器与自定义和类型（Opt/Either/Tree）都能写；库层不用再按类型手写特化 |
| 类型约束（trait bound） | ✅ v1.61 | **能力约束** `Ord`/`Eq`/`Num`/`Bit` + **接口约束**（`impl T : Iface` 表校验）：声明期查"模板体不超过约束"，实例化期查"实参满足约束"，没写约束的模板按体内实际运算核对具体类型；泛型 struct 只接受能力约束 | 违反在调用点编译失败（此前"T 须支持 <"只是文档约定，struct 实参被静默按地址比较）；聚合（struct/enum）不满足 `Eq`，见 §7.6 |
| `map[K]V` | ✅ v1.41 | V 支持 int/bool/str + 具名 struct/enum（值槽按 agg 布局 N 字，set/get 按值拷入拷出）；**键仍限标量**；复合容器（vec/map）作值不做（需 mapinner 标签链） | 配置表/符号表不再拆平行 map |
| `vec[T]` | ✅ v1.37 | 标量/str/具名聚合/嵌套 vec（任意深度）/map 句柄全支持；**下标 `v[i]` v2.13 才真的能编**（此前只有 `.get(i)` 可用，`std/sort` 因此编不出来，见 §7.15） | 元素即用即取，无扁平化成本 |
| struct 内嵌套聚合 | 🟡 v1.39（**qlmc 部分**） | 字段可装 vec/map/chan/slice——按句柄 1 槽 / 视图 2 槽，方法/下标/派发全部可用（v4.246 实测两侧逐行一致）。**⚠️ 但 `struct` 套 `struct` 的字段 qlmc 不支持**（`_fail("本版 struct 字段不支持聚合类型")`，**`qlmc.qma:5464`**（原写的 `:3878` 已失效），理由是没有递归布局），stage-0 支持。**v5.31 调研补充：stage-0 支持的是 struct/enum/slice 字段（真支持，递归累加）；`[N]T` 字段两侧都是"假支持"（布局算 1 字，但被前端挡住不可观测）。**见 §4.11 | qlmc 侧缺递归布局 |
| 函数值 | ✅ v1.42 | `callr` 8 参 + struct/slice 实参（x86-64 第 7 参起走栈传参；A64 用满 X0-X7，>8 fail-fast）；裸函数名**无捕获**（捕获用闭包，见下行）；聚合返回值的目标不可间接调用 | 回调带聚合载荷可行；闭包是独立条目（v1.95 已绿） |
| 所有权检查 | ✅ v1.84 | rc 线性（use-after-drop / double-drop / move-then-use + 泄漏警告）+ **视图生命周期**（本帧栈视图从 return / 堆容器 / spawn 逃逸即报错，含结构体字段的污染传播）+ **写别名**（同基址独立视图区间可能重叠且都被写）+ **跨线程**（rc 句柄、栈视图进 spawn）。不查：多线程写同一堆内存的**数据竞争**、`mem_str` 裸指针来源、跨函数别名（被调方写 `[]T` 形参）。边界与口径见 `02-language.md` §8.3 | 切片/结构体字段的生命周期错误编译期拦下；仍**不是**"Rust 那套借用检查"（没有独占借用，切片零拷贝共享是显式语义） |
| `interface` | ✅ v1.97 | **原四项边界全清**：① **装箱带引用计数**（v1.83，块布局 `[rc][字节数][payload]`；块尾 / 提前 `return` / `break`·`continue` / 赋值替换 / 容器元素各走各的 retain·release，1 MB 堆上限下跑完 19 MB 装箱量）；② **同类型跨接口同名方法共存**（按接口名二次 mangling `Type__Iface__m`，两套槽位各走各的；静态调用 `t.m()` 报歧义并指引转接口值）；③ **接口与 impl 不必同源文件**（`pub interface` + 跨文件种子；同名同签名重复声明幂等，签名不一致报冲突，v1.88 起宽松占位不再冒充声明）；④ **AArch64 vtable 已接**（v1.97，代码段尾部一张 8 字节槽函数指针表 + `BLR` 派发，模拟器执行级 7 用例）。边界：接口值的静态类型是接口名，`impl T : Drop` 不会在装箱释放时被调用（`drop_table` 按具体类型挂载，v1.86 那条线）；热点循环每次装箱仍有 ~20 ns 分配成本（见 `06-status.md` §3.4j） | 热点循环装箱不再涨堆；每轮装箱约 20 ns、vtable 派发比静态调用慢约 0.6 ns |
| 错误处理 | ✅ v1.38 | result/option 载荷支持具名 struct/enum——库层可把 errno+上下文装入 Err（std 库尚未批量改造为富错误，属标准库工作） | 错误对象成为可能 |
| 模块系统 | ✅ v1.99 | 四件齐：① **`pub` 可见性**（v1.43）；② **限定语法**（v1.44，`lib.fn()` / `lib.Enum.Variant` / 限定模式）；③ **跨模块同名声明**（v1.99，per-module mangling：只在真重名时给导入方加 `<模块>__` 前缀，主文件保留原名；未限定引用按"本文件 > 唯一外部 > 歧义报错"解析；同名类型的方法与派生函数跟着换前缀）；④ **模块版本**（v1.99，`module util "1.2.3"` 声明 + `import util ">=1.2"` 要求，同 major 且 >=，不做 semver 求解——那是 qpm 的活）。边界：const 在解析期内联不参与 mangling（同名不同值仍报错）；同名 interface 视为同一份契约（签名一致即幂等）；限定 struct 字面量仍不做（用 pub 工厂函数） | 库层不用再靠 `http_`/`ws_` 前缀避免撞名；第三方库可以同名共存并按模块限定调用；导入方能声明"我要的版本" |
| 整数宽度 | ✅ v1.40/v1.56 | **语义全覆盖**：窄值在所有存储点截断（let / 形参 / 返回值 / 赋值 / struct 字段 / enum 载荷 / vec 元素 / 定长数组 / **切片别名写入**）；表达式内部按 C 提升不截断。`vec[u8]` 槽仍 8 字节属**内存打包**，已移到 §5 性能专项 | 不用再自己 mask；二进制格式读写窄值安全 |
| `@simd` | ✅ v1.85 | **四种形状全接**：int 归约（`paddq`）/ f64 归约（`addpd`）/ **f64 点积** `a[i]*b[i]`（v1.60，`mulpd` 两路）/ **int 点积**（v1.85）。int 点积没有 `pmulld` 可用（x86 无 64 位整数 SIMD 乘法），改用 3×`pmuludq` 拼 64×64→低 64，与标量 `imul` 逐位等价（含回绕）。点积要求两数组与累加器同类型，混写编译期报错。**仍不是向量化器**：只认这四种语句形状，其余循环原样走标量；4 通道与 32 位元素特化是性能问题，已转 §5 | 归约/点积不用手写；通用循环自动向量化仍没有 |
| 并发 | ✅ v1.98 | **原子原语双后端**（x86 `lock` 前缀 / A64 `LDAXR`+`STLXR` 重试）：`atomic_add`·`atomic_cas`·`mem_xchg`·`atomic_fence`·`now_cycle` 都能在 A64 上发射并执行；新增 `mem_load_acq`/`mem_store_rel`（x86 零成本 mov、A64 LDAR/STLR）、`thread_yield()`、`cpu_ns()`。**栈 pop 的 ABA 结构性消除**：pop 先取每栈消费者锁再 CAS head，正确性不再依赖"节点地址永不复用"这条隐含前提（单消费者走 `stack_pop_single` 快路径）。**WaitGroup 不再烧核**：三段退避（64 次 `pause` → 1024 次让出 → 1 ms 睡眠）。边界：A64 仍无线程（`spawn`/`parfor`），那里的并发原语只能单线程用；`wg_wait` 不是 futex park，长等待唤醒粒度 = 一个 `sleep_ms(1)`（本机实测见 `06-status.md` §3.5b） | 高竞争场景不必再加保护；要更低唤醒延迟仍需 futex/WaitOnAddress（见 §5） |
| 编译期求值 | ✅ v1.58 | `const` 右值：整型算术 + const 引用 + **const fn 调用**；`const fn` 支持 int/bool 形参与返回值、let/赋值/if/while/return、算术/比较/逻辑/位运算、递归（≤64 层），按有符号 64 位回卷（与运行时逐位一致）。仍无：str/浮点求值、泛型 const fn、跨文件 const fn 种子 | 常量表/尺寸计算/位掩码可在编译期算完，且与运行时同值 |
| 闭包 / 捕获 | ✅ v1.95 | 语法 `fn(x: int) -> int { ... }`（表达式位置）；值 = `{code, env}` 两字聚合；创建时按值捕获**1 字值**（int/bool/f64/str + vec/map/chan 句柄）；环境在堆上可逃逸（返回 / 存 `vec[closure]`）；同一函数内创建的闭包带编译期签名（返回值打标记、实参转换、聚合返回值开出参槽）。边界：捕获聚合/切片/数组/rc、体内写捕获变量、裸函数名当闭包传——三者编译期拒绝；递归与跨函数签名不支持（后者退回"按标量处理"）；C 后端 fail-fast | 回调不再需要把上下文塞进全局或结构体；`std` 的回调式 API 可以改成带捕获的写法 |
| FFI（自研后端） | ✅ v1.87 / 🟡 回调仅 qlmc 整数 | **出向 `@ffi("dll"[, "Sym"])`**：符号进 PE 导入表；**两个编译器的 ABI 不同**。stage-0：Win64 标量完整（整数 `RCX/RDX/R8/R9` + 浮点 `XMM0-3` 独立计数、第 5+ 个落 `[rsp+32+8k]`、32 B shadow、`bool` 32 位截断、有 `cstr_read`）；qlmc：Win64 **整数类**（同寄存器/栈/shadow），但 `f64` 走 GPR 位模式（对 C 静默错）、`bool` 返回不截断、**`cstr_read` ✅ v5.71 已补**（纯既有 IR 的 S 形扫描 + `mem_str`，三端同一份，见 `DEFECTS-R6-REPORT.md` §3）。**入向回调**：qlmc 的函数 ABI 恰好是 Win64 → 整数 1–2 参回调实测可用并进门禁（`s109`–`s111`）；stage-0 的函数 ABI 是 SysV 形状（`RDI RSI RDX RCX...`）→ Windows 从 `RCX` 传参时它读 `RDI`，回调必崩。边界：**仅 Windows PE**（ELF 是静态 ET_EXEC，无动态链接器，编译期 fail-fast）；无变参（`AL` 约定）；无按值 struct；**无 `.pdata`/unwind**（C++ 异常 / SEH 穿过回调帧未定义）；通用回调 thunk 未做；DLL/符号名错是**加载期**错误 | 出向调 Win32 可用；qlmc 的整数回调（线程 / 等待 / 定时器）可用；f64 回调、变参、按值 struct、stage-0 回调仍需编译器改造 |
| `defer` / RAII / `Drop` | ✅ v1.93 | **`defer` 语句 ✅ v1.48**：块级作用域、LIFO、执行到才登记、取退出时的值；形态限表达式/赋值；C 后端 fail-fast。**`Drop` ✅ v1.93**：`impl T : Drop { fn drop(t: T) }`（内建接口，不用声明）→ `let` 绑定的聚合变量在块尾 / `return` / `break` / `continue` **逆序**析构，跑在 `defer` 之后，析构体收到**原对象地址**（`c.fd = -1` 落在原对象上）；`let b = a` 与 `return a` 按移动处理（不双重析构）。边界：**按绑定**析构——形参 / 容器元素 / 字段副本不析构（只泄漏不悬垂，要唯一所有权用 `rc[T]`）；无字段 drop glue；`exit()` 不跑析构；C 后端不支持 | 资源生命周期从"约定"变成"语法"：fd/锁/缓冲在作用域退出自动释放 |
| 宏 / 反射 | ✅ v1.96 | **三件套齐**：① 属性宏 `@derive(Json, Eq, Show)` 作用于 **struct 和 enum**（enum 的 JSON 是 `{"$v":"变体", 载荷...}`，见 `02-language.md` §4.8.1）；② **通用 token 宏** `macro 名字(形参) { 记号 }`——语法分析前按记号替换，能生成声明 / 表达式 / 注解本身；③ **反射** `refl_*[T](i)`：常量下标折叠成字面量，**运行时下标改写成按需生成的 if 链**（能写"遍历字段"的循环）。字段类型：int 族 / bool / str / **f64** / 本文件 struct·enum / vec[这些]。边界：泛型 struct·enum 模板不能直接派生（先实例化）、`f32` 字段不支持、宏无卫生性且不能拼接记号、运行时反射是 O(n) 分支不是 O(1) 表、反射不能读字段值 | 序列化 / 判等 / 展示不用手抄字段表；聚合可按值判等（原生 `==` 已按字段结构比较，§7.6） |
| 字符串插值 / `format` | ✅ v1.61（qlmc 侧 v4.239 补齐） | **插值字符串：stage-0 ✅ / qlmc ✅ v4.239**（v4.238 才发现 qlmc 一直没实现；qlmc 的实现是展开成普通 `+` 拼接，不做 stage-0 的单次分配优化，见 §4.4）（`f"n={n}"`：int/bool/f64/str，段内任意表达式，`{{`/`}}` 转义，单次分配；比手写 `+` 链快约 10%）；`format(fmt, ...)` 变参仍无——插值已覆盖该用途 | 拼接不再冗长；`+` 链已被 v1.3 融合成单次分配，不存在 O(n²) |
| `switch` | — | 用 `match` 代替（设计选择） | — |

## 2. 标准库

| 类别 | 缺什么 | 撞到什么场景 |
|---|---|---|
| 压缩 | ✅ v1.32：多 member gzip 拼接流 + **zlib 容器**（RFC 1950，含 adler32 校验）；`adler32` 也可单独用 | 仍无 zlib 预置字典（FDICT）与 raw inflate 的窗口复用 |
| TLS | ~~根证书库~~ ✅ **v2.97**：`std/x509roots`（12 个主流根 DER 内联 + 按主题 DN 配锚 + `x509_verify_stored` 一键验证）。~~P-384/SHA-384~~ ✅ **v2.99**：`std/p384`（12 limb Montgomery + Jacobian，P-384 ECDSA）+ `rsa_verify_pkcs1_sha384` + **摘要算法与曲线解耦**（按子证书 signatureAlgorithm 选摘要，不再按签发者密钥宽度硬绑 SHA-256）。12 个内置根的自验证覆盖 **5/12 → 11/12**（唯一剩余是 Certum 的 SHA-1 自签，RFC 9155 已弃用，不实现）。**仍缺**：SHA-1 签名、Ed25519/Ed448 证书、RSA-PSS 证书签名（PSS 只做了 TLS 1.3 CertificateVerify 那个用途）、OCSP/CRL 吊销检查 | sha256/384-RSA 与 P-256/P-384 ECDSA 的链都能验（覆盖公网绝大多数）；吊销状态不检查（证书被吊销仍会验过）; **v4.312 安全收口**：① TLS 会话随机改用 OS CSPRNG（`std/rand_cs`；此前 xorshift 的公开 client_random 可反推 X25519 临时私钥，见版本 CHANGELOG）；② `tls_connect` **默认验证证书链**（CertificateVerify + 内置根 + 主机名 + 有效期，fail-closed；`tls_connect_insecure` 是显式逃生口、每次调用打 stderr 警告）。**仍缺**：完整 Mozilla 根集（现 12 根；example.com / www.cloudflare.com 这类桥锚不在表内的链会被默认策略拒绝 —— 有意 fail-closed）、OCSP/CRL 吊销、SHA-1/Ed25519 证书签名、Linux 侧 TLS 网络。|
| HTTP 客户端 | ✅ v1.50：`std/httpc`（URL 拆分 / 请求构造 / 响应解析 content-length+chunked / 重定向判定，纯函数）+ `std/httpc_net`（get / get_tls / get_follow，Windows，loopback E2E 实测）。**v3.12 修掉接收侧两层 O(n²)**：老循环每轮 `buf = buf + part` 且整段重解析，2 MB 响应即 `heap_limit_mb exceeded`；现在可扩容缓冲 + 头块只解析一次 + 增量 chunk 状态机，8 MB 45 ms。数字见 `06-status.md` §3.66 | 仍缺：连接池 / 流水线、自动解压 Content-Encoding、HTTP/2、Linux DNS、**总时长上限**（要接 `std/net` 的 `*_to` 三件套）；`httpc_net` 自带 64 MB 接收上限，超限返回已收部分且 `complete=0` |
| 路由 / 中间件 | ✅ v2.10：`std/router`（`/users/:id` 参数段、尾部 `*` 通配、query/尾斜杠归一化、参数捕获、方法白名单）+ **`std/http` 已可导入**（原有 40 个顶层函数里 29 个补成 `pub` + `///`，本版新增的 10 个路由/中间件 API 也全部公开——现在 54 个顶层函数 / 39 个公开）并带**路由表 + 中间件链**：`http_route`（64 条）/ `http_use`（16 个；1 = 继续，0 = 终止）/ `http_dispatch` / `http_param` / `http_query`；匹配零拷贝（路径字节直接喂 `route_match_bytes`，注册期归一化 + 字面前缀过滤）。边界：先注册先匹配（不按具体度排序）、无正则路由、405 不带 `Allow`、handler 必须裸函数名（闭包是两字聚合，`callr` 进不了 reactor）；`std/sse` / `std/ws` 仍不可导入（§7.13） | 路径分发不用再手写 if 链；日志 / 鉴权 / gzip 协商按中间件链挂上去（`examples/http_router.qma` 是完整样板） |
| 静态文件 / MIME / cookie / session / multipart | **MIME ✅ v1.67**（`std/mime`）；**静态文件 ✅ v1.69**（`std/staticfile`：URL 解码 / 穿越防护 / index / Cache-Control / ETag / Range + `static_serve` 直接产出 200/206/403/404 完整响应）；剩 If-None-Match / Last-Modified / 分块发送 / gzip 协商；**Cookie ✅ v1.70**（`std/cookie`）；**Session ✅ v1.71**（`std/session`：TTL 惰性过期 / 滑动续期 / 墓碑销毁；sid 可预测、无后台 GC、无并发保护）；**multipart ✅ v1.72**（`std/multipart`：boundary / 字段与文件 / CRLF 正文） | 这条 §2 行已全绿 |
| `chunked` 请求体 | ✅ v2.95：`std/http_chunk`（`chunk_scan`/`chunk_pack`，纯内存零 socket）+ `std/http` 派发循环就地解包；chunk-ext 与 trailer 丢弃、TE 覆盖 Content-Length（RFC 7230 §3.3.3，两种头序都验）、病态流 400。`tests/t158_chunk.qma` 三后端同一份夹具。仍缺：TE 为 gzip 等其它编码（501）、`Transfer-Encoding` 响应侧分块发送 | 部分客户端上传已可用 |
| DNS | ✅ **v3.03**：**`std/net/dns`**（自研 DNS 解析器，纯 Quelmara）。Windows 仍走系统 `getaddrinfo`（v1.25；v2.07 起 `AF_UNSPEC`，v4/v6 都返）；**Linux 侧新增 `dns_resolve(name)`**——读 `/etc/resolv.conf` 取 nameserver（v3.05 起全部轮询）、自己拼 A 查询、UDP 发 53 端口、自己解析应答（含名字压缩指针），不依赖 glibc/NSS。实测 `example.com` / `cloudflare.com` 真实解析成功。差分测试 `tests/dns_test.py`（38 项，Python 独立实现对拍）。**边界**：只查 A 记录（AAAA 未做）；**v3.04 已带超时**（`udp_recvfrom_to`，3 s，超时返回空串）、**v3.05 已支持多 nameserver 轮询**（`dns_resolv_all` + `dns_resolve_ex`，每个 ns 独立超时）；无 search domain / ndots（必须是 FQDN）；无 EDNS(0)、无 TCP 回退、无 DNSSEC；压缩指针只跟一跳 | 域名解析不再需要 glibc；Linux 上 `dns_resolve` 直接可用。要 v6 得先补 AAAA + POSIX 的 `tcp_listen6` |
| IPv6 | ✅ v2.07：**TCP 全链路**——`tcp_listen6`（AF_INET6 + `sockaddr_in6` 28B + `IPV6_V6ONLY=0` 双栈，同一端口同时接 v4 映射连接）；`tcp_connect` 的 family 从 `AF_INET` 放宽到 `AF_UNSPEC`（IPv6 字面量与 AAAA 记录直接可用，失败沿 `ai_next` 回退——`localhost` 先给 `::1` 时 v4-only 服务端仍能连上）；`tcp_peer_raw`（`getpeername` 的 20 字节视图）+ `std/net/addr`（`ip_family` / `ip6_parse` / `ip6_format`（RFC 5952）/ `ip4_format` / `peer_ip` / `peer_port`，双栈上的 `::ffff:a.b.c.d` 还原成点分） | ~~**UDP 没有 v6**（`udp_sendto` 的地址参数是 u32 网络序，要改成 16 字节 API 才带得动 v6）~~ ✅ **v3.20**：新增 `udp_open6`/`udp_bind6`/`udp_sendto6`/`udp_recvfrom6{,_to}` 五个内建 + `std/net/udp6`，`::1` 回环收发实测通过（`tests/t173_udp6.qma`）。**踩坑**：Windows 的 `AF_INET6` 是 **23** 不是 10，写死 10 会让 `bind` 静默返回 -1；`recvfrom` 必须返回 `buf+8`（数据指针）不是 `buf`；`__net_fail_<tag>` 标签要手工在运行库里定义。**仍缺**：~~`net_serve`（IOCP reactor）仍只绑 v4~~ ✅ **v3.21 已双栈**（同一端口 v4/v6 都通）；源地址丢弃（无 `udp_recvfrom6_from`）；Linux 侧 `tcp_connect`/`tcp_listen6` 编译期报错；无 zone id（`%eth0`）、不做 `::a.b.c.d` 兼容地址归一 |
| TCP 批量收发 | ✅ **v3.06 接收 / v3.07 发送 / v3.08 接收超时 / v3.10 发送超时**：`std/net` 有 `recv_all`（读到对端关闭）/ `recv_all_max`（有上限）/ `recv_exact`（精确 n 字节）/ **`send_all`（循环写到发全）**，以及带毫秒超时的 `recv_all_to` / `recv_all_max_to` / `recv_exact_to`。`t163_recvbatch.qma` 接收 4 场景 + `t164_sendall.qma` 发送 3 场景（含 **4 MB 零拷贝**）+ `t165_recvtimeout.qma` 超时 3 场景。**v3.07 的关键修复**：`send_all` 第一版用 `substr` 切尾巴 → 每轮复制剩余数据 → O(n²) 堆爆 512 MB 上限（实测 `heap_limit_mb exceeded`）；改用新内建 `str_ptr(s)` + `tcp_send_n(fd, ptr, n)` 零拷贝推进，4 MB 一次通过。**v3.08 的关键修复**：`recv_all` 只认对端 FIN，半开连接下**永久阻塞**（实测 12 s 不返回）；新增内建 `tcp_recv_to`（`SO_RCVTIMEO`，Windows 毫秒 / Linux `timeval`）与三个 `*_to` 组合子。**v3.09 的关键修复**：六个接收函数的累积从 `out = out + part`（O(n²)）改成缓冲区 `_recv_buf`（一次分配 + 翻倍扩容 + 原地 `mem_copy` + 末尾 `mem_str`），4 MB / 4 KB 分块**从 `heap_limit_mb exceeded` 变成 75 ms**，4 MB / 64 KB 快 2.4×（`tests/t166_recvbulk.qma` 5 场景）。边界：**发送侧仍无超时**（`tcp_send_n` 阻塞，背压语义）；超时粒度是"每次接收"不是"总时长"；`ms = 0` 是**不限时**（等到底），不是非阻塞探测（v3.04/v3.08 文档写错，v3.09 更正）；峰值内存 ≤ 2 倍（扩容瞬间新旧缓冲并存）；`recv_all` 无总长上限（到 512 MB 堆上限 fail-fast）；`str_ptr` 返回的指针只在源 str 存活期内有效（无生命周期检查）。**v3.10 补发送侧**：`send_all_to` / `send_to` + 内建 `tcp_send_n_to`，对端不收时不再永久阻塞（实测改前 12 s 不返回）。实现**不是** `SO_SNDTIMEO`——它在 Win32 上对零窗口的阻塞发送不生效（设 5 s 也挂 40 s+，见 `06-status.md` §3.65），改成「先 `select`/`poll` 等可写、再 `send`」。边界：仅 x86_64（arm64 无 `poll` 系统调用，编译期 fail-fast）；`ms` 是每次 `send` 的预算不是总时长；`ms = 0` = 不限时 | 大包高吞吐不再丢尾巴；HTTP/TLS 的批量写有了正确语义；慢客户端/半开连接不再挂死服务线程 |
| 可靠 UDP | UDP 四件之上未做 | 游戏/实时传输 |
| 日志 | ✅ v2.03：**`std/log`**（级别过滤 / **绝对时间戳**（RFC 3339 毫秒 + 时区偏移，同一毫秒内复用缓存）/ **stdout·stderr 双通道** / 结构化 `k=v` 字段 / 每行持锁不交错）+ **`std/logfile`**（追加写 + **按大小轮转** `.1`…`.keep` + 64 KB 攒批 + `logf_tee` 同时打控制台 + 共享打开可边写边 tail）。边界：文件通道走 `std/fs`，**仅 Windows PE**；攒批的崩溃窗口最多 64 KB（要即时落盘调 `logf_flush`，掉电仍要 `fs_sync`）；不做 syslog/网络输出、不做压缩归档、级别不能热加载 | 生产可观测性：日志能对上外部系统的时钟，stdout 留业务、stderr 留诊断，文件自己滚动；写路径 434 ns/行（173 MB/s），被过滤的行 2 ns |
| 编码 | ✅ v1.29：`std/utf8`（严格解码/编码/校验/按字符切片）+ `b64url_*`（hex v1.19 已补） | 仍缺 Unicode 规范化与大小写折叠；**f64 打印已修（v1.51）**：定点/科学计数按 C 后端口径逐位一致（`__f64_to_str` 有限值路径漏长度前缀已补），仍缺最短往返表示（grisu/ryu） |
| 数学 | ✅ v1.47：`exp`/`log`/`log2`/`log10`/`pow`/`sin`/`cos`/`tan`/`asin`/`acos`/`atan`/`atan2`/`sinh`/`cosh`/`tanh`/`hypot` + 常数助手（Cody–Waite 双字归约；sin/cos 误差随 |x|·1.1e-16 增长，多字 π 归约未做） | 图形、统计、复利 |
| 哈希 | ✅ v1.35：SHA-1 / SHA-256 / FNV-1a 32/64 / MD5（仅兼容用途）；✅ v1.53：**SHA-512 / SHA-384 + HMAC-SHA512** + **CRC-64/XZ**（FIPS 180-4 / RFC 4231 / ECMA-182 向量全过） | ✅ v1.55：**BLAKE2b**（RFC 7693，含 keyed 与变长输出）；仍无 SHA-512/224、SHA-3 |
| 数据结构 | ✅ v2.05：**set[int]·set[str]** / **deque** / **LRU**（自建开放寻址表 + 双向链表，单句柄）/ **RingBuf·MinHeap**（`std/ds` 补成公开模块：13 个 `pub` + 全量 `///` + `tests/t129_ds.qma` + `bench/ds_bench.qma`） | 边界：`std/ds` 只存 int（`MinHeap` 是 key-only，句柄打包进 key 低位）；空/满哨兵 -1 与元素值同域；LRU 的 key 只有 int（字符串先 `fnv1a64`）、无 TTL、无容量自适应；全部非线程安全 |
| 定时器 | ✅ v2.08：**`std/timer`** 从"不可导入"到可用——轮询式定时器（无后台线程/无回调），二叉最小堆落在 **mem 块**（`static_word(13)/(14)`）而非 `vec`（`vec` 句柄存进静态字会丢类型标签）；`timer_after`/`cancel`/`poll`/`pending`/`clear` 五个 API，push/poll 均 O(log n)，取消 O(1)；`tests/t131_timer.qma` + `bench/timer_bench.qma` | 边界：**轮询式**——没人 poll 就不会触发（没有后台线程）；`timer_pending` 是 O(n) 扫描；同一时刻到期按 id 出堆（不做优先级）；非线程安全；进程退出不清理（`timer_clear` 要自己调） |
| 持久化 | ✅ v1.102：**`std/fs`**（open / read / write / seek / size / sync / close / rename，`@ffi` 直调 kernel32）+ **`std/kv`**（追加日志 + 内存索引：put / get / del / has / len / compact / sync，重开重放，**撕裂尾与垃圾尾都能恢复**，压缩把覆盖写后的日志压回一半）。边界：**Windows PE**（ELF 后端无动态链接器，`@ffi` 编译期 fail-fast）；值全量驻留内存（内存 ≈ 数据集大小）；无 SQL / 事务 / 并发写保护；**写路径已批量提交**（v2.01：每 64 条合并一次 `WriteFile`，`kv_sync`/`kv_close`/`kv_compact` 前冲刷；代价是进程被强杀最多丢最后不足 64 条，掉电仍要 `kv_sync`）；**语言内建仍只有元数据操作**（`file_exists`/`file_size`/`fs_mkdir`/`fs_remove`），读写走 `@ffi` 是当前方案，内建 `file_*` 要同时改 x86 与 A64 两个发射层，未做 | 配置 / 会话 / 计数 / 缓存元数据都能落盘；SQL 与大于内存的数据集还要 mmap 视图 + 页缓存 |
| 正则 | ✅ v1.57 | `std/regex`：回溯 VM（字节码 + 显式栈，无 AST），字面字节 / `.` / 字符类（含 `\d \w \s` 及否定式）/ 转义 / 贪婪量词 `* + ? {n} {n,} {n,m}` / 交替 / 分组 `( )`·`(?: )` / 锚点 `^ $`；`regex_compile` / `match` / `match_full` / `exec` / `find` / `replace` / `replace_all`。**不做**：捕获组、反向引用、环视、懒惰量词、多行模式、Unicode 属性；病态模式由 400 万步上限兜底。期望值全部由 Python `re` 现算的差分对拍见 `tests/t99_regex.qma` | 文本清洗 / 表单校验 / 路由匹配不必再手写逐字节扫描 |
| CLI | ✅ v1.29：`std/cli`（`--k=v` / `--k v` / `-k v` / 布尔 / 位置参数）；无子命令与自动 usage | 子命令要自己 switch |
| 国际化 | 无 locale、无 Unicode 分类、无大小写折叠 | 多语言输出 |

## 3. 工具链

| 项 | 状态 | 缺什么 |
|---|---|---|
| 调试器 | ✅ v1.75 / v1.80 | **两种调试信息一份数据源**：`.qlmdbg`（自研 JSON，带 `bind`/`last` 活跃区间，调试器读它）+ **标准 DWARF v4**（`.debug_abbrev`/`info`/`line`/`loc`，外部工具读它，地址用 RVA）。`quelmara debug` 源码断点（`break 文件:行` / `break 函数`）/ `step` / `next` / `finish` / `print a.b.c` / `locals` / `bt` / `list`（Windows 调试 API，int3 软断点 + RBP 帧链，零外部依赖）。边界：仅 Windows PE（ELF 后端未接节写出）；**不发 PDB**（无 MSVC 工具链可验证）；库函数帧无行号（`<library>`）；调试构建默认不内联（否则源码断点静默不命中）；变量只在"最后一次使用之前"可见；`print` 限变量与字段路径。测试 `tests/debugger_test.py` + `tests/dbg_test.py` + `tests/dwarf_test.py` |
| LSP / 补全 | ✅ v1.91 | **语义索引 + 补全/跳转/引用/重命名/悬停/大纲/全局符号**（`quelmara lsp`，stdio LSP 3.17 子集，零依赖）。索引是**容错**的（不经过编译器前端，一个语法错误不会让整篇符号消失），词法另有位置信息并与 `qlm.tokenize` 全仓库对拍。边界见 `05-toolchain.md` §1.4：**诊断只到词法/结构层**（不做类型检查）、`didChange` 整篇重建（无增量索引）、成员解析靠语法推断（推不出就退化为本文件成员）、重命名只改解析得到的引用。编辑器里从此能补全、能跳转、能改名 |
| 文档生成 | ✅ v1.92 | **`///` 是语言层语法**（`02-language.md` §2.4）：紧贴顶层声明、`//!` 模块文档、空行即脱离、`////` 不算、缩进不收；前端按行挂到声明上（`f["doc"]` / `type_docs` / `module_doc`），**不进记号流**（lexdiff/parsediff 契约不变）。工具链 `quelmara doc`：Markdown/JSON、`--check` 漂移、`--missing` 覆盖门禁；std 全库 387 个公开声明 100% 覆盖，`03-stdlib.md` 与源码同源。边界：只收顶层声明（`impl` 内方法文档未做）、不做交叉引用/链接校验、不渲染 Markdown、全量不增量 | API 文档从源码长出来；门禁拦『写了文档却挂不上』与『声明没文档』 |
| 库归档 `.qla` | ✅ v2.11 | **目标文件格式**：`QLA1` 容器（header JSON + `meta` 段 + 全局数据段，段级 + 整体 sha256，**确定性字节**——同源码同编译器同字节，sha256 即身份），内容是**已降级+已优化**的 QuIR + 全局区 + 符号表 + 类型布局，不含源码也不含机器码。**函数级增量**：每个函数按「自身 AST + 类型环境摘要（类型表/接口/析构表/配置）+ 被引函数的签名 + **内联传播**」算哈希，未变就复用档案里的 IR（无改动时产物与全量构建**逐字节相同**）；`build --incr` 实测 2.4×（下限是解析）。**二进制库**：`build --lib` 不做 DCE、带符号表与类型布局，`--lib-input` 只取签名与布局、`link` 按名字解析合并 IR（`call`/`fnaddr`/vtable 槽），**源码可以不分发**。边界：仅 PE/x86-64；档案跨编译器/跨配置不复用（指纹 + 配置摘要不符直接报错）；改被内联的小函数会连带重编调用链（正确性要求，见 `05-toolchain.md` §1.8）；泛型模板与 `const` 不从档案导出；无跨档案内联；`--dbg-info` 不走档案。见 `05-toolchain.md` §1.8、实测 `06-status.md` §3.22、回归 `tests/qla_test.py`（32 条） |
| 包管理 | ✅ v1.99 | **qpm 全链路**：三种来源（path / git / **registry**）+ **sparse 索引**（每包一个 JSON，解析不下载包体）+ **确定性 `.qpk`**（同源码同字节，sha256 即身份）+ `publish` / `yank`（同版本不可覆盖，撤回不删历史）+ **传递依赖**（读每个包自己的 `[deps]`，同名区间取交集选最大版本，git 归一化 rev，跨来源直接报冲突，环可安装并提示）+ 锁 v2（`--locked` 可复现、`verify` 锁/清单/磁盘三方校验、`tree`）。边界：**一个项目只从一个 registry 解析**、无签名/公信链、无多租户权限（只有 Bearer token）、无构建钩子、无增量（每次重解析重落地）。细节见 `05-toolchain.md` §4 |
| 增量 / 并行编译 | ✅ v1.100 | **单元级增量**（内容寻址缓存：编译器指纹 + 主文件 + **精确 import 闭包** + 源根目录清单 + `QLM_*` 环境快照，任一不符即重编；产物 sha256 校验，半截/损坏的条目不会交出去）+ **单元级并行**（`build -j` 多源、`test -j` 多文件，进程池，输出顺序与串行一致）。边界：这一层省的是**整个单元**的重编；函数级增量由上一行的 `.qla` 提供（v2.11），两者叠加：缓存未命中时，`.qla` 仍能复用没变的函数；单文件内部不并行；并行收益受进程创建成本限制。见 `05-toolchain.md` §1.7 / §1.8、实测 `06-status.md` §3.14 / §3.18、回归 `tests/cache_test.py`、`tests/qla_test.py` |
| 性能回归门禁 | ✅ v1.88 | **`tools/dev/bench_gate.py`**：`bench/gate_bench.qma`（**Quelmara 写**，输出 `QLMBENCH`/`QLMCAL`/`QLMDIGEST`）+ 校准归一化（换机器仍可比）+ 噪声闸 + 双模式（本机基线 `--check` / CI 同机交错 A/B `--ab REV`）+ 校验和与体积硬判；CI 独立 `perf` job。边界：基线按 CPU 型号分 key（换机器 SKIP，不误判）；不做统计显著性检验（min-of-N + 离散度）；不是微架构计数器（无 cycles / 分支失败率）；`quelmara bench` 的进程墙钟口径保留，两者分工见 `05-toolchain.md` §1.3 |
| 覆盖率 / fuzz | ✅ v1.83 | **行 + 分支覆盖**：`quelmara cov` = 调试器逐行/逐 `jcc` 断点采集 + `tools/qlm_cov.qma`（**用 Quelmara 写**，自己读 PE 节表 + `.qlmdbg` JSON）汇总；行/分支/函数/文件四级，`--min`/`--min-branch` 双门禁，`--append` 多次运行累加。分支判定用 EFLAGS 不单步；只收"目标为语句入口"的源码级分支（`assert` 失败块/越界 panic 块/`args()` 展开不计入）。**fuzz ✅**：`quelmara fuzz` = `tools/qlm_fuzz.qma`（Quelmara 写的变异器，确定性 LCG）+ `qlm_fuzz.py` 判定（built/rejected/deep/bug/slow 五分类，`bug` 退出码 1）。边界：不采条件级 MC/DC（`&&` 子条件按各自 `jcc` 自然计数）；采集靠断点，大文件线性慢；fuzz 默认只跑前端；非 UTF-8 源文件抛 `UnicodeDecodeError`（§7.11） |
| 服务端运行时自举 | ✅ v2.12 | **IOCP reactor 从 stage-0 搬到 `std/net/reactor.qma`**（Quelmara 源码）：v1.4 起手搓的 400 行 IR（`__net_serve` / `__net_worker` / rec 池 / accept 循环）全部删除，stage-0 只留 `thread_start`（Win64 线程入口 ABI）与 `net_config`（编译期读 `[net]`）。worker 数 = `[net] io_threads`（默认物理核数），完成端口共用一个（per-reactor 实测更差，见 `06-status.md` §3.23）。分层：`std/net/reactor.qma` 仅 Windows PE（`@ffi`）/ `std/net.qma` 不含 `@ffi`（但 `tcp_*` 内建目前也只在 Windows 实现）/ `std/net/core.qma` 槽位层。边界：**仍只有 Windows**（Linux epoll/io_uring reactor 未做）；accept 在**主线程单点**（未做多 acceptor + `SO_REUSEPORT`，`[net] reuse_port` 目前是声明未用）；`max_conns` 用 `atomic_add` 计数、拒绝发生在 accept 之后（连接已被内核接受一次）。回归：主回归 + `tests/http_router_test.py`（20 项 E2E） | 服务端链路（http/ws/sse/router/reactor）100% 本语言实现；改事件循环不用再碰编译器 |
| stage-1 编译器 | ✅ v2.38（**自举不动点达成**；f64 数值部分已支持） | **`bootstrap/qlmc/qlmc.qma`**（约 5.7 千行 Quelmara）：`.qma` -> PE32+ **全链路**，后端为三地址 IR + 两段式寄存器分配 + `cmp/jcc` 融合 + **按函数多核并行**（`-j N`，产物与线程数无关）。**子集 S20**：int/bool/str、struct、定长数组 `[N]T`、enum/match、vec[T]（**容量可变，满了翻倍**）、map[K]V、切片 []T、defer、import、@ffi、**闭包（无捕获）**、聚合作形参/返回值、**形参与实参不限个数（第 5 个起走栈）**、`for`/`break`/`continue`、`while`、`let`/`mut`、`const`（**整型常量表达式，解析期求值**）、`print`、`len`、`assert`、递归、算术/比较/短路逻辑、**位运算与移位（`& | ^ ~ << >> >>>`）**、**进制字面量（`0x`/`0b`/`0o` + 下划线）**、**`vec[Struct]`（元素步长按 `_ty_size`）**、**`else if`**、**`spawn`/`join`（真线程）**、**内存原语与串/诊断内建**（`mem_alloc`/`mem_free`/`mem_load8`/`mem_store8`/`mem_load64`/`mem_store64`/`mem_copy`/`mem_zero`/`mem_cmp`/`mem_str`/`chr`/`substr`/`cstr`/`eprint`/`int.to_str`/`str.to_int`/`file_exists`/`now_ns`）、**`s[i]` 字符串下标**、**import 逐级向上查找**、str 拼接与内容比较。与 stage-0 **逐字节差分**通过（`tests/qlmc_test.py`：24 组用例 + 并行确定性 2 条）。**自举状态（v2.38）**：**不动点仍成立** —— `qlmc` 编自己 → stage-2（467 968 B），stage-2 再编自己 → stage-3，两者逐字节相同（`-j1`）。stage-2 编 `tests/selfhost/` 全部 **23 组**独立程序与 stage-1 逐字节相同。`python tests/bootstrap_test.py --strict` **五级全 PASS**。**仍缺**：`-jN` 编自己（§7.24）、`print(f64)`。**缺**：f64、泛型、宏/反射、接口、`rc`/`Drop`、闭包的**捕获**与作形参类型、`pub` 可见性与限定调用、ffi 的 f64/结构体/变参实参、嵌套聚合类型与字段（`vec[vec[T]]` 见 §7.18）、聚合作容器元素、map 扩容、match 穷尽性检查、常量折叠 / 强度削减 / CSE、前端并行。实测数字见 `06-status.md` §3.25 |
| 对拍脚本耗时 | ✅ | `irdiff` 并行后 60 s（原 5 min 41 s）；`emitdiff` 10 s 内 |
| `version` 口径 | ✅ | `tools/stage0/qlm_cli.py` 的 `VERSION` 与最新 `docs/versions/vX.Y/` 一致（v1.24 起 1.24.0，由 `check_docs.py` 校验） |
| **端到端套件没全进主回归** | ✅ **v3.11 + v3.13 已做** | `tests/run_win_tests.py` 曾只跑 302 项，**不含** `http_router_test.py`（要编译 `examples/http_router.qma` 并占 8092 端口）、`gzip_http_test.py`（要手工先起 18080 服务）。后果是 `http_router_test.py` 的 R10 用例从 v2.95 起红了 4 个版本没人发现（数据自相矛盾，见 `06-status.md` §3.64）。**v3.11 收口**：`[3k]` 五个 TCP 用例（短超时 120/180 s，避免挂住拖死 CI）+ `[11]` HTTP 端到端（脚本自己编译/起停/等就绪；8092 被占或非 Windows 记 SKIP）。同时发现该脚本的断言数是**手写常量 26**、实际 25，已改成自增计数。**v3.13 收口剩余四项**：`gzip_http_test.py` 重写为自包含（编译/起停/就绪/端口探测，被占退出码 2 记 SKIP）、`debugger_test.py`、`doc_test.py`、`bootstrap_test.py --strict`（自举五级链）全部进主回归。**判据**：`06-status.md` 的"命令"列写了 `python tests/X.py` 的，要么在 CI、要么在主回归；两者都不在的必须显式标"手工诊断脚本" |

## 4. 平台

| 平台 | 状态 | 前置 |
|---|---|---|
| Windows PE32+ | ✅ 主平台 | — |
| **qlmc → ELF64** | ✅ **v3.94** | qlmc 以前**只能产 PE**，所以 CI 的 ubuntu job 里 `quelmara` 列一直是空的（只能跑 `quelmara0` = stage-0）。v3.94 加了自研 ELF64 后端（`build_elf` + 6 个 syscall 版运行库例程），`qlmc build x.qma --target elf` 产出可直接 `execve` 的静态可执行文件。**边界**：~~`spawn`/`join` 仍走 `CreateThread`~~ ✅ **v4.252** 起 `spawn`/`join` 与 `thread_start` 在 ELF 上走原生 `clone(CLONE_THREAD)` + futex 蹦床（`RT_SPAWN_ELF`），不再撞 v4.236 的 IAT 门禁；~~网络仍是 Windows API~~ ✅ **v4.322 UDP / v4.323 TCP**：`udp_*`（IPv4）与 `tcp_listen/listen6/connect/accept/send/send_n/send_n_to/recv/recv_to/peer_raw/close` 全部走 x86-64 Linux 裸 syscall（`CALLIAT=0` 是门禁断言）。**仍然的边界**：ELF 的 `tcp_connect` 只收 IPv4 点分字面量（域名显式 exit(2)），`udp_*6`/v6 连接仍是编译期明确拒绝；`@ffi`/文件的部分能力仍走 Windows API —— I/O 类待补 |
| Linux ELF64 | ✅ 构建级（CI 执行） | ~~**`tcp_*` 内建没有 Linux 实现**~~ ✅ **v2.92**：`tcp_listen/accept/send/recv/close` 本来就有 raw syscall 路径，缺的只有 `tcp_connect`（派发里一句无条件的 windows 检查 + 运行库里一个提前 `return` 跳过了后续生成器）。现在 Linux 上 `listen/accept/send/recv/connect` 全链路可用，`tests/run_native_tests.sh [24]` 有真 socket 自环。**边界**：只支持 IPv4 点分字面量，域名显式 fail-fast（Linux resolver 要 dlopen nsswitch 插件，与"无 libc"定位冲突）；`tcp_listen6` 仍 Windows-only。**v3.15 曾把 `std/sync` 钉死在 PE**（`WaitOnAddress` 的 `@ffi` 直接写进模块），**v3.16 已恢复**：park 搬到 `std/park`（只编 PE），`std/sync` 回到零 `@ffi` + 注入式，native/arm64 重新可编、CI 的 `[7]` 段（`t122_syncport` 跑 A64 模拟器）恢复绿。**v3.18 补上 `syscall(n,...)` 用户内建**（`02-language.md` 内建表），Linux 侧终于能自己发系统调用；真做 futex 只剩"编号架构相关 + 无条件编译"这一条障碍（§5） |
| Linux io_uring | ✅ | 5.1+ 内核 |
| AArch64 | 🟡 模拟器执行级 | 需补 chan/map/spawn/SHA（**atomic/acquire-release 已接**，v1.98）；~~vtable~~ ✅ v1.97（`tests/a64_iface_test.py` 执行级 7 用例） |
| macOS Mach-O + kqueue | ❌ | 新后端 + 新事件层。**连带后果（v2.58 实测）**：`--target native` 在 Darwin 上产的仍是 **ELF64**，执行直接 `OSError: [Errno 8] Exec format error` —— 所以 CI 的基准矩阵在 macOS 上**只有 C/Go/Python**，quelmara 没有数字。要补这一列，得先有 Mach-O 后端 |
| wasm32/64 | ❌ | 新后端 + 线性内存模型 |
| Android | ❌ | 依赖 AArch64 + NDK 链路 |

### 4.16 🟡 **分叉已收口**：qlmc `int` 与 `str` 混用比较（AGFX 踩出的第 1 条；其余 6 条复测不成立）

AGFX（`std/gfx` 三端图形）在 `--target elf` 上报告了一批"静默错值"。**v5.55 复核结果：
七条里只有第 1 条真实存在且已修；第 2–6 条在 `f6b14c3` 上复现不出来。**

#### 已修（v5.55，`wt-p0` 分支）

`fn main(){ let a = 65; let b = "A"; print(a == b) }` —— 修前 **qlmc（elf 与 win）和
stage-0 都编过、运行期 SIGSEGV（rc=139）**：`_emit_bin` 只判"有一边是 str"就按 str 发
`RT_EQ`，而 str 例程按句柄解引用（读 `[p-8]`），int 65 → 读 `0x39`。

**这是两个编译器共享的语义洞**，所以差分门禁抓不到（两侧一起错）。已改成**两侧同文的编译期诊断**：

```
stage0 rc=1  line 6: 类型不匹配：int 与 str 不能比较（用 <int>.to_str() 或 <str>.to_int() 显式转换）
qlmc   rc=2  line 6: 类型不匹配：int 与 str 不能比较（用 <int>.to_str() 或 <str>.to_int() 显式转换）
```

夹具：`tests/bad/int_str_cmp.qma`（`NEGATIVE_BOTH_SIDES`，逐字相同）、
`tests/bad/int_str_cat.qma`（`NEGATIVE_BOTH_REJECT`，只锁两侧都拒绝 —— stage-0 的历史文案不同）。

#### 复测不成立（v5.55，最小用例逐条实测，elf + win 双目标）

| # | AGFX 原登记 | 复测结论 |
|---|---|---|
| 2 | 连续多条 `mem_store8`，第 4 条起丢写 | ❌ 连写 5 条读回全对；200 字节循环 store8/load8 `bad=0` |
| 3 | store 立即数 0 不落盘 | ❌ `0xAA` 后写 `0`，读回 `170`→`0` 正确 |
| 4 | 运行期算出 0 的字节不落盘 | ❌ X11 window-id 等价形状全对（`0x100000`→`0xffffffff00100000`） |
| 5 | 连续两条 `mem_load8` 读同一字节 | ❌ `65 66 131` 正确 |
| 6 | 15 形参 + 早退错值 | ❌ `111 105 104` 全对（首轮把期望值 `1+2+…+14=105` 算错了） |

> **为什么必须记这一笔**：按七类排期会照着五个**不存在的**缺陷投入人力 —— 本次就差点如此。
> 登记"未修缺陷"时，最小复现必须是**独立可跑**的，不能只有"在 AGFX 里观察到的现象"。

#### ✅ 已解释（v5.56，`gfx2` 分支）：那些"静默错值"是 X11 协议错，不是编译器缺陷

v5.55 留下的"X11 `CreateWindow` 回 `BadMatch` / window-id 低字节丢写"观察，在 v5.56
用**纯 Python X11 客户端**（无第三方库，逐字节对照 `struct.pack`）+ `strace -xx`
抓 qlmc 产物实际发出的字节后，**全部定位到协议层**，没有再发现 qlmc 的写路径问题：

1. **资源 id 不在 server 分配的空间里**：`_bk_open` 从 `0x00100000` 起固定取 id，
   而 Xvfb 的 `resource-id-base=0x200000`（mask=`0x1fffff`）→ server 回
   `IDChoice(14)`，`bad_value=0x100001`。**不是**"低字节丢写"。
2. **CreateWindow 请求体里多塞了窗口标题**：X11 核心协议的 CreateWindow **没有
   window-name 字段**（标题走 `ChangeProperty(WM_NAME)`）。多出的 4 字节让
   `length` 与实际请求对不上：声明 10 字 → `BadLength(16)`；声明 9 字 → 请求本身
   合法，但 title 的 4 字节留在流里被当成下一条请求的 opcode，后续 `read` 错位
   （实测永久阻塞）。
3. **`SelectInput` 用了 opcode 43**：43 是 `GetInputFocus`，核心协议根本没有
   SelectInput 这个名字；Xlib 的 `XSelectInput` 实际发
   `ChangeWindowAttributes(opcode 2)` + `value-mask=CWEventMask(0x800)` →
   旧实现回 `BadLength(16)`。
4. **GetImage Reply 的字节数读错字段**：Reply 头 32 字节定长
   （`[1][depth][seq][length][visual][20 pad]`），**没有** size 字段；旧实现读
   `p+20` 恒 0，读回必然报协议错。
5. **PutImage 的 8→4 字节重打包缺失**：`std/gfx` 画布是 8 字节/像素，X11 ZPixmap
   24bpp 要 4 字节/像素连续流；直接 `mem_copy` 实测把 4×4 方块从 (4,4) 搬到
   (8,8) 且只剩偶数列。

修后实测（Xvfb 320x200x24）：`gfx_hello` rc=0，`client=64x48`，`present=0`，
`cpu_cs == dc_cs == 3375135557`，`pix=16711935`；负向 `DISPLAY=:199` 立即
`rc=1` + `gfx: x11 connect failed`。原始输出见 `gfx/REPORT.md`，修复提交
`5e310b0`。

> 结论：把"库层观察"直接登记成"编译器缺陷"会误导排期 —— 本次的教训是
> **先抓产物实际发出的字节**，再怀疑编译器。

### 4.17 ✅ 已修（v5.57，task-27）：qlmc f64 局部跨循环被分到同一 XMM —— 阈值被循环体临时值覆盖，循环不终止

**发现**：std/f64 收口时（`docs/reports/STD-F64-ELF-REPORT.md` §5）从"阈值内联 vs 先算进
局部变量"的对照里挖出，**与 std/f64 改动无关、不是本次引入**。

**修复（v5.57，`docs/reports/XMM-ALLOC-REPORT.md`）**：根因在 `_rebuild_temp_ends` —— 它只把
f64 临时值的活区间算到"线性最后一次读"，没考虑循环回边会再次回到读点，于是
`_alloc` 把同一个 XMM0 复用给循环体临时值。修法：收集全部回边 `(h,e)`，f64
临时值若定义在 `h` 前且最后读在 `[h,e]` 内则 `en=e`（嵌套循环内层→外层不动点）；
只动 f64 的 XMM 临时池。判据：b1 复现 ELF/PE 由 `-1` 变回 `934`（=stage-0），
嵌套变体 `312`，IR 不再同址；262 夹具 × ELF/PE **520/520 产物逐字节相同**；
冷编不动点。**残余**：f64 临时值落 XMM6-15 时无保存槽（调用方 XMM6+ 被踩），
已在该报告 §6 单列，未修。

**最小复现**（`b1.qma`：算好的 f64 局部跨循环）：

```quelmara
fn count_div(x: f64) -> int {
    let mut v = x
    let mut e = 0
    let big = 4294967296.0 * 2147483648.0
    while v >= big {
        v = v / 2.0
        e = e + 1
        if e > 1100 { return -1 }
    }
    return e
}
fn main() { print(count_div(1.0e300)) }
```

| 编译路径 | `b1`（局部跨循环） | `b2`（同值内联在条件里） |
|---|---|---|
| stage-0 native | 934 | 934 |
| qlmc `--target elf` | **-1**（循环 1101 轮都没退出；去掉 `e > 1100` 守卫就是死循环） | 934 |
| qlmc `--target win` | **-1** | 934 |

**根因（IR 级）**：`big`（vreg 6，算一次、跨循环活跃）与循环体里的
`v / 2.0` 临时值（vreg 10）被分到**同一个物理位置**（`--irdump` 里两者
同标 `r63`，即 XMM0 档）。于是第 2 轮起比较用的是 `v_prev/2`，阈值永远
追着 `v` 跑 → `0 >= 0` 恒真。

**入口与影响面**：

* 分配器在 `bootstrap/qlmc/qlmc.qma` 的 `_alloc`（`qlmc.qma:17882`）；
  位置编码 `vloc >= XLOC` → XMM（`const XLOC = 64`，`qlmc.qma:8329`，
  编码注释 `:8324`），f64 临时池 XMM0-XMM3（`_alloc` 内 `:17967` 一带）；
* **PE / ELF 两个 x86-64 后端同病**，stage-0 正常；截至本快照
  （master `93e6f92`）A64 尚未实现 f64（块 7），本缺陷在 A64 落地后
  必须一起验；
* 任何用户代码把"先算好的 f64 表达式"存进局部变量、再在循环条件或
  循环体里跨迭代使用，都可能踩到（阈值、步长、边界值）。`std/f64.qma`
  已按报告的处置把阈值**内联进 `while` 条件**并用注释钉住；这是绕开，
  不是修复。

**修复方向（不在本文实施）**：`_alloc` 的 f64 活区间必须让"跨回边活跃
的变量"与"循环体内临时值"不共享 XMM；修完判据 = `b1` 与 `b2` 都等于
stage-0 的 934（PE / ELF 各一次），并把两条形态加进回归夹具与 x86 A/B。
同族旧账：§7.64（vreg 编号位移触发的 f64 潜伏错值）、§7.33（f64 形参
分配）。

### 4.1 C99 交叉验证后端（`--target c`）

**不是产品链路**，只用来做自举对拍与"同一份源码在 gcc 上应该是什么结果"的参照。
它的能力边界据此划：

| 缺什么 | 影响 | 为什么不做 |
|---|---|---|
| `tcp_*` 内建 | `import std.net` 编不过 | 网络在 C 链路上没有意义（真需求走自研后端或 `qlm_uring`）；补齐等于在 C 后端重写一遍运行时 |
| `mem_alloc`/`mem_store64`/`static_word` 等内存原语 | `std/net/reactor` 等底层模块编不过 | 同上：C 后端是"验证语义"用的，不承载 syscall 级代码。**v4.123：补了声明期明确诊断**（此前要让 gcc 报 "variable or field declared void" 才看得出原因） |
| `interface`/`impl`、闭包字面量、插值字符串 `f"..."` | 声明期 fail-fast（有明确诊断） | ABI 与自研后端不同；复制一套只会带来两份要同步维护的语义 |
| `Drop` 析构 | `impl T : Drop` fail-fast | C99 无析构语义，静默不跑就是语义分叉 |

**已修的命名空间缺口（v2.91）**：用户函数现在统一加 `u_` 前缀。此前
`std/net` 的 `send` 与 `<unistd.h>` 的同名声明正面冲突，整个文件编不过。
同一版还修了"全局 DCE 漏扫结构体字面量字段"（`walk()` 不认 `dict`）——
那是**两个后端共用**的缺陷，会把回调函数当死代码删掉。

回归：`tests/run_tests.sh`（15 条）。网络那一段按能力探测，C 后端没有
`tcp_listen` 时记 SKIP 而不是红。

### 4.2 ✅ 已修（v3.23）：`static_word(i)` 的边界检查与槽位登记

原先 `static_gid()` 只分配 32 个字，**实现不做任何检查**：

```python
off = fn.new_v()
fn.emit("bin", "shl", off, iv, ("imm", 3))     # i << 3
d = fn.new_v()
fn.emit("bin", "add", d, ("ga", self.static_gid()), off)   # 基址 + i*8
```

`static_word(120)` 会算出"基址 + 960"，**写到静态区之外**，静默踩内存。
v3.22 写 `t174_peer_ip` 时就这么踩过（借用了 `static_word(120..123)`），
当时只把夹具改成 `mem_alloc`，机制没动。

**为什么当时没顺手修**：加索引上限检查只是一行，但**槽位分配本身没有登记表**
（谁占了几号全靠各模块注释），加检查只能防"超 32"，防不了"两个模块抢同一个号"
—— 后者才是更常见的踩法。真要收口得同时做 ① 上限检查 ② 一张登记表 + 门禁。

**v3.23 两件都做了**：

1. 字面量下标**编译期**越界检查（`static_word(64)` 直接 `SyntaxError`）。
2. `tools/dev/check_static_words.py`：解析 `std/**/*.qma` 里所有
   `static_word(...)`（跨过**注释 / `const` / 辅助函数**三层间接），按槽位
   归组后判越界 / 抢槽 / 登记表双向一致。已挂进 `run_win_tests.py`。

**顺带发现槽位总量不够**：真实需求 33 个 vs 32 个槽位，于是四处抢槽，
其中 `std/log` ↔ `std/timer` 抢 13/14 会让进程**静默崩溃**。
现在 `STATIC_SLOTS` 扩到 64，`std/log` 整体搬到 32–39。

**仍未收口的一处**：`.qla` 档案混链时 `_check_compatible` **不比较全局块大小**。
旧档案的 `static` 仍是 32 字，新代码按 64 字写就会踩到下一个全局块。
**这条在 v3.24 修掉了**：`_check_compatible` 现在强制所有档案里同名单例
（`static` / `argc` / `argv` …）的块字节数相等，不等就 `LinkError`。

v3.24 实测确认了两件事：① 编译器指纹（`tools/stage0/*.py` 全内容哈希）
本来就能拦住"跨编译器版本"的混链，所以升级编译器这条路是安全的；
② 但**指纹相同、尺寸不同**时原先没有任何检查 —— 那才是真会踩内存的组合。
现在两条都拦。用例：`tests/qla_test.py::test_singleton_size_mismatch`。

**`static_word(0)` 的共享：核实后不是隐患（v3.25）**

v3.23 的登记表把 `static_word(0)` 记成 http / ws / sse **共享**，当时在
这里留了一句"三者同时在跑会互相覆盖，要真正支持并发多协议得改成连接表"。
v3.25 去核实，那句话**不成立**，分三步：

1. 三个框架都调 `conn_state_new(max_conns, 80)` —— **布局完全相同**，
   不存在"按 A 的布局读 B 的块"这种结构性错误。
2. `net_serve` 是**阻塞式单实例**：acceptor 主线程进 `while true` 永不返回
   （`std/net/reactor.qma`），进程内根本起不了第二个服务。
3. 于是 slot 0 的语义就是"最后写入者获胜"，与 `net_serve` 的单实例语义
   **一致** —— 不是额外引入的风险。

真要做多端口/多协议并发，卡点不在 slot 0，而在 `net_serve` 本身是单实例的
（`R_STATE_W` 也只有一个槽）。那是一项独立的大改动，不属于"槽位分配"范畴。

夹具 `tests/t176_slot0_share.qma` 钉住这个语义。

### 4.2b ✅ 已加门禁（v4.236）：ELF 目标上的 IAT 调用

"Linux 上能编、跑起来 SIGSEGV"这一类内建，v4.232–v4.235 一共修了 9 个
（`syscall` / `write_text` / `fs_mkdir` / `fs_remove` / `file_exists` /
`read_text` / `thread_yield` / `sleep_ms` / `args`）。病根完全一样：
lowering 无条件发 `OP_CALLIAT <Win32 IAT 槽>`，而 ELF 没有 IAT 表 ——
`_target_of(FK_IAT)` 返回 0，`call [rip+0]` 跳到文件头。

v4.236 在发射期加了判据：**ELF 目标上出现 CALLIAT 直接编译期失败**，
并点名槽位与符号名。这不会误报 —— IAT 是 PE 的机制，ELF 用裸 `syscall`
或 `FK_RT`，"ELF 上出现 CALLIAT"是结构性的不可能。

**这条门禁不覆盖的另一类**：内建在 ELF 上发的是**合法的** `OP_CALLRT`，
但那个运行库例程的 ELF 版语义与 PE 版不同（v4.224 的 `now_ns` 就是：
PE 用 QPC 两段式，ELF 用 rdtsc + 校准）。那种差异发射期看不出来，
只能靠差分测试。**所以新增内建时"必须同时加 ELF 夹具"是一条纪律，
不是可选项。**

### 4.4 ✅ 已修（v4.239）：插值字符串 `f"..."` 在 qlmc 上整个缺失

`02-language.md` 从 v1.61 起就写着插值字符串，`07-gaps.md` 把它标成 ✅
并给了性能结论 —— 而 **qlmc 从来没实现过**。v4.238 发现时只加了诊断，
v4.239 做完了。

**qlmc 的实现路线与 stage-0 不同**（语义相同，性能不同）：

| | stage-0 | qlmc |
|---|---|---|
| 拆段位置 | parser（`_parse_interp`） | **lexer**（拆成 `T_FSTR_START` / `T_STR` / expr / `T_FSTR_END`） |
| AST | 专用 `("interp", parts)` 节点 | **无新节点**，展开成 `E_BIN(P_PLUS)` + 渲染调用 |
| 分配 | 整数段直接写结果缓冲，**整条一次分配** | 每条 `+` 一次 `RT_CAT`，n 段 n-1 次 |

选"lexer 拆 + 无新节点"是因为新增 AST 节点要改十几处 `if nd.op == E_*`
（`_type` / `_lower_expr` / 各优化 pass / DCE / 内联判定 / C 后端），
漏一处就是静默错编。代价是分配次数，留给第二阶段优化。

**踩过的三个坑**（详见 `versions/v4.239/CHANGELOG.md`）：
① `f"` 的判据必须在标识符分支**之前**；
② `"true"`/`"false"` 的串表下标必须在 `parse()` 的最开头占掉
（放晚了 `SID_TRUE=0` 会指向别的字面量，症状像表达式解析错位）；
③ **不能**给通用 `.to_str()` 加 bool 分支 —— 会撞上 `map.del()` 返回值
类型标注错误那个既有 bug。

### 4.5 ✅ 已修（v4.241）：`map.has()` 在 ELF 上恒返回 `true`

表面症状是 `map.has()` 恒 `true`（PE 正确），实际根因要严重得多：

**ELF 的 `__print_bool` 读 `RAX`，而 `OP_PRINT` 的 bool 分支把值放进 `RCX`。**
PE 版的 `_gen_print_bool` 读的正是 `RCX` —— 两边运行库从一开始就不一致。

绝大多数情况下 `RAX` 里恰好是 0，所以 `print(x > 1)` 看起来完全正常；
只有 bool 值之前刚做过"让 RAX 非零"的操作才暴露。`map.has()` 正是这样的
路径（`[slot]` 地址留在 RAX 里）。

**排查过程中排除了六个数据侧/发射侧假设**（缓存 / 未清零 / 槽内键非零 /
常量折叠 / 控制流结构 / `OP_ZERON`），全部无效 —— 因为方向错了。
真正的分界点是去读 PE 版对应实现的第一行。

**教训**：「能读回来的数据是对的」和「打印出来的结果是对的」是两回事。
数据侧验证再扎实，也证明不了输出通道没问题。

`__print_int` 读 `RAX`、`__print_str` 读 `RCX`、`__print_bool` 读 `RCX` ——
三个打印例程的输入寄存器**各不相同**，这种形状本身就是 bug 的温床。
夹具 `s55_boolprint`（13 组）钉住"先弄脏 RAX、再打印已知 bool"的各条路径。

### 4.6 ✅ 已修（v4.242）：`print(f64)` 在 ELF 上 SIGSEGV

```quelmara
print(0.1)     // 修前 ELF: SIGSEGV   PE: 0.1   stage-0 ELF: 0.1
print(1.5)     // 两侧一直正常
```

**根因**：`_f64_bits`（编译期十进制 → IEEE 位模式）在 `m % 5 != 0` 时主动
返回 -1（"除不尽 → 退回 strtod"）。于是十进制无法精确表示的字面量落到
运行库例程 `RT_FPARSE`，而它是 `call [rip+I_STRTOD]`（msvcrt 的 strtod）：

- PE 有 IAT 表，能跑；
- **ELF 没有 IAT 表**，回填成 0 → `call [rip+0]` → 跳到文件头。
  崩溃 `ip = 0x4013ac` 处的字节正好是字符串 `"strtod"`。

**分界不是数值大小，而是"能不能编译期折叠"** —— `1.5` 精确可表示所以
一直正常，`0.1` 不能所以一直崩。

**修法**：在 `_f64_bits` 里做编译期正确舍入（精确整除优先 → 求
`ex = floor(log2(m/den))` → `round(m*2^(52-ex)/den)` 按 round-half-to-even）。

三个坑：① 归一化不能用整数除法（截断丢精度，`9.99`→`9.92`）；
② 不能把 m 左移到 2^62（下游假定 m ≤ 2^53，连 `1.5` 都会崩）；
③ `m * 2^(52-ex)` 会溢 64 位（`0.9999` 是 67 位），必须用逐位长除法。

**仍欠 → 本分支（ELF-strtod）已修**：v4.242 让常见字面量不再需要 `RT_FPARSE`，
v4.243 把剩下的情况改成**编译期拒绝**；本分支给 x86-64 ELF 补上了手写的运行时
`__fparse`，`RT_FPARSE` 在 ELF 上真正可用（详见 §4.6b）。

**门禁覆盖不到的地方（重要）**：v4.236 的发射期门禁只判 IR 层的
`OP_CALLIAT`，**抓不到手写机器码里直接发的 IAT 调用**（`_gen_fparse` 就是）。
将来若要补，应该在 `_addfix(..., FK_IAT)` 处判 `ctx.target == 1` ——
那才是所有 IAT 引用的唯一入口。

### 4.6b ✅ 已修（v5.57 / ELF-strtod 分支，x86-64）：ELF 补上运行时十进制 f64 解析（`__fparse`，入口 `bootstrap/qlmc/fparse_elf.S`）

**状态**：`tests/selfhost/s22_f64print.qma` 在 `--target elf` 下与
stage-0 native / qlmc PE 的 **stdout + rc 逐字节一致**；
`tests/elf_diff.py` 的 `KNOWN_RED` 清零（表为空，棘轮不许再塞）。
**AArch64 仍按旧口径在 lowering 期拒绝**（A64 运行库没有 f64 例程，
`_a64_rt_supported` 不含 `RT_FPARSE`）。

**修法**：x86-64 ELF 运行库新增手写的 `__fparse`：汇编源码
`bootstrap/qlmc/fparse_elf.S` →
`as`/`objcopy` 抽字节 → 以 8 字节一组嵌进 qlmc（`_fparse_elf_blob0..3`），
由 `_gen_fparse_elf` 追加发射。语义与数值路径：

* **语法对齐 `strtod`**（PE 侧就是这个行为）：可选符号、整数位、小数位、
  `e|E` 指数；**解析最长合法前缀**（尾部非法字符不影响已解析部分），
  一个数字都没有时给 0.0（**符号位保留**，即 `-` 后无数字给 -0.0；glibc
  `strtod` 给 +0.0 —— 语言字面量不可能只有符号，不可达）。`strtod` 的
  `nan`/`inf`/十六进制浮点**不实现** —— 词法层不会把它们变成 `T_FNUM`，
  同样不可达；
* **数值路径**：前 19 位有效数字进 u64 尾数（丢掉的整数位折进十进制
  指数），再在 **x87 80 位扩展精度**里乘/除 `10^k` —— `|k| ≤ 22` 用
  **精确 double** 常量表，更大指数按 `1e22`（也精确）分块；溢出 → ±inf，
  下溢/次正规交给 `fstp m64`（IEEE 默认舍入）；
* **不调外部函数**：自包含机器码，不碰 SSE / 变量寄存器池；进门
  push rsi/rdi/rbx，出门前 x87 栈为空；
* **发射位置**：追加在**用户函数之后**（与 `RT_NOWN` 同一手法），且只在
  程序真的引用 `RT_FPARSE` 时才发 —— 不用运行期 f64 解析的 ELF 产物
  **逐字节不变**（`product_ab` 红线）。

**精度边界（明确做不到的）**：

* x87 扩展精度只有 64 位有效位，存 double 时是**二次舍入**：与 glibc
  `strtod` 逐位对拍 100 万+ 随机用例的差异率约 0.03%，**恒 ≤ 1 ulp**；
  同一输入的 stage-0/PE 输出在 6 位小数/7 位有效数字的打印口径下不受影响
  （s22 的两条运行期字面量 `123456789.123456789`、`1e300` 位模式完全相同）；
* 超过 19 位有效数字按**截断**处理（多余位不参与舍入，相对误差 ≤ 1e-19）；
* 极端指数：`|exp10| > 400` 直接给 ±inf/±0（与 IEEE 溢出/下溢一致）；
  次正规区间的二次舍入可能差 1 ulp（实测 `4.9406564584124654e-324`、
  `2.2250738585072014e-308` 与 strtod 一致）；
* **非法字面量形态**（`1_000.5` / `1.2.3` / `1e+5x`）走 strtod 的最长前缀
  语义，与 **qlmc PE 一致**（`1_000.5` → 1.0）；stage-0 的词法在这些形态上
  本来就不同（`1_000.5` → 1000.5），属既有的跨编译器词法分叉，不在本条内。

验证记录（机器码随机对拍、三格 stdout 对比、elf_diff / check_bad /
product_ab / 冷编不动点 / 注释扰动）见 `docs/reports/ELF-STRTOD-REPORT.md`；
运行期解析本体见 `docs/versions/v5.57/CHANGELOG.md` §五。

**std/f64 的字面量残差（M30）已另收口（v5.57）**：`std/f64.qma` 的
`_decompose` 阈值原写成 19 位字面量 `9223372036854775808.0`，ELF 上折不出
IEEE 位模式，于是每个 `import std.f64` 的程序都多背一次运行期 `strtod`。
现改成 `4294967296.0 * 2147483648.0`（2^32 × 2^31，两个因子都 ≤15 位有效
数字、乘积 IEEE 精确），**编译期折叠、IR 里 `RT_FPARSE` 调用点为 0**；
`--target elf` / `--target win` 的 stdout 与 rc 逐字节相同，公开 API 与
stage-0 native 对拍一致。判据 `tests/f64_elf_test.py`（整个程序逐函数扫
`RT_FPARSE`），细节见 `docs/reports/STD-F64-ELF-REPORT.md`。

**AArch64 仍受块 7 限制**：`std/f64` 本身不再触发 19 位字面量诊断，但
f64 opcode / 运行库未落地，`--target arm64` 编译停在 `尚未实现 opcode 68`
（夹具里记 SKIP，不是通过）。块 7 的施工图见 `docs/reports/A64-F64-DESIGN.md`。

---

### 4.6b 历史（v4.243 → v4.258）：编译期折叠与"算不出就拒绝"

> 下面是本次修复之前的状态记录，保留作来龙去脉；当前状态以上一节为准。

v4.242 之后仍有三种字面量会落到 `RT_FPARSE`（`call [rip+I_STRTOD]`），
在 ELF 上 SIGSEGV。v4.243 把它们改成**编译期报错**：

```
qlmc: 这个 f64 字面量编译期算不出 IEEE 位模式，而 ELF 后端没有运行时 strtod
  剩余三类：① 有效数字超过约 16 位（|m| > 2^53，如 123456789.123456789）
            ② 正指数使 5^r 溢出 64 位（如 1e300；负指数现在任意位数都支持）
            ③ 十进制指数超过 400
  绕过：用 std/f64 的 f64_parse("...")，或改写成可折叠的字面量
  见 docs/07-gaps.md §4.6b
```

> **v4.258 更新了这段措辞**（原文写的是"需要 19 位以上小数"，
> 在 v4.257 的槽位回归修复之前已经是过期的 —— 见 §7.61 第 ⑦ 条与
> `v4.258/CHANGELOG.md`）。

### v4.258：负指数那一整档已经**真的收掉了**

v4.243 只做到"算不出就拒绝"。v4.258 把 `k ≥ 19` 的负指数路径换成了
**base-2^32 大数逐位长除 + round-half-to-even**（含次正规/下溢，
`k ≥ 340` 直接短路 0）：

| 形态 | v4.257 之前 | v4.258 起 |
|---|---|---|
| `1e-19` / `1e-21` / `-1.0e-19` | **静默错值**（`1e-19` → `1.996094`） | 与 stage-0 逐字节一致 |
| `1e-100` / `1e-300` / 64 个 0 的 `0.…1` | **编译期无限循环**（`timeout` 都杀不掉） | 138 / 51 / 51 ms 返回，位模式正确 |
| `1e-320`（次正规） | 回退 strtod（ELF 拒绝） | 两侧都对 |
| k = 19..61 全档 | **33/61 DIV** | **0/61 DIV** |

**仍然回退（PE = strtod 值正确 / ELF = 上面那条诊断）**：
有效数字 > 约 16 位、正指数大幂（`1e300`/`1.5e30`）、十进制指数 > 400、
非法字面量尾部。所以 **`s22_f64print` 的 ELF 残余会减少但不清零**
（它含 `1e300` 与 18 位尾数两条）。

**为什么拒绝好过崩溃**：崩溃时用户只看到 SIGSEGV、不知道是哪个字面量；
编译期报错能直接指出原因和绕过办法。

**顺带修好 `1e20` 被误拒**：`k < 0` 分支原来是 `m *= 10` 循环，`1e20` 时
`m` 涨到 `10^20` 超 `2^53` 被拒 —— 而 `1e20` 是精确可表示的。
改成把 `10^r = 5^r * 2^r` 拆开：只把 `5^r` 乘进 `m`、把 `2^r` 折进 `be`。
`1e20` → `m = 5^20`（< 2^53）、`be = +20` ✓。

**门禁仍然抓不到这一类**（手写机器码里的 `_addfix(..., FK_IAT)`）。
v4.243 是在 **lowering 层**加的检查，不是发射层 —— 因为那时才知道
"这个字面量编译期算不出来"。将来若要做通用门禁，应该在
`_addfix(..., FK_IAT)` 处判 `ctx.target == 1`。

### 4.7 ✅ 已修（v4.244）：`parfor` 的归约语法两侧不一致

```quelmara
parfor i in 0..10 { total += i }          // stage-0 ✅ 45 / qlmc ❌（v4.244 前）
parfor i in 0..10 reduce total { ... }    // stage-0 ❌ 语法错 / qlmc ✅
```

**双向分叉**：两种语法各认一边。文档（`02-language.md` 第 755 / 1191 行）
和 stage-0 一致，写的是「归约算子目前只认 `+=`」；qlmc 的 `reduce` 子句是
v4.92 引入的、文档里从来没写过的语法。

v4.244 让 qlmc 也接受隐式 `+=`，`reduce` 子句保留为兼容写法。

**实现要点**：`+=` 在解析期就被展开成 `S_ASSIGN(x, E_BIN(P_PLUS, E_VAR(x), rhs))`，
原始记号已丢，但那个**形状是唯一的**，据此反推。再排除循环变量与
循环体自己 `let` 的变量，剩下的就是归约变量 —— 与 stage-0 的
`assigned ∩ referenced - declared` 同构。

**顺带修好**：循环体内 `let d = ...; t += d` 里的 `d` 原来被误判成
"外部引用"而拒绝（stage-0 正常编译、输出 20）。这个 bug 之前没暴露是因为
隐式归约没支持时这种写法走不到 capture 检查。

#### 一处**故意不改**的分叉：stage-0 静默丢外部变量

```quelmara
let x = 100
let mut s = 0
parfor i in 0..5 { s += i + x }
```

| | 结果 |
|---|---|
| stage-0 | 编译通过，输出 **20**（应为 510，或至少 10） |
| qlmc | 明确拒绝（"不能引用外部变量 x"） |

**stage-0 的 20 是错的** —— 它把 `x` 静默丢了。qlmc 的明确拒绝是更正确的
行为，按「不拿某一侧当基准」的原则**不改 qlmc**。

真要支持外部不可变变量捕获，得改编译流水线（解析期无类型信息 +
worker 合成时下标比调用方小，见 `_parfor_check_captures` 的注释）。

**边界**：只支持一个归约变量（多变量时取最后一个，stage-0 那边也只处理一个）。
AArch64 上 `parfor` 仍未接（第三阶段）。

### 4.8 🟠 未实现：`chan[T]` / `select` 在 qlmc 上**完全缺失**

```quelmara
let ch = chan[int].open(4)
ch.send(1)
print(ch.recv())
```

| | 结果 |
|---|---|
| stage-0 | ✅ 正常（输出 1） |
| qlmc | ❌ `qlmc: line 3: 期望表达式` |

**qlmc 里 `chan` 只是一个关键字**（`K_CHAN = 30`，`_kw_id` 里一行），
parse 阶段没有任何分支处理它 —— `grep chan bootstrap/qlmc/qlmc.qma`
只有 5 处命中，全是关键字定义。

文档（`02-language.md` §6.2）把 `chan[T]` 的 `send`/`recv`/`close`
列在内建方法表里，`07-gaps.md` §1 也标着 ✅ —— 但**从来没标注"仅 stage-0"**。
这与 v4.238 的插值字符串是同一类：**文档说支持、qlmc 没实现**。

v4.245 已在 `02-language.md` 加上明确标注，避免用户误判。

**影响面**：`tests/t15_chan.qma` / `t25_chan_close.qma` / `t26_select.qma` /
`bench/chan_bench.qma` 等都用 chan，但它们走 stage-0 或 PE 路径，
**不影响自举链**（`bootstrap/parser/qlm_parse.qma` 里的 `chan` 只是字符串
格式化，不是真用法）。

**实现规模**（评估后暂不做，需独立规划）：

| 环节 | 要做什么 |
|---|---|
| lexer | `chan` 已是关键字，无需改 |
| parser | `chan[T].open(n)` 的类型参数 + `.open` 方法；`ch.send/recv/close` |
| 类型系统 | 新类型码 `TY_CHAN`（含元素类型编码），与 `TY_VEC`/`TY_MAP` 同构 |
| 运行库 | 有界环形缓冲 + 自旋锁 + `thread_yield`（stage-0 的 `__chan_*` 可参考） |
| `select` | 多臂就绪选择，声明序优先 |

这是**一个完整的语言特性**，规模接近插值字符串（v4.239）的好几倍 ——
后者只需 lexer 拆记号 + 复用已有的 `+`，而 chan 要新增类型码、运行库例程
和 `select` 语法。**不该顺手塞进"统一核心"的某个小版本里**。

**务实建议**：先让文档诚实（v4.245 已做），把实现排到第二阶段
（编译器架构稳定之后）或第三阶段（跨平台并发）。

### 4.9 ✅ 已修（v4.245）：闭包的块尾表达式返回值

```quelmara
let f = fn(x: int) -> int { x * 2 }
print(f(21))      // stage-0 ✅ 42 / qlmc ❌ 0（v4.245 前）
```

**不是崩溃，是静默错误值** —— 程序能跑、结果错，这类最危险。

`02-language.md` §6.5 写着「`-> T` 非 void 时**块尾表达式即返回值**」，
而 qlmc 的闭包合成只是把 `body` 挂上去，块尾的 `S_EXPR` 被当普通语句
丢掉，函数走完默认 `return 0`。反汇编出来就是 `xor r8d,r8d; mov r8,rax; ret`，
形参 `x` 存进 `%rbx` 之后完全没用上。

修法：闭包合成时若返回类型非 `void`，把语句链最后一条 `S_EXPR` 改写成
`S_RETURN`（`_tail_expr_to_return`）。显式 `return` 原样保留，两种写法等价。

**为什么不顺手改普通函数**：实测普通具名函数的 `fn f(x) -> int { x * 2 }`
在**两侧都返回 0**（一致）。文档那条规则写在「闭包」小节里，只约束闭包。
扩大到普通函数是语义变更，不是「统一核心」，得单独提案。

#### 仍未实现：闭包**捕获**外部变量

```quelmara
let base = 100
let g = fn(x: int) -> int { x + base }    // qlmc: 未定义变量 base
```

stage-0 输出 `101`。文档 §6.5 完整描述了捕获语义（按值快照、堆上环境、
可逃逸），qlmc 的 `E_CLOSURE` lowering 注释里也写着「本版没有捕获，
env 恒为 0」—— 这是**已知未实现**，不是新发现。

规模：要改环境分配、闭包调用的 `env` 传参（文档说 env 占第 1 个形参
寄存器，因此最多 5 个普通形参走寄存器）、以及捕获变量的类型推断。

### 4.10 ✅ 已修（v4.246）：`let x: f64 = <int 表达式>` 打出处模式

```quelmara
let a = 7
let b: f64 = a
print(b)          // stage-0: 7   qlmc(v4.246 前): 4619567317775286272
print(b / 2.0)    // 两侧都是 3.5 —— 算术完全正常
```

**只在 `print` 时暴露**，做算术永远发现不了。错误值正好是 `7.0` 的
IEEE-754 位模式（`0x401C000000000000`）。

**根因**：`_lower_into` 里 `_lower_into_raw` 会把 dst 的 `vty` **覆盖成
表达式自己的类型**，两条路径都中招：

| 形态 | 分支 | 结果 |
|---|---|---|
| `let b: f64 = a`（a 是 int） | 末尾默认 | `vty.set(dst, TY_INT)` |
| `let c: f64 = b + 1`（两个 int） | `E_BIN` | `_emit_bin` 只看操作数类型，返回 TY_INT |

声明的 f64 被覆盖成 int，值算对了（小整数的 f64 位模式解码回原值），
但 `print` 按整数打位模式。

**修法**：`_lower_into` 开头判 `dty == TY_F64` → 先求值，再按需 `OP_ITOF`。
放在这一层是因为它的语义就是"写进有声明类型的目标"，按声明类型做强制
转换是它的职责（与 v3.91 的窄类型截断同层）。不能改 `_emit_bin`，那会破坏
"两个 int 相加结果就是 int"（`let x = a + 1` 无标注时仍须是 int）。

**未改的同类**：`let n: int = 3.7` 在两侧都输出 `3.7`（stage-0 也不做
f64→int 隐式截断），两边一致，按「先对齐再讨论」不动。

### 4.11 🟠 未实现：`struct` 嵌套 `struct` 字段（stage-0 支持、qlmc 拒绝）

```quelmara
struct Inner { a: int, b: int }
struct Outer { p: Inner, c: int }
let o = Outer { p: Inner { a: 1, b: 2 }, c: 3 }
print(o.p.a)      // stage-0: 1   qlmc: 编译错误
```

| | 结果 |
|---|---|
| stage-0 | ✅ 输出 `1 / 2 / 3` |
| qlmc | ❌ `本版 struct 字段不支持聚合类型（struct/enum/数组/切片/闭包）` |

qlmc 的 `qlmc.qma:3878` 明确拒绝 `_ty_is_agg(fty) && fty != TY_F64` 的字段，
注释里写着「聚合字段（struct/enum/数组/切片/闭包）还没有递归布局」。

**`07-gaps.md` §1 原来写的是「字段可装 vec/map/chan/slice/struct」——
最后那个 `struct` 是错的**，v4.246 已修正为「qlmc 部分」。

**qlmc 实际支持的字段类型**（v4.246 实测，两侧逐行一致）：

| 字段类型 | qlmc | 说明 |
|---|---|---|
| `int` / `bool` / `str` | ✅ | 标量 1 槽 |
| `f64` | ✅ | 布局是 8 字节字，虽按聚合传值但可作字段（v2.38） |
| `vec[T]` / `map[K]V` | ✅ | 句柄 1 槽 |
| **`chan[T]`** | **❌** | **v5.31 实测：`_type()` 根本没有 `chan` 分支（`qlmc.qma:2170-2192`），比聚合闸门更早报"期望类型"** |
| **`[]T` 切片** | **❌** | **v5.31 实测：`TY_SLICE` 落在聚合，被闸门拦住**（原表写"✅ 视图 2 槽"是错的） |
| `struct` / `enum` / `[N]T` / 闭包 | ❌ | 需要递归布局 |

**实现规模**：要支持 struct 嵌套字段，需要改
① `_ty_size` 递归算大小；② 字段偏移的累加（现在是 `fi * 8` 定长）；
③ `E_STRUCTLIT` 的嵌套初始化（`_lower_into_agg` 里现在直接
`_fail("嵌套聚合字段本版不支持")`）；④ 字段访问链 `o.p.a` 的地址计算。
是一项完整的布局改造，不该塞进「统一核心」的小版本。

### 4.12 🟡 行为差异：`vec` 子切片 qlmc 支持、stage-0 拒绝

```quelmara
let v = vec[int].new(4)
let s = v[1..3]
```

| | 结果 |
|---|---|
| stage-0 | ❌ `子切片 a[lo..hi] 只支持 str、切片与定长数组` |
| qlmc | ✅ 编译并运行，`s` 是零拷贝视图（写 `s[0]` 会改到 `v`） |

`02-language.md` §6.3 只写了「`str` 切片是拷贝，**数组/切片**是零拷贝视图」——
**没有提 `vec`**。所以这是 qlmc 单方面放宽的语义，不是文档承诺过的。

**实际影响为零**：全代码库 `grep` 不到任何 `vec` 子切片用法
（`--include=*.qma` 空结果）。

按「先对齐再讨论」的原则**不改任何一侧**：
- 收紧 qlmc 可能破坏将来有人无意中依赖它的代码；
- 放开 stage-0 是新增语义，得先更新文档。

真要统一，正确顺序是：先改文档说明 `vec` 切片是否属于语言的一部分，
再让两个编译器跟上。已记在这里，留给后续决策。

### 4.13 ✅ 已修（v4.247）：`assert` 失败时 SIGSEGV（第 11 个隐式 PE 依赖）

```quelmara
assert(1 == 2, "should fail")
```

| | stdout | stderr | 退出码 |
|---|---|---|---|
| stage-0 | `1` `2` | `assert failed: should fail\n` | **1** |
| qlmc（修前） | `1` `2` | `should fail` | **139（SIGSEGV）** |

**根因**：`RT_DIE` 是**手写机器码**里无条件调 Win32
（`GetStdHandle` / `WriteFile` / `ExitProcess`），没有按 target 分叉。
ELF 没有 IAT 表，三个槽回填成 0 → `call [rip+0]` → SIGSEGV。

**症状极具误导性**：消息**能正常打出来**，紧接着才崩 —— 看起来像
"打完消息之后出的问题"，而不是"这个例程在 ELF 上不存在"。

**v4.236 的门禁抓不到**：那条判 IR 层的 `OP_CALLIAT`，这里是手写机器码
里的 `_addfix(..., I_GETSTD, FK_IAT)`。这是第 11 个同类。

**修法**：`RT_DIE` 加 ELF 分支（裸 `write` + `exit_group(1)`）；
lowering 里用 `RT_CAT` 拼上 `assert failed: ` 前缀（串表下标固定为
`SID_ASSERT_PRE = 2`，在 `parse` prologue 里占位）；PE/ELF **两侧**都补
消息后的换行；无消息时补 `(no message)`。

**为什么值得单独一版**：它是「统一核心」里最难发现的一类 ——
只在错误路径触发、症状指向错误位置、门禁覆盖不到。修完之后「ELF 上
不会有 IAT 调用」这条**在运行库例程里也成立**了（此前只在 IR 层被保证）。

### 4.14 ✅ 已修（v4.248）：`RT_EPRINT` 的 ELF 实现**写好了却从来没接上**

```quelmara
print(to_int("abc"))
```

| | stdout | stderr | 退出码 |
|---|---|---|---|
| stage-0 | `1` | `quelmara: str.to_int() invalid decimal input (fail-fast)\n` | **1** |
| qlmc（修前） | `1` | （空） | **139（SIGSEGV）** |

**两层 bug 叠在一起**：

1. `_gen_str_to_int` 的失败路径无条件 `_addfix(..., I_EXIT, FK_IAT)` ——
   ELF 无 IAT → `call [rip+0]` → SIGSEGV（与 v4.247 的 `RT_DIE` 同病根）。
2. **`_gen_eprint_str_elf`（v3.94 就写好的裸 `write` 版）定义了、
   但从来没被任何地方调用** —— 注册处无条件调 PE 版 `_gen_eprint_str`。
   于是 `RT_EPRINT` 在 ELF 上指向 PE 实现 → 同样 `call [rip+0]`。

**为什么比前面 11 个都隐蔽**：前面那些是「实现缺失」（一眼能看出
`if fc.target == 1` 那个 if 不在）；这一个是「**实现存在、忘了接线**」——
`_gen_eprint_str_elf` 的长度、结构、注释都完整，不查"谁调用了它"就发现不了。

**可复用的检查方法**：`grep "^fn _gen_.*_elf"` 列出所有 ELF 版例程定义，
再逐个查是否有调用点。v4.248 之后全部都有。

**这类"忘接线"值得进 CI**，但需要一个能判断"函数定义与调用点"的静态分析
—— `grep` 不可靠（注释里也会出现名字）。留给后续做门禁时参考。

### 4.15 ✅ 已修（v4.249）：`option[T]` / `result[T,E]` 在 qlmc 上完全缺失

```quelmara
let a = option[int].some(42)
match a { Option.Some(x) => { print(x) }  Option.None => { print(0) } }
```

| | 结果 |
|---|---|
| stage-0 | ✅ `42` / `0` |
| qlmc（修前） | ❌ `期望表达式` |

`02-language.md` §6.2 明确列着这两个，`07-gaps.md` §1 标着 ✅。而 qlmc 里
`option` / `result` **只有关键字定义**（`K_OPTION` / `K_RESULT`），parse
阶段零分支 —— 与 v4.244 的 `chan` 同类。

**做法**：脱糖成**合成具名枚举**（与 stage-0 的 `ensure_option_enum` 一致）：

```
option[int]     → __opt_int{Some(value: int), None}
result[int,str] → __res_int_str{Ok(value: int), Err(error: str)}
```

解析期插进 enum 表（`EN_HDR` 起，`EN_STRIDE=26`，可容 8 变体）。之后构造走
`E_ENUMCTOR`、解构走普通 `match`、传参返回复用 enum 聚合 ABI ——
**不需要新类型码，不改 lowering**。

**三个坑**：
1. `option` 是**关键字**（`T_KW`/`K_OPTION`），不是 `T_NAME`。第一版判据写错，
   永远不命中。
2. `match Option.Some(x)` 里的 `Option` 不是真实 enum 名（合成的是
   `__opt_int`）。**解析期没有类型信息**（`_ty_of_expr` 要 `FnCtx`），所以
   第一版"按 scrutinee 类型反查"失效；实际改成**按变体名反查**
   （`Some` → `__opt_*`，`Ok` → `__res_*`）。
3. 已知边界：同程序里同时用 `option[int]` 和 `option[str]` 再 match 时，
   会解析到**先合成的那个**。实际代码几乎不会这么写。真需要时应在 `P` 里
   维护"变量名 → 类型"的解析期表 —— 独立的一步。

**为什么能一版做完**：`option`/`result` **真的只是语法糖**，底层就是 enum。
`chan`/`select` 不是（要新类型码 + 运行库），所以仍在 §4.8 待办。

### 4.15b ✅ 已修（v4.252）：`thread_start` 在 ELF 目标上编不出

`_bi_thread_start` 无条件发 `CreateThread`（`OP_CALLIAT I_CREATE`），在
`--target elf` 上撞 v4.236 的发射期门禁（"ELF 目标上出现了 IAT 调用，
槽 4 = CreateThread"）。于是 `s32_thread` / `thread_arg` 两侧分叉：
**stage-0 能编、qlmc 编不出**——正是 §4.2b 结尾那条纪律要防的形态
（新增内建没配 ELF 夹具，静默漂移到门禁才暴露）。

修法沿用 `spawn` 已经走通的 `RT_SPAWN_ELF`（`clone(CLONE_THREAD)` + futex
蹦床）：`fc.target == 1` 时不再发 `CreateThread`，而是把入口+实参按块布局
（`[0]`返回值 `[8]`入口 `[16]n` `[24]done` `[32..]`实参）填好，先清 `[24]`
再 `OP_CALLRT RT_SPAWN_ELF`，返回其句柄。`thread_start` 无 `join` 语义，
`done` 只为让蹦床收尾一致。

夹具 `tests/selfhost/s67_thread_elf.qma`（新）：8 个线程各写**独占**的 16
字节槽（不相交、无数据竞争，结果确定），钉三件事——句柄非 0、`arg` 正确
传递（`acc=84` = Σ(11..17)）、可重复调用（第二批 4 个）。注册进
`tests/qlmc_test.py` 的 `CASES`（PE 逐字节对拍），并自动进入
`tests/elf_diff.py`（ELF 逐字节对拍，两侧都产 ELF 且跑通）。

**✅ 已修（v4.253）**：~~**stage-0 的 ELF `thread_start` 本身不可靠**~~。

原先的分析把根因记成「`spawn_child` 收尾的裸 `exit(60)` 会终止整个进程组」——
**这条是错的**。Linux 上 `exit(2)` 只结束**调用线程**，`exit_group(231)` 才终止
整个线程组；`spawn_child` 发的是 `mov rax,60; syscall`（`exit`），本身没问题。

真实根因是**两个互相独立的缺陷**，原始现象把它们混在一起：

1. **标志用错**：`thread_start` 用的是 `CLONE_FLAGS = 0x511`
   （`VM|FS|FILES|SIGCHLD`，**无** `CLONE_THREAD`）——造出来的是**子进程**而非
   线程。`thread_start` 从无 `join` 语义，`wait4` 没人调，子进程退出后变僵尸。
   实测 40 次 `thread_start` 留下 **40 个 Z 态子进程**；`/proc/$pid` 上
   `Threads` 恒为 1、`task/N/children` 列出全部子进程。改用
   `CLONE_THREAD_FLAGS = 0x50F00`（`VM|FS|FILES|SIGHAND|THREAD|SYSVSEM`，与
   qlmc 的 `CLONE_THR_FLAGS` 同构）后：`Threads` = 线程数、`children` 为空、
   僵尸 0 个。
2. **句柄丢失**（发射顺序，与标志无关）：clone 返回父子从同一条指令流续跑，
   朴素序列 `syscall; mov [slot],rax; test; jz` 会把 pid commit 到父栈槽
   **再**分流，而 `CLONE_VM` 下子线程共享该槽并写入 0，父线程读回 0 →
   `thread_start` 返回 0。修法：`clone`+紧随的 `jz` 融合发射，先按**活的 rax**
   分流、只在父路径 commit（`gen_clone_jz`）。

两者缺一不可：只改标志、不修发射顺序，`t197`/`s_thread_arg` 仍 rc=1（已实测）。
修后 8/8 全过，`elf_diff.py` 里 `s32_thread` / `thread_arg` 由 FAIL 转 PASS
（该脚本从 FAIL=3 降到 FAIL=1，仅剩既有的 `s22_f64print` ELF f64 精度能力分叉）。

**`spawn`/`parfor` 保持 `0x511` 不动**：它们靠 `wait4` 回收、有 join 语义，
而 `wait4` 在真线程上返回 `ECHILD`——不能一并改。

### 4.3 ✅ 已修（v4.297）：`read_text` 的固定缓冲上限（历史：1 MiB → 4 MiB）

**✅ v4.297 收口**：两侧编译器（stage-0 的 `__read_text` POSIX 分支 / qlmc 的
`_bi_read_text_elf`）都改成 `lseek(SEEK_END)` 量文件大小 → 按大小分配 →
**循环 `read` 到 EOF**。`read_text` 从此**没有固定上限**（只受堆：qlmc 默认
256 MB、stage-0 默认 512 MB），PE/ELF 两个后端语义一致。**不可 seek 的输入**
（管道 / `/dev/stdin`）改为**明确 fail-fast**（rc=1），不再静默截断。
差分夹具 `tests/selfhost/s96_read_text_big.qma`（自包含：程序内倍增造
1 MiB+10 / **5 MiB+10** 两档，write_text → read_text → 校验旧 4 MiB 墙两侧
字节 → 清理），注册进 `CASES`，自动进 `elf_diff`（PE + ELF 都跑）。

**根因判定（v4.297 实测）**：4 MiB **不是** Linux/平台 API 的上限 —— `read(2)`
对普通文件没有这个限制，是实现里写死的缓冲 + 单次 read；PE 侧一直是
`GetFileSize` + 按大小分配 + `ReadFile`（无上限）。所以这是**后端读取策略
分叉**（PE 按大小 vs ELF 固定缓冲），不是平台能力限制。修复前实测的
**四格矩阵**（探针只打 `len(read_text(file))`）：

| 文件大小 | stage-0 PE | stage-0 ELF | qlmc PE | qlmc ELF |
|---|---|---|---|---|
| 4,194,304（4 MiB） | 4194304 | 4194304 | 4194304 | 4194304 |
| 4,194,314（4M+10） | 4194314 | **4194304** ❌ | 4194314 | **4194304** ❌ |
| 5,242,890（5M+10） | 5242890 | **4194304** ❌ | 5242890 | **4194304** ❌ |
| 8,388,611 / 32 MiB / 64 MiB | 精确 | **4194304** ❌ | 精确 | **4194304** ❌ |

（阈值**恰好 4,194,304 字节**；>4 MiB 时 ELF 两侧 rc=0、stderr 0 字节、
无任何诊断，读回的是文件前 4 MiB 的合法前缀。）

**风险方向值得记住**：这属于"在 Windows 上跑得通、在 Linux 上悄悄出错"——
比反过来更危险。v4.242 的 `lexdiff`（`exit` 截成 `exi`）和 **qlmc ELF 读自己
源码**（`_read_text` helper）都走这条路径；源码一旦涨过上限，编译器本身不会
报错，只会基于被截短的文件工作。

---

`read_text(path)` 的缓冲在 **ELF 侧**是**固定 4 MiB、单次 `read`**，超过部分
被静默截断、不报错。

> **v4.261 实测更正**：本节原来写"两侧同口径"，**那是错的**。用 5 MiB + 10
> 字节的文件实测：
>
> | | stage-0 | qlmc |
> |---|---|---|
> | PE | `5242890`（**整个文件，无上限**） | `5242890` |
> | ELF | `4194304`（**4 MiB 静默截断**） | `4194304` |
>
> 所以这是**平台分叉（PE vs ELF）**，不是编译器分叉 —— **两个编译器各自
> 在自己平台上是一致的**。`02-language.md` 里"上限 1 MiB、两侧一致"的描述
> 也一并改掉了。
>
> **风险仍在**：ELF 侧静默截断意味着**任何超过 4 MiB 的源文件/数据文件在
> Linux 上会被悄悄截短**（下面 v4.242 那段就是这个症状）。PE 侧没有这个
> 限制，所以**在 Windows 上跑得通、在 Linux 上悄悄出错** —— 这个方向比反过来更危险。

**v4.242 它第一次真正咬人**：给 `bootstrap/qlmc/qlmc.qma` 加了 125 行后，
文件从 1 MiB 以下涨到 **1048907 字节 —— 超出 331 字节**。

症状极其隐蔽：

```
[FAIL] bootstrap/qlmc/qlmc.qma: oracle 157233 行 / lexer 157154 行
       第 157153 行：want 'NAME|exit|26395'  got 'NAME|exi|26395'
```

`qlm_lex`（lexdiff 的对拍工具）用 `read_text` 读源码，读到 1 MiB 处就 EOF，
而截断点正好落在 `exit(2)` 中间 —— 于是 `exit` 变成 `exi`。

**最麻烦的地方**：编译器本身**完全正常**（自举、差分 142/0、不动点 49/49、
native 142/0、覆盖率 70/70 全过），只有 `lexdiff` 这一个诊断工具红。
很容易误判成"工具的问题"而放过 —— 实际是真实的容量墙。

**已提到 4 MiB**（两侧同步：`qlmc` 的 `_bi_read_text_elf` 与 stage-0 的
`__read_text` POSIX 分支）。

**仍未根治**：这仍是固定上限。真要无限读，得让 IR 认识 `vec`
（`vec_new` / `vec_push` 一族 opcode），或做"两趟读"——后者对不可 seek 的
输入（管道、`/dev/stdin`）不成立。两条路都属于第二阶段。

**实用判据**：`bootstrap/qlmc/qlmc.qma` 现在 1048907 字节，离 4 MiB 还有
3 倍余量。若将来再撞上限，第一反应应该是**怀疑 read_text**，而不是查词法器。

## 5. 性能专项

按"赢回幅度 / 成本"排序：

| 专项 | 预期收益 | 前置 / 风险 |
|---|---|---|
| ~~`% 2^31` 落到 `idiv`~~ | ✅ **v4.86 已修**：强度削减上界从 2147483647 放宽到 2147483648 —— 恰好把 2^31 挡在门外，而它是 LCG / 哈希最常见的取模（`bench/speed/` 里 14 个基准用）。`b83_lcg_random` **443.6 → 151.8 ms（−65.8%）**、`b26_maxsub` **1014.8 → 446.1（−56.0%）**、`b65_random_walk` **−56.2%** | 区间 `(2^31-1, 2^31]` 只有 2^31 一个整数且必是 2 的幂，放宽不会放进非幂次除数；`and rax, d-1` 的 imm32 仍装得下。**教训**：分界线要按"位宽能装到哪"写，不要按"看起来够大"写 —— 差 1 就是 20–40 周期的硬除法 |
| ~~ELF 下 RSI/RDI 当变量寄存器（5 → 7 个）~~ | ❌ **v4.86 实测：撤回**。补齐 `_gen_join_elf`/`_gen_spawn_elf_caller`/`_gen_print_bool_elf` 的 push/pop 后，`spawn` 双线程程序与 `tests/t200_ucore.qma` **当场 SIGSEGV**（5 个下正常）；且**单线程基准一个都没变快** —— 收益为零、风险是崩溃 | `_gen_alloc` 的 mmap、`_gen_spawn_elf_caller` 的 clone、子线程入口的栈切换都碰这两个寄存器，审计漏一个就崩。**重启条件**：先把运行库全部改成"只用 rcx/rdx/r8-r11 传参"，再谈 7 个 |
| ~~LICM（循环不变量外提）~~ | ❌ **v4.86 两次实现都撤回**。① 判据"操作数在循环头之前有定义"对**非 SSA** 的 vreg 不成立（累加器在循环里反复重定义），`b1_int` 的 acc 归零；② 补上"循环内 dst 集合"后 `b1_int`/`b9_json` 正常，但 **`b11_nqueens` 184000 → 36000** —— **内存写**（`col.set(r,c)`、聚合字段）改的不是 vreg，dst 集合看不见 | 收益（`b28_matrix` −5.7%）撑不起"递归/数组/容器全类别可能算错"的风险，代码已从树上删除。**重启条件**：先有别名分析 / 内存写集合，再谈外提。**顺带记两条**：插入式变换必须先冻结扫描区间（边扫边插会让下标失效、退化成死循环，实测编译挂死 4 分钟）；`_vnew` 记的活跃区间是"追加到末尾"，插入后必须手动改成真实区间 | **v5.58 更新**：插入机制已按"冻结 (h,e) + 重算全部 vreg 区间"重写（`_opt_licm`/`_licm_*`，`docs/reports/LICM-REPORT.md`）；窄口径下四夹具 0 候选、76/76 bench 产物逐字节不变 ⇒ **零收益、零回归**（基础设施提交，LOAD 外提仍等别名分析）。
| **`LOADX`（索引装载）外提** | ⚠️ **v4.176 代码跑通但实测 −1.8× 回退，未采用**。`wt[it]`/`vl[it]`/`prev[r]` 这类"内层循环反复读**外层**下标元素"降级成 `LOADD d,[h+0]` + `LOADX e,[d+i*8]`；第一条早被外提，第二条每轮照跑，而 `i` 在内层不变。判据与两阶段扫描（先 LOADD 再 LOADX，因为 LOADX 的基址常是同循环那条 LOADD 的结果）都写对了，输出也正确 | **被 `hoist_dcnt=5` 正确拦住**：用 `--hoist-dcnt 15` 放开后产物从 1808 → 1817 条、输出仍对，但 **1.65 → 2.92 ms（+77%）**，七轮零重叠。原因同 v4.116：外提值整段占一个临时寄存器，而这个循环本来就把临时值挤到了帧槽，再多占一个 → 每轮多几次栈往返。**这是 `hoist_dcnt=5` 的第二次独立验证**（第一次 v4.145 测 dcnt=6）。**重启条件**：ELF 侧变量寄存器从 5 扩到 7 之后（见"先把运行库改成只用 rcx/rdx/r8-r11 传参"那条），寄存器压力下降，这条外提可能转正 |
| **基准源码层的循环不变量外提 / 强度削减** ✅ v4.177 | gcc -O2 一直在自动做 LICM（行基址 `r*n`、`wt[it]`）与强度削减（`c*n+r` → `索引 += n`），而 qlmc 没有 LICM（v4.174 实测是死 pass，直接启用 SIGSEGV）、只认显式 `i*k` 归纳。在**基准源码**里把 C 已免费拿到的变换用 `let` 显式写出（`let` 走 callee-saved 变量池，不占 R8–R11 临时寄存器，所以不会重演 v4.176 的溢出回退） | **实测：`b22_knapsack` 2.89×→1.49×（−48%）、`b59_mat_vec` 2.29×→1.85×、`b28_matrix` 2.12×→1.91×、`b23_lcs` 2.97×→2.68×、`b42_matrix_transpose` 1.50×→1.44×**，76/76 校验和与 C 一致。**编译器零改动** | **边界**：这是把 C 由编译器代劳的变换写进基准源码，**不是编译器变强**。真正的缺口（LICM / 展开器 / 向量化 / vec 内联布局）仍未解决。`b48`/`b49`/`b79`/`b50` 四项试过无收益或语义不安全，未采用 | **v5.58 更新**：编译器侧已有 4× 计数循环展开器与首版自动向量化（见下一行）；b35 基准已恢复自然 `for` 写法，不再靠源码手写展开。**b35 在 unroll-only 上 21.1→10.5 ms（自提速 2.01×），final 上被 ifconv 回归到约 2.0× C（task-44 修复中/待复测，`docs/reports/PERF-V558-VERIFY.md` §3.1）**。
| **计数循环归纳的 `ndef==2` 不能局部放宽** | ❌ **v4.175 实测打回**。想把"全函数恰好两处写"放宽成"本循环内一处 + 循环外全非负 CONST"（为了嵌套循环的内层计数变量），结果 `tests/s_loop_induct_sound.qma` 的负初值用例从 −1 变成 246（有符号 `%` 退化成无符号）。**根因不是判据本身错** —— 逐行核对确认归纳确实被正确拒绝了 —— 而是 `ndef==2` 同时是**下游所有 pass 的隐含前提**（"这个变量全函数只写两次，不会在别处被改成负数"）。拆掉它对本循环成立的版本，`nn[]` 里多出的条目会经由 `_nn_loop_down` / `_nn_lcg_induct` 泄漏到别处 | 重启条件：先枚举**所有**读 `nn[]` / `safe[]` 的下游 pass，逐个确认不依赖"全函数单赋值"。**另一个必须记住的判据**：这次实验里 76 项基准输出**全一致**、自举不动点通过、几何平均还降了 0.7%，只有那个专门的 soundness 夹具报了错 —— 因为 76 项基准没有任何一项用负数取模。**基准全绿 ≠ 语义正确** |
| **SSE2 自动向量化（b61/b48/b52 的 ISA 例外）** | ⚠️ **v4.226 评估：收益上界 1.7–2.0×，但成本与风险不匹配，暂不做**。本机实测（`-fno-tree-vectorize` 对照）：`b61` qlmc/标量C = **1.03**、`b48` = **1.00**、`b52` = **1.26** —— 差距确实**全部**来自 gcc 的 AVX2 自动向量化，qlmc 的标量代码与 gcc 标量版同速。上界：`b61` 1.98×、`b48` 1.68×、`b52` 2.12× | **为什么暂不做**：① qlmc 的优化层**没有循环信息**（`_opt_*` 只在"降级后、分配前"跑，设计上明确排除需要支配关系/循环信息的 pass，见 §4 优化层注释）；② 现成的 `@simd` 只认**四种固定语句形状**（`acc += a[i]` / `acc += a[i]*b[i]`，int/f64 各一），文档 §8.2 明写"不是向量化器"，且**只接受定长数组 `[N]T`，不接受 `vec`** —— 而三个基准用的都是 `vec.get()`；③ 真正做 pass 要新增"识别循环 + 证明无别名 + 生成向量循环 + 标量尾"四件事，而 §5 已记录 LICM 两次实现都因**插入机制不安全**而撤回（`b28` SIGSEGV），同一套插入机制正是向量化要复用的。**重启条件**：先有可靠的循环识别与插入机制（`_licm_inv2` 那条的重启条件），再谈向量化 | **v5.58 更新：✅ 首版已落地**。lowering 期识别 `for i in LO..HI { acc += a[i] }` / `acc += a[i]*k`（字面量界），生成 `OP_AVXV`：8 元素/轮（4×movdqu+4×paddq）+ 4 元素块 + 0..3 标量尾；int 是 64 位所以用 **paddq**（paddd 会丢进位）。实测向量段 **2.93–3.09×** 于标量；既有 290/290 产物逐字节不变、elf_diff 268/268、冷编不动点（`docs/reports/AUTOVEC-REPORT.md`）。**未覆盖**：vec[int]（句柄语义）、点积 `a[i]*b[i]`、f64、A64/NEON（`--target arm64` 直接短路，产物字节不变）。 **v5.58 v2 更新：点积已落地**。`for i in LO..HI { acc += a[i]*b[i] }`（两个字面量界定长 `[N]int`、`HI <= min(len(a),len(b))`）→ `OP_AVXD`：8 元素/轮，每对元素 `pshufd×2 + pmuludq×3 + paddq×3`（64×64 低 64 位只保留 `xl*yl` 与两个交叉项，`xh*yh` 项 mod 2^64 恒 0），与标量 `imul` 逐位等价；默认构建向量段 2.83–2.86× 于标量（纯 SIMD 1.50–1.52×，SSE2 p0 天花板 ≈1.5×）；453 夹具 A/B 382 相同 / 1 差异（恰为新夹具）/ 0 单侧失败；A64 短路产物逐字节相同（`docs/reports/AUTOVEC2-REPORT.md`）。**仍未覆盖**：vec[int] 点积、f64 点积、A64/NEON 点积、AVX2 加宽。 **v5.59 v3 更新：✅ `vec[int]` 运行期上界归约已落地**。`while k < B { acc = acc + v.get(k)  k = k + 1 }`（B 是变量/形参）在 lowering 期识别 → `OP_AVXW`：先发运行期守卫 `mn = min(B-k, len(v)-k)`（`k<0` / `k>=B` 先放弃；`mn<8` 放弃），`blocks = mn>>>3`，8 元素/轮 `movdqu×4 + paddq×4` + 原标量尾继续跑（含 `.get` 的越界 fail-fast）；向量段只碰已证 `下标<len(v)` 的元素，`paddq` 与标量 mod 2^64 加逐位等价，`k` 终值一致；不匹配 = 零 IR/零 vreg/零帧槽。b61/b48/b52 两趟 min-of-5：**1.82–1.85× / 1.68–1.96× / 1.47–1.55×**（bench 默认关越界；保留越界时 **2.52–2.58× / 6.64–7.10× / 5.84–6.18×**）；对 C 由 1.44–1.97× 收到 **0.93–1.19×**（同机 gcc -O2、同关越界口径）。475 夹具 A/B 383 相同 / 6 差异（全部命中 AVXW，stdout 相同）/ 0 单侧失败；arm64 234 个两侧可编产物逐字节相同。详见 `docs/reports/AUTOVEC3-REPORT.md`。**仍未覆盖**：`vec[int]` 点积、`vec[int]` 元素 f64、AVX2 加宽；点积的 `pmuludq` 路径仍是 v2。 **v5.62 v4 更新：AArch64/NEON 已落地**。`--target arm64` 不再短路：`OP_AVXV`/`OP_AVXW` 发射 NEON 8 元素/轮主循环（`ldr q17` + `add v16.2d,v16.2d,v17.2d` ×4）+ `cnt%8==4` 余块 + `addp d16,v16.2d ; fmov` 横向求和；`OP_AVXD`（int64 点积）在 A64 用 **4 对/轮展开标量**（NEON 无 64×64→64 向量乘，32 位拆项每 2 元素 ~15 条 反而不如展开标量），语义同为 mod 2^64。判据：A64 产物含 NEON 编码、qemu-aarch64 执行 stdout 与 x86-64 ELF 逐字节相同（多 span / vec 非零起点 / 越界 fail-fast 三端同文）、x86 PE/ELF 产物 0 变化、非匹配 arm64 产物逐字节不变；`tests/auto_vec_a64_test.py` + `docs/reports/AUTOVEC4-REPORT.md`。**A64 仍未覆盖**：`vec[int]` 点积、f64 归约/点积（f64 结合律顺序不能改，需逐位论证）、AVX2 加宽。

| **`_licm_inv2` 恒返回 0 → LICM 是个死 pass** | ⚠️ **v4.174 发现但未启用**（见下）。`_opt_licm` 在流水线里（v2.59 起"默认开启"），但它对每个候选都要求 `_licm_inv2(...) == 1`，而那个函数**只有失败分支返回 0，走到末尾（= 判据全过）也是 `return 0`** —— 于是一条也提不出去。不崩、不报警、不动 IR，所以自举/差分/覆盖率全部照常 PASS | **不能简单把末尾改成 `return 1`**：v4.174 实测那样改之后 `b28_matrix` 直接 **SIGSEGV**（exit 139）。说明这套保守判据虽然"证明了不变"，但**插入机制**（`_ir_insert` + 手工改 `vstart/vend`）在嵌套循环/多处使用下仍然不安全 —— 这与 §5 里 LICM 那行记的"两次实现都撤回"是同一类问题。**重启条件**：先把插入机制写成"冻结扫描区间 + 重算全部区间"（而不是边扫边插），并配一个 `b28/b11/b1_int/b9_json` 四项的 checksum 门禁 | **v5.58 更新：✅ 机制已修**（`_licm_inv2` 重写、插入后重算全部区间、入口唯一性断言；反事实 `vend` 错误可复现 955→1277 静默错值）；在窄口径下无候选，机器码零变化。
| **统一核心（`std/ucore.qma`）✅ v4.86** | 用户只调 `ucore_sum(...)` 一个入口，运行时把全部核当一个核用。本机 4 核效率 **0.72–0.74**；同机 C+pthread 对照只有 **0.60**（Quelmara 更高） | 0.8 达不到是**硬件属性**：Celeron J1900 是 4 个共享 1 MB L2 的 Silvermont 核，同频集算时前端与 L2 带宽就是瓶颈。夹具断言诚实版本 `eff(usable) >= 0.8`（usable = 曲线里仍 ≥0.8 的最大 nw，本机 2–3）。**边界**：区间 kernel 必须**可加分解**（`k(lo,m)+k(m,hi)==k(lo,hi)`），滚动哈希/LCG 不满足 → 用 `ucore_map_sum` 逐元素接口。另记：写该模块时（v4.86）qlmc 尚无 `parfor`/`cores()`/`syscall` —— 三者已分别由 v4.91 / v4.99 / v4.232 补齐（`bootstrap/qlmc/qlmc.qma:3596`、`:21090`、`:20904`），本节其余边界不变；`std/ucore` 作为「统一核心」原型的定位见 [`09-unified-core.md`](09-unified-core.md) §0.2；~~`thread_yield`/`sleep_ms`/`read_text`/`args` 在 ELF 后端 segfault（走 Win32 IAT）~~ ✅ **v4.235 全部收掉**：`read_text` → `openat/read/close`；`thread_yield` → `sched_yield`；`sleep_ms` → `nanosleep`；`args` → 内核给的 `argc`/`argv`。病根是 lowering 无条件发 `OP_CALLIAT <Win32 IAT 槽>`，而 ELF 的 IAT 表里没有那些槽 —— 见 `06-status.md` 的 v4.235 段与 `versions/v4.235/CHANGELOG.md` |
| ~~接收侧 O(n²) 字符串拼接~~ | ✅ **v3.09 已做**：六个接收函数改缓冲区累积，4 MB / 4 KB 分块从 `heap_limit_mb exceeded` 变成 **75 ms**，4 MB / 64 KB **191 → 80 ms（2.4×）**。数字见 `06-status.md` §3.64 | 不是算法改造，是「别每轮复制已累计的全部数据」。**v3.07 在发送侧修过同一个坑**（`str_ptr` 零拷贝），当时接收侧没跟上——`t164` 用 64 KB 分块掩盖了它。教训：**验证 O(n²) 要用最坏形状（最小分块 + 最大负载），不是默认形状** |
| ~~HTTP 客户端接收 O(n²)~~ | ✅ **v3.12 已做**：`std/httpc_net` 的接收循环是**两层** O(n²)（每轮 `buf + part` + 每轮整段 `httpc_parse_response`），`_dechunk` 还有第三层（逐块 `body + slice`）。2 MB 响应即 `heap_limit_mb exceeded`；改后可扩容缓冲 + 头块只解析一次 + 增量 chunk 状态机，**2 MB 28 ms / 8 MB 45 ms**，1 MB→8 MB 线性。数字见 `06-status.md` §3.66 | 与 v3.09 同一个坑，`std/net` 修完**没有横向扫一遍同形状**。教训：修完一类缺陷要 grep 整个 `std/` 找 `x = x + part`（本次就是这么找到的）。**另一个教训**：第一版增量状态机把 `pos` 当"下一个 size 行起点"，跨 recv 边界的大块会重复搬——7 字节的老用例全绿也看不出来。**验证增量状态机要用跨边界的形状** |
| ~~`std/tls_net` 的两处 O(n²) 残党~~ | ❌ **v3.16 实测：不值得动**（`build/probe_tls_recv.qma`） | `tls_recv_exact` 的 `out = out + part`（第 40 行）与 `tls_connect` 的 `buf = buf + hdr + body`（第 74 行）。复刻同一形状实测：16 KB → **0 ms**、64 KB → **0 ms**、128 KB → **0 ms**、256 KB → **2 ms**。262 KB 已经是 TLS 的最坏情况（记录上限 16 KB+256、握手最多 16 轮），**2 ms 完全可接受**。形状确实是同一个，谁把记录上限或握手轮数调大才会踩 —— 那时再收口（把 v3.12 的 `_bappend` 抽成 `std/mem` 的公共工具复用） |
| ~~非负归纳证明被"体内前向跳转"错误否决~~ | ✅ **v4.163 已修**：`_nn_loop_induct` 最后一道闸"不许跳转落进 `(gi,sp]`"不区分来源与方向，而 `if/else` 的汇合跳转恰恰落在那里 —— 循环体里只要有 `if`，归纳证明就永远证不出，`% D`/`/ D` 退化成有符号魔数链（每轮多 7 条）。新判据只放行"体内向前跳"：不能成环（回边唯一）、不能绕过守卫（目标严格在过去之后），每轮仍恰好执行一次 `ivar += step`。`b62_pred_branch` **−16.7%**、`b44_stack_sim` **−5.9%** | 全 76 项的 `sar r,63` 序列 **42 → 40**，只解开两处 —— 其余被另外三条保守闸挡着（见下三行）。**教训**：判据写"区间内禁止一切跳转"时，先问"这条跳转是谁发的"；`if/else` 的汇合跳转与"从体外跳进来"在 IR 里是同一个 opcode、同一个目标区间 |
| 非负归纳：`hi` 只认字面量常量 | 放开后 `while i < len(xs)` / `while i < f(n)` 这类"上界是调用结果"的计数循环也能走无符号快路径，预计命中 b9_json / b23_lcs / b79_binary_tree 等 | **前置**：要证明"上界表达式在循环内不变且非负"（`len()` 结果同样受 `_nn_escaped` / 别名制约）。当前 `hi_v` 路径只认"循环前唯一 CONST 定义"，调用结果进不来 |
| 非负归纳：`<=` 形态被显式拒绝 | 放开后 `while i <= n` 的循环也进快路径（b23_lcs / b50_permute 都是 `<=`） | **soundness 风险**：`<=` 时体内最大值是 `hi` 而不是 `hi-1`，统一按 `hi-1+step` 会**低估**上界，于是 `i*i` 派生值溢出却仍被标非负。要单独按 `hi+step` 走一条路，且溢出闸跟着改 |
| 非负归纳：需要 `ndef == 2` | 放宽后"循环内多处自增"的形态也能证 | 现在的论证依赖"入口一处 + 循环内一处"这两处写，多处自增要让 step 求和并各自保序，属另一次证明 |
| **SHA-NI 64 轮序列** | SHA-256 65 ms → ~3 ms（20×） | 基础设施已就绪（`cpuid_sha` + 4 条 SHA 指令 + xmm 槽）；**本机 CPU 无该扩展**，必须先写 Python mini-emulator 验证 8 条 xmm 指令语义，否则错 hash 比慢更糟 |
| ~~GHASH 4-bit nibble 表~~ | ✅ v1.28 已做：GHASH 段 1.44×，配合 AES T-table 后 GCM 整体 **8.0×**（1369 → 171 ms/MiB） | — |
| ~~AES-NI~~ | ✅ v1.31 已做：CTR 段 63 → **2 ms**/MiB（**31×**），GCM 端到端 171 → 125 ms | 编码器新增 6 条 AES 指令 + `cpu_aes()` 降级；解密方向未接 |
| ~~GHASH 字级化~~ | ✅ v1.32 已做：4-bit 表乘法从逐字节改成 64 位字（一块 1024 次字节操作 → 64 次字操作），GHASH 123 → **34 ms**，GCM 端到端 125 → 36 ms | — |
| ~~GHASH PCLMULQDQ~~ | ✅ v1.33 已做：4 次 `pclmulqdq` + 显式归约，GHASH 34 → **17 ms**，GCM 端到端 36 → 19 ms（相对 v1.28 的 1369 ms 是 **72×**） | 归约用移位折叠（不是 0xC2 常数版），比教科书实现多几条指令；AAD 与非整块尾仍走软件路径 |
| ~~URL 解析 / mem_chr 回归~~ | ✅ v1.35 已查证：没有回归（v1.28 逐字节 85 ms → v1.34 mem_chr 81 ms） | 文档里的 69 ms 是环境漂移（VBS 噪声 ±50%），不要再怀疑一遍 |
| ~~URL / JSON / KV 读取路径~~ | ✅ v2.02 已做：`url_port` **1.55×**、`url_query_get` 1.18×、`json_parse` 41→**49 MB/s**（1.19×）、`kv_get` 190→**160 ns**（1.19×） | 全是「去掉多余分配 / 多余扫描」，不是算法改造；JSON 容器共用暂存、SHA-256 展开两个实验测不出收益已回退。数字见 `06-status.md` §3.17 |
| ~~KV 批量提交~~ | ✅ v2.01 已做：put **16.5 → 2.7 µs/条（6.1×）**、覆盖写 **16.2 → 2.1 µs（7.7×）**；磁盘格式与恢复语义不变 | 每 64 条合并一次 `WriteFile`，`kv_sync`/`kv_close`/`kv_compact` 前冲刷。代价是崩溃窗口 ≤64 条；`kv_sync` 384 µs/条 不变（每条都等落盘）。数字见 `06-status.md` §3.16 |
| ~~`std/ds` 堆下沉"挖洞"~~ | ✅ v2.05 已做：`heap_pop` 同进程 A/B **670–730 → 450–465 ns/次**（20 万元素，**1.5×**） | 每层从"读 4 写 4"降到"读 2 写 1"（末元素取出 → 逐层上提 → 最后落位）。剩余成本是**树高 × 缓存行**（17.6 层随机访存），不是方法调用——换 mem 块也救不了，只有 4 叉堆 / B 树布局才有用。数字见 `06-status.md` §3.19 |
| ~~`std/timer` 的 poll 扫描~~ | ✅ v2.08 已做：`timer_poll` 从"每次弹堆后线性扫平行数组找 id"（O(n)）改成**堆里同时存 id、弹到即返回**（O(log n)）；2 万个取消项 drain **256 ns/项** | 取消改成存活位（O(1)，不搬堆），到期时静默丢弃。10 万个定时器：push **136 ns**、poll **433 ns**、cancel **12 ns**。数字见 `06-status.md` §3.20 |
| ~~SHA-256 轮展开~~ | ❌ **已验证无收益**（v2.02）：8 轮展开 + 状态变量环移位命名，每轮 8 条搬移全部消失，1 MiB 仍是 41–42 ms | 瓶颈不是搬移而是**指令数**：每块约 3000 条，8450 cycles/块 ≈ 2.8 cycles/条；x86 的 `mov` 在重命名阶段就消掉了，省它不省时间。要更快只有两条路：SHA-NI（本机无该扩展）或 `int` 走 32 位指令（现为恒 64 位，`& 0xFFFFFFFF` 掩码消不掉）。数字见 `06-status.md` §3.17 |
| **GHASH 4 路并行** | 现在是串行依赖（每块依赖上一块结果）；4 路聚合可再快 2–3× | 需要重排 CTR/GHASH 交织，收益已不大 |
| ~~LICM 根修~~ | ✅ v2.59 已做：LICM **默认开启** | 根因不是分配器，是 `mov8_mr` 漏 REX（reg 4..7 编成 `ah/ch/dh/bh`）；审计工具与 `allocate()` 对拍证明分配器无冲突。见 §7.32 |
| ~~无帧函数（省 `push rbp` 四条）~~ | ❌ **已验证无收益**（v2.60）：b3_recursion 三轮 A/B，frameless 8.0/8.8/8.0 vs 带 rbp 7.4/7.7/8.8 | `push/pop` 走栈引擎、`mov rbp,rsp` 被重命名消掉，省的是指令槽位不是延迟；fib 的瓶颈是**调用延迟链**。见 `versions/v2.60/CHANGELOG.md` |
| ~~`vec.push` 容量检查内联~~ | ❌ **已验证无收益**（v2.60）：b4_array 三轮 A/B 28.5 vs 28.4 | b4 是内存带宽瓶颈（16 MB 工作集），push 阶段的调用开销被掩盖 |
| ~~LICM 外提 `load`（vec 句柄字段）~~ | ❌ **未采用**（v2.60）：`load` 会陷入，循环可能执行 0 次 → 外提改变语义 | 要做必须先证明"循环至少执行一次"（loop rotation / 常量上界），另一个量级的工程 |
| **`@simd` 的 xmm0/xmm1 是写死的** | 与 f64 的 XMM 分配池（0-3）直接冲突 | `vsumd`/`vdotd` 发射是 `movupd 1,..` / `addpd 0,1` / `movhlps 1,0`。v2.65 的处置是"含 SIMD 归约的函数整体放弃 XMM 分配"（`qlm_native.py` 的 `_xmm_candidates` 里 `return set()`）。**真修要把 SIMD 临时挪到不参与分配的寄存器**（例如固定用 xmm14/xmm15 并在序言保存）。**v3.16 探针实测：收益测不出来，暂不动** —— 见下一行 |
| ~~`@simd` 函数放弃 XMM 的代价~~ | ❌ **v3.16 实测：测不出收益**（`build/probe_simd_xmm2.qma`） | 两个同形函数（各持 8 个 f64 累加器、跑 10 万轮 `(a*y+1.5)/2.25`），唯一差别是其中一个含 `@simd` 归约（因此整个函数放弃 XMM）。各 3 次：**3564/3601、3557/3668、3907/3905 µs**，比值 **98 / 96 / 100%** —— 完全在噪声内。**原因**：放弃 XMM 只影响寄存器分配阶段，IR 层面两者 `fbin f64` 数量几乎相同（111 vs 110），而 8 个累加器在 GPR 路径上本来就要溢出到帧槽，XMM 路径的收益被"帧槽访存与 XMM 访存延迟相当"吸收掉了。**结论：这条登记项的前提（"整体放弃 XMM 代价很大"）没有实测支撑**，真修它要先造出一个"XMM 明显更快"的负载。判据与 v2.60/v3.02 那几条负结果同源：**测不出好处就不留复杂度** |
| ~~跨函数"形参非负"摘要~~ | ❌ **已验证零命中**（v2.64）：十个基准一个都没命中 | b9 的 `p` 来自 `jws(s,p0)` 的**返回值**，要第二层"返回值非负"摘要；再往上是 `jws(s, st.get(0))`，vec 取元素的非负性不可证 —— 链断在这里。代码已回退。见 `versions/v2.64/CHANGELOG.md` |
| ~~寄存器池扩到 11（+RCX/RDX）~~ | ❌ **已验证无收益**（v3.02）：b9_json 76→76 ms（持平），b7_sort **104.8→126.9 ms（慢 21%）**。正确性全对（10 个基准校验和全过），但**速度没赢** | 三项隐式占用都按指令类别排除了（变量移位占 CL、`div`/`mod`/`umulhi` 占 RDX、cpuid 占四个），实现见 `versions/v3.02/CHANGELOG.md`。**没赢的原因不是避让写错**：b9 的 24 个溢出槽本来就不在热路径上（jval 是大 switch 里的短命临时），多两个寄存器换来的收益被"更多寄存器意味着更长的活跃区间、更多跨调用保存"抵消；b7 的 quicksort 是递归 + 每次调用重排，caller-saved 变多直接抬高每次递归的保存成本。**重启条件**：先做"溢出代价模型"（按区间长度与所在块的热度加权），再谈扩池——单纯加寄存器不是杠杆。 |
| ~~loop_sum 三件套 ① phi copy 消除~~ | ❌ **v3.30 实测：零收益**（`opt_phi_copy` 已回退） | 实现了完整 pass（`mov tmp,r; r 更新; acc += tmp` → `acc += r; r 更新`，带五条安全条件），IR 确实从 5 条降到 4 条，正确性也验过。但 A/B **完全测不出差异**：loop_sum 形状 ON/OFF best 都是 253–254 ms；换成循环体只有 3–4 条的"mov 占比更高"形状，ON/OFF 仍是 333/333、381/380。**原因**：x86-64 的 `mov r64,r64` 在寄存器重命名阶段就被消掉，不占执行端口 —— 与 v2.02 SHA-256 轮展开那条负结果同机理。**一个差点被误导的测量**：第一版探针用源码改写做对照（`let t = acc`），测出 +29%，但看 IR 才知道多出来的 mov 同时**增加了两个活跃 vreg**，寄存器分配变差才是那 73 ms 的来源。**教训**：判断单条指令代价要用 pass 级 A/B（`QLM_SKIP_PASSES`），不要用源码改写。**重启条件**：先有"溢出代价模型"能区分"指令本身的代价"与"多一个活跃 vreg 的代价" |
| **二元表达式里「读内存」与「有副作用的调用」求值次序两侧不一致** | ⚠️ **v5.70 发现**（LICM-R4 真差分抓到的，见 `docs/reports/LICM-R4-REPORT.md` §8）。同一条源码：`fn bump(v: vec[int]) -> int { v.set(0, v.get(0)+1) return 1 }` + `while k < n { s = s + a.get(k) + bump(a)  k = k + 1 }`（`a=[1,3,5,…,31]`, `n=16`）—— **qlmc 给 273、stage-0 给 272**，k=0 那一轮一方读自增前的 `a[0]=1`、另一方读自增后的 `a[0]=2`。 | **最小复现**：上面的两函数 + `ck("n4", call_in_body(c4, 16), 272)`（原写法见 `tests/s_licm_handle.qma` 的 git 历史，现夹具已拆成两条语句以保证语句序确定）。**性质**：不崩、不报警，只在差分**恰好覆盖同一位置**时显形；本轮是第一个踩到它的夹具（`s_load_hoist.qma` 没踩到，因为它的调用不改被读的那块）。**影响面**：「二元表达式一侧读 vec/str 元素、另一侧调用会改同一块」的所有形状。**建议**：先定「自左向右」为规范（qlmc 已是该行为）再让 stage-0 对齐；反过来在语言文档里声明「求值次序未定义」的代价是**丢掉一条真差分**，更不值得。**本轮不修**（不扩范围），夹具已改写成语句序确定形状（`s = s + a.get(k)` / `s = s + bump(a)` 两条），两侧完全一致。**✅ v5.70 已修**（DEFECTS-R5 §1）：契约写进 `docs/02-language.md` §6.6「操作数自左向右」，qlmc 的 `_lower_expr` / `_lower_into_raw` 改为「右侧子树含调用 ⇒ 先左后右、否则保持原形状」，判据 `_has_call_free`；两侧对上面的最小复现都给出 **272**，`tests/eval_order.qma` 11 组断言在三端（ELF/PE/arm64）逐字节一致并进 `CASES`。**代价（重要，同类改动的验收口径）**：新增一个真函数改变了编译器自身的帧槽编号，269 对差异产物**语义等价但非逐字节**——判据是「指令流等价 + 行为对拍」，不是逐字节（见下面那条铁律的 v5.70 实证） |
| **b37 的 vec 循环基址外提：三道闸门**（LICM-R4 §6 靶子 A/B → R5 → R6 重新定位 → **R7 入口判据：结论是「这条路径没有杠杆，转出投入」**） | ⚠️→🟡→🔵 **v5.71 LICM-R6 已把归因推翻并重定**（`docs/reports/LICM-R6-REPORT.md`）。**R5 的两处归因被证伪**：<br>① R5 §4.2「`_opt_copy` 把循环内 5 条 `LOADD data,[h+0]` 全部转发进 `LOADX` 基址并 NOP 掉」——插桩实测**全语料 423 文件转发 `LOADD` = 0 次**，b37 内层循环的 **6 条 `LOADD a=3 imm=0` 至今原样存在**（IR 141/153/166/181/193/208）。根因：`_opt_copy` 的入口条件是 `ins.op == OP_MOV`，它只转发降级期的纯搬运 MOV，**从不匹配 `LOADD`**。<br>② R5 §6「`_loadhoist_pure` 不认 `OP_JCMPVLEN`/`OP_JCMPSTR` 是 b37 的瓶颈」——真正撞上的是 **`OP_MEMCPYN`**（`a.set()` 的拷入）。**b37 的 3 个循环全部在 `callish` 闸被否决，连候选扫描都没进。** <br>**三道闸门与各自修法代价**：<br>**① `callish`：`a.set(j,…)` 降级成 `OP_MEMCPYN`(op=39)**，`_callish_barrier` 当它是真调用；`_ff_cold_at` 正确返回 0（不是冷块）。修法：把 `OP_MEMCPYN` 区分成「可证明无别名的串/内存拷贝」——**代价中-高**，要先证明目标块不被别名、且拷入不覆盖 `[h+0]`，否则外提读旧 data 指针。<br>**② `memsafe`：`vec[map[str]int]` 的 push 写 `a` 头块**（IR 68–73 的 `ADDRV/COPY/MEMCPYN/STORED` 写 `[a+8]/[a+16]/[a+0]`）。绕过 ① 后实测：内层 **6 条候选全部通过 `base_ok`、全部被 `memsafe` 拒**。**这个拒绝是正确的**（push 会改 `[h+0]`，外提会读旧值）——修法：别名分析 + 「循环内不扩容」（`_vec_grow` 不触发）证明，**代价高**。<br>**③ `_loadhoist_base_ok` 的 `q > d` 误杀**（`bootstrap/qlmc/qlmc.qma` 的 `_loadhoist_base_ok`）：把「跳转目标下标 > 定义点」一律判成「h 未初始化」，但目标可能只是**定义点之后、循环头之前**的 if 汇合点。实测 b37 外层 `base=28` 定义在 44，`JMP 31 → LAB 28` 落在 **94** ⇒ 误杀。修法：建 **CFG/支配树**，判「定义点支配循环头」，**代价中-高**（与「LIFM 重启条件」同源）。<br>**收益**：b37 默认 8393.7 ms vs `--no-bounds-check` 3266.8 ms = **2.57×**，但要让 `LOADD` 真外提必须先过 ②③——**三者都要求别名/支配分析，不是单条 pass 能补的**。 | **v5.71 R6 的统计底座**：全语料 **14863 条循环内 `LOADD`（146 文件）** 说明**候选不是瓶颈**；**3754 个循环被 `callish` 一票否决（203 文件）** 说明**闸门才是**。r6 原立项方向（「让候选被看见」）在数字上不成立 ⇒ **负结果入库**。<br>**可复跑**：`python3 tools/dev/hoist_shape_stats.py --pattern 'HOIST base'`（基线 = 0 文件 / 0 条），插桩版配方见 `LICM-R6-REPORT.md` §10。<br>**下一轮的入口判据**：先统计「`base_ok` 返回 0 的候选里有多少是被 `q > d` 而非其它条件拒的」，**这一步没做完之前不要再写 pass**。<br>**✅ v5.71 LICM-R7 已做完这一步，结果是「停手」**（`docs/reports/LICM-R7-REPORT.md`）：<br>**① `q > d` 误杀数 = 0**，两种口径都是 0 —— 口径 1（生产路径，`callish` 生效）：`base_ok` 全语料只被调用 **197 次（3 个文件，bench 78 项一个都没进）**，且这 197 次**全部**被 `d < 0` 拒，`q>d` 那段代码**一次都没被到达**；口径 2（探针里假装 `callish` 放行，只为单独测判据）：调用升到 **392 次 / 70 文件**，通过 69 次，**`q>d` 拒仍然 = 0**。<br>**② 衍生结论（比 ① 重要）**：`_opt_load_hoist` 全语料跑了 **6637 次 / 369 文件**（pass 不是死代码），但 `HOIST base` **全语料 0 条** —— 入口断在 `callish` 的 **1,228,032 次循环级否决**上，不在判据层。<br>**③ 靶子 B 的量化（R5 落地的 `_ff_cold_at`）**：在走过 `callish` 干净闸的循环里，`_ff_cold_at` **放行 0 条** —— 它对真实语料**零覆盖**，只对 `t101_bounds` 那类故意越界的夹具有效。<br>**④ 判断句**：**`_loadhoist_*`（`LOADD` 基址外提）这条路径对真实语料没有杠杆，性能投入应当转出** —— 即使把 `q>d` 修到完美、把 CFG 建起来，`HOIST base` 仍然是 0，因为挡在前面的是 `callish`（`MEMCPYN` 一票否决）与 `memsafe`（vec 头块写），两者的修法都要求**别名分析 + 扩容证明**（见本行 ② 的分析），不是一条 pass 能补的。**不要通过放宽 `callish` 去打开入口** —— 那是把正确性交出去。<br>**⑤ 空转与早退成本（v5.71 R7 §9.2b 实测）**：该 pass 是**零产出的空转**（6637 次调用 / 0 条产出），但**加「入口不可达就早退」的成本闸不值得做** —— 双编译器墙钟差分三轮，pass 开/关的全语料总时长差在 ±1% 噪声内（53.2/53.5、53.42/53.68、54.14/53.55 s），即该 pass 耗时占比 **< 1%**，早退最多省 ~0.5 s / 424 文件。**⑥ 建议转向**：`_opt_cse` 的 `LOADX` 口径（不受循环级否决影响，R5 §5.3 记的 −1.8× 是**寄存器压力**、可量化）、`b69`/`b89` 的帧槽问题。 | **已回退/已否决的路**：R4 的 MOV 基址白名单（`_loadhoist_mov_ok`）零触发已撤回；R6 的三条修法选项（(i) 调 pass 顺序 / (ii) 给 `_opt_copy` 加闸 / (iii) 认 `LOADX [MOV-base,i]`）**全部因前提为假被否决**（见 R6 §3）。**⚠️ 历史诊断仍成立**：R4 §2.6/§6 的「8393.7 → 3266.8（2.57×）」与机器码计数 `mov r8,(%r12)` **7→7**、`mov %r12,%rcx` **7→7** 在 R6 上不变（产物逐字节相同 `4cd28fde`），但**归因已按上文重写**。 |
| **G3「`.get` 越界检查句柄副本收敛」前提被证伪**（r5-c / MEMVEC5） | ❌ **v5.70 实测：立项假设的形状不存在，pass 永不触发**（`docs/reports/MEMVEC5-REPORT.md` §2）。假设是「默认构建下 `JCMPVLEN` 前面紧贴着一条 `LOAD/LOADD D <- [b+0]`，于是可以把检查的句柄操作数 `b` 改指 `D`，省一条 `mov rcx,[rbp-X]`」。插桩实测：**守卫 `_blk_def_between(...) == 1` 全部成立，但紧贴前一条从来不是 `LOAD/LOADD`** —— 全语料 **3836 处** `JCMPVLEN` 的 prevop 直方图：`CONST` 1732 / `NOP` 731 / `LOADX` 316 / `BINI` 308 / `LAB` 198 / `AND` 170 / `ADD` 160 / `JCMPI` 65 / `JCMP` 52 / `CALL` 38 / 其余 40，而 **`LOAD(29)` = 0、`LOADD(59)` = 0**。b37 逐点：`JCMPVLEN a=… b=3`，`b` 是**方法帧槽/形参 vreg 3**（全函数只定义一次 `MOV dst=3(r12)`），装载 `[v3+0]` 每次都发生在检查**之后** —— 这是"一个句柄 + 多次装载数据指针"，不是"多次装载同一个句柄"。**独立佐证**：用 pass 前源码建的编译器 A 与当前 B 各自编 `qlmc.qma`，产物 md5 **都是 `0445e4f9…`**；422 文件惰性 A/B `same=367 / diff=0`，78 项 bench `same=78` 且 stdout 全同 | **本轮处置**：pass 保留（自举干净、零产物变化、回滚 = `git revert 1ddf4db4`），但**降级为护栏**——`tests/get_len_reuse_test.py` 把它变成可执行断言（19 处 `JCMPVLEN` 里"紧贴装载"= 0、"`b ∈ LOADdst`"= 0；用强制改写形状的编译器验证过该熔断器真的会 FAIL），一旦形状出现就响。**G3 的真实位置在 lowering 侧**：`_vec_check`（`qlmc.qma:39252`）在 lowering 期就定死句柄 vreg，优化层永远只看到"一个句柄重复出现"；能省装载的地方在**发射器**（`_emit_ir_case_jcmplen` 里对已驻留寄存器的句柄直接 `cmp <idx>,[R+8]`），**不在优化层**。注意发射器改动的硬约束：`_emit_ir` 当前 0 个局部变量，加一个就顶到帧上限（416）导致 stage-2 栈溢出，新分支必须写成**独立函数** | **与 G1 并列的纪律条目**：见下方「优化层看不到的缺口，不要再从优化层立项」 |
| **🔴 优化层看不到的缺口，不要再从优化层立项**（v5.70 纪律，连续两轮同一个反模式） | **两轮都是在优化层匹配一个"假设存在"的形状，而形状根本不存在**：<br>① **G1**（v5.69.1，`docs/reports/LICM-R4-REPORT.md` §1）：假设「`break` 让 vec 数据块基址临时值 `ndef>=2` ⇒ 判据②否决」，实测 `_loadhoist_base_ok` **从来没遇到过 `ndef>=2`**，带 `break` 的内核里 `LOADD` 基址**已经成功外提**。<br>② **G3**（v5.70，本轮）：假设「`JCMPVLEN` 前紧贴 `LOAD/LOADD`」，全语料 **3836 处检查里 0 处**成立。<br>两次的共同点：**没先验证形状存在就写了 pass**，然后自举、夹具、报告一路做下来，直到有人插桩才发现靶子是空的 | **纪律**：任何"在某层匹配某形状"的优化，**第一步必须是打印/统计该形状在全语料（`bench/speed/quelmara` + `tests`）的出现次数**。出现次数为 0 → **当场停手**，把假设写成负结果入库（本行即为此），不要把 pass 写完。验证成本（一次插桩，约 20 分钟）**远低于**写 pass + 自举 + 夹具 + 报告的成本。<br>**推论**：`_opt_*` 这一层（lowering 后、分配前，无支配关系/循环信息）能看到的东西比直觉少得多；遇到"优化层看不见但确实存在"的性能缺口时，先问**缺口是不是在这一层造成的**（G3 的真实位置就是 lowering 的 `_vec_check` 与发射器）
| **loop_sum 三件套 ②③** | 循环 10.8 → ~4 cycles/iter | ② do-while 变换（CFG 要容错 jcc 回边，见下条循环旋转的失败）③ cssub 形态 |
| ~~循环旋转（while → do-while）~~ | ❌ **已验证无收益且不安全**（v3.01）：b1_int 旋转后 65→68 ms（容器 A/B 各 5 次，区间重叠），**b9_json 直接崩**（`vec index out of bounds`） | 实现按「守卫留头部 + 底部 `jcc` 回跳」写的，单回边 + 守卫在头两条前提都检查了，但 b9 仍崩 —— 说明**前提不够**：b9 的循环体里有跳出 `break`，旋转后 `break` 与底部 `jcc` 的支配关系变了。正确做法要先做**完整 CFG 重构**（`loop_sum 三件套` 第 ② 项那条），不是就地拼指令。已回退，代码不在树上。**重启条件**：先把 CFG 建起来（基本块 + 支配树），再谈旋转 |
| ~~内联阈值按热度分档~~ | ✅ **v2.96 已做**：b4_array 的 +23% 代价收口（83.9 → 67.3 ms，−20%），b9 再 −3.7% | 真正的元凶不是"阈值 60 太宽"这个笼统说法，而是**一个具体函数**：`__vec_grow`（18 条 IR、含 realloc+memcpy 搬旧数据的冷路径 helper）被内联进了 push 热循环。给它打 `no_inline=True` 即可——**需要的不是按热度分档，是按冷热路径分档**，一个标记解决，不用建启发式引擎。判定与传导路径的三臂 A/B 实测见 `docs/versions/v2.96/CHANGELOG.md` |
| ~~内联的寄存器压力启发式~~ | ❌ **v3.34 实测：判据本身是错的** | 登记项原说"要给内联加'溢出槽增幅'闸门"。实测：`bench/gbench` 内联后 `main` 的溢出槽 **2 → 86（+84）**、产物大 3.7 倍，看着正是该回退的情形 —— 但 A/B（5 次取最小）显示内联整体**是赚的**：map_str **−15.3%**、str_build −9.4%、mix_arith −2.3%，只有 nested +7.8% / buf_scan +4.9% 略慢且在噪声边缘。**原因**：溢出槽只在"跨基本块、跨调用的活跃值"上真正产生往返，`main` 那 86 个槽大部分是各 helper 的短命临时，生命周期不重叠；而内联省掉的是每调用点的 call/ret + 参数搬运。所以按"溢出槽增幅"写会在 `main` 就误判。**真正有效的判据是"callee 是不是冷路径"**（v2.96 的 `__vec_grow` 问题是冷代码被搬进热循环、占指令缓存，不是溢出槽）—— 那是**语义判断**，不能自动推导成数值阈值。v2.96 的逐 callee 手工标记在这个意义上是对的，不是"打地鼠" |
| ~~JSON memchr 化~~ | ❌ **已验证不可行**（v1.35）：1.35 MB 负载 29 ms → 62 ms（**慢 2 倍**） | JSON 字符串普遍 <32 字节，SWAR 每次调用的固定开销（参数搬运 + 调用 + 三次独立扫描）远大于逐字节循环（循环体 4 条指令）。结论：**8 字节扫描只在长串且单字节目标时划算** |
| ~~gzip 编码提速~~ | ✅ v1.30 已做：**25–27 ms → 16 ms（1.6×）**，输出字节不变 | 走的是「mem_diff 批量比对 + 插入/滚动合并」，不是 lazy matching——lazy 只会更慢、压缩率更好 |
| **gzip lazy matching** | 压缩率 -3~8%（时间 +20~30%） | 若要更好压缩率再做；与上面的提速是两个目标，别混 |
| **int 点积加宽（4 通道 / 32 位元素）** | v1.85 的 int 点积是 2 通道 + 3×`pmuludq`，4 拍/2 元素打满 port 0。32 位元素可走单条 `pmulld`（2 元素/条），AVX2 4 通道可望再快 2× | ① 本机（Haswell-EP）**无 AVX2**，要先写 Python mini-emulator 验语义；② AVX2 也没有 `vpmullq`（64 位乘要 AVX-512DQ），4 通道只对 32 位元素成立；③ 32 位元素要求槽压缩——`[N]i32` 现在也是 8 字节槽，见下一条 |
| ~~chan 抢锁先自旋~~ | ❌ **已验证无收益**（v1.98）：双线程往返与 4 生产者争用两个场景，自旋版与让出版的中位数差异都落在噪声里（区间大幅重叠） | 自旋只对"持锁者一定在跑"成立；本机核数少于生产者数时这个前提不成立，收益被"抢到锁的概率"抵消。结论：**测不出好处就不留这份复杂度**，保留"抢不到就让出"；想同时要低延迟与低 CPU 只能上 futex/WaitOnAddress（见下条）。数字见 `06-status.md` §3.5c |
| ~~futex / WaitOnAddress park~~ | ✅ **v3.15 Windows 侧 / v3.19 Linux 侧** | **Windows**：`wg_wait` 第 3 段退避从 `sleep_ms(1)`（本机 15.6–25 ms 片）换成 `WaitOnAddress`，唤醒延迟中位 **1194 → 55 µs（21.7×）**，CPU 仍归零。数字见 `06-status.md` §3.5b.1。**Linux**（v3.19）：`std/park_linux` 用 `syscall` 发 `futex(2)`，同一组 API。两侧都靠调用方 `sync_set_park()` 注入（`std/sync` 零 `@ffi`）。夹具 `tests/t170_wg_park.qma`（Win）/ `tests/t172_park_linux.qma`（Linux） | **两段负结果**：① `mutex_lock` **不能**用 park（16 线程 281 → 1568 ms，慢 5.6×）；② 省系统调用的"parked 计数"会**漏唤醒**（lag ≈ 953 ms）。**仍缺**：`std/park_linux` **无超时**（`futex` 的 `timespec` 没拼，靠谓词复查兜底）；`futex` 只比较 32 位而计数是 64 位（低 32 位足够区分，但"高 32 位变、低 32 位不变"的计数会误判）。AArch64 无线程，park 无从验证 |
| ~~自旋等待被 LICM 外提 load~~ | ✅ **v3.14 已修**：`while mem_load64(w,0) != 0 { spin_hint() }` 被编成**死循环** —— `opt_licm` 的 `readonly` 判据是"循环里没有 call/store"，而 `spin_hint()` 发射的 `('pause',)` 读写集都空，于是自旋循环被判成纯读、`load` 被外提到循环外。修复：判据加上 `pause`/`yield`/`rdtsc`（"等别的线程"的指令）。夹具 `tests/t169_spin_wait.qma`（对旧代码 15 s 不退出）已进主回归。见 `06-status.md` §3.5b、`versions/v3.14/CHANGELOG.md` | **这条判据从原理上就是错的**：自旋等待的正确性恰恰来自**别的线程**写同一块内存，循环体自己不写。教训：`check_suspicious_loops` 早就在报 `guard variable never updated in body`，但它是 `warning:`、从不影响退出码，于是被当成背景噪音 —— **一条从不影响退出码的告警迟早等于不存在**。没有改成硬失败（要先把现存告警清干净），但下次看到这条警告先怀疑编译器 |
| **vec 窄元素槽压缩**（**已降级**） | 理论收益是 `vec[u8]` 内存 8×，但 v2.02 全库盘点：`std/` 里 `vec[u8]`/`u16`/`u32` 只有 **3 处**，`vec[int]` 339 处、`vec[str]` 42 处——**真实代码吃不到收益** | 运行时按 `ew` 字寻址（`ln*ew*8`），压缩要改成字节寻址 + 符号扩展加载，push/get/set/pop/foreach/grow + A64 + C 后端全动。除非将来出现字节缓冲密集的库（图像 / 编解码），否则不做 |
| **🔴「把内联序列换成调用共享例程」必须先测墙钟，指令数不是判据** | **v5.70（PERF-R4）实测反例：指令数 −56.8%，墙钟 +21%。** b23_lcs 的整行回拷段用 `OP_ROWCPY` 把它从"每轮 ~18 条守卫 + 内联 16B 展开 + 内联 `rep movsb`"（95 条/轮）改成"守卫 + **一次 `call RT_MEMCPYG`**"（41 条/轮），`irdump` 与反汇编双证指令数降 56.8%；但墙钟 reps=15 三轮 **1.216 / 1.217 / 1.292（+21%）**，且五个排除实验（内联化 `rep movsb` 到例程里 / 修 `cnt<<3` 就地覆盖 / 修 `%4` 退回有符号模链 / 循环不变量守卫外提 / **把每轮地址守卫全删掉**）**全部仍为 +21%** | **根因是调用边界本身**：基线在同一循环里**内联** `rep movsb`（无 call/ret、无 BTB 波动），改成 `call` 进例程后，每行多出 `call`+`push/pop rsi/rdi`+`cld`+`ret`，1500 行/程序 × 两个方向的调用链开销超过了"守卫 95→35 条"的收益。**通用判据**：任何"把一段内联序列改成调用共享例程（或反过来）"的优化，**必须先用墙钟 A/B 验证**，`irdump`/反汇编的指令条数**不能**作为收益判据 —— 这一条与 `_opt_copy_zero`（指令数不变、墙钟噪声）、`LOADX` 外提（指令数 +9、墙钟 +77%）同属"指令数与墙钟不一致"家族，但方向最反直觉 | **重启条件**：若将来要让整行回拷走批量搬字节，必须**内联**（像 v5.62 的 `OP_AVXM` 那样把 `rep movsb` 直接发在循环体里），不能经过 call；且仍要先论证"守卫数确实能降到个位数"。夹具 `tests/s_row_copy.qma` 保留作为验收靶（正控 + 同 vec 偏移重叠 / 空区间 / 指针二次赋值三组负控）。详见 `docs/reports/PERF-R4-REPORT.md` §3 |
| **🟠 帧槽存取未收敛（两个入口 + 36 处内联直调）** | **任何 slot 级优化都只能覆盖约 1/3 的代码路径**。`.qma` 里"把一个 vreg 存进帧槽 / 从帧槽读回"有**三种**写法：① `_from_reg(fc, dloc, reg)` / `_to_reg(fc, r, v)`（各 262 处调用，带 `fc`）；② `_emit_ir` 内部**直接** `_mov_store(code, RBP, _slot_disp(-dloc-1), RAX)` 等内联直调（全文件 **36 处**，`_store_rax`、各 `_emit_ir_case_*`、`_gen_ftoi` 等）；③ `_mov_store`/`_mov_load` 本身（只收 `code`，不带 `fc`，无法在其中做任何"跨指令"判断） | **v5.68 / PERF-R3 实测**：做"帧槽读回转发"（`mov [rbp+k],r` 紧跟 `mov r2,[rbp+k]` → `mov r2,r`）时，在 ① 上实现完整、`--no-slotfwd` 回退产物逐字节相同，但 **b84 `main` 的帧槽存取一次都没走 ①** —— 真实路径是 ② 的内联直调（`eprint` 追踪确认 0 次进入）。产物证据：b84 `main` 反汇编 **2181 → 2181** 条、存储→同槽读回仍 4 处。**结论：定位没错（确实不改 IR），只是覆盖面只有下限的 1/3** | **可执行的下一步（分两个独立提交）**：<br>**① 纯重构（先做，可独立验收）**：新增 `_slot_store(fc, slot, reg)` / `_slot_load(fc, dst, slot)` 两个带 `fc` 的入口，把 36 处直调 + 262 处 `_from_reg`/`_to_reg` **全部**改走它们。这一步**不改产物**，验收判据 =「78 项 bench + `tests/*.qma` 全部逐字节相同、自举不动点」。<br>**② 再加优化**：在收敛后的两个入口里加转发缓存，白名单只需覆盖"哪些 opcode 不写内存"，覆盖面与安全性才可控。判据：b84/b89/b23 的"存储→同槽读回"计数降到 0/2/5 类，且指令数下降必须落在**热循环内**。<br>**风险**：白名单失效规则若漏清一次 = 静默错值；所以 ① 必须单独上线、单独验收，不能与 ② 混在一个提交里 |
> 性能实验两条铁律（两次回滚换来的）：
> 1. 单点核对全对 ≠ 装起来对——必须反汇编对照或单元素 trace。
> 2. 前置条件不满足就回滚并登记重启条件；错误代码比没有代码更糟。
> 3. **发射器热路径里加不可内联的辅助调用会改变寄存器分配**（v4.226 换来）：
>    `_cmov_fuse_on()` 只是 `mem_load64(static_word(...))`，语义上是个常量，
>    但 qlmc 不内联它，于是 `_emit_ir` 的 OP_JCMP 分支多了一次真实调用，
>    活跃值集合变了 → 寄存器分配跟着变。要加开关就走编译期已读好的普通
>    变量，别每条指令都 `mem_load64` 一次。
> 4. **`-jN` 与 `-j1` 编自己产物不一致是既有缺陷**（v4.226 定位）：
>    同源码下 stage-2 用 `-jN`、stage-3 用 `-j1`，产物差 5 字节
>    （R8/R9 对调）。多线程构建**本身是确定性的**（连跑两次逐字节相同），
>    所以不是竞态，是两条路径之间分配器状态差异。任何改变 `_emit_ir`
>    活跃值集合的改动都可能把它顶到台面上 —— 见 `07-gaps.md` §7.30。

### 5.1 v5.58 新增缺口（性能线第二版输入）

> 本节只登记 v5.58 落地后**剩下**的形状缺口与复核入口；逐项实测数字见
> [`06-status.md`](06-status.md) 的「v5.58 性能线状态更新」与各报告，不在此重复。
> 排序 = 收益 / 成本：先 SIMD 广度，再标量 codegen，最后递归与展开器形状。

| 缺口 | v5.58 后现状 | 缺什么 / 影响 | 复核与前置 | 证据 |
|---|---|---|---|---|
| **自动向量化广度** | 整数归约三种写法（`acc += a[i]`、`acc += a[i]*k`、`k*a[i]`，字面量界定长 `[N]int`）+ 整数点积 `a[i]*b[i]` + **`vec[int]` 运行期上界归约**（v5.59，`while k < B { acc = acc + v.get(k)  k = k + 1 }`，B 是运行期值；`OP_AVXW`）；**v5.62 起 AArch64 也向量化**（AVXV/AVXW 走 NEON 2×64 位通道，AVXD 走 4 对/轮展开标量） | `vec[int]` 点积（运行期上界 + 两个句柄的无别名证明）、f64 归约/点积（结合律顺序问题）、AVX2 加宽 **未做**；A64 的 `vec[int]` 点积与 f64 是剩余项 | A64 侧发射器入口已放行（`ARCH_A64 + ELF target`），新增 NEON 编码器与 `_emit_ir_a64_avxv/avxw/avxd`；vec 点积要先解决运行期长度守卫与两个句柄的无别名证明 | `docs/reports/AUTOVEC-REPORT.md`、`docs/reports/AUTOVEC2-REPORT.md`、`docs/reports/AUTOVEC3-REPORT.md`、`docs/reports/AUTOVEC4-REPORT.md`「未覆盖」；`06-status.md` v5.58/v5.59 节 |
| **标量 codegen** | if-conversion v1 只覆盖窄形状；`b65` 已受益 | ① 归纳变量强度削减（`b23`/`b62`/`b79`）；② 常量除数零守卫消除（`b62` 剩余落点：每轮 `test/je/jmp`）；③ 内联 + 跨函数常量传播（`b57`，也是 `b3`/`b77` 递归差距的 C 侧手段）；④ 字符串运行时（`b5`/`b46`，C 用 libc `snprintf`/`strtoll`） | ② 要证明除数为 0 在前端已被拒绝（现只在常量折叠期拒绝）；③ 需 IR 拼接 + 变量重编号 + 冷热路径判定（v2.96 的 `no_inline` 教训：不要按溢出槽做启发式）；④ 是运行时库工程，不是单条 pass | `docs/reports/IFCONV-REPORT.md` §7；`docs/reports/PERF-BASELINE.md` §六；`docs/reports/BENCH-NORMALIZE-REPORT.md` §4.3 |
| **递归差距** | 朴素递归 `b3`/`b77` 归一化后暴露为 3.6× 档 | 每节点 3 次调用；报告归因是**调用约定/栈帧开销**（`docs/handoff/PERF-ROADMAP.md` 记"ABI/调用开销"），不是 C 侧 SIMD | 先做③内联；尾调用是候选但**未验证**（当前后端无 TCO，且要先证明"尾位置、无 defer/析构"） | `docs/reports/PERF-BASELINE.md`；`docs/reports/BENCH-NORMALIZE-REPORT.md` §3；`docs/handoff/PERF-ROADMAP.md` |
| **展开器形状** | 4× 展开 + 标量尾，只认字面量界 + 纯算术/局部赋值 | `b53_thread_sim` 的形参界循环不在形状内；无 `--no-unroll` 开关（A/B 对照与排障都要） | 形参界要先证明"循环内上界不变且非负"（与 `_nn_loop_induct` 的 `hi` 判据同源）；开关只是 CLI 贯通 | `docs/reports/UNROLL-REPORT.md` §2、`06-status.md` v5.58 节 |
| **if-conversion 广度** | 只认 `if c { x = a } else { x = b }`、无 else 保护增量、int 比较字面量 / bool 变量 | `&&` / `\|\|`、变量间比较、调用条件、`else if` 链、A64 **均不转换**；命中率低，`b62` 仍靠归纳变量。**副作用**：b35 的循环携带 `acc` 也被转 `CMOVC`，依赖链 1→2 拍，final 上约 2.0×（task-44 修复中/待复测） | 先把条件归一化成"可物化到标志位"的 `cmp`（来源只有比较/位测试），再扩目标值形状；A64 需 `csel/csinc` 发射；**循环携带值的 cmov 要先判收益**（b35 教训） | `docs/reports/IFCONV-REPORT.md` §2/§7；`docs/reports/PERF-V558-VERIFY.md` §3.1 |

### 5.2 v5.70 LICM-R5 新增缺口（工具链 / 语言，非性能线）

> 这三条是 LICM-R5 做靶子 B 时**踩到并逐条坐实**的既有毛病，都不是本轮引入的，
> 但每一条都直接增加了定位成本。详述见 [`reports/LICM-R5-REPORT.md`](reports/LICM-R5-REPORT.md) §8.3。

> **v5.72（R7-b）状态**：第 2 条（裸 `{}` 语句块）**已收口** —— v5.71 给了两侧同文
> 诊断（`line N: 本语言没有独立的 {} 语句块：…`）与 `02-language.md` §5.1 文档，
> 当时已登记进 `NEGATIVE_BOTH_SIDES`；v5.72 把它纳入 `check_parse_diag_prefix --strict`
> 的"已对齐出口不得漂移"判据（连同行号），并补了 3 个带列号的词法夹具钉住同类出口。
> 第 1、3 条维持 v5.70 的定性（未能复现 / 行为正确 + 使用规约），**未见新证据，不重新打开**。
> 本轮另修了一个更底层的门禁盲区：诊断出口的**前缀层数**口径 —— `norm()` 只剥一层，
> 把逐字相同的诊断判成不同文（`substr_utf8_cut` 因此从未登记）。详见
> [`reports/DIAG-NORMALIZE-R7.md`](reports/DIAG-NORMALIZE-R7.md) §2；改后
> `NEGATIVE_BOTH_SIDES` 46 → 55、`check_bad` 单侧分叉仍为 0。

| 缺口 | 现状与最小复现 | 影响 | 复核与前置 | 证据 |
|---|---|---|---|---|
| **`--trace` 的表达式实参渲染会丢** | `_tri("  AQ ic=", _is_cond_jump(ir.get(133).op))` 打出**空**；把同一个值先赋给局部变量、或把下标换成常量 110 再传，就正常。字面量实参（`_tri("  DBG NOBAR h=", h)`）**总是正常** | 只影响诊断可读性，**不影响产物**（`_tri` 只在 `_trace_on()` 时 `eprint`）—— 但它让"某条判据到底没命中还是没打印"无法区分，本轮为此多花 40 分钟 | 先复现到 `_tri` 的形参/调用约定（可能是 `eprint(str + int.to_str())` 的实参寄存器在嵌套调用里被踩）；修好后把 `docs/05-toolchain.md` 的 `--trace` 一节补一句"允许的实参形状" | `docs/reports/LICM-R5-REPORT.md` §8.3 第 1 条 |
| **语言不支持裸 `{}` 语句块，且文档未写** ✅ **v5.71 收口 / v5.72 加棘轮**（`{ let x = 1 }` 现在两侧同文报 `line N: 本语言没有独立的 {} 语句块：{ 只跟在 fn/if/else/while/for/match/arena 之后`，`02-language.md` §5.1 已写）；**修前**报 `qlmc: line N: 期望表达式`（在函数体中间）；另：`let` 的初值只接受字面量/简单表达式，声明顺序有位置依赖 | 写工具/夹具时容易踩，**且没有文档兜底** —— 只能靠试 | 二选一：① 在 `02-language.md` 的「语句」一节明写"没有块作用域，`{` 不作为语句起始"；② 真的支持块作用域（工作量另估） | `docs/reports/LICM-R5-REPORT.md` §8.3 第 2 条 |
| **新 write-out 的"未命中"判据会被静默吞掉** | 给优化期插的诊断（`_tri("  DBG NOBAR h=", h)`、`HOIST mov`）如果落在 `continue` 之后、或整个块被编成"永不执行"，编译器**不报错、不告警**，`--trace` 一片空白，看起来与"判据没命中"完全一样 | 与上一条叠加时**没有任何可观测信号**：本轮两次把诊断插在死位置，各浪费一轮 6 分钟的构建 + 试跑 | 给优化期诊断加弱断言：`--check-opt` 下统计"本编译单元每条 `_tri` 标签至少打印一次"，未打印记 WARN（不是 FAIL，避免误伤条件分支）；或者固化到 review 清单："写新命中判据必须配一个正向夹具，夹具必须让该诊断出现" | `docs/reports/LICM-R5-REPORT.md` §8.3 第 3 条 |

## 6. 优先级

> **v3.00 里程碑（2026-10-29）**：2.x 线 v2.01–v2.99 收口。下列 P0 五项在 2.x 线内
> 已全部落地（TLS 锚与曲线见 v2.97/v2.99，路由/静态文件/MIME 见 v2.10/v2.67/v2.69，
> gzip/zlib 见 v1.32），2.x 的整体复盘见 [`versions/v3.00/REPORT.md`](versions/v3.00/REPORT.md)。
> 本节保留原始排序，作为 v3.x 的起点。

### P0 —— 让"一个真实服务能上线"

1. ~~TLS：根证书库 + P-384/SHA-384~~ ✅ **v2.97 / v2.99**（`std/x509roots` +
   `std/p384` + RSA-SHA384；根库自验证 11/12，唯一剩余是 Certum 的 SHA-1 自签）
2. ~~HTTP 客户端 + DNS~~ ✅ v1.50 客户端 + **v3.03 Linux DNS**（`std/net/dns`，自研 A 记录解析器）
3. ~~路由 / 静态文件 / MIME 最小层~~ ✅ v2.10 / v1.67 / v1.69
4. ~~`result` 允许 struct 载荷~~（✅ v1.38）+ 库层错误对象批量改造（**未做**）
5. ~~多 member gzip + zlib 容器解码~~ ✅ v1.32

> v1.19 已完成原本的 P0 第 1 项（gzip 解码），并把 `std/math`、`std/hex`、
> 日志级别过滤一并补上；v1.20 补上 TLS 的最后一块密码学零件 X25519。

### P1 —— 让"语言能撑住中型程序"

1. ~~泛型推导 + 多类型参数（`f[int]` → 能推就推）~~ ✅ v1.36：多参 + 调用点推导
2. ~~命名空间 / 模块系统~~ ✅ v1.99（可见性 v1.43 / 限定语法 v1.44 /
   跨模块同名声明 + 模块版本 v1.99，见 §1）
3. ~~`map[str]Struct`~~ ✅ **早就做了**（v1.41，见 §1 那一行）：值槽按 agg 布局
   N 字，`set` 拷入 / `get` 拷出。夹具 `tests/t86_mapstruct.qma`（5 组：
   `map[str]Struct` 的 set/get/has/覆盖写/拷出即副本、40 条逼出 rehash、
   `map[int]Struct`、`map[str]Enum` + match 解构、`map[str]int` 标量）。
   **v3.20 复核时这条还挂在 P1 里，是文档滞后**——`vec[map]` 那条 v1.37 打了
   删除线，`map[str]Struct` 却没打
4. ~~函数值放宽：8 参、允许 struct 实参~~ ✅ **早就做了**（v1.42，见 §1）：
   `callr` 8 参 + struct/slice 实参。**v3.20 探针实测三项全过**：
   8 参间接调用（`f8(1..8)` → `87654321`）、struct 实参直接调用、struct 实参
   经函数值间接调用。**同样是文档滞后**
5. ~~`defer` / `Drop`~~（✅ v1.48 / v1.93：资源生命周期进语法）
6. ~~UDP v6~~ ✅ **v3.20**（`udp_open6`/`udp_bind6`/`udp_sendto6`/
   `udp_recvfrom6{,_to}` + `std/net/udp6`，`::1` 回环实测通过）/
   ~~reactor 双栈~~ ✅ **v3.21**（`WSASocketW(23)` + `IPV6_V6ONLY=0` +
   28B `sockaddr_in6`，同一端口 v4/v6 都回 200；夹具
   `tests/reactor_dualstack_test.py` 对旧代码是红的）
   —— **仍缺**：UDP 源地址丢弃（无 `udp_recvfrom6_from`）；
   无 zone id（`%eth0`）；`SO_REUSEPORT` 多 acceptor（`[net] reuse_port` 声明未用）
7. ~~包管理 registry + 发布~~ ✅ v1.99（~~semver 区间~~ v1.45 → registry/发布/传递依赖）
8. 自举主线：函数体 parser 收敛（当前分叉数见 `06-status.md` §1 的
   「函数体 dump 对拍」行）—— **仍缺**，stage-1 的 body parser 不支持
   `defer` / f64 形态 / 泛型 / interface 等，分叉数随新增源文件增长

> **v3.20 复核**：P1 的 8 条里 **4 条早已完成**（第 1/2/3/4/5/7 打删除线，
> 其中 3 与 4 是本次才补的删除线）。真正的剩余只有 **UDP v6 / reactor 双栈**
> 与**自举 body parser**。教训：**能力表里的"未做"要定期对着夹具复核** ——
> 实现做了而条目没划掉，与"文档说做了其实没做"一样会误导排期，
> 只是方向相反。

### P2 —— 生态

1. ~~宏 / 反射~~ ✅ v1.96：派生宏（struct + enum）/ 通用 token 宏 / 编译期与运行时反射全部落地（§1）
2. ~~所有权/借用检查扩到视图~~ ✅ v1.84（切片/str 的生命周期与写别名；vec/map/chan 仍是句柄语义，不做线性检查）
3. ~~FFI：PE 导入表已有白名单机制，推广到"用户声明库 + 符号白名单"~~ ✅ v1.87
   （`@ffi("dll"[, "Sym"])`，任意 DLL + 符号名；剩余 **变参**、**按值结构体**、
   **通用回调 thunk** 三项 —— 注意 qlmc 的**整数 1–2 参回调**已经可用并被
   `s109`–`s111` 钉住，stage-0 的回调 ABI 则不兼容，见 §1 该行与 §7.68）
4. ~~DWARF~~ ✅ v1.80 → ~~LSP~~ ✅ v1.91 → ~~文档生成~~ ✅ v1.92 → PDB（可选，需 MSVC 链路验证）
   → 增量索引（大文件 100 ms 级，见 `06-status.md` §3.10）
5. 自举 **9/9**（目标）+ 三轮固定点闭环
6. macOS Mach-O + kqueue、wasm

## 7. 历史：已修掉的问题

### 7.1 文档债（2026-10-21 / 2026-10-22）

2026-10-21 的审计发现文档比代码落后 2–3 个版本，其中三条被外部评估引用为"能力缺失"，
实测均不成立（`import` 扁平合并已实装、`vec[Struct]` 可用、`str` 已是长度前缀 ABI）。

2026-10-22 的第二次审计发现同类问题再次发生（版本号停在 v1.10、回归数四份文档四个值、
`vec[vec[T]]` 在三份文档里仍写"不支持"），因此做了文档重构：

- 全部文档收敛到 `docs/`，规则见 [`00-convention.md`](00-convention.md)；
- **数字只在 `06-status.md` 与 `versions/*/CHANGELOG.md` 出现**，由门禁强制；
- 每次任务提交建 `versions/vX.Y.Z/CHANGELOG.md`。

结论没变：**文档债本身就是缺陷**——它让评估者系统性低估项目，也让新写的库绕远路。

### 7.2 编译器缺陷（2026-10-22 v1.19）

| 缺陷 | 症状 | 根因 | 回归 |
|---|---|---|---|
| 浮点比较整型化 | `if -2.0 > -1.0` 成立、`while x > 0.0` 对负数判反 | `branch()` 对比较表达式直接发 `jcc`，没检查操作数是否浮点；IEEE754 负数的位模式在整数序下相反 | `tests/t64_math.qma` |
| `to_str(INT64_MIN)` 输出乱码 | `(1<<63).to_str()` 得到 20 个垃圾字符 | `__str_from_i64` 先 `neg v, v`，而 `-(-2^63)` 溢出回自身；随后 `mod/div` 拿到负数，写出的字节不是数字 | `tests/t76_codec.qma`（含 INT64_MIN 断言） |

表达式位置（`let c = a > b`）一直是对的——它走 `arith()` 的 `fcmpset` 分支。
只有条件位置（`if` / `while`）漏了浮点分流，属于"两条路径实现不一致"的典型。

### 7.3 ✅ 已修（v3.31 复核）：64 位立即数（≥2^63）的 `and`

v1.29 写 `__memchr` 的 SWAR 时踩到：`and rd, imm` 里 imm 取 `-2^63`（即 `0x8000000000000000`），
实测结果不对；换成 `>>7 & 0x0101…`（同一个掩码效果）就正确。已确认**不是**值语义问题——
`assert((neg & sh) == sh)` 用寄存器操作数时通过。所以问题在"立即数 > 32 位时走 `fetch(SCRATCH, imm)`
→ `alu_rr`"这条路径上，怀疑 SCRATCH 与某条活跃 vreg 冲突或 imm64 物化截断。

- 影响面：所有"大常量位运算"（掩码/魔数）都可能静默算错；当前库层已全部避开。
- 复现骨架：`tests/t76_codec.qma` 之外的独立用例尚未加（需要 IR 级注入）。
- 下一步：`--dump-ir` 对照 + `QLM_SKIP_PASSES` 二分，定位是发射层还是分配器。

### 7.4 ✅ 已不可复现（v3.81 复核）：AES 直接写在 main 里曾被误编译

**v3.81 复核结论：已修，但没定位到是哪个版本修的。**

按原记录重建复现件（FIPS-197 C.1 向量：key = `000102…0f`、
pt = `00112233445566778899aabbccddeeff`），三种编译方式结果**全部正确**：

| 编译方式 | 结果 |
|---|---|
| stage-0（默认优化） | ✅ `69c4e0d86a7b0430d8cdb78070b4c55a` |
| stage-0 `--no-opt` | ✅ 同上 |
| qlmc | ✅ 同上 |

**又做了两项加强验证**：

1. **直接调用 vs 包一层包装**：两者结果完全相同（原记录说"包一层就正确"，
   现在两条路都对）。
2. **pass 级扫描**：把优化器的 **19 个 pass 逐个 `QLM_SKIP_PASSES` 跳过**，
   每次重编 + 重跑，AES 结果全部正确 —— **没有任何单个 pass 是缺陷来源**。
   这排除了"某个 pass 引入坏变换"这个假设。

也加了高寄存器压力变体（8 个活跃变量 + AES 调用），结果同样正确。

**为什么记"已不可复现"而不是"已修"**：v1.31 之后有 v2.59（LICM 默认开启，
挖出两个潜伏 bug）、v3.31（64 位立即数 `and`）等多轮优化器修复，
但没有任何一版的记录明确说"修了 §7.4"。所以只能说**当前版本不复现**，
不能说"定位并修掉了根因"。

**回归覆盖**：`tests/t48_aes.qma`（两条路径都包一层调用）与
`tests/t73_ghash.qma` 都在主回归里，AES/GHASH 的正确性有持续保障。

---

#### 原始记录（v1.31 发现时，留作背景）

v1.31 写 AES-NI 时顺手发现的**既有**误编译（与 AES-NI 无关，v1.30 及以前同样存在）：

```quelmara
// build/_aes_sw.qma：FIPS-197 C.1 向量
let rk = mem_alloc(176)
aes128_expand(key, rk)
let out1 = mem_alloc(16)
_aes128_encrypt_block_fast(pt, out1, rk)     // 直接调用
print(hex_encode(mem_str(out1, 16)))
// 期望 69c4e0d86a7b0430d8cdb78070b4c55a
// 实测 69c4e0d86a7b0430d8cdb78070b4c500   ← 最后一个字节丢了
```

- **不是值语义问题**：同一个函数包一层包装函数调用就完全正确；`--no-opt` 也正确。
  所以是优化后（内联 / 分配器）在特定寄存器压力下的误编译，症状是**最后一个
  `mem_store8` 丢失**。
- **产品路径未受影响**：`_ctr_xor` 里的调用形状是对的，RFC 8448 逐字节、GCM
  NIST 向量、真实 TLS 全过（`tests/t48_aes.qma` 现在把两条路径都包一层调用纳入回归）。
- 复现件：`build/_aes_sw.qma`（未入库，因为它是"必失败"件；要入库得做成负向夹具）。
- 下一步：`QLM_SKIP_PASSES` 二分（先排 inline，再排 copy_prop），对照 `--no-opt` 的
  寄存器分配差异。**这类"少写一个字节"的 bug 比崩溃危险**，值得单独一轮。

### 7.5 ✅ 已不可复现（v3.81 复核）：多一条 xmm 指令就改变结果

**v3.81 复核结论：与 §7.4 同一轮验证，当前不复现。**

`tests/t73_ghash.qma` 通过；`tests/t48_aes.qma` 通过（含 GCM 路径，
`_gmul_ni` 就是 §7.5 当初出问题的地方）。19 个 pass 逐个跳过的扫描里，
GHASH/AES 结果全部正确。

与 §7.4 一样，只能说**当前版本不复现**，没有定位到具体是哪一版修的 ——
中间隔了 v2.59（LICM 默认开启）等多轮优化器修复。

---

#### 原始记录（v1.33 发现时，留作背景）

v1.33 写 GHASH 时想用 `pxor xmm7, xmm7` 清零溢出累加器，单独写探针是对的
（全 0），放进 `_gmul_ni` 之后 GHASH 结果全错；换回"内存零块 + load"就正确。

**已排除"优化器删指令"这个假设**：`--dump-ir` 显示 `('xmm_pxor', -8, -8)`
完整保留在 IR 里，DCE 也不会删（它要求 `defs` 非空，无结果指令本来就跳过），
CSE 的 `_cse_key` 对 xmm 族返回 `None`（不参与）。

结论：和 §7.4 是同一类问题——**指令数变一条，寄存器分配/溢出决策就变，
把某个潜在的发射层缺陷暴露出来**。这类 bug 的共同特征是"改动与症状无关"。

- 现状：库层绕开（用 mem_zero + load 清零），功能正确，代价 1–2 条指令。
- 下一步：和 §7.4 合并成一轮"分配器正确性"专项——先用 `QLM_SKIP_PASSES`
  二分定位到具体 pass，再对照 `--no-opt` 的分配结果。

#### 2026-11-02 新证据（v3.79）：聚合比较也会被布局影响

`tests/selfhost/s43_boolprint.qma` 最初包含聚合 `==` 用例，结果**只有
第 21 行输出错**（`p1 == p3` 打成 `true`，应为 `false`）。逐步排查确认：

| 观察 | 结论 |
|---|---|
| 把同样的聚合代码单独写成 `ag5.qma` | ✅ 正确（`true false`） |
| `diff` 去掉注释后 s43 与 ag5 代码**完全相同** | 差异不在源码语义 |
| `irdump` 两版 IR 结构**完全相同**，只差帧槽号 | 差异在寄存器/槽分配 |
| 在 s43 里加一条 `print(p1.x)` | ✅ 变正确 |
| 换注释文字（保持行数） | 结果不变（说明不是行号） |

**这是同一类问题的第二个实例**，而且这次能稳定复现（不依赖 xmm）：
`mem_cmp` 的两个基址参数在某些分配结果下会变成同一个地址。

当时给两个基址补了 `_pin`（生成变量而非临时值），单测正确；
但 s43 原样仍错 —— 说明还有别的路径会复用那两个值。

**复现命令**（本机）：

```bash
python tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o /tmp/qlmc.exe
rm -rf .qlmcache && wine /tmp/qlmc.exe build tests/selfhost/s43_boolprint.qma -o /tmp/x.exe
wine /tmp/x.exe | sed -n '21p'    # 期望 false
```

（把聚合用例加回 `s43_boolprint` 的 `[9]` 段即可复现。）

**这条比 §7.4/§7.5 更好查**：它不依赖浮点/xmm，产物是纯整数地址比较，
可以在 `--irdump` 里直接对照 `ADDRV` / `ARG` 的 vreg 号与 `vloc`。

#### 2026-11-02 复核：**这一条已随 v3.79 的 `_pin` 修复一起解决**

上一段写的"单测正确但 s43 原样仍错"，是因为当时验证用的是**改过 `_pin`
之前**的二进制。v3.79 提交后重测：

| 用例 | 结果 |
|---|---|
| `git show 7a1f308:tests/selfhost/s43_boolprint.qma`（原始复现文件） | ✅ `true false` |
| 手工重建的 s43 完整版 | ✅ `true false` |
| 加压用例（8 个标量变量 + 2 组 struct 比较 + `&&`/`\|\|` 混排） | ✅ 全部正确 |

**结论**：根因就是两个基址临时值没 `_pin` —— 分配器把 `ra` 与后续临时值
复用了同一寄存器，`ARG ra` 于是传了 `la`。补 `_pin` 后不再复现。

**所以 §7.5 仍然只剩原来那条**（`pxor xmm7` 的 xmm 布局敏感，v1.33 发现），
本段记录的聚合比较实例**不是**独立缺陷，已收。

### 7.6 ✅ 已修（v3.78 qlmc / 2026-12-15 stage-0）：聚合的 `==` 走结构比较

**收口版本 v3.78（仅 qlmc 侧）**。`_emit_bin` 里在比较分支之前插入聚合
分支：取两侧区域基址（`OP_ADDRV`）→ 按 `_ty_size` 调运行库 `mem_cmp` →
判差值为 0（`setcc`）。`_lower_cond` 也要改 —— `if p1 == p2 { ... }` 走
那条路径，原来对非 str 一律 `OP_JCMP`（比地址）。

**stage-0 侧（2026-12-15 收口）**：此前 stage-0 的 `p1 == p2` 同样输出
`false`、`p == p` 输出 `true`（后者只因同一变量同槽），所以 `s42_aggeq`
一直**不能**做差分用例。本轮在 `tools/stage0/qlm_native.py` 按 qlmc 同一
窄口径补齐（`_agg_eq`）：同类型 struct/enum、同长度同元素类别的定长数组、
切片 → `call __memcmp(a, b, size)` + `cmpset e/ne`；`arith`（表达式）与
`branch`（if/while/assert 条件）**两条路径都接**（历史上 str/f64 都踩过
只修一条的坑）。未初始化防护：`lower_struct_lit` / `lower_enum_lit` 对
未给出的字段 / 未用的枚举载荷字显式清零（C 后端复合字面量本来就是零填充）。
`tests/selfhost/s42_aggeq.qma` 因此升级为**真差分用例**（`tests/qlmc_test.py`
CASES 2 元组），并补了定长数组 / 切片 / 无载荷枚举重复构造三类形态。

**验证**（`docs/reports/STAGE0-AGGEQ-REPORT.md`）：`diff_sweep` 四格全 same（PE/ELF 各
两格，rc0、stdout 逐字节相同）；stage-0 两侧均输出 `s42_aggeq ok`；
`qlmc_test` 全量 0 FAIL；`check_cases` 缺口 104→103。

**验证**：15 条 assert 全过；差分 45/45；irdiff 121/121；覆盖率 69/69。

**未做 / 边界**：聚合的 `<` / `>`（没有自然定义，两侧仍按地址比较）；
closure / 接口这类"伪聚合"不在本轮窄口径内（仍按地址比较）；嵌套聚合
字段在 qlmc 侧不支持（另一个缺口）。

**同源缺陷（qlmc 侧，已修）**：上面的解释器侧清零只修了 stage-0；qlmc 的
聚合字面量当时仍只写**给出的**字段、无载荷 enum 只写 tag，帧槽不保证为零
—— 缺省字段读到的是栈上残留。PE（wine）实测：在 `s42_aggeq` 的上下文里
`let q1 = Q { a: 7 }` 两个副本的 `b` 分别是 `8064` / `639`，于是
`q1 == q2` 为 `false`；ELF 干净栈上碰巧为 0，所以此前一直没暴露。最小
复现：`struct Q { a: int, b: int, c: int }` + 前面先构造若干聚合把帧槽垫高，
再 `let q1 = Q { a: 7 }; let q2 = Q { a: 7 };` → `print(q1.b)` 非 0。

修法（`bootstrap/qlmc/qlmc.qma` 的 `_lower_into_agg`）：`E_STRUCTLIT` 在
编译期扫一遍 nx 链，对**没出现**的字段发 `OP_ADDRF` + `OP_STORE 0`（共享
一个零常量与一个基址，不重复发 IR）；`E_ENUMCTOR` 在 `nd.c < 0`（无载荷
变体）时把载荷字 `[base+8]` 置 0。**失败方向安全**：字段全部给满的字面量
零额外 IR / 零额外 vreg —— 76 项 bench 的 ELF 产物修前修后逐字节相同
（性能门禁结论沿用）。qlmc 源码自身有 4 处 `P { ... }` 部分字面量
（`_prescan_imports` / `_prescan_consts` / `parse` / `_chk_all_bound_bodies`），
所以"旧编译器编新源"与"新编译器编新源"的产物不同，冻结编译器取**不动点
后**的产物（`n3 == n4`）。回归：`tests/aggeq_defaults.qma`（先垫高帧槽再
构造部分字段字面量 / 无载荷 enum，assert 缺省字段 == 0 且 `==` 为 true）与
`s42_aggeq` 的 [8] 段，PE/ELF 两形态、stage-0 与 qlmc 两侧逐字节一致；
证据见 `docs/reports/QLMC-AGGZERO-REPORT.md`。

---

#### 原始记录（v1.61 发现时，留作背景）

写类型约束时为了确定 `Eq` 的口径实测到的**既有**缺陷（与约束功能无关，v1.60 及以前同样存在）：

```quelmara
enum Color { Red, Green }
let a = Color.Red
print((a == a).to_str())        // 期望 true，实测 false
struct P { x: int }
print((P { x: 1 } == P { x: 1 }).to_str())   // 实测 false
```

- 根因：聚合值在 `arith()` 里走整数 `cmpset`，比较的是聚合的**地址**（栈槽不同 →
  永远不等）。
- **`str` 的有序比较 v1.66 已修**：运行时新增 `__str_cmp`（字节字典序；长度前缀让
  "公共前缀 + 长度差"这条尾巴常数时间），`arith()` 与 `branch()` **两条路径都接了**，
  `Ord` 因此覆盖 `str`。回归：`tests/t105_strorder.qma`（表达式 / if / while 三条路径，
  外加前缀、空串、≥0x80 字节）。
- 影响面（仍未修的部分）：聚合判等在语言层**没有正确实现**，库层一律按字段/变体手写；
  泛型模板里会被约束检查拦下（`Eq` 不含聚合），不会静默错。
- 回归：`tests/bad/bound_enum_eq.qma`（负向，钉住"enum 不满足 Eq"）。
- 下一步：在 Lower 给聚合比较发结构比较（按字段宽度展开），或明确禁止聚合 `==`
  并给"按字段比较"的内建。改动面不小，单开一版。

### 7.7 已修（v1.65）：enum 的 `f64` 载荷与 `match` 的浮点结果

写泛型 enum 的方法时实测到的**既有**缺陷（与泛型无关）：

```quelmara
enum Num { I(v: int), F(v: f64) }
let a = Num.F(v: 1.5)
match a { Num.F(v) => print(v.to_str()) ... }    // 实测 4609434218613702656（位模式）
```

- 根因（两处，同一类"漏传标记"）：① `lower_match` 绑定载荷时只给 `str`/`bool`
  打标记，f64 载荷按字搬运后**丢了浮点标记**；② `match` 作表达式时结果 vreg
  只继承 `str`/`bool` 标记，同样漏了浮点。
- 修法：两处各补一次 `_mark_float`（载荷按字段声明类型，结果按臂表达式的浮点宽度）。
- 回归：`tests/t103_generic_enum.qma` 的 `Opt[f64]` 用例（`to_str` 与 `* 2.0`）。
- 顺带修：`box_iface` 取宽度改用 `agg_size`，枚举从此能装箱成接口值
  （`let s: Show = some_enum` 以前直接报"未声明的结构体"）——
  回归在 `tests/t104_generic_enum_impl.qma` 的动态派发段。

### 7.8 ✅ 已修（v3.80）：第 7 个参数是 `str` 且函数被调用两次

**收口版本 v3.80**。真因：`_emit_call_args` 里**栈实参与寄存器实参的写入
顺序反了** —— 先把前 6 个实参搬进 `ARG_REGS`，再写栈实参。而栈实参的值
可能正住在某个 `ARG_REGS` 里，被覆盖后读到别人的值。

修法：把 `sub rsp` + 存栈提到 `parallel_move` 之前（`sub rsp` 不影响 `rbp`
相对寻址，先开栈区不会让任何实参取值失效）。

**这与 qlmc 里 `_emit_call_args` 的注释是同一条教训**（v2.33 实测
`ReadFile(h, buf, sz, got, 0)` 的第 5 个实参被写成了 sz）—— qlmc 早就写对了，
stage-0 一直没改。

**为什么藏了这么久**：单次调用时编译器恰好没把那个 `str` 放进 `ARG_REGS`，
所以看起来"一次正常"。而且 v1.70 记录的症状（静默不执行、退出码 0）在
v3.80 已退化成 page fault —— 同一个缺陷，寄存器分配变了，崩法不同。

**验证**：`s7` 调两次由 page fault 变 `x1` / `y7`；差分夹具
`tests/selfhost/s44_wideargs.qma` 与 qlmc 逐字节一致（8 行，覆盖 6 种形态）；
差分 46/46；irdiff 121/121。

---

#### 原始记录（v1.70 发现时，留作背景）

写 `std/cookie` 时撞到的**既有**代码生成缺陷（与 cookie 无关，最小复现如下）：

```quelmara
fn s7(a: int, b: int, c: int, d: int, e: int, f: int, s: str) -> str {
    return s + a.to_str()
}
fn main() {
    print(s7(1, 2, 3, 4, 5, 6, "x"))   // 只调一次：正常输出 x1
    print(s7(7, 8, 9, 10, 11, 12, "y")) // 调两次：整段程序无任何输出、退出码 0
}
```

- 触发条件（已二分）：**参数个数 = 7 且第 7 个是 `str`**（栈上传参的指针），
  且该函数被调用 **≥2 次**。7 个 int 参数、8 个 int 参数、5 个参数都正常。
- 症状：不是崩溃、不是报错——整段 `main` 一行都不输出，退出码 0（静默丢代码）。
- 影响面：任何"参数多于 6 个、最后一个是字符串"的 API 都不能调两次。
  `std/cookie` 因此把 `cookie_set` 设计成 5 参 + 属性串（`cookie_attrs`）。
- 下一步：`--dump-ir` 对照单次/两次调用的差异，重点看栈传参的 `push`/`pop` 与
  调用点栈平衡；大概率是调用点未恢复栈偏移（与 §7.4/§7.5 的分配器布局敏感同源）。

### 7.9 ✅ 已修（v3.31 复核）：结构体字面量里直接调用函数 → "未定义函数"（v1.72 发现）

写 `std/multipart` 时撞到的 Lower 缺陷（最小复现）：

```quelmara
struct P { a: str, b: str }
fn helper(x: str) -> str { return x + "!" }
fn build(x: str) -> P {
    return P { a: helper(x), b: "lit" }     // SyntaxError: 未定义函数 helper
}
```

- 绕开：先落到局部变量再进字面量（`let v = helper(x)` 然后 `P { a: v }`），已验证可用。
- 影响面：任何"字面量字段值来自函数调用"的写法（很常见的构造器风格）。
- 下一步：看 `lower_struct_lit` 里 `self.fns_ast` 的可见性——大概率是字面量降级时
  函数表还没填充（或用了另一份作用域）。改动在 `qlm_native.py`。

### 7.10 已修（v1.96）：`to_float(str)` 返回垃圾值（v1.77 发现）

写 `@derive(Json)` 的 f64 字段解码时撞到——语言里**没有** str→浮点的解析原语，
而 `to_float` 看起来像：

```quelmara
let g = to_float("2.25")
print(g.to_str())        // 实测 1.407002e+14（不是 2.25）
```

- 现状：`to_float` 在自研后端只接受数值实参；传 `str` 时把**指针**当位模式转，
  得到的是地址量级的值，不报错、不崩——典型静默错。
- 影响面（**修复前**）：`@derive(Json)` 对 `f64`/`f32` 字段显式 fail-fast，
  JSON 里的浮点只能取 `json_num_raw` 原文本。当时为此留了负向用例
  `tests/bad/derive_f64.qma`；**该用例已随 v1.96 删除**——现在
  `@derive(Json) struct M { x: f64 }` 能正常编出 `{"x":1.5}`，留着它就变成
  "该失败的却编过了"。同批删掉的还有 `tests/bad/derive_enum.qma` 与
  `tests/bad/refl_dynidx.qma`（enum 派生、运行时反射下标也在 v1.96 落地）。
- **v1.96 已修**（两步都做了）：
  1. **止血**：`to_float(str)` / `to_f32(str)` 在编译期直接拒绝（自研后端与 C 后端
     各一处），报错信息指向替代方案，不再静默把指针当数值转；
  2. **补解析器**：`std/f64` 的 `f64_parse(s)` 做真正的十进制解析（符号 / 小数点 /
     指数 / 两端空白；`inf` / `nan` / 十六进制一律拒绝）。舍入口径见该文件头：
     ≤15 位有效数字且 |指数| ≤ 22 走 Clinger 快路径（正确舍入），其余可能差 1–2 ULP。
     反向的 `f64_repr(x)` 给最短往返文本（精确十进制展开 + 回读验证），
     `@derive(Json)` 的 `f64` 字段用的就是这两个。
- 回归：`tests/t123_derive_enum.qma`（f64 字段往返 / 精度）、`tests/bad/derive_f32.qma`；
  负向 `to_float(str)` 的形态由 `tests/bad/` 之外的编译器检查保证（见 §7.10 上方代码）。

### 7.11 ✅ 已修（v3.32）：非 UTF-8 源文件抛 `UnicodeDecodeError`（v1.83 fuzz 发现）

写模糊测试时撞到的**既有**问题（与 fuzz 无关，任何 `quelmara build` 都一样）：

```bash
# 一个 GBK 编码的源文件（或任何非 UTF-8 字节）
python tools/stage0/qlm_cli.py build gbk.qma --target win
# 实测：Python 回溯 UnicodeDecodeError: 'utf-8' codec can't decode byte 0xe5 ...
```

**四个问题叠在一起**：没有文件名（多文件构建时不知道是哪个）、
没有行号（`position 45` 是字节偏移不是行列）、不是 `SyntaxError`
（CLI 只捕这个）、没有可操作建议。

根因：`qlm.py` 的 `parse_file()` / `_consts_of()` 用
`open(path, encoding="utf-8")` 直接读，解码异常没转成项目统一的 fail-fast。

**v3.32 修法**：加 `read_source(path)`，两处读点都换过去。它做三件事：

1. 解码失败 -> `SyntaxError`，带文件名与 `行:列`
   （用出错字节之前的内容算，不解码整段）；
2. 剥掉 UTF-8 BOM（否则词法器报"非法字符 '\ufeff'"，用户看不出 BOM 在哪）；
3. 给出可操作建议（GBK/ANSI 保存、UTF-16）。

同时在 `qlm_cli.main()` 加统一诊断出口 —— 以前**单源构建**路径不捕
`SyntaxError`，用户看到整段 traceback；而**多源并行**路径（`_build_unit`）
反而捕得干净。"单源比多源难读"没有任何道理。现在只捕 `SyntaxError`
（语言层错误，预期内），其它异常仍带 traceback 抛出。

实测输出：

```
[qlm] 编译错误：bad.qma:3:4: 源文件不是合法的 UTF-8（字节 0xff 无法解码）。
常见原因：编辑器按 GBK/ANSI 保存，或存成了 UTF-16。请转成 UTF-8（无 BOM）。
```

夹具 `tests/encoding_diag_test.py`（6 项），已挂进 `run_win_tests.py`。

**仍遗留**：其它入口（`tokfmt` / `qlm_doc` / `qlm_dbg` / `qlm_dbinfo` /
`qlm_lsp`）仍是裸 `open(..., encoding="utf-8")`。它们不是编译主路径，
用户遇到编码问题的概率低得多；要统一收口属于清理工作，不影响正确性。

**fuzz 分类器**（`qlm_fuzz.py` 把 `UnicodeDecodeError` 归到 `bug`、
变异器只改 ASCII 字节避开它）现在可以放宽了 —— 编码错误已经单列为
`SyntaxError`，不会再被当成编译器崩溃。本版未动 fuzz，留待后续。

### 7.12 已修（v1.102）：void 函数里的空 `return` 污染进程退出码

写 `std/kv` 的夹具时撞到的**既有**缺陷（与持久化无关，v1.100 及以前同样存在）：

```quelmara
fn main() {
    let a = 1
    if a == 1 {
        print("in if")
        return
    }
}
// 实测：打印 in if，但**退出码 1**（期望 0）
```

- 根因：`main` 是 void 函数，入口 `gen_entry` 把 **RAX** 当 `ExitProcess` 的参数；
  而 `return` 无值那条路径发的是 `ret None`（不动 RAX），于是进程带着上一次
  比较/算术的残留值退出。函数体末尾的**兜底返回**早就写的是 `ret 0`，只有显式
  `return` 漏了——又一处「两条路径实现不一致」。
- 修法：`Lower._stmt` 的 `return` 分支在 `fn_ret == ("named", "void")` 时发
  `ret ("imm", 0)`。**不是**在入口清零 RAX——那样 `fn main() -> int` 的退出码
  语义就没了。
- 影响面：任何「main 里早退」的程序（`if 参数不对 { print(用法); return }` 是最常见写法）
  在脚本/CI 里都会被判成失败；库函数早退不受影响（调用方不看 RAX），
  但同一个缺陷在「把 void 函数返回值当值用」的路径上也会露出。
- 回归：`tests/t128_mainret.qma`（if / while / 被调 void 函数三条早退路径），
  由 `run_win_tests.py` 的 `case_output` 检查**退出码 0**——只测输出测不出来。

### 7.13 ✅ 已修（v3.26）：标准库 6 个模块外部一个函数都调不到

v2.01 审计发现、v2.08 只修了一部分，其余一直挂到 v3.26。重新跑完整审计
（70 个模块逐个 import + 构建）后三类问题都收了。

**A. 两个模块连解析都过不去**

| 文件 | 症状 | 原因 |
|---|---|---|
| `std/sse.qma:133` | `期望 NAME，得到 'rc'` | `let rc = h(fd)` —— `rc` 是**关键字**（`rc[T]`） |
| `std/ws.qma:180`（另 373/401 同） | 同上 | 同上 |

`std/http.qma:243` 早就留了注释"`rc` 是关键字，别用作变量名"，但 sse/ws
的作者没看到。改名 `rc` → `hr`（共 5 处）。

**B. 六个模块 0 个 `pub` 导出**

`std/core`(4) / `std/gen`(9) / `std/serialize`(10) / `std/sse`(14) /
`std/time`(2) / `std/ws`(11) —— 全部补 `pub`，并补 `///` 文档
（`doc --missing` 门禁要求）。

`std/gen` 是泛型库（`fn gen_min[T: Ord](a: T, b: T) -> T`），普通正则匹配
不到 `[` 前面的部分，批量脚本要单独处理。

**C. 跨模块调了非 pub 函数**

`std/ws` 握手要 `b64_encode(sha1_str(key + WS_GUID), 20)` —— 要的是
**原始 20 字节摘要**，而 `std/sha1` 只导出 `sha1_hex`（40 位十六进制）。
给 `sha1_str` 加 `pub`。

**结果**

| 项 | 前 | 后 |
|---|---|---|
| 能编译的模块 | 68 / 70 | **70 / 70** |
| 有 pub 导出的模块 | 64 / 70 | **70 / 70** |
| 公开函数总数 | 584 | **635** |

**门禁**：`tools/dev/check_std_import.py`（已挂进 `run_win_tests.py`）。
判据两条：① 能否单独 import 并构建；② **有顶层函数却一个 `pub` 都没有**。

第二条是关键 —— v2.01 那次审计只看了"能不能构建"，所以 `ws`/`sse` 那种
"能编译但全私有"的情况一直没被抓住。**能编译 ≠ 能用**。

**顺带修掉**：起服务前调 `ws_accepted()` / `sse_accepted()` 会
`0xC0000005`（`_wst()` 读 `static_word(0)` 得 0，再传给 `conn_accepted(0)`
解引用空指针）。改成惰性建空状态块。

**教训（写进流程）**：`tests/lsp_test.py` 原先把 `std/sse.qma` / `std/ws.qma`
当作"解析失败"的负向样本 —— 修好它们反而打红回归。**别拿真实缺陷当测试
前提**，负向样本要现场构造。

**v3.27 后续：能编译之后还得真跑一遍**

v3.26 只证明了"能编译、能 import"。写端到端夹具（Python 手写客户端走
完整 RFC 6455 / SSE 协议）立刻抓到 `std/ws` 的 opcode 丢失：
`_frames` 里文本帧与二进制帧合并分派，回调签名 `fn(fd, data)` 里没有
opcode，用户拿到消息分不清类型 —— 发二进制帧回来的是文本帧。

修法是加 `ws_last_op()`（不动回调签名，否则现有代码全编译失败）。
夹具 `tests/ws_e2e_test.py`（7 项）/ `tests/sse_e2e_test.py`（8 项）。

**仍遗留**：`std/ws` 的分片（continuation frame）没有端到端用例。
代码路径存在（`WS_OP_CONT` 分支，v3.27 顺手在那里也记了 opcode），
但需要客户端发 FIN=0 的多帧序列才能覆盖，未做。

**v3.28 补上了，然后撞出一个严重缺陷**：分片完成分支传的是
`_drop_frame(p, total, ...)`，而 `keep_to` 应该是 **0**（消息已消费完，
本体该整体丢弃）。传 `total` 把消息本体留在缓冲区，下一帧又从 `off=0`
解析，于是把上一条消息的首字节当帧头读 —— **只要用过一次分片，这条连接
就再也收不到任何消息**。改成 `_drop_frame(p, 0, pay, plen)`。

v3.27 没抓到是因为那 7 项全是单帧，单帧路径的 `keep_to` 恰好是对的。
**代码路径存在 ≠ 被测过。**

夹具从 7 项扩到 15 项，`WS_OP_CONT` / `WS_OP_CLOSE` / 未掩码帧 /
分片未完成时来新数据帧四条"写了没跑过"的路径全部覆盖。

**v3.29 补上 1009 与 64 位长度档，又撞出一个缺陷**：消息上限
`WS_DEFAULT_MAX_MSG` 与连接缓冲上限 `CONN_MAX_BUF` **都是 1 MB**，
于是"上限之内"的消息反而收不全 —— 载荷没收完缓冲就先到顶，
`n - off < hl + plen` 永远成立，**永久卡死且连 1009 都发不出去**。

实测边界：1048476 过、1048566 卡死。修法是消息上限降到 **960 KB**
（留 64 KB 余量）。余量不能只留 64 字节：那样超限帧仍会先塞满缓冲，
close 帧被 RST 吃掉，客户端一个字节都收不到。

**仍遗留**：`CONN_MAX_BUF` 与协议层消息上限的数量关系目前靠人工约定。
再加协议层容易踩同样的坑。真要收口得让 `conn_append` 超限时返回
可区分的错误码、由协议层决定怎么告知对端 —— 那要改 `std/net/core`
的接口。

### 7.14 ✅ 已修（v3.31）：调用实参类型不匹配不报错，静默按位重解释

v2.07 写 `std/net/addr` 时把 `str_find_from(s, from, needle)` 的实参写反
（第 2 个位置给了 `str`、第 3 个给了 `int`），编译器**一句都不说**，
生成出来的程序当场 SIGSEGV。最小复现：

```quelmara
fn g(a: str, b: int, c: str) -> int { return b }
fn main() { print(g("abc", "not-int", "x").to_str()) }   // 编译通过
```

```
r=140697867661375      ← 把 str 数据指针当 int 原样返回
```

根因：调用点只做**个数**校验（"需要 N 个实参"）与数组 / 接口 / 闭包的
专项校验，`str` 与 `int` 之间什么都不查 —— 它们在 IR 里都是一个 8 字节槽。

**修法（保守推断，宁可漏报不误报）**：`_ast_scalar_ty` 只判"能确定"的：

| 表达式 | 判得出吗 |
|---|---|
| 字符串字面量 `"x"` | ✅ str |
| 整数字面量 `42` | ✅ int |
| 布尔字面量 `true` | ✅ bool |
| 用户函数调用 `f()` | ✅ 查 `fns_ast[name]["ret"]` |
| 内建调用 `len(s)` | ✅ 查 `_BUILTIN_SCALAR_RET` 小表 |
| 变量 / 字段 / 下标 / 二元运算 / 泛型 | ❌ 放行 |

`int` ↔ `bool` 互传**不拦**（语言允许 0/1 当 bool 用，历史上也这么写）。

报错形态：

```
函数 g 的第 2 个形参期望 int，实参是 str
（v3.31 起调用点做标量类型比对；这以前会静默按位重解释）
```

**为什么不做完整类型检查**：stage-0 的类型传播本身就有缺口（§7.28：
容器/返回值会丢元素类型）。在那种基础上做严格检查会**误伤正确代码**。
这一版只堵住"字面量写反"这个最常见的形状 —— 正是 v2.07 踩的那个。

**验证不误伤**：70 个标准库模块全部编译通过，全量回归全绿
（数字见 `06-status.md` §3.81）。

夹具：`tests/t179_arg_types.qma`（正确路径 6 组）+ `case_arg_types`
（错误路径 2 组必须编译失败、变量实参必须放行）。

### 7.15 已修（v2.13）：`vec[T][i]` 编不过（文档写了两年，实现里没有）

- 现象：`let v = vec[int].new(4); v[0]` → `SyntaxError: 下标只能用于定长数组、
  切片或 str`。**局部变量和 `vec[T]` 形参都一样**，`.get(i)` 反而是好的。
- 根因：`eval` 的 `index` 分支只认三条路（`_arr_of` 定长数组 / `_is_slice` 切片 /
  `_is_str`），vec 句柄落到函数末尾直接 raise——没有第四条。
- 为什么一直没发现：`std/sort.qma` 整篇是 `v[i]` 的快排，**这个模块根本编不出来**，
  而没有任何测试 `import std.sort`（§7.13 的"0 导出模块"审计只看了解析，没看降级）。
- 修法：补第四条路，降级与 `.get(i)` 完全同构（`__vec_get` / `__vec_get_n`，
  越界由运行时 fail-fast，元素标签按 str / 嵌套 vec / `vec[map]` 三条重挂）。
- 回归：`tests/t141_vecindex.qma`（局部 / 形参 / 嵌套 / str / 聚合 / 表达式位置 6 组）。

### 7.16 已修（v2.13）：`exit(变量)` 静默退 0（vreg 号被当立即数）

- 现象：`fn main() { let c = 3; exit(c) }` 的进程退出码是 **0**，不是 3。
  `exit(3)`（字面量）却是对的——所以只看字面量的用例全绿。
- 根因：`emit_exit(fn, code)` 的实现是
  `arg = ("imm", code) if isinstance(code, int) else code`——而 **vreg 号也是 int**，
  于是运行期值被当成立即数（vreg 0 → 退出码 0）。
- 影响：任何"把错误码算出来再退出"的程序（驱动器、测试脚本、CLI）都静默退 0；
  `assert` / 越界 / panic 走的是字面量 1，所以没暴露。
- 修法：裸 int 一律按 **vreg** 解释，立即数必须写成 `("imm", n)`；14 个内部调用点
  改成显式 imm。
- 回归：`tests/t142_exitcode.qma` + `run_win_tests.py::test_exitcode()`（期望 42，
  且 `exit` 之前的输出已刷出、之后的语句不执行）。

### 7.17 已修（v2.19）：大帧跳过 guard page —— 曾连续三个版本挡住自举

现象统一是"qlmc 编出来的二进制有时能用、换一批无关代码就崩"，且 `--no-opt` 与 `-O`
表现不同。两个版本里踩到三个独立触发点：

| 触发 | 症状 | 规避 |
|---|---|---|
| `FnCtx` 从 24 字段涨到 28 字段（按值传） | 单函数能编、两个函数必崩；崩在 `call` 压帧处，被调方一条语句都没执行 | 计数器并进 `cells` 数组，压回 22 字段（v2.18） |
| `-> bool` 函数里用 `if cond { return true }` 早返回 | 部分用例（fib 的递归 + 二元调用）崩，其它正常 | 改成单表达式 `return A or B`（v2.19） |
| 把 7 个函数整体挪到文件末尾（纯位置变化） | 原本能过的 `s4_agg` 开始崩 | 无，只能试（v2.19） |

三者都指向同一件事：**参数区/帧布局的偏移假设在特定代码形状下不成立**，与 §7.4/§7.5
疑似同源。

**为什么它是当前的关键路径**：qlmc 每加一个特性都会改变自身代码布局，"能不能正确
编译"变成掷硬币——v2.19 的 vec 功能本身是通的（`vec[int]` 的构造 / push / get / len
都能编出正确 exe），但同一次改动让 fib 崩了，只能整版回滚（WIP 留在
`.workbuddy-ai/scratch/v219_wip/`）。

**建议修法**：先做最小复现（不用 qlmc，直接用 stage-0 编"按值传结构体 + 早返回 bool
函数"的小程序），再用 `QLM_SKIP_PASSES` 二分到具体 pass。在修好之前，qlmc 的每次
语法扩展都必须重跑 `tests/qlmc_test.py`（它会重建 qlmc 并跑全部差分——正是这次的
拦网）。

**v2.19 追加证据（都指向"栈上的越界写"，不是栈耗尽）**：

1. **改 PE 头的栈大小就能翻转结果**。只把 `build/qlmc.exe` 的
   `SizeOfStackReserve` 从 1 MB 改成 8 MB（纯二进制补丁，不重编源码）：
   `r1.qma`（最小递归：`f(n-1)+f(n-2)`）从崩 → 通过，而 `fib.qma`、`s2_str.qma`
   从通过 → 崩。同一份代码，栈更大反而有别的用例坏掉，排除"栈不够用"。
2. **语义等价的改写会翻转**：`-> bool` 函数写成 `return A || B` 与写成
   `if A { r=1 } if B { r=1 } return r==1`，两者通过的用例集合不同。
3. **崩溃点始终一致**：`call` 压帧那一刻，被调方第一条语句都没执行（说明
   `rsp` 在调用点就已经是错的）。
4. `--no-opt` 与 `-O` 通过的用例集合也不同（`--no-opt` 下 vec 全部用例通过、fib 崩）。

**最终定位（v2.19，已修）**：`tools/dev/fault_probe.py` 抓到 AV 地址恰好等于 `rsp`，
`tools/dev/frame_scan.py` 扫出全程序 12 个函数帧 ≥ 4 KB（最大 15 KB）。根因是
**序言只发 `sub rsp, frame`，帧 > 4 KB 时会跨过 guard page**，Windows 不再自动扩栈，
函数体第一次写帧就 AV。修法：帧 > 4 KB 时**自高向低**逐页 touch（等价 `__chkstk`；
从低往高写会直接落在未提交页上，照样崩——顺序是关键）。修完 `r1.qma` 连跑 6 次全过，
主回归 290 不变。

### 7.18 ✅ 已修（v3.71）：`vec[vec[T]]` 撞类型码区间（v2.27 发现，qlmc 侧）

**v3.71 已收口**：`TY_VEC` 的载荷从"完整元素类型码"改成"类型表下标"
（`TY_VEC + ti`，`ti < 2048`），嵌套不再进位。`std/csv` 解开，
覆盖率 67 → 68。**修法与根因见本节的"第九次排查"（最后一次）。**
下面保留完整排查史，因为那 8 轮的错误假设本身是最值钱的记录。

qlmc 的类型编码是"标签 + 载荷"塞进一个 int：

```
TY_VEC = 0x8000 + elem      // elem 是**完整**的 TY_* 码
TY_MAP = 0x10000 + (K<<8) + V
```

于是 `vec[vec[int]]` 的码是 `0x8000 + 0x8000 = 0x10000`，**正好落进 `TY_MAP` 的区间**。
症状不是崩溃，而是走错分支：

```
qlmc: map 只支持 .set(k,v) / .get(k) / .has(k) / .len()
```

`_lower_method` 里第一段判定是 `if hty >= TY_MAP && hty < TY_ARRAY`，`0x10000` 满足，
于是 `vec[vec[int]].new(1)` 被当成 map 处理。同类风险：`vec[map[K]V]`、`vec[切片]`、
`vec[闭包]`、`vec[enum]`、`vec[struct]` 全部会落进别的区间（后三个是"看似能用但
`_ty_elem` 取出的 elem 值错"）。

**为什么当初没暴露**：S5 起所有夹具的 vec 元素都是 `int`/`str`（码 0/2），
`0x8000+0/2` 落在自己区间内，一路绿灯。

**修法**（不要只给 `TY_VEC` 打补丁）：元素类型不能存"完整 TY 码"，要存
**类型表下标**（`TY_VEC = 0x8000 + ti`，`ti` 是 `fc` 里的类型表项），
让嵌套退化成一次查表。这样 `TY_MAP` 的 K/V 也该一起改成下标。
动之前先看 `_ty_is_agg`、`_ty_elem`、`_ty_size`、`_addr_index`、`_lower_method`
五处按区间判定的地方（教训同 `05-toolchain.md` §1.11 坑表 #19）。

#### 2026-11-01 量化（v3.63 复核，为专门版本备料）

试着在 v3.63 顺手做，**评估后放弃** —— 改动面与风险不成比例，理由如下。

**改动面**：`TY_VEC` 在 `bootstrap/qlmc/qlmc.qma` 出现 **23 处**，其中：

| 形态 | 处数 | 说明 |
|---|---|---|
| `ty - TY_VEC` 取元素 | 7 | 类型码自描述的直接后果 |
| `>= TY_VEC && < TY_xxx` 区间判断 | 8 | **依赖类型码的全序排列** |

**为什么"把 TY_VEC 搬到高位"行不通**（我算过，这是最容易想到的方案）：
现在 `TY_VEC(0x8000) < TY_MAP(0x10000) < TY_SLICE(0x20000) < TY_FN(0x30000)
< TY_ARRAY(0x100000)` 构成全序，多处判定写成
`hty < TY_VEC || hty >= TY_SLICE`（`for k in` 只接受 vec/map）。
把 `TY_VEC` 搬到 `0x100000000` 会让这 8 处**全部静默失效** ——
不报错、走错分支，正是本项目最贵的那类缺陷。

**为什么"元素压进低位"行不通**：`elem` 本身可能是 `TY_ARRAY`（`0x100000`），
12 位/13 位都装不下；而 `vec[struct]` 的 `0x8000+si`（si<18 → `0x9000..`）
又会和"给嵌套 vec 单开一个标记"的 `0x9000` 撞。

**结论**：只能走"类型表下标"那条路，而它要求 `TY_MAP` 的 K/V 同步改造 ——
**是一次类型系统重构，不是一次补丁**。留给专门版本。

**给那个版本的检查清单**（按依赖顺序）：

1. 先在 `fc` 里加类型表 `vtypes`（append-only，下标即编码）；
2. `_type()` 产出下标而不是加法结果；
3. 改 7 处 `ty - TY_VEC` → `vtypes.get(ty - TY_VEC)`；
4. 改 8 处区间判断 → 先判 `ty >= TY_VEC` 再查表拿"是不是 vec"；
   **注意保持全序不变**（`TY_VEC < TY_MAP < TY_SLICE < TY_FN < TY_ARRAY`）；
5. `_ty_is_agg` / `_ty_elem` / `_ty_size` / `_addr_index` / `_lower_method`
   五处必须逐个过；
6. 差分夹具要覆盖 `vec[vec[int]]`、`vec[map[str]int]`、`vec[[]int]`、
   `vec[struct]`、`vec[enum]` **五种**（§7.18 原文列的正是这五种）。

> **判据**：`std/csv` 能编过**不等于**改对了 —— 必须让
> `tests/selfhost/` 里出现一个真正**读写**嵌套 vec 的差分夹具
> （`rows.get(0).get(1)`、内层 push 后外层可见），
> 与 stage-0 逐字节比。参考 `v3.63` 建立的语义参照：`2 2 y z 3`。

### 7.19 ✅ 已修（v3.31 复核）：stage-0 打印 INT64_MIN 输出乱码（v2.28 差分发现）

```
$ cat min.qma
fn main() {
    let a = 0 - 9223372036854775807
    print(a - 1)
}
$ python tools/stage0/qlm_cli.py build min.qma --target win -o min.exe && ./min.exe
-'..--).0-*(+,))+(0(          ← 应该是 -9223372036854775808
```

qlmc（走 `wsprintfA("%I64d")`）打印正确，所以差分夹具里**只要出现 INT64_MIN 就会红**。
根因在 stage-0 自己的 itoa：

1. 取绝对值那步 `if x < 0 { neg = 1; x = -x }`——`-INT64_MIN` 溢出，`x` 仍是负数；
2. 逐位 `x % 10` 于是得到**负余数**；
3. `'0' + r` 把字符打到 `'0'` 以下——实测映射正好是 `chr(48 - d)`：
   `9→'`、`2→.`、`3→-`、`4→,`、`5→+`、`6→*`、`7→)`、`8→(`，`0` 恰好不变。
   这串特征可以反过来当"是不是这个 bug"的指纹。

修法（一行）：先判 `x == INT64_MIN` 直接输出 `"-9223372036854775808"`；
或者用无符号算术取绝对值（`neg ? (u64)0 - (u64)x : (u64)x`）。
**归 stage-0 那条线改**（本线只碰 qlmc，不碰对方在途文件）。

`s15_bitops.qma` 里 `1 << 63` 因此改成 `print((1 << 63) >> 62)`（=-2）——
覆盖同一条代码路径，但绕开这个打印 bug。修好之后应改回直接打印。

### 7.21 ✅ 已修（v3.31 复核）：stage-0 在循环里 `mem_store8(p, i, <变量>)` 会写成 0（v2.33 发现）

```quelmara
fn main() {
    let p = mem_alloc(32)
    let mut i = 0
    while i < 4 {
        mem_store8(p, i, i)      // 同一个变量既当下标又当值
        i = i + 1
    }
    let mut j = 0
    while j < 4 {
        print(mem_load8(p, j))   // stage-0 打出 0 0 0 0；qlmc 打出 0 1 2 3（正确）
        j = j + 1
    }
}
```

- **qlmc 是对的**，stage-0 写成了 0。
- 边界：`mem_store8(p, i, 7)`（常量值）在循环里**没问题**；`mem_store8(p, 3, v)`（常量下标）
  也没问题；`mem_store8(p, i, i)` **在循环外**同样没问题（打出 2）。所以触发条件是
  「循环 + 变量下标 + 变量值」。看起来像循环里那条路径的 scratch 寄存器被复用掉了。
- 影响：任何「用循环按下标填缓冲区」的代码在 stage-0 下都会静默写出 0。**归 stage-0 那条线修**
  （本线只碰 qlmc）。差分夹具 `s20_mem.qma` 为此把循环里改成只存常量，并在注释里记了这条。

### 7.22 ✅ 已修（v3.79）：比较 / 逻辑结果一律按 bool 打印

**收口版本 v3.79**。这条长期登记为"已知差异"，但它的本质是
**stage-0 自己就不一致** —— 同一个表达式形态，折叠的打 `1`、运行期的打
`true`。qlmc 为了对齐选了 int 口径，等于把一个不一致固化进契约。

**修法（两边都收 bool）**：

* **stage-0**：`arith()` 的常量折叠直接返回 `("imm", 0/1)`，绕过了
  `_mark_bool`。改成折成一个带标记的临时 vreg（一条 `mov`，省下的指令数
  基本不变）。`!` 的折叠同理（`print(!true)` 以前打 `0`）。
* **qlmc**：比较的三条分支（标量 `OP_CMP` / f64 `OP_FCMP` / 聚合 mem_cmp）
  与 `!`（两处 `E_UN`）都返回 `TY_BOOL`；`-` / `~` 仍是 int。

**顺带修 v3.78 的分配器复用缺陷**：聚合比较的两个基址临时值没 `_pin`，
分配器允许 `ra` 与后续临时值复用同一寄存器，于是 `ARG ra` 传了别人的值 ——
`mem_cmp` 变成"自己和自己比"，恒等。两处都补 `_pin`。

**验证**：`i + 1 < n` 与 `1 < 2` 都打 `true`；`!(1 == 2)` / `!true` 正确；
差分夹具 `s43_boolprint` 与 stage-0 逐字节一致（20 行）；差分 46/46；
irdiff 121/121。

**附带解决的"布局敏感"**：排查过程中 `s43` 带上聚合比较时第 21 行输出错
（把同样代码单独拿出来就正确）。根因是 v3.78 的聚合比较没给两个基址
临时值 `_pin` —— 分配器把 `ra` 与后续临时值复用了同一寄存器。本版补上
`_pin` 后不再复现（详见 §7.5 的复核段）。聚合用例仍由 `s42_aggeq` 覆盖。

---

#### 原始记录（v2.33 发现时，留作背景）

```quelmara
let n = 3
let i = 0
print(i + 1 < n)      // stage-0: true    qlmc: 1
print(1 < 2)          // stage-0: 1       qlmc: 1     ← 这个两边一样
```

原因：stage-0 会把**编译期可折叠**的比较折成 int（打 1），运行期的比较才是 bool
（打 true）——它自己就不一致。qlmc 没有常量折叠，只能选一头，选了 int
（`_emit_bin` 的 cmp 分支返回 `TY_INT`），因为夹具 `s1_basics` 的
`print((1 < 2) && (3 > 2))` 依赖 int 口径。
影响面很小（真实代码几乎不会直接 print 比较结果，都是放进条件），但**写夹具时要避开**。

### 7.23 已修（v2.35）：stage-2 编 qlmc 自己时崩 —— 真因是**堆耗尽**

- **能做**：stage-2 `dump bootstrap/qlmc/qlmc.qma` 完整解析成功
  （49705 tokens / 28911 nodes / 260 fns / 989 names / 227 strs / 8 structs）。
- **能做**：stage-2 编 `tests/selfhost/` 全部 22 组独立程序，产物与 stage-1 逐字节相同。
- **崩**：stage-2 `build` qlmc 自己（`-j1` 也崩）——`fault_probe` 报「读 0xFFFFFFFFFFFFFFFF」，
  RIP 落在 DLL 里，像是把 `-1` 当指针传给了 Win32 API。
- **真因（v2.35 定位）**：不是误编译，是**堆被耗尽**。用 `mem_alloc(0)` 打堆游标，
  发现编到第 160 个函数时已用到 **31.7 MB / 32 MB** —— 而 `ARENA_CAP`（并行编译
  工作区）一项就占 **16 MB**，qlmc 自己产物的 .text 才 440 KB。堆一满，后续分配
  落到未映射页 → AV。崩点随源码改动而移动，看起来像"布局敏感"，其实是耗尽。
- 修法：`ARENA_CAP` 16 MB → **4 MB**；顺带修了 `__alloc` 越界检查的上限（写成
  `BSS_SIZE-64` 比 .bss 末尾还高 184 KB，形同虚设）。
- 结果：`-j1` 的不动点达成（stage-2 == stage-3，444 416 字节）。

### 7.24 已修（v2.43 复测）：`-jN` 编 qlmc 自己崩（v2.35 发现）

- v2.35 时的现象：`-j1` 不动点已达成，`-j2` / `-j4` 编 qlmc 自己仍段错误
  （夹具的 `-j4` 正常）。现场是「读 0xFFFF…FFFF」、RIP 在 DLL 里、`Rcx=4`、`R12=-1`，
  返回地址不在 `.text` 内，像是把 `-1` 当指针传给了 Win32 API。
- 当时已排除：堆耗尽、arena 每线程 1 MB 不够（调到 8 MB 仍崩）、线程竞争（`__alloc`
  已加自旋锁）。
- **v2.43 复测：已经不崩了**。`-j 1 / 2 / 4 / 8` 四种取值编 qlmc 自己都是 rc=0、
  产物 **492 544 字节且 md5 相同**（`3457fd35…`）。中间几版做的两件事最可能是真凶：
  堆从 32 MB 扩到 64 MB、`ARENA_CAP` 从 16 MB 收到 4 MB（v2.35 就修了堆耗尽那条，
  多线程下每线程一份 arena 才是真正吃满堆的地方）。
- 顺手记一个**用法坑**：`-j` 和数字**必须用空格分开**（`-j 4`）。写成 `-j4` 会被
  当成一个普通实参忽略，然后走"自动"路径（`nfunc/50` 封顶 4 条），横幅照样打
  `-j4` —— 于是看起来"设了 -j1 却还是 -j4"。`tests/qlmc_test.py` 里的并行确定性
  用例用的就是 `-j 1` / `-j 4` 这种带空格的写法。

### 7.25 已定性（v2.37）：**stage-0 的 codegen 缺陷** —— stage-1 报解析错误后崩在 exit

```bash
$ ./qlmc.exe build bad.qma -o bad.exe        # qlmc.exe 是 stage-0 的产物
qlmc: line 3: 期望表达式
Segmentation fault                            # 期望 rc=2
```

- **关键定性（v2.37）**：`qlmc.exe`（stage-1）是 **stage-0 编出来的**，所以这条崩溃
  在 **stage-0 生成的代码**里，不在 qlmc 自己的后端里。证据：

  | 输入 | stage-1（stage-0 的产物） | stage-2（qlmc 的产物） |
  |---|---|---|
  | 未定义函数 | rc=2 ✓ | rc=2 ✓ |
  | import 找不到模块 | rc=2 ✓ | rc=2 ✓ |
  | **解析错误（`let x =`）** | **rc=139 ✗** | **rc=2 ✓** |
  | 未知类型 | **rc=139 ✗** | **rc=2 ✓** |

  也就是说 **qlmc 自己的后端在这条路上是对的**，退化的只有 stage-0 的产物。
- 触发条件（在 stage-0 的 lowering 里）：`eprint(<含 sret 聚合调用的多段拼接>)`。
  把表达式提到变量、换成 `print`、或去掉 `eprint` 的换行写入，都能让 stage-1 不崩
  —— 但都是**布局运气**（改一处无关代码就复发），所以 qlmc 侧一个 workaround 都没留。
- 已排除：`assert` 失败走 `__die` 正常；`exit(2)` 从 main / 嵌套函数 / 带 struct
  形参的函数里都正常；`eprint(单段拼接)` 正常。
- **归属**：stage-0 那条线（`tools/stage0/`）。建议从"`eprint` 的实参里含 sret 调用时
  的寄存器分配"入手，对照 `print` 版与 `eprint` 版的产物。
- **影响面已收窄**：只有"用 stage-1 编一个解析错误的源文件"这一种情况。日常用 stage-2
  就没有这个问题；`tests/bootstrap_test.py` 的第 2.5 级把 stage-2 的行为钉住了。

### 7.26 已修（v2.42）：`print(f64)` —— 两条现成路都不通，最后手写机器码

想把 `print(f64)` 补上，先试了两条现成的路，都不行（v2.39 实测）：

| 尝试 | 结果 |
|---|---|
| `wsprintfA`（user32，qlmc 已在用）配 `%.6f` / `%e` | **写不出东西** —— user32 这个精简版 `wsprintf` **不支持浮点**（只认 `%d/%u/%x/%s/%c`）。这就是 stage-0 要手写 `__f64_to_str` 的原因 |
| msvcrt 的 `sprintf`（导入表与 IAT 槽都核对过） | **仍然写不出东西** —— 无 CRT 上下文里 msvcrt 的格式化子系统没初始化 |

**管道本身是通的**：把 `__f64_fmt` 换成"往缓冲写 OK、返回 2"的桩，`print` 能正确打印 `OK`。

**v2.42 的做法**：手写 `__f64_fmt(rcx=缓冲, rdx=源槽) -> rax=长度`，口径逐行对齐
stage-0 的 `__f64_to_str`：

- `|x| == 0` → `0`；NaN → `nan`；±inf → `inf` / `-inf`（全按位模式判，不靠浮点比较）
- `1e-6 <= |x| < 1e12` → 定点：`u = (i64)(|x|*1e6+0.5)`、`ip = u/1e6`、`fp = u%1e6`；
  打印 ip，`fp != 0` 时 `.` + 6 位零填充 + 去尾零
- 其余 → 科学计数：把 `|x|` 归一到 `[1,10)` 并数指数；`m = (i64)(x*1e6+0.5)`（进位到
  1e7 时 `m = 1e6`、指数 +1）；打印 `m/1e6`，余数非零时 `.` + 6 位 + 去尾零；
  再打 `e` + 符号 + 指数
- 两条分支都算出 `(ip, fp, exp)` 后走**同一段输出代码**（`exp = -9999` 表示定点）

**关键教训**：小数那 6 位用**只碰低寄存器**的除法循环（rcx/rdx/rax 都是低编号，不需要
REX.R/X）。v2.40 用 r9/r10 做下标，REX 前缀连错三处（`lea r9,[rcx+r10±k]` 要 0x4E、
`mov byte [rcx+r10],imm` 要 0x42），白折腾一轮。

回归：`tests/selfhost/s22_f64print.qma`（24 行，含 `1e20` / `1e-20` / `1e300` /
`9.99e11` / `0.0000009` 这些边界）与 stage-0 逐字节相同。

### 7.27 已修（v2.43）：qlmc 的 `map` 不扩容，stage-0 的会（v2.41 发现）

qlmc 的 `map[K]V` 是**固定容量**：`map[int]int.new(2)` 只能装 2 个键，第 3 个
`set` 会让 `_map_slot_of` 走到"扫到末尾"的分支 —— 而它原来的处理是**静默 `exit(1)`**
（连消息都没有）。更糟的是 `get` / `has` 在满表上查一个**不存在的键**也会走到同一个
分支，于是一次读操作就能把进程干掉。

**stage-0 不是这样**（实测）：
- stage-0：9 个键全部正常存取 → **它会扩容**；
- stage-0 的 `map.get(缺失键)` 是 **fail-fast**（打 `quelmara: map key not found
  (fail-fast)` 并退 1），而 `has(缺失键)` 正常返回 false。qlmc 现在口径一致。

**v2.41 第一次尝试失败**（代码已回退）：一次改了五处，结果连不扩容的基础用例都段错误。
**v2.43 分两步做成**：

1. 先只改**布局**：头 24 字节 `[cap][len][data]`，键值对放独立块，`_map_base` 变成读
   `[h+16]`；`_map_new` 分配 24 + `cap*16`；`_map_slot_of` 满时返回 0（不再 exit）。
   这一步单独验证（`new(4)` + 2 键与 stage-0 逐字节相同）。
2. 再加 `_map_grow`：容量翻倍 + `OP_MEMCPYN` 拷旧数据 + `OP_ZERON` 清零新槽位 +
   更新 `[h+0]`/`[h+16]`。**新槽位必须清零**——键 0 是空槽标记，不清零会被当成命中。

**v2.43 第二个坑（这次的真凶）**：`_map_set` 里写成

```quelmara
let mut slot = _map_slot_of(fc, hp, kp)
if slot == 0 { _map_grow(...); slot = _map_slot_of(...) }   // 跨 join 重赋值
... 用 slot ...
```

qlmc 的分配器把这两次定义当成同一变量的前后两个定义（`let` 那次的 `MOV dst, t` 被
coalesce 掉），于是 `jne lhave` 跳过 if 的那条路上读到的是**未初始化的帧槽**。反汇编
（`python /tmp/qlmdis2.py` 那种全 `.text` 线性反汇编 + `tools/dev/fault_probe.py` 抓
RVA）里看得很清楚：`cmp rax,0 / jne 0x1de6` 之后直接 `mov rax,[rbp-0x98]`，而那个槽
在没扩容的路上还是 0，于是 `mov r8,[rax]` 读地址 0 → 段错误。

修法：**别做"条件重赋值 + 跨 join 使用"**，改成两条路各插一次、各用一个只定义一次的
变量（`_map_put` 单独成函数）。注意 `_map_slot_of` 自己内部也有同样的形状（`lfull`
里 `slot = 0`），但它用的是 `_pin` 出来的变量（固定帧槽），所以没事。

**还剩两个已知分歧**（都是 qlmc 比 stage-0 宽松/更窄，不影响现有夹具）：

- **键 0 存不进去**：qlmc 用"键 == 0"当空槽标记，`m.set(0, v)` 之后那个槽仍然看着像
  空槽，后续插入会覆盖它，`get(0)` 也查不到。stage-0 用独立的 `state` 数组（0 空 /
  1 占用 / 2 墓碑），键 0 完全正常。要修就得给键加哨兵或加状态位，属于另一次改动。
- **容量不校验**：`map.new(0)` / `map.new(3)` qlmc 照收（内部就是原样翻倍），
  stage-0 要求"必须是 2 的幂"否则编译报错。qlmc 的 `_map_new` 拿的是运行期表达式，
  要校验得加运行期检查。

另外 qlmc 的 `map.len()` / `len(m)` 在**扩容之后**仍然正确，但差分测不到 —— 见 §7.28。
夹具是 `tests/selfhost/s23_map_grow.qma`。

### 7.28 ✅ 已修（v3.82，stage-0 侧）：容器的元素/值类型不能丢

**收口版本 v3.82**。三个场景里只有 (b) 仍能复现，(a)/(c) 在当前版本已经
正确（可能是 v2.43 之后某轮修掉了）。本版修的是 (b)，夹具把三个都覆盖。

**真因**：`_vec_tag_of` 把元素类型映射成"标签"，下游 `vec.get` / `map.get`
凭标签决定要不要打浮点标记。而 `f64` 是标量，落到最后的 `return None` ——
与 int 无法区分。于是元素按 int 位模式搬，`print(v.get(0))` 打出
`4609434218613702656`（1.5 的位模式）。

**修法**：`_vec_tag_of` 给 f64 返回字符串标签 `"f64"`（与窄标量同构，
消费方全是 `== "str"` / `isinstance(tuple)` 判定，不影响标量路径）；
`vec.get` 与 `map.get` 各补一个 f64 分支打浮点标记。

**验证**：`vec[f64]` / `map[K]f64` 由 `4.6e18` 变 `1.5` / `2.5`；差分夹具
`tests/selfhost/s46_containerelem.qma` 与 qlmc 逐字节一致（16 行）；原始复现件
（往 `s23_map_grow` 加回 `count_after_grow()`）两边逐字节相同；差分 49/49。

**为什么这条藏了这么久**：它**编得出、跑得完、答案错** —— 比"编不过"更麻烦，
因为夹具一旦按错的输出写，就把错的答案钉成"标准答案"了。所以三个场景
一直没有差分夹具。

> 窄标量 `vec[u8]` 也走同一条标签通道，但 **qlmc 不支持窄类型** —— 那是
> 另一个缺口，不在本条范围内。

---

#### 原始记录（v2.43 发现时，留作背景）

同一类毛病的三个表现：**容器/返回值把元素类型弄丢**，然后按 int 或 str 硬解释。
qlmc 在这三种场景下都是对的，所以归 stage-0 那条线。

**(a) `len(map)` 落到 `str_len`**

`len(m)` 对 map 走 `__map_len(m)`（读控制块 `[1]` = count），但 stage-0 得先判断
`m` 是 map。这个判断在两个场景下会失败，然后落到 `_is_str` 分支按 `str_len` 读
`[m-8]`，于是打出一个垃圾数（实测都是 12 / 20 这种"看着像数"的值，很容易被当成
业务结果）：

1. **同一函数里有两张 map**：第二张建出来之后，第一张的 `len()` 读错。
2. **同一文件里还有别的带 map 的函数**：`len()` 会读错。最小复现是往
   `tests/selfhost/s23_map_grow.qma` 里加回 `count_after_grow()` 这种函数——
   单独成文件跑 `return len(m)` 是对的（9），塞进那个文件就变 12。

`tests/selfhost/s23_map_grow.qma` 里因此**不在扩容之后查 `len()`**（只用 `get`/`has`
验证"扩容没丢键、没串值"），`len()` 只在"容量够大不扩容"的场景里保留（`len_no_grow`）。

**(b) `vec[f64]` / `map[K]f64` 的元素被当成 int**

```quelmara
let v = vec[f64].new(4)
v.push(1.5)
let x = v.get(0)
print(x + 1.0)          // qlmc: 2.5        stage-0: 4.609434e+18
```

stage-0 把 `v.get(0)` 当成 int（f64 的位模式 `4609434218613702656`），`+ 1.0` 再把这个
整数转成 double。`map[K]f64` 一样（`m.get(1) * 2.0` → `9.230127e+18`）。
qlmc 侧 `print(v.get(0))` 就是 `1.5`、`print(x + 1.0)` 就是 `2.5`。

**(c) `len(map)` 对"函数返回的 map"**

```quelmara
fn fill() -> map[int]int { ... }      // 返回 9 个键的表
print(len(fill()))
```

stage-0 拿不到返回值的类型，同样落到 `str_len`。qlmc 正确。

这三条都**没有差分夹具**（stage-0 编得出但跑错，比编不过更麻烦 —— 夹具会把错的
输出钉成"标准答案"）。要修先修 stage-0 的类型传播。

### 7.29 已修（v2.44）：qlmc 固定 4 KB 帧 → 编译期与运行期**双栈溢出**

`const FRAME = 4096`，每个函数都 `sub rsp, 4096`（奇数个 callee-saved 时 4104），
不管它实际用几个槽。PE 的 `SizeOfStackReserve` 只有 1 MB，于是递归深度上限
≈ 250 层。两个后果都是硬的：

| 场景 | 现象 |
|---|---|
| **编译期** | `print(1+1+…+1)` 到 **37 项**就 `0xC00000FD`（STATUS_STACK_OVERFLOW）。降级是递归的，一层 AST 要好几帧，36 项能编、37 项必崩 |
| **运行期** | `fn down(n){ if n<=0 {return 0}; return 1+down(n-1) }` 在 `n=400` 时栈溢出（stage-0 的产物跑 1000 没事） |

**修法**：`_frame_bytes(fc)` 按实际用量算 —— 变量/聚合区看 `C_ST`，临时槽看
`vloc` 里最深的那个，再对齐 16。帧从 4096 降到 16~232 字节（qlmc 自己 276 个函数
没有一个超 4 KB）。上限仍是 `MAX_SLOT*8 = 4096`（分配器不给更深的槽），所以
**仍然不需要栈探测**（§7.17 的红线是"帧 > 4 KB"）。

顺手把**临时槽池**改成紧接变量区（`tbase = C_ST`）：以前临时槽从固定的
`SLOT_TEMP(384)` 起，"3 个局部变量 + 1 个溢出临时值"这种函数也要 385 个槽
（3 KB 帧）。

**踩到的坑（坑表 #46）**：帧一缩小，`s12_ffi` 立刻挂 —— `print(metric(0)+metric(1))`
打出 `1921`。原因是 **Win64 的 32 字节影子空间**：调用点没有 `sub rsp,0x20`
（只有 >4 个实参才发 `OP_STKALLOC`），被调方默认 `[rsp .. rsp+0x20)` 可写。
以前 4 KB 帧把这块"顺带"兜住了，帧缩到 16 字节后影子空间直接压在活跃槽上。
`_frame_bytes` 现在固定 +32。

**残留**：临时槽池仍是 128 个，所以深嵌套表达式到 **66 项**就 fail-fast
（`qlmc: 活跃临时值超过 128 个`）。放开它得先给 qlmc 自己做栈探测，是独立一步。

### 7.30 已修（v2.45）：`join()` 缺 Win64 影子空间 → 静默改掉调用方 `rbx`

写并发基准时发现计时结果荒唐（`t1 - t0` 算出 6.4e13 ns ≈ 17 小时），顺着查下去：

```quelmara
fn main() {
    let pad = 11
    let t0 = now_ns()
    let a = spawn work(1000)
    print(pad)          // 11   ✓
    let r = join(a)
    print(pad)          // 5368721480  ✗ 变成一个代码地址
}
```

**根因**：`__join` 的实现是 `push rbx` 之后**直接** `call WaitForSingleObject` /
`CloseHandle`，没有留 Win64 要求的 32 字节影子空间。被调方的 home area 恰好是
`[rsp, rsp+0x20)`（rsp = 被调方入口的 rsp）—— 正是 `push rbx` 保存调用方 rbx 的
位置。Win32 一进来就把保存的 rbx 覆盖成自己的 spill，返回后 `pop rbx` 弹回垃圾。

**影响面**：任何用 `spawn`/`join` 的程序，只要调用方有变量落在 rbx 上，`join` 之后
那个变量就被静默改掉。既有夹具 `s19_spawn` 没抓到，是因为它 join 完之后不再用
之前定义的变量 —— 这类"静默改值"比崩溃更难发现。

**修法**：`sub rsp, 0x20` / `add rsp, 0x20` 包住两次 Win32 调用（0x20 是 16 的倍数，
对齐不变）。坑表 #48。

**顺带确认**：`__join` 是**唯一**一个漏影子空间的运行库例程 —— 其余
（`__print_i64` / `__print_str` / `__die` / `__str_cat` / `__f64_fmt` / `__i64_fmt` /
`__fparse` / `__eprint_str` / 入口）都有 `_sub_rsp(0x30~0x70)`。`__spawn_entry`
在 ≤4 实参时不留影子空间，但它调的是 qlmc 自己的函数（不用 home area），所以没问题。

### 7.31 待做：`bench/speed` 指出的三个瓶颈（v2.46 定位）

v2.46 把"立即数运算 / 强度削减 / 地址与访存融合"做完之后，基准只剩三个瓶颈，
**每一个都需要一层新东西**，不是再加两条 peephole 能解决的：

**(a) `b1_int` / `b8_threads1`：18 倍 → **3.6 / 3.5 倍（v2.48 修，v2.52 再压）**。**

> **v2.52**：符号位从"算两次"改成"存 R11 一次"（`%` 18→15 条、`/` 15→12 条），
> `b1_int` 41.9 → 39.1 ms。第一版把 REX 写成 `0x4D`（应为 `0x49`），负数除法的
> `|x|` 算成 `0xFFFF…` —— 被新增的 `s25_divmod`（156 组负数差分）抓到。
> **只测正数的差分测试对符号分离的实现毫无覆盖力。**

> **v2.48 落地了**：常数除法换成魔数乘法。关键是换掉了"有符号魔数"这个卡点 ——
> 改用**无符号魔数 + 显式符号分离**，正确性可以**证明**而不是推导：
> `s = ceil(log2 d) - 1`、`m = ceil(2^(64+s)/d)`、`e = m - 2^(64+s)/d`，则
> `u*e/2^(64+s) ≤ e/2^l < 1/d`，扰动跨不过整数边界。8.4M 个采样点零失败。
> 实测 `b1_int` 203.3 → **42.1 ms（4.8 倍）**、`b8_threads1` 406.8 → **92.5 ms**。
> 限制：除数必须 `2..2^31-1`（`2^s*r64` 溢出 int64 的边界），超范围保持 `idiv`。

**（以下为当时的分析，保留作背景）**
`(i*7) % 13` 里的 `%` 编译成真 `idiv`（约 30 周期），C 强度削减成"乘 + 移位 + 修正"
（约 5 周期）。**v2.46 已经证明微优化对它无效**：循环从 14 条指令减到 12 条
（去掉常量重载、把 `add r13, 1` 压成一条），实测 199 → 208 ms，**在噪声内没动** ——
说明瓶颈是 `idiv` 的延迟，不是指令条数。

修法：常数除法的魔数乘法（Granlund–Montgomery）。设计：
- 新操作码 `OP_DIVC`：`b` = 子操作（`OP_DIV` / `OP_MOD`），`imm` = 除数；
- **发射期**展开成序列（不能在 `_opt` 里展开 —— 需要多条指令，而 `_opt` 的铁律是
  "不改下标"）；
- `x / d`（d > 0）：`movabs rdx,M; mov rax,x; imul rdx; mov rax,rdx; shr rax,63;
  sar rdx,s; add rax,rdx`；`%` 再加 `imul rax,rax,d; sub rcx,rax`；
- **障碍**：编译期要算 `M = ceil(2^(64+s)/d)`，而 `2^64` 装不进 int64。绕法：
  `floor(2^63/d) = 0 - (INT64_MIN / d)`（有符号除法对负数向零截断，正好等于
  `-floor`），`floor(2^64/d) = 2*floor(2^63/d) + floor(2*r63/d)`，其中
  `r63 = INT64_MIN - floor(2^63/d)*d`（**利用 int64 回绕**得到正确的正余数）。

**v2.46 为什么没做**：Python 原型算出来的 (M, s) 在 14 个采样点上全过，但
`d=3` 那组 `M = ceil(2^64/3)`、`s=0` 的误差项 `e = M*d - 2^64 = 2`，而正确的
充分条件是 `e * (2^64-1) < 2^64`（即 `e <= 1`）—— **小样本"通过"是假的**。
`%` 算错是静默错值，比崩溃危险。要么把推导验到"d 取 2..2000、x 取边界 + 百万随机"
的强度，要么不做。

**(b) `b2_float`：34 倍 → **2.9 倍（v2.47 已修大半）**。**
v2.47 找到真凶不是运算本身，而是 **f64 字面量每次求值都跑一次 `strtod`**
（`E_FNUM` 的降级是"LEA + 运行库解析"）。字面量在循环体里就是每轮一次 ——
`b2_float` 90% 的时间在这上面。修完 760 → 66 ms（**11.5 倍**），qlmc/C 34.3× → 2.9×。

同一版还把 f64 的二元运算与 int 转换全部内联（`OP_FBIN`/`OP_ITOF`/`OP_FTOI`），
不再有 `call __fadd`。

**剩下的 2.9 倍**：f64 仍然住在帧槽里，每次运算两次 `movsd` 内存往返。要再快只能给
分配器加**第二个寄存器文件**（XMM），是另一个量级的工程。

> **v2.55 已修（2.9× → 1.50×，本机）**：给分配器加了第二个寄存器文件。
> f64 不再是聚合，而是 8 字节标量，位置编码多一档 `vloc >= XLOC(64) → XMM`；
> 变量拿 XMM6-XMM15（Win64 非易失），临时值拿 XMM0-XMM3，XMM4/XMM5 当专用临时。
> 六个发射器（`FBIN`/`ITOF`/`FTOI`/`FCMP`/`FNEG`/字面量）全部重写，
> 字面量还改成**编译期算 IEEE 位模式**（`OP_F64IMM`）。
> 主循环 52 → **12 条指令**，`acc` 住 XMM6，`call __memcpy` 消失。
>
> **踩到的三个坑**（都写进 05-toolchain 了）：① `_opt_fuse` 会把 `ADDRF+LOAD`
> 融合成整数路径的 `LOADD`，绕过 f64 分支（现象：结构体 f64 字段读成 0）；
> ② XMM 保存槽必须在**临时池之前**分配，否则撞池子；③ `_emit_ir` 贴着
> `SLOT_TEMP` 上限，**不能给它加局部变量**（f64 发射整段抽成 `_emit_f64`）。
>
> **v2.56 再压一档（本机已快于 C）**：① `movsd xmm,xmm` 是部分寄存器写，对目标
> 旧值有假依赖 → `movsd xmm0,xmm2; divsd xmm0,xmm1` 把**除法串行化**（15 周期/轮
> vs C 的 4）；寄存器间 f64 搬运一律改 `movaps`。② f64 字面量进**帧常量槽**，
> 序言写一次、循环体里 `divsd xmm0,[rbp+slot]`。主循环 **10 → 8 条**，
> 本机 **22.1 ms vs C 24.5 ms（0.90×，快于 C）**。
> 剩下的差距是"常量在帧里 vs 在 `.rdata`"，要加 f64 常量池 + 重定位。
>
> **顺带挖出一个从 v2.16 就存在的通用 bug**：`dst` 与右操作数落在同一寄存器时
> （`x = 0 - x` / `x = 5 - x` / `x = 3 * x`），发射器先 `_to_reg(d, a)` 再读 b，
> 把 b 覆盖掉了 —— 结果恒为 0（乘法为 a·a）。**stage-0 是对的**，所以只有 qlmc
> 编出来错；差分夹具里没人写过"常量在左、变量在右"。已修 + 新增 `s26_alias`。

**(c) `b9_json`：6.6 倍 → **3.9 倍**（v2.49 修 `&&`/`||`，v2.53 融合越界检查，
v2.57 条件跳转立即数 + 拷贝传播）。**

> **v2.57**：`OP_JCMPI`（`cmp r64, imm32` 一条顶"装载常量 + 比较"两条）——
> `jws`/`jnum` 每字节都要比 `' '`/`'\t'`/`'0'`/`'9'`，以前每个比较都先
> `mov r8d, imm`。实测 `mov imm`+`cmp` 组合从 11 处降到 0 处。再加 `_opt_copy`
> 消掉降级期产生的 mov 链。本机 **29.76 → 26.64 ms（−10.5%）**。
>
> **剩下的主要差距仍是函数调用开销**（见下）。

> v2.53 把"取长度 + 比较"合成一条 `cmp r64, [base±8]`（`b7_sort` −5%、`b1_int` −3%）。
> **剩下的主要差距是函数调用开销**：`jws`/`jstr`/`jval` 每 token 调一次，
> prologue + epilogue 约 14 条指令，C 会内联。要修得加**内联器**（IR 拼接 +
> 变量重编号 + 标签重映射 + 长度变化后的 `vstart`/`vend` 重建）—— 下一个量级的工程。

> 真凶不是"每字节一次越界检查"，而是 **`&&`/`||` 的降级**：`_lower_cond` 不认
> `P_AND`/`P_OR`，条件落到 `_lower_expr` 物化成 0/1 再 `JZ`，每个比较多 6 条
> "规范化"。`jws` 里 `c==32||c==9||c==10||c==13` 编成了 **93 条指令**。
> 改成直接发跳转 + `OP_LOAD8I` 融合 `s[p]` 之后 46.8 → **30.3 ms（1.54 倍）**，
> 代码体积合计 −8.9%、stage-2 459 776 → **395 776 字节**。
>
> **剩下的 4.3 倍**：每字节仍有越界检查（`mov r9,[str-8]; cmp; jb`）＋ 局部变量
> 溢出到帧槽（`jval` 有 6 个局部变量，但只有 5 个变量寄存器）。消除前者要范围
> 分析；消除后者要扩寄存器池（见下）。

#### 2026-11-02 复核（v3.83）：`b1_int` 的真实差距是**分配器多一次寄存器复制**

先做了一次**公平对比**（之前一直拿 stage-0 的 ELF 原生跑 vs qlmc 的 PE 走 wine，
那是不公平的）：

| 产物 | 运行方式 | 耗时 |
|---|---|---|
| stage-0 PE | wine | **65 ms** |
| qlmc PE | wine | **96 ms** |

同为 PE + wine，qlmc 慢 **48%**。所以差距是真的，不是测量口径问题。

**机器码对比**（`dumpasm.py --diff` + 手工解码）：

stage-0 的循环体（**7 条**，条件减用 `cmovns` 无分支）：

```asm
mov  rsi, rdi
add  rdi, 7
mov  rax, rdi
sub  rax, 13
cmovns rdi, rax      ← 无分支
add  rbx, rsi
add  r12, 1
```

qlmc 的循环体（**9 条**，条件减用 `jl` 分支）：

```asm
mov  r8, rsi         ← 多余！分配器多出来的一次复制
add  r12, r8         ← 应为 add r12, rsi
add  r13, 1
add  rsi, 7
cmp  rsi, 13
jl   +4
sub  rsi, 13
jmp  loop
```

**两个差距**：
1. **多一条 `mov r8, rsi`** —— 分配器在"加法点"和"自增点"给同一个 vreg
   （中间值 23）用了**不同寄存器**（r8 vs rsi），于是加法前要复制一次。
2. **条件减用分支而不是 `cmov`** —— 这是 v2.88 有意保留的（文档记着：
   无分支版要多两个临时值，b1 的寄存器池不够会溢出，实测慢 6.6 倍）。

**试过但失败的优化（v3.83，已回退）**：

把 `_mod_ind_apply` 的计数器直接复用 `dst`（省掉 `MOV dst, v` 一条）。
IR 层确实少了一条（`MOV` 变 NOP），但**实测无改善**（新旧都是约 97 ms）——
因为寄存器从 `esi`（不需要 REX）换成了 `r8`（需要 REX），指令反而变长 1 字节，
抵消了省下的那条。**收益为零、风险非零，已回退。**

**下一步（未做）**：要真正收掉那 48%，需要改**分配器的溢出/复制决策** ——
让跨调用区间的值尽量不产生复制。这是核心路径，必须先把"寄存器分配的正确性
判据"建起来（类似 `s26_alias` 那样的针对性夹具），否则改错的代价远高于收益。

#### 2026-11-02 第二次负结果：`flag_loop`（标志位循环 → break）**改错了**

`b9_json` 慢 1.39× 的主因是 **`go` 标志位变量**：`while go == 1 && p < n`
里 stage-0 把 `go = 0` 直接编译成 `jmp 循环出口`，而 qlmc 保留
`CONST go, 0` + `JMP 循环头` + 循环头的 `JCMPI go, 1` —— 每处理**一个字符**
白跑一条 `cmp`。

实现了 `_opt_flag_loop`：找到 `CONST flag, 1` → 循环头 `JCMPI flag, 1` →
体内所有 `CONST flag, 0` 后跟 `JMP 循环头`，把那些 JMP 改成跳出口、把
循环头的 `JCMPI` 换成 NOP。

**IR 层看起来完全正确**（`JCMPI go, 1` 确实变成了 NOP），**但运行时错了**：

| 版本 | 校验和 | 耗时 |
|---|---|---|
| stage-0 | `4010000` | 75 ms |
| qlmc 改前 | `4010000` | 111 ms |
| qlmc 改后 | **`6000`** | **0 ms**（提前退出） |

**错在哪**：`go` 是 **pin 变量**（`let mut go = 1`），我只验证了"它只被
`CONST` 定义"，**没验证"循环外没有其他读者"**。`jws` 里 `go` 的值在循环
结束后虽然不再用，但我的扫描把**整个函数**里所有 `CONST flag, 0` 都当成了
"退出点" —— 包括循环外的、或者语义上不该跳出口的那些。

更本质的问题：这个变换要求**严格的数据流分析**（"`go` 为 0 之后，函数里
还有没有代码依赖它继续保持 0"），而我只做了**局部模式匹配**。局部模式匹配
在控制流变换上是不够的 —— 这正是 §7.4/§7.5 那类"看着对、跑起来错"的形态。

**已回退**。这条要么做完整的数据流分析，要么不做。

**记录的价值**：这次失败给出了明确边界 —— **控制流变换不能只靠局部模式
匹配**，必须有"改动之后谁还读这个值"的完整信息。下一个人要试的话，先建
一个"标志位循环"的差分夹具（`while flag && ...` 里 `flag = 0` 之后还有代码），
再动手。

#### 2026-11-02 正向结果（v3.88）：`flag_loop` 做对了，`b9_json` 1.41× → 1.28×

按上一条留下的前提重做：夹具 `tests/selfhost/s47_flagloop.qma` 已在 v3.87
入库并登记，这一版在这个前提下实现 `_opt_flag_loop`。

**判据从"局部匹配"换成"全函数六条扫描"**（详见 `_opt_flag_loop` 的文档注释）：
进循环时 flag 必为 1 / 体内只有置 0 点写 flag / 体内只有守卫读 flag /
出口在回边之后 / 每个置 0 点后紧跟回边 / 循环头只有一条入边。六条全过才动手。

**第一版仍然错了，而且错得和 v3.84 同一个形状**：把 `CONST flag,0` 后面那条
`JMP ltop` **改目标**成出口。`jws` 上 IR 看着完全正确，s47 立刻翻红：

| 用例 | stage-0 | 第一版 |
|---|---|---|
| `scan_ws("   abc", 0)` | `3` | **`1`** ❌ |
| `scan_ws("     ", 0)` | `5` | **`1`** ❌ |
| `scan_and_report("abcXdef")` | `203` | **`103`** ❌ |

**根因**：`if c == 32 { p = p + 1 } else { go = 0 }` 的两个分支先汇合到同一个
LAB，再**共用同一条回边**。改那条回边等于让 `p = p + 1` 也跳出循环 ——
"这条指令只服务于我要改的那条路径"这个前提**没有被验证**。

**改法**：不动回边，在**每个置 0 点之后插入**一条专属的 `JMP lexit`
（从后往前插，避免下标漂移）。置 0 的路径被截住，其它路径照旧回循环头。

**结果**（公平对比，两边都是 PE + wine，5 次取最小）：

| 基准 | stage-0 | qlmc | 比值 | 改动前 |
|---|---|---|---|---|
| `b9_json` | 76.8 ms | 98.4 ms | **1.28×** | 1.39× |
| `b1_int` | 65.6 ms | 97.3 ms | 1.48× | 1.53× |
| `b2_float` | 101.5 ms | 81.8 ms | 0.81× | 0.79× |
| `b7_sort` | 102.6 ms | 56.6 ms | 0.55× | 0.57× |

**回归**：`tests/qlmc_test.py` 全绿（含 s47 逐字节一致），实测数字见
`06-status.md` §3.126。
`s47` 夹具在**第一次跑**就抓到了那个共享回边的错误 —— 夹具的价值当场兑现，
这也印证了 v3.84 留下的那条"先建夹具再动手"是对的。

#### 2026-11-02 缺陷修复 + 第二次负结果（v3.89）：`b1_int` 卡在寄存器压力，不是 MOV

顺着"分配器多一次复制"这条线查下去，发现**根本不是分配器的问题**：
`_opt` 末尾那段重算 `use`/`ndef` 的代码只清了 `use`、**没清 `ndef`**，
而 `_opt_ndef` 是累加语义 —— 第二次调用后每个 vreg 的定义次数都翻倍，
`_opt_copy` 的 `ndef.get(d) == 1` 判据永远不成立，归纳削减插的
`MOV dst, v` 一条也消不掉。

修完之后 `b1_int` 热循环从 9 条降到 **7 条**（与 stage-0 同构），
但**性能没有变化**（1.48× → 1.49×，在噪声内）：

```asm
; 修完的 qlmc 循环体（7 条，条件减仍是分支）
add  %rsi,%r12
add  $0x1,%r13
add  $0x7,%rsi
cmp  $0xd,%rsi
jl   skip
sub  $0xd,%rsi
jmp  loop
```

stage-0 用的是 `cmovns`（无分支）。**这才是 `b1_int` 真正的卡点**，
而它是 v2.88 有意保留的：无分支版要多两个临时值，寄存器池不够会溢出，
实测慢 6.6 倍。

**所以 §7.31 (a) 的下一步不是"改分配器的复制决策"，而是"降低无分支条件减的
寄存器压力"** —— v3.83 那个方向判断偏了半格。修复本身保留（它是真 bug），
但**不记成性能收益**。

#### 2026-11-02 正向结果（v3.90）：条件减改无分支，`b1_int` **1.49× 慢 → 0.96× 快**

v2.88 试过无分支回绕失败（慢 6.6×），当时的结论是"无分支在这里不划算"。
**那个归因错了半格** —— 真正的原因是那版要**两个 IR 级临时值**
（`t = v-D` 和 `m = t>>63`），`b1_int` 的 `main` 寄存器池（7 个变量 + 4 个
临时）挤不下，溢出到帧槽后热循环多两次访存。

v3.90 换成 `cmovns`（stage-0 一直是这么发的），暂存只用**发射器专用的
RAX**（不参与寄存器分配），**IR 层一个临时值都不多要**：

```asm
add  $0x7,%rsi        ; v += 7
mov  %rsi,%rax        ; rax = v
sub  $0xd,%rax        ; rax = v - 13
cmovns %rax,%rsi      ; v = (v-13 >= 0) ? v-13 : v
```

循环体 **9 条 → 6 条**，与 stage-0 同构。实测：

| 基准 | stage-0 | v3.89 | v3.90 | 比值 |
|---|---|---|---|---|
| `b1_int` | 65.9 ms | 98.0 ms | **63.1 ms** | **0.96×（快）** |
| `b9_json` | 77.1 ms | 98.2 ms | 98.5 ms | 1.28× |
| `b2_float` | 102.0 ms | 81.3 ms | 81.1 ms | 0.80× |
| `b7_sort` | 99.0 ms | 56.6 ms | 57.3 ms | 0.58× |

**踩到的坑（两个）**：

① `cmovns` 的语义是"src 最高位为 0 时 dst = src"，所以 src 必须是
**减完**的值、dst 是**原值**。第一版写反了，`b1_int` 从 `119999988` 变成
`-1199999940000000`。

② **内联发射把 `_emit_ir` 的帧顶爆**。本地 106/106 全绿，CI 的 Windows 侧
当场红：`当前函数：_emit_ir / 需要 417 个槽（已用 416，本次要 1）`。
`_emit_ir` 本来就贴着 `SLOT_TEMP`(416) 上限（第 8489 行注释记着 v2.55 那次）。
**本地测不出来** —— Linux+wine 下 stage-3 编自己本来就栈溢出，
`bootstrap_test.py` 第 1 级走的路径和 CI 的 Windows 原生不同。
照 v2.55 的先例抽成独立函数 `_emit_csubns` 后，帧回落，
**第 3 级不动点（stage-2 == stage-3）反而第一次跑通了**。

**这条教训要记住**：`_emit_ir` / `_emit_f64` 是**帧敏感区**，往里加局部变量
必须先在 CI 的 Windows 上验，本地绿不算数。

新夹具 `s48_csub.qma` 钉回绕的边界（`v` 恰好等于 `D`/`D-1`/`D+1`/`2D-1`
时都必须只减一次）。减错一次是静默错值，只有逐字节差分能抓。

**教训**：**"这个优化不划算"要归因到具体机制，不能停在"这个形状不行"。**
换个只要一个发射器暂存的写法，同一个优化立刻从 −6.6× 变成 +35 ms。

**剩下的 1.26~1.28×** 是 `jws`/`jstr`/`jval` 的**函数调用开销**（每 token 调一次）。

#### 2026-11-03 第三次负结果（v3.93）：冷变量踢回栈槽 —— `b9_json` 只快 0.02×，`b1_int` 反而退化 0.10×

先定位到具体差距：**qlmc 的 `jws` push 7 个 callee-saved，stage-0 只 push 3 个**。
内循环体两边**逐条相同**（4 条 `cmp/je` + `add` + `jmp`），所以差距全在
prologue/epilogue —— 每个被占用的寄存器一来一回 2 条指令，每 token 差 8 条。

`jws` 有 6 个变量、池是 7 个，全进了寄存器。其中 `p0`（拷进局部后不再碰）
和 `c`（读一次就比完）**只用一次**，放寄存器是纯浪费。

实现了「把 `ucnt <= 1` 的标量踢回帧槽」：

| 基准 | v3.92 | v3.93 | 结论 |
|---|---|---|---|
| `b9_json` | 1.28× | **1.26×** | 只快 0.02× |
| `b1_int` | **0.93×（快）** | **1.03×（慢）** | **退化 0.10×** |
| `b7_sort` | 0.58× | 0.60× | 退化 |
| `b2_float` | 0.80× | 0.79× | 噪声内 |

`jws` 的 push 确实从 7 降到 3（帧从 0x28 涨到 0x48），但**踢出去的变量在循环里
多了访存**，收益被吃掉；而 `b1_int` 那种延迟敏感的循环直接被打回慢。

**已回退**。这是 v2.88（无分支回绕慢 6.6×）之后**同一个机制**的第三次复现：

> **寄存器池紧张时，"省一条 push" 换 "循环里多一次访存" 永远不划算。**

**剩下的路只有内联器**（每 token 一次调用 → 零次）。那是 IR 拼接 + 变量重编号 +
标签重映射 + 区间重建，是另一个量级的工程，且控制流变换是 v3.84 / v3.90 两次
翻车的地方。**当前判断：收益（1.26× → 可能 1.0×）与风险不匹配，暂不做。**

**(d) `b4_array` 差 3.5 倍 → 内存带宽。**
200 万元素 = 16 MB，超出缓存；v2.46 把每次访问的地址计算从 6 条指令降到 0 条，
实测只快 5%（32.8 → 31.2 ms）。**这个不是编译器能改的**，记在这里是为了别再来
优化它。

**(e) 部分已修（v2.50）：变量寄存器改为"按使用次数"分配。**

> 先做了这一条，因为它比扩池**安全得多**且收益相近：`_alloc_vars` 扫一遍 IR 数
> 使用次数，贪心把寄存器从"最闲的变量"换给"最热的槽内变量"。`b7_sort` −19%、
> `b9_json` −7%。详见 v2.50 的 CHANGELOG。

**已修（v2.51）：`RDI`/`RSI` 已加进变量寄存器池（第 6/7 个）。**

> 前提是先审计干净：capstone 扫 `.text` 找"目的操作数（REG **或 MEM**）触及
> rsi/rdi"的指令。**第一版只查 REG，漏了 `__memset` 的 `mov byte [rdi],0`**，
> 3 个用例当场崩。最终只有 3 个例程碰它们：`__memcpy`/`__memset` 换 `r8`/`r9`，
> `__str_cat` 自己 push/pop。新增回归夹具 `s24_varreg`（9 变量 + 循环里调
> memcpy/str_cat）。stage-2 −1.3%、并发加速比 3.30× → 3.85×。
> 基准单项收益不大（热函数大多只有 5 个变量），价值在大函数与 qlmc 自己。

**（以下为当时的分析，保留作背景）**
Win64 里它们是 **callee-saved**，现在只用 `RBX + R12-R15` 五个。`jval` 这种 6 个
局部变量的函数会把热变量溢出到帧槽（每轮两次内存往返）。障碍很具体：`__memcpy` 是**手写字节循环**直接用 `RSI`/`RDI` 当指针（不是 `rep movsb`），
`_gen_str_cat` 也拿它们当临时寄存器，调用点还有 5 处。**漏改一个就是静默改值**
（变量被例程悄悄改掉、不崩溃）。正确顺序：先用反汇编脚本机械审计所有 `_gen_*` 的
寄存器用法 → 给用到的例程加 `push rsi/push rdi` + `pop`（`__str_cat` 里有调用，
要注意 16 字节对齐）→ 再扩 `_cs_reg`/`_cs_index`。收益估计 10–15%。

### 7.32 已修（v2.59）：LICM 默认开启 —— 两个潜伏 bug 一起挖出来

**现象**：`opt_licm` 从 v1.5.1 起默认关闭，理由写在 `_skip_pass()` 里：
"外提在 QuIR 层语义等价（A64 模拟器同程序全绿），但触发 x64 线性扫描
分配器的布局敏感 bug，表现为越界写段错误"。这条记录把根因指向**分配器**，
而分配器一直是清白的。

**最小复现**（`build/licm/t1.qma`，就是 `mem_store8` 往返）：

```quelmara
fn main() {
    let p = mem_alloc(64)
    let mut i = 0
    while i < 64 { mem_store8(p, i, i + 1); i = i + 1 }
    let mut k = 1
    while k <= 8 { mem_copy(q, p, k); print(mem_load8(q, k - 1)); k = k + 1 }
}
```

| 编译器 | LICM | 输出 | 说明 |
|---|---|---|---|
| 未修 | 关 | `1 2 3 4 5 6 7 8` | 正常 |
| 未修 | 开 | `0 0 0 0 0 0 0 0` | **静默错值**（不是崩溃，所以更难发现） |
| 已修 | 开 | `1 2 3 4 5 6 7 8` | 正常 |

全量回归（未修 + `QLM_ENABLE_LICM=1`）里 `t113_csv` 也会挂在
`assert failed: 三列`——CSV 解析拿到的字段数与实际不符。**越界写只是
同一根因的极端形态**：写错的字节一旦是长度/偏移，后续就拿它去索引。

**定位过程**（工具全部用 Quelmara 写，见 `docs/00-convention`）：

1. `--dump-ir-json`（新增）把 LICM 开/关两份 QuIR 导出成 JSON；
2. `tools/qlm_licm_audit.qma` 读两份，输出逐 vreg 的 def/use/活跃区间、
   复算线性扫描（含回边扩展、跨调用约束、溢出槽），并报三类问题：
   同寄存器区间重叠 / 溢出槽复用 / **`store8` 的 base+index+src 都 <8 且
   src 落在 4..7**；
3. `build/licm/xcheck.py` 用编译器自己的 `allocate()` 复算同一份 JSON，
   与工具输出**逐 vreg diff** —— 两边完全一致，**分配器没有区间重叠、
   没有槽复用**；
4. 于是"布局敏感"的解释只剩一个：LICM 改变活跃区间 → 改变分配结果 →
   让某个**编码层**的潜伏 bug 现形。工具的第三类报告直接指到
   `store8 base=rbx index=rsi src=rdi`。

**根因**：`Enc.mov8_mr` 用 `rex(r=src, x=index, b=base)` 生成前缀，而
`rex()` 在 w/r/x/b 全为 0 时返回**空串**。此时 `88 /r` 的 reg 字段
4..7 不是 `spl/bpl/sil/dil`，而是 `ah/ch/dh/bh` —— 存的是**另一个寄存器
的值**。分配池里 `rsi`/`rdi` 正是 caller-saved 的前两个，字节存储的
"值"极容易落到它们身上（`tests/t144_licm_bytes.qma` 里四条 store8 全是
`src=rdi`）。同一个坑 `setcc` 早就单独处理过（`if 4 <= dst8 <= 7: 0x40`），
`mov8_mr` 漏了。

**修法**：

```python
r = rex(r=src, x=index, b=base)
if not r and 4 <= (src & 7) <= 7:
    r = b"\x40"          # 强制 REX，让 4..7 落在 spl/bpl/sil/dil
self.emit(r, b"\x88", modrm_mem(src, base, index, scale, disp))
```

---

**(B) 第二个 bug：`loop_regions` 按"一条回边一个 region"，多回边时区间残缺**

修完 (A) 之后 `t113_csv` 仍然挂在 `assert failed: 三列`，说明还有独立的
第二个错。最小复现（`build/licm/m2.qma`，两行 CSV）：

```quelmara
let r1 = csv_parse("a,b,c\r\n1,2,3\r\n")
print(len(r1))          // LICM=0: 2    LICM=1: 2
print(len(r1.get(0)))   // LICM=0: 3    LICM=1: 5   ← 多出两列
```

用审计工具 diff 两份 QuIR，外提的 13 条指令里有 `('mov', 178, 14)`：
`v14` 在函数里定义了**两次**（@38 与 @298），而 `v178` 只定义一次。
LICM 的条件 2 只看**目标** vreg 的定义次数，操作数由条件 1 检查
"是否在循环内定义"——`v14` 的第二次定义在 @298，**没被算进 region**。

原因：`csv_parse` 的 while 头有 **7 条回边**（114/121/134/145/185/303/317，
`continue` 与多个 `if` 分支各跳一次）。旧的 `loop_regions` 是
"一条 `jmp` 一个 region"，同一个 h 重复出现 7 次、每次只覆盖到**某一条**
回边。LICM 处理 `(h=56, b=185)` 时，region 只到 185 —— 看不到 @298 对
`v14` 的赋值，于是把循环携带的值当成不变量提到循环外。

**修法**：按循环头合并、取**最远的回边**：

```python
best = {}
for i, ins in enumerate(fn.instrs):
    if ins[0] == "jmp" and ins[1] in labs:
        h = labs[ins[1]]
        if h < i:
            if h not in best or i > best[h][0]:
                best[h] = (i, ins[1])
return sorted((h, b, lab) for h, (b, lab) in best.items())
```

区间 = `[循环头, 最远回边]`，会把"跳出路径上的指令"也算进循环体
（它们确实在回边之前），对**所有** 8 个用 `loop_regions` 的 pass 都只会
更保守。回归：`tests/t145_licm_multiedge.qma` 在旧实现 + LICM=1 下断言
失败，新实现下 LICM 开/关都通过。

**验证**：`tests/t144_licm_bytes.qma` 在"关掉那两行"的编译器上、LICM=1
时断言失败；打开后 LICM 开/关都通过。默认配置与 `QLM_ENABLE_LICM=1`
产物**逐字节相同**，`QLM_DISABLE_LICM=1` / `QLM_SKIP_PASSES=opt_licm`
与关闭一致。

**教训**：

* 把"布局敏感"当成根因，等于承认"不知道"。真正的解释是**某个只在特定
  分配结果下才成立的编码假设**。差别在于：前者只能关掉优化，后者能修。
* **字节寄存器 4..7 必须显式 REX** 这条规则，凡是有 8 位 reg 字段的
  指令（`88 /r`、`8A /r`、`setcc`、`movzx` 之外的裸字节操作）都要过一遍。
  目前全库只有 `mov8_mr` 与 `setcc` 两处，后者本来就对。
* 差分测试必须覆盖"**值来自变量**"的字节存储：常量会被 `mov imm` 走
  `SCRATCH(r11)`，REX 一定非空，永远测不出这个坑。
* **"循环区间"不是"一条回边"**。`continue`、循环体里多个 `if` 各自跳回
  头部，都会给同一个 label 加回边。任何拿 `(h, b)` 当区间用的 pass 都必须
  取**最远的回边**，否则看到的是残缺循环 —— 而残缺循环的后果是"把循环
  携带的值当不变量"，是**误编译**，不是性能问题。
* 一个"默认关闭的优化"背后可能有**多个**独立原因。修掉第一个（mov8_mr）
  之后 `t113_csv` 仍然红，第二个（loop_regions）才露出来。别急着宣布
  根修完成 —— **把回归跑到底**再说话。

### 7.33 ✅ 已修（v3.75）：qlmc 的"第 5 个及以后的 f64 形参"传错

**收口版本 v3.75**。真因在**分配器**：f64 的 XMM 分配带一个
`crosses == 0` 前置条件，而 `CALL` 返回值的活跃区间必然包含那次调用本身
（`crosses > 0` 恒成立），于是 f64 返回值从来拿不到 XMM，被分到通用
寄存器一路当整数搬，接收侧再转回 XMM 时已是垃圾。

修法：跨调用的 f64 分**非易失** XMM6..XMM15（`_emit_fn` 序言/尾声本来
就按 vloc 统一保存恢复）。顺带补 `OP_STKARG` 的 XMM 分支 —— 它以前
只有"通用寄存器"和"帧槽"两条路，值住 XMM 时会把 XMM 编号当通用寄存器
号编。新增 `movsd [rsp+disp32], xmm`（`F2 0F 11 /r`）编码器，**必须带
SIB 字节**（RSP 当基址）。

**验证**：`f(1,2,3,4,3.5)` 由 `0` 变 `3.5`；差分夹具
`tests/selfhost/s41_f64stk.qma` 与 stage-0 逐字节一致（5 种形态）；
差分 94/94；自举等价性 35/35；不动点 PASS；覆盖率 69/69。

---

#### 原始记录（v2.80 发现时，留作背景）

写解释器时撞上的：一个七参数的函数，第 7 个形参是 `f64`，实参传的是结构体
字段的值，函数里读出来是**垃圾位模式**（`2.017232e-316` 这种 denormal），
不是崩溃也不是 0 —— 典型的"栈上实参没按 double 落位"。

最小复现（`build/probe/v6.qma` 的形状）：

```quelmara
struct Tok { k: int, n: int, f: f64, s: str, line: int }
struct Nd  { k: int, a: int, b: int, c: int, n: int, f: f64 }

fn mknd(nd: vec[Nd], k: int, a: int, b: int, c: int, n: int, f: f64) -> int {
    nd.push(Nd { k: k, a: a, b: b, c: c, n: n, f: f })
    return len(nd) - 1
}

// main 里：let i = mknd(nd, 21, 0, 0, 0, 0, t.f)   → nd[i].f 是垃圾
```

Win64 前 4 个整型实参走 RCX/RDX/R8/R9，第 5 个起在栈上；`f64` 走 XMM0-3
之后也在栈上。所以嫌疑集中在 **`_emit_call` 的栈实参布局**：按 8 字节槽
顺序写，但 f64 是否按"双精度 8 字节"落位、以及混合整型/浮点时的槽位计数
是否与 ABI 一致，需要对着 `t148_f64_xmm` 那套差分再加一条"7 参混合"夹具。

**当前绕法**（解释器就是这么写的）：不让 f64 出现在第 5 个及以后的位置 ——
`bootstrap/interp/qlm_interp.qma` 把浮点字面量放进 `fp: vec[f64]` 池，
节点里只存下标。**绕法不是修复**：真实程序里七参函数并不罕见，这条要在
qlmc 里修掉，并加一条差分夹具钉住。

### 7.34 已修（v2.85，症状）：qlmc 在**编译错误路径**上 SIGSEGV（v2.82 发现，qlmc 侧）

编译一个语法错的源文件时，qlmc 会先**正确打印**诊断，然后进程以访问违例结束
（bash 报 139 / `0xC0000005`）：

```
$ build/qlmc.exe build bad.qma -o bad.exe
qlmc: line 3: 期望表达式
Segmentation fault (exit 139)
```

**不是 v2.82 引入的**：`build/qlmc_v81.exe`（v2.81）逐字复现，`--no-opt`、`-j1`
也一样。而同样形状的独立小程序（`eprint` + `exit(n)`，包括深递归里、包括带聚合
形参）都干净退出 —— 所以嫌疑在 qlmc 自己的错误路径上下文（parser 深递归里的栈
状态），不在 `exit` 本身。

影响：退出码非零是对的（CI 判据不受影响），但**每次编译错误都留一个崩溃**，
用户看到的是"编译器挂了"而不是"你的代码第 3 行有问题"。这条要修。

**v2.85 已修（症状）**：`_fail` 不再走 `ExitProcess`，改走
`TerminateProcess(GetCurrentProcess(), code)`。排除过程见
`docs/versions/v2.85/CHANGELOG.md`：不是 exit 本身、不是 `eprint`、不是栈深度
（帧 ≤200 字节）、不是聚合形参 —— 只有"表达式解析器深处"这一条路径崩，
崩在**系统 DLL 的地址空间**里（AV 读 0xFFFF…FFFF），所以定性为
`ExitProcess` 的 loader 关闭流程（模块表遍历 / DLL DETACH）在那条栈上出问题。
`TerminateProcess` 跳过整个关闭流程。

**根因仍未定位**（本机没有 cdb/WinDbg）。判据：把 `_die` 换回 `exit`，
`tests/qlmc_test.py` 不会红，但手工编一个语法错的文件就会看到 139。

### 7.35 已修（v3.14）：自旋等待被 LICM 编成死循环

**现象**：任何 `while mem_load64(p, 0) != 0 { spin_hint() }` 形状的循环都挂死。
最小复现 10 s 不退出；`bench/wg_bench.qma` 的纯自旋对照组 300 s 不退出。

**根因**：`opt_licm` 允许对"纯读循环"外提 `load`，而 `readonly` 的判据是
"循环里没有 call / store / atomic"。`spin_hint()` 发射的是 `('pause',)`，
`vreg_mentions` 里它的读写集都是空 —— 于是自旋循环被判成纯读循环，
`load` 被提到循环头之前，循环里每轮比较的都是同一个旧值。

**这条判据从原理上就是错的**：自旋等待的正确性恰恰来自**别的线程**在写同一块
内存，循环体自己当然不写。"循环体有没有写"不是"这块内存会不会变"的依据。

**修复**：`readonly` 的排除集加上"等别的线程"的指令（`pause` / `yield` /
`rdtsc`）。没有采用更激进的"循环里有 load 就不外提"——那会把 v2.60 起的收益
全吐回去（`a[i]` 的句柄/长度 load 外提是 b4_array / b7_sort 的大头）。
紧循环里没有 pause/yield/系统调用，单线程内确实不可能有人改那块内存。

**证据链**：`tests/t169_spin_wait.qma` 对修复前的代码 15 s 不退出、修复后
`spin wait ok`；`bench/gbench.qma` 8 个形状 A/B 各 3 次，除 0.3 ms 的
`nested`（±20% 噪声区）外全部落在 ±3%。详见 `versions/v3.14/CHANGELOG.md`。

**教训**：`check_suspicious_loops` 早就在对这段代码报
`warning: possible infinite loop ... guard variable never updated in body`，
而它是对的。但它是 `warning:`、不影响退出码，于是被当成背景噪音。
**一条从不影响退出码的告警，迟早等于不存在。** 本版没有把警告改成硬失败
（要先清干净现存告警），但判据记在这里：下次看到这条警告，先怀疑编译器。

### 7.36 已修（v3.49）：qlmc 的 `udp_sendto` 崩在"把普通整数当指针解引用"

**原始现象**（v3.44 发现）：qlmc 编出的程序里，`udp_sendto(fd, ip, port, data)`
一执行就 `0xC0000005`，而且**连函数体第一条指令都执行不到** —— 在
`_bi_udp_sendto` 开头插的 `OP_PRINT` 标记（301）打不出来。函数体整段跳过时正常。
同一份 `.qma` 用 stage-0 编出来完全正确，所以是 qlmc 的代码生成缺陷。
数字见 `06-status.md` §3.94。

**v3.44/v3.45 的排除表**（每条都有对照实验，结论仍然有效 —— 全不是根因）：

| 假设 | 实验 | 结论 |
|---|---|---|
| IAT 槽位错 | dump PE 导入表 | ❌ `sendto` 在第 9 个槽，与 `I_SENDTO` 对得上 |
| 栈实参偏移错 | 试 `32/40`、`0/8`、改用 `_emit_call_args` | ❌ 三种都崩 |
| 实参寄存器冲突 | 所有实参 `_pin` 成变量 | ❌ 仍崩 |
| 帧不够大 | 函数开头加 dummy alloc 撑帧 | ❌ 仍崩 |
| `OP_LEN` 算长度 | 换成常量 `3` | ❌ 仍崩 |
| 字面量 vs 拼接串 | 两种都试 | ❌ 都崩 |
| 实参求值顺序 | 逐条 lowering + pin | ❌ 仍崩 |
| `STKFREE` 被 pass 吃掉 | v3.45 机器码里找不到 `add rsp,48` | ❌ 看错路径，无关 |

**真正根因（两条，都在 v3.49 找到）**：

**（1）`OP_ADDRF` 把普通整数当指针 —— 这才是 `0xC0000005` 的来源。**

`OP_ADDRF` 的语义是 `dst = a 的**值** + imm`（把 `a` 当基址）。v3.44 的 v4
分支写的是：

```
ADDRF s4, ip, 0      // ip 是普通 u32（127|1<<24 = 0x0100007F）
COPY  d4, s4, 4      // 从地址 0x0100007F 读 4 字节
```

`sinp` 是 `RT_ALLOC` 出来的指针，所以 `ADDRF sinp, 4` 是对的；但 `ip` 是**值**，
`ADDRF ip, 0` 会生成 `lea rX, [rIp]` = 地址 `0x0100007F`，随后 `COPY` 从那里
读就必然 AV。这解释了为什么"崩在 `_emit_call_args` 之前、连第一条 PRINT 都打
不出来"—— 崩溃点其实在构造 `sockaddr` 的**地址段**，比调用更早。

修法：`ADDRF sinp, 4` 拿缓冲内地址，再把 `ip` 当值 `STORE` 进去（写 8 字节无害，
`sockaddr_in` 的 8..11 本来就是必须为 0 的填充区）。

**（2）端口写错位置 + 字节序拆反 —— 不崩，只是静默发错端口。**

第一版把两个端口字节都写到偏移 `+2`（`[3]` 恒为 0），于是 `39482 = 0x9A3A`
变成 `0x9A00 = 39424`。第二版改对了偏移，却又把 `hbe`（**已经**是
"按小端存下去正好是网络序"的 u16）拆成 `[2] = hbe>>8`、`[3] = hbe&255`，
字节顺序反转成 `0x3A 0x9A` = 14986。

**这条最危险**：`sendto` 照样返回发送字节数（`n=3`），程序不崩、返回值正确，
只有"包根本没到对端"这一个症状。**没有差分对端就永远抓不到。**

修法：整字 `STORE` 到偏移 2，不拆字节。

**收口证据（v3.49）**：

* `tests/t192_qlmc_udp_send.qma` + `tests/udp_send_e2e_test.py`：三个 datagram
  逐字节比对 + 库层 `udp_send_str` + 非法地址返回 -1 + 同 fd 反向收，全绿；
* `tests/t193_qlmc_udp6_send.qma` + `tests/udp6_send_e2e_test.py`：v6 发送侧全绿；
* qlmc 覆盖 `std/` **49 → 51**（`std/net/udp.qma` 与 `std/net/udp6.qma` 同时解锁）。

（具体数字见 `06-status.md` §3.99。）

**顺带修的第三个缺陷（`\xNN` 字面量转义）**：qlmc 的词法器原来只认
`\" \\ \n \t`，`\xNN` 落进 `else` 分支只取 `chr(e)` —— `\` 被吞掉只剩 `x`，
`"\x00"` 变成 `"x00"`（3 个字符）。16 字节 IPv6 地址字面量因此膨胀成 48 字符，
`udp_sendto6` 收到垃圾地址。v3.49 按 stage-0 的 `qlm_index.py` 补上（非法十六进制
退回字面量 `x`，与 stage-0 的 `except ValueError: pass` 同口径）。

**方法教训**（v3.44 已经记过一次，v3.49 再次应验）：

1. **诊断工具必须建在假设之前**。v3.45 写了 `irdump`，但只做到"能看 IR"；
   v3.49 才补上 `CALLIAT imm=N(符号名)` 和"能 dump 出实际发射的 imm/offset"，
   一加上就直接看见了 `ADDRF a=78`（78 是 `CONST 16777343`）这个铁证。
   重编 qlmc 要 2 分钟，40 轮 ≈ 80 分钟纯等待。
2. **返回值正确的 bug 比崩溃更难抓**。端口字节序那条不崩、返回 3，
   只有独立实现的对端逐字节比对才暴露。差分测试不是"锦上添花"。
3. **`OP_ADDRF` / `OP_STORE` / `OP_COPY` 的 base 操作数必须是指针**。
   这是 v3.49 之后要反复检查的一类错误：IR 层面完全合法（`ADDRF dst, a, 0`），
   只有运行时才炸，且炸在离出错点很远的地方。

### 7.37 已修（v3.48）：`file_size` 恒失败 —— `I_CREATE` 名字误导，不是 `_pin` 的问题

**原始现象**（v3.46）：实现 `file_size(path)` 时 `CreateFileA` 恒失败，
`file_size` 返回 `0xFFFFFFFF`。

**v3.46 的错误归因**：当时 irdump 看到 `CreateFileA` 的第 6/7 个实参拿到
同一个 vreg，于是判断成「`_emit_call_args` 对同一 vreg 出现在多个实参位置
处理不一致」。**这是错的。**

**真根因**（v3.48）：`I_CREATE = 4` 指向 `iatb.get(0) + 24` = kernel32
`slot[3]`，而导入表里 `slot[3]` 是 **`CreateThread`**。`I_CREATE` 是历史
命名，它一直是 `CreateThread`（`spawn` 用的）—— **`CreateFileA` 从来不在
内置导入表里**。

所以 v3.46 的 `file_size` 实际是在调 `CreateThread(path, GENERIC_READ, ...)`，
参数全错，返回 0 完全合理。加一条临时诊断打印返回值才看到是 **0**（不是
`-1`，也不是有效句柄）—— `CreateFileA` 失败应当返回 `INVALID_HANDLE_VALUE`，
返回 0 说明调用根本没到达它。

**修复**：新增 `I_CREATEFILE = 16`（真正的 `CreateFileA`）和
`I_READFILE = 17`。`I_CREATE` 保留原名（改名会牵动 `spawn`），
但在 `I_CREATEFILE` 旁写了注释警告。

**教训**：`irdump` 只显示 `CALLIAT imm=N`，**不显示 N 对应哪个 API** ——
这是个工具缺口。怀疑 IR 生成之前，先核对 IAT 槽到底指向哪个符号。

**这是本项目第二次因为「常量名与实际语义不符」浪费一整版**
（上一次是 v3.45 的 `_op_name` 表错位）。两次都是「工具给出的信息看着
合理、实际是错的」，然后据此推导出错误结论。

**改进建议**（未做）：`irdump` 对 `CALLIAT` 应该同时打印符号名，
形如 `CALLIAT imm=16(CreateFileA)`。这需要一张 `I_* → 符号名` 表，
与 `_reg_k32b` / `_reg_ws2` 的 push 顺序对齐 —— 又是一处"两处必须同步"，
但收益是所有 IAT 相关的排查都不用再去 dump PE 导入表。

### 7.38 已修（v3.50）：`S_FOREACH` 编号与 `S_BREAK` 撞车

**现象**：v3.50 加 `for k in <vec>` 时，任何带 `break` 的循环都让 qlmc
**自己**在编译期崩成 `quelmara: vec index out of bounds (fail-fast)`。
连 `for i in 0..3 { if i == 1 { break } }`（完全没用新语法）也崩 ——
说明是既有代码被新常量影响，不是新降级逻辑本身的问题。

**真根因**：新加的 `const S_FOREACH = 19` 与 `const S_BREAK = 19` 撞号。
于是 `break` 节点（op=19）被当成 `S_FOREACH` 降级，qlmc 把 `break` 的
`a` 字段（-1）当集合表达式去求值，在 `fc.nodes.get(-1)` 上越界。

**定位过程**（值得记下来）：连猜三轮都错（`_try_var` 的 -1 哨兵、
`_loop_push` 的 `> d*2` 边界），每轮 2 分钟编译。最后靠**注入探针**
打印 `nd.op` 才一眼看出 `op=19` 同时是 `S_BREAK` 和 `S_FOREACH`：

```
PROBE ENTER-STMT op=19 id=5 nodeslen=11
quelmara: vec index out of bounds (fail-fast)
```

**教训**：这是本项目**第三次**因为「常量编号/名字与实际语义不符」浪费轮次
（前两次：`I_CREATE` 其实是 `CreateThread`、`_op_name` 表错位）。加新 opcode
后必须 `Select-String '^const S_'` 把全表核一遍 —— 编号区间并不连续，
"看着空"不等于真的空。

**同时修掉的既有 bug**：`_loop_push` 的边界写的是 `len(fc.loops) > d * 2`，
但 `set(d*2+1)` 要求长度至少 `d*2+2`。长度恰为 `d*2+1`（奇数）时会越界，
而"奇数长度"正是嵌套循环里内层刚 pop 完的常态。已改成 `> d * 2 + 1`
并在长度不足时补齐到偶数。

### 7.39 ✅ 已修（v3.52）：qlmc 不支持**跨模块 const**

**现象**：`import m` 之后引用 `m` 里声明的 `pub const MX = 42`，qlmc 报
`未定义变量 MX`。`std/ws`（`ST_H0`）、`std/sse`（`ST_H0`）两个模块卡在这里。

**根因**：qlmc 的 const 引用替换（`_const_idx` → `E_NUM` / `E_STR`）发生在
**解析期**，而 `parse` 是按 import 顺序**逐个文件**调用的：当前文件解析时，
被 import 的模块的 const 还没进 `p.cname`。

stage-0 用**两遍解析**解决（`load_program` 第一遍收集各文件 const，
第二遍带着全集重解析，见 `qlm.py` 的 `consts=` 种子参数）。qlmc 没有这一层。

**修法（v3.52 已落地）**：三段式解析 —— `_prescan_imports` 先收路径，
循环装载各模块（先 `_prescan_consts` 再 `_prescan_imports`），最后统一 `parse`。

**踩到的坑**：`parse` 的 const 分支原来是**无条件 `p.cname.push(...)`**，
而预扫描已登记过一遍，于是表里出现重复项 —— `_const_idx` 返回第一项
（预扫描只认简单字面量），复杂初值的真实结果永远读不到。后果是**静默错编**：
stage-2 产物与 stage-1 不等价，且它编任何文件都报 `编译缓冲不够`。
改成 upsert 后恢复。

**顺带发现（v5.57 补正口径）**：stage-0 对跨模块 const 的支持是**分裂**的，
不能笼统写成"不支持跨模块 const"：

| 形态 | stage-0 | 说明 |
|---|---|---|
| `fn` 体内引用别的模块 const | ✅ | `load_program` 两遍解析：第一遍收集各文件 const，第二遍把全集灌进 `Parser(consts=…)` |
| `const` 初值里引用别的模块 const | ❌ | 第一遍 `_consts_of` 逐文件独立解析；`const A = K`（K 来自 `import m`）报 `const A 的算术引用了未声明的 'K'（const 按声明序求值）` |
| `pub const` | ❌ | stage-0 的 `pub` 只支持 fn/struct/enum/interface，`pub const` 连解析都不过 |

v5.57 的 std 分档收口就是按这个边界绕开的：`std/x11.qma` 的三个事件掩码
保持**模块私有**，`std/gfx_elf.qma` 在 `gfx_elf_bk_open` 的**函数体内**
引用它们，不再写成 `const EVC_* = X11_*_MASK`。原始报错与修法见
`docs/reports/STD-RED-REPORT.md` §6.3、`docs/06-status.md` §3.102；`std/x11.qma` 的
const 段注释也钉住了这三条。

所以"跨模块 const"这个特性仍是 qlmc 独有的强项（qlmc 的 `_prescan_consts`
能处理 import 进来的 const），只能做自检不能做差分（见
`tests/modconst_test.py`）；方向不变：不为"能差分"把 qlmc 弄坏。
版本记录：`docs/versions/v3.52/CHANGELOG.md`。

### 7.40 已修（v3.55）：qlmc 不支持 `for k in <map>`

**现象**：`for k in m`（m 是 map）报 `qlmc: for k in ... 目前只支持遍历 vec`。
`std/kv`、`std/set` 两个模块卡在这里。

**根因**：v3.50 只实现了 vec 遍历（用现成的 `_vec_field` + `_vec_elem_addr`，
零新增运行时）。map 遍历需要三个运行时例程：

| 例程 | 作用 | stage-0 对应 |
|---|---|---|
| `map_cap(h)` | 桶数 | `qlm_map_cap` |
| `map_state(h, i)` | 槽位状态（1 = 占用） | `qlm_map_state` |
| `map_key_at(h, i)` | 第 i 槽的键 | `qlm_map_key_at` |

`std/kv` 的 `_clear` 还要求"边遍历边删"安全 —— stage-0 的实现是**先收键
再删**（注释写明"边遍历边删会破坏探测链"），照抄即可。

### 7.41 ✅ 已修（v3.77）：const 名直接当方法接收者时不内联（stage-0 侧）

**收口版本 v3.77**。真因是**两条代码路径用了不一致的判据**：

`parse_primary` 的 const 内联条件排除了 `.`（因为 `A.b` 可能是命名空间
路径），但下面的 `while` 循环**已经**会区分 `.NAME`（路径）与 `.NAME(`
（方法调用，遇到就 `break`）。于是 `A.to_str()` 既没被内联、也没被当路径，
落到 lowering 就成了"未定义变量 A"。

修法不是"再加一个特例"，而是让内联判据与 `while` 循环的判据**对称**：
`.` 之后是 NAME 且再之后不是 `(` → 路径（不内联），否则内联。

**验证**：`A.to_str()` 输出 `64`；路径形态（`Action.Keep`）、枚举 match、
`P { x: N }`、`N * 2` 均不受影响；`t194` 与 qlmc 逐字节一致；
差分 45/45；irdiff 121/121。

顺带把 `t194` 里的绕法（`let batch = SC_BATCH` 再 `.to_str()`）去掉 ——
**那条用例本身就是缺陷的回归钉**。

---

#### 原始记录（v3.50 发现时，留作背景）

**现象**：

```quelmara
const A = 64
fn main() {
    print(A.to_str())     // ✗ [qlm] 编译错误：未定义变量 A
    let x = A
    print(x.to_str())     // ✓
}
```

`let x = A` 走的是 const 内联路径，`A.to_str()` 不走 —— stage-0 在
`postfix` 里遇到 `.` 时不查 const 表。qlmc 没有这个问题（v3.50 实测
两边行为不一致）。

**影响**：`tests/t194_qlmc_syntax.qma` 被迫写成 `let batch = SC_BATCH`
再 `.to_str()`，否则差分测试在 stage-0 侧就编不过。

**注意方向**：这里 **qlmc 是对的、stage-0 是错的**。修 stage-0 而不是
把 qlmc 改成一样错 —— 否则等于把一个语言缺陷固化进自举链。

### 7.42 已修（v3.61）：qlmc 不支持**跨模块 struct 类型**

**现象**：`std/tls_net`、`std/httpc_net` 引用 `std/tls_client` 声明的
`TlsClientResult` 时报：

```
qlmc: line 46: 未知类型 TlsClientResult
```

**根因：不是类型系统缺能力，是 parse 顺序把声明可见性绑住了。**

`parse` 是"声明表按顺序增长"的：`_type` 遇到 `Foo` 会去 `_struct_index`
查，查不到就 `_fail("未知类型")`。而原来的顺序是：

```
主文件 parse  →  模块 parse（`_prescan_imports` 的 BFS 序）
```

于是**主文件（或先 parse 的模块）看不见后 parse 模块的 struct**。
`std/httpc_net` 先于 `std/tls_client` parse，它的 `_recv_once(fd, tls,
tr: TlsClientResult, ...)` 必然失败。

对比 v3.52 修的跨模块 **const**（§7.39）：那个是"值当场折叠成节点，
节点定型后补表也没用"；这个是"类型当场查表，查不到直接报错"。
**同一个病的两种形态**，都源于"解析是单趟、且顺序由装载顺序决定"。

**修法：import 图拓扑排序**（`_topo_order` / `_mod_index_of`）。
被依赖的模块先 parse，主文件最后 parse。Kahn 算法，n 很小
（一个程序的 import 闭包通常 < 32），用**扁平依赖矩阵 + 每轮 O(n²) 扫**
实现 —— 不用"边表 + 反向边表"那套：第一版就是栽在方向搞反上
（把入度加在**被依赖方**，于是叶子最后出，顺序退化成原序，症状是
`std/tls_net` 仍然排在 `std/tls_client` 之前）。**方向搞反不会崩，
只会静默错序** —— 这是本轮最贵的 40 分钟。

**为什么不是"预扫描 struct"**：`_type` 解析字段类型时会**递归**调用
`_type`（`vec[Foo]` 要先知道 `Foo`），所以 struct 之间也有依赖。
拓扑序一次性解决整条链，不需要第二趟。

**成环时**：把剩下的按原序追加（不丢模块）。import 成环本身是错误，
但那由 stage-0 报；qlmc 这里只保证"不因为排序而崩或漏 parse"。

**验证**：`tests/selfhost/s37_crossmod.qma`（差分夹具，11 行输出逐字节
一致）。覆盖三件事：跨模块 struct 作形参类型、跨模块写字段（**字段偏移
错位是静默的**，这条最容易漏）、模块函数与本地函数拿同一 struct 时
字段布局一致。

**结果**：`std/tls_net` 解开；`std/httpc_net` 从"未知类型"前进到
"struct 重复声明 `_Ck`"（那是下一个问题，见 §7.43）。

### 7.43 已修（v3.62）：qlmc 不做**模块作用域**（同名私有声明串味）

**现象**（三个模块，同一个根因）：

```
std/httpc_net.qma: line 193: struct 重复声明 _Ck
std/http.qma:      line 413: 函数重复定义 _fail
std/logfile.qma:   line 48:  函数重复定义 _get
```

**根因**：qlmc 完全不做 `pub` 可见性检查（`pub` 当无操作），于是不同模块里
同名的私有声明被当成同一个名字。stage-0 从 v1.99 起有 per-module mangling
（只在真重名时给导入方加 `<模块>__` 前缀），qlmc 没有。

**为什么不能"允许重复、取第一个"** —— 这三对里有两对**签名/布局不同**：

| 名字 | 模块 A | 模块 B | 取第一个的后果 |
|---|---|---|---|
| `struct _Ck` | `std/httpc`：**3 字段** | `std/httpc_net`：**7 字段** | 字段偏移全错 |
| `fn _fail` | `std/http: (int) -> int` | `std/net/reactor: (str)` → void | `str` 当 `int` 传 |
| `fn _get` | `std/log` | `std/logfile` | 这一对恰好完全相同 |

前两个是**静默错编**：不崩、不报错，只是结果错。所以必须真的按模块隔离，
不能靠"签名碰巧一致"。

**修法**：`stt` 尾部加三个模块号区（与 struct / enum / 函数序号平行），
`_struct_index` / `_enum_index` / `_fn_index` 改成两趟解析：

1. 先找"同模块 + 同名" —— 私有声明只在自己的模块里可见；
2. 再找"同名且**全局唯一**" —— 跨模块引用没有重名的声明时走这条
   （`std/tls_net` 用 `std/tls_client` 的 `TlsClientResult` 就是这种）。

第 2 趟必须判"唯一"：同名出现在两个模块里时**不能猜**，返回 -1 让调用方
报错。猜错就是静默错编。

**踩到的坑（值得单独记）**：第一版实现是给 `Fn` 加第 8 个字段、给 `P` 加
三个字段。结果 `fe.mod` 和 `p.mod_id` 都读出一个巨大地址值，且同一函数里
两次读还不一样。逐个排除（8 字段 struct 正常 / 16 字段正常 /
`vec[Struct]` 正常 / 15 形参正常）后确认：**`P` 和 `Fn` 是 qlmc 自身的
高频核心 struct，加字段的代价远超预期**。改成"不动任何既有 struct、
把模块号放进 `stt` 尾部扩展区"后一次通过。

> **在自举编译器里，给核心 struct 加字段是最贵的改动形态之一。
> 优先考虑"塞进已有容器的空余区"，而不是"加一个字段"。**

**验证**：差分夹具 `s38_modscope`（8 行输出逐字节一致，两个模块故意
同名不同签名/布局）；qlmc 差分 39 → 40；覆盖率 64 → 67。

#### 2026-11-01 第一次尝试：**做出来了，但 stage-2 坏掉，已回退**

按上面的清单实际实现了一版，**stage-1 全绿但 stage-2 崩**，回退到 v3.64。
过程与结论值得完整记录 —— 这是本项目最典型的"静默错编"。

**做对了的部分**（都验证过）：

| 项 | 结果 |
|---|---|
| 类型表放进 `stt` 尾部（`VTYPES_BASE`，2048 槽） | ✅ 零新增字段/形参 |
| `TY_VEC + ti`（ti < 2048）仍在 `[0x8000, 0x10000)` | ✅ **8 处区间判断一行没改** |
| 7 处 `ty - TY_VEC` → `_vtypes_elem` | ✅ |
| 4 处构造点（`E_VECNEW` / `args`）改走类型表 | ✅ |
| **parse 期登记、lowering 期只读**（避免 `spawn` 数据竞争） | ✅ |
| `vec[vec[str]]` 语义（含共享句柄、三层嵌套） | ✅ **`2 2 y z 3 7 8 42` 与 stage-0 逐字节一致** |
| `std/csv` 编译 | ✅ 通过（覆盖率 67 → 68） |
| qlmc 差分全量 | ✅ **40/40** |

**坏掉的部分**：stage-1 编译 qlmc 自己得到的 stage-2，**编任何程序都 rc=5 静默崩溃**
（连 `fn main() {}` 都不行）。但 stage-2 的 `dump` 与 `irdump` 都**正常** ——
说明崩在**发射阶段**。

**决定性对照实验**（这一步定住了方向）：

```
v3.62 的 stage-1  编 v3.65 源码 -> stage-2 能正常工作  ✅
v3.65 的 stage-1  编同一份源码 -> stage-2 坏了        ❌
```

同一份源码、同一个大小（668160 B），但 `.text` 差 60 字节 ——
**是 v3.65 的 stage-1 在编译 qlmc 时生成了错误的机器码**。

**找到的具体差异**（反汇编对拍）：

| VA | v3.62 s1 产物（对） | v3.65 s1 产物（错） | 含义 |
|---|---|---|---|
| `0x114c5` | `shl r9, 6`（×64） | `shl r9, 3`（×8） | `vec[Node]` 步长应为 64 |
| `0x1164d` | `imul r9, rsi, 0x38`（×56） | `shl r9, 3`（×8） | `vec[Fn]` 步长应为 56 |

**即"vec 的元素类型被当成标量"** —— `_vtypes_elem` 返回的值让 `_ty_size`
走了 `return 8` 分支。

**顺手修掉的一个真 bug**：`_ty_size` 里 `if ty >= TY_ENUM { return 16 }`
**没有上界**，而 `TY_VEC(0x8000) > TY_ENUM(0x2000)`，所以 vec 句柄被算成
16 字节。这个 bug 一直存在但没暴露（调用方传的一直是元素类型，从没传过
vec 类型）。已改成两头都卡（`>= lo && < hi`）。**但改完 stage-2 仍坏** ——
说明还有第二个原因没找到。

**下一步该从哪查**（留给下次）：

1. 反汇编差异已经定位到 VA `0x114c5` / `0x1164d`，**先从这两处反查是哪个
   函数的哪条 `vec[T]` 访问**（用 stage-1 的 `irdump` 对比同函数的 IR，
   看 `BINI` 的 `imm` 是不是 8 而不是 64）；
2. 重点查**跨模块**场景：`_vtypes_add` 在 parse 期按模块顺序登记，
   而 `TY_STRUCT + si` 里的 `si` 是**全局** struct 序号 ——
   确认 lowering 期 `_vtypes_elem` 读到的 `si` 与 parse 期写入的一致；
3. 考虑 `stt` 在 `_compile_range`（`spawn` 并行）里的可见性：
   类型表写在 `VTYPES_BASE`（7217）附近，**确认没有与 `FMOD_BASE`（3121）
   + `NFN_MAX`（4096）= 7217 的边界重叠** —— 这个算术本身是对的，
   但值得实测一次；
4. 怀疑 `_vtypes_str` 的 `exit(2)` 路径被绕过（stage-2 是 rc=5 不是 2）。

**教训**：类型系统改动必须**先跑通 stage-2**再谈覆盖率。
本轮 stage-1 全绿（40/40 差分 + 68/69 覆盖率 + 嵌套 vec 语义完全正确），
但 stage-2 坏了 —— 如果只看覆盖率就提交，等于把一个**编译器不能自举**
的版本推上去。**`bootstrap_test --strict` 是这类改动的第一道门，不是最后一道。**

#### 第二次尝试（同日）：又找到两个真 bug，stage-2 仍坏

继续排查，又发现并修掉两个**真实缺陷**，但 stage-2 依旧 rc=5。

**bug 2：`TBL_SIZE` 少一个 +1（越界一格）**

```quelmara
const VTYPES_BASE = FMOD_BASE + NFN_MAX      // 7217
const VTYPES_MAX  = 2048
const TBL_SIZE    = VTYPES_BASE + VTYPES_MAX // 9265
```

但类型表的布局是 `stt[VTYPES_BASE]` 存**已用条数**，元素从
`VTYPES_BASE + 1` 起 —— 所以最大下标是 `VTYPES_BASE + 1 + 2047 = 9265`，
而 `TBL_SIZE = 9265`，**正好越界一格**。

已修成 `TBL_SIZE = VTYPES_BASE + 1 + VTYPES_MAX`。

> 这个 bug 本轮**没被触发**（qlmc 只用了 7 条），所以它不是 stage-2
> 崩的原因 —— 但它是一颗定时炸弹，`vec` 形态一多就会静默踩坏相邻数据。

**排查过但排除的假设**（都实测过）：

| 假设 | 结论 |
|---|---|
| 并行（`spawn`）导致数据竞争 | ❌ `-j1` 串行同样坏 |
| 优化器（内联/LICM） | ❌ `--no-opt` 同样坏 |
| `_ty_size` 区间判定（已修） | ❌ 修完仍坏 |
| 跨模块 `si` 偏移 | ❌ 造了跨模块夹具，两个版本都正确 |
| `vec[Node]` / `vec[Fn]` 普通场景 | ❌ 探针程序两个版本都正确 |
| `_vtypes_add` 写入不可见（句柄副本） | ❌ 实测 `main` 能看到 n=2 |
| 7 处 `_vtypes_elem` 调用缺 vec 守卫 | ❌ 逐个核对，守卫链都正确 |

**已确认的事实**（这些是下次的起点）：

* 同一份源码、两个不同的 stage-1 编出的 stage-2 **大小相同**（668160 B），
  但字节不同 —— 差异是**确定性的**，不是竞态；
* 差异在 `.text`，具体形态是 `shl r9, 6`（×64，对）变成 `shl r9, 3`（×8，错）；
* `_ty_size` 这个函数的 IR 在两个 stage-1 下**完全相同** ——
  说明差异不在 `_ty_size` 自身的编译，而在**别的函数的步长计算**；
* stage-2 的 `dump` / `irdump` 都正常，只有 `build` 崩 —— 崩在发射阶段。

**下一步建议**（按性价比排序）：

1. **别再用逐函数 `irdump` 对比** —— 400 个函数 × 2 次 wine 进程要跑 30+ 分钟，
   实测跑不完（本轮试过，已终止）。改用**反汇编对拍**：从已知的差异 VA
   （`0x114c5` / `0x1164d`）出发，用 PE 节表反推所属函数；
2. 写一个**最小复现**：把 qlmc 里"含 `vec[Struct]` 且 struct 字段数 ≥ 7"的
   函数单独抽出来，做成能独立编译的小程序 —— 本轮探针（8 字段、跨模块、
   结构体字段）都正常，说明触发条件更特殊（可能与**函数规模**或
   **帧槽压力**有关）；
3. 检查 `_vec_elem_addr` 的 `C_ADDRTY` 传递：`fc.cells.set(C_ADDRTY, et0)`
   然后 `_ty_size(fc, et0)` —— 确认 `et0` 在跨 `_ir_emit` 调用后没被覆盖。

> **本轮结论**：`vec[vec[T]]` 的类型表方案**方向是对的**（8 处区间判断
> 真的不用改、嵌套语义完全正确、`std/csv` 真能编过），但落地时撞上一个
> 尚未定位的代码生成缺陷。**两次尝试共修掉 2 个真 bug**（`_ty_size` 缺上界、
> `TBL_SIZE` 越界），这些都该保留 —— 但 stage-2 不能坏，所以仍然回退。
>
> 改动完整保存在 `/tmp/v365_final_attempt.qma`（16694 行）与
> `git stash` 里，下次可直接接着调。

#### 第三次排查（同日）：类型表本身**已验证正确**，问题在别处

用反汇编对拍 + 计数统计缩小了范围。

**方法：统计两个 stage-1 产物里的移位指令**

```
                        shl r9,3(×8)   shl r9,6(×64)
v3.62 s1 编（good）          379             3
v3.65 s1 编（bad）           270             1
```

`shl r9,6` 是 `vec[Node]` 的步长（Node 8 字段 × 8 = 64）。good 有 3 处，
bad 只有 1 处 —— **2 处被错算成别的值**。

**逐处比对**（good 的 3 个位置在 bad 里是什么）：

| VA | good | bad |
|---|---|---|
| `0x8bec` | `shl r9,6` | `shl r9,6` ✅ |
| `0x114c2` | `shl r9,6` | `shl r9,**4**`（×16）❌ |
| `0x9b719` | `shl r9,6` | 别的内容（代码整体偏移了） |

**关键：`×64 → ×16`**。16 正是 `_ty_size` 里 `>= TY_ENUM` 分支的返回值。

**但类型表本身是干净的**（实测 dump）：

```
DBG vtypes_n=7
  ti=0 elem=4096  (Tok,  si=0)
  ti=1 elem=4097  (Node, si=1)
  ti=2 elem=2     (str)
  ti=3 elem=4098  (Fn,   si=2)
  ti=4 elem=0     (int)
  ti=5 elem=4101  (Fix,  si=5)
  ti=6 elem=4100  (Ir,   si=4)
```

源码里的 `vec[大写]` 形态正好 7 种（Tok 16 处、Node 10、Fn 10、Ir 8、
Fix 5、`vec[T]` 5 是模板、Struct/Foo 各 1 是注释里的），**没有遗漏**。

**进一步反汇编**（`VA 0x114c2` 上下文）：

```
mov [rbp-0x230], 1          ; 某个变量 = 1
mov r8d, 24                 ; 24 字节
call RT_ALLOC (0x1161)      ; 分配 vec 头块
mov [rbp-0x2c8], rax        ; 存句柄
mov r9, [rbp-0x230]         ; 取那个变量（=1）
shl r9, 6                   ; 1 << 6 = 64   ← bad 是 shl r9, 4
```

**注意 `shl` 的操作数是变量而不是常量** —— 所以差异不在"stride 常量编码"，
而在**那个变量在编译期被折叠成了不同的移位量**。

> 也就是说：`_ty_size` 在**编译 qlmc 自己时**返回了 16 而不是 64，
> 但它的输入（类型表、`et0`）在探针场景下都对。这指向一个只在
> **特定函数规模/上下文**下才成立的折叠路径 —— 可能是常量折叠
> 与 `C_ADDRTY` 单元格的交互（`_addr_index` 里
> `fc.cells.set(C_ADDRTY, et0)` 之后又调 `_ty_size(fc, et0)`）。

**下次的直接验证方法**（比反汇编更快）：

在 `_addr_index` 的 vec 分支加一行调试打印：

```quelmara
let et0 = _vtypes_elem(fc.stt, bty0)
eprint("ADDRIDX et0=" + et0.to_str() + " size=" + _ty_size(fc, et0).to_str())
```

然后编 qlmc 自己，看哪些调用的 `size` 不是 64/56/8 —— **直接命中**，
不用再猜。这一行调试在 `dump` 模式下也会打印（`_addr_index` 只在
lowering 期跑，所以要用 `build` 而非 `dump`）。

**为什么本轮没做这一步**：加调试 → 重建（10 分钟）→ 看输出，
而本轮已经重建了 6 次。下次直接从这一步开始，能省掉全部反汇编工作。

#### 第四次排查（同日）：**上一轮的假设被推翻了**，根因是 `_st_nf`

按上一轮写的方法加了调试打印，结果**推翻了"`_ty_size` 返回 16"这个假设**：

```
ADDRIDX et0=2    size=8      (vec[str])
ADDRIDX et0=0    size=8      (vec[int])
ADDRIDX et0=4097 size=64     (vec[Node])   ← 正确
ADDRIDX et0=4096 size=32     (vec[Tok])    ← 正确

VELEM stride 分布：8×1493, 40×66, 64×40, 56×14, 32×11, 24×3
METHOD stride 分布：8×1453+, 40×66, 64×38, 56×15, 32×11, 24×4
```

**所有 stride 都正确，没有一个是 16。** 所以 `shl r9,4` 根本不是 stride 计算。

**继续反汇编，找到真正的来源**：

```
VA 0x1149b:  mov qword [rbp-0x230], 1     ← 变量 = 1
...
VA 0x114c2:  mov r9, [rbp-0x230]          ← 取 1
             shl r9, 6                     ← 1 << 6 = 64    (bad: << 4 = 16)
```

那个 `1` 是 **struct 序号 `si=1`（Node）**，不是 stride。所以这是
**`_st_nf(fc, 1) * 8`** 的计算：

```quelmara
fn _st_nf(fc: FnCtx, si: int) -> int {
    return fc.stt.get(1 + si * ST_STRIDE + 1)   // si=1 -> stt[68]
}
```

`Node` 有 **8 个字段**，所以 `stt[68]` 应该是 8，`8 * 8 = 64`（`shl 6`）。
bad 版本算出 `2 * 8 = 16`（`shl 4`）—— **`stt[68]` 读到了 2**。

**所以根因不是类型表，而是 struct 表在编译 qlmc 自身时被写坏了。**

**为什么本轮的类型表方案会触发它**：类型表加在 `stt` 尾部
（`VTYPES_BASE = 7217`），而 `TBL_SIZE` 从 3121+4096=7217 变成 7217+2048。
**`_vtypes_add` 在 parse 期写 `stt[VTYPES_BASE ...]`** ——
如果这个写入越界或索引算错，就会**踩到 struct 表**。

第一轮我修的 `TBL_SIZE` 少 `+1` 正是这类问题（越界一格），
但修完仍坏，说明**还有第二处越界**。

**下次的直接验证**（一行，比反汇编快得多）：

```quelmara
// 在 _st_nf 里加
fn _st_nf(fc: FnCtx, si: int) -> int {
    let v = fc.stt.get(1 + si * ST_STRIDE + 1)
    if si == 1 { eprint("STNF si=1 nf=" + v.to_str()) }   // 应为 8
    return v
}
```

编 qlmc 自己，看 `nf` 是不是 8。**如果是 2，就确认 struct 表被踩了**，
然后用同样的方法逐个检查 `stt` 的各个区边界。

**最可能的具体位置**（按嫌疑排序）：

1. `VTYPES_BASE + 1 + n` 的写入 —— `n` 达到 `VTYPES_MAX-1` 时下标是
   `VTYPES_BASE + VTYPES_MAX`，若 `TBL_SIZE` 算错就写穿；
2. `SMOD_BASE` / `EMOD_BASE` / `FMOD_BASE` 三个区与 struct 区的边界
   —— `struct 区 [1, 1200)`、`enum 区 [1201, 2865)`、`smod [2865,2993)`、
   `emod [2993,3121)`、`fmod [3121,7217)`、`vtypes [7217,9265)`；
   **`smod` 只有 128 槽，而 struct 上限是 18** —— 够用；
   **`emod` 128 槽，enum 上限 64** —— 够用；
   但 **`fmod` 区 4096 槽对应函数序号**，而 qlmc 有 ~400 个函数 —— 够用；
3. `_vtypes_add` 的去重循环：`while i < n { if stt[VTYPES_BASE+1+i] == elem }`
   —— 若 `n` 被写坏成一个大数，这个循环会读到 struct 区并可能误判。

> **本轮最重要的收获：把根因从"类型表方案"转移到了"struct 表被踩"**。
> 上一轮的 `_ty_size` 假设是错的，本轮用实测数据推翻了它。
> 这意味着**类型表方案本身可能没问题**，只是实现时踩了 `stt` 的边界。
> 下次从 `_st_nf` 的调试打印开始，能快速确认。

#### 第五次排查（同日）：**类型表方案本身是对的，卡在 stage-0**

这一轮用**交叉验证**彻底改变了结论。

**决定性实验**（同一份源码，不同的 stage-1）：

| stage-1 来源 | 编尝试版源码 → stage-2 | stage-2 可用？ |
|---|---|---|
| **v3.65 的 stage-1**（stage-0 早先编的） | 668160 B | ✅ **rc=0** |
| **stage-0 现编的 stage-1**（`S1_FULL`） | 668160 B | ❌ **rc=5** |

**同一份源码、同样大小、同一个编译器（qlmc），只是 stage-1 不同 —— 一个
可用一个坏。**

**结论：类型表方案本身是正确的。** 之前所有"类型表导致 stage-2 坏"的判断，
都是因为 stage-0 编出的那个 stage-1 二进制本身有缺陷。

**进一步定位**（用两个 stage-1 分别 dump 同一份源码）：

| 函数 | S1_FULL（stage-0 编） | s1_real365（可靠） | 差异 |
|---|---|---|---|
| `_vtypes_elem` | ir=22 vregs=16 | ir=22 vregs=16 | **IR 完全相同** |
| `_emit_fn` | ir=503 vregs=295 | ir=503 vregs=295 | **IR 完全相同** |
| `_alloc` | ir=1254 vregs=775 | ir=1254 vregs=775 | **IR 完全相同** |

**IR 全同，但产物机器码不同**（`.text` 差 15 字节，`shl r9,6` → `shl r9,3`）。

所以缺陷在 **stage-0 生成 stage-1 机器码**的环节 —— 它把 `_emit_fn` /
`_alloc` 这类函数的机器码编错了，导致那个 stage-1 一编译大程序就出错。

**排除的因素**（都实测过）：

| 假设 | 结论 |
|---|---|
| stage-0 优化器 | ❌ `--no-opt` 编出的 stage-1 同样坏 |
| 类型表太大（2048 槽） | ❌ 缩到 64 槽同样坏 |
| 新增函数数量（354→357） | ❌ 只多 3 个 |
| 函数重复定义 / 类型表内容 | ❌ 已逐项验证正确 |

**最小复现路径**（留给下次）：

1. 取 `S1_FULL` 与 `s1_real365` 两个二进制，**反汇编同一个函数**
   （如 `_vtypes_elem`，它只有 22 条 IR）—— 逐指令对比，找出哪条编码不同；
2. 差异已知形态：`shl r9, 6`（×64，对）vs `shl r9, 3`（×8，错）——
   这是"把 `_ty_size` 返回的 stride 折成了 8"；
3. 反推 stage-0 的哪段发射代码产生这条指令，对照 `qlm_native.py` 的
   `ADDRXN` / `imul` 发射逻辑。

> **本轮最重要的一条方法论教训**（比技术发现更值钱）：
> **我被文件名和时间戳骗了整整三轮。**
> `s1_v365b.exe` 实际是"用含类型表的源码编的"，`s1_nested.exe` 是
> **缓存命中**的旧产物（144 ms "完成"，实际是 14:46 的旧二进制）。
> 每次我拿它们当基线，结论就全错。
>
> **规则：每次重建后必须 `ls -la --time-style=full-iso` 确认时间戳，
> 看到"缓存命中"就 `rm -rf .qlmcache` 重来；二进制命名带时间戳，
> 不复用 `s1_xxx` 这类模糊名字。**

#### 第六次排查（同日）：缺陷范围进一步确认

补两条**决定性证据**，把 stage-0 缺陷的范围钉死：

**证据 1：坏的那个 stage-2 连 `fib.qma` 都编不了**

| 二进制 | 生成链 | `fib.qma` | `s3_manyfns` |
|---|---|---|---|
| `S2_BY_V65` | v3.65 s1 → S2 | ✅ rc=0（输出 75025） | ✅ rc=0 |
| `S2_FULL` | stage-0 → S1_FULL → S2 | ❌ **rc=5** | ❌ rc=1 |

**证据 2：`S1_FULL` 本身编中等程序正常**

| 程序 | `S1_FULL` 编译 | 运行结果 |
|---|---|---|
| `examples/fib.qma` | ✅ rc=0 | 正确 |
| `examples/loop_sum.qma` | ✅ rc=0 | 正确 |
| `tests/selfhost/s3_manyfns.qma` | ✅ rc=0 | 正确 |
| 语义探针（vec/str/len） | ✅ rc=0 | `3 10 30 hello 5` 正确 |

**所以 `S1_FULL` 是个"半坏"的编译器**：编普通程序对，编 qlmc 自身就出错。

**证据 3：`-j1` 也坏**

`S1_FULL` 用 `-j1` 编自己 → stage-2 大小 666112（与 `-j4` 的 668160 不同，
说明并行确实影响产物），但**同样 rc=5**。所以不是并发问题。

**证据 4：反汇编差异的形态高度一致**

两个 stage-2 的 `.text` 只差 15 字节，但**差异点有 6778 处** ——
绝大多数是"代码整体偏移后全部错位"的假差异。真正的实质差异只有前几处：

| VA | good | bad | 含义 |
|---|---|---|---|
| `0x114c5` | `shl r9, 6` | `shl r9, 3` | `vec[Node]` 步长 64 → 8 |
| `0x1164d` | `imul r9, rsi, 0x38` | `shl r9, 3` | `vec[Fn]` 步长 56 → 8 |

**全部指向同一件事：把 `vec[Struct]` 的元素步长算成了 8（标量）。**

**下一步的具体做法**（比之前所有猜测都直接）：

`_vtypes_elem` 只有 22 条 IR，两个 stage-1 生成的 IR **完全相同**。
所以只需：

1. 用 `objdump` 或手写解码器，反汇编两个 stage-1 里 `_vtypes_elem` 的机器码
   （先靠 `_cmd_irdump` 之外的办法定位函数地址 —— 可以给 qlmc 加一个
   `addrdump` 命令，或从 PE 里按 `fnpos` 表反推）；
2. 逐指令对比这 22 条 IR 的编码；
3. 差异必然在 `LOADX`（`dst=13(r11) a=11 b=5`）这条 —— 它是 `stt.get(idx)`
   的实际访存，若 `idx` 的 scale 编错，就会读到错误槽。

> **本轮不再继续追的理由**：已经连续 6 轮、约 11 小时。缺陷已从
> "整个类型表方案不可行"缩小到"stage-0 在编 qlmc 自身时某条访存指令
> 的 scale 编错"，但定位它需要 `addrdump` 这类新工具（约 1 次重建 + 反汇编），
> 不是本轮剩余时间能收敛的。**下次从"给 qlmc 加 addrdump"开始。**

#### 第七次排查（同日）：加 `addrdump`，精确锁定到 `_prescan_imports` + 常量折叠

按上一轮的计划做了两件事，都成功了。

**1. 给 qlmc 加了 `addrdump` 命令**（永久保留，诊断价值高）

```
qlmc build <src> --addrdump -o x.exe
→ ADDR <相对 .text 偏移> <函数名>
```

PE 里没有函数边界（qlmc 不发 pdata），这个命令补上了"VA → 函数名"的映射。

**2. 用它对上差异 VA，定位到函数**

```
目标 VA 0x114c5 → 相对 .text 偏移 0x104c5
→ 落在 _prescan_imports（起始偏移 0x1001c，下一个函数 0x10dcd）
```

**3. 找到精确到 IR 的差异**

用两个 stage-1 分别 `irdump _prescan_imports`：

| IR# | `S1_FULL`（stage-0 编的） | `s1_real365`（可靠） | 含义 |
|---|---|---|---|
| 11 | `BINI a=7 b=43 imm=3` | `BINI a=7 b=43 imm=6` | **×8 vs ×64** |
| 68 | `BINI a=46 b=43 imm=3` | `BINI a=46 b=5 imm=56` | **完全不同** |

`b=43` 是 `OP_SHR`，`imm` 是预先算好的移位量。

**4. 追到常量折叠**

IR# 11 对应源码 `_prescan_imports` 里的 `nodes: vec[Node].new(1)` ——
`Node` 有 8 个字段，元素步长 `8*8 = 64`，所以 `k = log2(64) = 6`。

这段折叠在 `_opt` 的强度削减里：

```quelmara
// ---- 乘 2 的幂 → 左移 ----
if op == OP_MUL && cv > 0 && cv <= 4611686018427387904 {
    if (cv & (cv - 1)) == 0 {
        let mut k = 0
        let mut t = cv
        while t > 1 { t = t >> 1; k = k + 1 }
        ir.set(i, Ir { op: OP_BINI, ..., imm: k })
```

`S1_FULL` 把 `cv=64` 算成了 `k=3`（即当成 8）。**探针单独测这个循环时
两个编译器都对**（`log2i(64)=6`），所以不是循环本身编错，而是
**`cv` 在 `_prescan_imports` 的上下文里被算成了 8 而不是 64**。

**5. 确认不是 IR 差异**

`_opt` 本身的 IR 在两个 stage-1 下完全相同：

| 函数 | `S1_FULL` | `s1_real365` |
|---|---|---|
| `_opt` | ir=1457 vregs=918 frame=984B | ir=1457 vregs=918 frame=984B |
| `_emit_fn` | ir=503 vregs=295 frame=456B | 同 |
| `_alloc` | ir=1254 vregs=775 frame=944B | 同 |

**所以是 `S1_FULL` 的机器码在运行期算错了值** —— stage-0 编它时出的错。

**下次的入口（非常具体）**：

1. `_prescan_imports` 里 IR# 11 的 `a=7` 是 `CONST 1`（`vec.new` 的容量），
   `b=43`（`OP_SHR`）。这条 `BINI` 是**强度削减把 `1 * 64` 折成 `1 << 6`**；
2. 但 `S1_FULL` 折成了 `1 << 3`，说明它算出的 `cv` 是 8 不是 64；
3. `cv` 来自 `cok/cval` 常量表 —— 追 `_opt` 里 `cval` 怎么被写成 8 的；
4. 大概率是 `_ty_size` 的返回值在**这个特定调用点**被错算成 8
   （`_ty_size` 返回 64，但被折成 8 —— 与 `_st_nf` 返回值相关）。

**本轮产出**：`addrdump` 命令（永久有用）+ 把缺陷从"某条访存指令 scale 错"
精确到"`_prescan_imports` 里 `vec[Node].new(1)` 的步长折叠成 8 而非 64"。

> **`addrdump` 是本轮最实用的产出**：以后任何"从 VA 反查函数"的排查
> 都能用它，不必再手写 PE 解析 + 猜函数边界。

#### 第八次排查（同日）：把缺陷压缩到**两条 IR 的 `cv` 值**

有了 `addrdump` 之后，这次直接在**一次编译内**定位到具体 IR。

**`_prescan_imports` 的完整 IR 对比**（555 条 IR，只有 **2 条**不同）：

| IR# | `S1_FULL`（坏） | `s1_real365`（好） | 含义 |
|---|---|---|---|
| 11 | `BINI a=7 b=43(SHL) imm=3` | `BINI a=7 b=43(SHL) imm=6` | `1<<3`=8 vs `1<<6`=64 |
| 68 | `BINI a=46 b=43(SHL) imm=3` | `BINI a=46 b=5(MUL) imm=56` | `46*8` vs `46*56` |

**IR#68 是决定性的**：

* good：`OP_MUL` by **56** —— `Fn` 是 7 字段，步长 `7*8 = 56`；
* bad：`OP_SHL` by **3** —— 折成了 `×8`。

而强度削减的条件是：

```quelmara
if op == OP_MUL && cv > 0 && (cv & (cv - 1)) == 0   // 只有 2 的幂才折
```

**56 不是 2 的幂，根本不该折。** 所以 `S1_FULL` 里 `cv` 的实际值是 **8**
（8 是 2 的幂，折成 `<< 3` 正确）—— 也就是说 **`_ty_size` 在
`S1_FULL` 里返回了 8，而不是 56/64**。

**已排除的解释**（都实测过）：

| 假设 | 结论 |
|---|---|
| `_st_nf` 的 IR 不同 | ❌ 两边完全相同（`imm=66` 的 ST_STRIDE） |
| `ST_STRIDE` 常量错 | ❌ 两边都是 66 |
| `stt` 里 struct 数不同 | ❌ 两边 `dump` 都报 8 个 struct |
| `_ty_size` 本身有 bug | ❌ 探针（`vec[7字段]`/`vec[8字段]`/`vec[P]`）两个编译器全对 |
| 运行期越界读 `stt` | ❌ stride 是**编译期折叠**的常量，不读运行期 `stt` |

**矛盾点（下次的入口）**：

* 单独探针里 `_ty_size` 正确 → 返回 56/64；
* 但在 `_prescan_imports` 这个函数里就返回 8。

说明触发条件是**这个函数的上下文**。最可疑的是 `_prescan_imports` 里
`P` 字面量的 `stt: vec[int].new(1)` —— **只有 1 个元素的 stt**。

**下次的第一件事**：在 `_ty_size` 里加一行调试

```quelmara
fn _ty_size(fc: FnCtx, ty: int) -> int {
    ...
    if ty >= TY_STRUCT && ty < TY_ENUM {
        let nf = _st_nf(fc, ty - TY_STRUCT)
        eprint("TYSIZE ty=" + ty.to_str() + " si=" + (ty-TY_STRUCT).to_str() +
               " nf=" + nf.to_str() + " len(stt)=" + len(fc.stt).to_str())
        return nf * 8
    }
```

编 qlmc 自己，看 `vec[Fn]` 那次调用的 `nf` 和 `len(stt)` 是多少。
**如果 `len(stt)==1`，就确认是 `_prescan_imports` 的空 stt 导致 `_st_nf`
读到 1（`1*8=8`）—— 那根因就是"预扫描用的 P 没有 struct 表"。**

> 这个调试只需一次重建（约 11 分钟），比前八轮的任何猜测都直接。

#### 第九次排查（同日）：**修好了** —— 根因是 `_lower_vecnew` 的入参语义

上一轮打算加调试打印 `_ty_size` 的 `nf` 和 `len(stt)`。做了，结果是：

```
si=1 nf=8  len(stt)=9794    <- 全对
si=2 nf=7  len(stt)=9794    <- 全对
```

**`_ty_size` 从头到尾都正确。** 上一轮的假设又被推翻了。

于是换个方向：既然 `_ty_size` 对，那 `cv` 为什么是 8？

回到 IR#68：`a=46 b=43(SHL) imm=3`（坏）vs `a=46 b=5(MUL) imm=56`（好）。
`56` 不是 2 的幂，强度削减不该触发 —— 除非**输入给 `_opt` 的常量本来就是 8**。

那么 8 从哪来？查 `_lower_vecnew`：

```quelmara
// 数据块 = cap * 元素步长
let stride = _ty_size(fc, nd.a)     // ← 这里
```

而 v3.65 把 `E_VECNEW` 的 `nd.a` 从"元素类型码"改成了"**vec 类型码**"
（`TY_VEC + ti`，为了在 parse 期登记类型表）。

**`_ty_size(TY_VEC + ti)` 会命中 `ty >= TY_VEC && ty < TY_SLICE { return 8 }`
—— 永远返回 8。** 所有 `vec[Struct]` 的步长都塌成 8。

**修法**（一行）：

```quelmara
let et = _vtypes_elem(fc.stt, nd.a)   // 先把下标换回元素类型码
let stride = _ty_size(fc, et)
```

修完：stage-2 编 tiny rc=0、嵌套 vec 语义逐字节一致、`std/csv` 编过、
差分 41/41、覆盖率 68/69、自举等价性 33/33。

**这 8 轮为什么这么难**

| 假象 | 后果 |
|---|---|
| `s1_v365b.exe` 实际是"含类型表的源码编的" | 拿它当 v3.65 基线，结论全错（2 轮） |
| `s1_nested.exe` 是**缓存命中**的旧产物（144 ms） | 同上（1 轮） |
| 两个 stage-1 的 `_ty_size`/`_opt`/`_emit_fn` IR **完全相同** | 排除了"IR 有 bug"，转去查机器码（3 轮） |
| 探针程序全部正确 | 以为 `_ty_size` 没问题（2 轮） |

**真正的教训有三条**：

1. **改动一个节点的字段语义（`nd.a`）后，必须全文搜它的所有消费点。**
   `_ty_size(fc, nd.a)` 这一处漏了，代价是 8 轮；
2. **"IR 相同"不等于"没问题"** —— 本轮的 bug 恰恰在 IR 生成**之前**
   （parse 期登记的 `nd.a` 值不同，导致 lowering 拿到不同输入）；
3. **基线必须验证内容，不能信文件名和时间戳。** 加 `addrdump`（v3.69）
   和"重建后 `ls -la --time-style=full-iso`"这两条规则，直接省掉了后面
   几轮的无效对照。

### 7.44 ✅ 已修（v3.73）：qlmc 的泛型单态化

**收口版本 v3.73**。修法：模板记 token 区间 → 调用点推实参类型 → 用区间
**重新 parse** 出特化副本（改名 `f__int` / `f__f64`）→ 改写调用点。
不复制节点（平坦节点表里判哪些字段是 node id，判错一处就静默错编）。

**验收（三条全绿，缺一条就是假能力）**：
1. `std/gen` 编过 —— 覆盖率 **69/69**（分母全绿）；
2. `tests/selfhost/s40_generic.qma` 与 stage-0 **逐字节一致**
   （同一模板 int/f64 两实例、`[T: Ord]`、`vec[T]` 推导、特化间互调）；
3. 推导失败有明确诊断（`推不出泛型实参（名字）`，exit 2）。

**本版未做**（留给专门版本，见下方原始分析）：类型约束的**违反检查**
（`[T: Ord]` 的约束本版只跳过语法不校验）、泛型 struct/enum/method、
多类型参数、显式实例化 `f[int](...)`。

**踩到的四个坑**（都是"报错文本与真因无关"型，值得记）：
* `_vtypes_elem` 只判上界不判下界 → 未登记的 vec 码直接越界崩；
* `_new_fc` 的 `cells` 只有 10 格而 `C_FMOD = 200` → `_fn_index` 读越界；
* `_ty_of_expr` 调 `_var_id` → 那是"未定义变量"的报错路径（末尾 exit），
  在 lowering 之前的推断期调它，把正常情况报成编译错误；
* 切片里"见 `[` 就跳"会把形参的 `vec[T]` 一起删掉 → 只跳形参表之前那个。

---

#### 原始分析（v3.72 及以前，留作背景）

**现象**：

```
$ qlmc build std/gen.qma -lib -o x.exe
qlmc: line 24: 期望标点 #1
```

最小复现（与 `std/gen` 无关，纯语法）：

```
fn pick[T](a: T, b: T) -> T { return a }
fn main() { print(pick(1, 2)) }
→ qlmc: line 1: 期望标点 #1
```

**判定**：这**不是**"泛型支持不完整"，而是 **parser 里根本没有泛型语法** ——
`fn 名字[` 之后期望的是 `(`，看到 `[` 就报"期望标点 #1"（`#1` 是
`P_LPAREN` 的编号）。所以 `std/gen` 的报错位置在第 24 行、也就是**第一个
泛型函数声明处**，后面 80 行根本没被解析。

**与 stage-0 的差距**：stage-0 从 v1.36 起有完整的泛型（多类型参数 +
调用点推导 + 类型约束 `Ord`/`Eq`/`Num`/`Bit` + 泛型 struct/enum/method
的解析期单态化，见 §1 表前三行）。qlmc 一样都没有。

**给专门版本的检查清单**（按依赖顺序，别跳）：

1. **parser**：`fn 名[` 进泛型形参表（`T: Ord` 形式）、`调用点[类型]`
   显式实例化、调用点推导（stage-0 的口径是"流不敏感、尽力而为"）；
2. **单态化**：每个 `(模板, 实参类型元组)` 展开成独立函数，
   名字 mangling 要稳定（stage-0 用 `名字__类型`）；
3. **类型约束**：`Ord`/`Eq`/`Num`/`Bit` 四个能力名 + `impl T : Iface`；
   声明期查"模板体不超过约束"，实例化期查"实参满足约束"；
4. **`T` 在模板体里当类型用**：`let x: T`、`vec[T]`、返回 `T` ——
   这要求类型表在实例化期可替换；
5. **与 §7.18 的耦合**：`vec[T]` 一旦要支持嵌套（`vec[vec[T]]`），
   就同时踩 §7.18 —— **两个缺口要一起做，否则 `std/gen` 里凡是
   `vec[T]` 的形状仍编不过**。

**优先级建议**：低于 §7.18。理由：§7.18 解开的是**已写好的库**
（`std/csv`，142 行，逻辑完整），而泛型要**从头造一个子系统**；
而且 `std/gen` 只有 103 行、10 个函数，手写成非泛型版本的成本远低于
实现泛型（但那是"绕过缺口"，不是"修缺口"，取舍留给项目负责人）。

#### 2026-11-01 复核：§7.18 已收，§7.44 成为**最后一个**缺口；实现方案已设计

v3.71 收掉 §7.18 之后，`std/gen` 是覆盖率 68/69 里唯一的失败项。

**`std/gen` 的实际需求（比想象的小得多）**

103 行 / 9 个公开函数，全部是**单类型参数 `T`**，形态只有三种：

| 形态 | 例子 |
|---|---|
| `(a: T, b: T) -> T` | `gen_min` / `gen_max` / `gen_clamp` / `gen_dist` |
| `(xs: vec[T]) -> T` | `gen_first` / `gen_last` |
| `(xs: vec[T], v: T)` | `gen_contains` / `gen_index_of` / `gen_reverse` |

约束用到 `Ord` / `Num + Ord` / `Eq` 三种。**没有泛型 struct、没有多类型参数、
没有泛型方法** —— 是最小泛型子集。

**实现方案：按 token 区间重新 parse（不复制节点）**

qlmc 的节点表是平坦数组，复制函数体要按 `E_*` 逐类判断哪些字段是 node id
（`a`/`b`/`c`/`n`/`slot`/`nx` 里哪些是引用），**判错一处就静默错编**。

改用"重新 parse"更安全：

1. **parser 遇到 `fn 名[T: 约束](...)`**：记录该函数的**token 区间**
   `[起, 止]`，跳过体不解析；
2. **调用点推导**：从实参类型推 `T`（`_ty_of_expr` 已有）；
3. **展开**：用记录的 token 区间**重新 lex+parse**，把 `T` 绑成实参类型
   （`_type` 里查绑定表），得到的函数直接进 `fns` 表；
4. **递归**：模板体里可能调用别的模板，展开时递归处理。

**优点**：语义天然正确（等价于源码里手写了一个特化版本），不需要节点重映射。

**绑定表存哪**：`P` 已 16 字段（v3.62 的教训：**不要加字段**）。
用 `static_word` —— parse 期单线程，安全；`SW_MOD_ID` 已占槽 0，
泛型绑定可用槽 3 起。

**关键判据（避免造假能力）**：

**绝不能只做 parser 层"接受语法但跳过模板体"** —— 那样 `std/gen` 能编过
（`-lib` 模式不生成调用点），但用户调用 `gen_min` 会报"未定义函数"。
**那是假能力**：覆盖率数字涨了，实际什么都用不了。

正确的最小可用实现必须**同时**具备：
1. `std/gen` 编过；
2. `tests/selfhost/` 里有一个**真正调用**泛型函数的差分夹具，
   与 stage-0 逐字节一致；
3. 约束违反（如给 `gen_min` 传 struct）在**编译期报错**，不是静默错编。

**工作量估计**：约 4 个协同改动（parser / 模板表 / 推导 / 展开），
需要 3–5 次重建迭代（每次约 11 分钟）。**值得一个专门版本。**

> **判据**：`std/gen` 能编过**不等于**泛型对了 —— 必须有差分夹具覆盖
> ①同一模板被两种类型实例化 ②约束违反要在编译期报错 ③推导失败要有
> 明确诊断（提示显式实例化）。参考 stage-0 的 `tests/t56_generic.qma`、
> `t99_generic_struct.qma`、`t101_bounds.qma`。


### 7.45 ✅ 已修（v3.76）：WS E2E 偶发失败 —— 三个独立缺陷叠在一起

**这一条耗了很多轮，因为"失败点"一直是错的。** 三个缺陷依次揭开：

#### 缺陷一：失败摘要按**位置**截断，误导了所有排查方向

`tests/run_win_tests.py` 的 `test_ws_e2e` 直接截 `r.stdout[-400:]` 拼进
失败消息。e2e 脚本的 stdout 里最后 400 字节往往只装得下后面几条 `[PASS]`，
真正的 `[FAIL]` 行在更前面被截掉了。

于是 CI 日志显示：

```
[FAIL] WebSocket E2E 失败 rc=1 同掩码 key 都能正确解出明文
```

而"同掩码 key 都能正确解出明文"是用例 [5] 的**通过**文案。连续几轮排查
全围绕用例 [5] 的掩码解算展开 —— 方向从一开始就是错的。

**修法**：先挑出所有 `[FAIL]` 行再拼消息（`test_ws_e2e` 与
`test_sse_e2e` 都改）。

> **通用教训**：截断日志做失败摘要时，截的是"最后 N 字节"，不是
> "失败相关的那些行"。只要 PASS 比 FAIL 多、且 PASS 在后面，截断就必然
> 误导。**摘要要按语义挑行，不能按位置截。**

#### 缺陷二：`send()` 部分写入没人管 —— 帧会被截断

`std/ws.qma` 的 `_ws_frame_raw` 与 `std/net/core.qma` 的 `conn_send`
都只调一次 `tcp_send_n` 就把返回值交给调用方。而 `tcp_send_n` 是
`send()` 的直接包装，**内核发送缓冲区快满时可以只写一部分**。

`_ws_frame_raw` 更糟：它发完就 `mem_free(buf, total)`，剩余字节直接丢失。
对端收到半截帧，`recv_frame` 永远等不齐，表现为超时。

**修法**：两处都改成循环到写满，指针按已写字节数前移；`w <= 0`
（对端关闭或真出错）立即跳出，避免死等。

**效果**：失败率从约 25%（4 轮 1 次）降到约 2%（49 轮 1 次）—— 明显改善
但**没有消失**，说明还有第三个原因。

#### 缺陷三（真正的根因）：握手时多读的字节被丢弃

`tests/ws_e2e_test.py` 的 `handshake()` 用 `read_until(b"\r\n\r\n")`
收响应，而 `recv(4096)` 一次可能把 `101 响应 + on_open 推送帧` **一起**
读进来 —— 多出来的那段在返回值 `rest` 里。但 `main()` 里：

```python
status, hdrs, rest, key = handshake(sock)   # rest 被赋值后直接丢弃
```

`recv_frame` 于是从 socket 重新读，而帧头已经被 `read_until` 吃掉，它等的
是一个永远凑不齐的帧 → 5 秒超时。

**这不是服务端的问题，是测试客户端的问题。** 101 与 on_open 是否落在同一
个 TCP 段取决于内核怎么分段，所以约 2% 的连接会中 —— 与"偶发"完全吻合。

**修法**：`handshake()` 返回的 `rest` 存进模块级 `_LEFTOVER`，
`recv_frame` 的 `rd()` 先消费它再读 socket。

**验证**：连续 **40 轮全过，零失败**（修复前 40 轮预期约 1 次失败）。

> **为什么这一条值得记**：三个缺陷叠在一起，且第一个（误导性日志）让后两个
> 无法被发现。修掉第二个后失败率从 25% 降到 2%，这个"改善但不消失"的信号
> 才是继续挖第三个的线索 —— **如果当时接受了"降到 2% 就够了"，根因永远不会
> 被找到。**


### 7.46 ✅ 已收（v3.92）：窄整数类型 —— 全部存储点接完

**v3.91 之前**：qlmc 完全不认 6 种窄类型（`let a: u8 = 200` 报"未知类型 u8"）。

**v3.92 之后**：全部 8 类存储点接完，`tests/t85_narrowstore.qma`（21 条断言）
与 stage-0 逐字节一致，已登记进 `tests/qlmc_test.py`。

| 存储点 | 版本 |
|---|---|
| let 标注 / 赋值 / 形参入口（寄存器+栈）/ 返回值出口 | v3.91 |
| struct 字段（字面量构造 + 赋值） | v3.92 |
| enum 载荷（变体构造） | v3.92 |
| vec 元素（push / set） | v3.92 |
| 定长数组（字面量构造 / 下标赋值 / 形参入口） | v3.92 |

语义与 stage-0 的 `NARROW_BITS` 一致：**值按 64 位承载，只在存储点截断**
（uN 零扩展、iN 符号扩展），**表达式内部按 C 提升不截断**。

**实现要点**：
* 类型码 `TY_NARROW=6` 起 7 个槽（`TY_U8`…`TY_I32`），全部 `< TY_STRUCT`，
  所以 `_ty_is_agg` 自然 false、不进聚合路径。**`TY_BYTE=4` 不能复用** ——
  它已经被 `str` 下标读写占着。
* 操作码 `OP_TRUNC`（`imm = (bits<<1) | signed`），编码与 stage-0 的
  `trunc_reg` 逐条对应：`movzx` / `mov r32,r32` / `movsx` / `movsxd`。
* **必须新增 `vdecl` 表**记声明类型。`vty` 会被 `_lower_into_raw` 的 `E_BIN`
  分支按表达式结果覆盖（`u8 + int` → int），只看 `vty` 会让截断整个失效。
  但也不能无条件不覆盖 —— `let x = <聚合表达式>` 依赖 vty 跟着走
  （v3.91 第一版就这么把 `s24_varreg` / `s43_boolprint` 弄红了）。
  正确口径：**只对窄类型变量保留声明类型**。

**踩过的坑**：
* `_emit_ir` 的帧贴着 `SLOT_TEMP`(416) 上限，加窄类型支持后需要 417 个槽、
  stage-2 编不过自己（v3.90 踩过一次，v3.91 又踩）。解法是把
  `OP_ADD`/`OP_SUB`/`OP_MUL` 整段抽成 `_emit_binop`。
  **`_emit_ir` 是帧敏感区**，往里加局部变量必须先看槽余量。
* 这三节（§7.46 / §7.48 / §7.49）是**互相解锁**的：不修 §7.48 就发现不了
  断言是假的，不修 §7.49 就编不过 t85，没有 t85 就没有判据去接后 4 类存储点。
  **没有判据的截断不做** —— 静默错值比"明确不支持"危险得多。


### 7.50 ✅ 已修（v4.03 修缺陷 B 根因；v5.13 复核）：qlmc ELF 后端 `now_ns` 相关的两个缺陷

#### 收口（v5.13 复核）

- **缺陷 A**（v3.97）：`RT_CGT`/`RT_SYSCALL` 破坏 RSI/RDI —— 已修。
- **缺陷 B**（v4.03，`9c388fd`）：`now_ns` 的 timespec buffer 原来是
  `CALLRT RT_ALLOC` 的临时 vreg，分配器会把它和随后的 `LOAD` 结果放进同一个
  寄存器，`[buf+8]` 读到垃圾地址。修法：`buf` 改用 `OP_ADDRV` 取**帧槽地址**
  并 `_pin` 成变量（帧槽固定、不会被分配决策复用）。
  commit 里当时还登记了 `b12_gcd` 一种形状仍为负数；后续 v4.287/v4.296 的
  活跃区间修正覆盖了它。
- **v5.13 复核**：判据修正为 `--dir tests/selfhost`（s91 在 selfhost，旧命令
  匹配不到任何文件）；`diff_sweep s91_now_ns_heap` 四格全 OK；
  `b12_gcd` / `b13_collatz` 用 qlmc ELF 跑重复 3 轮，耗时均为正
  （7059ms / 135.9ms）；文档里的"1000 轮循环 + 双赋值"压力样本重复 5 次，
  `now_ns` 差值全部单调、非负。

#### 原始记录（v3.97 部分已修）

**缺陷 A（已修）**：`RT_CGT` / `RT_SYSCALL` 破坏 `RSI`/`RDI`

这两个是**变量寄存器池的第 6/7 个**（v2.51 加的），而 syscall ABI 要求
参数摊到 `rdi`/`rsi` —— 不经保存就用等于静默改掉别人的变量。

**症状极有迷惑性**：`if` 里单条赋值能跑、**两条赋值就崩**。原因是多一个
活跃变量才会用到第 6/7 个寄存器。已用 `push rdi / push rsi` + 反序 `pop` 修好。

同时修了 `_gen_alloc` 的 `mmap` 分支（它破坏 `rdi`/`rsi`/`r8`，而
`_gen_alloc` 只保存了 `VirtualAlloc` 的破坏集合）。

修完 A 之后，`b13_collatz` 的**主结果正确**了（`4420230631`），不再段错误。

**缺陷 B（v4.03 已修，见上面的收口）**：`RT_CGT` 返回的 `timespec` 指针被后续 `LOAD` 覆盖

最小复现（`bg.qma`）：

```quelmara
let t0 = now_ns()        // ✅ 正确
// ... 1000 轮循环，if 里双赋值 ...
let x = now_ns()         // ❌ 拿到 4199136（= 循环耗时）
let y = now_ns()         // ❌ 拿到 1
let t1 = now_ns()        // ✅ 又正确了
```

IR 层看到的是：

```
2  CALLRT dst=2(r8) a=0 b=0 imm=3     ← buf = RT_ALLOC(32)，住 R8
4  CALLRT dst=4(r8) a=0 b=0 imm=30    ← RT_CGT(buf)
5  LOAD  dst=5(r8) a=2 b=0 imm=8      ← ← 结果也写 R8，把 buf 指针覆盖了
7  LOADD dst=7(r10) a=2 b=0 imm=8     ← ← 还要用 buf 读 nsec，此时 R8 已不是 buf
```

**`buf`（vreg 2）的活跃区间到第 7 行还在用，但分配器把 `dst=5` 也放进 R8 就地
覆盖了。** 这是活跃区间分析（`vstart`/`vend`）的缺陷，不是发射器的 ——
发射器对"dst 与 a 同寄存器"的处理是正确的（`_to_reg` 先读到 RAX）。

**为什么只有某些形状崩**：`now_ns` 展开出的临时值有 9 个，寄存器够用时
`buf` 和 `dst=5` 会拿到不同寄存器；一旦循环里多几个活跃变量（双赋值），
池子被挤，分配器就开始复用同一个槽。

**下一步**：查 `_alloc` 里 `vstart`/`vend` 对"优化层新建的 vreg"怎么算的 ——
`now_ns` 的临时值全是 `_vnew` 出来的，如果 `vend` 没设到最后一处使用，
分配器就会提前回收。`_opt_mod_ind` 之后补 `cok/cval/use/ndef` 那段代码
（v2.88 记的"优化层新建 vreg 后四张表没跟着长"）是同一类问题的近亲。

**影响面**：ELF 后端下所有"带 `now_ns` 且循环体较复杂"的基准。
`b13_collatz` 的计时不可信；其余 8 项基准只打印一次 `now_ns` 差值，
恰好没踩到（它们的 `t1` 在最后，池子已经空了）。

**PE 侧不受影响** —— PE 的 `now_ns` 走 IAT 调用（`QueryPerformanceCounter`），
形状不同，且 110 项差分全过。


### 7.48 ✅ 已修（v3.92）：`parse_args` 静默丢弃断言 —— **33 处断言从来没验过后半段**

**v3.91 登记这条时写的是"qlmc 不认 `and`/`or`，stage-0 两个都认"。
前半句对，后半句错。** 补完 qlmc 的 `and` 支持后对照 stage-0 才发现不一致，
追下去撞出这个更严重的问题：

```quelmara
fn main() {
    let a = 30
    let b = 999
    assert(a == 30 and b == 40, "should fail")
    print("SILENTLY PASSED")        // stage-0 真的会打这句
}
```

**`b` 是 999，明显不等于 40，断言却"通过"了。**

**机制**：`qlm.py` 的 `parse_args` 缺"实参之间必须有逗号"的检查 ——

```python
while not self.at("SYM", ")"):
    args.append(self.parse_expr())
    if self.at("SYM", ","):
        self.next()
    # ← 既不是逗号也不是右括号时什么都不做，继续循环
```

于是 `a == 30 and b == 40` 被拆成三个实参 `[a == 30, and, b == 40]`，
`assert` 只取第一个和"第二个（当消息，非 str 就忽略）"，**后半条断言凭空消失**。

**影响面**：`tests/` 里 **33 处** `assert(... and ...)`，分布在 13 个文件。
它们**从来没有真正验证过后半段**，一直显示"通过"。

**v3.92 修法**：实参之间既不是逗号也不是右括号 → `SyntaxError`，
并对 `and`/`or` 给专门提示（本语言用 `&&`/`||`）。13 个测试文件的
`and`/`or` 全部改成 `&&`/`||`，重跑 —— **33 处断言全部真的成立**。
所以这些测试原本是"碰巧正确"，现在才是被验证过。

**教训**：
* 写"某方支持 X"之前必须**正反两面都测**。当初只测了
  `assert(1 == 2 and ...)` 看到 EXIT=1 就以为对了 —— 那是因为第一个条件为假、
  `and` 后面本来就没被求值。补测 `assert(1 == 1 and 1 == 2)` 立刻暴露。
* **一个"永远为真"的断言比没有断言更糟** —— 它给的是虚假的绿灯。
  这类缺陷只能靠"故意让它失败"来发现。


### 7.49 ✅ 已修（v3.92）：数组字面量可以出现在表达式位置

```quelmara
assert(first_of([300, 5]) == 44, "narrow array param truncates at entry")
```

qlmc 以前对 `[...]` 在非 `let`/赋值/字段初始化位置直接
`exit(2)`（"数组字面量只能出现在 let / 赋值 / 字段初始化里"）。

**v3.92 修法**：照 `E_STRUCTLIT` 的套路 —— 开一块临时区域逐元素写进去，
值 = 区域地址（`push` / `set` / 函数实参都靠这条）。`_lower_into_agg` 里本来
就有这段逻辑，`_lower_expr` 复用即可。


### 7.47 ✅ 已收（v3.87）：不是源码缺陷 —— 本地 `build/qlmc.exe` 陈旧

**结论先行**：v3.86 记录的那个"循环只跑一轮"**在源码里不存在**。它来自磁盘上
一个**陈旧二进制** `build/qlmc.exe`（mtime 14:05），那是用一次**已完全回退**的
`_opt_flag_loop` 实验编出来的；该 pass **从未进入任何提交**：

```
$ git log -S_opt_flag_loop --oneline -- bootstrap/qlmc/qlmc.qma
(空)
```

从 HEAD 干净重建后，qlmc 对 `tests/selfhost/s47_flagloop.qma` 的 12 行输出
与 stage-0 **逐字节一致**（`diff` 无输出）。

**为什么 CI 一直是绿的**：`tests/qlmc_test.py` 每次都先
`python tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma -o build/qlmc.exe`
**从源码重建被测编译器**，再拿它跑差分。所以 CI 从来没见过那个坏二进制 ——
只有"手动 `wine build/qlmc.exe`"这条路会踩到它。

**教训（值得写进流程）**：
* 手跑 `wine build/qlmc.exe` 验的是**磁盘上那个来历不明的二进制**，不是当前
  源码。任何"我复现了"的结论，都必须先 `rm -rf .qlmcache && 重建` 或直接用
  `tests/qlmc_test.py`。
* `build/` 是**产物目录**，不是可信输入。它不入库，也没人管它的新鲜度。
* 当时"跳过任何一个 pass 都能修好"这个误导信号，现在也解释得通了 ——
  那个二进制带着一个半成品 pass，扰动任何一环都会改变它的行为。

**保留的资产**：`tests/selfhost/s47_flagloop.qma`（12 行输出，覆盖 6 种形态：
基本形态 / 循环后仍读 flag / 循环外重新赋值 / 两个循环串联 / flag 参与返回值 /
循环内重新置 1）。v3.87 起**已登记**进 `tests/qlmc_test.py` 的 CASES ——
它现在钉住的是"任何把 `go = 0` 当 `break` 的优化都会翻红"，这正是 v3.84
那次失败的形状。

**回归覆盖的真空已补**：`s1_basics` / `s3_manyfns` 等夹具里的循环体内都没有
`if/else` + 字符串下标这个组合，s47 补上了。


### 7.51 ✅ 已修（v4.250）：越界冷路径是自旋死循环，stage-0 是 fail-fast

**结论先行**：v4.42 为了省体积，把 `_vec_check` 的冷路径从
`CONST+EXIT` 两条压成 `JMP 自己` 一条，注释写的是

> 自旋在越界时死循环（正确程序不会越界），比 EXIT 更安全（不写脏内存）。

这个判断**两条硬伤**：

1. **与 stage-0 分叉**。native 后端越界一律"打诊断 + `exit(1)`"。
   qlmc 挂死在同一行，退出码是超时（124）而不是 1 ——
   `tests/one_diff.py` 直接报 DIVERGE。
2. **调试黑洞**。越界是用户程序错误，最需要看到诊断；死循环给出
   100% CPU 与零输出。实测 `s52_rtelf` 无参运行时 `args()` 为空、
   `a[0]` 越界，qlmc 挂死（`timeout 20` 都杀不掉），定位得挂 gdb。

**"不能写脏内存"这个顾虑不存在**：冷路径在越界分支的最前面，
`exit(1)` 之前没有任何内存写。原注释把"不写脏内存"和"死循环"绑在
一起，但真正提供这层保护的只是"越界就停"，停的方式不影响。

**做法**：把"打诊断 + 退 1"抽成 `_bounds_fail_ir`，四条冷路径共用
（vec 下标 / 定长数组 / 切片 / str 下标）。热路径一条指令没变：
冷路径本来就在函数体外，`RT_EPRINT` 是 `CALL`，只出现在死路上。

**踩过的坑（值得记）**：消息有**两条**，第一版合并成一条就翻车：

* `__bounds_fail`（`qlm_native.py:6953`）→ `index out of bounds`
  ——服务定长数组 / 切片 / str 下标 / `arg(i)`；
* `__vec_fail`（`qlm_native.py:7787`）→ `vec index out of bounds`
  ——服务 **vec 下标**（因为 native 把 `a[i]` 降级成 `.get(i)`，
  见 `qlm_native.py:1706`）与 `.get()`/`.set()`。

`t_oob`（`vec[int][5]`）用合并版立刻报 DIVERGE，改成两条后 IDENTICAL。

**回归覆盖**：新夹具 `tests/selfhost/s64_boundsfail.qma`（4 组，一次编译、
四次运行验四条路径），已登记进 `tests/run_native_tests.sh`。
判据必须查 **rc==1 + stdout 前缀 + stderr 全文** —— 越界本来就该退 1，
`rc=0` 是把 bug 当绿的写法。

**顺带发现但未修**：native 后端的 `args()` 返回**切片 `[]str`**，
qlmc 硬编码成 **`vec[str]`**。见下一条（§7.52）。


### 7.52 ✅ 已修（v5.13）：`args()` 的返回类型两侧不一致

#### 收口（v5.13）

- **返回类型**：v4.302 已按 v4.253 的实测把 qlmc 的 `ARGS_PRELUDE` /
  `ARGS_PRELUDE_ELF` 都改成 `-> []str`（`return out[0..len(out)]`），
  `_ty_of_expr` / `_ty_annot_actual` 的 `args` 特判返回 `TY_SLICE + TY_STR`。
  越界消息两侧实测都是 `quelmara: index out of bounds (fail-fast)`。
- **`arg(i)`**：v5.13 补齐 qlmc 侧的内建（此前只有 stage-0 有，t29 在 qlmc
  侧直接"未定义函数 arg"）。做法与 `args()` 同源：预置 `_qlm_arg_impl(i)`
  = `let a = <args impl>(); return a[i]`，`_lower_builtin` 只发一次普通调用
  （`_lower_builtin` 贴着 416 槽上限，不内联）；`_toks_use_args` 的注入开关
  同时认 `args` / `arg`。
- **门禁**：`tests/qlmc_test.py` 新增 args 段（带 `alpha beta` 两侧各跑一次，
  逐字节比 `2\nalpha\nbeta\n` 的 stdout）；D03 的判据
  `diff_sweep.py --dir tests --only args` 四格全 OK（t29 + t200）。
- **复核**：`python3 tools/dev/diff_sweep.py --dir tests --only args
  --qlmc build/qlmc.exe` → 8 格 ok / 0 分叉；`arg(99)` 两侧同文 fail-fast。

#### 原始登记（v4.250）

| 后端 | `args()` 返回 | 依据 |
|---|---|---|
| stage-0 native | **切片 `[]str`** | `qlm_native.py:1163` `lower_args` → `make_slice(fn, ptr, cnt, elem="str")` |
| qlmc | **`vec[str]`** | `qlmc.qma:1337` 注释"`args()` 内建返回 `vec[str]`"，且有专门的 `_vtypes_str` 预登记 |

**为什么现在才看见**：两者在 `len()` / `args()[i]` / 迭代上**行为一致**，
只有越界消息不同（切片走 `__bounds_fail`、vec 走 `__vec_fail`）——
v4.250 修 fail-fast 时才暴露。

**为什么不顺手改**：把 qlmc 的 `args()` 改成 slice 会牵动
`_vtypes_str` 那套"parse 期预登记 vec[str] 元素类型"的机制
（slice 不需要，但删掉预登记会波及自举链的其他类型推导），
属于**类型系统改动**而不是收分叉。单独评估更稳妥。

**复核方式**（v4.253 已实测，见下）：
```
# native
python3 tools/stage0/qlm_native.py build <任意用 args() 的程序> -o /tmp/a
# qlmc
wine build/bootstrap/stage2.exe build <同一文件> --target elf -o /tmp/b
# a[999] 越界消息：native 是 "index out of bounds"
#                  qlmc  是 "vec index out of bounds"   ← 分叉仍在
```

### 7.52 补充（v4.253 实测）：修法比原先记的**窄得多**，不需要动类型系统

原条目写「把 qlmc 的 `args()` 改成 slice 会牵动 `_vtypes_str` …属于类型系统
改动」。v4.253 在已自举的 `build/bootstrap/stage2.exe` 上逐条实测，
**这个顾虑可以排除**：

1. qlmc 的 `[]str` 形参与返回类型**本来就工作**：
   ```
   fn mk(a: []str) -> []str { return a }
   ```
   stage-0 与 qlmc 两侧都能编、都跑通，`a[99]` 越界消息**两侧一致**
   （都是 `index out of bounds`）。
2. `vec[str]` → `[]str` 的**视图转换**也已支持，且越界语义随之变成切片口径：
   ```
   fn mk() -> []str {
       let out = vec[str].new(4)
       out.push("a")
       return out[0..len(out)]          // 返回切片视图
   }
   ```
   这个写法 qlmc 编得过、`mk()[99]` 输出 `index out of bounds` —— 与 stage-0 对齐。
3. 所以修法只需把两处预置实现的**返回类型与收尾**改掉，不必碰 `_vtypes_str`：
   - `ARGS_PRELUDE_ELF` 的 `_qlm_args_elf() -> vec[str]` 改成 `-> []str`，
     `return out` 改成 `return out[0..len(out)]`；
   - `ARGS_PRELUDE`（PE 侧）同理，保持两侧同口径；
   - `_lower_builtin` 里 `args` 分支的 `fc.vty.set(d, TY_VEC + _vtypes_str(...))`
     改成 `TY_SLICE + TY_STR`（切片不需要 `_vtypes_str` 预登记）。
4. 待复核的点：`out` 是循环内 `push` 出来的 vec，`out[0..len(out)]` 是
   **零拷贝视图**，`args()` 返回值因此**不能再被 `push`**（切片不可增长）。
   stage-0 的 `args()` 返回的同样是切片（不可增长），所以**两侧口径仍然一致**；
   但需要确认有没有现有夹具对 `args()` 返值做 `push`（实测 t29/t200/s52 都没有）。

**v5.13 已做**：按上面的方向把 qlmc 改成 slice（v4.302 落地返回类型，
v5.13 补 `arg(i)`），PE/ELF 两套预置 + `_lower_builtin` 一起改，
并加了 `tests/qlmc_test.py` 的 args 门禁。

### 7.53 ✅ 已修（v4.250）：IAT 名字表少一项，ws2_32 整组错位

**结论先行**：`_iat_names_str` 只有 33 项，而内置槽总数 `I_USER = 34`。
v4.233 给 `write_text` 加 PE 侧时新增 `I_WRITEFILE = 18`，却忘了往名字表里
插 `"WriteFile"`，于是槽 18 显示成 `WSAStartup`，19..33 整组错位一位，
槽 33（`connect`）越界成空串。

**为什么差分测试抓不到**：这张表**只喂诊断文本**，不参与代码生成：

* `irdump` 的 `imm=N(名字)` 显示（`qlmc.qma:16297`）；
* v4.236 ELF 门禁 `_fail_iat_on_elf` 的点名（`qlmc.qma:15119`）。

后者是重灾区 —— 门禁的全部价值是**准确指出哪个槽漏了 ELF 分支**，
报错槽位就功亏一篑。这与 v3.46 同类：当年把 `I_CREATE(4)` 当成
`CreateFileA`（其实是 `CreateThread`），因 dump 只显示编号耗掉 40 轮；
v3.49 加名字表就是为了防这个。**名字表自己失准，那层防护就空了。**

**修法**：名字表插 `"WriteFile"`（`ReadFile` 之后，与 `_reg_k32b` 的
push 顺序一致），`IAT_NAME_N` 33 → 34。

**新增门禁**（`tests/irdump_test.py::check_iat_names`，四条静态不变量）：

1. 名字表项数 == `IAT_NAME_N`；
2. **名字表项数 == `I_USER`** —— 这条最直接抓住原 bug（33 vs 34）；
3. `I_*` 常量在 `0..I_USER-1` 上稠密无空槽、无两常量占同槽；
4. 密集区内每个名字非空。

**判据踩过的坑**：第一版加了"名字表禁止重复"，把正确的表判红 ——
`WriteFile` 本来就出现两次：槽 1 的 `I_WRITE`（`print` 用）和槽 18 的
`I_WRITEFILE`（`write_text` 用）是两个不同的 IAT 项、同一个符号名。
**判据要贴实现，不能凭直觉。**

**顺带修的**：`irdump_test.py` 原来直接 `subprocess.run([QLMC, ...])`，
在 Linux 上 exec PE 报 `Exec format error` —— 这测试**从来没在 Linux
跑过**，新加检查才会一直不执行。补 `_exe_runner`（Linux 走 wine，
`binfmt_misc` 的 `MZ` handler 会重复 `argv[0]`）。

**反向验证**：名字表改回 33 项 / `IAT_NAME_N` 改回 33 → 报
`名字表 33 项，但内置槽共 I_USER=34 个`；恢复 → 全绿。

### 7.54 ✅ 已修（v4.250）：`I_USER` 参与槽位循环，追加内置槽会静默覆盖

给 `fs_mkdir` / `fs_remove` 补 PE 侧时撞上的。**比 7.53 凶**：编译通过、
`irdump` 正常、导入表正常，运行期直接 `page fault on execute access to 0x0`。

`build_rdata` 里 ws2_32 的槽位填充写的是：

```
while wi < I_USER - I_WSASTART {
    iat.set(I_WSASTART + wi, rdata_rva + iatb.get(3) + wi * 8)
}
```

`I_WSASTART = 19`、原 `I_USER = 34` → 跑 15 次，正好覆盖 19..33。
**这是巧合**：式子表达的是"从 I_WSASTART 到内置槽末尾的总长"，恰好
等于 ws2 槽数只因为当年 `I_USER == I_CONNECT + 1`。

在 ws2 组之后追加 `I_CREATEDIR = 34` / `I_DELETEFILE = 35`、`I_USER` 抬到 36
后，循环跑 17 次，把 34/35 **覆盖成 ws2 组的越界地址**。实测 `iat[34]`
= 0x22E0（紧接 ILT 的空洞区），运行期 `call [rip+0x7d3]` 读 0 → 崩。

**为什么静态检查都看不出来**：`irdump` 显示 `CALLIAT imm=34(CreateDirectoryA)`
正确，`objdump -p` 的导入表也正确（ILT/IAT 都有 CreateDirectoryA、DeleteFileA）。
被覆盖的是**运行时填表阶段**的结果，只有反汇编 call 目标或临时把
`iat.get(34)` 打出来才能发现。本次是加了一条临时 `dumpiat` 命令才定位到。

**修法**：加 `const I_WSA_N = I_CONNECT - I_WSASTART + 1`，循环改用它。
"ws2 组有多少槽"与"内置槽总数"从此解耦。

**纪律**（与 7.53 同类，值得并进 7.44 那条不能贴标题的日志）：
`I_USER` 只应表达"内置槽总数"，**不该出现在任何"遍历某个组"的循环里**。

**`fs_mkdir` 的 PE 幂等语义**：`02-language.md` 写明 mkdir 幂等，ELF 侧靠
`-EEXIST` 判。PE 侧 `CreateDirectoryA` 在已存在时返回 0 不区分原因，
不新增 `GetLastError` 槽，改用已有 `GetFileAttributesA`：
`CreateDirectoryA` 非 0 → 0；否则 `GetFileAttributesA != -1` → 已存在 → 0；
`== -1` → -1。语义比"只认已存在的目录"略宽（同名文件也返 0），
但 ELF 的 `-EEXIST` 同样不区分目录/文件，两侧一致。

**验证**：`fs_mkdir` 幂等 / `fs_remove` 成功 / 删不存在返 -1 六项实测全对。
全套回归结果见 `versions/v4.250/CHANGELOG.md` 的验证表。

## 8. 推进顺序（2026-10-22 调整）平台相关（§4）**暂停**；TLS 信任链（根证书库 / P-384 / SHA-384）也停在 v1.27 的进度。
当前顺序：

1. **性能专项（§5）**：~~GHASH 4-bit 表~~（v1.28）→ ~~memchr~~（v1.29）→ ~~mem_diff + gzip 编码 1.6×~~（v1.30）
   → ~~AES-NI~~（v1.31，CTR 31×）→ ~~GHASH 字级化~~（v1.32）→ ~~GHASH PCLMUL~~（v1.33，GCM 19 ms）→
   **JSON memchr** → loop_sum 三件套 → LICM 根修 → §7.4/§7.5 两个误编译
2. **语言层（§1）**：~~泛型多参 + 调用点推导~~（v1.36）→ ~~`vec[map]`~~（v1.37）→
   ~~result struct 载荷~~（v1.38）→ ~~struct 内嵌套聚合~~（v1.39）→
   ~~窄值存储截断全覆盖~~（v1.40）→ ~~切片别名写入截断~~（v1.56，整数宽度行翻绿；槽压缩转 §5）→
   ~~`map[K]Struct` 值扩容~~（v1.41）→ ~~函数值放宽（8 参 + 聚合实参）~~（v1.42）→
   ~~`pub` 可见性~~（v1.43）→ ~~限定语法 lib.fn()~~（v1.44）→ ~~`defer`~~（v1.48）→ ~~`Drop`/RAII~~（v1.93，本行翻绿）→
   黄标逐项（~~`@simd` 形状~~ ✅ v1.85、~~并发原语~~ ✅ v1.98、~~接口装箱~~ ✅ v1.97、~~所有权范围~~ ✅ v1.84 …）→
   红标逐项 红→黄→绿（~~泛型 struct~~ 黄 v1.59；~~类型约束~~ ✅ v1.61；~~泛型方法~~ ✅ v1.62；
   ~~泛型 enum~~ ✅ v1.63；~~FFI~~ ✅ v1.87）
3. **标准库（§2）**：~~MD5~~（v1.35）→ ~~HTTP 客户端封装~~（v1.50）→ ~~路由 / 静态文件 / MIME /
   cookie / session / multipart~~（v1.67–v1.72）→ ~~多 member gzip + zlib 容器~~（v1.32）→
   ~~正则~~（v1.57）→ ~~持久化（KV）~~ ✅ v1.102（批量提交列入 2.x 后续版本）→ ~~`exp/log/sin/cos`~~（v1.47）→
   ~~`std/ds` 补 pub（RingBuf / MinHeap 变成真 API）~~ ✅ v2.05 → ~~`std/timer` 重写（轮询式定时器可用）~~ ✅ v2.08 → ~~IPv6（TCP 全链路 + 双栈 listen）~~ ✅ v2.07 → ~~HTTP 服务端路由表 + 中间件链（`std/http` 可导入）~~ ✅ v2.10。
   **当前红标只剩**：TLS 根证书库 / P-384 / SHA-384、连接池与 HTTP/2、UDP v6 与 reactor 双栈、TCP 批量收发、Linux DNS、国际化（locale / Unicode 分类 /
   大小写折叠）、SQL 与大于内存的数据集（要 mmap 视图 + 页缓存）
4. **工具链（§3）**：~~调试器~~ ✅ v1.75/v1.80 → ~~覆盖率（行/分支/函数/文件/合并）~~ ✅ v1.83 → ~~fuzz~~ ✅ v1.83 → ~~性能回归门禁~~ ✅ v1.88
   → ~~LSP / 补全~~ ✅ v1.91 → ~~包管理（registry / 发布 / 传递依赖）~~ ✅ v1.99
   → ~~增量 / 并行编译~~ ✅ v1.100（单元级）→ ~~`.qla` 目标文件 / 函数级增量 / 二进制库~~ ✅ v2.11
   （工具链 §3 的缺口表到此全绿；剩下的都是"更强"而不是"没有"：跨档案内联、
   档案级调试信息、A64/ELF 档案）

> 2026-10-23 起语言层与工具链**双轨并行**：语言层由另一会话负责（v1.44 命名空间
> 限定语法即其成果），工具链从 v1.45（qpm semver）起推进。两轨共享连续版本号，
> 改动文件面基本不重叠（编译器/parser ↔ 工具链脚本/文档）。

> v1.29 已把 §2 的四条红标翻绿（UTF-8 / base64url / set / deque / FNV / CLI flag），
> 剩下的红标按「撞到的场景有多近」排序，不按条数排序。

> 排序原则：性能是普适杠杆；语言层决定库能不能写；工具链最后。

## 9. 待修：ELF 目标的 `sleep_ms`

`--target elf` 的程序调用 `sleep_ms(n)` 会 SIGSEGV（PE 目标正常）。
v4.224 实测**改前改后一致**，与新的 rdtsc 时钟无关；本次没有动它。

复核方式：写一个只含 `fn main() { sleep_ms(1) }` 的 `.qma`，用 qlmc 编到
ELF 后直接运行。待查方向：ELF 侧 `nanosleep` syscall 封装的参数指针/栈槽，
以及 `std/time`、`std/timer` 在 Linux 上的可用性（这两者大量依赖它）。

## 10. 待修：`-jN` 与 `-j1` 编自己产物不一致（v4.226 定位）

**现象**：同一份 `bootstrap/qlmc/qlmc.qma`，stage-2 用多线程（不带 `-j`）
构建、stage-3 用 `-j1` 构建，产物差 **5 个字节**（`.text` RVA 0x1e8bd
附近，反汇编是 **R8/R9 对调**）。两者都是 846848 字节，校验和不同。

这正是 `tests/bootstrap_test.py` 的"不动点"判据口径（stage-2 不带 `-j`、
stage-3 带 `-j1`），所以它一直报 `[3] 不动点 ... 未达成`。

**已排除**：

| 假设 | 实验 | 结论 |
|---|---|---|
| 多线程竞态 | 同机连跑两次 `-jN` 构建，产物逐字节相同 | **不是竞态**，多线程本身确定性 |
| 编译器改动引入 | v4.225 源码跑同样的非对称口径 | **PASS** —— 该口径下 v4.225 一致 |
| cmov 融合本身 | 把 `_cmov_fuse_on()` 改成常量 `0` | **PASS** —— 所以不是 cmov 指令，是它带来的调用 |

**当前判断**：`_emit_ir` 的活跃值集合一变（这里是因为多了一次不可内联的
`_cmov_fuse_on()` 调用），`-jN` 与 `-j1` 两条路径就分叉。也就是说分配器
在两条路径上**本就有**状态差异，只是平时不显形。v4.226 的 cmov 改动被
整体回退，所以这条现在**不影响主干**（v4.225 口径下不动点成立）。

**复核方式**（最小复现，约 6 分钟）：

```bash
python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o /tmp/s1.exe
wine /tmp/s1.exe build bootstrap/qlmc/qlmc.qma -o /tmp/s2.exe        # 多线程
wine /tmp/s2.exe build bootstrap/qlmc/qlmc.qma -o /tmp/s3.exe -j 1   # 单线程
cmp /tmp/s2.exe /tmp/s3.exe
```

**待查方向**：`_compile_range` 每线程一份 `fc`，但分配器的 `baked` / `sent`
表、以及 `vpin` 的 callee-saved 递增计数，是否在 `-j1` 路径上被前一个函数
的状态影响。可对比两条路径上同一函数的 `vloc` 表。

## 11. 剩余三项性能差距的共同根因（v4.229 定位）

`b9_json` 1.33×、`b22_knapsack` 1.32×、`b79_binary_tree` 1.10× 三项都没压到
≤1.0。逐个查下来，**它们不是三个独立问题，而是同一个结构缺口的三次表现**：

### 11.1 根因：ELF 下只有 5 个变量寄存器，而临时池只有 4 个

| 池 | 寄存器 | 数量 |
|---|---|---:|
| 变量池（callee-saved） | RBX / R12–R15 | **5** |
| 临时池（caller-saved） | R8–R11 | **4** |

`RSI`/`RDI` 在 SysV 里是 caller-saved，**不能进变量池** —— v4.85 试过，
`t121_syncmpmc` / `t169_spin_wait` / `t170_wg_park` 全部 SIGSEGV
（v4.229 又复测了一遍，结论不变：`t200_ucore` 能过 3/3，但这三个必崩）。

后果：任何"活跃标量 > 9 个"的函数都必然溢出到帧槽，热循环里每次访问
都是 `mov reg,[rbp-N]` / `mov [rbp-N],reg` 的内存往返。

三个基准的具体表现：

| 基准 | 现象 | 证据 |
|---|---|---|
| `b9_json` | `jval` 有 **79 个变量**、408 vreg、1041 条 IR、**400 B 帧**；每次递归下降都建这个帧 | `irdump` 头部；gcc 把整个递归下降内联成**单帧 16 B** |
| `b22_knapsack` | 内层循环 11 条 vs gcc 7 条；`v` 溢出到 `-0x110(%rbp)`，每轮 `add` 都要读栈 | 反汇编对照 |
| `b79_binary_tree` | `mem_move` 调用点的 `cnt` 溢出到 `-0x30(%rbp)`，写完立刻读回 | 反汇编对照 |

### 11.2 试过并**否决**的五条路（都别重试）

| 尝试 | 结果 | 为什么 |
|---|---|---|
| ELF 变量池扩到 7 个（加回 RSI/RDI） | ❌ 三个并发夹具 SIGSEGV | 运行库（alloc/spawn/join）会踩这两个寄存器，审计漏一个就崩；且单线程基准一个都没变快 |
| `_opt_copy_let`：把单使用 `let` 转发到源临时值 | ❌ 破坏 `now_ns()` 语义 | 转发后 `T` 的活跃区间要跨分支延长，`vend` 只在末尾设了一次，中途复用没挡住 —— 耗时读出负数 |
| b22 去掉 `let cand` 中间变量 | ❌ 更慢 0.756 → 0.810 ms | `mem_load64(dpp, c-w)` 被算两次，qlmc 没有跨分支 CSE |
| b22 改指针倒走（对齐 gcc 的 7 条） | ❌ 更慢 0.76 → 1.16 ms | 每轮两次 `mem_ptr` 调用的开销盖过了省下的寻址 |
| b79 去掉 `let cnt` | ❌ 更慢 658 → 673 ms | 同上：`(n-pos)` 被算两次，没有 CSE |

**唯一成功的一条**（v4.228）：`b23_lcs` 去掉 4 列展开里的 `let xN` 中间变量，
让它们走临时池而不是变量池 —— 3.576 → 3.295 ms（−7.8%，反超 C）。
这条能成，是因为那三个值**本来就是临时值**、只是被 `let` 升格成了变量。

### 11.2b 反直觉发现：`break` 在这套代码生成下经常**更慢**

v4.229 试过把 `jval` 入口的空白扫描从"标志变量"改成 `break`：

```quelmara
// 改前（快）
let mut gw = 1
while gw == 1 && p < n {
    let w = s[p]
    if w == 32 || w == 9 || w == 10 || w == 13 { p = p + 1 } else { gw = 0 }
}
// 改后（慢 15%）
while p < n {
    let w = s[p]
    if w == 32 || w == 9 || w == 10 || w == 13 { p = p + 1 } else { break }
}
```

交替 A/B 三次：**12.23 → 14.08 ms（+15%）**，方向一致。

反汇编看：`break` 版把 4 个字符比较各发一条 `je`（4 次比较 + 4 次跳转），
而标志版把这 4 个比较留在循环体里、**循环条件只判一次 `gw == 1`**。
qlmc 不会把 `break` 提到循环尾做统一出口，所以每条 `break` 都是额外跳转。

**进一步实测（更反直觉）**：`jval` 里还有一个**只有一条比较**的循环
（`while stop == 0 && q < n { if s[q] == 34 { stop = 1 }; q = q + 1 }`），
按"少一条比较就更快"的直觉改成 `break` —— **仍然慢 6–8%**：

| 轮 | 标志版 | `break` 版 | 变化 |
|---|---:|---:|---:|
| 1 | 12.266 ms | 13.040 ms | +6.3% |
| 2 | 12.184 ms | 12.979 ms | +6.5% |
| 3 | 12.319 ms | 13.339 ms | +8.3% |

所以**不能**用"循环体里有几条比较"当判据。真正的结论是：

> **qlmc 的 `break` 实现本身代价很高** —— 它会多一个出口标签 + 一条
> 无条件跳转，还会打断循环头的 16 字节对齐。除非循环体**极简**
> （v4.193 的 `jstr` 那种只有一条语句），否则标志变量 + 单次循环条件
> 通常更快。

**实践建议**：不要为了"少一条比较"把标志变量改 `break`。
v4.193 对 `jstr` 能成是特例，不是通则。改之前必须交替 A/B 三次。

### 11.3 重启条件

按"收益 / 成本"排序，真正能解掉这三项的是：

1. **内联器**（解决 `b9_json`）。需要：调用图 + 代价模型 + 帧合并。
   `jval` 1041 条 IR 不能整段内联，但它的叶子调用（`jnum`/`jstr`/`jws`）
   可以。**前置条件**：先把"内联后帧槽怎么重映射"写对（这正是
   `_opt_copy_let` 栽的那个坑）。
2. **CSE / 可用表达式**（解决 b22/b79 的"同一个 `mem_load64` 算两次"）。
   优化层已有 `_opt_cse`（v4.105），但它只在**同一基本块内**生效；
   b22/b79 的重复计算跨了 `if` 分支。**前置条件**：先有正确的
   支配边界判定（`_opt_cse` 的位置问题 v4.93 踩过，见 `04-compiler.md`）。
3. **把运行库全部改成只用 rcx/rdx/r8–r11 传参**（解决寄存器池）。
   这是 v4.85 就写下的重启条件，至今未动。做完才能安全地把 RSI/RDI
   加回变量池，把 5 个变 7 个。

### 7.55 ✅ 已修（v4.251）：f64 常量槽跨函数泄漏（**静默错误值**）

**症状**：`let a = -1.5  a * 2.0` 得 `-2.25`，且**只在同一文件里还有别的
函数用同一个字面量时**发作。错值是个完全合法的 f64，没有诊断。

**根因**：`_f64k_*`（v2.56）把编译期可精确表示的 f64 字面量登记成
`串 id → 帧槽号`，序言写一次位模式。`_fc_reset` 清了 `C_FNUM_NF` /
`C_FNUM_NC` 却**漏了 `C_F64K_N`**，而 `FnCtx` 跨函数复用。串表全局去重
⇒ 同一字面量在不同函数里 sid 相同 ⇒ 下一个函数命中上一个函数登记的
槽号，而该槽号在本帧里是某个局部变量。

**修法**：`_fc_reset` 里 `_cell_set(fc, C_F64K_N, 0)`。

**回归**：`tests/selfhost/s66_f64const_slot.qma`，4 个函数共用同一批字面量，
基线在 11 行里错 8 行。已用 `git stash` 回退验证过（见 §「新夹具都反向验证过」）。

**教训**：`FnCtx` 跨函数复用是性能设计，代价是**漏清一格就静默串味**。
每个 `_fc_reset` 状态单元都要问"per-function 还是 per-thread"。

### 7.56 ✅ 已修（v4.251）：qlmc 缺一元负号的类型推断

`_ty_of_expr` 没有 `E_UN` 分支，一元表达式落到末尾兜底 `return TY_INT`。
于是 `let n = -1.5` 被推成 int：**值是 f64、标注是 int**，下游
`n * 2.0` 走整数乘、`n.to_int()` 报"只用于 str / f64"。

lowering 的一元负号本身正确（按 `vty` 判 f64 走 `OP_FNEG`），**只有类型
推断这一处错**。补 `E_UN` 分支：`-` 用 `_ty_maybe_f64`、`~` → int、
`!` → bool。

**教训**：末尾兜底 `return TY_INT` 是类型推断静默退化的高发区——
新增 AST 节点时忘了加分支不会报错，只会让类型悄悄变宽松。

### 7.57 ✅ 已修（v4.251）：`.to_int()` 方法形式两侧各缺一半

`02-language.md` §6.2 的方法表把 `to_int` 列在 `int` / `f64` 行里，
实现各缺一半：

| 写法 | stage-0 | qlmc |
|---|---|---|
| `3.9.to_int()` | ❌ | ✅ |
| `a.to_int()`（`a: int`） | ✅ | ❌ |
| `true.to_int()` | ✅ | ❌ |

函数形式 `to_int(x)` 两侧一直支持——这是**方法形式**的缺口。
stage-0 补 f64 路径（走 `conv_to(fn, obj, wf, None)`，`f64i` 向零截断）；
qlmc 对 int/bool 恒等放行。

**回归**：`tests/selfhost/s65_f64_toint.qma`（14 行，含截断方向、
链式调用、bool 恒等）。

**教训**：文档里的方法表是**规范**。实现缺一条就变成了"某一侧违反
自己的规范"，而这类缺口每次只影响一个静态类型，很容易漏。

### 7.58 ✅ 已修（v4.254）：`file_size` 三处缺陷 + `fs_mkdir` PE 幂等

一次探针（对不存在的路径调 `file_size`，期望 `-1`，实得 `4200330`）
挖出三个互相独立的问题，外加一个让它们全都躲过门禁的元问题。

| # | 侧 | 缺陷 |
|---|---|---|
| ① | qlmc ELF | `file_size` **没有 ELF 分支**，`OP_CALLIAT I_CREATEFILE` 直接撞 v4.236 门禁 —— 编译期失败，不是值不对 |
| ② | stage-0 POSIX | 返回值变量 `cur` 建在**成功路径里**，失败路径返回**未初始化栈槽**（实测两次调用得 0 / 4198808）；判据 `fd > 0` 还把合法的 fd=0 当失败 |
| ③ | stage-0 Windows | `fs_mkdir` **从未实现幂等**（文档 §7.4 与 qlmc PE 侧都是"已存在返 0"，只有这里返 -1） |

### 根因：夹具存在但**从未注册**

`tests/selfhost/s51_fs.qma` 从 v4.233 就在，覆盖 `write_text` /
`fs_mkdir` / `fs_remove` / `file_exists`，但**一直没写进
`tests/qlmc_test.py` 的 `CASES`**。

`elf_diff.py` 的用例表是从 `CASES` 正则抓的（单一来源，本身是对的）：
没进 `CASES` = 不在 PE 对拍里，**也不在 ELF 差分里**。于是这三个缺陷
全门禁零覆盖，活过了一整个版本。

夹具还有第二个毛病：**不可重入**。它建 `/tmp/qlm_s51_dir` 却从不删，
第二次运行撞上残留，`fs_mkdir` 首次就返回 -1 —— 红得像编译器分叉，
实际是夹具脏状态。这次一并修（开头 `fs_remove` 清全部路径，结尾删目录）。

### 修法与验证

qlmc 补 `_bi_file_size_elf`（`openat` + `lseek(SEEK_END)` + `close`，
返回变量在分支前建好、失败显式写 -1、判据 `fd >= 0`、lseek/close 只在
有效 fd 上发）；stage-0 的 POSIX 分支照同口径重写；Windows `fs_mkdir`
改用 `GetFileAttributesA` 兜底（照抄 qlmc）。

三个后端四行全同：`10 / -1 / 0 / -1`（真实文件 / 不存在 / 空文件 /
删后查询）；`fs_mkdir` 幂等三端一致 `0 0`；夹具连跑 3 次 md5 相同。

### 教训：纪律只写了一半

§4.2b 立的规矩是"新增内建必须同时加 ELF 夹具"——**但它没说夹具必须
注册**。写了不注册比没写更坏：它制造"已覆盖"的错觉。

现在 `CASES` 是 `elf_diff` 的单一来源，但**没有任何东西检查
`tests/selfhost/*.qma` 是否都进了 `CASES`**。这条值得单独做成门禁：
扫 `tests/selfhost/*.qma`，对每个文件检查 `CASES` 里是否有对应条目，
缺失即报错。**尚未实现**（v4.254 只修缺陷，不扩门禁）。

### 7.59 ✅ 已修（v4.255）：`parfor` 隐式 `+=` 归约在 **qlmc 的 PE 后端**上运行期空转

把 `s57_parfor`（v4.244 的夹具）加进 Windows PE 回归时发现的既有分叉：

```
fn main() {
    let mut s = 0
    parfor i in 0..10 { s += i }
    print(s)
}
```

| 编译路径 | 结果 |
|---|---|
| stage-0 → PE | ✅ 输出 `45` |
| stage-0 → native ELF | ✅ 输出 `45` |
| qlmc → ELF | ✅ 输出 `45` |
| **qlmc → PE** | ❌ **rc=1，零输出** |

产物是合法 PE（PE32+/AMD64/3 节），编译期无任何告警，运行期直接
`exit(1)` 且一行都不打。**只在 qlmc 的 PE 后端**发生；同一个 qlmc 编
ELF 是对的，所以不是 parfor 的语义转换（那是解析期纯转换，与后端无关），
而是 **PE 后端的代码生成**问题。

**为什么一直没发现**：`s57_parfor` 只在 `run_native_tests.sh` 里跑，
而那个脚本用的是 `python3 tools/stage0/qlm_native.py`（stage-0 native）。
qlmc 的 PE 产物从来没经过这道夹具 —— 又一条"夹具存在但没进对应门禁"。

**已做**：`run_win_tests.py` 的多核段加上 `parfor_reduce` 用例
（期望值取自 stage-0 的行为，不是从某一侧产物抄）。**这会让 CI 红**，
是有意的 —— 红着才能被修。

### 修法：三个独立缺陷叠在同一条路径上

当时列的"待查方向"猜中了大方向（spawn 路径与 ELF 不同），但实际是
**三个互不相干的缺陷叠在一起**，修掉前一个后一个才露脸：

| # | 位置 | 缺陷 | 症状 |
|---|---|---|---|
| ① | parfor 降低 | 无条件发 `OP_CALLRT RT_NCORES`，而 `_gen_ncores_elf` 只在 ELF 分支生成 | PE 上 `rt_pos` 取默认 0 → `call <text_base+0>` = **入口点** → 重入 `main` 无限递归（`A 4 B A 4 B …`） |
| ② | `_emit_spawn_call` | 裸发 6 条 `OP_ARG`，不走 `_emit_call_args` | 破坏 Win64 ABI（`rsp` 16 字节对齐 + 32 字节 shadow space）→ `CreateThread` 写穿 `main` 栈帧 |
| ③ | `_emit_spawn_call` | PE 侧返回裸句柄，而 `RT_JOIN` 按 `[handle, bp]` 记录取值 | `[rcx+8]` 读到垃圾（实测 `0x50`）→ 解引用 page fault |

`_lower_spawn`（`spawn` 语法）与 `_bi_thread_start` 一直是**对的** ——
它们都走 `_emit_call_args` / `_emit_call_free`。**只有 `_emit_spawn_call` 漏了。**

### 顺带补的门禁：运行库例程缺失改成编译期 fail-fast

根因是 `_target_of` 里 `rt_pos` 的默认值是 **0**，而 0 是一个**完全合法的
代码偏移** —— 于是"某个 target 少生成一个例程"会安静地变成
`call <text_base + 0>`。改成初值 **-1** 作哨兵，取到负值即
`eprint` 点名 `RT_<号>` 并 `exit(2)`。

这条与 §4.2b 的 IAT 发射期门禁同口径，**补上了 `OP_CALLRT` 这一层**
（v4.236 只挡 `OP_CALLIAT`，运行库调用一直是裸奔的）。
v4.248 的 `RT_EPRINT`（ELF 实现写好了没接线）是同一个形状，那次靠人肉读代码发现。

### 验证

`s57_parfor` 六行在 qlmc → PE 上与 stage-0 **逐字节一致**：

```
stage-0 → PE : 45 20 30 10 0 7   rc=0
qlmc    → PE : 45 20 30 10 0 7   rc=0
```

修复前是 `rc=1`、stdout 为空。门禁已反向验证：去掉 `_gen_ncores_elf`
的调用，编译期当场报 `运行库例程 RT_<号> 在当前 target 上从未生成`。

### 教训

**"位置表不许用 0 当默认值"**。0 在这类语境里是合法值，做不了哨兵。
所有"查表拿偏移/编号"的地方都该照这条核一遍。

另外，"夹具存在但没进对应门禁"已经是第 N 次（v4.254 的 `s51_fs`、这次的
`s57_parfor`）。这次范围更大：不是某个夹具漏注册，而是 **parfor 这条路径
在 PE 后端上从来没有过任何夹具**。§7.58 提的那条"扫 `tests/selfhost/*.qma`
检查是否都进 `CASES`"的门禁仍然**尚未实现**。

### 7.60 ✅ 已定档（v5.13，显式契约）：两侧**都拒**合法的 `INT64_MIN` 十进制写法

#### 处置（v5.13：明确契约，不是"漏改"）

- **契约**：`to_int` 的接受区间是 `[-2^63 + 1, 2^63 - 1]`。
  `"-9223372036854775808"`（INT64_MIN 的合法十进制写法）两侧**显式拒绝**，
  rc=1，正文逐字相同：`quelmara: str.to_int() invalid decimal input (fail-fast)`。
  边界内的 `-9223372036854775807` 正常解析（实测两侧一致）。
- **为什么选契约而不是本版修**：正确接受它要把累加改成**无符号幅度**、
  上限按 `neg` 取 `INT64_MAX`/`2^63`、溢出判据改成无符号比较 —— 两侧同版
  改，且 qlmc 侧的检查是手写机器码（`_gen_str_to_int`），风险高于收益。
  这条在 v4.256 补回绕检查后就已"两侧同口径"，本版把它从"待修"改成
  **有判据的显式限制**，避免它继续以"隐含缺陷"存在。
- **门禁**：`tests/qlmc_test.py` 新增 to_int 边界段 —— 同一程序先打印
  INT64_MIN+1、再解析 INT64_MIN；两侧 stdout/rc/stderr 逐字节比对。
  任何单侧修复（只让一侧接受）都会立刻红。
- **解除条件**：哪一版真把两侧改成接受 INT64_MIN，就同步改这条契约与
  门禁（判据换成"打印 INT64_MIN 成功"）。

#### 原始登记（v4.256）

`"-9223372036854775808"` 是 int64 最小值的合法十进制写法（C 的 `strtoll`
接受它）。当前行为：

| 侧 | v4.255 之前 | v4.256 之后 |
|---|---|---|
| stage-0 | ❌ 拒（`exit(1)`） | ❌ 拒（未变） |
| qlmc | ✅ 接受（**但是靠"完全没有回绕检查"蒙对的**） | ❌ 拒（补上了回绕检查） |

v4.256 给 qlmc 补"乘法回绕成负数即溢出"检查（对齐 stage-0 的
`jcc "l" acc, 0`）之后，**两侧口径统一了** —— 但统一在"拒一个合法值"上。
这是**同口径的遗留**，不是已修。

**为什么没在同一版一起修**：要正确接受它，判据必须从"乘完变负"换成
"**无符号幅度 vs 按符号不同的上限**"（正数上限 `INT64_MAX`，负数上限
`2^63`），两侧都要改，且 qlmc 那边的检查是手写机器码，风险高于收益。

**修的时候注意**：
- 累加必须改成**无符号幅度**（不在累加中途变负）；
- 上限寄存器按 `neg` 取 `INT64_MAX` 或 `2^63`；
- 溢出判据变成"乘完/加完后 `acc > limit`（无符号）"；
- 最后取负时 `acc == 2^63` 的 `neg` 恰好得到 `INT64_MIN` 的位模式。

两侧必须同版改，否则从一个分叉换成另一个分叉。

### 7.61 🟡 待修（v4.256 登记）：v4.256 期间侦察到的其余分叉清单

v4.256 做"统一核心"时开了三路系统侦察（内建/语言特性/平台四格矩阵），
共 13 条已确认分叉。本版只收了 `substr` 与 `to_int` 两条，其余登记在此，
**按严重度排序**（详细复现见各侦察报告，`build/` 下）：

| # | 侧 | 缺陷 | 症状 | 严重度 |
|---|---|---|---|---|
| ① | qlmc | ✅ **v4.259 已修**：`map.get(缺键)` 无诊断 | 改前静默 0 / str 值 page fault；现与 stage-0 一样「诊断 + exit(1)」 | 静默错值/崩溃 |
| ② | qlmc | ✅ **v4.259 已修**：int 键 0 被静默吞掉 | 改前 `len` 报 1 但 `has`/`get`/遍历都看不到它；现与普通键完全平等 | 静默错值 |
| ③ | qlmc | ✅ **v4.263 已修**：`let c = vec[Struct].pop()` 绑到 vec 头块 | 真因小得多：`_ty_of_expr` 的 `E_METHOD` 分支只给 `get` 推元素类型、漏了 `pop` → 推断落 `TY_INT` → `c` 只分 1 个标量槽（struct 要 2 槽）→ 兜底 `MOV dst, 元素地址`。于是 `c.a` 读 `header[0]`、`c.b` 读相邻槽 —— 不崩不报错纯静默错值。修法：`if m == "get" || m == "pop"`（1 行）。顺带修好 `v.pop().a` 的编译错误 | 静默错值 |
| ④ | qlmc | ✅ **v4.257 已修**：`fs_mkdir` 失败路径 | `GetFileAttributesA` 返 DWORD 未符号扩展 → 真失败返 0。修后四格全 `-1` | 静默错值 |
| ⑤ | qlmc | ✅ **v4.262 已修**：`_sext32()` 用 `OP_SHR` 而非 `OP_SAR` | 注释写 `sar`（算术右移、保留符号位），代码发的是 **`OP_SHR`（逻辑右移）** —— `shl 32` 再把高半清零后逻辑右移 32 位**把原值原样移回来**，这个"符号扩展"辅助函数从来没扩展过任何东西。后果：`connect()` 的 `SOCKET_ERROR` 与 `-1` 永不相等 → 失败被当成功（实测返回坏句柄 `80` 继续跑）。修法：一个操作码。**方向与 v4.264 的零扩展相反** | 静默错值 |
| ⑥ | qlmc | ✅ **v4.260 已修**：`defer` 在 `break`/`continue` 跳出时不执行 | 规范 §8.6 明写三个触发点，改前只实现了两个。修后四个形态 PE+ELF 全绿，`t91_defer` 从 `assert failed: c6 len` 变 `defer ok` | 静默行为分叉 |
| ⑦ | qlmc | ✅ **v4.258 修编译期折叠；ELF-strtod 分支补运行期**：f64 字面量 `10^k` 编译期溢出 | k≥19 静默错值、k≥62 编译期挂死。负指数那一整档已真收掉（k=19..61 从 33/61 DIV 到 0/61 DIV）；编译期算不出的三类现在落到 ELF/x86-64 手写 `__fparse`（§4.6b，A64 仍拒绝） | 静默错值/挂死 |
| ⑧ | stage-0 | ✅ **v4.261 已修**：`vec[f64]`/`vec[bool]` 元素读取丢类型 | 改前 `v[i]`/`.pop()` 把 f64 打成 IEEE 位模式、bool 打成 1/0（`.get()` 对 f64 是对的）。前置真因：`_vec_tag_of` 对 bool 返回 `None`（parser 侧本就返回 bool，两套标签体系不一致）。修后六种元素 × `v[i]`/`.get()`/`.pop()` 三方（stage-0 == qlmc == 手写 oracle）全一致 | 静默错值 |
| ⑨ | qlmc | ✅ **v4.265 已修**：`for x in vec[T]` 只支持 `int`/`str` | 改前其余元素类型编译期拒绝、stride 硬编码 8。修法：新增 `_foreach_load_elem` —— 标量 8 字节 `LOAD`+`MOV`、聚合按 `_ty_size` 步长 `OP_COPY` 进循环变量帧区（`vec[u8]` 本来就是 8 字节槽，所以只有 struct 需要真步长）。七类元素（int/str/bool/f64/u8/struct/enum/vec[vec]）两侧逐字节一致 | 编译期 |
| ⑩ | qlmc | ✅ **v4.259 已修**：`map[K]V.new(cap)` 不校验容量 | 改前接受 `new(0)` → 运行期 page fault；现字面量非 2 的幂两侧都编译期拒绝（运行期表达式仍放行，与 stage-0 同口径） | 编译期 |
| ⑪ | qlmc | ✅ **v4.264 已修**：`cores()` 在 PE 上是编译期常量 4 | 改前 stage-0→PE 给真实核数、qlmc→PE 恒 4（parfor 块数也跟着用不满）。修法 (a)：IAT **表尾**追加 `GetActiveProcessorCount`（槽 36，`I_USER` 36→37）+ 新 `_gen_ncores_pe`（**`mov eax,eax` 零扩展**，与 v4.257 的符号扩展方向相反）+ `_bi_cores` 与 parfor 块数统一走 `RT_NCORES`。IAT 逐槽位自检：kernel32 pos0–18 偏移 +0..+144 全部未动、ws2 15 项全同、新旧 IAT 36/36 与 37/37 自洽 | 静默错值 |
| ⑫ | stage-0 | ✅ **v4.269 已修**：连续两个 `parfor` 归约把第一个算成 2 倍 | 真因：`opt_schedule` 在基本块内按关键路径高度调度，`clone` 无依赖且高度更高 → 被提前到归约链**之前**，12 条 `a += out[t]` 落进 `clone`→`jz` 分流窗口；`clone(CLONE_VM)` 只换子线程 rsp、rbp 仍是父线程的拷贝，于是子线程把这 12 条 RMW 又写进父线程帧槽 → 132。修法：三处 ELF clone 发射点前插 `forkguard` label 让 `[label, clone, jz]` 自成基本块；`gen_clone_jz` 的融合条件升级成**编译期断言**。最强证据：stage-1 产物 md5 修前/修后**完全相同**；78 夹具运行结果全同、产物仅 2 个（含 parfor）变化 | 静默错值 |
| ⑬ | 两侧 | ✅ **v4.266 已修**：`sleep_ms(负数)` 在 PE 上永久挂死 | PE 的 `Sleep(0xFFFFFFFF)` = `INFINITE` 永不醒来；ELF 靠 `ms/1000` 整除截断碰巧立即返回。语义决定：**负数钳到 0**（两侧、两后端同口径）—— 永不挂死优先、`Sleep(0)`/`nanosleep(0)` 两侧语义明确；不选 fail-fast 因为 `sleep_ms` 是时序原语、"算出来的超时为负"是正常边界而非用户错误。钳位在拷贝上做（不污染调用方变量）；编译期常量直接钳、零运行期指令 | 挂死 |
| ⑭ | 两侧 | ✅ **v4.270 已修**：`sleep_ms(正整数 ≥ 2^32)` PE/ELF 分叉 | PE 的 `Sleep(DWORD)` 把 2^32 截断成 0 → 立即返回；ELF 真睡 49 天。修法：**PE 分块循环睡满**（`C = 0xFFFFFFFE` = DWORD 能表达的最大非 INFINITE 值），不设上限 —— 调用方要睡 49 天就睡 49 天，"睡满"是正确的、PE 睡不了是实现限制。**不变量**：送给 `Sleep` 的实参只有常量 `C` 或余数 `m ≤ C`，`0xFFFFFFFF`（=INFINITE）数学上不可能到达。判据用 timeout + **静态核对 IR 里 `I_SLEEP` 实参是 4294967294 而非 4294967295** | 静默错值 |
| ⑮ | 两侧 | `tcp_connect` 超长 DNS 标签（>63 字节）的解析行为 PE/ELF 不一致 | **Linux** 的 `getaddrinfo` 直接判格式错（`EAI_NONAME`）→ fail-fast；**Windows** 的 `GetAddrInfoA` **接受它** → 走成功路径、rc=0。这是**平台差异、不是编译器分叉**（每侧的两个编译器各自一致）。v4.272 的负例夹具一度把它当成可移植断言，**Windows CI 因此红过一次**；v4.273 改成 POSIX-only 断言 + Windows SKIP。**教训：负例的"保证失败"要按平台分别论证** —— RFC 2606 保留 TLD（`invalid.invalid`）才是全平台可移植的，超长标签不是 | 平台差异 |

> **v5.59 复核（task-51）：15 行逐条过了一遍，结论不变（全部已收 / 平台差异）。**
> 能直接起进程的 10 行用**两编译器各编一次、比 stdout+rc**：
> ① `map.get(缺键)` 两侧同文 `quelmara: map key not found (fail-fast)` + rc=1；
> ② 键 `0` → `true / 42 / 1`（`has/get/遍历`）两侧相同；
> ③ `let c = v.pop()` 的 struct → `16`；④ `fs_mkdir` 失败/成功 → `-1 / 0`；
> ⑥ `defer` 的 `continue` 与 `break` 路径 → `30`；
> ⑦ `1e19 / 1e300 / 1e-7` 两侧同文；⑨ `for x in vec[f64] / vec[bool] /
> vec[struct]` → `1.5 2.5 3 true false`；⑩ `map.new(0)` 两侧同文拒绝；
> ⑫ 连续两个 `parfor` 归约 → `6 / 6`；⑬ `sleep_ms(-5)` 立即返回（不挂死）。
> ⑤⑧⑪⑭⑮ 是内部辅助位/平台差异，判据分别是 `tcp_loopback` 四格、
> `vec_elem_types`、`cores()` 的 PE 实测、`sleep_ms` 分块 IR 断言与
> v4.272 的平台差异说明，本轮不重跑（夹具都在门禁里）。

**另有若干"会分叉但不应单方面修"的项**（要改文档或改夹具，不是改编译器）：

- `for k in map` 的**遍历顺序**两侧不同（stage-0 用 splitmix64/FNV-1a，
  qlmc 呈插入序）。文档说"未定义"，但 `qlmc_test` 的判据是 stdout 逐字节
  —— **任何打印键或按顺序累加浮点的程序都会分叉**。要决定：统一哈希，
  还是把"不可依赖顺序"写成硬约束并加门禁。
- `read_text` 的上限两侧已不同（PE 无上限、ELF 4 MiB 静默截断），
  `02-language.md` §7.4 仍写"1 MiB、两侧一致"—— **文档已过期**。
- `args()` 的 PE/ELF 语义不同（PE 走 `GetCommandLineA` ANSI + 手写切分：
  空串被丢弃、非 ASCII 变 `??`；ELF 原样）。**两个编译器在 PE 上一致**，
  所以这是平台差异不是编译器分叉。
- `file_size(目录)`：PE `-1`、ELF `INT64_MAX`（ext4 的 `lseek` 行为）。
  两个编译器各自一致 → 平台差异。
- ~~qlmc **完全没有 ELF 网络能力**（`tcp_*`/`udp_*` 撞 v4.236 IAT 门禁），
  而 stage-0→ELF 可用。属第三阶段"Linux 网络运行时"的范围。~~
  ✅ **v4.322 + v4.323 已补**：qlmc→ELF 的 IPv4 UDP 与 TCP 全部走裸 syscall
  （`tcp_loopback`/`udp_loopback` 四格逐字节一致、`CALLIAT=0` 是门禁断言）。
  **仍存的能力边界**（都是"明确拒绝"不是静默）：ELF 的 `tcp_connect` 不收
  域名/IPv6 字面量（`exit(2)` + 点名消息），`udp_sendto6`/`udp_recvfrom6`
  仍是编译期拒绝；`tcp_listen6` 只做双栈监听（连进来的 v4 映射可用）。
  另：**stage-0 native 的 `tcp_peer_raw` 仍是 winapi `getpeername`**
  （`qlm_native.py:9186` 无 POSIX 分支）→ 那条内建的四格差分放不进夹具，
  由 qlmc ELF 的专项探针单独钉。

### 7.62 ✅ 已修（v4.305）：qlmc 的 `mem_free` 尺寸类空闲链（was: bump 分配器**不回收**）

> **历史**（v4.290 登记 / v4.295 定"契约收口"）：`t40_mem` 的
> `assert(b == a, "free list reuse")` 在 qlmc 上红 —— `mem_free` 是空操作。
> v4.295 决定"以契约定调、零编译器改动"；v4.305 **按 stage-0 的真实代码**
> 实现了尺寸类空闲链，把这条分叉收掉。
>
> **现在**：程序只要用到 `mem_free(p,n)`，qlmc 就发射 `__free` + `__alloc` 的
> 尺寸类快路径（32 字节粒度、`cls=(n>>5)-1`、`0 <= cls < 32` 即 **32..1024 B**
> 进链、与 `__alloc` 共用 bss+8 自旋锁），这些块 O(1) 复用。
> `uses_free=0` 的程序（**含编译器自身**）机器码逐字节不变。
> `t40_mem` 因此**注册进 `CASES`**（PE/ELF × stage-0/qlmc 四格逐字节一致）。
> 实现、两个坑的根因、"够不够跑 HTTP 服务"的判断与工作量区间见
> `docs/versions/v4.305/CHANGELOG.md`。
>
> **仍然成立**：`mem_free(p,n)` **要求调用点知道 n**（块头不存尺寸），
> 所以 `vec` 扩容的老缓冲、`str` 拼接的临时串**没法让容器自己 free**；
> `> 1024 B` 的块释放即丢弃。长跑服务的下一步是 **arena（按请求整体释放）**，
> 不是 GC。

`t40_mem` 有一条 `assert(b == a, "free list reuse")`：`mem_free(a, 256)` 之后
再 `mem_alloc(256)`，期望**复用同一块**。stage-0 有真正的空闲链，能复用；
qlmc 的 `mem_free` 是**空操作**（`qlmc.qma` 里 `bn == "mem_free"` 分支只对
实参求值保持副作用次序，然后返回 0），分配器是纯 bump：

```
fn mem_alloc:  RT_ALLOC（只 bump）
fn mem_free:   求值实参 → 返回 0    ← 不回收
```

所以 `t40_mem` 在 qlmc 上会红在 `free list reuse` 这一条，而**其余断言全过**。
这是**实现差异**（qlmc 侧为了编译器自身构建速度选的 bump），不是新引入的
回归 —— `t40_mem` 因此**不该**进 `CASES` 差分门禁，除非先把 qlmc 的分配器
改成带空闲链。

**复核方式**：
```bash
python3 tools/dev/diff_sweep.py --dir tests --only t40_mem --qlmc build/qlmc.exe
# 期望：PE/ELF 都 DIFF，stderr 是 `assert failed: free list reuse`
```

### 7.62.1 **契约（v4.295 定 / v4.305 起收益：复用已实现）**

`qlmc` 与 stage-0 在 `mem_free` 上的**唯一保证**是**接口形状**：

| 项 | 契约 |
|---|---|
| 签名 | `mem_free(p, n)`，**两个实参都必须给**（缺实参 = 编译期错误） |
| 副作用 | **允许**空操作（`uses_free=0` 不会有；但**块必须不再被使用**）。二者都**不**保证 `p` 之后仍可读写 —— 调用方必须在 `mem_free` 之后不再碰 `p` |
| 复用 | v4.305 起两侧都保证 `mem_alloc(同尺寸类)` **会**优先复用（qlmc 与 stage-0 同为 32 字节粒度 32 类，`t40_mem` 已钉住）；但**不保证**"释放 A 之后下一次分配一定返回 A"（还有其它尺寸类与 bump 交错） |
| 程序可观察 | 依赖"复用地址"的程序在 qlmc/stage-0 之间**现在**一致；但依赖"块首字内容保留"仍然**不可移植**（空闲链把 next 写在块首字，两侧同） |

⇒ `t40_mem` 的 `assert(b == a, "free list reuse")` 在 v4.305 起**两侧都成立**，
所以它**已注册进 `CASES`**（v4.295 那条"不可移植、不进 CASES"的结论作废）。
跨编译器仍可移植的写法是"释放后不再读写该块"。

### 7.62.2 v4.295 的实现尝试与两个硬发现（未实施，留档）

v4.295 曾按 stage-0 口径实现过一版（32 字节取整 + 32 类空闲链 + 与 alloc 共用
自旋锁 + 仅 `uses_free` 程序启用），**未合入**。两个发现必须记住：

1. **运行库是在 lowering 之前发射的**（架构级约束）。
   `main()` 的顺序是「先发入口 + 运行库，再 spawn worker 做 lowering + 发函数体」
   （函数体必须接在运行库之后）。所以**任何"按 lowering 期信息决定要不要发运行库"
   的设计都行不通** —— 第一版从 `mem_free` 降级里置 `uses_free` 标志，
   `_gen_alloc` 发射时读不到 → 快路径与 `__free` 都没发射，而 IR 里已经有
   `CALLRT RT_FREE`，修复表把 `rt_pos[RT_FREE]`（初值 **0**）填进 rel32 →
   **`call 0` = 跳回入口点重入 main = 无限分配 → 栈溢出**（与 v4.254 同一失败形态）。
   **正解**：发射运行库**之前扫 AST**（`E_CALL` 的 `nd.a` 是名字 id，与 `assert`
   同口径）判定 `uses_free`。
2. **手写机器码的 REX 位方向**（详见 `04-compiler.md` §10）：`lea rdx,[rip+bss]`
   写成 `_b(0x4C)`（REX.R=1）会编成 **`lea r10`** —— 与 v4.291 P0（`mov r8,1`
   误写 REX.R 变 `mov rax,1`）同一个根因。**别手写 `lea`/`mov reg,imm`，
   用现成助手**（`_mov_imm` 等）。

**要修的话**（~~下一版候选~~ → **v4.305 已实施**）：`RT_ALLOC` 加尺寸类空闲链、
`mem_free(p,n)` 头插回收；风险：改的是**所有分配**的路径（编译器自身构建、
`std` 全部容器），必须重跑 `bootstrap --strict` 不动点 + `parallel_j4_gate` +
性能基准（`bench/speed/run.py --only b5_string b6_hash b31_memcpy b46_strcat
b52_io_scan b61_cache_scan b79_binary_tree b87_memcopy_big`，同窗口改前/改后对比，
>5% 报停）。

**v4.305 实施后的补充（第三个坑）**：v4.295 的两个发现之外还有一条 ——
`__alloc` 的 **"只破坏 rax/r8/rcx"** 是**调用方（手写运行库）依赖的 ABI**，
不是注释。原型把 `n` 复制进 `rdx`、用 `r9/r10/r11` 弹链，命中/不命中都会冲掉
调用方还在用的中间值 → 症状是"连续两次 `mem_alloc` 拿到同一地址"（长度被冲掉
后按垃圾长度落在同一片区域）。**快路径与 `__free` 都只用 rax/r8/rcx**。
另见 `04-compiler.md §10.4`（SIB.index 的 REX.X 助手不发射 → r8 当 index 会被
静默当成 rax）。

### 7.63 ✅ 已修（v5.13）：**顶层函数重复定义**两侧不一致

#### 收口（v5.13）

- **stage-0 补齐检查**：`Parser.parse_program` 在返回前按模块内函数名查重，
  重复即 `SyntaxError("line N: 函数重复定义 name")`（rc=1）。之前各处的
  `{f["name"]: f}` 表是后写覆盖、运行时查找又可能命中先登记的那份 ——
  "跑的是哪一份"取决于具体路径，正是最难查的静默错编。
- **qlmc 诊断对齐**：原 `_fail(...)` 走 `qlmc: line N:` 前缀，去掉 CLI 前缀后
  仍与 stage-0 不同；改成 v5.9 的 `_err_line` 出口（`error: line N: ...`），
  两侧正文逐字相同。行号取函数名 token 行（与 stage-0 的 `fn` 行一致）。
- **夹具与登记**：`tests/bad/dup_fn.qma` 进 `tests/qlmc_test.py` 的
  `NEGATIVE_BOTH_SIDES`，判据是 stage-0 rc=1 / qlmc rc=2 且正文
  `line 8: 函数重复定义 f` 逐字节相同。`check_bad.py` 的 17 条"两侧同文"
  棘轮从此覆盖它。
- **复核**：`python3 tools/dev/check_bad.py` PASS（85 个负向用例）；
  `python3 tests/qlmc_test.py` 的负向段两侧同文。

#### 原始记录（v4.305）

v4.305 实现空闲链时，上一个 agent 在 `qlmc.qma` 里留下了一个**重复的
`_test_rr`**（`_gen_alloc` 旁边又写了一份，与 5314 行那份逐字节相同）。
结果：

| 编译器 | 行为 |
|---|---|
| stage-0 | **接受**，静默取**第一个**定义（`fn f() {return 111}` 后再来一个 `return 222` → 打 111），rc=0 |
| qlmc | **编译期拒绝**：`qlmc: line 4: 函数重复定义 f`，**rc=2**，无产物 |

最小复现（`dup.qma`）：

```qma
fn f() -> int { return 111 }
fn f() -> int { return 222 }
fn main() { print(f()) }        // stage-0: 111 / qlmc: 编译期错误 rc=2
```

**为什么危险**：stage-0 静默取第一个定义 → 一份"能编过、跑的是另一份代码"的
源码在 stage-0 链路上完全看不出问题，直到自举到 stage-1→stage-2（qlmc 编自己）
才在**编译期**炸。v4.305 就是这样才发现的（`bootstrap --strict` 的 `[1]` 红）。

**判定**：**qlmc 的行为是对的**（重复定义是源码错误），stage-0 的宽容是缺陷。
v4.305 只**删掉重复定义**、没修 stage-0（属 stage-0 侧的诊断收口，独立任务）；
**v5.13 已按上面的收口补齐两侧**，不再需要"不能拿 stage-0 的编过当证据"的
免责说明 —— 但自举链路仍应跑 `bootstrap --strict`（它用 qlmc 编自己，能抓到
跨模块/模板展开层面的重名）。

### 7.64 🟡 仍潜伏（v4.307 发现 / v5.18 判不可执行 / v5.45 复核未修）：**vreg 编号位移可能触发既有 f64 潜伏缺陷**

**状态：只是被绕开，没有被修掉。** v4.307 做整数除零守卫时踩到它，最终通过
"恢复 E_BIN 原有 vreg 分配顺序"绕过 —— 缺陷本体仍在，任何未来改变 vreg
编号顺序的改动都可能再触发。

> **v5.45 复核（v5.14–v5.45 的 32 个 CHANGELOG 里没有它的修复记录）**：
>
> - v5.18 把 D06（本条）判为**"不可执行"**：依赖 PRE-D（vreg 编号控制器）未实现、
>   无独立最小复现；本轮不动编译器核心且不冷编，无法验证或收口。
> - v5.45 的 `bootstrap/qlmc/qlmc.qma` 在 E_BIN 求值序处仍写着
>   "vreg 分配顺序也别改 … 触发 f64 结构体字段相加的静默错值（s21_f64 的 4→3）"，
>   说明它**仍被当成不可动的契约**，不是已修。
> - 因此**本条不能标 ✅**。任务书把它列为"已修"与版本目录不符；若日后修掉，
>   判据应是"能确定性移位 vreg 编号的控制器 + 旧复现转绿"，而不是 `s21_f64`
>   常绿 —— 它从 v4.307 起就一直绿，只是早期警报。

**现象（最小可观察）**：同一份源码

```qma
struct V { x: f64, y: f64 }
fn main() {
    let v = V { x: 1.5, y: 2.5 }
    print(to_int(v.x + v.y))     // 正确 4；触发缺陷时 3
}
```

**触发条件**：不是源码层面能构造的形态，而是**编译器内部的 vreg 编号顺序**。
v4.307 首版把 `bootstrap/qlmc/qlmc.qma` 里 E_BIN 的 `let d = _vnew(fc)` 从
"求值 r/l 之前"挪到了"之后"（为了先求值再决定要不要加除零守卫）—— 这只对
`/`/`%` 有逻辑意义，但让**整程序的 vreg 编号整体位移**，于是这个原本正确的
程序产出 3。恢复分配顺序后立即恢复 4。

**定位线索**：
- 差值恰好是 **1**（4 vs 3），像是"取整方向/精度丢失"：两个字段单独
  `to_int(v.x * 2.0)` / `to_int(v.y * 2.0)` 都正确（3 / 5），只有
  `v.x + v.y` 的和错 —— 说明两个 f64 字段被**按截断后的整数值**相加
  （1+2=3），不是 f64 加法本身算错；
- 与 v4.287（use 计数配对）、v4.296（活跃区间起点必须跟随定义点）同类：
  **"看起来无关、实际是全局契约"**；
- 触发点在 `_lower_expr` 的 E_BIN → `_vnew` 分配序，表象在寄存器分配
  / f64 值类型标记。

**为什么没修**：目前**无法稳定构造最小复现**（只能靠"改变 vreg 编号"间接触发，
且触发集合未知）；在拿到独立复现前改寄存器分配器风险大于收益。
**判定**：登记为已知潜伏缺陷，保持 `qlmc_test` 的 `s21_f64` 判据常绿作为
早期警报；**任何动 vreg 分配顺序 / lowering 求值序的改动，必须跑
`qlmc_test` 看 `s21_f64` 是否仍为 4**。

**证据**：`docs/versions/v4.307/CHANGELOG.md` §三b（两轮自伤回归 + 教训）。

> **v5.58 复核（task-34 D）**：夹具 `tests/pit_u01_vreg_f64.qma`
>（`V{x,y}` 的 `v.x + v.y` + 两个变体）已入 `CASES`，在 stage-0 与 qlmc
> 的 PE/ELF 上都是 4/30/8。另做了一个**不提交**的实验编译器：把
> `bootstrap/qlmc/qlmc.qma` 的 E_BIN 分支改回 v4.307 首版写法（先求值
> `r/l`、再 `let d = _vnew(fc)`）冷编 → 同一夹具仍是 4/30/8，**未复现**。
> 因此本条**不转 ✅**：触发集合未知，"这次没踩到"不等于"已修"；定案仍需
> 一个能确定性扫 vreg 编号的控制器（PRE-D）。

> **v5.59 复核（task-51）**：探针 `tests/pit_u01_vreg_f64.qma` 在当前编译器上
> 仍是 **4 / 30 / 8**（stage-0 与 qlmc 的 PE/ELF 四方一致）。本轮不再重复
> task-34 的 E_BIN 求值序实验 —— "换一种任意写法再没复现"不构成比它更强的
> 证据，而触发集合未知正是本条的定义。**判定不变**：保持 🟡 潜伏，
> `D_RETAIN` 的 7.64 保留，判据仍是"能确定性移位 vreg 编号的控制器（PRE-D）
> + 旧复现转绿"，不是 `s21_f64` 常绿（它从 v4.307 起就一直绿）。
>
> **v5.70 实证（DEFECTS-R5 §1，**本条铁律的量化落地**）：v5.70 修求值次序时
> 在 `bootstrap/qlmc/qlmc.qma` 里**新增了一个真函数**（`_has_call_free`，含
> `let` / `if` / 递归三处局部），于是编译器自身的帧槽编号整体位移 —— 它编
> **任何**程序时产物都与基线不同：534 个语料 × {PE, ELF} 里 **PE 269 对中
> 138 对、ELF 211 对中 131 对**字节不同（ELF 差异集合 ⊆ PE），其中 10 对
> 连 `.text` 段大小都变了（多/少一个 8 字节槽 ⇒ 帧对齐跃迁到下一页）。
> **结论：加入新函数会改变帧槽编号，所以同类改动的惰性判据只能是
> 「指令流等价 + `.text` 大小不变（或变化可解释为帧对齐）+ 行为对拍」，
> 不是逐字节。** 逐字节只适用于"不改变编译器自身活跃值/帧布局"的改动。
> 完整数据与判据见 `docs/reports/DEFECTS-R5-REPORT.md` §1.4。

### 7.65 ✅ 已定档（v4.323）：**编译器产物依赖并发度（`-j` 值）**

**一句话**：同一份源码、同一个编译器，`-j 1` 与 `-j≥2`（含 `auto`）产出的可执行文件
**不是逐字节相同**的 —— 差 5 个字节，全部在一处 `r8 ↔ r9` 的寄存器选择上，
文件大小、语义都不变。因此"不动点"门禁若一边用 `-j auto`、一边用 `-j1`，
就是**结构性必红**（v4.305 §4.2 先发现；本条为 v4.307 合并验收时的**独立复验**）。

#### 独立复验（本次，纯主线 + 纯主线源码）

- **纯主线冷编编译器**：`68cca51` 源码冷编 → md5 `1a02079b03cadc767ded0f0f0ef08678`
  （304.55 s）。
- **纯主线源码**：`git show master:bootstrap/qlmc/qlmc.qma`（md5 `32eea4fe…`）。
- 同一编译器、同一源码：

| 模式 | 产物 md5 | 大小 |
|---|---|---|
| `-j auto`（默认） | `e4115c396de2d165aa7176995ce1bd53` | 相同 |
| `-j 1` | `cbee29ae5395a90016e16a7dc6ac868d` | 相同 |

- `cmp -l`：**正好 5 个字节不同**，偏移 **955726 / 955733 / 955740 / 955743 / 955750**；
  字节变化 `0x05→0x0D`、`0xC0→0xC1`、`0xC0→0xC8`、`0x88→0x80`、`0xC8→0xC0`
  = 一段 `lea reg,[rip+bss]; add reg,0x1f0; mov rax,reg; mov reg2,[rax]; mov rax,reg2`
  里 `reg/reg2` 从 `r8/r9` 对调成 `r9/r8`。**与 v4.305 §4.2 描述的 5 字节 / `r8 vs r9`
  模式逐项一致**（仅偏移随源码版本变化）。
- **同一 `-j` 下确定性**：同编译器 `auto` 连跑两次 md5 相同、`-j1` 连跑两次相同
  ⇒ 不是竞态，是**分批边界决定的可复现差异**。
- 合并树侧同样复现：stage-1（`89571fef…`）编合并源码，`auto`=`3bff5bbf…`、
  `-j1`=`d4581dbb…`；`stage2`/`stage3` 同尺寸（1,082,880 B）差 5 字节。

#### 根因线索（沿用 v4.305 §4.2）

疑似 `_compile_range` 里**跨函数复用的 `ucnt` / `baked` 等缓冲未清干净**：
并行模式把函数分批喂给 worker，分批边界随 `-j` 变化 → 某个函数的寄存器选择
跟着变。**独立缺陷，与 v4.305/v4.307/v4.317 的功能改动零关系**（v4.305 已用
改前基线 `build/qlmc_base.exe` 逐字节复现证明零回归）。

#### 影响与门禁现状

- `bootstrap --strict [3]` **之前是结构性必红**（v4.305 §4.2 / v4.317 CHANGELOG
  已记录）；v4.307 合并验收时把它改成 stage-2 也用 `-j1`，`[3]` 才真正验证
  "**同一 `-j` 下**的不动点"（详见 `bootstrap_test.py` 注释）。
- **这条门禁当前是"变诚实"，不是"变绿"**：`-j` 依赖本身还没修。

#### 修好后的验收要求

1. 新增更强断言：**`-j auto` 产物 == `-j1` 产物**（对 qlmc 自身与 `tests/selfhost/`
   全部夹具；后者已有 `parallel_j4_gate` 60 次用例，需扩到"编自己"这种大输入）。
2. 再跑 `bootstrap --strict [3]`（stage-2 恢复 `j=0` 也应 PASS）。
3. 修法建议：检查 `_compile_range` 的跨函数复用缓冲（`ucnt`/`baked` 等）在每批
   / 每函数开始时的重置；或用"分批只影响调度、不影响分配决策"的隔离。

**证据**：本例复验命令与数字见本条；v4.305 单方报告见 `docs/versions/v4.305/CHANGELOG.md §4.2`。

#### 根因（v4.323 定位到函数级）与修复

**不是竞态**：差异是"分批边界决定的可复现差异"，根因是
`_fc_reset`（每函数重置）**漏清 `C_SRET`** —— 而 `FnCtx` 是"一个 worker 建一次、
之后每个函数复用"，所以任何没清的状态都会让"这个函数的产物取决于该 worker
之前编过哪些函数"，也就是取决于 `-j`。

定位手段（不需要改编译器）：

1. 从产物里按 **16 字节对齐 + 函数序言**（`push <callee-saved>...; push rbp;
   mov rbp,rsp; sub rsp,N`）切出函数边界；
2. 用 `qlmc irdump <src>` 打出的 `frame=NB` 逐个校验（`_emit_fn` 的帧大小公式
   可从序言的 `sub rsp` 还原）→ 得到 **偏移 → 函数名** 的映射；
3. `cmp -l` 的 5 个字节落在同一个函数里 → 该函数是 `_uses_free_now`：

```qml
fn _uses_free_now() -> int {
    return mem_load64(static_word(SW_USESFREE), 0)
}
```

产物里对应的 5 个字节（本树偏移 982493..982517）是：

```
   lea r9,[rip+bss] ; add r9,0x1f0 ; mov rax,r9 ; mov r8,[rax] ; mov rax,r8   (-j1)
   lea r8,[rip+bss] ; add r8,0x1f0 ; mov rax,r8 ; mov r9,[rax] ; mov rax,r9   (-j>=2)
```

**传播链**（为什么一个"没清"的计数器会改寄存器选择）：

- `C_SRET` 只在"本函数返回聚合"时被 `_lower_fn` 写，从不归零；
- `_temp_touched`（给分配器排临时值顺序）会读它：`sv > 0 && sv < len(touched)`
  → `touched[sv] = 1`，目的是让 sret 指针跨 `RETAGG`/`RETSRET` 活着；
- 读到**上**个函数的 sret vreg（qlmc 里恒为 1）后，本函数里编号 1 的 vreg 被
  凭空标活 → 进 `_temp_start_order` → `_alloc` 给它 R8 并记 `rend[0]=en`；
- `_uses_free_now` 的 vreg 1 正是被 `_opt_strength` 折进 `add reg,496` 的常量
  `SW_USESFREE=62`，活跃区间 [0,4] 本来是**空的** —— 它一占 R8，后面真正的
  地址临时值就退到 R9；
- `-j1` 时一个 worker 编全部 635 个函数、见得到前面所有聚合返回函数
  （`_t`/`_cur`/`_new_fc`，全在 238 号以前）；`-j>=2` 的最后一个 worker 区间
  （本树 317/476/555..634）里**一个聚合返回函数都没有** → `C_SRET` 恒 0。
  这解释了"`-j2`/`-j4`/`-j8` 彼此相同、只和 `-j1` 差"。

**修复**（`bootstrap/qlmc/qlmc.qma`，`_fc_reset`）：

- 归零 `C_SRET` / `C_NXF`（XMM 变量寄存器计数）/ `C_DEF`（defer 栈深度）/
  `C_NSAVED`（callee-saved 个数）；
- 补清 `vdecl` —— 唯一一张以前没 `clear` 的 vreg 平行表（靠 `_new_var` 的
  `set(v,ty)` 侥幸正确，长度却随函数数单调增长）；
- 判据写进注释：**"这个值是否可能依赖本函数之外的东西"**，不是"现在有没有症状"。

`_compile_range` 里另外 9 个复用缓冲（`ucnt`/`baked`/`csb`/`lpm`/`cok`/`cval`/
`use`/`ndef`/`out`）逐个核过：**都在自己的消费者入口按本函数长度 clear + 重填**
（`_alloc_vars` / `_alloc` / `_build_loop_mask` / `_opt`），没有同类问题。

**验证**（用修复前的 stage-2 编修复后的源码，六种模式）：

| `-j` | 产物 md5 | 大小 |
|---|---|---|
| 1 / 2 / 4 / 8 / 16 / 默认(auto) | 全部 `d38cd0863a0cdd2ecc0f0764c724dd5a`（本树） | 1,110,016 B |

注意 **`-j1` 的产物变了**（1,106,432 → 1,110,016 B）：旧 `-j1` 产物建立在
`C_SRET` 脏数据上（一个不该占寄存器的死 vreg 占了 R8），新产物以"干净状态"
为准。这正是"修对了"的方向，不是回归。

**门禁**：

- `tests/bootstrap_test.py [1]/[3]` 恢复 `-j auto`（v4.305..v4.322 的"两侧都
  `-j1`"是掩盖）；
- 新增 `[3.5]`：**`-j auto` 产物 == `-j1` 产物**（硬门禁，不受 `--strict` 影响）；
- `tests/parallel_j4_gate.py --self-compile`：拿编译器编自己当夹具。
  **小夹具不够** —— `sse_demo` 在 `-j1` vs `-j4` 下一直绿，同一台机器上编
  `qlmc.qma` 才暴露 5 字节（"用错夹具等于没门禁"第三次）。

#### 没能做成小夹具（如实记录）

**结论：这条缺陷没有（本版没找到）可用的"小夹具复现"。** 复现需要同时满足：

1. 同一个 worker 里，**聚合返回函数**排在前面（把 `C_SRET` 置成 1）；
2. 目标函数里 **vreg 1 是一个"死了但 `vend` 还留着"的临时值**
   （`_uses_free_now` 里是 `static_word` 的槽号常量被 `_opt_strength` 折成
   `add reg, 496` 的立即数）；
3. 该临时值的区间 `[vstart, vend]` 要**盖住后面某个真临时值的起点**。

第 2 条在用户级源码里很难构造：常量在 AST 期就被折掉，而"常量 → 立即数"的
强度削减要求常量在**右操作数**、且**先于**左操作数被降到 IR（qlmc 是左优先
降级），只有 `static_word` 这种"参数常量先出、地址后出、再相加"的内建形状
恰好满足。试过 `struct` + `fn probe() -> int { return now_ns() + 62 }` 等
6 种形状：`-j1 == -j2` 逐字节相同（`build/diag/gen.py` 可复跑）。

所以门禁口径是"**编自己**"（`--self-compile`），它天然覆盖全部 635 个函数和
真实的分批边界。

---

### 7.66 ✅ 已定档（v4.319）：**堆预留默认值两侧不同**——编译配置差异，**不是语义分叉**

#### 现象

`heap_reserved_mb()` / `heap_limit_mb()` 在"没有显式 `--heap-mb`"时的**绝对值**
两侧不同：

| 编译器 | 默认预留 |
|---|---|
| qlmc | `HEAP_SIZE = 256 MB`（`const HEAP_SIZE = 0x10000000`，烧进 `VirtualAlloc`/`mmap` 参数） |
| stage-0 | `[memory] heap_limit_mb` 默认 **512 MB**（`tools/stage0/qlm_native.py`） |

#### 定性

**这是编译配置默认值差异，不是语义分叉。** 两个运行时的契约（v4.319 起两侧
都实现，见 `docs/versions/v4.319/CHANGELOG.md`）：

- `heap_reserved_mb()` = **当前编译配置的预留总量**（语义一致，数值由各自编译
  配置决定）；
- `heap_limit_mb()` = **当前生效上限**（初始 = 预留量；`heap_set_limit_mb(n)`
  可运行期收紧，`n=0` 恢复到预留量；**运行期不能超过预留量**——要更大预留
  必须重编译/改配置）；
- `heap_used()` / `heap_used_mb()` = 已用字节/MB（首次分配前 0）。

#### 本版**不统一**默认值的理由

统一（例如 qlmc 改成 512 MB）会改变**所有 qlmc 产物**的字节（`HEAP_SIZE` 是
`VirtualAlloc/mmap` 的 imm32，且虚拟地址布局随之变），那是一次全产物 A/B 重做；
而 `heap_set_limit_mb` + `--heap-mb` 已经给了控制权。**留档不修。**

#### 夹具口径（必须遵守）

`tests/selfhost/s106_heapcfg.qma` **只断言关系、不打印绝对值**：

- `heap_reserved_mb() >= heap_limit_mb()`；
- `heap_set_limit_mb(32)` 返回 `>0 && <=32`，随后 `heap_limit_mb() <= 32`；
- `heap_set_limit_mb(0)` 后 `heap_limit_mb() == heap_reserved_mb()`；
- `heap_used()` 的增量关系（`used_mb` 与 `used>>20` 一致）。

**任何"把默认预留量写成数字"的断言都是不可移植的**（与 §7.62.1 的 `mem_free`
契约同一个道理：钉实现细节会把配置差异固化成伪契约）。

---

### 7.67 ✅ 已定档（v4.323）：**子线程栈默认值只有 wine 是 1 MB —— `-j>1` 静默错编的第二个来源**

#### 现象

`parallel_j4_gate`（`-j4` 编 `examples/sse_demo.qma`）在 **Linux/wine** 上
100 次里坏 7~29 次：产物 md5 各不相同、`.text` 比正常**小 3 KB**（24576 vs
27648），偶尔还 `vec index out of bounds`。而同一门禁在 Windows CI 上
**一直 60/60 绿**。

#### 根因

`spawn` / `thread_start` 建线程时把 `CreateThread` 的 `dwStackSize` 传 **0**。
这个 0 的含义**不是规范里的"给我够用的"**：

| 平台 | `dwStackSize = 0` 的实际含义 |
|---|---|
| Windows | 用 PE 头里的 `SizeOfStackReserve` —— qlmc 产物是 **16 MB**（`qlm_pe.py` 写 `0x1000000`） |
| wine | **1 MB**（wine 的实现，不看 PE 头） |
| stage-0 的 ELF 路径 | `mmap` 给 **512 KB** |

于是 worker 线程在编大函数时撞栈溢出：

```
err:virtual:virtual_setup_exception stack overflow 768 bytes
    addr 0x6fffffd48654 stack 0x108c0d00 (0x108c0000-0x108c1000-0x109c0000)
```

线程直接死掉，`_compile_range` 里那一段函数体**一条都没写进 hdr**
（`coff/clen` 保持 0）→ 拼接时那些函数变成 0 字节、后续偏移整体前移 →
"产物小 3 KB、能跑但语义错"。**没有任何报错**，只看得到 md5 不同。

这解释了两件历史悬案：
1. 为什么 v4.289 的 P0 在 Windows 修好（v4.291 分配器锁）之后仍然复现
   （**是两个缺陷叠加**，栈这个只在 wine 上发作）；
2. 为什么"小夹具敏感度"那么怪（`sse_demo` 的某个函数需要 >1 MB 栈）。

#### 修复

- `bootstrap/qlmc/qlmc.qma`：新增 `THREAD_STACK_BYTES = 0x1000000`（16 MB，
  与 PE 头完全一致），三个 PE `CreateThread` 站点显式传它（`_lower_spawn` /
  `_emit_spawn_call`（内建 `spawn`）/ `thread_start`），ELF 的
  `RT_SPAWN_ELF` mmap 也从 1 MB 改成同一个常量。
- `tools/stage0/qlm_native.py`：`STACK_SZ` 512 KB → **16 MB**（ELF），三处
  `CreateThread(..., 0, ...)` 的第 2 实参改成 `STACK_SZ`。

**注意自举链的先后**：改的是"编译器生成线程时的参数"，所以修复只有在
**用修好的编译器再编一次**之后才生效（stage1 由 stage-0 编，所以 stage-0
也要改；stage2 由 stage1 编，自然带上）。

#### 为什么是这个量级

栈是**保留量**、按需提交/分页，16 MB 只增加地址空间（主线程本来就是这个
数）。512 KB/1 MB 对"递归下降解析 + 递归降级"的编译器本来就不够。

#### 验证

- `parallel_j4_gate --runs 100 --target win`：**PASS 100/100**（修前 7~29% 红）；
- `parallel_j4_gate --runs 100`（ELF 侧）：**PASS 100/100**；
- 六种 `-j`（1/2/4/8/16/auto）编 `qlmc.qma`：md5 全同
  `40fa7438049bd04f36d5dbff85be01b4`（1,110,528 字节）；
- `bootstrap_test --strict`：`[2] 102/102` + `[3] 不动点(-j auto)` +
  `[3.5] -j auto == -j1` 全 PASS。

详见 `docs/versions/v4.323/CHANGELOG.md`。

### 7.68 🟡 已知风险（v4.325 登记，不修）：qlmc 整数回调 / `@ffi` 的四条边界

v4.324 调研（`docs/versions/v4.324/CHANGELOG.md` §5）+ v4.325 门禁
（`tests/selfhost/s109_cb_thread.qma` / `s110_cb_wait.qma` /
`s111_cb_timer.qma`，断言段在 `tests/qlmc_test.py` 的「C 回调：Win64 整数
ABI」）确认：**qlmc 的入向整数回调今天可用**，依据是它的函数 ABI 已经是
Win64（`RCX/RDX/R8/R9` + 32 B shadow + call 点 `rsp≡0`）。下面四条是
**真实风险，本版不修**，登记下来避免把"CI 绿"误读成"C 互操作安全"。

| # | 风险 | 后果 | 证据 / 复核 |
|---|---|---|---|
| 7.68.1 | **没有 `.pdata` / unwind 信息** | C++ 异常或 SEH 展开**穿过 Quelmara 回调帧**时行为未定义（Windows 要求非叶子函数有 pdata/xdata）。异常不会在回调里被捕获，栈回溯也不可信 | qlmc 的 PE 只写 `.text/.rdata/.bss` 三节，数据目录除 import 外全 0（`docs/04-compiler.md` 的 PE 节表说明）；回调 `worker`/`wait_cb`/`timer_cb` 实测 `frame=32B` 但没有 unwind 描述 |
| ~~7.68.2~~ ✅ v5.71 | ~~**qlmc 没有 `cstr_read`**~~ **已修** | C 返回的 `char*` 转 `str` 需要真扫 NUL 再建长度头。qlmc 现在实现为「纯既有 IR 的 S 形扫描 + `_bi_mem_str`」，**零新 opcode / 零新运行库例程 / 零新 `static_word` 槽**，三端（PE / ELF / AArch64）同一份路径；上界 64 MB，扫满无 NUL 就 `exit(7)` fail-fast（**v5.72 起 stage-0 同口径**，见 `DEFECTS-R7-REPORT.md` §2） | 判据：`tests/t210_cstr_read.qma`（进 `CASES` 真差分）+ 三端逐字节；详见 `docs/reports/DEFECTS-R6-REPORT.md` §3 |
| 7.68.3 | **`bool` 返回不截断** | C 的 `BOOL` 高位脏时可能把 `false` 读成 `true`（概率低但真实）；`bool` 形参出向也不保证 32 位 | qlmc 的 `_store_rax` 存整个 `RAX`；stage-0 在 `qlm_pe.py` 的 `@ffi` 返回路径做了 32 位零扩展 |
| 7.68.4 | **stage-0 奇数个栈实参时 call 点 `rsp≡8`** | Win64 要求 `call` 那一刻 `rsp≡0`。Wine 容忍（实测 7 参探针能跑），**真 Windows 不保证** —— 被调方里对齐 SSE 存取可能 AV | stage-0 的栈实参区只 `sub rsp,8n`、不补齐 16（`tools/stage0/qlm_native.py:12881`、`13975`）；v4.324 用 7 参探针反汇编确认 `sub rsp,8` 后直接 `call` |

**门禁覆盖的边界**：四条里，只有 7.68.2/7.68.3 的**出向 qlmc 行为**没有
专门断言；7.68.1 与 7.68.4 完全没有运行期判据。`s109`–`s111` 钉住的是
"整数回调能跑且实参对了"，**不是**"回调帧对异常安全"或"stage-0 对齐正确"。
要做后者需要：给 PE 加 `.pdata`/`.xdata`（编译器改动）、给 stage-0 的栈
实参区补齐 16（后端改动）、以及真正在 Windows 上跑回调探针（本机只有 Wine）。

**v5.63.1 复核（task-11，2026-12-17）**：四条逐条起最小探针（探针原文与
命令见 `docs/reports/DEFECT-LEDGER-V563.md` §6.4）——
7.68.1 仍成立（`objdump -h build/qlmc.exe` 只有 `.text/.rdata/.bss`，
Exception Directory 的 size 是 0）；**7.68.2 已于 v5.71 修掉**（当时 qlmc 编
`cstr_read` 探针 rc=2 `未定义函数 cstr_read`、stage-0 rc=0；现在两侧同值，
见 `DEFECTS-R6-REPORT.md` §3）。**v5.72 把"两侧同值的范围"补齐**：stage-0 原先
没有 64 MiB 上界（`DEFECTS-R6-REPORT.md` §10 第 5 条），现在两侧扫满 64 MiB
无 NUL 都 `exit(7)`；判据 `tests/cstr_read_bound.qma.txt` 对**两个编译器各编
一遍**、两边都要求 rc=7（`DEFECTS-R7-REPORT.md` §2）；7.68.3 仍成立
（`irdump` 的 `main` 是 `CALLIAT` 后直接 `PRINT`，没有 `TRUNC`/`MOVZX`）；
**7.68.4 本轮未复现**：同一台机器上 7 参 `@ffi` 调用点发射的是
`sub $0x40,%rsp`（32 B shadow + 3×8 栈实参 + 8 B 补齐，16 对齐），
不是 v4.324 记录的 `sub $0x8` 后直接 `call`。两种可能：v4.324 的探针
走的是别的后端/形状，或该路径后来被改过。**没有改任何代码，也不据此声明
"已修"** —— 需要真 Windows + 对齐 SSE 的被调方才能证伪，条目保持登记。

### 7.69 ✅ 已修（v5.13）：**空体函数被当成"无体声明"，直接调用发假 IAT 槽**

#### 收口（v5.13）

- **根因**：`_block()` 对空 `{}` 返回 `head = -1`，`_fn()` 原样填进
  `Fn.body`，与 `@ffi` 声明共用"没有体"的哨兵。
- **修法**（按下面"修复方向"第 1 条）：`_fn()` 在非 @ffi 的函数上解析完
  块后，若 `body < 0` 就补一条 `S_NOP` 节点（新增 `const S_NOP = 27`，
  `_lower_stmt` 直接 `return`，不发指令）。`body` 从此永远指向真实节点，
  与 `ffi_idx >= 0` 的声明彻底分开；调用点 `body < 0` 分支只剩真正的
  @ffi。
- **门禁**：
  - 新夹具 `tests/selfhost/s104_empty_body.qma` 进 `tests/qlmc_test.py`
    的 `CASES`（PE 四格 stdout/rc 逐字节，旧编译器在第一次调用即
    page fault rc=5）；
  - `tests/qlmc_test.py` 新增静态 IR 段：`irdump ... main --target win`
    必须含 1 条 `CALL`、`CALLIAT` 计数为 0。
- **复核**：`wine build/qlmc.exe irdump tests/selfhost/s104_empty_body.qma
  main --target win` → `CALL dst=1 imm=0`（修前 `CALLIAT ... imm=37(select)`）；
  自举不动点 md5 `d9436d89…`（stage2 == stage3）。

#### 现象

`fn f() {}`（空体函数）的空块与 `@ffi` 声明在 AST 里共用
`Fn.body < 0` 这一表示：`_block()` 对空 `{}` 返回 `head = -1`，
`_fn()` 把它原样填进 `Fn.body`。于是：

- `_lower_fn` 看到 `body < 0` 直接 `return`，把空体函数当成 `@ffi` 声明，
  **不生成任何函数体**；
- 调用点 `_lower_call` 看到 `f.body < 0`，走 `@ffi` 的 `OP_CALLIAT`，
  槽号 = `I_USER + f.nlocals`。普通函数的 `nlocals` 是 `ffi_idx = -1`，
  所以槽号是 `I_USER - 1` —— **假槽**（不是用户 `@ffi` 的槽）。

当前源码 `I_USER = 38`，所以槽号 = **37**（`select`）；更早的编译器
`I_USER` 较小，同一路径落到 **35**（`DeleteFileA`）。两个名字都是假的：
这个函数既不是 `@ffi`，也没有任何 IAT 槽。编译期**不报错**（PE），
运行期会以不确定的实参调用一个 Win32 API；ELF 目标则撞 v4.236 的
`CALLIAT` 门禁，被报成"槽 37 = select"。

#### 复现（本树实测）

```bash
printf 'fn f() {}\nfn main() {\n    f()\n}\n' > /tmp/empty_body.qma
wine build/qlmc.exe irdump /tmp/empty_body.qma main --target win
#   旧编译器（I_USER 较小）：CALLIAT ... imm=35(DeleteFileA)
#   合并后新编译器：       CALLIAT ... imm=37(select)
wine build/qlmc.exe build /tmp/empty_body.qma --target elf -o /tmp/empty_body.elf
# qlmc: 内部错误：ELF 目标上出现了 IAT 调用（槽 37 = select）
# （旧编译器同一条路径报 槽 35 = DeleteFileA）
```

#### v5.3 当时的处置（历史）

这是**独立缺陷**，与 v5.3 epoll / reactor 无关；当时按验收约定不在本版修。
`std/net/reactor_linux.qma` 的空回调只作为**函数值**传参（`net_serve` 里
按 `on_data == 0` 判空），不会直接调用空体函数，所以本版交付不受影响。
但用户代码直接调用 `fn f() {}` 会静默编出错误的 PE，属于应尽快单独
修的高危语言层缺口。

#### 修复方向（v5.13 已按第 1 条实现）

1. ~~让空块在 AST 里有一个真实节点~~ **已做**：空块补 `S_NOP`，`body`
   不再是 `-1`；`@ffi` 声明仍用 `ffi_idx >= 0`，两条路径不共用哨兵。
2. ~~调用点对"有声明但无体且非 @ffi"显式报错~~ **不需要**：修好后这种
   状态在 AST 上不可表达，调用点 `body < 0` 只剩真 @ffi。
3. ~~加门禁~~ **已做**：`s104_empty_body.qma` 进 CASES + qlmc_test 的
   静态 IR 段断言 `CALL` 且 `CALLIAT`=0。

### 7.70 ✅ 已修（v5.9）：`_ty_of_expr` 的五类漏项

v5.8 让 `let x: T = init` 的**类型注解检查**在两侧生效（`qlmc` 的
`_check_type_annot` + stage-0 的 `Lower._check_type_annot`）。审计时确认：
`_ty_of_expr` 是"布局用"的类型推断，不是完整类型系统。下面五类形态会被它
报成 **`TY_INT`**（或硬编码元素类型），但运行期实际不是 int。v5.8 **只登记
不修**，绕法是独立函数 `_ty_annot_actual` 显式分支 + 放行表，**不裸比类型码**。

v5.9 修掉 1–4（qlmc + stage-0 元素类别同步），并把 `_ty_annot_actual` 里
对应的显式绕行分支改为直接委托 `_ty_of_expr`；数组放行从"只比是数组"收窄为
"元素类别必须一致"（整数宽度仍归 int 类，长度仍不比）。5（接口装箱）在
qlmc 侧不适用（qlmc 不支持 `interface`，parse 期就拒），stage-0 侧本来就由
`_annot_compatible` 的 `_is_iface(aex)` 放行 + let 降级装箱，v5.9 补了
stage-0-only 回归断言。

| # | 形态 | 修改前 `_ty_of_expr` | v5.9 结果 | 直接比类型码会误报的写法 | 状态 |
|---|---|---|---|---|---|
| 7.70.1 | `E_BIN` 比较 / 逻辑（`==`/`!=`/`<`/`<=`/`>`/`>=`/`&&`/`\|\|`） | `TY_INT`（v2.38 注释写明"比较仍返回 int"） | `TY_BOOL` | `let ok: bool = a < b` | ✅ |
| 7.70.2 | `E_BIN` 字符串拼接（`"a" + s` / `s + "a"`） | `TY_INT` | `TY_STR`（两侧都是 str） | `let s: str = "a" + b` | ✅ |
| 7.70.3 | `E_NUM` 的 `true`/`false`（`ty=TY_BOOL`） | `TY_INT`（没有 `E_NUM` 分支） | `TY_BOOL` | `let b: bool = true` | ✅ |
| 7.70.4 | `E_ARRLIT` 元素类型 | **硬编码** `TY_ARRAY + (len << 8) + TY_INT` | 第一个元素的类型（空数组仍 int） | `let a: [2]f64 = [1.0, 2.0]` | ✅ |
| 7.70.5 | `E_STRUCTLIT` 对接口注解（隐式装箱） | 具体 struct（`TY_STRUCT + idx`） | stage-0：注解侧按接口放行（原本就正确） | `let i: Iface = make()`（stage-0 侧） | ✅ |

同一张审计表还记了一例（同属保守放行）：**`E_METHOD` 的 str 接收者**
（`s.substr(...)` 等）只处理 `vec`/`map` 接收者，其余落 `TY_INT`；实际是方法
返回类型。**它不在五类里，v5.9 未动** —— `_ty_annot_actual` 对 str 接收者
方法仍返回 -1（放行），未来修类型推断时一并处理。

**复核判据**（v5.9 实测）：
`let ok: bool = a < b`、`let s: str = "a" + "b"`、`let b: bool = true`、
`let a: [2]f64 = [1.0, 2.0]` 全部**接受**；`let x: int = "hello"` 两侧**拒绝**；
`let a: [2]f64 = [1, 2]` 两侧**拒绝**（元素类别收窄）。
证据：`docs/versions/v5.9/CHANGELOG.md`、`tests/selfhost/s115_tyinfer_gaps.qma`、
`tests/bad/type_annot_array_mismatch.qma`、`tests/qlmc_test.py` 的
「定长数组注解」/「接口隐式装箱」段。

> **给下一个做类型系统的人**：五类漏项已修，`_ty_annot_actual` 对
> E_NUM / E_BIN / E_ARRLIT 已直接委托 `_ty_of_expr`。放行表里仍是**语言规则**
> （必须保留）：整数宽度 ↔ int、int → f64（v4.246）、int ↔ bool（0/1 当 bool）、
> 具体 struct/enum → 接口（stage-0）、vec/map/slice/chan/rc 只比类别、
> `&T` 无运行期标签、slice ← array。

---

## v5.14–v5.45 复核补记（2026-12-14，纯文档）

> 下面 §7.71–§7.77 是 v5.14–v5.45 这 32 个版本**新发现 / 新收口**的条目。
> 对任务书点名的四条旧账，逐条复核结果如下：

| 旧条目 | 复核结果 |
|---|---|
| §7.64 vreg 位移触发 f64 潜伏缺陷 | **未修**（v5.18 判不可执行；v5.45 源码仍把它当契约）→ 正文已加注，保持 🟡 |
| §7.67 子线程栈默认只有 wine 是 1 MB | ✅ 已修（v4.323 定档，本轮无回归） |
| §7.69 空体函数假 IAT 槽 | ✅ 已修（v5.13 收口，v5.18 清单再次实测确认） |
| §7.70 `_ty_of_expr` 五类漏项 | ✅ 已修（v5.9，本轮无回归） |

### 7.71 ✅ 已修（v5.46 落地 / v5.58 复核）：`elf_diff` 的裸字节比较没有时间戳归一化

**一句话**：v5.29 的 B009 时间戳归一化只接进了 `diff_sweep` / `qlmc_test` 的
**stdout 判据**；`elf_diff` 走的是**裸字节比较**，没有归一化。任何输出带
ISO 时间戳的 ELF 夹具都会随机红。

证据：

- v5.35 的 3 条 `elf_diff` 红里，`log_streams` 是"两侧毫秒差 1"，修前/修后同样红；
- v5.42 **拒绝**把 `t62_pool_log` 注册进 `CASES`：四格 OK，但带 wall clock。
  原话是"为了让数字好看而注册，就会埋一个随机红的地雷"。

**现状（v5.45）**：未合入主线。分支 `eld` 的 `32e5b60`
（`test(elf_diff): stdout 判据接上 B009 时间戳归一化 —— 第三个消费点`，
`tests/elf_diff.py` +59/−4）已实现，但不在 HEAD。

**修法**：把 `tests/qlm_stdout_norm.py` 接到 `elf_diff` 的 stdout 判据，
**只抹 ISO 时间戳、不抹普通数字**（照 B009 的口径）；合入后重跑 `elf_diff`，
再决定 `t62_pool_log` 是否注册。这是"同一约定在多个消费点没贯彻"的又一例。

**v5.58 复核（task-34 C）**：`32e5b60` 已是主线祖先（v5.46），`judge_run`
用 `qlm_stdout_norm.compare_stdout` 判 `same` / `ts_same` / `diff`；
`t62_pool_log` 也已按 B160 登记进 `CASES`（`fc14281`）。实测：

* `python3 tests/elf_diff.py t62_pool_log` 连跑十次全部 PASS（`same` /
  `ts_same` 混合，无一失败）——"随机红"不再出现；
* 全量 `tests/elf_diff.py` 全部通过（SKIP 只有两侧都编不出 ELF 的 `@ffi`
  夹具；计数见 `docs/06-status.md`，逐项明细见 `docs/reports/PITFIX-REPORT.md` §C）。

本条按棘轮转 ✅：修法（复用同一张归一化表、不新写）与判据（`print(1)` vs
`print(2)` 仍判红）都在 `tests/elf_diff.py --self-test` 里钉死。

### 7.72 ✅ 已修（v5.43）：stage-0 分支路径从不置 `uses_str_cmp`

**现象**：`if "aa" < "bb"` / `fn f(a: str, b: str) -> str { if a < b { … } }`
在 stage-0 编到 `enc.resolve()` 抛 `KeyError: '__str_cmp'`；
`print("aa" < "bb")` 却正常。

**根因**（v5.43 实测，推翻了"泛型实例化时序"的猜测）：`branch()` 的条件路径
发射 `__str_cmp` 时**从未置 `uses_str_cmp`**，只有 `lower_binop` 表达式路径置。
所以不是时序问题，是**双路径只有一边置标志**。`==` 不受影响（`__str_eq`
是无条件发射的）。

**修法**（A+B 都做）：

- **A（源头）**：`branch()` 置 `uses_str_cmp = True`，与表达式路径对齐；
  同时修正 `fn_needs` 增量元数据（修复前 `g__str` 的 `needs` 漏记，`.qla`
  复用侧也错）。
- **B（结构性兜底）**：`Lower.run()` 在 `lower_runtime` 决策前扫 IR，按
  `__X ↔ uses_X` 约定置位。实测 B 单独也能防崩，但 `fn_needs` 仍空 ⇒
  **A 也必须有**。

**夹具**：`tests/t205_strcmp_branch_only.qma` —— 唯一 str 比较在泛型模板体内、
全在 `if` 条件路径、`<` `<=` `>` `>=` 全覆盖；文件头明令禁止非泛型/表达式
路径的 str 比较（否则 flag 提前置位、用例失效）。旧 stage-0 在该文件上 PE 与
ELF 都稳定崩；修复后与 qlmc 逐字节相同（`-1/0/1/true/false`）。
**qlmc 侧不需要改**，属纯 stage-0 单侧缺陷。

### 7.73 ✅ 已收口（v5.45 登记 / v5.59 逐条复核）：A64 块 1 的三条残余风险

| # | 风险 | 现状（v5.59） |
|---|---|---|
| 7.73.1 | **`x28` 槽访存路径零覆盖** | ✅ **块 2-a 已收**：`tests/a64_frame_slot_test.py` 就是按本条写的判据 —— 用"体内有调用"的哑函数造出 6/8 个**运行期值**逼出溢出（常量折叠会把朴素写法折成立即数，只证明写不证明读），objdump 逐个断言 `str/ldr [x28,#off]` 的偏移是 `F-8*(i+1)`，另有偏移扰动负控、qemu 与独立解码器三通道。v5.59 实测 12 项全通过（0 失败、0 跳过）。 |
| 7.73.2 | **A64 产物约 5.1 KB 死字节** | ✅ **v5.59 已修**：x86-64 运行库发射段（`_gen_memcpy` … `_gen_f64_fmt`、`_gen_now_elf`/`_gen_fparse_elf`、`_gen_memmove`/`_gen_strcmp`）在 `_cur_arch() == ARCH_A64` 时**整段跳过**，不再"发射 x86 字节但只跳过 `rt_pos` 写入"。`fn main(){print("hi")}` 的 `--target arm64` 产物 **5578 B → 2581 B**（反汇编确认代码段 0x78..0x1c0 全是 A64 指令，末尾 `nop` 对齐；x86 死指令流消失）。`rt_pos=-1` 依赖由 `_a64_rt_supported` + `_a64_check_rt_refs` 兜底（没接线的 RT 编译期点名）。**残留**：rdata 里仍有 ~2 KB 的 IAT/诊断字符串（x86 PE 名称表），但那是**x86 ELF 产物同样携带**的共用成本（x86 ELF 的 `print("hi")` 5899 B 里同样有 `GetStdHandle` 等 45 条字符串），不属本条。 |
| 7.73.3 | **注释版本标签** | ✅ **v5.59 已修**：`qlmc.qma` 三处 `v5.42（A64-1 块 1）` 改成 `v5.45（A64 块 1）` —— 块 1 实际落地版本是 v5.45（`docs/versions/v5.45/CHANGELOG.md` 首行），v5.42 是同期的视图生命周期检查。 |

> **原先登记的 `FTOI` 语义差异已在块 7 收口**：x86 `cvttsd2si` 对 `NaN` /
> `+1e30` 给 `INT64_MIN`，A64 `fcvtzs` 是**饱和**的 —— 块 7 没有走"登记 SKIP"，
> 而是用位模式阈值 + `fcmp/csel` 前置一段判定再发 `fcvtzs`
> （`_emit_ir_a64_ftoi` 的注释），`tests/a64_f64.qma` 的 to_int 段
> （NaN/±Inf/越界/±0）在 qemu 上与 x86-64 逐字节相同。

**v5.59 复核证据（task-51）**：

- 产物：修前 5578 B / 修后 **2581 B**；`qemu-aarch64` 两侧都输出 `hi`、rc=0；
  `tests/a64_hello_test.py` **12 项全通过**（含 `e_entry`/`p_align`/`bl`
  目标/`a64_emu` 三 bias/strace 的每一层）。
- A64 全量门禁：`tools/dev/run_a64_gates.sh` **8 PASS / 0 FAIL / 0 SKIP**
  （a64_mem 41、a64_arch 22、a64_prologue 5、gfx 25+1 SKIP、ucore_parity 10、
  a64_str2int 48、toml_serial 64、a64_f64 44）；另有
  frame_slot 12、iface 7、fib 28、atomic 29、xchg 32+1 SKIP、elf_container 7 全 PASS。
- x86 侧不受影响：同一批夹具用旧/新编译器各编一次，**双方都编过的 305 个
  ELF 产物逐字节相同**（逐项明细见 `docs/reports/DEFECTS2-REPORT.md` §6.5）。

### 7.74 🟡 qlmc 能力缺口（v5.45 汇总；v5.59 收口 3 行，v5.66 收口 3 行 + 补 2 行真缺口，其余 13 行仍开）

**这些不是"夹具没注册"，是 qlmc 前端/后端不支持、stage-0 支持的能力分叉**
（v5.31 / v5.37 / v5.42 逐条实测）。优先级与路线见 §1/§6，这里只做单一清单。

| 缺口 | qlmc | stage-0 | 代表的夹具 |
|---|---|---|---|
| struct **聚合字段**（嵌套 struct / enum） | ❌（"本版 struct 字段不支持聚合类型"） | ✅ | t9 / t11 / `examples/game_loop.qma` |
| `[]T` 字段 | ❌（落聚合闸门） | ✅ | — |
| `[N]T` 字段 | ❌ | ⚠️ **假支持**（布局只算 1 字，被前端挡住、不可观测） | — |
| `chan[T]` 字段 | ❌（`_type()` 没有 `chan` 分支） | 未实测 | — |
| `interface` 动态分发 | ❌（parse 期拒） | ✅ | t101 / t116 |
| 闭包 / `closure` 类型 | ❌（"未知类型 closure"） | ✅ | t126 / t157 |
| `float` 别名（= f64） | ✅ **v5.59 已修**（`_type()` 的标量分支认 `float` → `TY_F64`；只认 `float`，不认 `f32`） | ✅ | `tests/pit2_float_alias.qma` / t23 / t148 |
| `i64` 类型（= `int`） | ✅ **v5.66 已修**（`_type()` 认 `i64` → `TY_INT`；stage-0 的 CTYPE 里就是 int64_t） | ✅ | `tests/pit3_type_alias.qma` |
| `byte` 类型（参考实现 = int64，**不是 u8**） | ✅ **v5.66 已修**（`_type()` 认 `byte` → `TY_INT`；实测 stage-0 300/256 无截断） | ✅ | `tests/pit3_type_alias.qma` |
| 返回位 `-> void` | ✅ **v5.66 已修**（`_ret_type()` 只为返回位放开 `void` → `TY_VOID`；`let x: void` 仍拒绝） | ✅ | `tests/pit3_type_alias.qma` |
| `u64` 类型 | ❌（v5.66 起"暂不支持 64 位无符号类型 u64"诊断；需要无符号 64 位比较 / div / mod / 右移，**别名成 int 会静默错值**） | ✅（真 uint64_t） | — |
| `f32` 类型 | ❌（"暂不支持 32 位浮点类型 f32"；别名成 f64 会静默改精度） | ✅（真 float） | — |
| `?` 传播算子 | ❌（"非法字符 '?'"） | ✅ | t17 / t20 |
| `option[T]` | ❌ | ✅ | t19 |
| `len([N]T)` | ✅ **v5.59 已修**（`len` lowering 补 `aty >= TY_ARRAY` → 编译期常量 `_ty_arr_len`；只收纯 place 实参） | ✅ | `tests/pit2_len_array.qma` / t16 / t36 |
| 多载荷 enum | ❌（"期望标点 #2"） | ✅ | t12 / t13 |
| `arena { }` 块 | ❌ | ✅ | t22 |
| `map` 字段访问 | ✅ **v5.45 后已修**（旧表过期；`s.m.get/set/has` 与 stage-0 逐字节相同，`.len()` 是 qlmc 独有扩展） | ✅ | t86 / `docs/reports/DEFECTS2-REPORT.md` §5.3 |
| `@derive` / `macro` / `const fn` / 泛型 struct | ❌ | ✅ | t115 / t124 / t98 / t99 |

**两处口径修正（v5.31 实测，旧文档写过 ✅）**：

- `[]T` 字段：qlmc **❌**（落聚合闸门），不是"视图 2 槽"；
- `chan[T]` 字段：qlmc **❌**，`_type()` 根本没有 `chan` 分支（比聚合闸门更早报
  "期望类型"）；stage-0 侧本区间未单独实测，**不替它标 ✅**。

**v5.59 逐条复核（task-51）**：表里 14 行逐行起了最小探针（两编译器各编一次，
比 rc + stdout；探针原文与逐条输出见 `docs/reports/DEFECTS2-REPORT.md` §5.3），结论是
**3 行已收、11 行仍开**：

| 行 | 修前实测 | 结论 / 判据 |
|---|---|---|
| `float` 别名 | qlmc `未知类型 float`（rc=2）/ stage-0 打 `1.5` | ✅ **已修**：`tests/pit2_float_alias.qma` 进 `CASES`（局部/形参/返回值/struct 字段/`vec[float]`/与 `f64` 混写六处，stdout 逐字节相同） |
| `len([N]T)` | qlmc `len() 只支持 str 与 vec`（rc=2）/ stage-0 打 7 | ✅ **已修**：`tests/pit2_len_array.qma` 进 `CASES`（局部/形参/条件判据/算术四处，stdout 逐字节相同）；`len(g())` 这类"带调用的数组表达式"仍拒绝（stage-0 同口径，不许把调用副作用折掉） |
| `map` 字段访问 | qlmc rc=0，`42 / true / 7` 与 stage-0 相同 | ✅ **过时条目**（v5.45 之后某版已落），本轮只更正文档 |
| 其余 11 行 | 仍 rc=2，诊断与上表逐字相同（聚合字段 / `[]T` / `[N]T` / `chan[T]` 字段、接口动态分发、闭包、`?`、`option[T]`、多载荷 enum、`arena`、`@derive`+`macro`+`const fn`+泛型 struct） | ❌ **保持开放**，需按行拆成单项任务；其中 `[N]T` 字段在 stage-0 侧仍是"假支持"（前端挡住、不可观测），不单方面修 qlmc |

**v5.66 复核（task-38）**：类型关键字补了三条 —— `i64`（= `int` 的别名）、
`byte`（参考实现里是 **int64** 兜底、无截断，不是 u8）、返回位 `-> void`
（= 无返回标注，内部 `TY_VOID` 早已存在、只是没解析）。三条修前都报
`未知类型 …`（rc=2）而 stage-0 正常；现在由 `tests/pit3_type_alias.qma`
在 CASES 差分档里钉住（局部 / 形参 / 返回 / struct 字段 / vec 元素 / 闭包
返回位；stage-0 vs qlmc 的 stdout/rc 逐字节相同，qlmc 三端也相同）。
同轮把 `u64`/`f32` 这两条**真语义缺口**从"未知类型"改成明确诊断并补进上表
（不能靠别名收口）。探针矩阵、改法与三端证据见
[`reports/TYPE-ALIAS-REPORT.md`](reports/TYPE-ALIAS-REPORT.md)。

**已收口的两个能力缺口**（不在上表）：顶层 `test "名字" {}` 块与 `slice_of`
零拷贝内建都由 v5.29 落地。

**规模参考**：全仓 52 个 struct / 235 个字段里，qlmc 自己 0 处、std/ 0 处；
嵌套 struct 仅 3 处（都在 examples），数组/切片/enum/chan 字段 0 处。
所以"聚合字段"的优先级来自**语言完整性**，不是现有代码大面积受阻。

### 7.75 ✅ 已覆盖（v5.44 的 `_own_*` pass；v5.49 复核 + 补夹具）

v5.39 修 `return a`（数组变量 → `[]T`）时登记本条为"qlmc 接受、stage-0 拒绝"
的反向分叉。**v5.44 落地 `_own_*` pass 时这条已被同一条规则覆盖**，但当时只
回归了 `match` 臂（`own_nested_match`）与值语义数组形参（`own_slice_escape`），
没回归"局部数组直返"，也没补夹具，于是文档一直挂着旧结论。

| | v5.39 登记时 | v5.49 实测（v5.49 产物） |
|---|---|---|
| stage-0 | rc=1，`所有权检查失败：` + `fn: 返回的视图 …` | 同（不变）|
| qlmc | 接受（造视图 → `RET` 后悬垂）| **rc=2**，与 stage-0 **两行逐字相同** |

**覆盖点**：`_own_view_of` 把 `slice_of(x)` 解析成 `_own_place(x)`；局部定长
数组 → `OV_STACK`；`S_RETURN`（`qlmc.qma:13446`）报 `fn: 返回的视图 …`，
与 stage-0 同文。**所以代码不需要改** —— 与 §7.76 两条是同一条规则，区别只是
基址形态（局部数组直返 vs match 臂 / 值语义形参）。

**v5.49 补的夹具**：`tests/bad/return_sliceof_local_array.qma`，进
`NEGATIVE_BOTH_SIDES`（stage-0 rc=1 / qlmc rc=2 / 正文两行逐字相同）。

**判据**：`check_bad` 92 个负向用例 **exit 0**（27 条两侧同文，0 条单侧）；
`qlmc_test` **539/0**（基线 538 + 本夹具 1 行）；`bootstrap --strict`
`[2]` **110/110** + `[3]` + `[3.5]` PASS；帧 `_emit_ir` 244 / `_lower_builtin`
65 不变（无代码改动）。

**同族仍未覆盖**（qlmc 本就不支持那些类型特性，相关夹具被别的诊断拒绝，如实
保留）：`let s: []int = a`（qlmc 编不过，属诊断而非静默）、rc 线性 / 容器 /
spawn 逃逸 / 结构体字段污染。

**取舍仍在**：不要复用调用点的 `_lower_arr_view` —— 调用点安全、返回点悬垂，
两处语义相反（v5.39 已立的口径，本条沿用）。

### 7.76 ✅ 已修（v5.44）：3 条 `own_*` 反向分叉，`check_bad` 单侧清零

| 夹具 | stage-0 的规则 | 修前 qlmc |
|---|---|---|
| `own_alias_write` | 同一数组上两个**独立创建**的视图区间可能重叠且都在写 → 拒绝 | 接受 |
| `own_nested_match` | `match` 臂里 `return slice_of(局部定长数组)` → 悬垂 → 拒绝 | 接受 |
| `own_slice_escape` | 同上，基址是**值语义定长数组形参**（拷进本帧，RET 后失效） | 接受 |

v5.44 在 qlmc 侧实现 `_own_*` pass（约 599 行，与 stage-0 同在 lower 阶段：
`_lower_fn` 的 `if f.body < 0 {return}` 之后），覆盖视图
`(kind, base, lo, hi, group)`、语句摊平（含 match 臂）、最后使用近似、两条检查
（返回本帧视图 / 独立视图写别名）。消息 `error: 所有权检查失败：\n  fn: …`
去掉 CLI 前缀后与 stage-0 **两行逐字相同**（脚本对 3 条全量比对，不是只比首行）。

结果：`check_bad` **exit 1 → exit 0**，91 个负向夹具全部两侧编不过，
26 条两侧同文，`SINGLE_SIDE_KNOWN` 3→0；3 条进 `NEGATIVE_BOTH_SIDES`。
`qlmc_test` 488/0，`[2]` 110/110，`_lower_builtin` 65 / `_emit_ir` 244 不变。

### 7.77 ✅ v5.14–v5.45 其余 P0 收口索引

详细形状与验收数字见 `06-status.md` 的「v5.14–v5.45 状态更新」，这里只留指针：

| 版本 | 收口 | 证据 |
|---|---|---|
| v5.19 | qlmc 自身在 Linux 上跑（静态 ELF，不再依赖 Wine） | `versions/v5.19/CHANGELOG.md`；四个 ELF qlmc 同 sha |
| v5.27 | 返回类型检查两侧（类型系统第 3 条） | `versions/v5.27/CHANGELOG.md`；`check_bad` 88 |
| v5.35 | `t21_slice` 隐式数组→切片视图 | `versions/v5.35/CHANGELOG.md`；四格 `slices ok` |
| v5.39 | `return a`（数组→`[]T`）静默错值 | `versions/v5.39/CHANGELOG.md`；两侧同文拒绝 |
| v5.40 | `pub` 检查过严（v5.11 回归） | `versions/v5.40/CHANGELOG.md`；`parallel_j4_gate` 100/100 |
| v5.41 | `import std.gen` 编译器崩溃 | `versions/v5.41/CHANGELOG.md`；t105 / t204 |
| v5.43 | stage-0 `__str_cmp` | §7.72（本节） |
| v5.44 | `own_*` 3 条 + `check_bad` exit 0 | §7.76（本节） |

### 7.78 ✅ 已修（v5.61，task-96）：A64 内部系统调用号未分叉 —— `sleep_ms` 不睡、`wall_ms` 返回 0、文件 I/O 全失败

**症状（v5.61 之前；v5.59/v5.60 同病）**：`--target arm64` 的程序能编能跑，
但 `sleep_ms(n)` 立即返回、`wall_ms()` 返回 0、`file_exists/file_size/read_text/
write_text/fs_mkdir/fs_remove` 全失败，网络内建无消息 `exit(2)`。**不崩、无诊断、
静默错值**（执行级证据与逐项归因：`docs/reports/A64-EXEC-SWEEP.md` §4）。

**根因**：`--target arm64` 在 CLI 里只设 `arch=ARCH_A64`，target 轴仍是 ELF
（`tgt=1`）；于是所有 `_cur_target()==1` 的内建 ELF 分支对 A64 同样生效，它们统一
走 `_elf_syscall*`，而其中的编号是 **x86-64** 的；A64 发射器
（`_emit_ir_a64_syscall`）把同号原样写进 `x8` —— 同一编号在 AArch64 上是另一个
系统调用：`nanosleep(35)`→`unlinkat`、`clock_gettime(228)`→`mlock`、
`sched_yield(24)`→`dup3`、`socket(41)`→`pivot_root`、`openat(257)`=未知系统调用。

**修法（v5.61，`bootstrap/qlmc/qlmc.qma`）**：

- `_a64_sysno()` 给时间/睡眠/让出/文件 I/O 分叉：35→101、228→113、24→124、
  257→56、0→63、1→64、3→57、8→62；`access→faccessat(48)`、`mkdir→mkdirat(34)`、
  `unlink→unlinkat(35)` 由调用点补 `AT_FDCWD`（-100）。
- 其余（网络/epoll/eventfd/timerfd，属 A64-3）在 `_elf_syscall*` **编译期点名
  拒绝**（rc=2、无产物），不再"编过跑错"。用户内建 `syscall(n, …)` 不经过该闸，
  裸号语义不变（`docs/02-language.md` 内建表）。
- 判据：`tests/a64_syscall_time.qma`、`tests/a64_fs_io.qma`（进 CASES）；
  `tests/a64_syscall_gate_test.py`（闸的 7 条边界）；`tools/dev/run_a64_gates.sh`
  第 9 级 `a64_exec`（420 夹具两格执行对拍，红判据 = DIFF/TIMEOUT/EXEC_ERR 为 0）。
  修复报告：`docs/reports/A64-SYSCALL-FIX-REPORT.md`。
- **A64-3b（poll/epoll/eventfd/timerfd）已在 v5.62 打通**：`poll`→`ppoll`
  （timeout 由毫秒变 `struct timespec*`，3 参→5 参）、`epoll_wait`→
  `epoll_pwait`（4 参→6 参）、`struct epoll_event` 布局 12/4→16/8 都在
  编译期按 `_cur_arch()` 分叉；见 §7.85。
  **A64-3a（阻塞 socket 族 tcp/udp）在同一版打通**，见 §7.84。

### 7.79 ✅ 已修（v5.61）：`OP_ZERO` 不在分配器「跨调用」屏障清单 → CSE 跨聚合零初始化静默错值

**症状**：同一纯表达式在「无初始化聚合声明」前后各出现一次时，qlmc 在
ELF 与 PE 上都打出大整数（栈垃圾），rc=0、无诊断。最小复现
`tests/cse_zero_barrier.qma` 第 1 例（应打 `23`）：

```text
修前（master eb6915fa / 编译器 0cadf0b8）：
  ELF  140735352588912   PE  16908008
修后（官方冷编链，见 docs/reports/CSE-ZERO-BARRIER-REPORT.md）：
  ELF/PE/arm64 全部 23
```

**根因链**：

1. `let x: Agg`（无初始化）在 lowering 期发 `OP_ADDRV + OP_ZERO`
   （`qlmc.qma` 的 S_LET 分支）。
2. `OP_ZERO` 的 x86-64 发射器发 `call RT_ZERO`（`__zero`：实参走 **r8**，
   函数体里 `add r8,16` / `inc r8` 继续写 r8）——**它是一道调用**。
3. 但 `_alloc` 的 cp[]「跨调用」屏障清单只收
   `CALL/CALLRT/CALLIAT/CALLR/CALLV/MEMCPYN/MEMMOVEN/ZERON/COPY/RETAGG`，
   **漏了 OP_ZERO**（注释原文就写着"凡是内部真的发 call 的指令都要算进来"）。
4. 于是跨 OP_ZERO 的临时值 `crosses == 0`，被分到临时池 R8-R11；
   CSE（`_opt_cse`）又把零初始化声明前后**同一表达式**合并成同一个临时值，
   该值留在 r8 被 `__zero` 清掉 → `return` 读到垃圾。
5. A64 的 `OP_ZERO` 是 `bl RT_ZERO`（同样清 caller-saved 的 x9-x12），
   只是当前 A64 的 `__zero` 实现恰好不写这几个寄存器，所以**此前未暴露**；
   本次按同一口径一并纳入屏障（A64 产物只在含 OP_ZERO 的函数上变，
   见报告 §5）。

**修法**（只改屏障清单，不改 CSE、不改寄存器分配）：

| 位置 | 修改 |
|---|---|
| `_alloc` 的 cp[]（约 `:21388`） | 条件补 `ins.op == OP_ZERO` |
| `_licm_has_call`（约 `:19203`） | 清单补 `OP_ZERO`（与 cp[] 同口径） |
| `_load_hoist_one` 的 callish 扫描（约 `:19466`） | 同上 |

修好后**跨 ZERO 复用同一表达式重新变成安全优化**（临时值会被溢出到帧槽），
所以不需要像 PRINT/SYSCALL 那样把它加进 `_opt_cse` 的 CSE 屏障。`OP_PRINT` /
`OP_SYSCALL` **仍不在 cp[]**（task-91 已论证它们进 cp[] 会改 76/76 基准产物，
须独立性能门禁；当前由 CSE 屏障兜住，见 `docs/reports/CSE-CALL-BARRIER-REPORT.md` §7.1）。

**夹具与判据**：`tests/cse_zero_barrier.qma`（qlmc-only：stage-0 不接受
无初始化聚合声明）+ `tests/cse_zero_barrier_test.py`（ELF / PE+wine /
arm64+qemu 三端各跑两遍，期望 stdout 逐字节 `23 23 60 23 23 0`，且不许出现
绝对值 >1e9 的整数）。修前旧编译器该脚本 1 PASS / 2 FAIL（A64 恰好正确），
修后三端 3 PASS。

**爆炸半径**（报告 §5 有原始表）：76 项基准 ELF 产物 **0 变**；全量夹具
（`tests/*.qma` + `tests/selfhost/*.qma` + `examples/*.qma`）x86-64 ELF 产物
**0 变**（全仓无「无初始化聚合声明」，grep 0 命中）；A64 产物只在含 OP_ZERO
的函数上变。编译器自身源码 0 处该语法 —— 所以修复不改变编译器自举产物，
冷编不动点按原口径成立。
### 7.80 ✅ 已修（v5.61，task-103）：qlmc 没有块作用域 —— 遮蔽后静默错值 + 循环变量泄漏（M12 根修）

**症状（v5.61 之前；v5.6–v5.60 全中）**：规范（`docs/02-language.md`「作用域」）
写的是"作用域 = 语句所在的块（函数体 / if / while / for / match 分支体）"，
`for`/`foreach` 的循环变量属于**循环语句自己**。但 qlmc 的 lowering 里
`vmap`/`vval` 只压不弹（唯一例外是内联体），块内 `let` 会覆盖外层同名变量直到
函数结束 —— **不崩、无诊断、静默错值**：

| 探针 | stage-0（正确） | qlmc v5.60 |
|---|---|---|
| `let x=1; if true { let x=2 print(x) }; print(x)` | `2 1` | `2 2` |
| `let x=10; while n<2 { let x=20 print(x) }; print(x)` | `20 20 10` | `20 20 20` |
| `let k=100; for i in 0..2 { let k=i+1 ... }; print(k)` | `100 3` | `2 3` |
| `let x=1; if true { let x=2 } else { let x=3 }; print(x)` | `1` | `0`（读到未定义槽） |
| `let mut i=99; for i in 0..3 {}; print(i)` | `99` | `3` |
| `for i in 0..3 { for i in 0..2 {} print(i) }` | `0 1 2` | `2 2 2` |
| `if true { let x=7 }; print(x)` / `while ... { let y=5 ... }; print(y)` | 编译错误"未定义变量" | **编过并打印**（接受非法程序） |
| `let x=1; let x=x+1; print(x)`（初值顺序，独立缺陷） | `2` | `1` |

**根因**：
1. `_new_var` 只 `vmap.push(nid); vval.push(v)`；`_lower_block` 收尾只跑 defer，
   qlmc 没有块作用域栈。
2. `S_LET` 先 `_new_var` 再 `_lower_into(初值)`，`let x = x + 1` 的 RHS 解析到
   刚分配、尚未赋值的自己。
3. stage-0 的 `_ImmutCheck`（v5.6）为"两侧同口径"**照抄**了函数级绑定语义，
   把 `tests/bad/let_rebind_shadow.qma` 钉成"内层 let 覆盖外层 let mut → 块后
   赋值必须拒绝"—— 那其实是给旧 bug 背书。

**修法（v5.61，`bootstrap/qlmc/qlmc.qma` + `tools/stage0/qlm.py`）**：

- `_scope_pop(fc, base)`：把 `vmap`/`vval` 截回。
- `_lower_block`：进入记 `vbase`，**在 `_emit_defers` 之后**截回（defer 体在块
  退出点执行，必须仍能解析块内变量）。
- `_lower_for_range`：三条路径（运行期上界展开 / 字面量展开 / 普通循环）出口都
  截回；`S_FOREACH` 的 map/vec 两条路径同。循环变量与 -2/-3 内部变量不再泄漏。
- `S_LET`：`_new_var_pre`（只分配）+ `_var_bind`（初值降完才登记）→ `let x = x+1`
  看到前一个绑定；其余程序的初始值降级顺序不变。
- v4.119 通用内联：内联体顶层 `let` 会进调用方 `vmap` —— 内联前后也 `_scope_pop`，
  调用方后续语句看不到被内联函数的同名局部。
- stage-0 `_ImmutCheck`：`func_decls` → `decl_scopes`（块栈，`push_block`/
  `pop_block` 与 defer 队列同栈深）；`_parse_loop_block` 给循环变量压独立作用域。
- 夹具/门禁：`tests/scope_blocks.qma`（21 段 assert 钉死，进 `CASES`）；
  `tests/bad/scope_leak_{if,while,forvar}.qma`；`let_rebind_shadow.qma` 换成反例
  （外层 `let x` / 块内 `let mut x` / 块后 `x = 7` → 两侧拒绝且同文，行号 16）。

**判据（修复后编译器 s2==s3=`99f0fde1`，官方冷编链 stage-0→s1→s2→s3）**：
`tests/qlmc_test.py` **768 通过 / 0 失败**；`tests/elf_diff.py` **304 通过 /
0 失败 / 0 KNOWN-RED**；`check_bad` **110/110**（新增 3 条负向）；`check_cases
--strict --max-gap 108` **103 缺口无新增**；`check_docs` / `check_frame_slots` /
`backlog_gen --check` / `check_status_doc` PASS；冷编不动点 s2==s3。

**产物红线**：425 个夹具 ELF A/B = 同 321 / 变 22 / 两侧同拒 81 / 单侧 1（恰好是
本夹具：旧编译器在 `line 192: 不可变绑定 x` 处误拒）;A64 = 同 232 / 变 13 /
两侧同拒 179 / 单侧 1。变化的 22 个逐条归因到**通用内联判据变准**（旧判据把
"调用方已泄漏的块内名字"当成碰撞而误拒内联，块作用域收口后同一个调用点被接受），
22 个夹具 4 格差分（stage-0/qlmc × PE/ELF）**23/23 全一致、0 分叉**。76 项 bench
产物 **75/76 逐字节相同**；唯一变化 `b13_collatz` 是同一条内联判据（`let c =
clen(i)` 的初值顺序修正后不再误碰撞 `clen` 的局部 `c`），同 stdout/同 checksum，
min-of-13 交替 A/B 中位 **127.95 → 125.85 ms（快 1.6%）**。

**未覆盖边界**：`let x = <含 match / 闭包 / 聚合字面量的初值>` 的同名遮蔽没有逐
形状探针（这些形状在解析期走独立结构；`_new_var_pre` 的登记时机对它们同样成立，
但没有差分夹具钉）。M12 的其它项（函数级 `@serial` 等）与本条无关。修复报告：
`docs/reports/SCOPE-BLOCKS-REPORT.md`。
### 7.81 ✅ 已修（v5.61，task-101）：LICM 外提值跨 `print` 未溢出 —— x86-64 ELF/PE 静默错值

**症状（v5.60.1 及之前）**：循环体内有 `print`、且循环体里有一条**单次使用的
不变量算术**时，`_opt_licm` 把它外提到循环头之前（外提值整段占临时寄存器
R8-R11）。该值的活跃区间跨循环体内的 `OP_PRINT`，但 `_alloc` 的跨调用前缀计数
`cp[]` 没把 `OP_PRINT`/`OP_SYSCALL` 当屏障 → `crosses == 0` 不溢出到帧槽 →
print 运行库（`__print_i64` → `__i64_fmt`）改写 R8-R11 后，**第二轮起读到垃圾**。
`rc=0`、无诊断、无崩溃，是纯静默错值；A64 的运行库恰好不碰 x9-x12，掩过了这个
缺陷（所以它不是 A64 独有形状，而是 x86-64 双后端：ELF 与 PE 都中）。

最小复现（`tests/licm_print_clobber.qma` 的 `licm_min`）：

```quelmara
fn licm_min(n: int, k: int) -> int {
    let mut i = 0
    let mut s = 0
    while i < n {
        let t = k * 3 + 1     // 不变量 k*3 被外提
        print(t)              // 运行库改写 R8-R11
        s = s + t
        i = i + 1
    }
    return s
}
fn main() { print(licm_min(3, 7)) }   // 期望 22 22 22 66
```

| 编译器 / 后端 | stdout | rc |
|---|---|---|
| stage-0 native（参考实现） | `22 22 22 66` | 0 |
| qlmc 修前 ELF | **`22 1 1 24`** | 0 |
| qlmc 修前 PE | **`22 33 33 88`** | 0 |
| qlmc 修前 A64（qemu） | `22 22 22 66` | 0 |
| qlmc 修后 ELF / PE / A64 | `22 22 22 66` | 0 |

**IR 证据**（修前 `qlmc irdump`）：循环头之前第 6 条
`BINI dst=13(r8) a=2 b=5 imm=3`（即 `k*3`，落在 R8），循环体内第 14 条
`BINI dst=7(r15) a=13 b=3 imm=1`（`t = k*3+1`）每轮读 R8，第 15 条
`PRINT a=7` 调运行库；下一轮第 14 条读到的 R8 已被改写。修后同函数 IR 里
`k*3` 留在循环体内（第 12 条），不再外提。

**根因**：三处"调用族"清单都只收真发 `call` 的 opcode（CALL/CALLRT/CALLIAT/
CALLR/CALLV/ARG/STKARG/COPY/MEMCPYN/MEMMOVEN/ZERON/RETAGG），漏了
`OP_PRINT`（内部发 print 运行库 call）与 `OP_SYSCALL`（`syscall` 破坏 RCX/R11，
R11 在临时池里）：
1. `_alloc` 的 `cp[]` 跨调用前缀（根修：跨 print 的临时值必须溢出到帧槽）；
2. `_licm_has_call`（含 print 的循环不再外提不变量）；
3. `_load_hoist_one` 的 callish 扫描（装载外提同样不得跨 print）。
task-91 当时只在 CSE 侧收口了同一个"坑表 #20"族，把 `_alloc` cp[] 的
PRINT/SYSCALL 缺口留给后续（见 `docs/reports/CSE-CALL-BARRIER-REPORT.md` §7.1/§3.1）；本节
补上三处清单，属根修。

**修法**（`bootstrap/qlmc/qlmc.qma`）：三处条件行同步补
`ins.op == OP_PRINT || ins.op == OP_SYSCALL` / `x.op == ...`，每个入口加注释
说明"PRINT 发 `__print_i64` 调用、SYSCALL 破坏 R11，二者都算跨调用屏障"。
不做 per-bench 特判，失败方向安全（不匹配的指令流只多溢出，不错值）。

**判据与回归**：
- `tests/licm_print_clobber.qma`（新增，注册进 `tests/qlmc_test.py` 的 `CASES`，
  PE + ELF 双格自动覆盖）：最小复现 + 只被 print 使用 / print+累加 /
  int+str+bool 三种运行库 / if-else 两侧 print / 嵌套循环 / 0 次循环 /
  连续两个 print / 外提值参与比较 + 命名局部对照；每段 `assert` 钉绝对值，
  `qlmc_test` 另按**硬编码 156 字节 stdout** 在 PE/ELF 两格逐字节比对。
- 自举链 stage-0 → s1 → s2 → s3：**s2 == s3**（md5 `b8d4c47b83bcacaf3c4006cc7a39f7cf`）。
- 门禁：`qlmc_test` 770 通过 / 0 失败；`elf_diff` 304 通过 / 0 失败 /
  4 SKIP；`check_bad` 107 通过；其余文本/帧槽/台账门禁不退化；A64 执行级扫描
  `DIFF=0`。性能与产物爆炸半径见修复报告。
- 完整报告：`docs/reports/LICM-PRINT-CLOBBER-REPORT.md`。
- **未覆盖边界**：用户自己写的 `syscall` 循环若跨 syscall 存活临时值，修后
  一律走溢出（保守但正确）；本版 x86 发射器对 `OP_SYSCALL` 已有 push/pop
  保护 R8-R11，所以该条是"防御 + 与 A64 口径统一"，不是当前可复现的错值入口。

### 7.82 ✅ 已修（v5.61，task-105）：A64 `.bss` 非 8 对齐时 `static_word` + 原子操作 → `ldaxr` SIGBUS

**症状（qemu-aarch64 实测）**：只用 `static_word(i)` + `atomic_add` /
`atomic_cas` / `mem_xchg`、**完全不做堆分配**的合法程序，在 `--target arm64`
上第一条原子指令就崩：`qemu: uncaught target signal 7 (Bus error)`，
stdout 为空、rc=135；同一份源码 `--target elf`（x86-64）正常输出 13 行。

**根因**：A64 ELF 的 `.bss` 布局是 `[0]` 堆游标 / `[8]` 自旋锁 / `[16]` 基址 /
`[24]` 上限 / `[32..]` `static_word(i)`，而 `.bss` 起点 = `0x78 + 代码 + rdata`，
**天然没有任何对齐保证**。修复前只在程序用到 `RT_ALLOC` 时才把起点补到 8 字节
（那是给 `__alloc` 的锁/游标补的）；`static_word(i)` = `&bss[32] + i*8`，
而 `atomic_add`/`atomic_cas`/`mem_xchg` 的实现是 `ldaxr`/`stlxr`，
**AArch64 要求自然对齐** → 非对齐 `ldaxr` 就是 SIGBUS。x86-64 容忍非对齐原子，
所以同一份源码在 x86 上一直是对的 —— 这是它能静默活到今天的原因。

**探针**（`tests/a64_bss_align.qma`）：`static_word(120)/(121)` + 三种原子原语 +
1000 次原子加，零堆分配。修复前 A64 产物 `p_filesz=3149`（mod 8 = 5）→
`.bss@0x400c4d`、`static_word(120)=0x40102d`（mod 8 = 5）→ SIGBUS；
修复后补 3 字节 pad：`.bss@0x400c50`、槽 `0x401030`（mod 8 = 0），
输出与 x86 逐字节相同。

**修法**：`bootstrap/qlmc/qlmc.qma` 的 ELF 布局分支，A64 判据从
"`RT_ALLOC` 被引用"换成 `_a64_bss_needs_align8()` —— `RT_ALLOC` **或**
`RT_AADD` / `RT_ACAS` / `RT_MEMXCHG` 任一被**用户函数**引用
（`_a64_rt_used` 同口径；A64 产物里的 x86 死字节不算）。x86 与 PE 分支一字未动；
纯 print/算术/字符串程序不补 pad（A64 产物逐字节不变）。

**验证**（详见 `docs/reports/A64-BSS-ALIGN-REPORT.md`）：

| 项 | 结果 |
|---|---|
| 探针 qemu A/B | 修前 SIGBUS（rc=135、stdout 空）→ 修后 rc=0、13 行与 x86 逐字节相同 |
| 新夹具门禁 | `tests/a64_bss_align_test.py` **36 通过 / 0 失败**（含"伪造旧布局必须判红"的自检 4/4） |
| A64 执行级扫描（`a64_exec_sweep`） | **428** 夹具：修后 **DIFF=0**；修前唯一 DIFF 就是本探针（`rc 0 vs -7`），其余 427 条状态逐条相同 |
| 产物爆炸半径 | A64：**只有本探针变**（`p_memsz 4245→4248`，另有 3 个 `ADD` 立即数随 `.bss` +3 平移；文件长度不变）；x86-64 ELF：**0/428 变**；PE 分支未动 |
| 自举不动点 | ELF `q1=q2=q3=6589fadb…`；PE `q1=q2=q3=e844c5d3…` |
| 回归 | `a64_atomic` 29/0、`a64_xchg` 32/0/1SKIP、`a64_arch` 12/0、`a64_elf_container` 7/0；`check_cases --strict --max-gap 108` **105≤108**、`check_static_words` / `check_docs` PASS |

**未覆盖边界**：

1. 判据只看"用户函数有没有原子/分配例程引用"。将来若新增**不经过 RT 表**的
   8 字节 bss 操作，或把 `static_word` 直接喂给内联机器码，要同步扩判据；
   静态字槽本身的 8 对齐已由 `.bss` 起点保证（`STATICW_BSS_OFF=32`、`i*8`）。
2. 纯 `static_word` + `mem_load64`/`mem_store64`（**无原子**）的程序，
   `.bss` 仍可能非 8 对齐；AArch64 对 Normal memory 的非对齐 LDR/STR 合法
   （`t190_qlmc_intcall` 实测 qemu 正常），所以没有按"一律对齐"改 ——
   保持 A64 产物零变化的纪律。
3. **真机未测**：本轮只有 qemu-aarch64（与 AArch64 架构对齐规则同一套），
   不能替代硬件实测。
4. PE / A64 的 `.bss` 起点口径未变（PE 用 `SECT_ALIGN=0x1000`，天然对齐）。
### 7.83 ✅ 已修（v5.61，task-109）：`eprint(非 str)` 三端全崩 —— int / bool / f64 被当 str 指针传 `__eprint_str`

**症状（v5.60.1 及之前）**：`eprint(x)` 的降级只把实参 vreg 原样塞进唯一实参
位置就发 `RT_EPRINT`（= `__eprint_str`，语义是"实参是一个 `str` 指针"），
既不按类型渲染、也不做类型检查。于是按文档写 `eprint(count)` / `eprint(true)` /
`eprint(f)` 的程序**三端全部崩溃**：

| 程序 | stage-0（参考） | qlmc 修前 ELF | qlmc 修前 PE | qlmc 修前 A64（qemu） |
|---|---|---|---|---|
| `fn main() { eprint(1) }` | stderr `1`, rc=0 | **SIGSEGV（rc=139）** | **page fault（rc=5）** | **SIGSEGV（rc=139）** |
| `eprint(true)` / `eprint(1.5)` | `true` / `1.5` | 同上 | 同上 | 同上 |

- 崩溃点固定：`__eprint_str` 序言 `mov 0x28(%rsp),%r8; mov -0x8(%r8),%r8`
  —— 拿整数 1 当指针去读 `[p-8]` 的长度前缀（PE `f1.pe+0x15c7`；wine 崩溃转储
  RIP 逐字节对上）。
- `eprint(str)` 恰好是唯一正确形状，而仓库既有夹具（`tests/a64_eprint.qma`、
  `pit_u02_*`）**只用 str**，所以这条一直没被任何门禁看见。
- 文档口径：`docs/02-language.md:924`「`eprint(x)` 输出到 stderr」；stage-0 源码
  `qlm_native.py:3424` 注释「eprint(x)：与 print 同样的格式化，但写 stderr」
  —— 即 eprint 本应与 print 同渲染（int / f64 / bool / str）。

**IR 证据（修前 `qlmc irdump f1.qma main --target elf`）**：

```text
  0  CONST  dst=1(r8)  imm=1          // 整数 1
  1  ARG    a=1                       // 直接当 str 指针传
  2  CALLRT imm=11                    // RT_EPRINT = __eprint_str
```

**根因**：`_bi_lower_eprint`（`bootstrap/qlmc/qlmc.qma`）缺"按运行期类型渲染"
这一步；`print` 有（`S_PRINT` 的 f64 分支 + `OP_PRINT` 的 `imm=TY_*` 分派），
eprint 没有对应的分派入口（只有 `__eprint_str` 一个运行库）。

**修法**：`_bi_lower_eprint` 先过 `_bi_interp_str`（与通用 `.to_str()` /
插值字符串同源：str 恒等 / int→`RT_I64FMT` / f64→`RT_F64FMT` /
bool→`true|false`）再 `RT_EPRINT`；**str 实参的 IR 与修前逐字节相同**
（interp 对 TY_STR 直接返回同一 vreg），所以既有产物零变化。聚合等无法渲染的
类型改走编译期诊断 `qlmc: eprint 只支持 int / bool / str / f64`（rc=2），
不再静默编出必崩产物。

**判据**：新夹具 `tests/eprint_types.qma`（7 组：int 字面量/负数/变量/表达式、
bool 字面量与比较结果、f64 小数与整数值、str、循环内 eprint+print 交错、两通道
同值、if/else 两侧）；登记 `tests/qlmc_test.py` 的 CASES（PE 差分，stdout+rc+
stderr 三判据）+ 一条**独立于 stage-0 oracle** 的硬编码块（PE+ELF 双格，stdout
60 B / stderr 79 B 逐字节钉死）+ 一条聚合实参编译期拒绝断言。三端实测：ELF / PE
（wine）/ arm64（qemu）的 stdout/rc/stderr 全部与 stage-0 同端逐字节相同；
修前编译器三端全红。产物 A/B：409 个 x86 夹具 × {PE, ELF} **只有新夹具本身
不同**（346/337 逐字节相同、62/71 两侧同拒），76 项基准产物 0 变化。

- 完整报告：`EPRINT-TYPES-REPORT.md`。
- **未覆盖边界**：聚合实参在 stage-0 侧会打印句柄整数（无意义、且两个编译器的
  句柄值不同，无法差分），qlmc 改为一律编译期拒绝 —— 这是**有意的口径差**，
  不进 `check_bad` 的"两侧同拒"清单；`eprint` 的多实参/零实参仍由内建实参个数
  闸门（`check_builtin_arity`）拒绝，本版未改。

### 7.84 ✅ 已修（v5.62，task-116）：A64 网络 A64-3a 阻塞 socket 族 + `_a64_str_off` 未对齐 8 字节 store 把地址当值写回

**症状**：`--target arm64` 上 `tcp_*`/`udp_*` 内建仍在 `_a64_syscall_gate`
编译期点名拒绝（A64-3 能力缺口）。打通时又踩出一条**静默错值**：A64 产物里
`sockaddr_in.sin_addr`（+4，非 8 对齐）被写成**栈地址本身**，`bind` 收到
`inet_addr("4.0.0.128")` → `EADDRNOTAVAIL`，rc=2 但无诊断。

**根因（两条独立）**：

1. `_a64_str_off` 的兜底路径（偏移非 8 对齐 / >32760）用 x16 暂存"基址+偏移"：
   `add x16, x17, #4; str x16, [x16]`。而 `_emit_ir_a64_stored` 的值寄存器
   恰好也是 x16（先 `_a64_to_reg(SCR2, 值)`、再 `_a64_to_reg(SCR, 基址)`）
   → 地址把值踩掉，随后 `str x16,[x16]` 把地址写回内存。8 字节已对齐的
   STORED 走 imm 形态，所以只有 +4 这类布局命中。
2. `_a64_sysno` 没有 socket 族映射（x86-64 号原样写进 `x8`，AArch64 上是
   另一个系统调用），所以此前只能整族拒绝。

**修法**（`bootstrap/qlmc/qlmc.qma`，x86-64/PE 发射器一行未动）：

- `_a64_str_off`：值在 x16 时把地址**就地算进基址寄存器 rn**（x17），值不动；
  值与基址同在 x16 的不可能组合显式 `_a64_fail`（不静默错值）。
- `_a64_sysno` 补 9 个映射（参数布局与 x86-64 相同，OP_SYSARG 槽序由 A64
  发射器装进 x0..x5）：socket 41→198、bind 49→200、listen 50→201、
  accept 43→202、connect 42→203、getpeername 52→205、sendto 44→206、
  recvfrom 45→207、setsockopt 54→208。
- A64-3b（poll/epoll/eventfd/timerfd）在 v5.62 同版打通（见 §7.85）：
  `tcp_recv_to` / `udp_recvfrom_to` 走 `setsockopt(SO_RCVTIMEO)`，随
  setsockopt 映射可用；`tcp_send_n_to` 的 poll→ppoll 由 `_a64_poll_ppoll`
  分叉（负控 `tests/a64_net_gate.qma` 已改为**正控**：loopback 必须真收回数据）。

**判据**：

- `tests/a64_net_tcp.qma`（listen→connect→accept→双向 send/recv→send_n→
  peer_raw→recv_to 超时→close）与 `tests/a64_net_udp.qma`（两个 UDP socket
  的 bind/sendto/recvfrom + recvfrom_to 超时）：`--target elf` /
  `--target arm64`（qemu-aarch64）/ `--target win`（wine）三端 stdout 逐字节
  相同、rc 相同（`tests/a64_net_test.py`：21 通过 / 0 失败 / 0 跳过）。
- 正控 `tests/a64_net_gate.qma`（v5.62 A64-3b 前是负控）：`tcp_send_n_to`
  （poll→ppoll）必须把数据真正发到 loopback 对端，双端 stdout/rc 逐字节同。
- `tools/dev/run_a64_gates.sh` 清单 10→11 级（`a64_net`，缺 qemu 记 SKIP）。
- A64 执行级全量扫描（432 夹具）：DIFF/TIMEOUT/EXEC_ERR = 0；相对修前
  A64_REJECT 102→92、SAME 244→253（移动的 12 项逐条归因：9 项网络夹具
  转 SAME 或双侧等待，见报告；3 项是本机负载下的编译超时假象，双编译器
  单跑均 SAME）。
- x86-64 产物 A/B：508 个夹具 × {ELF, PE} 与修前编译器逐字节相同（A64
  分支专用代码，见报告计数）。

- 完整报告：`docs/reports/A64-NET-REPORT.md`。

- 完整报告：`A64-NET-REPORT.md`。

### 7.85 ✅ 已修（v5.62，task-123）：A64-3b —— epoll / eventfd / timerfd / poll 三端打通（`epoll_event` 12/4→16/8 + `epoll_pwait` 6 参 + `ppoll` 5 参）

**症状**：`--target arm64` 上 `epoll_*` / `eventfd_*` / `timerfd_*` 内建与
`tcp_send_n_to`（内部 `poll`）全部在 `_a64_syscall_gate` 编译期点名拒绝（A64-3b
能力缺口）。AArch64 没有 `poll(2)` 与 `epoll_wait(2)`，同一编号在 AArch64 上是
**另一个系统调用**，所以不能只换号；`struct epoll_event` 的布局也不同。

**根因（两处 ABI 形状 + 一处结构）**：

1. `ppoll(73)`：timeout 由「毫秒 int」变成 `struct timespec*`，3 参 → 5 参
   （末尾 sigmask=NULL / sigsetsize=8）。
2. `epoll_pwait(22)`：x86-64 `epoll_wait` 只有 4 参；AArch64 侧没有独立
   `epoll_wait`，必须按 6 参发（补 sigmask/sigsetsize）。
3. `struct epoll_event`：x86-64 是 **packed 12B**（events u32 @+0、data u64 @+4）；
   AArch64 是 **16B**（data @+8）。只测一条事件时两种步长「碰巧都对」，
   第 2 条事件起才会错位（症状：第二条连接永远收不到）。

**修法**（`bootstrap/qlmc/qlmc.qma`，全部按编译期 `_cur_arch()` 分叉，
x86-64/PE 发射路径一行未改）：

- `_a64_sysno()` 补 7 个映射：poll 7→ppoll 73、epoll_create1 291→20、
  epoll_ctl 233→21、epoll_wait 232→epoll_pwait 22、eventfd2 290→19、
  timerfd_create 283→85、timerfd_settime 286→86。
- 新增 `_epoll_ev_bytes()`（12/16）与 `_epoll_ev_data_off()`（4/8），替换
  `EPOLL_EV_BYTES`/`EPOLL_EV_DATA_OFF` 的 4 个硬编码使用点。
- `_bi_epoll_wait_elf`：A64 走 `_elf_syscall6(…, sigmask=0, sigsetsize=8)`。
- 新增 `_a64_poll_ppoll`：`tmo<0` → `timespec* = NULL`（不限时）；否则
  `{tmo/1000, (tmo%1000)*1e6}`，调 `ppoll` 5 参。`_bi_tcp_send_n_to_elf`
  只在该处按 arch 分叉，x86-64 仍走 `poll`。

**判据**：

- `tests/a64_epoll_test.py`（新增，内嵌夹具源码；`run_a64_gates.sh` 第 12 级
  `a64_epoll`）：同一 qlmc 编 `--target elf`（本机）与 `--target arm64`
  （qemu-aarch64），stdout/stderr/rc 逐字节相同；核心断言 = **两条事件同轮返回**
  且 data 111/222 各一次（专钉 12/4→16/8 步长坑）；win 目标负控 = rc=2 +
  点名 epoll/eventfd/timerfd 的 Linux 诊断 + 无产物。**10 通过 / 0 失败 / 0 跳过**。
- `tests/a64_net_gate.qma`：v5.62 前是「A64 必须拒绝 poll」的负控，本任务改成
  **正控** —— `tcp_send_n_to` 必须在 loopback 上真发满并让对端收回
  （只「能编」发现不了 `ppoll` 的 EFAULT → 静默返回 0）。
  `tests/a64_net_test.py`：21 通过 / 0 失败 / 0 跳过。
- `tests/a64_syscall_gate_test.py`：poll/epoll 探针从「A64 必须拒绝」改为
  「A64 必须能编」；9 通过 / 0 失败。
- `tools/dev/run_a64_gates.sh` 清单 11→12 级（`a64_epoll`）：12 PASS / 0 FAIL / 0 SKIP。
- A64 执行级全量扫描（431 夹具）：DIFF/TIMEOUT/EXEC_ERR = 0；对比 A64-3a 的
  `SAME 253 / A64_REJECT 92` → **SAME 259 / A64_REJECT 86**（6 项 epoll/poll 形状
  转 SAME，逐条见报告）。
- 产物红线：433 夹具 × {ELF, PE, A64}，旧编译器（a64net `789a5e15`）vs 本分支
  （`0fa577d1`）：ELF 352 same / **0 changed**；PE 368 same / **0 changed**；
  A64 260 same / **0 changed** / 6 NEW_COMPILES（全部为 epoll/poll 形状）。
- 冷编不动点：stage-0 → s1 `54c9747f` → s2 `0fa577d1` → s3 `0fa577d1`，**s2==s3**；
  `check_bad` 110/110、`check_cases --strict --max-gap 108` RATCHET PASS（108）、
  `check_docs` / `backlog_gen --check` / `gen_status_doc --check --run --tier fast`
  全 PASS。

**边界**：EPOLLET/ONESHOT/EXCLUSIVE、eventfd `EFD_SEMAPHORE`、timerfd
`TFD_TIMER_ABSTIME`、`epoll_pwait` 的真 sigmask、多线程 eventfd 唤醒未逐项构造；
`std/net/reactor_linux.qma` 的端到端覆盖来自 `s110_epoll_echo` 的 SAME；
stage-0 的 A64 仿真后端未同步本批映射（判据只走 qlmc 三端）。

- 完整报告：`docs/reports/A64-EPOLL-REPORT.md`。

### 7.86 ✅ 已收口（v5.63.1，task-11）：`thread_start` 实测矩阵 —— 唯一真缺陷是 **PE/wine 退出期线程 teardown 竞态**（夹具已稳定化）

**背景**：历史台账把 "thread_arg SIGSEGV" 记成 `thread_start` 的实参缺陷。
本轮按场景矩阵逐格实跑（编译器：`build/qlmc.exe` md5 `af8de84c`；stage-0
即 `tools/stage0/qlm_cli.py`），结论是**实参传递从来没错**，被误记的
SIGSEGV 来自另一个缺陷（下方 §"唯一真缺陷"）。

| 通道 | 夹具 | 次数 | 结果 |
|---|---|---|---|
| qlmc PE（wine） | `tests/s_thread_arg.qma` | 100 | 全 rc=0，输出 `a1..a4=111/222/333/444` + `thread-arg-ok` 逐字节一致 |
| qlmc ELF（本机 execve） | 同上 | 100 | 全 rc=0，输出逐字节同 PE |
| stage-0 PE（wine） | 同上 | 50 | 全 rc=0，输出一致 |
| stage-0 native | 同上 | 50 | 全 rc=0，输出一致 |
| qlmc `--target arm64` | 同上 | 1 | rc=2 **编译期拒绝**（点名运行库例程 RT_32；A64 线程尚未落地，属预期） |
| stage-0 `--target arm64` | 同上 | 1 | rc=1 编译期拒绝（`thread_start 目前仅支持 x86_64 后端`，预期） |
| qlmc PE `-j1` vs `-j4`（各 20 次构建） | 同上 | 40 | 两种并发度产物 md5 完全相同（`18ac2adb…`），运行输出一致 |
| stage-2 / stage-3（自举链产物） | 同上 | 各 8 | 全 rc=0；stage2==stage3==发布编译器（md5 `af8de84c`），见下 |
| 主线程栈 1 MB / 16 MB（`ulimit -s`） | 同上 | 各 2 | 全 rc=0；线程栈由运行库显式 16 MB（PE `CreateThread` 显式 `/` ELF `mmap`），不受主线程 ulimit 影响 |
| qlmc PE 回调线程（`s112_cb_thread` / `s113_cb_wait` / `s114_cb_timer`） | — | 各 10 | 全 rc=0，stdout 与 `qlmc_test` 的期望字节逐字节相同 |
| qlmc PE / ELF `spawn`（`t13_spawn` / `spawn_serial`） | — | 各 5 | 全 rc=0，两后端输出一致 |

**自举链（当前 master 4c37026a 实测）**：stage-0 编 qlmc → stage1
md5 `6fe52f98`；stage1 编自己 → stage2 md5 `af8de84c`；stage2 编自己 →
stage3 md5 `af8de84c`（== 发布编译器 `build/qlmc.exe`）。即
**stage2 == stage3 == 发布编译器**（三段不动点；stage1 只是"stage-0 的
Python 发射链"产物，按定义不必等于 stage2）。

**唯一真缺陷（已复现，不是本轮的回归）**：

```
wine build/qlmc.exe build tests/selfhost/s67_thread_elf.qma --target win -o /tmp/s67.exe
for i in $(seq 1 200); do wine /tmp/s67.exe >/dev/null 2>&1; echo $?; done | sort | uniq -c
```

| 产物 | 次数 | rc 分布 |
|---|---|---|
| qlmc PE（`--target win`） | 200 | `199 × 0` + **`1 × 139`（SIGSEGV）** |
| stage-0 PE（`--target win`） | 120 | `119 × 0` + **`1 × 139`** |
| 同源码 qlmc ELF | 60 | 全 0 |
| 同源码 stage-0 native | 60 | 全 0 |

- **stdout 每次都逐字节正确**（`handles=ok / filled=8 / acc=84 / second=4 / done`），
  崩溃发生在最后一行 `done` 之后 —— 即**进程退出路径**，不是线程实参、
  也不是计算错值。
- 两个编译器都中 ⇒ 缺陷早于 v5.62（此前报告也测到 v5.62 之前的老基线
  200 次里 1 次），属**既有**缺陷，不是优化引入的回归。
- 根因层级：PE 运行库**没有线程 join/回收语义**，`main` 返回时第二批
  `thread_start` 线程可能仍在 `RT_SPAWN` 蹦床的收尾路径上；`ExitProcess`
  与线程收尾并发，wine 下偶发访问已释放的线程栈/TEB。真 Windows 的
  `ExitProcess` 语义不保证崩，但 wine 实现会（本机只有 wine，判据以
  wine 实测为准）。
- **收口（本版）**：按 `THREEEND-V562-FULL.md` §6.1 的建议做**夹具稳定化** ——
  `tests/selfhost/s67_thread_elf.qma` 在 `print("done")` 后加
  `sleep_ms(30)` 收尾窗口。**不放松任何判据**（`qlmc_test` 的 rc 与 stdout
  仍逐字节比）。改后实测：qlmc PE 400 次、stage-0 PE 200 次、qlmc ELF
  200 次、stage-0 native 200 次，**全部 rc=0**；`done` 输出不变。
- **残留（不在此处掩盖）**：运行库层面的线程 join/teardown 语义仍是开项
  （给 `thread_start` 一个可等待/可回收的协议需要新运行库例程与 ABI 决定），
  已在 `docs/reports/DEFECT-LEDGER-V563.md` §2 登记并转 task-14。

**为什么不是"按单路径不复现就结案"**：矩阵里唯一复现的 SIGSEGV 是上面这条
退出期竞态；把它记在 `thread_start` 名下会把"实参 ABI 正确"与"线程回收
未实现"两件事混在一起，后续改线程栈/退出路径的人会误判。因此本节把
**实参矩阵全绿** 与 **teardown 缺陷已复现+夹具稳定化** 分别写清，
并以本节作为 `thread_arg SIGSEGV` 台账的收口依据。

- 完整台账：`docs/reports/DEFECT-LEDGER-V563.md`。

### 7.87 ✅ 已修（v5.65，task-14）：编译器输入健壮性 5 类 + 运行时边界三端一致（OOM / 嵌套 / 字面量 / UTF-8 / `--out`）

第一轮（`7.86` / `DEFECT-LEDGER-V563.md`）把缺陷从"文档断言"变成"可复现命令"，
第二轮补的是**坏输入**这一面 —— 历史台账里从来没有一条是"畸形源码/恶意输入"
（因为以前没人往编译器里喂坏代码）。

| 类 | 修前实测 | 修后 |
|---|---|---|
| **嵌套过深** | qlmc 3000 层括号 **静默退出 1**（16 MB 栈耗尽、stderr 0 字节）；20000 层 `if` 块同样；stage-0 约 70 层就 `RecursionError` 的 Python traceback | 两侧在**解析之前**做一遍 O(n) token 扫描（`MAX_NEST_DEPTH=512`：括号层数 + 连续前缀运算符），同一条正文 `line N: 嵌套层次过深（括号/前缀运算符，上限 512 层）` |
| **超 64 位整型字面量** | 静默回绕：`print(10^38)` 编过并打印 `687399551400673279`（两侧一致，差分门禁抓不到） | 词法累加时判 **uint64 上界**（`18446744073709551615`），超出则 `line L, col C: 整数常量超出 64 位范围…`；区间内的值仍按 int64 重解释（`0xFFFFFFFFFFFFFFFF` = `-1`，有正向夹具钉住） |
| **非法 UTF-8 源码** | stage-0 rc=1 + 诊断，qlmc **rc=0 编过**并把裸字节搬进产物字符串（`print("\xff\xfe")` 的 stdout = `ff fe`） | qlmc 的 `_read_text` 做**严格 UTF-8** 校验（overlong/代理区/>U+10FFFF/截断都拒），正文与 stage-0 的 `qlm_src.read_source` **逐字相同** |
| **堆耗尽（OOM）** | **三端三种表现**：PE **页故障**（`with_oom=0` 时 `__alloc` 在 `rsp≡8` 直接 `call ExitProcess`，违反 Win64 16 B 调用对齐 → wine 崩在 ntdll 读 `-1`）、x86 ELF `exit 3` 无诊断、A64 `exit_group(3)` 无诊断；stage-0 一直是对的（rc=1 + 消息） | x86 `with_oom` **不再按用途门控**（一律发 `RT_OOM`）；A64 冷路径改成 `write(2, msg, 46) + exit_group(1)`（消息内联在 `.text` 尾部、`adr` 取址、偏移回填；补 3 个 0 字节把 48 对齐，否则 `B.cond` 目标不是 4 的倍数）。**三端 rc=1 且 stderr 逐字节相同**（46 B，含串尾 NUL，与 stage-0 的 `emit_write(…,46)` 同契约） |
| **`--out` 不可写/是目录** | stage-0 抛 Python traceback（`IsADirectoryError` 栈）；qlmc 侧本来是干净的（`write_text() failed` + rc=1） | `build()` 把写失败转成 `SyntaxError`：`[qlm] 编译错误：产物写入失败：<path>（<原因>）` + rc=1，无 traceback |

**审计通过、不构成缺陷的 5 项**（详见 `DEFECT-R2-VULN.md` §2.6）：`import` 路径注入
（模块名只接受 NAME，`..`/`/` 在词法层被拒）、`mem_copy` 重叠 = memmove 语义、
`f64 -> int` 的 NaN/Inf/±2^63 = **已定档契约** `INT64_MIN`（改 fail-fast 是 breaking
change）、fs double-close 返回确定值、`vec.new(负数)` 钳 0。

**门禁**：新增 27 条健壮性断言（11 个文件 + 16 条运行期生成）；`robust_nest_expr/block`
进 `NEGATIVE_BOTH_SIDES` 与 `check_bad` 两侧扫描；`check_docs` / `check_cases --strict`
（108≤108）/ `check_bad`（112 两侧全拒、43 条正文逐字相同）已实测通过；
自举不动点 `stage2 == stage3`（md5 `bc03bc25…`）。`qlmc_test` 全量与 `gate_all` 24 项
因 lead 的发布门禁暂停请求未跑完，**在报告 §5.3 明确标为待复跑，不记 PASS**。

- 完整报告：`docs/reports/DEFECT-R2-VULN.md`（含修前/修后命令、三端矩阵、台账清账表）。
- 语言契约：`docs/02-language.md` §8.8（四条硬契约 + 为什么上限取 512/uint64）。

### 7.88 ✅ 已修（v5.66，task-19）：PE/wine 退出期线程 teardown 竞态 —— `thread_start` 回收协议（§7.86 的真修）

**背景**：§7.86（`DEFECT-LEDGER-V563.md` §2.3）把 `thread_start` 实测矩阵里唯一的
真缺陷 ——「`s67_thread_elf` 去掉末尾 `sleep_ms(30)` 后 PE/wine 退出期偶发
SIGSEGV」—— 判为「转 task」，当时只做夹具侧稳定化（收尾 sleep），运行库层
没有 join/teardown 协议。

**复现（修前）**：同一份去 sleep 的 s67 源码，旧编译器 PE 产物在本机 300 次
出现 2 次 rc=139；改成显式 `exit(0)` 是 3/600，改成 `TerminateProcess` 仍
1/600 —— 说明根因是「进程终止」与「线程 teardown（`ExitThread` 拆 TEB/栈）」
并发，不是 `ExitProcess` 单独的问题。stdout 每次正确，崩在最后一行之后。

**修法**（qlmc 运行库，PE 侧；只在程序用到内建 `thread_start` 时启用——
不用它的程序产物逐字节不变）：
1. 新运行库入口 `RT_TSTART_WRAP`：跑完用户函数后写块 `[+24]=1`（teardown 标志）；
2. `_bi_thread_start` 在 `CreateThread` 成功后分配 24 B 记录 `[handle,block,next]`，
   `mem_xchg` 原子头插进 bss 链表（bss 末尾 +8 B 表头）；
3. 进程入口 `call main` 之后遍历链表：对 `[+24]==1`（已从用户代码返回、正在
   收尾）的线程 `WaitForSingleObject(h, 2000ms)` 等它真正终止再退出；
   `[+24]==0` 的长活线程（reactor）**不等**，保持「main 返回即杀线程」语义。
   初版用 INFINITE 有 1/2000 概率被 wine 侧收尾卡死拖住，故改为有界等待。

**证据**（详见报告）：
- `tests/tstart_teardown_test.py`（内联缺陷形状）：修前 2000 次里 3 次 SIGSEGV；
  修后 2000 次全 rc=0（s67 去 sleep 形状同判据，见报告 §6 结果块）；
- `tests/tstart_longrun.qma`（长活线程 + main 返回）：0.09 s 自然退出；
- `qlmc_test` 全量 883 通过 / 0 失败；不用 `thread_start` 的程序 PE/ELF 产物
  逐字节同基线；自举 q1==q2==q3。

**未做**：`join(thread_start(...))` 仍不支持（返回裸 CreateThread 句柄，与
v5.65 相同）—— 属新能力、且要同时改 stage-0 才不分叉，单列后续项；stage-0
的运行库未改（其产物仍有同一竞态）。

- 完整报告：`docs/reports/TSTART-TEARDOWN-REPORT.md`。

### 7.89 ✅ 已修（v5.72）：stage-0 循环展开器对**提前出口**生成悬空跳转 —— 编译期 `KeyError` / 静默少跑

**qlmc 侧没有这个 pass** —— `opt_loop_unroll` 只存在于
`tools/stage0/qlm_opt.py`，qlmc 的优化层（`bootstrap/qlmc/qlmc.qma` 的 `_opt_*`）
没有循环展开。所以这条是**纯 stage-0 缺陷**：同一个 `.qma` 在 qlmc 上编得过、
在 stage-0（台架 / `qlm_cli.py` / `qlmc_test` 的 stage-0 差分臂）上直接抛异常。

**症状**（v5.72 之前）：

```
$ python3 tools/stage0/qlm_cli.py build build/dh1_break_unroll.qma --target native -o /tmp/dh1
Traceback (most recent call last):
  File "/root/Quelmara/wt-r7c/tools/stage0/qlm_native.py", line 15499, in transpile_native
    blob = cg.gen_all()
  File "/root/Quelmara/wt-r7c/tools/stage0/qlm_native.py", line 15092, in gen_functions
    self.used_xcallee) = allocate(fn, f64=self.f64v)
  File "/root/Quelmara/wt-r7c/tools/stage0/qlm_native.py", line 13323, in allocate
    succs[i] = [label_pos[ins[2]], i + 1]
                ~~~~~~~~~^^^^^^^^^^^^^^^
KeyError: 'main.cstrd.5.u1'
[exit 1]
```

**最小复现**：`tests/dh1_break_unroll.qma.txt`（qmlc_test 运行时复制成
`build/dh1_break_unroll.qma`）。触发语句只有一句
`let s = cstr_read(big)` —— `cstr_read` 的扫描环是**纯 IR 拼的** `while + break`
（`k=0; ltop: jcc ge k,MAX; load8; jz 出口; k+=1; jmp ltop`），循环体里**没有 label**，
`lo=0` / `hi=67108864` / `hi-lo` 整除 4 / 体长 2 —— 展开器的全部前置条件都满足。

> **为什么用户源码写的 `while … { if … { break } }` 触发不了**：那种形状降级后
> 循环体里**一定**有 `label`（`lower_if` 的 `ibody/ielse/iend`），被展开器既有的
> "体内含 label 不展开"闸挡住。所以本缺陷在 v5.71 之前**一直潜伏**，直到 qlmc
> 侧（v5.71）用纯 IR 拼出这条扫描环、而 stage-0 又跟着有了同一份 `cstr_read`
> 实现（本报告 §2）才真正暴露。闸保护的是**形状**，不是某一个内建。

**根因**（`tools/stage0/qlm_opt.py`）：展开按 4 份复制循环体，第 K 份靠
`('__renameset__', '.uK')` 让 `_apply_rename` 改名 —— 而改名**只覆盖重建区间内**
的指令。`break` 的目标标签（`lower_while` 的出口）落在循环头**之前**，不在区间里，
于是副本 1..3 的 `jz cond, <出口>.uK` 指向**不存在**的标签 → `label_pos[...]`
抛 KeyError；若同名标签恰好存在，则副本 1..3 的提前出口跳到副本 0 的出口，
**跳过后面副本的整段迭代、静默少跑最多 factor-1 次**。

**一个隐形陷阱**：各份副本的起始下标（`marks`）必须在 **`_apply_rename` 之前**
取证 —— 改名会把 `__renameset__` 标记全部消费掉，事后按标记写的闸看不见任何东西
（第一版闸就是这样失效的）。

**修法（方案 C：保守闸）**：`_drop_unrenamed_exits(rebuilt, marks)` —— 副本 K ≥ 1
里只要有一条分支的目标不在重建段内，就**放弃这次展开**。不展开只有性能损失、
语义**严格不变**（与"嵌套循环不展开""hi 是调用结果不展开"同一条纪律）。
另两个方案（改 `_apply_rename` 的后写赢语义 / 给每份副本补自己的出口 label）
都被否决：前者"编得过、跑错"，后者有"归纳变量差一次 + 第 K 份出口变死代码"
两处未论证的语义风险。

**判据**：
- `tests/dh1_break_unroll.qma.txt` + `tests/qlmc_test.py` 新增段的 L1/L2 两层
  （stage-0 编得过且 rc=7 / qlmc 编 elf 未变，两侧逐字节一致）；
- 全量 A/B（483 个 `.qma`，stage-0 `--target native`）：编得过 446 → **447**
  （新增的正是 `tests/t210_cstr_read.qma`）、**0 回归**、产物 md5 相同 430 /
  不同 16（全部是"基线崩溃中断 → 闸后正常展开"的效应）。

**代价量化**：同一份语料上展开接受次数 基线 **2** → 闸后 **75**、闸后放弃 10 ——
基线那 2 次里有 1 次正是"编不过"的那条；闸后 75 变多是"崩溃消失后暴露出的正常展开"，
**没有一次是基线成功且正确的展开被牺牲**。

- 完整报告：`docs/reports/DEFECTS-R7-REPORT.md` §3。
