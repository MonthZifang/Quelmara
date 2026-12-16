# LANGDOC 交付：自动并行语义写进语言参考

> 工作树 `/root/Quelmara/wt-langdoc`，分支 `langdoc`，基线 master `cdac440`（v5.56 合入后）。
> 共享板任务 `task-4`（"语言参考：自动并行语义书面化"）。
>
> **一句话结论**：v5.55 的"普通归约 `for` 自动提升"已经从实现细节变成 `02-language.md` §8.5.1 的
> **语言规则**——命中形状、不命中的逐字节保证、`--serial` / `--target arm64` 的边界、并行区 IO
> 顺序、归约形状的响亮拒绝、以及诚实写出的已知限制。所有规则都对着**本工作树源码冷编出的 qlmc**
> 逐条探针复核过；`check_docs.py` PASS。

## 1. 改了哪几节（只改 `docs/02-language.md`）

| 位置 | 改动 | 为什么 |
|---|---|---|
| §5 语句 | `parfor` 行注释改为"归约算子只认 `+`（§8.5.1）"；代码块后新增一段引用块："普通区间 `for` 也可能并行，不要假设 `for` 一定串行" | 写代码的人先看 §5，不能只在 §8.5 里写规则 |
| §8.5 并发模型表 | ① `parfor` 行边界改写为"归约算子只认 `+`（`+=` 或 `x = x + e`）/ 单一 `int` 归约变量 / f64·多归约·无归约 → 编译期拒绝"；② 新增"自动提升（v5.55）"一行 | 原表只说"`parfor` 归约算子只认 `+=`"，既漏了隐式归约的两种写法，也完全没提自动提升 |
| §8.5.1（新增） | 六块规则：命中形状表、不命中=纯增量、`--serial` 表、`--target arm64` 不提升、并行区 IO 顺序、归约形状拒绝、已知限制、实现与证据指针 | 本任务正文 |

`§8.5.1` 的规则骨架（与任务书逐条对应）：

1. 命中形状 6 行表：紧邻 `let mut acc = <整数常量>` + 区间 `for`；常量初值/边界（含 `const` 折叠）；
   `lo >= 0`、`hi >= lo`、`span >= 1048576`；体恰好一条 `acc = acc + e` / `acc += e`；
   `e` 只含 `i` / 整数字面量 / `+ - * & | ^`；只认区间、不引用外层绑定。
2. 不命中：**行为与旧版逐字节相同**（"纯增量"、"宁可漏提升不许错提升"）。
3. `--serial`：编译期开关、覆盖自动提升 / 显式 `parfor` / `spawn`、产物无这三个入口的
   `clone`/`CreateThread` 调用点、stdout/退出码与默认逐位相同（前提是并行区内没有 IO）、
   只比输出不比产物字节、
   **不能**绕过归约形状诊断；并注明 `thread_start` 不受降级（例外）与 stage-0 的对应物
   `[core] multicore = false`。
4. `--target arm64` 不提升（后端无线程）。
5. 并行区 IO 顺序**未定义**（引 `09-unified-core.md` §5.3 的 C 级口径，与 `@simd` 的 B 级区分）；
   归约形状 f64 / 多归约 / 无归约**编译期响亮拒绝**，只给口径与夹具指针，不复制消息全文。
6. 已知限制表：运行期 span 守卫（未做也不必要）、`@serial` 函数级（未实现）、
   `[core] multicore`（qlmc 不读配置）、并行体捕获上下文（未做）、更宽归约形状（不做）、
   AArch64（无线程）。

## 2. 规则 ↔ 实现对照（逐条探针复核）

复核用编译器：**本工作树源码**冷编（`/tmp/s2/p_new2 build bootstrap/qlmc/qlmc.qma --target elf`，
3.5 s；产物 `/tmp/langdoc/qlmc_cur`）。探针方式：`qlmc_cur dump <x>.qma` 看函数数——
自动提升会多一个 worker 函数（`fns` 从 1 变 2）。

