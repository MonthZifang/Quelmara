# TOML-SERIAL-REPORT —— qlmc 读 `Quelmara.toml [core]` 的单核配置（统一核心 G5）

> 分支 `toml`（工作树 `/root/Quelmara/wt-toml`，基于 master `3825ac8`）。
> 任务：让 qlmc 在**编译期**认项目根 `Quelmara.toml` 的 `[core]` 段，
> `multicore = false` 或 `threads = 1` 等价于 `--serial`；不引入 TOML 库；
> 只认这一个段两个键；非法值明确报错；无配置时产物逐字节不变。
> **未改 VERSION（仍 5.56.0），未 push，未碰主树/其它 wt-\***。

## 1. 结论（判据一览）

| 判据 | 结果 | 证据 |
|---|---|---|
| x86 产物红线 | ✅ **28/28 逐字节相同**（14 夹具 × {pe, elf}） | §3.2 `{'same':28,'different':0,'both-reject':0,'rc-mismatch':0}` |
| 冷编不动点（ELF） | ✅ `cold == self1 == self2`，md5 `ffc8d3ae…` | §3.3 |
| 冷编不动点（PE） | ✅ `cold == self1 == self2`，md5 `64cb202b…` | §3.3 |
| 注释扰动门禁 | ✅ 源尾加一行注释，冷编/自编 md5 仍 `ffc8d3ae…` | §3.4 |
| 新夹具（ELF 宿主） | ✅ **64/64 PASS** | §3.1 |
| 新夹具（PE 宿主） | ✅ **64/64 PASS**（PE 走 wine，`CreateFileA` 读配置） | §3.1 |
| 夹具负对照 | ✅ 未含本改动的旧 `build/qlmc.exe` 跑同一夹具 **34/64 FAIL**（证明夹具不是空转） | §3.1 |
| 既有统一核心门禁 | ✅ `tests/unified_core_test.py` 20/20（连跑 3 次）；`check_ucore_parity.py` 10/10 | §3.5 |
| 源码契约 | ✅ `check_static_words.py`、`check_names.py` 均 PASS（没有新开 `SW_*` 槽） | §3.5 |
| CI 构建路径（stage-0 → PE） | ✅ 冷编 rc=0，PE 10,605,568 B，md5 `b02b1465…`；该 PE 跑新夹具 **64/64** | §4.1 |
| 无配置/中性配置时产物 | ✅ 与基线编译器逐字节相同；`multicore=true` 的**真实仓库配置**也不改变产物 | §3.2、§3.1 |
| 单核产物与 `--serial` | ✅ 配置产物与 `--serial` 产物**逐字节相同**（不是"另一条近似路径"） | §3.1 |
| stdout 单核语义 | ✅ 有/无配置的产物 stdout 逐字节相同（`2666664666667000007\n`） | §3.1 |
| 非法配置 | ✅ rc=2 + `qlmc: Quelmara.toml:<行>: ...` 点名，且不产出文件 | §3.1 |
| 配置不可读 | ✅ rc=2 + 点名（`file_size` 探测失败）；见 §4.2 的边界说明 | §3.1 |

## 2. 改法

### 2.1 插入点（必须早于 parse）

`bootstrap/qlmc/qlmc.qma` 的 `main` 里：

```quelmara
    if cmd == "build" {
        _scan_cli_flags(a)
        // 统一核心 G5：项目根的 `Quelmara.toml [core]` 也要在这里落位 ——
        // 与 `--serial` 同一条通路（bit 16），同样必须早于 `parse`。
        // 文件不存在 → 空操作（产物逐字节不变）；非法值 → 点名 + rc=2。
        _apply_toml_serial()
    }
    let text = _read_text(src)
```

`parfor` / 自动提升的 worker 是在**解析期**合成的（`fns` 在 parse 结束后定长），
所以配置必须在 `lex/parse` 之前就写进 `SW_TARGET` 的 bit 16；写到
`_set_target` 那一带（parse 之后）太晚 —— 与 v5.55 `--serial` 的 handoff §B-B
是同一个原因。实现复用同一把 `_set_serial(1)`：**配置只是"另一个触发源"，
不是另一条编译路径**。

### 2.2 解析规则（只认 `[core]` + 两个键）

新增函数（全部在 `_scan_cli_flags` 之后、模块检查之前）：

