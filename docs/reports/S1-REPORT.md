# S1 轨道交付（第二轮）：统一核心候选 A —— 普通 `for` 归约自动提升为 parfor

> 工作树 `wt-s1auto`，分支 `s1auto`，基于 `acb0516`。
> 提交：`7b747f3`（实现）、`f37bd1d`（负向夹具 + CASES 注册）。
> 冷编产物 `/tmp/s1/qlmc_new`（md5 `5454d259997a8d18085f07d0b098b13c`，1482874 B），
> 由基线 `/tmp/sub_c.exe` 编**本提交里的源码**得到（源码 md5 `dac2efcf…`）。
> 未改 `VERSION` / stage-0 的 VERSION，未 push，未动其它工作树。

## 1. 改法（全在 qlmc 前端，解析期，不改运行库）

| # | 位置（本提交行号） | 改动 |
|---|---|---|
| 1 | `_make_reduction` @4732 | 从显式 `parfor` 分支**原样抽出**的 worker 合成函数；显式 parfor 现在 `return _make_reduction(...)`，自动提升走**同一条路径**（同一 AST 形状、同一 lowering、同一 spawn/join 运行库） |
| 2 | `_pure_index` @4786 | 纯度白名单：只接受 iv / `E_NUM` 且 `ty==TY_INT` / `+ - * & \| ^` 的递归组合；其它节点一律 false |
| 3 | `AUTO_MIN_SPAN = 1048576` @4799 | 2^20 阈值 |
| 4 | `_auto_reduction` @4808 | 只做**语法字面量判定**（不依赖类型推断）：`let mut acc = <整数字面量>`（`n==1` 且 `slot==0`，即 mut、无注解）紧跟 `for i in <整数字面量>..<整数字面量>`，`hi>=lo` 且 `hi-lo>=2^20`；体是**单条** `acc = acc + expr`（`nx==-1`），expr 过 `_pure_index`。`_serial_mode()` 或 `_cur_arch()!=ARCH_X64` 直接返回原节点 |
| 5 | `_block` @4846 | `let id = _auto_reduction(p, prev, _stmt(p, pos))` |

**为什么解析期就能读到正确开关**：`main` 里 `_set_target/_set_arch` 与
`_scan_cli_flags` 都在 `_read_text` 之前（`qlmc.qma:38517/38550`），
所以 `_serial_mode()` / `_cur_arch()` 在 parse 期已是真值（本轮 dump 实测）。

**为什么提升后语义正确**：`_make_reduction` 的 worker 签名是
`(lo,hi)->int`，worker 内用自己的累加器从 0 累加；父函数 lowering 里
`OP_ADD av0, av0, selfr`（`qlmc.qma:12694`）把分块结果**加回**用户原有的
`let mut acc = 7`，所以初值保留。体表达式只依赖 iv ⇒ 每一项独立，加法在
模 2^64 下可交换/结合，分块求和与串行逐位相同；`+ - * & | ^` 均满足。

## 2. 验收逐条（全部实测）

### 2.1 自动测试

```bash
$ python3 tests/unified_core_test.py --qlmc /tmp/s1/qlmc_new
PASS elf ordinary default clone calls=23
PASS elf explicit default clone calls=23
PASS elf spawn default clone calls=1
PASS elf effect default clone calls=0
PASS elf small default clone calls=0
PASS win ordinary default
...
PASS elf ordinary --serial clone calls=0   （其余 --serial 同）
0/20 failed
```

`clone calls` 是 `clone+clone3` 行数；默认侧 `>=1` 成功 clone、`--serial`
侧 0 行。数目随 `cores()` 浮动（23–30），判据只看 >0 / ==0。

### 2.2 手动 strace（elf，`strace -f -e trace=clone,clone3`）

```
ordinary def  clones=29  stdout=2666664666667000007
ordinary ser  clones=0   stdout=2666664666667000007
effect   def  clones=0   stdout=1000000,2666664666667000007
effect   ser  clones=0   stdout=1000000,2666664666667000007
small    def  clones=0   stdout=499503
small    ser  clones=0   stdout=499503
explicit def  clones=24  stdout=2666664666667000007
explicit ser  clones=0   stdout=2666664666667000007
spawn    def  clones=1   stdout=144
spawn    ser  clones=0   stdout=144
```

`--target win`：ordinary 默认与 `--serial` 在 wine 下 stdout 同为
`2666664666667000007`、rc=0（unified_core_test 的 win 四格全 PASS）。

### 2.3 负向判据（`qlmc dump` 看 fns；提升会多一个 worker）

```
ordinary []              -> 2 fns   # 默认 x86-64：提升
ordinary [--serial]      -> 1 fns
ordinary [--target arm64]-> 1 fns
small    default         -> 1 fns   # span=1000 < 2^20：不提升
effect   default         -> 1 fns   # 体里有 if+print：不提升
```