| 文档规则 | 实现依据（`bootstrap/qlmc/qlmc.qma`） | 探针结论 |
|---|---|---|
| 紧邻两条语句（中间插语句不行） | `_block` 把前一条语句作为 `prev` 传给 `_auto_reduction` | 中间插 `let x = 1` → 不提升 |
| `acc` 必须 `mut`、无类型标注 | `init.n == 1`（mut）、`init.slot == 0`（无注解） | `let acc = 7` 不提升；`let mut acc: int = 7` 不提升 |
| 常量初值 / 边界（`const` 折叠也算） | `E_NUM` + `ty == TY_INT` | `7 + 2` 不提升；`(7)` 提升；`const K = 7` 提升；`for i in 0..N`（`const N`）提升 |
| `lo >= 0`、`hi >= lo` | `lo.a < 0`、`hi.a < lo.a` 直接返回原节点 | `-5..2000000` 不提升；`10..5` 不提升 |
| `span >= 1048576` | `AUTO_MIN_SPAN`，`hi - lo < AUTO_MIN_SPAN` 不提升 | `0..1048575` 不提升；`0..1048576` 提升；`1000000..2048576` 提升 |
| 体恰好一条、且是 `acc = acc + e` | `put.nx >= 0` 拒绝多语句；`sum.a == P_PLUS` 且左操作数是 `acc` | 两条语句不提升；`acc = i + acc` 不提升；`acc += i` **提升**（`+=` 展开成同一赋值节点） |
| `e` 纯度白名单 | `_pure_index`：`i` / 整数字面量 / `+ - * & \| ^` 递归 | `i / 2` 不提升；`i * k`（外部变量）不提升；`i & 255` 提升 |
| 只认区间 `for`，不捕获外层 | `_auto_reduction` 只匹配 `S_FOR` | `for x in v`（容器遍历）不提升 |
| 嵌套块也适用 | `_block` 是唯一的块解析入口 | `if` 体内提升；`while` 体内提升（`arena` / `match` 臂 qlmc 本身不支持，未测，文档因此只写 `if` / `while`） |
| `--serial` / `--target arm64` 不提升 | `_serial_mode()`、`_cur_arch() != ARCH_X64` 在形状判定最前面 | 同一批夹具默认 `fns=2`，`--serial` / `--target arm64` 均 `fns=1` |
| 归约形状拒绝只在**显式 `parfor`** | `_parfor_check_shape` / `_parfor_nored` 只在 `parfor` 分支调用，`_auto_reduction` 不调用 | 普通 `for` 的 f64 累加器 / 双赋值 / 无归约：`rc=0`（只是不提升）；显式 `parfor` 的同三形态 `rc=2`，`--serial` 下仍 `rc=2` |
| 并行区 `print` 能编过、顺序未定 | `parfor` 体允许 `S_PRINT`（无归约才拒绝） | `parfor i in 0..12 { acc += i  print(i) }` 编译通过 |

## 3. 判据

| 判据 | 结果 |
|---|---|
| `python3 tools/dev/check_docs.py` | **PASS**（改前改后各跑一次；无过期断言、索引完整、版本目录完整、数字单一来源、版本号同源） |
| 验收脚本 `tests/unified_core_test.py --qlmc /tmp/langdoc/qlmc_cur` | 脚本自报 **0 failed**（默认与 `--serial` × elf/win × 5 夹具；`ordinary`/`explicit` 默认有成功 clone、`--serial` 为 0；`effect`/`small` 两种模式都为 0；stdout 与期望逐字节相同） |
| 不命中产物的逐字节保证 | `effect` / `small` / `spawn` / `examples/fib`，elf + win 两个目标，与**自动提升之前**的对照编译器（`/tmp/s1/qlmc_head`，md5 `6405390a…`）`cmp` **全部相同** |
| 归约形状拒绝（本树冷编的 qlmc） | f64 / 多归约 / 无归约显式 `parfor` 均 `rc=2`；`--serial` 下仍 `rc=2`；普通 `for` 的同类形状 `rc=0` |
| `--target arm64` | `dump` 函数数与串行版相同（无 worker），与文档"不提升"一致 |
| 未新增文档/索引 | 只改 `docs/02-language.md`；未新增 `docs/` 下文件，`docs/README.md` 索引不变 |