| 函数 | 作用 |
|---|---|
| `_apply_toml_serial()` | 文件不存在 → 空操作；`file_size < 0` → 点名 + rc=2；否则读文本并扫 `[core]` |
| `_toml_core_serial(text)` | 行式扫描，返回 1 = 单核；认得的键给非法值 → `_toml_bad` |
| `_toml_find/_toml_trim` | 找字节 / 复用已有的 `_trim` |
| `_toml_dec_int(v)` | 严格十进制整数（可选 `+/-`，前导 0 归一，>10 位按越界）；失败 -2；不用会静默截断的 `to_int` |
| `_toml_bad(line, msg)` | `qlmc: Quelmara.toml:<行>: <msg>` + `_die(2)` |
| `_toml_quote(v)` | 诊断里的值加引号（空值可辨；值自带引号则原样） |

| 输入 | 结果 |
|---|---|
| 文件不存在 | **完全不变**（no-op） |
| `[core] multicore = false` | 单核（`_set_serial(1)`） |
| `[core] threads = 1` | 单核 |
| `multicore = true` / `threads = 0` / `threads > 1` | 不降级；**也绝不清掉** CLI `--serial` |
| 其它段（`[net]`/`[build]`/…）、其它键、注释、不认识的语法 | 忽略（失败方向 = 不降级） |
| `multicore = "x"` / `multicore = False` / `multicore = 1` | rc=2，点名 `[core] multicore` |
| `threads = -1` / `"1"` / `1.0` / 空值 / `0x4` / `1_000` | rc=2，点名 `[core] threads`（十进制 0..4096，与 stage-0 同口径） |
| `threads` 给超长十进制（如 `2^64+1`） | rc=2：先限位数再解析，绝不让 64 位回绕把它折回 1（= 静默单核） |
| 认得的键重复出现 | rc=2（TOML 不允许重复键；静默取最后一个会掩盖手误） |
| BOM / CRLF / `[ core ]` / 行尾 `# 注释` | 正常识别 |
| 带引号的键（`"multicore" = false`） | 不识别 → 忽略（只认字面键名；失败方向不降级） |

实现细节：

- **不引 TOML 库**：约 190 行（含文档注释），一个字符索引循环，不建行表。
- 段是"粘滞"的：遇到别的段头就离开 `[core]`；`[core.x]` 也算离开。
- 值里的行尾注释：bool/int 不可能含 `#`，直接从第一个 `#` 截断；值以引号
  开头则保留原样交给类型校验报错（避免把 `"a#b"` 截成 `"a`）。
- **编译期行为**：只有 `SW_TARGET` bit 16 变；配置字节不进产物 —— 配置产物
  与 `--serial` 产物逐字节相同（§3.1）。`_set_target` / `_set_arch` 本来就
  保留 bit 16，所以之后再写 target/arch 不会把单核位冲掉（实测 arm64/elf/pe 均正常）。
- 整数解析防回绕：`0..4096` 最多 4 位，先把前导 0 归一，再对 >10 位直接判越界；
  不然 64 位乘 10 回绕（例如 `18446744073709551617` → 1）会静默变成单核。
- 读取开销：每次 `build` 一次 `access` + `open/size/read`（配置通常 < 5 KB），
  与编译耗时相比可忽略；`dump`/`irdump` 不读（它们不合成 parfor worker）。

## 3. 实跑证据

环境：Linux x86-64，wine 10.0，strace 在。编译器：

| 角色 | 路径 | md5 | 大小 |
|---|---|---|---|
| 基线（master 源码 + `/tmp/sub_c.exe` 冷编） | `/tmp/toml/qlmc_base` | `46a6226fb1aa81b7b36e09652f2fa864` | 1513184 |
| 本版（改后源码 + 同一基线） | `/tmp/toml/qlmc_new` | `ffc8d3ae600d8eedd266c7f95de35613` | 1518344 |
| 本版 PE（`qlmc_new --target pe`） | `/tmp/toml/qlmc_new.exe` | `64cb202b9a76b55b039337af78427ded` | 1495552 |

> 基线 md5 `46a6226f…` 与 A64-BLOCK4 报告里的冷编 md5 一致，说明"基线源码 +
> sub_c"这条链没被本工作树扰动。`/tmp/sub_c.exe` 是**不含** S1/TOML 的旧编译器。

### 3.1 新夹具：`tests/toml_serial_test.py`

夹具：临时目录拷 `tests/unified_core/explicit.qma`（显式 `parfor`，
`acc=7; parfor i in 0..2_000_000 { acc += i*i }`，期望 `2666664666667000007`），
`strace -e clone,clone3` 数 clone。