### 2.4 不匹配产物逐字节不变

同一批源码分别用 **HEAD 未改源码编出的对照编译器**（`/tmp/s1/qlmc_head`，
md5 `6405390a…`）与本次 `/tmp/s1/qlmc_new` 编译后逐字节 `cmp`：

```
tests/*.qma + tests/*/*.qma + examples/*.qma（不含 unified_core）
  elf: {'same': 300, 'different': 0, 'skip_same_rc': 182}
  win: {'same': 317, 'different': 0, 'skip_same_rc': 165}
std/*.qma（-lib）: {'same': 63, 'different': 0, 'skip_same_rc': 15, 'total': 78}
```

与任务书指定的基线 `/tmp/sub_c.exe`（`3847c17a…`）直接比：

```bash
CMP-SAME examples/fib.qma --target elf
CMP-SAME examples/fib.qma --target win
CMP-SAME tests/selfhost/s1_basics.qma --target elf
CMP-SAME tests/selfhost/s1_basics.qma --target win
```

全夹具 vs 基线：`{'same': 300, 'different': 4, 'skip_same_rc': 178}`；4 条
全是 `tests/bad/*` 的 **rc** 差异，且 **HEAD 对照编译器也 rc=2** —— 那是
HEAD 已合入的 v5.55/S2 诊断（int==str、parfor 归约形状）比旧基线二进制新，
**不是本轮引入**（对照编译器为证）。

显式/非候选夹具与 HEAD 对照逐字节相同（elf+win、def+serial）：

```
explicit/effect/spawn/small: 全部 SAME
ordinary: 仅 default 两条 DIFF（这是本任务要的提升），--serial 两条 SAME
```

### 2.5 与 stage-0 差分（注册的 5 条夹具，PE + wine）

`ordinary explicit spawn effect small` 五条：stage-0 与本次 qlmc 的
`stdout + rc` 逐位相同（ordinary 是"stage-0 串行 vs qlmc 并行"的 P1 对照）。

## 3. 冷编 + 不动点

```bash
$ /tmp/sub_c.exe build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/s1/qlmc_new
[qlmc] ... (1482874 字节)  编译 3362816 us  后端 2310196 us  -j4
$ /tmp/s1/qlmc_new build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/s1/qlmc_q2
$ /tmp/s1/qlmc_q2   build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/s1/qlmc_q3
$ cmp qlmc_new qlmc_q2 && cmp qlmc_q2 qlmc_q3
5454d259997a8d18085f07d0b098b13c  qlmc_new
5454d259997a8d18085f07d0b098b13c  qlmc_q2
5454d259997a8d18085f07d0b098b13c  qlmc_q3
```

编译器源码自身未被提升（`dump bootstrap/qlmc/qlmc.qma`：fns 1025 / nodes
132295，与 HEAD 完全一致），所以这是纯前端开关的定点点，不是"自噬"。

## 4. 边界 / 未做（如实）

1. **文档里的"运行期 span 守卫"未实现，也不需要**：本轮按任务书要求只接受
   字面量上下界，span 在编译期即可判定 —— 小于阈值直接不合成 worker（产物
   与基线逐字节相同，比运行期守卫更强）。非字面量下界/上界的循环一律不提升。
2. **循环变量的既有作用域缺陷未修**：qlmc 的 `vmap` 不随块弹出，串行 `for`
   的循环变量在循环后仍可读（stage-0 会拒绝/按块作用域）。提升版按块作用域
   （与 stage-0 一致），例如 `let mut i=5; ...; for i in ...; print(i)` 提升版
   打 5（stage-0 也是 5），`--serial` 仍打 2000000（qlmc 既有 bug）。该形状
   不在验收夹具里；修它属于降低期作用域改造，未纳入本任务。
3. **全量 `tests/qlmc_test.py` 未跑**（用例多、耗时长）。替代证据：5 条夹具的
   stage-0 差分、300/317 条全夹具逐字节回归、`tests/unified_core_test.py`
   20/20、`tests/single_core/` 默认/`--serial` 行为与上一轮一致。
4. **`@serial` 函数级属性 / `Quelmara.toml` 的 `multicore=false`** 仍未接
   （不在本轮任务书里；只有 CLI `--serial`）。
5. **`--target arm64` 只验证"不提升"**（dump fns=1）；A64 产品构建仍被既有
   第二道闸拒绝，A64 发射器本身仍是 toy 子集，不在本轮范围。

## 5. 复现命令

```bash
cd /root/Quelmara/wt-s1auto
/tmp/sub_c.exe build bootstrap/qlmc/qlmc.qma --target elf -o /tmp/s1/qlmc_new
chmod +x /tmp/s1/qlmc_new
python3 tests/unified_core_test.py --qlmc /tmp/s1/qlmc_new
```