> 计数与 clone 次数等**实测数字**没有写进 `02-language.md`，只链接 `06-status.md`「统一核心」与
> `docs/reports/S1-REPORT.md`（数字单一来源，`00-convention.md` §4）。

## 4. 未覆盖的边界 / 已知问题（如实）

1. **`09-unified-core.md` 的历史取证表已过时，本次没改。** 该文档 §1、§1.1 #4/#5、§2.3、§5.3
   的"现状"仍写着"无归约静默退化串行""f64 一侧静默 0 / 一侧编译器崩""多归约诊断错位"——
   那是 v5.54 之前的取证；文档里自己的"v5.55 落地状态"框已经纠正了结论，但正文没回改。
   本次 write scope 是 `docs/02-language.md` + 本报告，09 属于"统一核心"主文档，改动应与目标锚
   owner 协调，因此**只在此登记**：建议后续把那些行的"现状"列标成"v5.54 前"，或把它们整体
   移进 §5.3 的历史小节。
2. **`arena` / `match` 臂内的自动提升无法实测**：qlmc 对 `arena {` 报"期望表达式"、对
   `match` 的 int 模式报"match 模式期望 枚举名.变体 / _"。所以文档只承诺"函数体与 `if` / `while`
   体内都适用"；若以后这两个结构接上，需要补测再扩写形状表。
3. **诊断全文没有抄进语言参考**（任务要求"引用口径，不复制整串"）：读者要逐字对照请走
   `tests/qlmc_test.py` 的 `NEGATIVE_BOTH_SIDES` 与 `tests/bad/parfor_*.qma`。这留下一个
   小风险：将来改诊断正文时，语言参考不会红——它本来也不该钉住消息全文。
4. **`--serial` 的"逐位相同"只承诺程序输出**：`--serial` 不发射线程入口，产物字节与默认不同
   （甚至对完全没有并行入口的程序也更小），文档已显式写"只比输出不比产物字节"，避免被误读成
   `cmp` 判据。
5. **没有跑全量 `tests/qlmc_test.py`**（耗时且本任务只改文档）。本报告的判据是"形状探针 +
   验收脚本 + 与对照编译器的产物 `cmp` + 诊断 rc"，全量差分与自举不动点见 `docs/reports/S1-REPORT.md` §3、
   `docs/reports/S2-WIDEN-REPORT.md` §3.3 与 CI。
6. **没有改 `06-status.md` / `03-stdlib.md`**：前者是实测数字的单一家，已有"统一核心"表且内容
   仍准确；后者由 `gen_stdlib_doc.py` 生成，本次无 `std/` 改动，`--check` 仍通过。

## 5. 复现命令

```bash
cd /root/Quelmara/wt-langdoc
python3 tools/dev/check_docs.py                       # 文档门禁

# 用本树源码冷编一个 qlmc（基线编译器任意可用版本）
/tmp/s2/p_new2 build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/langdoc/qlmc_cur
chmod +x /tmp/langdoc/qlmc_cur
python3 tests/unified_core_test.py --qlmc /tmp/langdoc/qlmc_cur

# 形状探针：fns=2 表示被提升，fns=1 表示按普通 for
cat > /tmp/x.qma <<'EOF'
fn main() {
    let mut acc = 7
    for i in 0..2000000 { acc = acc + i }
    print(acc)
}
EOF
/tmp/langdoc/qlmc_cur dump /tmp/x.qma                        # fns=2
/tmp/langdoc/qlmc_cur dump /tmp/x.qma --serial               # fns=1
/tmp/langdoc/qlmc_cur dump /tmp/x.qma --target arm64         # fns=1
```

## 6. 提交

- 分支 `langdoc`（基线 `cdac440`），提交见下（`docs/02-language.md` + 本报告）。
- 未 push；未动主树、其它 `wt-*` 工作树与 `VERSION`。