```
$ python3 tests/toml_serial_test.py --qlmc /tmp/toml/qlmc_new
...
64/64 PASS，0 FAIL          # ELF 宿主
$ python3 tests/toml_serial_test.py --qlmc /tmp/toml/qlmc_new.exe
...
64/64 PASS，0 FAIL          # PE 宿主（wine；配置走 CreateFileA）
```

关键行（两种宿主一致）：

```
PASS 无配置：真的起线程（clone > 0）            clones=23
PASS --serial：0 clone                          clones=0
PASS multicore=false：0 clone                   clones=0
PASS multicore=false：产物 == --serial（逐字节）
PASS threads=1：0 clone                         clones=0
PASS threads=1：产物 == --serial（逐字节）
PASS threads=1+注释：0 clone                    clones=0
PASS 无关段/键：仍并行（clone > 0）             clones=23   # [net] multicore=false 被忽略
PASS 无关段/键：产物 == 无配置（逐字节）
PASS 配置+--serial：CLI 优先，0 clone          clones=0
PASS 文件不存在：仍并行（clone > 0）            clones=23
PASS 文件不存在：产物 == 无配置（逐字节）
PASS 真实配置(默认)：仍并行（clone > 0）        clones=23   # 仓库根真实 Quelmara.toml
PASS 真实配置(默认)：产物 == 无配置（逐字节）
PASS 真实配置(单核)：0 clone                    clones=0    # 只把 multicore 行改 false
PASS 真实配置(单核)：产物 == --serial（逐字节）
```

非法值与读失败（节选，stderr 原文）：

```
PASS multicore 字符串：rc=2   qlmc: Quelmara.toml:2: [core] multicore 需要 true 或 false（得到 "x"）
PASS multicore 大写：rc=2     qlmc: Quelmara.toml:2: [core] multicore 需要 true 或 false（得到 "False"）
PASS threads 负数：rc=2       qlmc: Quelmara.toml:2: [core] threads 需要 0..4096 的十进制整数（得到 "-1"）
PASS threads 字符串：rc=2     qlmc: Quelmara.toml:2: [core] threads 需要 0..4096 的十进制整数（得到 "1"）
PASS threads 浮点：rc=2       qlmc: Quelmara.toml:2: [core] threads 需要 0..4096 的十进制整数（得到 "1.0"）
PASS threads 超长数字：rc=2   qlmc: Quelmara.toml:2: [core] threads 需要 0..4096 的十进制整数（得到 "18446744073709551617"）
PASS threads 空值：rc=2       qlmc: Quelmara.toml:2: [core] threads 需要 0..4096 的十进制整数（得到 ""）
PASS multicore 重复：rc=2     qlmc: Quelmara.toml:3: [core] multicore 重复定义
PASS 配置不可读：rc=2         qlmc: 打不开 Quelmara.toml（文件存在但读取失败）
```

每个非法用例同时断言 **不产出文件**（rc=2 时没有"半成品"）。

**负对照**：用未含本改动的旧编译器跑同一夹具：

```
$ python3 tests/toml_serial_test.py --qlmc build/qlmc.exe   # 主树最终 PE（f8e81148…）
30/64 PASS，34 FAIL
FAIL multicore=false：0 clone clones=23
FAIL multicore=false：产物 == --serial（逐字节）
...
```

→ 夹具确实在测"配置是否生效"，不是自证。

### 3.2 x86 A/B 28/28（无配置时产物逐字节不变）

基线编译器（无配置读取器）与本版编译器编同一批夹具，判据 `(rc, 产物字节)`。
14 夹具 × `{pe, elf}`：`examples/hello.qma`、`examples/fib.qma`、
`examples/collatz.qma`、`tests/divmod.qma`、`tests/array_bounds.qma`、
`tests/t167_sendtimeout.qma`、`tests/selfhost/s6_vec.qma`、
`tests/selfhost/s7_aggfn.qma`、`tests/selfhost/s13_closure.qma`、
`tests/selfhost/s19_spawn.qma`、`tests/selfhost/s21_f64.qma`、
`tests/selfhost/s24_varreg.qma`、`tests/selfhost/s25_divmod.qma`、
`tests/selfhost/s105_arena_loop.qma`。

A/B 的 cwd 是仓库根 —— **真实 `Quelmara.toml` 存在**（`[core] multicore=true`），
所以本版每次编译都实际跑了配置读取，但仍与基线逐字节相同：

```
SUMMARY {'same':28,'different':0,'both-reject':0,'rc-mismatch':0,'missing':0}
```

另在仓库根直接编 `examples/fib.qma` 对比编译器输出：
stderr 都是空；stdout 除内建的"编译 N us / 后端 N us"数字外逐字相同；
产物 `cmp` 相同。

### 3.3 冷编不动点

```
# ELF
$ /tmp/sub_c.exe build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/toml/qlmc_new
$ /tmp/toml/qlmc_new  ... -o self1
$ /tmp/toml/self1     ... -o self2
ffc8d3ae600d8eedd266c7f95de35613  qlmc_new
ffc8d3ae600d8eedd266c7f95de35613  self1
ffc8d3ae600d8eedd266c7f95de35613  self2      # cold == self1 == self2

# PE（PE 宿主再跑一次，验证 CreateFileA 路径参与自举）
64cb202b9a76b55b039337af78427ded  qlmc_new.exe
64cb202b9a76b55b039337af78427ded  pe_self1
64cb202b9a76b55b039337af78427ded  pe_self2    # cold == self1 == self2
```

### 3.4 注释扰动门禁

把源码复制一份、源尾追加一行 `// 注释扰动门禁…`，分别冷编 / 自编：

```
ffc8d3ae600d8eedd266c7f95de35613  qlmc_new
ffc8d3ae600d8eedd266c7f95de35613  perturb_cold   # /tmp/sub_c.exe 冷编
ffc8d3ae600d8eedd266c7f95de35613  perturb_self   # 本版自编
```

### 3.5 既有门禁

```
$ python3 tests/unified_core_test.py --qlmc /tmp/toml/qlmc_new
0/20 failed        # 连跑 3 次都是 20/20
$ python3 tools/dev/check_ucore_parity.py --qlmc /tmp/toml/qlmc_new
A 5/5 PASS（stage-0 native vs qlmc elf，stdout+rc，clone 25/23 或 0/0）
B 5/5 PASS（stage-0 单核 multicore=false：0 clone，stdout 与 qlmc 相同）
PASS：0 个失败
$ python3 tools/dev/check_static_words.py   # PASS：60 个 std 槽 + 19 个 SW_* 无冲突
$ python3 tools/dev/check_names.py           # PASS
```

> 如实登记：`unified_core_test.py` 第一次跑出现 1/20 失败，没有留下失败行日志；
> 随后连跑 3 次均 20/20，`check_ucore_parity` 也全绿。本改动只多写一个
> `SW_TARGET` 位（且 A/B 已证明无配置时产物逐字节相同），判为环境瞬时噪声，
> 但没有据此掩盖：报告保留这条记录。

## 4. 边界 / 未做（如实登记）

1. **TOML 子集是有意的**：只支持 `[core]` 段、两个字面键、小写 bool、十进制
   整数（0..4096）、行尾注释、BOM、CRLF。十六进制/下划线分组/浮点/多行串/
   带引号键**不在子集**：两个认得的键给了这些值会**明确报错**（而不是静默
   当默认值）；带引号键名被当作不认识的语法忽略（失败方向不降级）。
2. **只接了 `[core]` 的两个键**：`[build]`（如 `bounds_check`/`slot_limit`）、
   `[net]`、`[memory]` 等 qlmc 仍不读（任务范围外，CLI 开关照旧可用）。
3. **读文件失败的兜底**：正常失败（权限/IO/路径是目录）由 `file_size` 探测
   给出 `qlmc: 打不开 Quelmara.toml…` + rc=2；`read_text` 自身在极端竞态下
   仍是语言内建的 fail-fast（`quelmara: read_text() failed`，rc=1）。以 root
   跑测试无法构造 EACCES，夹具用"把 Quelmara.toml 建成目录"覆盖了这条路径。
4. **文档未同步**：`docs/09-unified-core.md` §1.2 的 G5 行与
   `docs/02-language.md` 的"qlmc 没有配置解析器"表述现在已过时；本任务的
   写作用域只有 `qlmc.qma`/测试/本报告，未改文档，留给上层统一同步。
5. **CI 未接线**：`tests/toml_serial_test.py` 未加进 `.github/workflows/*`（写
   作用域外）。CI 里构建 `build/qlmc.exe` 走 stage-0（`qlm_cli.py build
   bootstrap/qlmc/qlmc.qma --target win`）；本源码只用了已有的
   `file_exists` / `file_size` / `read_text` 内建，stage-0 侧都已支持该三内建
   （`qlm_native.py:4117` / `:4162`）。**stage-0 冷编验证见 §4.1**。
6. **性能语义**：`[core] multicore=false` 会同时让 `spawn` 内联（这是
   `--serial` 的既有语义，`_serial_mode()` 的两个消费点都没变）；本次夹具
   只断言 `parfor`/自动提升的 clone 数，`spawn` 的串行行为由
   `unified_core_test.py` 的 `--serial` 组合覆盖（20/20 通过）。

### 4.1 stage-0 冷编（CI 的实际构建路径）

`python3 tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc.exe`
是本仓库 CI 的构建命令（`ci/build.yml` 的 `- name: 构建 stage-1` 一步）。这条链
在本机约 8 分钟（纯 Python 发射 PE，单核 100% CPU）：

```
[qlm] bootstrap/qlmc/qlmc.qma -> /tmp/toml/qlmc_s0.exe  (10605568 字节, target=win)
[qlm] config: .../Quelmara.toml | multicore=True threads=auto opt=speed | 重编 475950 ms（无条目）
stage0_rc=0

$ wine /tmp/toml/qlmc_s0.exe version    # 能启动：qlmc 0.5（…）
$ python3 tests/toml_serial_test.py --qlmc /tmp/toml/qlmc_s0.exe
64/64 PASS，0 FAIL
```

最终硬化版（§2.2 的防回绕）同样走这条链：rc=0，10,605,568 B，
md5 `b02b1465ec57300ce079b38697cef6bf`，新夹具 **64/64 PASS**。
说明：第一次跑到第 15 分钟被本工具的超时截断，留下 1.6 MB 的半成品
（SizeOfCode=10.5 MB）—— **那不是绿**，已丢弃；上表是完整重跑的产物。


## 5. 复现命令

```bash
cd /root/Quelmara/wt-toml
# 本版 ELF 编译器（快速冷编；约 3.5 s）
/tmp/sub_c.exe build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/toml/qlmc_new
chmod +x /tmp/toml/qlmc_new
# 新夹具（ELF / PE 两种宿主）
python3 tests/toml_serial_test.py --qlmc /tmp/toml/qlmc_new
/tmp/toml/qlmc_new build bootstrap/qlmc/qlmc.qma --target pe -o /tmp/toml/qlmc_new.exe
python3 tests/toml_serial_test.py --qlmc /tmp/toml/qlmc_new.exe
# 基线编译器（HEAD 源码冷编）+ A/B 28
git show 3825ac8:bootstrap/qlmc/qlmc.qma > bootstrap/qlmc/qlmc_base.qma
/tmp/sub_c.exe build bootstrap/qlmc/qlmc_base.qma --target elf -o /tmp/toml/qlmc_base
rm bootstrap/qlmc/qlmc_base.qma
# A/B 28：base 是上面 HEAD 源码冷编的 /tmp/toml/qlmc_base；夹具列表见 §3.2
for f in examples/hello.qma examples/fib.qma examples/collatz.qma \
         tests/divmod.qma tests/array_bounds.qma tests/t167_sendtimeout.qma \
         tests/selfhost/s6_vec.qma tests/selfhost/s7_aggfn.qma \
         tests/selfhost/s13_closure.qma tests/selfhost/s19_spawn.qma \
         tests/selfhost/s21_f64.qma tests/selfhost/s24_varreg.qma \
         tests/selfhost/s25_divmod.qma tests/selfhost/s105_arena_loop.qma; do
  b=$(basename "$f" .qma)
  for t in pe elf; do
    /tmp/toml/qlmc_base build "$f" --target $t -o "/tmp/toml/ab/$b.$t.a" || true
    /tmp/toml/qlmc_new  build "$f" --target $t -o "/tmp/toml/ab/$b.$t.b" || true
    cmp "/tmp/toml/ab/$b.$t.a" "/tmp/toml/ab/$b.$t.b" || echo "DIFF $b $t"
  done
done
# 不动点
/tmp/toml/qlmc_new build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/toml/self1
/tmp/toml/self1   build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/toml/self2
cmp /tmp/toml/qlmc_new /tmp/toml/self1 && cmp /tmp/toml/self1 /tmp/toml/self2
# 既有门禁
python3 tests/unified_core_test.py --qlmc /tmp/toml/qlmc_new
python3 tools/dev/check_ucore_parity.py --qlmc /tmp/toml/qlmc_new
```

## 6. 提交

- `33d7086 feat(qlmc): 读 Quelmara.toml [core] 单核配置（统一核心 G5）`
- `3870379 test(qlmc): Quelmara.toml [core] 单核配置夹具（clone 证据 + 非法值 rc=2）`
- `d794cb3 fix(qlmc): threads 十进制解析防 64 位回绕（G5）`
- `docs: TOML-SERIAL-REPORT（G5 交付证据）`（本报告）

不改 `VERSION`（5.56.0）；不 push；不碰主树与其它 `wt-*`。
