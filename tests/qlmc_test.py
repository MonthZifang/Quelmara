#!/usr/bin/env python3
"""qlmc_test.py —— stage-1 编译器（`bootstrap/qlmc/qlmc.qma`）的差分回归

做法：同一份源码**分别**用 stage-0（`tools/stage0/qlm_cli.py`）和 qlmc 编译，
跑两个 exe，比较 **stdout + 退出码 + stderr（归一化后）**。这是唯一有说服力的
判据——"能编出一个 exe"很容易，"和既有编译器行为一致"才是真的对。

**v4.300：加入 stderr 诊断判据**（v4.299 审计发现的结构性盲区：所有差分门禁
只比 stdout+rc，5 条诊断分叉一直在门禁里但看不见）。比较分三步：
① 原始字节全等 → ② 归一化后全等（规则集中在 `tests/qlm_diag_norm.py`：
路径 / 十六进制 / 十进制数 / wine 噪声行）→ ③ 仍不等则查 `KNOWN_DIAG_DIFF`。
**平台差异不进这个判据**；`KNOWN_DIAG_DIFF` 只登记"确实是两个编译器的行为分叉、
但本版不修"的条目，且是**棘轮**（不再分叉就必须删条目，否则门禁报红）。

覆盖的用例都只用子集 S1（见 `docs/05-toolchain.md` §1.11）：
  examples/fib.qma            递归 + if + 比较
  examples/loop_sum.qma       while + 可变局部 + * % + 2 亿次循环
  tests/selfhost/s1_basics.qma  算术/比较/逻辑/else/递归/字符串/exit 的混合

另加两条结构断言：产物必须是合法 PE（MZ/PE32+/AMD64），且必须比源码小
（"几 KB 的东西"这条口径）。

用法：
  python tests/qlmc_test.py            # 全部用例
  python tests/qlmc_test.py --time     # 额外报 qlmc 的进程内编译耗时
"""
import argparse
import os
import re
import shutil
import struct
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable

# v4.300：诊断归一化（路径/hex/十进制/wine 噪声）+ 比较。规则集中在
# `tests/qlm_diag_norm.py`，门禁与审计脚本共用同一份实现。
sys.path.insert(0, os.path.join(ROOT, "tests"))
import sp_run  # noqa: E402  —— 统一有界子进程执行器（超时 → 整组 SIGKILL；见 tests/sp_run.py）
from qlm_diag_norm import compare_diag, normalize_diag, strip_noise_lines  # noqa: E402
# v5.28（BACKLOG B009）：stdout 的**带日期 ISO 时间戳**归一化。只抹墙钟，
# 不抹普通数字/路径（见 `tests/qlm_stdout_norm.py` 头的边界说明）。
from qlm_stdout_norm import compare_stdout  # noqa: E402

# Linux 上跑 qlmc 产出的 PE **必须显式走 wine**：binfmt_misc 的 `MZ`
# handler 会把 argv[0] 重复塞进去，qlmc 于是把 `build` 当成源文件名，
# 报"打不开源文件 build"（v3.63 实测，与 tools/dev/qlmc_coverage.py 同因）。
# v4.300：stderr 判据的测试运行环境。
# wine 的调试诊断（`err:winediag:` / `wine:` / XDG_RUNTIME_DIR 噪声）会写进
# 子进程 stderr，且**两侧线程号不同**——那不是被测程序的输出。显式关掉
# （与 `qlmc_coverage.py` / `elf_diff.py` 同口径），再由 `qlm_diag_norm.py`
# 兜底归一化；Windows 原生运行不需要。
_RUN_ENV = dict(os.environ, WINEDEBUG="-all") if os.name != "nt" else None


def _exe_runner(exe):
    if os.name == "nt":
        return [exe]
    wine = shutil.which("wine")
    if wine is None:
        raise SystemExit("FAIL：Linux 上需要 wine 才能执行 qlmc 产出的 PE")
    return [wine, exe]
CLI = os.path.join(ROOT, "tools", "stage0", "qlm_cli.py")
QLMC = os.path.join(ROOT, "build", "qlmc.exe")
SRC_QLMC = os.path.join(ROOT, "bootstrap", "qlmc", "qlmc.qma")
BUILD = os.path.join(ROOT, "build")

# v5.7：**回调夹具 stdout 的大整数门禁**。
#
# 回调夹具的判据只允许"语义值"（0/1/123/456/789 这种）。句柄号、指针、
# 未初始化堆内存的特征都是**大整数**；真 Windows 上 `TimerOrWaitFired` 的
# 高 56 位未定义，s113/s114 曾把整个 RDX 原样打印成 11696336896 /
# 11701381633 —— wine 上高位数碰巧是 0，所以本机三次全绿、CI 才红。
# 这条门禁不看"期望值写没写对"，只看 stdout 里有没有大整数：夹具一写错
# （窄形参写错 / 漏初始化 / 读错槽）就立刻红，不再等某台机器的寄存器残值。
CB_STDOUT_MAX_ABS = 1024
_CB_STDOUT_INT_RE = re.compile(rb"-?\d+")


def cb_stdout_big_ints(out):
    """回调夹具 stdout 里绝对值 > CB_STDOUT_MAX_ABS 的整数。

    用绝对值而不是只抓正数：未定义位若被符号扩展，会打印成同样大的负数。
    """
    vals = [int(m.group()) for m in _CB_STDOUT_INT_RE.finditer(out)]
    return [v for v in vals if abs(v) > CB_STDOUT_MAX_ABS]


# v5.67（DEFECTS-ROUND3 D3）：**"运行超时"必须是硬 FAIL，而且要说清预算**。
#
# 修前本文件 6 处「跑产物」的块是这个形状：
#
#     try:
#         rr = sp_run.run([...], capture_output=True, env=_RUN_ENV, timeout=60)
#     except subprocess.TimeoutExpired:
#         bad("... 运行超时"); continue
#     if getattr(rr, "timed_out", False):
#         bad("... 运行超时"); continue
#
# 那个 `except` 是**死代码**：`sp_run.run`（v5.66 起的统一有界执行器）在超时
# 路径上自己捕获 `TimeoutExpired`、杀整个进程组、合成 `returncode=124` +
# `result.timed_out=True` **返回**，从不向外抛（`tests/sp_run.py` 的模块
# 文档就是这么写的）。所以真正起作用的只有下面那条 `timed_out` 检查。
#
# 为什么还要收口：
#   ① `getattr(rr, "timed_out", False)` 的默认值是 False —— 只要执行器换了实现
#      或被 monkeypatch，超时就会被**后续的 `rr.returncode == 0 and rr.stdout
#      == WANT` 比较吞掉**（进程被 SIGKILL 后 stdout 是空的）。
#   ② 修前的诊断只说"运行超时"，看不出是 60 s 的夹具预算被吃满、还是执行器
#      600 s 兜底触发 —— 这两种情况的排查方向完全不同（前者是真挂死/死循环，
#      后者多半是这台机器负载太高）。真实一击：v5.67 的发布门禁里
#      `slice_f64_cmp（win）` 单跑 5 次 × 20 轮全部 rc=0 / 45 B，而全量跑时
#      报过一次"运行超时" —— 没有预算秒数就分不清是哪一类。
#
# `run_timed()` 只做两件事，**不改任何判据**：
#   * 兼容标准库语义（万一天真的抛 `TimeoutExpired` 也能收口成同形结果）；
#   * 保证返回值一定带 `.timed_out`（False 也显式带上）+ `.timeout_s`。

def run_timed(cmd, timeout=60, **kw):
    """跑一条命令并保证 `timed_out` / `timeout_s` 一定存在（超时=硬 FAIL）。"""
    # 不在外面套 `except subprocess.TimeoutExpired`：sp_run.run 契约上是**从不抛**
    # （超时返回 rc=124 + timed_out=True），外面再套一层就是死代码 —— 而这层死代码
    # 恰是 v5.67 门禁里那条"运行超时"没被看穿的同一类问题
    # （`tools/dev/check_sp_timeout.py` 会把这种套法判红）。
    rr = sp_run.run(cmd, timeout=timeout, **kw)
    if not hasattr(rr, "timed_out"):
        rr.timed_out = False
    if getattr(rr, "timeout_s", None) is None:
        rr.timeout_s = timeout
    return rr


def timed_out_msg(tag, rr):
    """超时项的统一诊断正文：点名夹具 + 预算秒数 + 明确"这是 FAIL"。

    区分"真的算错"与"根本没跑完"是排查方向的分水岭：本机负载高时 `wine`
    单次调用可能被调度拖几十秒，与语义错误必须分开报（不许混成一条 FAIL）。
    """
    return (f"{tag}：运行超时（{getattr(rr, 'timeout_s', '?')} s 预算内没有退出，"
            f"rc={getattr(rr, 'returncode', '?')}）—— 超时判 FAIL，不是 PASS/SKIP")


# v4.123：这里曾经有一个 EXPECTED_OUTPUTS 逃生口，用来把 `unsigned_scope`
# 的期望值钉成手写的 C 语义——因为 stage-0 当时在那种控制流形状上算错。
# 那是**拿测试绕过被测 bug**：只要被测编译器一直错，测试就一直绿。
# stage-0 的非负传播 soundness 已在 v4.123 修好（见 `docs/04-compiler.md`
# 「非负值域跟踪的 soundness」），逃生口随之删除：两个编译器必须逐字节一致。

CASES = [
    ("fib", "examples/fib.qma"),
    # v5.59（task-48）：递归调用开销专项 —— 同形双调用递归 + 调用计数/深度 +
    # 无 defer/有 defer 两种 `return <变量>` 出口。锁住"返回值不被 pin 后仍然
    # 正确"，以及深栈不因序言改动提前爆栈（deep_count(2000) 走真栈帧）。
    ("call_overhead", "tests/call_overhead.qma"),
    # v5.60（M20）：自递归单层内联专项 —— fib 同形双调用递归（两处各展开
    # 一层）/ 单处自递归 + 位运算 / 多返回 / 嵌套在实参里的递归 / 含 while
    # 与含 defer 的递归反例（形状闸拒绝，保持 OP_CALL）/ 深栈 1500。
    ("rec_inline", "tests/rec_inline.qma"),
    # v5.62（M20b）：二层自递归内联专项 —— 三处自调用（预算 6 在途中用完，
    # 部分展开的混合体）/ 两处自调用 + 局部变量 + if 改写返回值 / 单处
    # 非尾自递归深栈 1200。展开层数不进 stdout，本夹具钉的是第二层合并
    # 标签 / 结果 vreg / 形参拷贝的语义（差分判据 stage-0 vs qlmc）。
    ("rec_inline2", "tests/rec_inline2.qma"),
    # v5.65（task-16）：二叉加法自递归（fib 形）累加器循环化专项。
    # 正向：`if n<K {return n}` + `f(n-c)+f(n-c-1)` 七种形状（`<`/`<=` 基、
    # 操作数交换、c=2、c=3、K=0、K=7）与 n=0/1/2/K±1 边界 + fib(30) 大值；
    # 反向：16 个必须被形状闸拒掉的形态（三路自递归 / 多语句 / base 非 n /
    # 条件反向 / 非常数减数 / 非相邻减数 / 两形参 / f64 / 尾部单自调用 /
    # 多 return / then 两条语句 / 调别的函数 / 嵌套减法）—— 反向夹具默认
    # 产物必须与 `--no-binrec`、并与基线编译器逐字节相同。
    # 逐字节/形状/三端判据由 `tests/binrec_ab_test.py` 判（这里管语义差分）。
    ("binrec_pos", "tests/binrec_pos.qma"),
    ("binrec_neg", "tests/binrec_neg.qma"),
    # v5.66（task-21）：嵌套循环多写归纳变量的非负性 / 有符号取模边界。
    # pos = 外层循环体内的入口定义 + 4 处非负写（b23 形状）+ AVXM 回拷
    # 循环（动态推进写 c=c+blocks 两遍，`_nn_step_nonneg` 的判据）；
    # neg = 负写入 / 负初值 / 两写路径入口在回边内（必须保持有符号模，
    # 修前若误走 `& 3` 会打 72 15 而不是 48 7）。两侧都按 stage-0 差分。
    ("nn_nested_ivar_pos", "tests/nn_nested_ivar_pos.qma"),
    ("nn_nested_ivar_neg", "tests/nn_nested_ivar_neg.qma"),
    ("loop_sum", "examples/loop_sum.qma"),
    ("s1_basics", "tests/selfhost/s1_basics.qma"),
    ("s2_str", "tests/selfhost/s2_str.qma"),
    ("s2_const", "tests/selfhost/s2_const.qma"),
    ("s2_assert", "tests/selfhost/s2_assert.qma"),
    ("s3_manyfns", "tests/selfhost/s3_manyfns.qma"),
    ("s4_agg", "tests/selfhost/s4_agg.qma"),
    ("s5_enum", "tests/selfhost/s5_enum.qma"),
    ("s6_vec", "tests/selfhost/s6_vec.qma"),
    ("s7_aggfn", "tests/selfhost/s7_aggfn.qma"),
    ("s8_map", "tests/selfhost/s8_map.qma"),
    ("s9_slice", "tests/selfhost/s9_slice.qma"),
    ("s10_defer", "tests/selfhost/s10_defer.qma"),
    ("s11_import", "tests/selfhost/s11_import.qma"),
    ("s12_ffi", "tests/selfhost/s12_ffi.qma"),
    ("s13_closure", "tests/selfhost/s13_closure.qma"),
    ("s14_vecgrow", "tests/selfhost/s14_vecgrow.qma"),
    ("s15_bitops", "tests/selfhost/s15_bitops.qma"),
    ("s16_stackargs", "tests/selfhost/s16_stackargs.qma"),
    ("s17_constexpr", "tests/selfhost/s17_constexpr.qma"),
    ("s18_vecagg", "tests/selfhost/s18_vecagg.qma"),
    ("s19_spawn", "tests/selfhost/s19_spawn.qma"),
    ("s20_mem", "tests/selfhost/s20_mem.qma"),
    ("s21_f64", "tests/selfhost/s21_f64.qma"),
    ("s22_f64print", "tests/selfhost/s22_f64print.qma"),
    ("s23_map_grow", "tests/selfhost/s23_map_grow.qma"),
    ("s24_varreg", "tests/selfhost/s24_varreg.qma"),
    ("s25_divmod", "tests/selfhost/s25_divmod.qma"),
    ("s26_alias", "tests/selfhost/s26_alias.qma"),
    ("s27_modind", "tests/selfhost/s27_modind.qma"),
    ("s28_compound", "tests/selfhost/s28_compound.qma"),
    # v3.50：字符串 const / 位运算复合赋值 / for k in vec。
    # **必须是差分用例**（stage-0 与 qlmc 各编一次、输出逐字节比较）：
    # 这三项都改的是语义，光"能编过"说明不了算得对 —— 尤其
    # `S_FOREACH` 第一版编号与 `S_BREAK` 撞车时，代码能编出来但
    # break 被当集合求值，只有差分能抓住。
    ("s29_syntax", "tests/t194_qlmc_syntax.qma"),
    # v3.51：`len()` 的机器码在 R12 上崩（`_len_of` 缺 SIB 字节）。
    # **这条必须是差分用例**：bug 只在寄存器分配把 LEN 的结果分到 r12
    # 时出现，光"能编过"完全看不出来 —— stage-0 一直是对的。
    ("s30_strlen", "tests/t195_qlmc_strlen.qma"),
    # v3.52：跨模块 const + str 切片。
    # **必须是差分用例**：str 切片返回的是**新串**（不是视图），
    # 长度头 / NUL / ABI 必须对 —— 否则下游 len() 与拼接会读到原串的
    # 长度，那是静默错而不是崩，光"能编过"完全看不出来。
    ("s31_strslice", "tests/t196_qlmc_strslice.qma"),
    # v3.53：thread_start（真 OS 线程，不受 multicore 降级影响）。
    # **必须是差分用例**：arg 传递、句柄有效性、多线程并发累加不丢更新
    # 都要逐字节对上 —— 尤其 bits=15 这条，任一线程没跑或 arg 传错就少一位。
    ("s32_thread", "tests/t197_qlmc_thread.qma"),
    # v3.55：for k in map + map.del。
    # **必须是差分用例**：map 遍历顺序未定义，但"集合内容"必须一致；
    # del 尤其危险 —— 直接清 0 会切断探测链，排在后面的键静默找不到
    # （v3.55 第一版就是这样：has(3) 返回 false、get(3) 返回 0，
    # 数据没丢但找不到）。只有逐行对比 stage-0 才能抓住。
    ("s33_mapiter", "tests/t199_qlmc_mapiter.qma"),
    # v3.57：`map[K]V.new()` 省略容量（默认 16）。
    # stage-0 一直允许省略（"cap 须 2 的幂，省略默认 16"），qlmc 以前强制
    # 要求 —— `std/session` 的 `map[str]str.new()` 因此编不过。
    ("s34_mapnew", "tests/t201_qlmc_mapnew.qma"),
    # v3.58：SIMD（XMM）基础四件 load/store/mov/pxor。
    # **必须是差分用例**：SIMD 指令编码错了只会静默算错或崩，
    # 光"能编过"完全说明不了问题 —— 尤其要验 b7/b8/b15 这三个跨 64 位
    # 边界的字节，只看 b0 的话"只搬了低 64 位"也会通过。
    ("s35_simd", "tests/t202_qlmc_simd.qma"),
    # v3.59：AES-NI / PCLMULQDQ / SSSE3 / SSE 立即数移位（14 个内建）。
    # **必须是差分用例**：SIMD 编码错了只静默算错 —— 比如 pshufb 的 map
    # 写成 0F 3A 而不是 0F 38 就完全是另一条指令，pclmulqdq 少发 imm8
    # 后面的字节会被当指令。本夹具对每条指令都做已知答案的数值验证。
    ("s36_aes", "tests/t203_qlmc_aes.qma"),
    # v3.61：**跨模块 struct**（收 §7.40）。导入方在自己的函数签名里直接用
    # 被导入模块声明的 struct。修法不是"补类型系统"，而是 import 图的
    # 拓扑排序 —— 被依赖的模块先 parse。**必须是差分用例**：字段偏移错位
    # 是静默的（不崩不报错、算出来是错的），光"能编过"说明不了任何事。
    ("s37_crossmod", "tests/selfhost/s37_crossmod.qma"),
    # v3.62：**模块作用域**（收 §7.43）。两个模块各自声明同名但签名/布局
    # 不同的私有函数与 struct，调用点必须绑到本模块那个。
    # **必须是差分用例**：`_fail` 有两种签名、`_Ck` 有两种布局，绑错是
    # 静默错编（字段偏移错位、str 当 int 传），不崩不报错只是结果错。
    ("s38_modscope", "tests/selfhost/s38_modscope.qma"),
    # v3.71：**vec[vec[T]]**（收 §7.18）。类型码从"加法"改成"类型表下标"，
    # 嵌套不再进位撞 TY_MAP。**必须是差分用例**：老写法下 vec[vec[str]]
    # = 0x10002 落进 TY_MAP 区间，`_lower_method` 把它当 map 处理 ——
    # 不崩、不报错、只是走错分支，只有逐字节差分能抓。
    ("s39_nestedvec", "tests/selfhost/s39_nestedvec.qma"),
    # v3.73：**泛型单态化**（收 §7.44）。同一模板两个类型实参（int/f64）、
    # 约束形态 `[T: Ord]`、从 `vec[T]` 形参推元素类型、特化副本间互相调用。
    # **必须是差分用例**：展开走"记 token 区间 -> 推类型 -> 重新 parse ->
    # 改写调用点"四步，任一步错都是静默错编（0 个函数 / 名字没换 /
    # 调用点没改写 / 类型绑错）。只有逐字节差分能抓。
    ("s40_generic", "tests/selfhost/s40_generic.qma"),
    # v3.75：**第 5 个及以后位置的 f64 形参**（收 §7.33）。Win64 前 4 个整型
    # 实参走寄存器、第 5 个起上栈；f64 住 XMM。以前分配器只在"区间内无调用"
    # 时才给 f64 分 XMM，于是 CALL 的返回值（区间必然含那次调用）被分到通用
    # 寄存器，一路按 int 语义搬运 —— 七参函数的第 6 个 f64 形参读出来是 0。
    # **必须是差分用例**：不崩、不报错，只是数值不对，只有逐字节比对能抓。
    ("s41_f64stk", "tests/selfhost/s41_f64stk.qma"),
    # v5.60+（收 07-gaps §7.6 stage-0 侧）：**聚合 == / != 走结构比较**。
    # qlmc v3.78 起 struct/enum 就是结构比较；stage-0 此前比帧槽地址 ——
    # `P { x: 1 } == P { x: 1 }` 恒 false，不崩不报错只是答案错。本轮 stage-0
    # 按同口径收口（同类型 struct/enum、同长度同元素类别的定长数组、切片；
    # 表达式 arith 与条件 branch 两条路径都接），夹具同时补上数组/切片/
    # 无载荷枚举重复构造。**必须是差分用例**：静默错值只有逐字节比对能抓
    # （原先它只是 qlmc 单侧 assert，stage-0 的错误答案没人看）。
    ("s42_aggeq", "tests/selfhost/s42_aggeq.qma"),
    # v5.61（收 07-gaps §7.6b）：**聚合字面量缺省字段零初始化**。
    # qlmc 的 `_lower_into_agg` 修前只写"给出的字段"、无载荷 enum 只写 tag；
    # 帧槽由 `_st_units` 单调分配、**不保证为零** —— PE 上实测
    # `Q { a: 7 }` 的缺省字段读到栈垃圾（8064 / 639），v3.78 起的结构比较
    # （`RT_MEMCMP` 整块）于是为 false。本夹具先在 main 里构造一批聚合把
    # 帧槽垫高（干净栈上缺陷不显形），再构造部分字段字面量 / 无载荷 enum，
    # assert 缺省字段读回 0 且 `==` 为 true。**必须是差分用例**：静默错值
    # 只有逐字节比对能抓（stage-0 侧 2026-12-15 已按同一语义显式清零）。
    ("aggeq_defaults", "tests/aggeq_defaults.qma"),
    # v3.79：**比较 / 逻辑结果一律按 bool 打印**（收 §7.22）。
    # stage-0 曾经自己就不一致：编译期可折叠的比较折成 int（打 1），
    # 运行期的比较是 bool（打 true）。qlmc 为了对齐选了 int 口径 ——
    # 那是把一个不一致固化进契约。本版两边都修成 bool。
    # **必须是差分用例**：同一表达式形态的两种求值路径（折叠 / 运行期）
    # 必须给出同一种输出，只有逐字节比对能抓。
    ("s43_boolprint", "tests/selfhost/s43_boolprint.qma"),
    # v3.80：**第 7 个及以后实参走栈，顺序必须"先存栈、后摆寄存器"**（收 §7.8）。
    # stage-0 原来先搬前 6 个到 ARG_REGS 再存栈实参，而栈实参可能正住在
    # ARG_REGS 里 —— 被覆盖后读到别人的值。症状是"7 参 + 第 7 个是 str +
    # 调两次"直接 page fault。**必须是差分用例**：单次调用看不出来。
    ("s44_wideargs", "tests/selfhost/s44_wideargs.qma"),
    # v3.81：**AES 直接写在 main 里**（复核 §7.4 / §7.5）。
    # 原记录说这个形状会误编译（FIPS-197 向量最后一个字节丢），产品路径
    # 因为包了一层所以没事。v3.81 复核发现当前不复现 —— 把原复现件
    # （`build/_aes_sw.qma`，一直没入库）固化成正向差分夹具：
    # 直接调用 / 包一层 / 高寄存器压力三种形态都必须给出标准答案。
    # **必须是差分用例**：这类"少写一个字节"的缺陷不崩不报错，只有逐字节比对能抓。
    ("s45_aesmain", "tests/selfhost/s45_aesmain.qma"),
    # v3.82：**容器的元素/值类型不能丢**（收 §7.28）。
    # stage-0 有三处把元素类型弄丢后按 int/str 硬解释：`vec[f64]` / `map[K]f64`
    # 的元素、`len(map)` 在"同函数两张 map"/"同文件多个带 map 的函数"时。
    # 症状是**编得出、跑得完、答案错**（比编不过更麻烦）。
    ("s46_containerelem", "tests/selfhost/s46_containerelem.qma"),
    # v3.87：**标志位循环的语义**（收 §7.47）。
    # `while go == 1 && p < n` + 体内 `if/else` 改 `go` + 体内 `s[p]` ——
    # 三要素同时出现时曾观察到 qlmc 只跑一轮（stage-0 打 3、qlmc 打 1）。
    # 定位结论：**不是源码缺陷，是本地 `build/qlmc.exe` 陈旧** —— 那个二进制
    # 是 14:05 用一次已完全回退的 `_opt_flag_loop` 实验编出来的，而该 pass
    # 从未进入任何提交（`git log -S_opt_flag_loop` 为空）。从 HEAD 干净重建
    # 的 qlmc 对 12 行输出与 stage-0 逐字节一致。
    # 夹具保留作**回归**：它同时钉住 6 种标志位循环形态，任何"把 go = 0
    # 当 break"的优化都会在这里翻红。
    ("s47_flagloop", "tests/selfhost/s47_flagloop.qma"),
    # v3.90：**归纳削减的条件减回绕**（`OP_CSUBNS`，无分支）。
    # `(i*C) % D` 会被归纳削减成"递增计数器 + 条件回绕"。回绕以前是
    # `cmp/jl/sub` 分支，v3.90 换成 `sub/cmovns` 无分支（stage-0 一直是这样）。
    #
    # 为什么 v2.88 的同类尝试失败而这次成功：v2.88 用纯算术
    # `t=v-D; m=t>>63; m&=D; v=t+m`，要**两个 IR 级临时值**，b1_int 的
    # 寄存器池挤不下，溢出到帧槽后慢 6.6×。`cmovns` 的暂存是发射器专用的
    # RAX（不参与分配），**IR 层一个临时值都不多要**。
    #
    # 这个夹具钉的是**回绕的边界**：v 恰好等于 D、D-1、D+1、2D-1 时都必须
    # 只减一次。减错一次是静默错值，只有逐字节比对能抓。
    ("s48_csub", "tests/selfhost/s48_csub.qma"),
    ("s49_memmove", "tests/selfhost/s49_memmove.qma"),
    # v3.91：**窄整数类型**（收 §7.46）。
    # qlmc 以前完全不认 `u8`/`u16`/`u32`/`i8`/`i16`/`i32`，报"未知类型 u8"。
    # 语义与 stage-0 一致：值按 64 位承载，**只在存储点截断**
    # （uN 零扩展、iN 符号扩展），表达式内部按 C 提升不截断。
    #
    # 这个夹具钉的是四类存储点 + 一条反例：
    #   * let 标注（`let a: u8 = 300` → 44）
    #   * 赋值（`f = f + 1` 在 u8 上回绕到 0）
    #   * 形参入口（调用方可以传任意 64 位值）
    #   * 返回值出口（`fn give_i8(x: int) -> i8`）
    #   * **表达式内部不截断**（`h + 100 == 300`，而 `let i: u8 = h + 100` 是 44）
    #
    # 最后一条最容易写错：截断必须发生在"写进声明了窄类型的槽"那一刻，
    # 不能在求值中途。stage-0 的 t49 就是逐个钉这个的。
    ("t49_width", "tests/t49_width.qma"),
    # v3.92：**窄值存储截断的全覆盖**（收 §7.46 剩下的存储点）。
    # v3.91 只接了 4 类存储点（let/赋值/形参/返回值），这一版补上另外 4 类：
    #   * struct 窄字段：字面量构造 / 字段赋值 / 复合赋值
    #   * enum 窄载荷：变体构造
    #   * vec 窄元素：push / set
    #   * 定长数组窄元素：字面量构造 / 下标赋值 / 形参入口
    #
    # **这个夹具在 v3.92 之前是跑不了的** —— 它用了 `and`（本语言只认 `&&`）
    # 和"数组字面量出现在表达式位置"两种写法，各撞一个缺口。而它里面的
    # `and` 更糟：stage-0 的 `parse_args` 缺"实参之间必须有逗号"的检查，
    # 于是 `assert(a and b, ...)` 被拆成三个实参、**后半条断言被静默丢弃**，
    # 一直显示"通过"。v3.92 修了 `parse_args`（现在 fail-fast），
    # 33 处这样的断言才第一次真正被验证。详见 docs/07-gaps.md §7.48。
    ("t85_narrowstore", "tests/t85_narrowstore.qma"),
    # Optimizer liveness: aliases/growth, call barriers, recursive and join values.
    ("temp_end_rebuild", "tests/s_temp_end_rebuild.qma"),
    # Positive power-of-two constant MOD versus a parameter-divisor idiv oracle.
    ("pow2_mod", "tests/s_pow2_mod.qma"),
    # Pure self-tail/additive recursion and conservative fallback semantics.
    ("tail_self", "tests/s_tail_self.qma"),
    # vec header-pointer load hoisting: growth/alias/call barriers, zero-trip
    # loops, pre-loop growth, and continue multi-backedge body coverage.
    ("load_hoist", "tests/s_load_hoist.qma"),
    # Conservative inlining of single-return pure-expression leaf functions:
    # param substitution, name-collision safety, non-inlineable fallbacks.
    ("inline", "tests/s_inline.qma"),
    # thread_start arg passing: block offset must match RT_SPAWN trampoline
    # (+32, not +24); per-thread distinct slots keep it deterministic.
    ("thread_arg", "tests/s_thread_arg.qma"),
    # General inlining (locals/loops/branches, trailing single return, leaf):
    # pow_mod shape, break/continue, name-collision skip, param-assign/defer/
    # multi-return/call fallbacks.
    ("inline_gen", "tests/s_inline_gen.qma"),
    # v5.64.1（task-15）：v4.118 循环体「每调用方 × 每被调」最多内联 1 处。
    # b33_startup 形状（同一调用方 4 个 while 体调用点）+ 带形参循环体 +
    # if 内嵌 while + break/continue；另配非循环叶子的负向控制。
    # 产物级判据见下方 INLINE-CAP 段（默认 vs --no-inline 的字节关系）。
    ("inline_multisite", "tests/inline_multisite.qma"),
    ("inline_multisite_neg", "tests/inline_multisite2.qma"),
    # v5.59 inline v1: multi-return-path merge / call chains / by-value param
    # copies; recursion, loops, aggregate returns and side-effecting callees must
    # stay out. `--no-inline` product must equal the old path byte-for-byte.
    ("inline_small", "tests/inline_small.qma"),
    # &T reference semantics (v4.120): pass-address, read/write through,
    # inc/addmul/loop-bump/two-ref-swap. stage-0 vs qlmc must match.
    ("ref", "tests/s_ref.qma"),
    # v4.122 non-negative range analysis → unsigned const div/mod. Negative
    # cases pin truncating-signed semantics so the unsigned fast path can't
    # misapply to negative operands; LCG loop-carried seed (b83 shape).
    ("unsigned_mod", "tests/s_unsigned_mod.qma"),
    # Loop-local nonnegative facts must not change signed operations outside
    # the loop or on paths that bypass initialization.
    ("unsigned_scope", "tests/s_unsigned_scope.qma"),
    # v4.123 soundness 回归：非负事实的四条泄漏路径（条件赋值 / 循环体 /
    # 负余数 / int64 回绕）必须与 C99 截断语义逐字节一致。
    ("nonneg_sound", "tests/s_nonneg_sound.qma"),
    # v4.132 counting-loop induction soundness: negative init/step, multiple
    # writes, address-taken ivar, loop-varying hi, huge hi, <= guard.
    ("loop_induct_sound", "tests/s_loop_induct_sound.qma"),
    # Fused scalar loads may reuse dying base/index registers, including
    # retained addresses, byte reads, aliases, growth and nested-loop values.
    ("load_endpoints", "tests/s_load_endpoints.qma"),
    # v4.172：**static_word 槽位不能撞泛型模板表**。
    # 泛型模板表占槽 SW_GT_BASE(8) + i*GT_STRIDE(4)（i = 0..11），
    # 即 8/12/16/.../52。v4.172 第一版把两个新开关放在 12/13 ——
    # 12 正好是第 1 个模板的起始槽，会覆盖它的 name id。
    # 这个夹具**用满 12 个模板**，任何越界都会让输出偏离 66。
    ("sw_slots", "tests/selfhost/s49_swslots.qma"),
    # v4.251：**f64 常量槽跨函数泄漏**（静默错误值）。`_fc_reset` 漏清
    # `C_F64K_N`，上一个函数登记的 `串 id → 帧槽号` 残留，同字面量命中
    # 旧槽号 —— 读成本函数的局部变量。夹具刻意让 4 个函数共用同一批
    # 字面量，基线在 11 行里错 8 行（且错值看着像正常浮点）。
    ("f64const_slot", "tests/selfhost/s66_f64const_slot.qma"),
    # v4.251：`f64.to_int()` 方法形式（stage-0 缺）+ 一元负号 f64
    # 的类型推断（qlmc 缺）。两条都是"另一侧能编、这一侧编不过"。
    ("f64_toint", "tests/selfhost/s65_f64_toint.qma"),
    # v4.252：`thread_start` 在 ELF 上缺原生实现（`_bi_thread_start`
    # 无条件发 CreateThread → 撞 v4.236 发射期门禁）。8 个线程各写自己
    # 独占的 16 字节槽（共享不相交、无竞赛），钉句柄/arg 传递/不串写/
    # 可重复调用四件事，逐字节可复现。
    ("thread_elf", "tests/selfhost/s67_thread_elf.qma"),
    # v5.66：thread_start 退出期回收协议的**反方向**判据 —— 长活线程
    # （用户函数不返回）不能被进程入口等待，否则 main 返回后进程退不出去。
    # 这条是差分用例：stage-0 也是"main 返回即杀线程"，两侧 stdout/rc
    # 必须一致；真回归表现为**超时**（qlmc_test 的子进程有超时）。
    # 缺陷正方向（main 不等 join 直接返回，旧编译器 ~1% 退出期 SIGSEGV）
    # 是统计判据，源码在 tests/tstart_teardown_test.py 里内联（不进 CASES：
    # stage-0 没修，放差分档会把它的既有缺陷变成随机红）。
    ("tstart_longrun", "tests/tstart_longrun.qma"),
    # v4.254：`file_size` 的 ELF 分叉。**这条夹具此前根本没进 CASES**
    # —— s51_fs 早在 v4.233 就存在，却一直没有被注册，于是它连同
    # `elf_diff.py` 的自动差分一起漏掉，两个缺陷（qlmc 无 ELF 分支 →
    # 编译期撞 IAT 门禁；stage-0 失败路径返回未初始化栈槽）全躲过门禁。
    #
    # 注册后自动进入 elf_diff.py（ELF 侧逐字节对拍）与 qlmc_test（PE 侧）。
    ("fs_builtins", "tests/selfhost/s51_fs.qma"),
    # ---- v4.256：补齐 13 个"只在 stage-0 轨道里跑"的夹具 ----
    #
    # 起因：`tools/dev/check_cases.py`（v4.256 新增的门禁）扫出 62 个可执行
    # 自举夹具里有 13 个**只被 `run_native_tests.sh` 引用**，而那个脚本走的是
    # **stage-0 native** —— 它们对 qlmc 是全盲区。
    #
    # 这个形状正是 v4.254（s51_fs 从未注册）与 v4.255（s57_parfor 只在
    # stage-0 脚本里）连着两版翻车的同一个根因。注册前已逐个实测
    # stage-0 vs qlmc 的 PE 产物：13/13 逐字节一致，所以这是一次**纯扩覆盖**
    # 的改动，不引入新的红；红了就说明有真分叉。
    #
    # 唯一不能进 CASES 的是 `s50_syscall`：`syscall()` 在 PE 上按设计
    # 编译期拒绝（`--target elf` 专属），它是 ELF 侧夹具，归 `elf_diff.py`
    # 与 `bootstrap_test.py` 管。
    ("rt_elf", "tests/selfhost/s52_rtelf.qma"),
    ("interp_str", "tests/selfhost/s53_interp.qma"),
    ("strcmp", "tests/selfhost/s54_strcmp.qma"),
    ("boolprint", "tests/selfhost/s55_boolprint.qma"),
    ("f64lit", "tests/selfhost/s56_f64lit.qma"),
    ("parfor", "tests/selfhost/s57_parfor.qma"),
    ("closure", "tests/selfhost/s58_closure.qma"),
    ("f64coerce", "tests/selfhost/s59_f64coerce.qma"),
    ("assert_fail", "tests/selfhost/s60_assert.qma"),
    ("str2int", "tests/selfhost/s61_str2int.qma"),
    ("optres", "tests/selfhost/s62_optres.qma"),
    ("strconst", "tests/selfhost/s63_strconst.qma"),
    ("boundsfail", "tests/selfhost/s64_boundsfail.qma"),
    # ---- v4.256：substr 越界 + to_int 边界 ----
    #
    # 七条夹具，**每条只钉一个失败**：越界/非法输入会 `exit(1)` 中断程序，
    # 两条放同一个文件的话第一条就退出了，第二条永远跑不到 —— 夹具会假绿。
    # 每条的前半段都是合法用例，用来确认新加的检查**没有误伤**正常输入。
    ("substr_oob", "tests/selfhost/s72_substr_oob.qma"),
    ("substr_neg_len", "tests/selfhost/s73_substr_neg_len.qma"),
    ("substr_neg_lo", "tests/selfhost/s74_substr_neg_lo.qma"),
    ("to_int_ok", "tests/selfhost/s75_to_int_ok.qma"),
    ("to_int_empty", "tests/selfhost/s76_to_int_empty.qma"),
    ("to_int_overflow", "tests/selfhost/s77_to_int_overflow.qma"),
    ("to_int_trailing", "tests/selfhost/s78_to_int_trailing.qma"),
    # v4.260：`fs_mkdir` 的**真失败**分支在 qlmc 的 PE 后端返回 0 而不是 -1。
    #
    # `GetFileAttributesA` 返回的是 DWORD（失败 = INVALID_FILE_ATTRIBUTES
    # = 0xFFFFFFFF）；Win64 下 32 位返回值只写 EAX，高 32 位不保证符号扩展，
    # 失败值落在 RAX 里是 0x00000000FFFFFFFF。`_bi_fs_mkdir` 直接拿它和
    # 64 位 -1 比 → 永远不等 → 真失败被当成"已存在"返回 0（静默错值）。
    #
    # 为什么此前没被发现：`s51_fs` 里 `fs_mkdir` 的两条断言全是成功/幂等
    # （`0 0`），真失败这条路径从 v4.233 起一直是零覆盖 —— 又一个
    # "夹具存在但只覆盖 happy path"。本夹具第一条断言就是它。
    ("fs_mkdir_fail", "tests/selfhost/s68_fs_mkdir_fail.qma"),
    # v4.258：f64 字面量**编译期**解析在大十进制标度上的两处缺陷。
    #   · k ≥ 19（10^k 溢出 int64）：静默错值（`1e-19` → `1.996094`）；
    #   · k ≥ 62：归一化循环恒真 → **编译期无限循环**（`1e-100` rc=124）。
    # 修法：k ≥ 19 走 base-2^32 大数逐位长除 + round-half-to-even（含次正规/
    # 下溢）。夹具**不打印 6 位精度的 print(x)**，而是逐位展开成
    # （符号, 尾数, 二进制指数）—— 否则低位 ULP 差异看不见。覆盖 k=19..61
    # 全档（含旧版"碰巧对"的 20/29/30/39/41/43/46/47/48/57，防再次碰巧）、
    # 无指数写法、带尾数、负值、16 位有效数字、次正规/下溢、以及
    # 1e-100 / 1e-300 / 64 个 0 这三条**曾经挂死**的字面量。
    ("f64lit_scale", "tests/selfhost/s70_f64lit_scale.qma"),
    # v4.259：**`map.get(缺键)` 必须 fail-fast**（收 D-4a）。
    # 改前：stage-0 是「诊断 + exit(1)」，qlmc 静默返回 0；map 值为 str 时
    # qlmc 返回的 NULL 还会被下游当指针解引用，PE page fault / ELF SIGSEGV。
    # 夹具把两个唯一失败点合并成一条：命中查询全在前，最后一行缺键 get
    # 是唯一 exit(1)（两编译器 stdout 逐字节相同 + rc 都是 1 才算过）。
    ("map_get_missing", "tests/selfhost/s79_map_get_missing.qma"),
    # v4.259：**`map.new(cap)` 只校验字面量**（收 D-4d 的"别做过头"那一半）。
    # 运行期容量表达式两侧都放行；字面量非 2 的幂的编译期拒绝在下面
    # 「map.new 容量字面量」段单独验（拒绝型用例不能进 CASES）。
    ("map_cap_runtime", "tests/selfhost/s80_map_cap_runtime.qma"),
    # v4.259：**int 键 0 必须与普通键平等**（收 D-4b）。
    # 改前 qlmc 用「键 == 0」当空槽哨兵：len 报 1、has(0)=false、get(0)=0、
    # 遍历 0 次。夹具里有一条 `assert(n == len(m))` 钉住"遍历次数 == len()"
    # —— D-4b 最坏的形态就是长度与遍历互相矛盾（不崩不报错）。
    ("map_key0", "tests/selfhost/s81_map_key0.qma"),
    # v4.260：`defer` 的另外两个触发点 —— `break` / `continue` 跳出块。
    # **必须是差分用例**：qlmc 以前只实现"块正常结束 / return"两个触发点，
    # `break`/`continue` 直接发 JMP，跳过被跳出块里已登记的 defer —— 静默少跑
    # 清理，不崩不报错。判据只来自语言定义（`02-language.md` §8.6：「块正常结束、
    # return、break、continue」）与 stage-0；夹具用 assert 钉顺序 / 层次（只跑
    # 循环体帧及以内，函数帧留到函数尾）/ 登记语义，任何一层跑错都翻红。
    # （`tests/t91_defer.qma` 的 c6 早就在 stage-0 上过、在 qlmc 上挂，但 t91
    # 不是差分夹具，所以从未进过门禁 —— 与 v4.254 的 s51_fs 同一个失败形态。）
    ("defer_exit", "tests/selfhost/s71_defer_exit.qma"),
    # v4.261：**vec 元素读取必须保留元素类型**（收 D-3，stage-0 侧）。
    # `v[i]` / `.get()` / `.pop()` 三条路径 × int/str/bool/f64/vec[vec]/vec[map]
    # 六种元素：改前 stage-0 只有 `.get()` 的 f64 是对的，`v[i]`/`pop` 把 f64
    # 打成 IEEE 位模式、bool 三条全打 `1/0`；`v[0] * 2.0` 直接算错
    # （9.218868e+18 而不是 3）。夹具既做差分，也用 assert 钉死正确答案。
    # 注意 `for x in vec[f64]`/`vec[bool]` 是另一条分叉（qlmc 侧拒绝），不在此列。
    ("vec_elem_types", "tests/selfhost/s82_vec_elem_types.qma"),
    # v4.262：`tcp_connect` 连不上时 qlmc 把它当成成功（返回坏 fd、rc=0）。
    #
    # 两条独立缺陷合起来造成这个分叉：
    #   ① qlmc：`_sext32()` 的后半步发的是 `OP_SHR`（逻辑右移）而不是
    #      `OP_SAR`（算术右移）→ 没做符号扩展。`SOCKET_ERROR` 在 64 位
    #      寄存器里是 `0x00000000FFFFFFFF`，和 -1 比永远不等。
    #   ② stage-0：`__net_fail_<tag>` 在 Windows 上把 `WSAGetLastError()`
    #      的十进制值打到 **stdout**（`__print_i64` 硬编码 fd 1），而同文件
    #      `__read_fail` / `__write_fail` 都只打 stderr；ELF 分支也没有这行。
    #      于是 stage-0 自己的 PE/ELF 就分叉，且 CASES 的 stdout 逐字节判据
    #      没法用。本版一并删掉。
    #
    # 修后三方一致：stdout = "before\n"、stderr = 同一条消息、rc=1。
    # **PE-only**：qlmc 的 ELF 后端没有网络能力（`tcp_connect` 编译期拒绝，
    # 见 07-gaps §7.61），所以只在 CASES（PE 差分）里跑，不进 ELF 门禁。
    ("tcp_connect_fail", "tests/selfhost/s83_tcp_connect_fail.qma"),
    # v4.263：`let c = vec[Struct].pop()` 绑到的是 **vec 头块**，不是元素
    # （收 §7.61 ③）。根因：`_ty_of_expr` 的 `E_METHOD` 分支只给 `get` 推元素
    # 类型、漏了 `pop` → 推断 TY_INT → `c` 按标量分配 1 个帧槽，`_lower_into`
    # 走兜底 `MOV dst, 元素地址`。症状是 `c.a` = `header[0]`（数据块首地址）、
    # `c.b` = `header[1]`（pop 后 0），不崩不报错、纯静默错值（§4.3）。
    # **必须是差分用例**：修前这条路径在 PE/ELF 上都错，且无任何诊断；
    # 夹具按"读全部字段 / 传参 / 再入容器 / 循环 pop / enum 载荷"钉住，
    # 同时包含显式类型标注、赋值、get、下标、标量 pop 等不回归路径。
    ("struct_pop", "tests/selfhost/s84_struct_pop.qma"),
    # v4.264：`cores()` 的 PE 真实现（侦察报告 D-5b）。
    # 改前 qlmc 的 PE 后端把 `cores()` 发成编译期常量 4，而 stage-0 是
    # `os.cpu_count()` 立即数 —— 同一份源码两边打出不同的核数（静默错值），
    # 且 PE 的 parfor 块数也被钉成 4（与 `print(cores())` 自相矛盾）。
    # 现在 PE 也走 `GetActiveProcessorCount(ALL_PROCESSOR_GROUPS)`，
    # 两后端统一 `RT_NCORES`。**必须是差分用例**：核数错了不崩不报错。
    ("cores", "tests/selfhost/s85_cores.qma"),
    # v4.265：**`for x in vec[T]` 的元素类型**（收分叉 ⑨）。
    #
    # qlmc 的 `S_FOREACH` 以前硬编码 stride=8、只放行 int/str 元素：
    #   `for p in vec[P]` → 编译期 "for k in vec 目前只支持 int / str 元素"，
    # 而 stage-0 一直支持任意元素。本版按元素类型分派（与 `vec.get` 同口径）：
    # 标量 8 字节 LOAD+MOV；聚合按 `_ty_size` 步长 OP_COPY 进循环变量。
    #
    # 依赖修复（v4.261 的第四条读取路径）：stage-0 的 `lower_foreach` 标签链
    # 原本只认 str/agg/vecinner/mapinner，漏了 f64/bool —— 所以本版同时补了
    # `tools/stage0/qlm_native.py` 两个分支，否则 `for x in vec[f64]` 两侧
    # 一个打 1.5、一个打位模式，差分无法成立。
    #
    # 覆盖七种元素类型 + struct 值拷贝语义 + 空 vec + 聚合元素循环里的
    # break/continue。**必须是差分用例**：stride 错了是静默错值（读错字段）。
    ("foreach_elem", "tests/selfhost/s86_foreach_elem.qma"),
    # v4.266：`sleep_ms(负数)` 在 **PE** 上等价 `Sleep(0xFFFFFFFF)` = `INFINITE`
    # —— 进程**永久挂死**、无输出、无诊断、不占 CPU；而 ELF 靠 `ms/1000`
    # 的整除截断"碰巧"立即返回（负 `tv_nsec` → -EINVAL，错误码被忽略）。
    # 语言层语义定为**负数钳到 0**（不是 fail-fast）：时序原语里"算出的
    # 超时值为负"是正常边界条件，把它变成进程退出会让边界值变崩溃。
    # 夹具用 `wall_ms()` 量**实际**耗时并断言 < 100 ms —— 只看打印值区分不出
    # "钳到 0"与"钳成某个大值"；另外钉住"钳位不得污染源变量"。
    ("sleep_negative", "tests/selfhost/s87_sleep_negative.qma"),
    # v4.269：**同函数两连 parfor** 的归约（分叉 ⑫）。
    # 修前 stage-0→native/ELF 上，`opt_schedule`（最后一个 pass）把前一个 parfor
    # 的归约合并链调度进后一个 parfor 的 `clone`→父子分流 `jz` 窗口；`clone`
    # 返回两次且 CLONE_VM 下子线程继承父线程 rbp —— 子线程把父线程的
    # read-modify-write 又跑一遍，归约翻倍（132 = 2×66）。不崩不报错。
    # 修的是 lowering（三处 clone 前插 forkguard label）+ 发射器断言。
    # **必须是差分用例**：这条分叉只在 stage-0 native 上，只有逐字节对拍能抓；
    # 夹具把"两连 / 三连 / 区间缩小 / spawn+赋值+parfor / label 对照 / 纯语句对照"
    # 都内联在 main 里（形状覆盖，不只功能覆盖）。
    ("parfor_twice", "tests/selfhost/s88_parfor_twice.qma"),
    # v4.278：**函数返回 enum（经 match）+ 结果赋回局部变量 → qlmc 崩溃**。
    # 根因：`_lower_expr` 的 `E_MATCH` 分支返回的是 match 结果临时变量本身，
    # 少了 `OP_ADDRV` —— 违反"聚合值 = 区域地址"的约定。下游 `RETAGG`/`COPY`
    # 就把区域首字（enum tag，例如 1）当成地址解引用：
    #   PE  : page fault on read access to 0x1；ELF : SIGSEGV（零输出）。
    # 类型推断本身是对的（帧大小/`RETAGG imm=16` 可证），错的只是返回值取址。
    # **必须是差分用例**：崩/不崩在纯计算里没有诊断，只有逐字节对拍能抓。
    # 夹具覆盖：单次返回 / while 反复 / 带载荷（int·str）/ 通配 / 形参往返 /
    # match 结果直接当值 / vec[Enum] get·pop / 链式，另含标量 match 对照组
    # （`s5_enum` 的 10 处 match 全是标量结果，从未覆盖聚合这条路径 —— 见 CHANGELOG）。
    ("enum_ret", "tests/selfhost/s90_enum_ret.qma"),
    # v4.279：**字符串转义表少 7 项**（收 §7.61 族的结构性缺口）。
    # qlmc 的 `_unescape_str` 只认 `\n \t \" \\`（+ `\xNN`），`\r` 被解码成
    # 字母 'r'(114)、`\v`→'v'、`\f`→'f'、`\0`→'0' —— 静默错值。而**普通字符串
    # 的词法路径还另有一份内联副本**（只修 `_unescape_str` 不够，v4.279 第一遍
    # 就是这么漏的）。本夹具逐字节钉 11 项 + trim/json 两条真实回归路径。
    ("str_escapes", "tests/selfhost/s90_str_escapes.qma"),
    # v4.280：`OP_CSUBNS`（取模归纳的条件减）在**累加器溢出到帧槽**时退化成
    # 无条件减 → `(i*37)%300` 变成 `-263*i`（t129_ds 的「扩容后升序」）。
    # 触发条件只是"寄存器压力大到溢出"，所以小夹具永远正确 —— 夹具刻意保留了
    # t129 的压力段（这是实测能红的形状，不是推理出来的）。
    ("csubns_spill", "tests/selfhost/s91_csubns_spill.qma"),
    # v4.282：**qlmc PE 的 `now_ns()` 每次调用都分配 16 字节堆**（QPC/QPF 临时
    # 缓冲走 `RT_ALLOC`），而分配器是无 free 的 bump allocator → 每调用漏 16 B，
    # 默认堆 256 MB 在第 16,777,216 次调用耗尽、崩在 `page fault read 0xFFFF…FFFF`。
    # stage-0 一直是帧槽方案（§7.50 的 PE 兄弟项，v4.282 才登记）。
    # 本夹具默认堆下做**语义差分**（单调性 + 100 万次不崩，两侧 stdout 逐字节
    # 一致）；**泄漏本身的门禁**在 `run_win_tests.py::case_now_ns_heap` 用
    # `--heap-mb 8` 跑同一份夹具（修前 0.1 s 内必红）—— 小堆参数是泄漏类测试
    # 的加速写法，见 v4.282 CHANGELOG。
    ("now_ns_heap", "tests/selfhost/s91_now_ns_heap.qma"),
    # v4.284：把 `tests/` 根目录里**已修的真分叉**纳入门禁 —— 这三条修好之后
    # 却仍不在任何差分门禁里（等于白修），是 v4.279/v4.280 能藏十几个版本的
    # 同一形状。根目录 228 个不可能全注册（多数是 qlmc 不支持的子集边界），
    # 缺口清单由 `tools/dev/cases_cover.py` 持续给出。
    #   * t44_str  —— 字符串工具：v4.279 转义表（`\r` 等 7 项）的直接回归
    #   * t46_json —— JSON 空白/转义路径：v4.279 的 `\r`/`\f`（ws 判定）
    #   * t129_ds  —— std/ds：v4.280 的 `OP_CSUBNS` 累加器溢出退化（扩容后升序）
    ("t44_str", "tests/t44_str.qma"),
    ("t46_json", "tests/t46_json.qma"),
    ("t129_ds", "tests/t129_ds.qma"),
    # v4.283：**取模归纳值直接作调用实参**时编译器产出的 PE 一启动就 page fault。
    # 根因不在归纳变换本身，而在 `_opt_dce`/`_opt_cse` 递减 use 计数时**没排除
    # 子操作码槽**：归纳把 `t = i*C` 变成死代码后，DCE 杀那条 `BINI ..., b=OP_MUL`
    # 时把 `use[5]`（OP_MUL 的编号恰好是 5）递减了 —— 而 5 号 vreg 是一条仍在被
    # `ARG` 使用的 `CONST 24`（vec 头块大小），于是它被抹成 NOP，ARG 读到垃圾。
    # 这也是"为什么必须同时有 vec"：vec 让 5 号 vreg 存在且活跃。
    ("modind_arg", "tests/selfhost/s92_modind_arg.qma"),
    # v4.286：`map[str]V` 的键**按内容比较**（stage-0 口径）。qlmc 以前用
    # `OP_JCMP je`（指针相等）—— 运行期拼出来的键永远查不到，`set` 还会重复
    # 插入、`del` 删不掉。暴露在 `tests/` 顶层的 t110_session（读 a.user）与
    # t127_kv（重开重放后 len 多 1）两条夹具上（它们的键都是运行期拼的）。
    ("map_str_key", "tests/selfhost/s93_map_str_key.qma"),
    # v4.287：优化器 `use` 计数配对的回归 —— 相邻拷贝传播（`_opt_copy`）与
    # f64 多使用者转发（`_opt_copy_f64`）。后者是真缺陷（过计数 1，本版修）：
    # 过计数只影响 `use==1` 类优化门槛，**运行时输出不可观测**（转发目标本来
    # 就有真实使用，DCE 不需要删它），所以计数一致性只能由 `--check-opt`
    # 自检抓（`run_win_tests.py::case_opt_check`，t64_math 是实测触发点）；
    # 本夹具钉的是这两条路径的**行为**（拷贝链/分支/f64 双消费）。
    ("opt_copy_use", "tests/selfhost/s93_opt_copy_use.qma"),
    # v4.290：`mem_zero`/`mem_copy` 的运行时例程把**尾部掩码 `and rcx,7` 写在
    # 标签之后**，"没有整块"的 jz 跳过掩码 → `mem_zero` 在 n 为 16 的倍数时
    # 清 2n、`mem_copy` 在 n>=8 时多搬 n 字节（37 → 69，越界踩坏堆块）。
    # 本夹具逐字节钉边界（第 n 字节必须原样保留）。
    ("zero_copy_len", "tests/selfhost/s94_zero_copy_len.qma"),
    # v4.306：**arena**（按请求生命周期整体释放）—— 10 万次请求后全局堆
    # 不增长（第一块+warmup 撑出的第二块跨请求复用）；heap_used 绝对值也打印。
    ("arena_loop", "tests/selfhost/s105_arena_loop.qma"),
    # v4.306：`heap_*` 五内建两侧语义差分（只断言关系，不钉默认预留量绝对值）。
    ("heapcfg", "tests/selfhost/s106_heapcfg.qma"),
    # v4.292：PE 的 `SizeOfStackReserve` 从 1 MB 改成 16 MB（与 stage-0 对齐）。
    # stage-0 写 16 MB 的理由见 `tools/stage0/qlm_pe.py:424`：参考实现帧更大，
    # 编译器自身递归 lowering 超 1 MB 会 STACK_OVERFLOW。qlmc 产物以前只有 1 MB，
    # 深递归程序在它上面更早栈溢出。夹具递归 10000 层并钉住求和。
    ("deep_recursion", "tests/selfhost/s95_deep_recursion.qma"),
    # v4.294：**零窗口下的发送超时**（t167）。旧实现走
    # `setsockopt(SO_SNDTIMEO)` —— Win32 上它对"对端窗口关死后阻塞的 send"
    # 完全不生效（设 5 s 照样挂 40 s+，t167 注释与 stage-0 都记着这条）。
    # 本版改成与 stage-0 同算法：`select(等可写, ms) → send(剩余)`，
    # 超时/错误**返回已发字节数（可为 0）、不 fail-fast、不加新退出码**；
    # 为此新增一个 IAT 槽 `select`（ws2_32 组第 16 项，逻辑槽 37）。
    # **必须是差分用例**：单侧最多看出"没挂死"，只有逐字节比对才能钉住
    # "短写返回 0 + 耗时在 ms 附近（不是 0 毫秒假成功、也不是挂死）"的完整口径。
    ("sendtimeout", "tests/t167_sendtimeout.qma"),
    # v4.297：**`read_text` 的"整文件读入"语义**（收 07-gaps §4.3）。
    #
    # 旧实现：ELF 侧固定 4 MiB 缓冲 + **单次 read** → >4 MiB **静默截断**
    # （rc=0、stderr 空、无诊断）；PE 侧按 GetFileSize 分配、无上限。于是
    # **PE/ELF 后端行为分叉**（同一平台上两侧编译器一致，所以以前的差分
    # 门禁照不到 —— 夹具必须在 ELF 上跑才看得见）。v4.242 的 `lexdiff` 就是
    # 被这条咬的：qlmc 源码涨到 1048907 字节，读回来只剩 4 MiB，截断点落在
    # `exit(2)` 中间变成 `exi`。
    #
    # 修法：ELF 改成 `lseek(SEEK_END)` 量大小 → 按大小分配 → **循环 read 到
    # EOF**；不可 seek 的输入（管道 / /dev/stdin）明确 fail-fast，不再静默截断。
    #
    # 夹具**自包含**（程序内倍增造 1 MiB+10 与 **5 MiB+10** 的串，write_text
    # 落盘 → read_text 读回 → 校验旧 4 MiB 墙两侧的字节 + 整体相等 → 清理），
    # 不提交大文件；**必须是差分用例**：截断是静默错值，PE 上还看不见。
    ("read_text_big", "tests/selfhost/s96_read_text_big.qma"),
    # v4.298：**函数内含 spawn/thread_start 且被内联**时，stage-0 的 ELF
    # 后端在编译期抛 `_map_ins 缺少指令形态：spawn_child`（内部断言，源码合法）。
    # 触发条件是"单调用点"的包装函数：多调用点时内联器会因 big/counts 规则
    # 拒绝内联，所以既有夹具（c8 形状 3 个调用点）一直没踩到 —— 这正是
    # v4.254 侦察时"四格过"而今天能复现的原因；它是**既有缺陷**，不是回归。
    # 判据：四格 stdout + rc 逐字节一致。
    ("nested_spawn", "tests/selfhost/s97_nested_spawn.qma"),
    # v4.301：`now_ns()` 的**纪元**。qlmc ELF 以前用"进程内首次调用"当 0 点
    # （≈2ms），其余三格都是开机起算（≈1e12 ns）—— `now_ns() > 1e9` 在
    # q-ELF 上是 false。修法：校准点 t0_ns 存 bss，快路径加回来。
    # **必须是差分用例**：不崩不报错，只有逐字节/布尔比对能抓。
    ("now_epoch", "tests/selfhost/s99_now_epoch.qma"),
    # v4.301：`read_text` / `write_text` 失败的退出码。修前 qlmc PE 是
    # 自定义 9/10、qlmc ELF 是静默 exit(1)，而 stage-0 统一「消息 + exit(1)」。
    # 两条各一个夹具：fail-fast 会退出进程，两个失败点不能放同一程序。
    ("read_text_fail", "tests/selfhost/s100_read_text_fail.qma"),
    ("write_text_fail", "tests/selfhost/s101_write_text_fail.qma"),
    # v4.322：**ELF 后端的 IPv4 UDP 裸 syscall**。修前 qlmc ELF 没有
    # udp_* 内建（撞 IAT 发射期门禁）；本版补 socket/sendto/recvfrom/bind/
    # setsockopt。判据是 loopback 真发真收 + 0 长度包 + 超时返回空串，
    # PE/ELF 两侧 stdout 逐字节相同 —— 只有"真发出去"才能打出 4/ping。
    ("udp_loopback", "tests/selfhost/s107_udp_loopback.qma"),
    # v4.323：**ELF 后端的 IPv4/IPv6 TCP 裸 syscall**（客户端 + 服务端）。
    # 修前 qlmc ELF 没有 tcp_* 内建（全部撞 IAT 发射期门禁）；本版补
    # socket/connect/accept/sendto/recvfrom/bind/listen/getpeername/poll/
    # setsockopt/close。判据是同一进程内 listen+connect+accept 会合、双向
    # 往返、零拷贝收发（tcp_send_n / tcp_send_n_to）、接收超时返回空串，
    # PE/ELF 两侧 stdout 逐字节相同 —— 只有真发真收才能打出 ping/pong。
    ("tcp_loopback", "tests/selfhost/s108_tcp_loopback.qma"),
    # v4.325：**C 回调（入向整数 ABI）**。v4.324 调研实测 qlmc 的整数调用约定
    # 就是 Win64（RCX/RDX/R8/R9 + 32 B shadow + call 点 rsp≡0），所以
    # `CreateThread` / `RegisterWaitForSingleObject` / `CreateTimerQueueTimer`
    # 把 Windows 传进来的参数"零指令"读对。**本版之前没有任何门禁钉住它**
    # （s12_ffi 只测出向 int，t120 只跑 stage-0）——改 `_emit_call_args` /
    # `OP_ARG` / CALLIAT 发射就能静默打碎，而 CI 全绿。
    #
    # **为什么是三元组（第三项 = qlmc 期望 stdout）**：stage-0 的函数 ABI 是
    # SysV 形状（形参从 RDI/RSI 读），Windows 回调实参在 RCX/RDX —— 同一份
    # 夹具在 stage-0 上会写 0 页故障（P1 实测），**无法做 stage-0 vs qlmc
    # 逐字节差分**。于是 stage-0 侧只做"能编译"检查（证明夹具仍在共同子集里），
    # qlmc 侧按**确定性期望输出**判据（句柄归一化成 1，不用会随加载器变化的
    # 原始句柄号）。这不是 v4.123 删掉的"手写期望值逃生口"：那条是拿手写值
    # 绕过两个编译器本该一致的分叉；这里 stage-0 是**结构性不可执行**，
    # 期望值直接来自 API 语义（WAIT_OBJECT_0=0 / 回调写入值 / BOOL=1）。
    #
    # 三条夹具各自自包含（自己建/等/清理），并断言回调**真的跑了**：
    #   109：1 参线程回调 → `1 / 0 / 123 / 1`
    #   110：2 参等待回调 → `1 / 1 / 1 / 789 / 0`（fired=0 表示等到对象）
    #   111：7 参出向 + 2 参定时器回调 → `1 / 1 / 456 / 1`（fired=1 表示定时器）
    #
    # v5.7：s113/s114 的 `fired` 形参声明成 **u8**（TimerOrWaitFired 是
    # **1 字节 BOOLEAN**）：Win64 只保证实参寄存器低 8 位；真 Windows 上 RDX
    # 高 56 位是堆指针（CI 实得 11696336896 / 11701381633），wine 上碰巧是 0。
    # qlmc 的窄形参在入口 OP_TRUNC，把高位丢掉；另：p[8] 初值 -1 区分
    # "回调没跑"，0/1 才是触发语义；下面的 `cb_stdout_big_ints` 门禁钉住
    # "stdout 不许出现大整数"。
    ("cb_thread", "tests/selfhost/s112_cb_thread.qma", b"1\n0\n123\n1\n"),
    ("cb_wait", "tests/selfhost/s113_cb_wait.qma", b"1\n1\n1\n789\n0\n"),
    ("cb_timer", "tests/selfhost/s114_cb_timer.qma", b"1\n1\n456\n1\n"),
    # v4.296：**优化器把定义提前后，活跃区间起点必须跟着往前扩**。
    # `_opt_mod_fuse` 的 `MOV qdst, qnew` 提前了定义，而 `_rebuild_temp_ends`
    # 只允许 `pos >= vstart` 时收缩 → 区间比真实范围晚开始 → 分配器把寄存器
    # 提前分给别的临时值 → `((48+m/10)<<40) | ((48+m%10)<<48)` 静默多算 49<<40
    # （t64_math 的时间戳把月份 12 打成 "b2" 就是这个）。**必须是差分用例**：
    # 单侧看不出错，只有逐字节比对才抓得到；本夹具用运行期值，避开常量折叠。
    ("interval_hoist", "tests/selfhost/s98_interval_hoist.qma"),
    # v4.296：`cases_cover` 扫出的**干净**可差分夹具（PE + ELF 两格都逐字节
    # 一致），登记进来把覆盖缺口真正关上（清单 120 → 118）。
    ("t27_str", "tests/t27_str.qma"),
    ("t34_vec", "tests/t34_vec.qma"),
    ("t75_utf8", "tests/t75_utf8.qma"),
    # v4.305：`mem_free` 的尺寸类空闲链（收 07-gaps §7.62）。
    #
    # 修前 qlmc 的 `mem_free` 是空操作（纯 bump），夹具里
    # `assert(b == a, "free list reuse")` 在 qlmc 上必红（stage-0 有真空闲链）。
    # 本版按 stage-0 的**代码**实现：32 字节取整、cls=(n>>5)-1、
    # `0 <= cls < 32`（**32..1024 B**；v4.295 方案文档写的 64..1024 是错的）、
    # 与 `__alloc` 共用自旋锁、`uses_free=0` 的程序机器码零变化。
    #
    # **必须是差分用例**：复用地址 / 块大小 / 32 取整都是"不崩不报错"的
    # 语义差异，只有四格（PE/ELF × 两编译器）逐字节比对才抓得到。
    # 也正因为两侧现在都保证复用，这条夹具才**可以**进 CASES
    # （v4.295 曾判定它"不可移植、不进 CASES"，那条结论随本版作废）。
    ("t40_mem", "tests/t40_mem.qma"),
    # v4.317：**parfor 的归约写在 if-then / while 体里**。qlmc 的三个收集器
    # （`_collect_stmt_names` / `_collect_pluseq` / `_collect_let_names`）从
    # v4.244 起只递归 `nd.n`，而 `S_IF` 的 then 体在 `b`（`n` 只是 else 链头）、
    # `S_WHILE` 的体也在 `b`（`n` 恒为 -1）—— 嵌套归约因此识别不到、退化成
    # 串行 for，自由变量诊断也漏报。stage-0 的 walk_stmts 是完整递归的，两侧
    # 在嵌套形状上必然分叉。**必须是差分用例**：退化成串行时输出仍对，只有
    # "两侧都并行"这件事看不出来 —— 但它决定同一份源码在两侧是否走同一路径。
    # 多归约 / 只读外部捕获的**负向**夹具在 tests/bad/parfor_*.qma，
    # 由 `tools/dev/check_bad.py` 自动扫描 + 本文件 main 里的差分断言段覆盖。
    ("parfor_nested", "tests/selfhost/s102_parfor_nested.qma"),
    # v4.320（§7.64 的**稳定复现**）：两个 f64 **结构体字段直接比较**是静默错值。
    # 根因：f64 的 `OP_LOAD`/`OP_STORE`/`OP_MOV` 把 **XMM0 硬编码成 scratch**，
    # 而 XMM0 同时在 f64 临时寄存器池（XMM0-3）里；比较运算的 dst 是 int、
    # 不会先占 XMM0，于是"右操作数 LOAD 住进 XMM0 → 左操作数 LOAD 用 XMM0
    # scratch 把它踩掉"，FCMP 变成拿同一个值自比。
    # 修前实测（`V{1.5,2.5}`）：`v.x < v.y` stage-0 true / qlmc **false**，
    # `v.x == v.y` false/**true**，`v.x != v.y` true/**false**。
    # `s21_f64` 一直绿是因为它只比较 f64 **变量**（住 XMM6-15，不经 scratch），
    # 从不比较两个**字段** —— **必须是差分用例**：不崩不报错，只有逐字节比对能抓。
    ("f64_field_cmp", "tests/selfhost/s103_f64_field_cmp.qma"),
    ("empty_body", "tests/selfhost/s104_empty_body.qma"),
    # v5.4（P0，**永久回归**）：**static_word 槽位别名** —— 源码里只要有
    # 1 个泛型模板，qlmc 就静默关掉 str 下标的越界检查。根因见 s109 头部：
    # 64 槽时代 `SW_GT_BASE = 8` 的模板表前 4 个槽正好是 `SW_HEAPMB=8` /
    # `SW_NOBOUNDS=9` / `SW_TRACE=10` / `SW_LOOPALIGN=11`；`_gt_add` 在
    # parse 期覆盖它们，lowering 期 `_no_bounds()` 读到的就不再是 0。
    # v5.4 的 CHANGELOG 记了改前实测，但**没有夹具**钉住它 —— 本条补上。
    # 改前：qlmc rc=0（静默打印越界字节），stage-0 rc=1 + 诊断。
    # **必须是差分用例**：越界字节随串池布局变（实测 52），判据只能是
    # rc=1 + `index out of bounds` 诊断。
    ("gen_oob", "tests/selfhost/s109_gen_oob.qma"),
    # v5.9：`_ty_of_expr` 的五类漏项（07-gaps §7.70）。这条夹具同时钉
    # 带注解与不带注解两条路，重点是不带注解的那几条 —— 旧 qlmc 会静默
    # 打印 1 / 指针 / f64 位模式，只有两侧逐字节差分能抓。
    ("tyinfer_gaps", "tests/selfhost/s115_tyinfer_gaps.qma"),
    # ---- BACKLOG B-diff（bl3）：6 条"已有夹具、未进 CASES"的根测试 ----
    #
    # 形状与 v4.254（s51_fs 从未注册）/ v4.256（13 条只在 stage-0 轨道）同一个：
    # 夹具存在、只被 `run_win_tests.py`（stage-0 的 PE 回归）引用，于是
    # stage-0 vs qlmc 的差分门禁对它们全盲 —— 这正是 B-diff 清单要收的口子。
    #
    # 注册前逐条跑过 `tools/dev/diff_sweep.py`（四格：stage-0 PE / qlmc PE /
    # stage-0 ELF / qlmc ELF）：stdout + rc 全一致；三条负向夹具的 fail-fast
    # 诊断在两侧也逐字节相同，且 qlmc 产物每次运行确定性一致。所以是
    # **纯扩覆盖**，不引入新红；红了就说明有真分叉。
    ("array_bounds", "tests/array_bounds.qma"),   # 切片下标越界 → rc=1 + 诊断
    ("dbg", "tests/dbg.qma"),
    ("dbg2", "tests/dbg2.qma"),
    ("divmod", "tests/divmod.qma"),               # 正负数除法/取模截断语义
    ("map_bounds", "tests/map_bounds.qma"),       # 缺键 fail-fast → rc=1 + 诊断
    ("str_bounds", "tests/str_bounds.qma"),       # str 下标越界 → rc=1 + 诊断
    # B-diff 续：LCG 的分支/符号判定（负种子 + 循环携带）也只有 stage-0
    # 轨道在跑；四格实测全一致后注册。
    ("lcg_branch", "tests/s_lcg_branch_sound.qma"),
    # v5.27：**`s_tail_ret0` 从 CASES 移除**。它测的是 qlmc 独有的 RET0 语义
    # （裸 `return` 在尾递归候选里返回累加器），v5.27 的返回类型检查让
    # stage-0 **按设计**拒绝它（v5.27 CHANGELOG §二(c)：stage-0 侧按
    # `test_qlmc_tail` 的预期拒绝）。差分门禁要求两侧都能编，所以它不属于
    # CASES；qlmc 侧覆盖由 `tests/test_qlmc_tail.py` 承担（`RET0_OUTPUT`）。
    # v5.60.1（task-78/80）：CASES 的 3 元组档也要求 stage-0 **编得过**（只跳过
    # 执行），这个夹具 stage-0 直接 rc=1，所以仍不能登记。改在 main() 里加
    # qlmc-only 专段（“== RET0：自递归内联不得破坏隐式零返回与尾递归循环 ==”），
    # 随 qlmc_test 一起跑：既锁 RET0 隐式零返回（s_tail_ret0），也锁 1e6 深
    # 尾递归不得爆栈（recinline 曾同时破坏 `_tail_self` 的循环改写）。
    # 这里保留注释而不是悄悄删行：bl3 注册时（v5.24）stage-0 还放行裸 return，
    # v5.27 改变的是**判据**，不是夹具。
    # B009：std/log 的通道分流。stdout 里带**墙钟 ISO 时间戳**，逐字节判据
    # 必然假红；v5.28 给 stdout 判据加了时间戳归一化（`qlm_stdout_norm.py`），
    # 抹掉时间戳后两编译器仍逐字节一致（含 stderr 的 err-line 分流）。
    ("log_streams", "tests/log_streams.qma"),
    # v5.71（DEFECTS-R6 §5.2 / DEFECTS-ROUND3 §7 D7）：内建 `cstr_read(p) -> str`。
    # `docs/02-language.md` §7.2 的内建总表公开承诺了它（v1.87），stage-0 一直
    # 有、qlmc 一直没有（`07-gaps.md` §7.68.2：qlmc rc=2 `未定义函数 cstr_read`）。
    # 夹具只用**手工构造的缓冲区**（不调任何 Win32），所以 PE / ELF / AArch64
    # 三端跑同一份期望值；覆盖 ASCII / 空串 / 多字节 UTF-8 / 含空格 /
    # 非打印前导字节（0x01）/ "结果是独立的新 str"六类。
    ("cstr_read", "tests/t210_cstr_read.qma"),
    # B015/B042：顶层 `test "..." {}` 块（SPEC §8）。v5.28 前 qlmc 直接报
    # "顶层期望 fn / const / struct"；现在 token 层改写成函数 + 合成 main，
    # 语义与 stage-0 `with_test_runner` 一致（依次调用、打印 `ok <名字>`、
    # assert 失败 rc=1）。四格 PE/ELF 全一致后注册。
    ("selftest", "tests/selftest.qma"),
    ("doc", "tests/t119_doc.qma"),
    # B016：`slice_of(数组)`（stage-0 有、qlmc 没有）。实现为**零拷贝**
    # 完整切片视图，长度取编译期数组长度（不可能越界）；越界用例
    # slice_bounds 走视图的运行期检查，rc=1 + 两侧同文诊断。
    ("slice_bounds", "tests/slice_bounds.qma"),
    # B-diff 直接档（无平台依赖）：一批最小的根夹具，四格 stdout+rc 全一致。
    # 每条都单独跑过 diff_sweep（见 v5.28 CHANGELOG），不是"批量猜绿"。
    ("t1", "tests/t1.qma"),
    ("t2", "tests/t2.qma"),
    ("t3", "tests/t3.qma"),
    ("t5", "tests/t5.qma"),
    ("t6", "tests/t6.qma"),
    ("t7", "tests/t7.qma"),
    ("t8", "tests/t8.qma"),
    ("t28_toint", "tests/t28_toint.qma"),         # to_int 边界/非法输入
    # ---- BACKLOG B-diff（bl5）：12 条直接档根夹具 ----
    #
    # 同一形状：夹具只被 `run_win_tests.py` 的 stage-0 轨道引用，qlmc 侧
    # 没有任何差分门禁看它。逐条先跑 `tools/dev/diff_sweep.py` 四格
    # （stage-0 PE / qlmc PE / stage-0 ELF / qlmc ELF），stdout + rc 全一致
    # 后才注册；不是批量猜绿。
    #
    # 同批探测里 t154_interp_vec（stage-0 不支持 vec 下标赋值）、
    # t157_interp_closure（qlmc 无 closure 类型）、t176_slot0_share
    # （qlmc ELF 撞 IAT 槽 48）四格有真分叉，故**不注册**，见 BACKLOG。
    ("t14", "tests/t14.qma"),                     # 结构体/枚举返回值 + match
    ("t29_args", "tests/t29_args.qma"),           # args() / arg(i)（无参路径）
    ("t31_logic", "tests/t31_logic.qma"),         # 逻辑短路 + let 值语义
    ("t32_bits", "tests/t32_bits.qma"),           # 位运算优先级
    ("t33_subslice", "tests/t33_subslice.qma"),   # 区间子切片
    ("t35_iter", "tests/t35_iter.qma"),           # for in map/vec
    ("t37_vecagg", "tests/t37_vecagg.qma"),       # vec[struct] 按值进出
    ("t38_callr", "tests/t38_callr.qma"),         # callr / 函数值
    ("t128_mainret", "tests/t128_mainret.qma"),   # void 早退的 RAX 归零
    ("t141_vecindex", "tests/t141_vecindex.qma"), # vec[T] 下标
    ("t142_exitcode", "tests/t142_exitcode.qma"), # 运行期 exit 码（rc=42）
    ("t151_interp_arith", "tests/t151_interp_arith.qma"),  # 解释器算术差分
    # v5.32：**`tests/t21_slice.qma` 是"能编过、跑起来 SIGSEGV"的活 bug**。
    #
    # 它以前只被 `run_win_tests.py` 的 stage-0 轨道引用（`case_selfcheck`），
    # qlmc 侧没有任何差分门禁看它 —— 于是"qlmc 能编过"被当成"t21 没问题"，
    # 而实际运行时 ELF SIGSEGV / PE `page fault read 0x65`。
    #
    # 根因：**数组实参 → `[]T` 形参的隐式转换只有 stage-0 实现**
    # （`tools/stage0/qlm.py:7241` 的 `((QlmSliceX){ base, n })`）。qlmc 的
    # E_CALL 直接把数组数据区地址当 16 字节切片头传下去，被调方入口
    # `COPY 16` 把 `a[0]`/`a[1]` 读成 `ptr`/`len` —— t21 里 `bump_head(s)`
    # 先把 `a[0]` 改成 101，PE 故障地址就是 0x65（= 元素值当地址解引用）。
    #
    # **必须是差分用例**：崩/不崩与"len 读成 a[1]"都没有任何诊断，
    # 只有两编译器逐字节对拍能抓住；单独一条断言见 main() 的
    # "数组实参 → []T 形参" 块。
    ("t21_slice", "tests/t21_slice.qma"),
    # ---- BACKLOG B-diff（bl6）：12 条直接档根夹具 ----
    #
    # 同一形状：夹具只被 `run_win_tests.py` 的 stage-0 轨道引用，qlmc 侧
    # 没有任何差分门禁看它。逐条先跑 `tools/dev/diff_sweep.py` 四格
    # （stage-0 PE / qlmc PE / stage-0 ELF / qlmc ELF），stdout + rc 全一致
    # 后才注册；不是批量猜绿。12 条连跑两次（-j4 全量扫描 + -j2 复跑）
    # 均 48/48 格 OK。
    #
    # 同批扫描里 45 条有真分叉（PE/ELF 至少一侧 DIFF）或能力分叉
    # （一侧编译失败），故**不注册**，见 BACKLOG 的 ❌ 记录。
    #
    # elf_diff 侧也过了一遍（CASES 是它唯一的用例来源）：12/12
    # `逐字节一致`（8~45 字节, rc=0），不是只比 stdout。
    ("t100_interp", "tests/t100_interp.qma"),               # 解释器表达式求值
    ("t144_licm_bytes", "tests/t144_licm_bytes.qma"),       # LICM 字节级搬运
    ("t145_licm_multiedge", "tests/t145_licm_multiedge.qma"),  # LICM 多边支配
    ("t146_const_div", "tests/t146_const_div.qma"),         # 常量除法强度削减
    ("t147_itoa_magic", "tests/t147_itoa_magic.qma"),       # itoa 魔数乘法
    ("t149_store_back", "tests/t149_store_back.qma"),       # 写回 / store-forwarding
    ("t150_flag_loop", "tests/t150_flag_loop.qma"),         # 标志位循环提升
    ("t152_interp_control", "tests/t152_interp_control.qma"),  # 解释器控制流
    ("t153_interp_fn", "tests/t153_interp_fn.qma"),         # 解释器函数值
    ("t155_interp_struct", "tests/t155_interp_struct.qma"),  # 解释器 struct
    ("t156_interp_enum", "tests/t156_interp_enum.qma"),     # 解释器 enum/match
    ("t178_phi_copy", "tests/t178_phi_copy.qma"),           # phi 处 COPY 消解
    # v5.36：**跨模块回调 + 形参遮蔽**（v5.11 pub 检查过宽的回归）。
    #
    # 形状：用户模块把自己**同模块**的非 pub 函数当回调传给 pub 接口，
    # 而接口的形参恰好与回调同名（`std/sse` 的 `on_sub` 就是这样）。
    # stage-0 一直接受；qlmc v5.11 把非 pub 检查塞进 `_fn_index` 探针，
    # 探针把接口的**形参**解析成用户模块的同名全局函数 → 误报 rc=2，
    # 连带 `parallel_j4_gate` 的 `sse_demo` 参考产物都编不出。
    # **必须是差分用例**：只有两侧对拍能证明"遮蔽豁免"口径一致。
    ("s116_cbpub", "tests/selfhost/s116_cbpub.qma"),
    # ---- v5.37（P0）：import 泛型模块 ----
    #
    # `import std.gen` 的 3 行程序让 **qlmc 自己崩在** "vec index out of
    # bounds"（stage-0 rc=0）。根因是模板 token 空间错配：每个 imported
    # 模块有自己的 token 流，`_fn` 登记模板时存的是该模块的下标，而
    # `_chk_all_bound_bodies` / `_expand_all` 用**主文件** toks 去索引它们
    # （std/gen 的模板 fn 下标 1..315，主文件只有 13 个 token）。
    #
    # 两条都必须是差分用例（判据是"两边都编过 + 产物跑起来逐字节一致"）：
    #   * t204_gen_import  —— **零调用**形状，钉 int 兜底展开 + 主文件/模块
    #     token 长度差（这正是崩溃的形状）；
    #   * t105_strorder    —— 真实调用点，钉按 str 单态化（gen_min[str] 等）
    #     与 str 有序比较；修复前它连编都编不过。
    # 注册前两条都跑过 tools/dev/diff_sweep.py 四格（PE/ELF × stage-0/qlmc）。
    ("t204_gen_import", "tests/t204_gen_import.qma"),
    ("t105_strorder", "tests/t105_strorder.qma"),
    # ---- BACKLOG B-diff（bl7）：12 条直接档根夹具 ----
    #
    # 这批全是 `依赖=—`、无平台标记的根夹具（B105-B108 / B114 / B141 /
    # B151 / B155 / B173 / B174 / B176 / B179）。逐条先跑
    # `tools/dev/diff_sweep.py` 四格（stage-0 PE / qlmc PE / stage-0 ELF /
    # qlmc ELF），stdout + rc 全一致后才在这里登记；同批另外 17 条有真
    # 分叉（t11/t12/t13/t16_arrays/t17_result/t19_option/t36_arrparam/
    # t50_simd/t51_rc/t56_generic/t81/t82/t83/t86/t9/t90/t93），一侧编不过
    # 或输出不同，故不注册，见 BACKLOG 的 ❌ 记录。
    #
    # t62_pool_log 也过了 diff_sweep 四格。bl7 当时拒绝登记的理由是
    # "elf_diff 是裸字节比较、没接 B009 的时间戳归一化"——**那个理由现在
    # 已不成立**：v5.46 把 `qlm_stdout_norm.compare_stdout` 接到了 elf_diff
    # 的 `judge_run`（见 tests/elf_diff.py 的 §v5.46）。实测（同一 v5.41
    # 产物）：elf_diff 连跑 t62 十次 = 10/10 PASS（5 次 `same`、5 次
    # `ts_same`；另十次用旧裸字节判据则是 6 PASS / 4 FAIL 的硬币）；
    # diff_sweep 四格 ×5 次全 OK；PE/ELF 两侧 stderr 均为空（故 qlmc_test
    # 的诊断判据也是 same）。v5.46 当时只更新理由、没有顺手注册；**bl9 用
    # v5.49 产物复测 elf_diff 10/10 PASS（9 次 `ts_same` + 1 次 `same`），
    # 本批已把 t62_pool_log 登记进 CASES，B160 转 ✅**。
    #
    # 编译器产物用 v5.41 全量构建（HEAD=a8ec02d；bootstrap/tools/stage0
    # 与 wt-a641b 的 4b75da2 无差异，9,345,536 字节，md5 b83d6616…）。
    # 主树 build/qlmc.exe 是 v4.260 陈旧二进制，不用；起初拿侧分支
    # bd923c2 的旧产物（md5 6d4d49d0…）跑过一遍，发现它缺 v5.39/v5.40
    # 的 return/pub 修复（qlmc_test 3 红），换成 v5.41 全量产物后 12 条
    # 重跑四格 + elf_diff 仍全一致。本批不冷编，也不改编译器。
    ("t181_qlmc_lib", "tests/t181_qlmc_lib.qma"),          # qlmc -lib + mem_chr
    ("t182_qlmc_memdiff", "tests/t182_qlmc_memdiff.qma"),  # mem_diff / mem_xchg
    ("t183_qlmc_vecpop", "tests/t183_qlmc_vecpop.qma"),    # vec.pop 语义
    ("t184_qlmc_strptr", "tests/t184_qlmc_strptr.qma"),    # str_ptr / target_arch
    ("t190_qlmc_intcall", "tests/t190_qlmc_intcall.qma"),  # 直接内建调用
    ("t41_mem_lib", "tests/t41_mem_lib.qma"),              # mem 库基础
    ("t53_regress", "tests/t53_regress.qma"),              # 回归汇总
    ("t57_vecnest", "tests/t57_vecnest.qma"),              # vec<vec<...>>
    ("t74_set_deque", "tests/t74_set_deque.qma"),          # set / deque 容器
    ("t76_codec", "tests/t76_codec.qma"),                  # 编解码往返
    ("t78_lru", "tests/t78_lru.qma"),                      # LRU 淘汰
    ("t80_md5", "tests/t80_md5.qma"),                      # MD5 摘要
    # v5.42（P1）：**只有泛型模板体内的 str 有序比较**，且全在 if 条件路径。
    #
    # t105 也覆盖 `if a < b`，但同文件里 `return a < b`（表达式路径）先把
    # uses_str_cmp 置上了 —— 分支路径漏置 flag 的缺陷被夹具上下文掩盖。
    # 本用例单独成文件、禁止任何非泛型/表达式路径 str 比较，所以旧 stage-0
    # 在它上面必崩 `KeyError: '__str_cmp'`（这正是它存在的意义）。
    ("t205_strcmp_branch_only", "tests/t205_strcmp_branch_only.qma"),
    # ---- BACKLOG B-diff（bl8）：12 条直接档根夹具 ----
    #
    # 形状与 bl3–bl7 相同：夹具只被 `run_win_tests.py` 的 stage-0 轨道
    # （`case_selfcheck`）引用，qlmc 侧没有任何差分门禁看它。逐条先跑
    # `tools/dev/diff_sweep.py` 四格（stage-0 PE / qlmc PE / stage-0 ELF /
    # qlmc ELF），stdout + rc 全一致后才注册；不是批量猜绿。
    #
    # 本批 12 条四格 48/48 OK（`--timeout 30`，逐条结果见 BACKLOG 的
    # 现状证据）。注册后每条再跑 `tests/elf_diff.py <name>` 确认 ELF 侧
    # **产物逐字节**一致（diff_sweep 只比 stdout + rc）。
    #
    # t62_pool_log 当时也被列为“不登记”，理由是 elf_diff 裸字节比较、不做
    # B009 的时间戳归一化，wall clock 两侧必然差 1ms。**该理由在 v5.46 已
    # 失效**（compare_stdout 接进 judge_run）；bl9 实测后单独登记在 CASES
    # 末尾（B160），不再沿用 bl7/bl8 的旧结论。
    #
    # 扫描里其余 22 条有真分叉（PE/ELF 至少一侧 DIFF，或一侧编不过），
    # 故不注册，见 BACKLOG 的 ❌ 记录。
    ("t43_sha256", "tests/t43_sha256.qma"),          # SHA-256 标准向量
    ("t45_url", "tests/t45_url.qma"),                # URL 解析/编码
    ("t63_inflate", "tests/t63_inflate.qma"),        # gzip/deflate 解压
    ("t65_x25519", "tests/t65_x25519.qma"),          # X25519 标量乘
    ("t67_ecdsa", "tests/t67_ecdsa.qma"),            # P-256 ECDSA 验签
    ("t71_rsa", "tests/t71_rsa.qma"),                # RSA PKCS#1 验签
    ("t72_rsa2048", "tests/t72_rsa2048.qma"),        # RSA-2048 验签
    ("t73_ghash", "tests/t73_ghash.qma"),            # GHASH / AES-GCM 乘
    ("t87_callrelax", "tests/t87_callrelax.qma"),    # 调用松弛 / 重定位
    ("t94_slice_narrow", "tests/t94_slice_narrow.qma"),  # 窄切片/元素截断
    ("t95_hash512", "tests/t95_hash512.qma"),        # SHA-512/384 + HMAC
    ("t97_blake2b", "tests/t97_blake2b.qma"),        # BLAKE2b + keyed
    # ---- BACKLOG B160：t62_pool_log（v5.46 归一化后解锁）----
    #
    # stdout 带 ISO 墙钟（`log_kv`/`log_info`），bl7/bl8 拒登的理由是
    # "elf_diff 裸字节比较、wall clock 两侧必差"。v5.46 把
    # `qlm_stdout_norm.compare_stdout` 接进 elf_diff 的 judge_run 后，
    # 该理由失效：bl9 用 v5.49 产物实测 diff_sweep 四格 OK、elf_diff
    # 10/10 PASS（9 次 `ts_same` + 1 次 `same`，`diff`=0），PE/ELF 两侧
    # stderr 均空。**登记的是"输出语义"，不是把时间戳当契约** ——
    # 归一化只抹 ISO 墙钟，正文 `id=7` / `user=quelmara` 仍逐字节比。
    ("t62_pool_log", "tests/t62_pool_log.qma"),
    # ---- BACKLOG B-diff（bl9）：12 条直接档根夹具 ----
    #
    # 与前七批同口径：逐条先跑 `tools/dev/diff_sweep.py` 四格
    # （stage-0 PE / qlmc PE / stage-0 ELF / qlmc ELF），stdout + rc
    # 全一致才登记；注册后每条再跑 `tests/elf_diff.py <name>` 确认
    # ELF 侧产物逐字节一致（diff_sweep 只比 stdout + rc）。
    ("t106_weblib", "tests/t106_weblib.qma"),
    ("t107_staticfile", "tests/t107_staticfile.qma"),
    ("t109_cookie", "tests/t109_cookie.qma"),
    ("t110_session", "tests/t110_session.qma"),
    ("t111_multipart", "tests/t111_multipart.qma"),
    ("t112_httpdate", "tests/t112_httpdate.qma"),
    ("t113_csv", "tests/t113_csv.qma"),
    ("t114_path", "tests/t114_path.qma"),
    ("t115_uuid", "tests/t115_uuid.qma"),
    ("t158_chunk", "tests/t158_chunk.qma"),
    ("t42_crypto", "tests/t42_crypto.qma"),
    ("t99_regex", "tests/t99_regex.qma"),

    # ---- BACKLOG B-diff（bl10）：12 条直接档根夹具 ----
    #
    # 这 12 条是 bl9 交付里点名"四格已验、按 8-12 上限留给下一批"的候选。
    # 本批不盲信：每条都用 v5.53 的 `build/qlmc.exe` 重跑
    # `tools/dev/diff_sweep.py <file>` 四格（PE①/PE②/ELF③/ELF④），
    # 12 条全部 PE OK + ELF OK + 横向 same、零分叉；随后逐条
    # `tests/elf_diff.py <name>` 确认 ELF 侧 stdout+rc 逐字节一致。
    #
    # `win_assert` 的 rc=1 是**设计**（assert 失败路径），两侧同为 1、
    # stdout 同为 `before assert\n`，所以差分判据照样成立 —— 登记它
    # 钉的是"两侧都拒绝"，不是"必须 rc=0"。
    ("t122_syncport", "tests/t122_syncport.qma"),
    ("t161_p384chain", "tests/t161_p384chain.qma"),
    ("t179_arg_types", "tests/t179_arg_types.qma"),
    ("t180_qlmc_builtins", "tests/t180_qlmc_builtins.qma"),
    ("t200_qlmc_args", "tests/t200_qlmc_args.qma"),
    ("t48_aes", "tests/t48_aes.qma"),
    ("t66_tls13", "tests/t66_tls13.qma"),
    ("t68_x509", "tests/t68_x509.qma"),
    ("t69_tls_client", "tests/t69_tls_client.qma"),
    ("t79_sse", "tests/t79_sse.qma"),
    ("win_assert", "tests/win_assert.qma"),
    ("win_utf8", "tests/win_utf8.qma"),
    # ---- BACKLOG B097（原 ❌，v5.53 解锁）----
    #
    # v5.53 前 ELF 格必红：`qlmc: 内部错误：ELF 目标上出现了 IAT 调用
    # （槽 48）` —— std/http 传递导入的 net/reactor 里不可达的 `@ffi`
    # 函数体仍被发射。v5.53 的「ELF 上跳过不可达且直接调 @ffi 的函数体」
    # 修好后，同一条夹具四格 PE OK / ELF OK / 横向 same。
    # 本行原文判 ❌ 的理由（"qlmc ELF 缺该内建分支"）随之失效，按棘轮
    # 改成登记差分 —— 判据见 `docs/BACKLOG.md` B097 的现状证据。
    ("t176_slot0_share", "tests/t176_slot0_share.qma"),
    # ---- BACKLOG B098/B099/B100（原 ❌，同一根因被 v5.53 解锁）----
    #
    # 三条的 ❌ 理由都是「qlmc ELF 后端在 IAT 槽 38/48 上能力分叉」：
    # `std/tls_net` / `std/ws` / `std/sse` 传递导入的 net/reactor 里不可达
    # 的 `@ffi` 函数体被 ELF 后端发射。v5.53 的 `_elf_skip_mask` 修好后
    # 三条四格全部 PE OK / ELF OK / 横向 same；用 v5.53 的 HEAD 产物
    # （`91d70e3` 冷编）复核仍全 OK、elf_diff 逐字节一致。
    ("t176_tls_policy", "tests/t176_tls_policy.qma"),
    ("t177_tls_cv_gate", "tests/t177_tls_cv_gate.qma"),
    ("t177_ws_sse", "tests/t177_ws_sse.qma"),

    # ---- B055（v5.50）：pub 检查过严的第三个实例 ----
    #
    # 表面症状是 `引用了非 pub 声明 'h'`，但根因不是跨模块引用：`std/http`
    # 的 `let h = ...; h(fd)` 是局部函数指针调用，`_fn_index` 的「同名全局
    # 唯一」fallback 把它解析成 t130 的 `fn h`（非 pub）。v5.40 只给 E_VAR
    # 路径加了遮蔽豁免，E_CALL 路径漏了；修法是把遮蔽豁免收进
    # `_chk_pub_ref`（三个引用位统一口径）。
    #
    # 第二层（ELF 格）：`std/http` 传递导入 `std/net/reactor`，其
    # `_fail`/`_worker`/`net_serve` 直接调 ws2_32 @ffi。这些函数对 t130
    # 不可达，stage-0 的全局 DCE 会先删掉；qlmc 没有全局 DCE，于是撞
    # v4.236 的 CALLIAT 硬错误。修法是 ELF 上只跳过「不可达且直接调
    # @ffi」的函数体（`_elf_skip_mask`），PE 产物字节不变。
    #
    # 四格（PE/ELF × 两侧）stdout+rc 全一致、elf_diff 逐字节一致后才注册。
    ("t130_router_dispatch", "tests/t130_router_dispatch.qma"),
    # ---- v5.55（S2）：`tests/unified_core/` 的四条并行夹具（差分档）----
    # 为什么必须进 CASES：`tools/dev/check_cases.py --strict` 对"有 fn main
    # 但没人引用"的夹具判红，而并行夹具恰恰是最需要两侧逐字节对拍的形状
    # （parfor / spawn / 自动并行的候选/非候选）。四条都只用 S1 子集。
    #
    # 注意 `ordinary`：它**不是** parfor。S1 自动提升只在这个形状上生效
    # （`let mut acc = 字面量` + 字面量区间 + span ≥ 2^20 + 单语句纯索引
    # 归约），qlmc 会把它提升成 parfor —— 本条差分判据因此钉的是
    # "stage-0 串行产物与 qlmc 并行产物的 stdout/rc 逐位相同"（P1）。
    # `small`（span=1000）则是**不匹配形状**的负向对照：不许提升。
    ("unified_core_ordinary", "tests/unified_core/ordinary.qma"),
    ("unified_core_explicit", "tests/unified_core/explicit.qma"),
    ("unified_core_spawn", "tests/unified_core/spawn.qma"),
    ("unified_core_effect", "tests/unified_core/effect.qma"),
    # span=1000 < AUTO_MIN_SPAN：形状像候选但**不许**提升（qlmc 产物与
    # 基线逐字节相同），两侧 stdout/rc 仍逐位相同。
    ("unified_core_small", "tests/unified_core/small.qma"),
    # ---- v5.55（S1-B / 候选 0）：`--serial` 的两个并行入口 ----
    # 这两个夹具本身没写任何特殊语法：`parfor_serial` 是普通 parfor、
    # `spawn_serial` 是普通 spawn。注册它们是为了让**默认构建**的产物
    # 两侧逐字节对拍（`--serial` 产物另由 `docs/reports/S1-REPORT.md` 的 clone 判据锁）。
    ("parfor_serial", "tests/parfor_serial.qma"),
    ("spawn_serial", "tests/spawn_serial.qma"),
    # ---- v5.55（A64 块 3）：运行库接线夹具 ----
    # 8 个两侧都能跑（stage-0 native 与 qlmc ELF 的 stdout/rc 逐位相同）。
    # `a64_zero` 原稿带 `let mut arr: [4]int`（无初值定长数组，stage-0 的
    # 语法不支持），集成时把该段移到块 3 报告的 qlmc-only 证据里，夹具只留
    # `mem_zero` 的编译期/运行期两条清零路径 —— 这样它仍是真差分。
    ("a64_assert", "tests/a64_assert.qma"),
    ("a64_eprint", "tests/a64_eprint.qma"),
    ("a64_memcmp", "tests/a64_memcmp.qma"),
    ("a64_memmove", "tests/a64_memmove.qma"),
    ("a64_pbool", "tests/a64_pbool.qma"),
    ("a64_strcat", "tests/a64_strcat.qma"),
    ("a64_strcmp", "tests/a64_strcmp.qma"),
    ("a64_zero", "tests/a64_zero.qma"),
    # ---- v5.56（A64 块 5）：`RT_STR2INT` 差分夹具 ----
    # 夹具用 `args()[0]` 选阶段：非法输入是 fail-fast（进程直接 exit 1），
    # 不能和合法值顺序堆在同一个 main 里。CASES 跑的是**无参**的合法阶段
    # （11 行精确 stdout、rc=0）；7 个阶段的完整矩阵（stderr/rc 一起比）由
    # `tests/a64_str2int_test.py` 在 qlmc 的 x86-64 ELF 与 qemu AArch64 上对拍。
    # 登记前实测（master 4fb49d7 + 本工作树）：stage-0 native / PE 与 qlmc
    # ELF / PE 四份产物，无参 stdout 逐字节相同、rc=0；再逐阶段用 argv 跑，
    # 7/7 的 stdout+stderr+rc 全等。所以它是**真差分**（2 元组），不是 qlmc-only。
    ("a64_str2int", "tests/a64_str2int.qma"),
    # ---- v5.57（M01）：容器做归约初值的 f64 拒绝的**正向对照** ----
    # 同一批形状（定长数组元素 / vec 元素 / vec.get / struct 字段 /
    # map.get / 形参容器）只要元素/字段是 int，两侧都必须继续编过且
    # stdout+rc 逐字节相同 —— 负向夹具
    # `parfor_f64_{vecelem,arrelem,field,get,mapget}` 锁**拒绝面**，
    # 这条锁**不误伤面**（"拿不准不拒"的失败方向）。
    ("parfor_int_container", "tests/selfhost/s117_parfor_container_init.qma"),
    # v5.57（A64 块 8a）：原子加/CAS 夹具；stage-0 native 与 qlmc ELF
    # 均 rc=0 且 stdout 逐字节相同（10/15/15/...）。
    ("a64_atomic", "tests/a64_atomic.qma"),
    # v5.57（A64 块 8b）：mem_xchg 夹具；stage-0 native 与 qlmc ELF stdout
    # 逐字节相同（md5 一致），故为真差分。
    ("a64_xchg", "tests/a64_xchg.qma"),
    # v5.57（std/f64）：去 19 位字面量残差后的 ELF/PE 差分夹具。
    ("f64_elf", "tests/f64_elf.qma"),
    # v5.57（A64 块 7）：f64 差分夹具；stage-0 native 与 qlmc ELF/PE 实跑
    # stdout 逐字节相同（64 行 golden），完整 qemu 对拍见 a64_f64_test.py。
    ("a64_f64", "tests/a64_f64.qma"),
    # v5.61（task-96）：A64 内部系统调用号分叉的执行级夹具。
    # 时间/睡眠/让出：修前 A64 上 nanosleep(35)→unlinkat、clock_gettime(228)
    # →mlock、sched_yield(24)→dup3（编得过、跑得错）；现在是 101/113/124。
    ("a64_syscall_time", "tests/a64_syscall_time.qma"),
    # 文件 I/O：修前 A64 上 openat(257)=未知、read(0)=io_setup、access(21)=
    # epoll_ctl、mkdir(83)=fdatasync、unlink(87)=timerfd_gettime；现在按
    # openat=56/read=63/write=64/close=57/lseek=62 + faccessat/mkdirat/
    # unlinkat（AT_FDCWD）分叉。夹具自造 build/ 下的环境，绝对值断言。
    ("a64_fs_io", "tests/a64_fs_io.qma"),
    # ---- M44（vec 访存口径）----
    # 同一个矩阵-向量乘内核的四种写法（.get/.set、v[i]、mem_load64 裸指针、
    # 同址读改写）以及两个改写对照。**默认 stdout 只有 5 行 checksum**，
    # 计时行只在带参数运行时打印，所以是**真差分**（2 元组），不是 qlmc-only。
    # 为什么不是基准：`b28/b23/b59` 的计时区在 v4.177+ 已被改写成裸指针，
    # 计时区里没有 vec 操作（见 docs/reports/VEC-INLINE-REPORT.md §3），量不到 vec 抽象。
    ("vec_inline", "tests/vec_inline_test.qma"),
    # ---- v5.59（task-34 A）：XMM6-15 无保存槽的最小复现 ----
    #
    # `inner` 的 f64 临时值跨调用落 XMM8 却没有保存槽 → 被调函数不保存，
    # 踩掉调用方（XMM8 = 3.0）→ 修前 qlmc 46 / stage-0 43（PE+ELF 同病）。
    # 修法是 `_alloc` 先给跨调用 f64 临时值定 XMM6-15、再分配保存槽（见
    # `bootstrap/qlmc/qlmc.qma` 的 v5.59 注释），回归由本条差分 + 上面
    # "XMM6-15 保存槽" 段的精确 43 断言共同锁住。
    ("pit_xmm_save", "tests/pit_xmm_save.qma"),
    # ---- v5.59（task-34 D）：U01 / U02 的历史形状探针（差分档）----
    #
    # U01（§7.64）：`v.x + v.y` 两个 f64 字段相加，触发条件是**编译器内部**
    # 的 E_BIN vreg 编号顺序，源码层不可构造。本条是早期警报（正常编译器
    # 恒为 4/30/8），真正的移位复现实验见 docs/reports/PITFIX-REPORT.md §D。
    ("pit_u01_vreg_f64", "tests/pit_u01_vreg_f64.qma"),
    # U02（handoff/S1-BLOCKERS.md C-1）：同块 get → set → get 后 eprint 不许被吞
    # （stderr 判据由 CASES 的 compare_diag 一起比）。
    ("pit_u02_same_handle_get_set_get",
     "tests/pit_u02_same_handle_get_set_get.qma"),
    # U02 C-2：push 后继续读同一组句柄，不许 `vec index out of bounds`。
    ("pit_u02_push_then_read", "tests/pit_u02_push_then_read.qma"),
    # U02 C-3：平行表两种 push 顺序都要正确（反序是 S1 的规避形状）。
    ("pit_u02_parallel_push_order", "tests/pit_u02_parallel_push_order.qma"),
    # v5.59（task-33）：**自动向量化 v1**（SSE2 int64 归约，不靠 @simd）。
    # 夹具自身就把"向量段"与"变量上界的标量参照"逐位比较；这里的差分
    # （stage-0 是标量）是"stdout 与标量版逐字节相同"的另一半证据。
    # 负向夹具的产物逐字节不变，由 tests/auto_vec_test.py --baseline 判。
    ("auto_vec_sum", "tests/auto_vec_sum.qma"),
    # v5.69（memvec4）：自动向量化族 × 提前退出 / 累加器初值的语义面
    # （`_avxw_pre` 一族的"向量段 + 原 lowering"在 break/continue/return 下
    #  是否重复累加；与 stage-0 的 stdout 逐字节差分）。
    ("auto_vec_mul", "tests/auto_vec_mul.qma"),
    ("auto_vec_xmm", "tests/auto_vec_xmm.qma"),
    ("auto_vec_nomatch", "tests/auto_vec_nomatch.qma"),
    ("auto_vec_perf", "tests/auto_vec_perf.qma"),
    # v5.58（task-40）：**自动向量化 v2**（SSE2 int64 点积）。
    # 夹具内每段点积都与"变量上界的标量参照"逐位比较；这里的差分支
    # （stage-0 是标量 imul）是"stdout 与标量版逐字节相同"的另一半证据。
    ("auto_vec_dot", "tests/auto_vec_dot.qma"),
    # v5.59（task-46）：**自动向量化 v3**（vec[int] 运行期上界归约）。
    # 夹具里每段都配"同源标量版"（三语句循环，编译器不向量化它）逐位比较；
    # stage-0 是纯标量，所以这里的差分是"stdout 与标量版逐字节相同"的另一半
    # 证据。fail-fast 三种形态（`neg`/`over`/`overfrom` 参数）的 rc+stderr
    # A/B 由 tests/auto_vec_test.py 判。
    ("auto_vec_vec", "tests/auto_vec_vec.qma"),
    # v5.62（自动向量化 v5）：`mem_load64/mem_store64` 拷贝循环 → 批量拷贝
    # （b23_lcs 的整行回拷；小段 SSE2 movdqu、大段 ERMS rep movsb）。正夹具每段
    # 配同源 3 语句标量参照逐元素比较；负夹具（各缺一条形状判据）无 AVXM，
    # 产物与基线逐字节相同。产物 A/B、IR/机器码/性能判据由
    # tests/auto_vec_copy_test.py 判。
    ("auto_vec_copy", "tests/auto_vec_copy.qma"),
    ("auto_vec_copy_nomatch", "tests/auto_vec_copy_nomatch.qma"),
    # v5.63（自动向量化 v6）：Floyd 形状的 min-plus 行更新（`OP_AVXF`；x86
    # SSE4.2/SSE2 双路径运行期选，A64 NEON）。正夹具每段配同源标量参照逐元素
    # 比较，stdout 三端一致；负夹具（11 个近形函数各缺一条判据）无 AVXF、
    # 产物与基线逐字节相同。产物 A/B、两路运行期、XMM/f64、性能判据由
    # tests/auto_vec_floyd_test.py 判。
    ("auto_vec_floyd", "tests/auto_vec_floyd.qma"),
    ("auto_vec_floyd_neg", "tests/auto_vec_floyd_neg.qma"),
    # v5.64（自动向量化 v7，task-9）：AVXM 的宽度/步长扩展（8 位元素连续
    # 拷贝、stride=2/4 拷贝）与 `vec[int]` 运行期上界点积（`OP_AVXDP`）。
    # 正夹具每段配"多一条 let 的标量参照"逐元素/逐字节比较（含 canary），
    # 负夹具 11 个近形函数各缺一条判据（无 AVXM/AVXDP），另有运行期守卫
    # 回退（别名/自拷贝）与 XMM6/7 不被触碰。IR/机器码/产物 A/B/越界
    # fail-fast/三端一致性由 tests/auto_vec_ext_test.py 判。
    ("auto_vec_ext", "tests/auto_vec_ext.qma"),
    ("auto_vec_ext_neg", "tests/auto_vec_ext_neg.qma"),
    # 同一组形状的 A64 可编版：A64 上不向量化（本轮只接 x86-64），
    # x86-64 与 qemu-aarch64 的 stdout/rc 必须逐字节相同。
    ("auto_vec_ext_a64", "tests/auto_vec_ext_a64.qma"),
    # v5.62：`xmm_store` 非 16 字节对齐地址（stage-0 movdqu_mr 前缀 66→F3 修复）。
    ("xmm_unaligned", "tests/xmm_unaligned.qma"),
    # ---- M19（v5.58）：字面量界计数循环展开器 ----
    # 三条都是**真差分**（2 元组）：stage-0 没有展开器，qlmc 对匹配形状做
    # 4 倍展开 + 标量尾；两侧 stdout/rc（归一化 stderr）必须逐字节相同。
    # `unroll_probe` 另外是"同一算术的字面量界 vs 变量界"对照：结果必须相等，
    # 结构证据（irdump 的 ir= 比值）见 docs/reports/UNROLL-REPORT.md。
    ("unroll_basic", "tests/unroll_basic.qma"),
    ("unroll_order", "tests/unroll_order.qma"),
    ("unroll_probe", "tests/unroll_probe.qma"),
    # `unroll_bench` 无参只打两个校验和（-10000000 / 100000000000000），
    # 计时行只在带参数时打印 —— 所以是**真差分**（2 元组）。同机 A/B 的
    # 复现命令与数字见 docs/reports/UNROLL-REPORT.md。
    ("unroll_bench", "tests/unroll_bench.qma"),
    # M19b（task-41）：**运行期上界**（`for i in <字面量>..<形参/局部变量>`）
    # 展开。夹具覆盖 hi=0/1/2/3/4/5/8/9/16/17/18/33 与负上界、体内读 i /
    # 不读 i、if/else 体、lo 非零、上界是局部变量、体内改上界变量，以及
    # 三种不匹配形状；每个形状都带 `while` 手写未展开对照 + assert。
    # 真差分（stage-0 无展开器）是"与未展开版 stdout 逐字节相同"的外部证据。
    ("unroll_var", "tests/unroll_var.qma"),
    # v5.63（task-8）：形参界展开的**正/负向**夹具 + A/B 开关。
    #   `loop_unroll_param`：应该展开的形状（边界/读 i/不读 i/if-else/lo 非零/
    #   局部变量上界/两条携带链），每个都配 `while` 对照 + assert；
    #   `loop_unroll_neg`：**不应展开**的形状（上界被写、break/continue、
    #   体内 let、体内调用、体内访存、表达式上界、while、嵌套循环），
    #   v5.63 起"上界被写"也保守拒绝。这两个文件在 CASES 里做 stage-0 vs
    #   qlmc 的 stdout/rc 真差分；**产物**层面的判据（默认必须展开 /
    #   负向默认与 `--no-unroll` 逐字节相同）由 `tests/unroll_ab_test.py` 判。
    ("loop_unroll_param", "tests/loop_unroll_param.qma"),
    ("loop_unroll_neg", "tests/loop_unroll_neg.qma"),
    # v5.60（task-38）：**标量 if-conversion（cmov）**。
    # 正夹具覆盖 if/else 两端纯表达式、无 else 的保护增量、常量在左、
    # 条件读目标自身、目标溢出到帧槽；CASES 的判据是 stage-0 与 qlmc
    # 各编一次 PE、stdout + rc 逐字节相同 —— 这正是 cmov 不能改变语义的
    # 直接证据（产物字节会变，所以只能比行为）。
    # 负夹具的**产物**必须逐字节不变（新 opcode 不许在非匹配形状上出现），
    # 由 docs/reports/IFCONV-REPORT.md 的 A/B 判据钉住。
    ("ifconv_basic", "tests/ifconv_basic.qma"),
    ("ifconv_nomatch", "tests/ifconv_nomatch.qma"),
    # P0 回归（task-44）：两臂读目标变量的 if/else 不得 if-conversion。
    # 产物里主循环 4 份副本必须是 4 条 JCMPI，不是 4 条 CMOVC（b35 形状）。
    ("ifconv_b35like", "tests/ifconv_b35like.qma"),
    # v5.59（task-47）：**标量 codegen**（模归纳扩展 + 常量除数零守卫消除）。
    #
    # 夹具内部把"命中新优化的写法"与"参数化标量参照"逐段比较（见文件头
    # 注释），CASES 的判据是 stage-0 与 qlmc 各编一次、stdout + rc 逐字节
    # 相同 —— 这是"两项改动都不许改变可观察行为"的直接证据（产物字节会变，
    # 所以只能比行为）。覆盖 b62 同形、正/负 i、大常量、k=±1、除数
    # 1/2/3/5/7/64/-5、INT64 边界、循环携带依赖、步长非 1、不匹配形状。
    ("scalar_opt_b62like", "tests/scalar_opt_b62like.qma"),
    # v5.59（task-50）：**字符串运行时快路径**（int↔str 与短串拼接）。
    # 夹具覆盖 |v|<2^32 的两位一组/乘倒数路径、>=2^32 的原除法回退、
    # INT64_MIN/MAX、4 位块的 (INT64_MAX-9999)/10000 边界、前导零/'+'、
    # 长度 1..20 的拼接（<=32 走内联精确拷贝、>32 回退 __memcpy）、
    # 10^5 个 31 位与 2×10^4 个 64 位伪随机往返（零失配才打印 0）。
    # CASES 的判据是 stage-0 与 qlmc 各编一次 PE、stdout + rc 逐字节相同。
    ("str_runtime", "tests/str_runtime.qma"),
    # v5.60（task-69）：**条件存储选择**（max/min store-select 的 if-conversion）。
    # 正例覆盖 `if a>b {store a} else {store b}`（max）、`<`（min）、
    # 反序映射（`if a>b {store b} else {store a}`）、常量下标；负例覆盖两臂
    # 地址不同 / 缺 else / 值不是比较操作数 / 不同 base / f64 条件。
    # 判据是 stage-0 与 qlmc 各编一次、stdout + rc 逐字节相同 —— 转换改变
    # 了产物字节（内层由 `cmp+jcc+两条 store` 变成 `cmp+cmov+一条 store`），
    # 所以只能比行为；结构证据与 b23 性能见 docs/reports/STORE-SELECT-REPORT.md。
    ("store_select", "tests/store_select.qma"),
    # ---- v5.59（task-51）：§7.74 的两行能力缺口收口 + 它们解锁的既有夹具 ----
    #
    # `float` 别名（= f64）与 `len([N]T)` 以前只有 stage-0 支持：qlmc 分别报
    # `未知类型 float` / `len() 只支持 str 与 vec`（rc=2）。两条修掉之后，
    # 以前被这两条挡在 CASES 外的**既有**根夹具也能进差分档了 ——
    # `t23_float`/`t148_f64_xmm` 全篇写 `float`，`t16_arrays`/`t36_arrparam`
    # 用 `len(定长数组)`。六条都先跑过 `tools/dev/diff_sweep.py` 四格
    # （stage-0 PE / qlmc PE / stage-0 ELF / qlmc ELF），24/24 格 OK、
    # stdout + rc 全一致才登记；`pit2_*` 是本次的两个专项探针。
    # v5.70（r5-c / MEMVEC5）：G3「`.get` 越界检查句柄副本收敛」的**语义护栏**。
    # 立项假设（`JCMPVLEN` 前紧贴一条 `LOAD/LOADD`）已被实测证伪 —— 全语料
    # 290 处检查里紧贴装载 0 次，pass 是死代码（见
    # docs/reports/MEMVEC5-REPORT.md §2）。本夹具把 b37 那种
    # "while + .get + .set 混合"的形状钉进差分档：一旦将来的 lowering /
    # 发射器真的让 `b` 改指副本并且改错了（尤其是 push 扩容前抓的旧指针），
    # stdout 就会分叉。IR 层的"熔断器"判据在 `tests/get_len_reuse_test.py`
    # （断言"0 处 b == 某个 LOAD/LOADD 的 dst"；真出现该形状时它会 FAIL
    # 并提醒开始量收益）。
    ("s_get_len_reuse", "tests/s_get_len_reuse.qma"),
    ("pit2_float_alias", "tests/pit2_float_alias.qma"),
    ("pit2_len_array", "tests/pit2_len_array.qma"),
    ("t23_float", "tests/t23_float.qma"),
    ("t148_f64_xmm", "tests/t148_f64_xmm.qma"),
    ("t16_arrays", "tests/t16_arrays.qma"),
    ("t36_arrparam", "tests/t36_arrparam.qma"),
    # v5.60（task-70）：**调用 codegen 窄清理的行为钉**。三种形态（实参装配
    # `var±const`、自递归调用结果直通唯一消费者、函数体 `mov+add/sub imm`）
    # 在本版都未达性能门槛/已回退（docs/reports/CALL-CODEGEN-V2-REPORT.md），但夹具保留：
    # 它把这三类形状的可观察行为钉在差分档里，后续 rec-inline / addr-fold
    # 改动必须继续逐字节一致。覆盖 disp8 边界（-128/127/-129/128）、双实参、
    # 帧槽源、ADD/SUB/MUL/BINI/RET/ARG 六种结果消费者、非调用点函数体形态。
    ("call_codegen2", "tests/call_codegen2.qma"),
    # v5.60（task-57）：常量左置强度削减 + BINI→LEA peephole。夹具每段都把
    # 优化路径的结果与"运行期常量"参照对比（bad=0），并覆盖 imm32 两端、
    # INT64 回绕、b13 同形 `3*n+1`、dst==src、非交换律不交换、lea 不写
    # 标志位（结果参与比较）。CASES 再钉一遍与 stage-0 的 stdout 差分。
    ("lea_peephole", "tests/lea_peephole.qma"),
    # v5.60（task-83）：常量左置 MUL 的**形状收窄**回归。leav2 把 `3 * n`
    # 交换成单条三操作数 `imul`，b66_integrate 因此慢 10.5%（逐指令证据见
    # docs/reports/B66-REGRESSION-REPORT.md）；修法是"只有乘数是 2 的幂才交换，其余保留
    # v5.59 的 CONST + MUL"。本夹具锁住 b66 同形积分循环（acc=999992）、
    # 3/5/7/9/11/16/0/±1/负常量在 INT32/INT64 边界上的左置 vs 右置逐位一致、
    # 归纳变量 `3*i` 形状、仍允许交换的 ADD/AND/OR/XOR，以及乘法结果参与
    # 比较/分支。CASES 判据是 stage-0 与 qlmc 各编一次、stdout + rc 逐字节同。
    ("b66_regression", "tests/b66_regression.qma"),
    # v5.60（task-73）：**shift→op copy coalescing**（x86-64 窄口径）。
    # 正例覆盖 b81 同形（`r=(r<<1)|(v&1); v=v>>1`）与 | + ^ & 四种写回、
    # 三种移位（<< >> >>>）、BINI 立即数写回；负例覆盖源被多次读、shift
    # 结果在 op 之后还被读（跨调用/多次使用）、u8/u32 窄宽度、移位量 != 1、
    # 运行时移位计数（CL 路径）。CASES 的判据是 stage-0 与 qlmc 各编一次 PE、
    # stdout + rc 逐字节相同 —— 命中后少发两条 reg-reg mov、产物字节会变，
    # 所以只能比行为；"非匹配形状产物逐字节不变"由 docs/reports/COPY-COALESCE-REPORT.md
    # 的 A/B 记数钉住。
    ("copy_coalesce", "tests/copy_coalesce.qma"),
    # v5.60（task-74）：**64 位 store 值直出**（`_emit_ir_case_stored` 不再无条件
    # `mov rcx,值`）。夹具把算术值 / load 拷贝 / if-else 两臂 / 调用结果 /
    # 定长数组下标写 / 字节 store（必须仍走 RCX）/ INT64 边界各钉一遍，
    # 每段与独立参照值对比 bad=0。产物字节会变（每处 64 位 store 少一条 mov），
    # 所以 CASES 比行为：stage-0 与 qlmc 各编一次，stdout + rc 逐字节相同。
    ("store_direct", "tests/store_direct.qma"),
    # v5.60（task-71）：内层寻址折叠（load→MUL 内存操作数、内存目的 ADD、
    # R12 作 SIB index）。夹具每段把折叠路径的结果与**独立重算的参照**
    # 逐位对比（bad=0），并覆盖负向形状（load 用两次、ADD 结果跨 store
    # 存活、读写地址不同、字节访存、f64）与 INT64 回绕。
    ("addrfold", "tests/addrfold.qma"),
    # v5.62（task-116/125）：A64 网络 gate/udp 两侧可编可跑（tcp 依赖 stage-0 无的 tcp_peer_raw，不登记）
    ("a64_net_gate", "tests/a64_net_gate.qma"),
    ("a64_net_udp", "tests/a64_net_udp.qma"),
    # v5.60（task-91）：**print 调用后的临时值必须溢出**（P1 静默错值）。
    # `_opt_cse` 把 `print(a+b)` 与 `return a+b` 里的同一表达式合成一个临时
    # vreg；该 vreg 跨 OP_PRINT（内部发 print 运行库 call）存活时必须溢出
    # 到帧槽。修前 `_alloc` 的 cp[] 屏障清单漏了 OP_PRINT/OP_SYSCALL，临时值
    # 留在 R8-R11 被 print 清掉 → stage-0 打 `10 30 30`、qlmc 旧版打 `10 20 0`。
    # CASES 判据：stage-0 与 qlmc 各编一次 PE，stdout + rc 逐字节相同（夹具
    # 里另用 assert 钉住绝对值，防止"两边一起错"）。
    ("cse_call_barrier", "tests/cse_call_barrier.qma"),
    # v5.61（P0 块作用域）：`let` 绑定的作用域是**语句所在的块**（规范
    # docs/02-language.md「作用域」），`for`/`foreach` 的循环变量属于循环
    # 语句自己。修前 qlmc 的 `_lower_block` 从不 pop `vmap`，块内 `let`
    # 会盖掉外层同名变量到函数结束：
    #   `let x=1; if true { let x=2 print(x) }; print(x)` → `2 2`（应 `2 1`）；
    #   `let mut i=99; for i in 0..3 {}; print(i)` → `3`（应 `99`）；
    #   嵌套同名循环内层结束后读到内层泄漏的 i（应恢复外层）。
    # 顺带收 `let x = x + 1`：初值必须看到**前一个** x（修前 `_new_var` 先 bind
    # 再降初值，读到未赋值的自己）。夹具每段 assert 钉死期望值；CASES 判据是
    # stage-0 与 qlmc 各编一次 PE、stdout + rc 逐字节相同。
    ("scope_blocks", "tests/scope_blocks.qma"),
    # v5.61（task-101）：**LICM 外提值跨 print 必须溢出/不提**（P0 静默错值）。
    # `_opt_licm` 把循环体内的不变量算术 `k*3` 外提到循环头之前，外提值落在
    # R8（临时池），活跃区间跨循环体内的 OP_PRINT；修前 `_alloc` 的 cp[] 屏障
    # 清单、`_licm_has_call`、`_load_hoist_one` 的 callish 都不含 PRINT/SYSCALL，
    # 于是不溢出 → 被 __print_i64/__i64_fmt 改写，第二轮起读到垃圾。
    # 最小复现 ELF `22 1 1 24` / PE `22 33 33 88`（正确 `22 22 22 66`）。
    # CASES 判据：stage-0 与 qlmc 各编一次 PE，stdout + rc 逐字节相同；夹具里
    # 每段返回值另用 assert 钉绝对值。**stdout 还由下面的专项按硬编码期望
    # 逐字节比对（PE + ELF 双格）**，所以 print 的字节本身也在判据里。
    ("licm_print_clobber", "tests/licm_print_clobber.qma"),
    # v5.61（task-109）：**eprint(x) 的类型渲染**。修前 `_bi_lower_eprint` 把
    # 实参原样当 str 指针传给 `RT_EPRINT`（= `__eprint_str`），`eprint(1)` /
    # `eprint(true)` / `eprint(1.5)` 三端全崩（ELF SIGSEGV / PE page fault /
    # arm64 SIGSEGV），只有 `eprint(str)` 可用。本套件同时比 stderr（归一化后），
    # 正好是该缺陷的判据；另有独立于 stage-0 oracle 的硬编码块（PE+ELF 双格）。
    ("eprint_types", "tests/eprint_types.qma"),
    # v5.61.1（task-107）：stage-0 循环展开行程数（<= 上界少算 1）。
    ("stage0_unroll_trip", "tests/stage0_unroll_trip.qma"),
    # v5.61.1（task-117，差分模糊 v2 命中）：无载荷 enum **字面量当值用**
    # 时载荷字未清零 → `e == Sh.Dot` 的整块 16 字节 memcmp 读到栈残值，
    # 三端（ELF/PE/A64）假阴性。`_lower_expr` 的 E_ENUMCTOR 分支补清零。
    ("enum_literal_eq", "tests/enum_literal_eq.qma"),
    # v5.62（task-120）：运行时内存拷贝向量化的边界矩阵。`__memcpy` 改成
    # 分级实现（<16 B / 16..255 B 的 32B movdqu / 256 B..4MB 的 rep movsb /
    # >=4MB 回 32B），`__memmove` 改成 32B 反向（语义不变，仍是文档化的
    # 反向批量拷贝；`dst < src` 走旧 8B 路径）。两条夹具都由"手写参照循环"
    # 给出期望值，不依赖被测例程，覆盖 0..80 全尺寸、各档交界
    # （15/16/17、31/32/33、255/256/257、4MB）、非对齐源/目的、哨兵字节。
    # v5.64（task-10）：`dst < src` 三分支与分级档位精确边界（32B/2MB/4MB）；
    # push 尾复制（tail duplication）后 len/元素/扩容/clear/聚合元素语义不变。
    ("mem_copy_edge", "tests/mem_copy_edge.qma"),
    ("mem_move_overlap", "tests/mem_move_overlap.qma"),
    ("vec_push_edge", "tests/vec_push_edge.qma"),
    # v5.62（task-127）：精确整除强度削减 + **取址逃逸常量源 P0**。形状是
    # `if x % 2^k == 0 { ... x / 2^j ... }`（1 <= j <= k）：守卫融合成
    # FLAG_TEST 后落空块里的 DIVC/MODC 折成单条 `sar` / 常量 0（x 是 2^j 的
    # 倍数时向零截断除法与算术右移逐位相同，含负数）。同一夹具钉住 P0：
    # 取址逃逸的帧槽变量曾被当常量源（`&y` 传进被调后 `y/2` 仍是旧值），
    # 现在 `_nn_escaped` 挡住三处 `cok.set`。负向段（x%3、x%2!=0、x 取址）
    # 要求产物与基线逐字节相同。
    ("b13_div_exact", "tests/b13_div_exact.qma"),
    # v5.63（task-5）：标量 codegen 三条窄口径 pass 的形状/负向覆盖。
    # 正向钉 P-A（MOV 就地化）、P-B（链式累加扩 MUL）、P-C 候选地址形状；
    # 负向钉取址逃逸、循环内二次写、2^64 回绕、指针别名、条件写 phi。
    # 判据：stage-0 与 qlmc 的 stdout/rc 逐字节相同，且夹具内 assert 全过。
    ("loop_induct_pos", "tests/loop_induct_pos.qma"),
    ("loop_induct_neg", "tests/loop_induct_neg.qma"),
    # v5.64（task-7）：标量 codegen 窄修批（回边短跳 / `sar $1` 后置零测试
    # 消除 / 3 条链就地化）的正负夹具。正向钉 b47/b85 的 popcount 逐位循环、
    # b74 的多项式内层、b78 的数位求和三种形状；负向钉负被移数、INT64_MIN、
    # 2^64 回绕、变量除数/上界、u8/i32 窄类型、别名与 break/continue 回边。
    # 判据与既有夹具相同（stage-0 vs qlmc 的 stdout/rc 逐字节），另由
    # `tests/scalar2_test.py` 补 `--no-scalar2` 逐字节与短跳形状检查。
    ("scalar2_popcount_pos", "tests/scalar2_popcount_pos.qma"),
    ("scalar2_popcount_neg", "tests/scalar2_popcount_neg.qma"),
    ("scalar2_poly_pos", "tests/scalar2_poly_pos.qma"),
    ("scalar2_poly_neg", "tests/scalar2_poly_neg.qma"),
    ("scalar2_digits_pos", "tests/scalar2_digits_pos.qma"),
    ("scalar2_digits_neg", "tests/scalar2_digits_neg.qma"),
    ("scalar2_jcc_neg", "tests/scalar2_jcc_neg.qma"),
    # ---- v5.65（task-14）：**运行时边界/漏洞审计夹具** ----
    #
    # 每条都钉一个"运行期必须 fail-fast"或"必须是已定档语义"的边界，
    # 判据仍是 CASES 的 stdiff（stage-0 vs qlmc：stdout + rc + 归一化 stderr
    # 逐字节相同）。三端（x86 ELF / PE / qemu-aarch64）另由
    # `tools/dev/a64_exec_sweep.py` 与本节 §"三端 fail-fast" 段复核。
    #
    # ① 下标越界三类（数组 / vec / substr）：rc=1 + 诊断，不是静默读越界内存。
    ("robust_arr_bounds3", "tests/robust_arr_bounds3.qma"),
    ("robust_vec_bounds", "tests/robust_vec_bounds.qma"),
    ("robust_substr_bounds", "tests/robust_substr_bounds.qma"),
    # ② 堆耗尽：1 GB 申请超过两侧上限 → OOM 诊断 + rc=1。
    #    **修前** PE 是页故障（wine 崩在 ntdll）、ELF 是静默 exit 3。
    ("robust_oom_alloc", "tests/robust_oom_alloc.qma"),
    # ③ 巨型 vec 申请（2e8 元素 = 1.6 GB）走同一条 OOM 出口。
    ("robust_oom_vec_new", "tests/robust_oom_vec_new.qma"),
    # ④ f64 -> int 的边界**契约**（NaN/Inf/±2^63 → INT64_MIN）：
    #    这是已定档语义（`tests/a64_f64.qma` 同口径），不是"未定义行为"。
    ("robust_f64_toint_edge", "tests/robust_f64_toint_edge.qma"),
    # ⑤ **正向对照**：uint64 上界内的字面量必须继续被接受（`0xFFFF…FF` = -1）。
    #    新增的"超大常量拒绝"判据只能拒"连 64 位都装不下"的。
    ("robust_int_wrap_ok", "tests/robust_int_wrap_ok.qma"),
    # ⑥ `mem_copy` 的重叠语义 = memmove（两方向结果都钉住），不是 C memcpy 的 UB。
    ("robust_mem_copy_overlap", "tests/robust_mem_copy_overlap.qma"),
    # v5.70（性能收敛 R4）：**整行回拷**语义的正控 + 三组负控。
    # ① 两个不同 vec 的整行回拷（内容必须正确）；
    # ② **同一 vec 两个偏移互相拷**（重叠：必须与标量前向逐位相同，
    #    批量搬字节不许把这里搬成 memmove 语义）；
    # ③ 空区间（B < k0）；④ 指针变量二次赋值。
    #
    # 实现（`OP_ROWCPY` / `_rowcpy_pre` / `RT_MEMCPYG`）已因**墙钟 +21%**
    # 撤回（`6e10d70c`，见 `docs/reports/PERF-R4-REPORT.md` §3）；本夹具
    # 作为"将来重做整行拷贝"的验收靶保留 —— ② 是唯一可能静默错值的入口。
    ("s_row_copy", "tests/s_row_copy.qma"),
    # ⑦ **正向对照**：源文件必须是合法 UTF-8，但字符串字面量里的 `\xNN`
    #    仍要能产出任意原始字节（`str` 是字节串）。
    ("robust_utf8_runtime", "tests/robust_utf8_runtime.qma"),
    # ---- v5.67（DEFECTS-ROUND3 D1）：`INT64_MIN / -1` 的三端分叉 ----
    #
    # **刻意不进 CASES 差分表**（本轮修正）：CASES 的判据是"stage-0 与 qlmc
    # 产物逐字节相同"，而这条缺陷的**期望值本身就是我们正在修的行为** ——
    # stage-0（参考编译器）**没有**溢出守卫，它走 `idiv` 抛 #DE、wine 弹
    # 调试器（实测 rc=148）；qlmc 修好后是 fail-fast rc=1。两边必然不同，
    # 进 CASES 只会制造一条"永远红"的台账差分红。
    #
    # 正确的口径是**只钉 qlmc 自己**：见下文 "INT64_MIN/-1 溢出守卫：三端同
    # 诊断同 rc" 块（PE / ELF / arm64 逐格比对硬编码 stdout + rc + stderr）。
    # 这与 `slice_f64_cmp`（stage-0 的 slice-of-f64 元素装载同样是坏的）同一
    # 处置原则：**参考实现也错时，不许拿它当 oracle**。
    # ---- v5.66（task-38）：**类型关键字补口**（07-gaps §7.74） ----
    #
    # 修前 qlmc 三处报"未知类型 …"（rc=2）而 stage-0 正常：
    #   * `i64`  —— stage-0 的 CTYPE 里就是 int64_t，与 `int` 同码；
    #   * `byte` —— 参考实现走 `CTYPE.get(name, "int64_t")` 兜底，**不是 u8**
    #               （`let b: byte = 300` → 300、`255+1` → 256，无截断）；
    #   * `-> void` —— 与"无返回标注"等价（TY_VOID 早已存在，只是没解析）。
    # 夹具覆盖局部/形参/返回/struct 字段/vec 元素/闭包返回位，并把上面两条
    # 语义（i64==int、byte 无截断）钉住；`u64`/`f32` 是真语义缺口，不进 CASES
    # （qlmc 明确拒绝，见 docs/reports/TYPE-ALIAS-REPORT.md §5）。
    ("pit3_type_alias", "tests/pit3_type_alias.qma"),
    # ---- LICM-R4（v5.70）：vec 句柄装载外提的两个差分夹具 ----
    #
    # 这两个夹具此前是「零引用」—— 只被 LICM-R4 的 agent 手工编跑，于是
    # `tools/dev/check_cases.py` 的棘轮从 108 涨到 110。登记进 CASES 才是它们
    # 的正确归宿：两边都正确（基线编译器上 10/10 与 14/14 全绿），所以它们是
    # **纯扩覆盖**，红了就说明有真分叉。
    #
    # `load_hoist_break`：`break` 形状下 vec 数据块基址外提的 10 个形状
    # （主形状 / get 在 break 前后 / 永假 / 永真 / 出口再用 / 嵌套 / 体内
    # 元素写 / break 后 push），外加体内 push 与别名写两个负向控制。
    # 它钉住的判据见 docs/reports/LICM-R4-REPORT.md §1。
    ("load_hoist_break", "tests/s_load_hoist_break.qma"),
    # `licm_handle`：**句柄拷贝 / 句柄重载**的 LICM 正控 + 负控。正控 p1–p8
    # 是形参句柄 + 循环内多次 `.get/.set`（体内无调用、无 push）；负控 n1–n6
    # 是体内 push / 循环内重定义句柄 / 别名 push / 体内调用 / 体内 clear /
    # 0 次迭代 —— 这些形状外提会改变语义，**必须保持现状**。
    # 判据见 docs/reports/LICM-R4-REPORT.md §2/§4。
    ("licm_handle", "tests/s_licm_handle.qma"),
    # ---- v5.70（DEFECTS-R5 §1）：**表达式求值次序**契约的三端差分夹具 ----
    #
    # 契约（`docs/02-language.md` §6.6）：**操作数自左向右**。修前 qlmc 的
    # `_lower_expr` 对 `E_BIN` 先求值右操作数（"v2.15 的差分口径"），stage-0
    # 的 `lower_binop` 一直是左到右 —— 于是
    #   `s = s + a.get(k) + bump(a)`（bump 里 `v.set(0, get(0)+1)`）
    # 两个参考实现给出 **273 / 272** 两个答案（静默错值 + 两侧分叉）。
    #
    # 本夹具 d1–d11 把 11 个形状钉住（每格断言里硬编码期望值，**不依赖另一
    # 侧**）：d1/d2/d4 是「读同一块 vec + 有副作用调用」的三种嵌套（`s +` 前缀
    # / 纯双层 / 调用返回值参与运算）；d5/d9/d10 是**正控**（纯形状、短路不
    # 求值右侧）；d6 是**实参次序**；d7 用内建 `mem_store64` 钉"判据不能只认
    # 用户函数"；d8 是方法调用 + 读同一 vec；d3/d11 钉短路两侧都读同一块 vec。
    # 修前基线的实测：d1 273 / d2 273 / d4 409 / d8 214（其余一致，正控全绿）。
    #
    # 三端（ELF 直跑 / PE 走 wine / arm64 走 qemu-aarch64）的 stdout+rc 逐字节
    # 一致，由 `tools/dev/three_end.sh`（三端门禁）与报告里的证据表单独判；
    # 本夹具进 CASES 负责"两侧编译器同源码同答案"的真差分。
    ("eval_order", "tests/eval_order.qma"),
]


# v4.300：**归一化后仍不一致的已知诊断分叉**（真分叉，但本版不修）。
#
# 判据是棘轮：条目还在却已经不分叉 → 门禁直接红，强制删除过期条目。
# **平台差异不要登记在这里**（那属于平台允许清单，不是"两个编译器分叉"）。
#
# v4.302：**已清空** —— 最后一条 `rt_elf`（§7.52：qlmc 的 args() 返回
# `vec[str]`、stage-0 返回 `[]str`，越界消息不同）已随 qlmc 的 args()
# 改成 slice 而消失。机制保留给将来：新增条目必须写清原因，修好后必须删除。
KNOWN_DIAG_DIFF = {}


# v5.6：**每一条新增的语言级检查，都必须有一条“两侧都拒绝”的断言。**
#
# 为什么单独建表：差分夹具（CASES）只能发现“两侧行为不同”，发现不了
# “两侧都错”或“只有一侧被修”。v5.0 的 `let` 不可变检查就是这么漏的——
# qlmc 侧做了、stage-0 侧没做，而当时没有任何门禁要求“两侧都拒绝”，
# 于是在 v5.0 之后重新制造了一个分叉。以后新增语言级拒绝，都在这里
# 追加一行；判据固定为：
#   * stage-0 rc=1（CLI 的 SyntaxError 惯例）
#   * qlmc    rc=2（qlmc 编译期错误惯例）
#   * 去掉 CLI 前缀后的消息体**逐字节相同**（含 `line N:`）
# 最后一项是 (相对仓库根的源码, stage0_rc, qlmc_rc, 期望正文)。
NEGATIVE_BOTH_SIDES = [
    # v5.71（DEFECTS-R6 §2）：裸 `{}` 语句块。修前两侧都拒绝，但正文完全不同
    # （stage-0 `意外的记号 '{'` / qlmc `期望表达式`）且都不指向真正的原因；
    # 现在两侧给同一段正文 + 同一个行号（`{` 那一行）。
    # **行号 = 那条 `{` 所在行**（夹具改行就要跟着改这里：只锁正文，不锁
    # 行号会让"报错行漂到别处"这个真实回归漏过去）。
    ("bare_block", "tests/bad/bare_block.qma", 1, 2,
     "line 17: 本语言没有独立的 {} 语句块："
     "{ 只跟在 fn/if/else/while/for/match/arena 之后"),
    ("let_rebind", "tests/bad/let_rebind.qma", 1, 2,
     "line 7: 不可变绑定 x 不能重新赋值（若需重绑定请写成 `let mut x`）"),
    ("let_rebind_compound", "tests/bad/let_rebind_compound.qma", 1, 2,
     "line 7: 不可变绑定 x 不能重新赋值（若需重绑定请写成 `let mut x`）"),
    ("let_rebind_defer", "tests/bad/let_rebind_defer.qma", 1, 2,
     "line 8: 不可变绑定 x 不能重新赋值（若需重绑定请写成 `let mut x`）"),
    # v5.61（P0 块作用域）：块内 `let mut x` **不得**外泄到块外。外层是
    # 不可变 `let x`，块后的 `x = 7` 必须拒绝。v5.6–v5.60 期间两侧都按
    # qlmc 的**函数级绑定**（vmap 不随块弹出）实现，这条曾被**错误放行**；
    # 现在 qlmc lowering 与 stage-0 解析器都按块作用域，两侧仍拒绝且同文。
    ("let_rebind_shadow", "tests/bad/let_rebind_shadow.qma", 1, 2,
     "line 16: 不可变绑定 x 不能重新赋值（若需重绑定请写成 `let mut x`）"),
    # v5.13（收 §7.63）：顶层函数重复定义。stage-0 原本静默接受、qlmc 拒绝；
    # 现在两侧都拒绝，且行号与正文逐字相同。
    ("dup_fn", "tests/bad/dup_fn.qma", 1, 2, "line 8: 函数重复定义 f"),
    # ---- v5.9：12 条反向分叉的镜像收口（stage-0 有、qlmc 原本没有）----
    # 判据与上面相同：两侧 rc 按各自惯例失败，且去掉 CLI 前缀后的正文逐字相同。
    ("bound_body_exceed", "tests/bad/bound_body_exceed.qma", 1, 2,
     "line 4: 泛型 less 的模板体对 T 使用了 <，但约束只声明了 Eq"
     "——请写成 [T: Eq + Ord]（Ord = 整数/浮点/str（可比较大小））"),
    ("bound_enum_eq", "tests/bad/bound_enum_eq.qma", 1, 2,
     "line 12: 泛型 same 的类型参数 T 声明了约束 Eq（整数/浮点/bool/str（可判等）），"
     "实参 Color 不满足"),
    ("bound_struct_ord", "tests/bad/bound_struct_ord.qma", 1, 2,
     "line 14: 泛型 my_min 的类型参数 T 声明了约束 Ord（整数/浮点/str（可比较大小）），"
     "实参 P 不满足"),
    ("bound_unknown", "tests/bad/bound_unknown.qma", 1, 2,
     "line 4: 泛型函数 pick 的类型参数 T 用了未知约束 Foo——可用：Ord / Eq / "
     "Num / Bit / Show，或本文件声明的 interface（interface 与 impl 必须同源文件）"),
    ("ffi_str_param", "tests/bad/ffi_str_param.qma", 1, 2,
     "line 6: @ffi 函数 'lstrlen' 的形参 'p' 类型是 str——FFI 只接受 "
     "int/bool/f64/f32。str 请改声明为 int 并传 cstr(s)；缓冲区请用 "
     "mem_alloc 并传指针"),
    ("ffi_struct_param", "tests/bad/ffi_struct_param.qma", 1, 2,
     "line 8: @ffi 函数 'box' 的形参 'p' 类型是 Point——FFI 只接受 "
     "int/bool/f64/f32。str 请改声明为 int 并传 cstr(s)；缓冲区请用 "
     "mem_alloc 并传指针"),
    ("modver_major", "tests/bad/modver_major/main.qma", 1, 2,
     "main.qma: import lib 要求版本 >= 2.0.0（同 major 2），实际是 1.4.0"
     "（lib.qma）——版本不兼容"),
    ("modver_nodecl", "tests/bad/modver_nodecl/main.qma", 1, 2,
     "main.qma: import lib 要求版本 >= 1.0.0，但 lib.qma 没有声明版本"
     "——请在它开头写 module <名字> \"x.y.z\""),
    ("pub_hidden", "tests/bad/pub_hidden/main.qma", 1, 2,
     "main.qma: 引用了非 pub 声明（1 处）：'hidden_fn' <- pub_hidden_lib.qma。"
     "请在对方声明前加 pub 导出，或改在本模块内使用"),
    # v5.36：**当值/回调传递**与直接调用同罪（stage-0 v1.43 的 `name` 叶子
    # 口径）。v5.11 修 sse_demo 误报时不能把这条一起放宽 —— 放宽就是新的
    # 反向分叉（qlmc 接受 / stage-0 拒绝）。
    ("pub_hidden_cb", "tests/bad/pub_hidden_cb/main.qma", 1, 2,
     "main.qma: 引用了非 pub 声明（1 处）：'hidden_cb' <- pub_hidden_cb_lib.qma。"
     "请在对方声明前加 pub 导出，或改在本模块内使用"),
    ("neg_str", "tests/bad/neg_str.qma", 1, 2,
     "一元 - 不能用于 str（需先 to_int 或加括号）"),
    ("nonexhaustive", "tests/bad/nonexhaustive.qma", 1, 2,
     "match 不穷尽：Color 缺少变体 Blue（或加 `_` 通配臂）"),
    ("wildfirst", "tests/bad/wildfirst.qma", 1, 2,
     "`_` 通配臂必须是 match 的最后一臂（否则后面的臂不可达）"),
    # ---- v5.23：返回类型检查（两侧同文；stage-0 rc=1 / qlmc rc=2）----
    ("return_type_mismatch", "tests/bad/return_type_mismatch.qma", 1, 2,
     "line 7: 返回类型不匹配：函数 f 声明返回 int，实际返回 str"),
    ("return_bare_nonvoid", "tests/bad/return_bare_nonvoid.qma", 1, 2,
     "line 8: 返回类型不匹配：函数 f 声明返回 int，但 return 没有返回值"),
    ("return_missing", "tests/bad/return_missing.qma", 1, 2,
     "line 7: 返回类型不匹配：函数 f 声明返回 int，但函数结尾缺少 return"),
    # ---- v5.35 登记的反向分叉：返回 `[]T` 不接受定长数组（逃逸语义，两侧同文）----
    # 类型检查的放行表允许数组作为 `[]T` 的来源（`slice_of(数组)`），但
    # **返回处**构造视图会指向本帧数组，RET 后悬垂 —— stage-0 在降级阶段
    # 拒绝，qlmc 以前漏了这条，按聚合值把 a[0]/a[1] 当 {ptr,len}（静默错值）。
    # 两条分别钉 S_RETURN 的变量路径与 E_ARRLIT 特判路径。
    ("return_array_to_slice", "tests/bad/return_array_to_slice.qma", 1, 2,
     "函数返回类型是切片，return 的表达式类型不匹配"),
    ("return_arrlit_to_slice", "tests/bad/return_arrlit_to_slice.qma", 1, 2,
     "函数返回类型是切片，return 的表达式类型不匹配"),
    # ---- v5.42：v1.84 所有权检查（视图生命周期 / 写别名）在 qlmc 侧补齐 ----
    # 三条都是 v5.39 §六登记的既有反向分叉（stage-0 拒绝、qlmc 接受）。
    # stage-0 的这两条诊断**不带行号**，所以正文从 `fn:` 开始；两侧正文逐字
    # 相同，只有 CLI 前缀各留。
    ("own_alias_write", "tests/bad/own_alias_write.qma", 1, 2,
     "main: 视图 `s` 与 `t` 指向同一底层存储（a），范围可能重叠且二者都被写入"
     "（别名写）"),
    ("own_nested_match", "tests/bad/own_nested_match.qma", 1, 2,
     "pick: 返回的视图 `slice_of(…)` 指向本帧栈存储（a）；函数返回后该存储失效"
     " → 悬垂"),
    ("own_slice_escape", "tests/bad/own_slice_escape.qma", 1, 2,
     "tail: 返回的视图 `slice_of(…)` 指向本帧栈存储（a）；函数返回后该存储失效"
     " → 悬垂"),
    # ---- v5.49：§7.75 复核 —— `return slice_of(局部数组)` 悬垂 ----
    # v5.39 登记时 qlmc 还接受（那时 `_own_*` pass 尚未实现）。v5.44 的
    # `_own_view_of` 把 `slice_of(x)` 解析成 `_own_place(x)`，局部定长数组
    # → OV_STACK，`S_RETURN` 处报同文诊断，**这条早已覆盖**；但 v5.44 只补了
    # match 臂与值语义形参两条夹具，没有回归「局部数组直返」，§7.75 便一直
    # 挂在文档里。本版补夹具钉住：两侧 rc 各自符合惯例、正文两行逐字相同。
    ("return_sliceof_local_array", "tests/bad/return_sliceof_local_array.qma", 1, 2,
     "make: 返回的视图 `slice_of(…)` 指向本帧栈存储（a）；函数返回后该存储失效"
     " → 悬垂"),
    # ---- v5.55（S2）：`parfor` 的归约形状 —— 两侧同文响亮拒绝 ----
    # 修前：f64 归约在一侧**静默错值**（stage-0 打印 0、rc=0）、另一侧
    # **编译器自己崩**（qlmc `vec index out of bounds` rc=5）；"没有归约"
    # 一侧编过（静默退化串行）、另一侧不带行号地拒绝。三种"一侧错/崩"
    # 的组合都过不了差分门禁，本版统一成两条正文逐字相同的诊断。
    ("parfor_f64_red", "tests/bad/parfor_f64_red.qma", 1, 2,
     "line 23: parfor 归约变量必须是 int（s 是 f64）：f64 求和要定求和顺序，"
     "并行分块会让结果与串行不逐位相同——请改成 `for` 串行，或把累加器改成 int"),
    ("parfor_f64_mixed", "tests/bad/parfor_f64_mixed.qma", 1, 2,
     "line 24: parfor 归约变量必须是 int（t 是 f64）：f64 求和要定求和顺序，"
     "并行分块会让结果与串行不逐位相同——请改成 `for` 串行，或把累加器改成 int"),
    # 「一个归约都没有」：两侧正文逐字相同（含 `line N:`）才登记。
    # stage-0 为此在 `for`/`parfor` 的语句元组末尾补了行号（区间那一行），
    # qlmc 侧沿用 `S_PARFOR` 节点的行号 —— 两者都指向用户写的
    # `parfor i in lo..hi {` 那一行。
    ("parfor_nored", "tests/bad/parfor_nored.qma", 1, 2,
     "line 18: parfor 的循环体里没有 `+=` 归约变量：没有归约就没有安全的分块语义"
     "（循环体可能写任意共享状态），本版按编译期错误拒绝，请改用 `for`，"
     "或写成 `parfor i in lo..hi { acc += ... }`"),
    # ---- v5.55（§4.16 第 1 条 / P0）：int 与 str 直接比较 / 拼接 ----
    # 修前两侧都编过、运行期 SIGSEGV（rc=139）：`__str_eq` 把 int 65 当句柄
    # 解引用（读 `[p-8]` 取长度前缀）。改成编译期诊断，正文两侧逐字相同。
    ("int_str_cmp", "tests/bad/int_str_cmp.qma", 1, 2,
     "line 6: 类型不匹配：int 与 str 不能比较"
     "（用 <int>.to_str() 或 <str>.to_int() 显式转换）"),
    # ---- v5.55+（S2+）：`parfor` 归约形状**扩宽** —— 两侧同文 ----
    # S2 第一版只认 `: f64` 标注与浮点字面量初值（而且后者是死分支：
    # 浮点字面量节点是 `E_FNUM`，代码却查 `E_NUM && ty == TY_F64`）。
    # 这一批把"能确定是 f64"的另外三类入口补上：
    #   ① 初值是浮点字面量 —— `parfor_f64_fnum`（修前 qlmc 自己崩）；
    #   ② 初值经函数返回 f64 —— `parfor_f64_ret`（`Fn.ret_t`）；
    #   ③ 显式 `reduce v` + 多归约 + f64 的顺序边界 —— `_ret_multi`；
    #   ④ 后续赋值成 f64 —— `parfor_f64_assign`（stage-0 修前静默错值）；
    #   ⑤ 归约体里写 f64 —— `parfor_f64_body`（stage-0 修前静默错值）。
    # 全部按变量名字典序点名，行号取 `parfor` 区间行（与 stage-0 的 s[5] 同口径）。
    ("parfor_f64_fnum", "tests/bad/parfor_f64_fnum.qma", 1, 2,
     "line 19: parfor 归约变量必须是 int（s 是 f64）：f64 求和要定求和顺序，"
     "并行分块会让结果与串行不逐位相同——请改成 `for` 串行，或把累加器改成 int"),
    ("parfor_f64_ret", "tests/bad/parfor_f64_ret.qma", 1, 2,
     "line 23: parfor 归约变量必须是 int（s 是 f64）：f64 求和要定求和顺序，"
     "并行分块会让结果与串行不逐位相同——请改成 `for` 串行，或把累加器改成 int"),
    ("parfor_f64_ret_multi", "tests/bad/parfor_f64_ret_multi.qma", 1, 2,
     "line 23: parfor 归约变量必须是 int（s 是 f64）：f64 求和要定求和顺序，"
     "并行分块会让结果与串行不逐位相同——请改成 `for` 串行，或把累加器改成 int"),
    ("parfor_f64_assign", "tests/bad/parfor_f64_assign.qma", 1, 2,
     "line 23: parfor 归约变量必须是 int（s 是 f64）：f64 求和要定求和顺序，"
     "并行分块会让结果与串行不逐位相同——请改成 `for` 串行，或把累加器改成 int"),
    ("parfor_f64_body", "tests/bad/parfor_f64_body.qma", 1, 2,
     "line 20: parfor 归约变量必须是 int（s 是 f64）：f64 求和要定求和顺序，"
     "并行分块会让结果与串行不逐位相同——请改成 `for` 串行，或把累加器改成 int"),
    # ---- v5.58（M01）：归约初值来自**容器**（S2-WIDEN §4.1 的最后一类残差）----
    #
    # 判据面 = 解析期已有的三张表：`let` 的**声明类型**（`p.letty`：显式标注 /
    # `vec[T].new(...)` 的 parse 期类型码 / struct 字面量 / 形参）、vec 元素
    # 类型表、struct 字段表 —— 见 qlmc 的 `_decl_ty`。形状：
    #   ① `vec[f64]` 元素 —— `parfor_f64_vecelem`（修前 qlmc 编过、打印 1.5）；
    #   ② 定长 `[2]f64` 元素 —— `parfor_f64_arrelem`（同前）；
    #   ③ struct 的 f64 字段 —— `parfor_f64_field`（同前）；
    #   ④ `vec[f64].get(i)` —— `parfor_f64_get`（`pop()` 同一个分支）；
    #   ⑤ `map[K]f64.get(k)` —— `parfor_f64_mapget`。
    # 行号仍取 `parfor` 区间行（stage-0 的 `s[5]`）；失败方向"拿不准不拒"
    # 的仍放行清单见 `docs/reports/S2-M01-REPORT.md`。
    ("parfor_f64_vecelem", "tests/bad/parfor_f64_vecelem.qma", 1, 2,
     "line 22: parfor 归约变量必须是 int（s 是 f64）：f64 求和要定求和顺序，"
     "并行分块会让结果与串行不逐位相同——请改成 `for` 串行，或把累加器改成 int"),
    ("parfor_f64_arrelem", "tests/bad/parfor_f64_arrelem.qma", 1, 2,
     "line 16: parfor 归约变量必须是 int（s 是 f64）：f64 求和要定求和顺序，"
     "并行分块会让结果与串行不逐位相同——请改成 `for` 串行，或把累加器改成 int"),
    ("parfor_f64_field", "tests/bad/parfor_f64_field.qma", 1, 2,
     "line 21: parfor 归约变量必须是 int（s 是 f64）：f64 求和要定求和顺序，"
     "并行分块会让结果与串行不逐位相同——请改成 `for` 串行，或把累加器改成 int"),
    ("parfor_f64_get", "tests/bad/parfor_f64_get.qma", 1, 2,
     "line 18: parfor 归约变量必须是 int（s 是 f64）：f64 求和要定求和顺序，"
     "并行分块会让结果与串行不逐位相同——请改成 `for` 串行，或把累加器改成 int"),
    ("parfor_f64_mapget", "tests/bad/parfor_f64_mapget.qma", 1, 2,
     "line 17: parfor 归约变量必须是 int（s 是 f64）：f64 求和要定求和顺序，"
     "并行分块会让结果与串行不逐位相同——请改成 `for` 串行，或把累加器改成 int"),
    # ---- v5.65（task-14）：**输入健壮性**的嵌套深度上限 ----
    #
    # 判据与其它负向用例相同（两侧 rc 各自按惯例、去掉 CLI 前缀后正文逐字
    # 相同），但这一条的历史形状是**两侧都没有诊断**：
    #   * qlmc 3000 层括号 → 16 MB 栈耗尽，**静默退出 1**（连 `_die` 都没跑到）；
    #   * stage-0 约 70 层括号 → Python `RecursionError` traceback。
    # 修法：两侧都在**递归下降之前**做一遍 O(n) 的 token 扫描（`MAX_NEST_DEPTH`）。
    ("robust_nest_expr", "tests/bad/robust_nest_expr.qma", 1, 2,
     "line 5: 嵌套层次过深（括号/前缀运算符，上限 512 层）"),
    ("robust_nest_block", "tests/bad/robust_nest_block.qma", 1, 2,
     "line 516: 嵌套层次过深（括号/前缀运算符，上限 512 层）"),
    # ---- v5.66（defects4-D4）：**左散括号**必须在嵌套守卫里拒绝 ----
    #
    # 修前基线编译器打的是 `qlmc: line 13: 期望标点 #2`（`(`）/`qlmc: 未定义
    # 变量 s`（`{`）—— 诊断点位与真正的错误点（第 12 行的 `let a = (1 + 2`）
    # 无关，`{` 那一路甚至报出一个根本不存在**语义**错误。判据：两者都报
    # 被剩下的最早那个左括号的行（`{` 没闭合时报 `fn main() {` 那行）。
    ("robust_unbalanced_open", "tests/bad/robust_unbalanced_open.qma", 1, 2,
     "line 11: 括号没有闭合（缺少与之配对的右括号）"),
    ("robust_unbalanced_brace", "tests/bad/robust_unbalanced_brace.qma", 1, 2,
     "line 9: 括号没有闭合（缺少与之配对的右括号）"),
    # ---- v5.72（R7-b / DIAG-NORMALIZE-R7 §2）：**带列号**的词法与编译期诊断 ----
    #
    # 这一批的共同形状：两侧的正文其实**早就逐字相同**，差的只是出口形态 ——
    #   * qlmc 侧走 `eprint("qlmc: line N, col C: …")`（门禁的 `qlmc_line` 类），
    #     去掉 `error: ` 之外的那层 `qlmc: ` 之后才可比；门禁 v5.71 之前把
    #     这一类一律记成"不可登记"，于是**从来没有夹具钉住它**；
    #   * 本轮先实测（4 个形状 × 行号 + 列号 + 含 tab 缩进的列号），再登记。
    # 棘轮：这四条只增不减；某一条失效说明有人改了措辞/丢了列号/改成 `_fail`。
    ("substr_utf8_cut", "tests/bad/substr_utf8_cut.qma", 1, 2,
     "line 7: substr 切在多字节 UTF-8 字符中间（字节 0..1），字符级切片请用 std/utf8"),
    ("lex_unclosed_str", "tests/bad/lex_unclosed_str.qma", 1, 2,
     "line 12, col 11: 字符串未闭合"),
    ("lex_bad_char", "tests/bad/lex_bad_char.qma", 1, 2,
     "line 9, col 5: 非法字符 '$'"),
    ("lex_hex_nodigit", "tests/bad/lex_hex_nodigit.qma", 1, 2,
     "line 8, col 11: 0x 后面缺少数字"),
    # ---- v5.72（R7-b）：`norm()` 剥到稳定之后**才被看见**的 5 条 ----
    #
    # 这 5 条修改**之前**就已经两侧逐字相同，却因为门禁只剥一层前缀而
    # 被判成"不同文/单侧"（`type_annot_*` 是 stage-0 在 `[qlm] 编译错误：`
    # 之内又带一层 `error: `；`scope_leak_*` 是 qlmc 只带一层 `qlmc: `，
    # 而 `norm()` 只认 `error: `）。它们没被登记，`NEGATIVE_BOTH_SIDES` 的
    # 棘轮也就从来没钉住过这两类检查 —— 现在补上。
    ("scope_leak_forvar", "tests/bad/scope_leak_forvar.qma", 1, 2,
     "未定义变量 i"),
    ("scope_leak_if", "tests/bad/scope_leak_if.qma", 1, 2,
     "未定义变量 x"),
    ("scope_leak_while", "tests/bad/scope_leak_while.qma", 1, 2,
     "未定义变量 y"),
    ("type_annot_mismatch", "tests/bad/type_annot_mismatch.qma", 1, 2,
     "line 4: 类型不匹配：注解为 int，实际为 str（`let x: int = ...`）"),
    ("type_annot_array_mismatch", "tests/bad/type_annot_array_mismatch.qma", 1, 2,
     "line 4: 类型不匹配：注解为 [2]f64，实际为 array（`let a: [2]f64 = ...`）"),
]

# v5.55（§4.16 第 1 条 / P0）：**只锁“两侧都拒绝”，不要求逐字相同**。
#
# 为什么单独一张表：`str + int` 拼接在 stage-0 上早在 v1.14 就有自己的
# fail-fast 文案（`字符串与 int 拼接需 to_str()`），与 qlmc 本版新补的
# 统一文案不同。要求逐字相同就得改 stage-0 的历史文案 —— 那是为门禁服务
# 而不是为使用者服务。但“**两侧都拒绝**”这条判据必须钉住：修前两侧都
# 编过、运行期 SIGSEGV（rc=139），是 P0 静默错值。
# 格式：(名字, 源码, stage0_rc, qlmc_rc, 两侧正文里都必须出现的子串)
# 子串必须**两侧都真的出现过**（不许按“应该有”写）：`str + int` 在 stage-0
# 上的正文是 `字符串与 int 拼接需 to_str()；指针偏移用 mem_ptr(p, off)`，
# 在 qlmc 上是 `line 7: 类型不匹配：int 与 str 不能拼接（…）`，公共子串只有
# “拼接需 to_str”。
NEGATIVE_BOTH_REJECT = [
    # 注：stage-0 的历史文案**不带行号**（v1.14 就有），所以这里只锁子串。
    ("int_str_cat", "tests/bad/int_str_cat.qma", 1, 2, "to_str()"),
]


npass = 0
nfail = 0


def ok(msg):
    global npass
    npass += 1
    print(f"  [PASS] {msg}")


def bad(msg):
    global nfail
    nfail += 1
    print(f"  [FAIL] {msg}")


def build_with(cli_args, out, timeout=1800):
    """跑一次外部构建命令并校验产物。

    v5.66（task-42）：`sp_run.run` 的默认上限是 600 s，而**冷缓存**下 stage-0
    编 `bootstrap/qlmc/qlmc.qma` 实测 **748.6 s**（缓存命中时 0.22 s，产物 md5
    相同）—— [9b] 曾在冷编上被这个默认值判成假红。这里显式给 1800 s（约 2.4×
    余量），超时由 sp_run 收敛为 rc=124 并在此显式报错，不再静默套用 600 s。
    """
    r = sp_run.run(cli_args, cwd=ROOT, capture_output=True, text=True,
                   timeout=timeout)
    if getattr(r, "timed_out", False):
        raise RuntimeError((r.stdout or "")[-800:] + (r.stderr or "")[-800:]
                           + f"\n构建超时（{timeout} s 上限，已杀进程组）")
    if r.returncode != 0 or not os.path.exists(out):
        raise RuntimeError((r.stdout or "")[-800:] + (r.stderr or "")[-800:])


def pe_info(path):
    d = open(path, "rb").read()
    if d[:2] != b"MZ":
        return None
    e = struct.unpack_from("<I", d, 0x3C)[0]
    if d[e:e + 4] != b"PE\0\0":
        return None
    machine, nsec = struct.unpack_from("<HH", d, e + 4)
    optsz = struct.unpack_from("<H", d, e + 20)[0]
    magic = struct.unpack_from("<H", d, e + 24)[0]
    return {"machine": machine, "nsec": nsec, "magic": magic, "size": len(d)}


def parfor_msg_body(text):
    """从编译诊断里截出 parfor 的**消息体**（去掉 CLI 前缀）。

    v4.317：parfor 的两条拒绝消息要求两侧**正文逐字相同** —— 前缀是既有
    CLI 风格差异（stage-0 是 `[qlm] 编译错误：`、qlmc 是 `qlmc: line N: `，
    "CLI 前缀不统一是既有风格，别强改"），所以这里只比正文。
    """
    for line in (text or "").splitlines():
        i = line.find("parfor ")
        if i >= 0:
            return line[i:].rstrip()
    return ""


def immut_msg_body(text):
    """v5.6：截出 `line N: 不可变绑定 ...` 的消息体（去掉 CLI 前缀）。

    两侧前缀不同（stage-0 `[qlm] 编译错误：` / qlmc `error: `），但
    `line N:` 之后必须逐字节相同。返回空串表示没匹配到这条诊断。
    """
    m = re.search(r"line \d+: 不可变绑定 [^\n]*", text or "")
    return m.group(0).rstrip() if m else ""
def type_annot_msg_body(text):
    """截出 `error: line N: 类型不匹配：…` 整行（v5.8）。

    两侧**消息正文逐字一致**（含反引号里的 `let x: int = ...`），只有 CLI
    前缀不同：stage-0 是 `[qlm] 编译错误：error: …`，qlmc 直接 `error: …`。
    """
    for line in (text or "").splitlines():
        i = line.find("error: line ")
        if i >= 0:
            return line[i:].rstrip()
    return ""


def neg_msg_body(text):
    """v5.9 起：通用负向诊断正文（去掉两侧各自的 CLI 前缀）。

    **与 `tools/dev/check_bad.py` 的 `norm()` 同一份白名单**（那边不能 import
    本文件、本文件也不该 import 门禁脚本，所以是**有意**的复制品 —— 改一处
    必须改两处；两个脚本的自测/判据会在口径漂移时红）。

    v5.72（R7-b）**口径变更**：原来只剥**一层** —— stage-0 的
    `[qlm] 编译错误：`、qlmc 的 `error: `。但 qlmc 走 `_fail` /
    `eprint("qlmc: line …")` 出口时，`error: ` 之内还有一层 `qlmc: `：

        stage-0  [qlm] 编译错误：line 3, col 5: 非法字符 '$'   ← 1 层
        qlmc     error: qlmc: line 3, col 5: 非法字符 '$'       ← 2 层

    剥一层后两侧变成 `line 3, col 5: …` vs `qlmc: line 3, col 5: …`，
    **真实同文的诊断被判成不同文**（`substr_utf8_cut` 因此从来没进过
    NEGATIVE_BOTH_SIDES）。现在按显式白名单循环剥到稳定；白名单**不用**
    宽松正则（`\\w+: ` 会吞掉正文里的冒号）。判据没有放宽：剥完仍要求逐字相同。

    详细口径与三条约束见 `tools/dev/check_bad.py` 的 `norm()`。
    """
    lines = [ln for ln in (text or "").strip().splitlines()
             if not ln.startswith("[qlm] config")]
    if not lines:
        return ""
    last = lines[-1].strip()
    prefixes = ("[qlm] 编译错误：", "[qlm] 编译错误:", "[qlm] ",
                "error: ", "qlmc: ")
    for _ in range(len(prefixes) + 1):
        for pre in prefixes:
            if last.startswith(pre):
                last = last[len(pre):].strip()
                break
        else:
            break
    return last


def main():
    global QLMC
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--time", action="store_true")
    ap.add_argument("--qlmc", help="使用指定的已构建编译器，跳过自身构建")
    args = ap.parse_args()
    show_time = args.time
    if args.qlmc:
        QLMC = os.path.abspath(args.qlmc)
        if not os.path.isfile(QLMC):
            bad(f"编译器不存在：{QLMC}")
            return 1
        print(f"== 使用已构建 qlmc：{QLMC} ==")
    else:
        print("== 构建 qlmc（用 stage-0 编自己写的编译器） ==")
        try:
            build_with([PY, CLI, "build", SRC_QLMC, "--target", "win", "-o", QLMC], QLMC)
        except RuntimeError as ex:
            bad(f"qlmc 自身构建失败：{ex}")
            return 1
    info = pe_info(QLMC)
    ok(f"qlmc.exe 是合法 PE（{info['size']} 字节）") if info else bad("qlmc.exe 不是 PE")

    # ---- 错误路径：必须**干净退出**（rc=2），不能是崩溃（0xC0000005 / 139）----
    # §7.34：qlmc 以前在表达式解析器深处报错时会 SIGSEGV（先正确打印诊断、
    # 然后访问违例）。根因在 ExitProcess 的 loader 关闭流程，修法是出错走
    # TerminateProcess。这条测试就是那个修复的判据 —— 只比退出码，不比产物。
    print("== 错误路径（诊断 + 干净退出） ==")
    bad_src = os.path.join(BUILD, "err_syntax.qma")
    with open(bad_src, "w", encoding="utf-8") as f:
        f.write("fn main() {\n    let x = \n}\n")
    r = sp_run.run(_exe_runner(QLMC) + ["dump", bad_src], capture_output=True)
    if r.returncode == 2 and b"\xe6\x9c\x9f\xe6\x9c\x9b\xe8\xa1\xa8\xe8\xbe\xbe\xe5\xbc\x8f" in r.stderr:
        ok("语法错：打印诊断且 rc=2（无崩溃）")
    else:
        bad(f"语法错：期望 rc=2 且带诊断，实际 rc={r.returncode} stderr={r.stderr[-120:]!r}")

    # v4.161：`static_word(<字面量>)` 的编译期越界检查必须与 stage-0 同口径。
    # 这条以前两边不一致：stage-0 有（v3.23 加的）、qlmc 没有 ——
    # 于是越界下标在 qlmc 下会**静默**算出静态区之外的地址。
    print("== static_word 越界（与 stage-0 同口径，v5.3 上限 128） ==")
    sw_bad = os.path.join(BUILD, "err_static_word_oob.qma")
    with open(sw_bad, "w", encoding="utf-8") as f:
        f.write("fn main() {\n    let p = static_word(128)\n"
                "    mem_store64(p, 0, 1)\n}\n")
    sw_ok = os.path.join(BUILD, "ok_static_word_edge.qma")
    with open(sw_ok, "w", encoding="utf-8") as f:
        f.write("fn main() {\n    let p = static_word(127)\n"
                "    mem_store64(p, 0, 1)\n    print(mem_load64(p, 0))\n}\n")
    r0 = sp_run.run([PY, CLI, "build", sw_bad, "--target", "win",
                         "-o", os.path.join(BUILD, "err_sw0.exe")],
                        capture_output=True, text=True)
    r1 = sp_run.run(_exe_runner(QLMC) + ["build", sw_bad, "-o",
                         os.path.join(BUILD, "err_sw1.exe")],
                        capture_output=True, text=True)
    if r0.returncode != 0 and r1.returncode != 0:
        ok("static_word(128)：两个编译器都拒绝")
    else:
        bad(f"static_word(128) 应该两边都拒绝：stage0 rc={r0.returncode} qlmc rc={r1.returncode}")
    # 边界值 127 必须两边都**接受**
    r0 = sp_run.run([PY, CLI, "build", sw_ok, "--target", "win",
                         "-o", os.path.join(BUILD, "ok_sw0.exe")],
                        capture_output=True, text=True)
    r1 = sp_run.run(_exe_runner(QLMC) + ["build", sw_ok, "-o",
                         os.path.join(BUILD, "ok_sw1.exe")],
                        capture_output=True, text=True)
    if r0.returncode == 0 and r1.returncode == 0:
        ok("static_word(127)：两个编译器都接受（边界不误伤）")
    else:
        bad(f"static_word(127) 应该两边都接受：stage0 rc={r0.returncode} qlmc rc={r1.returncode}")

    # v4.259：`map[K]V.new(cap)` 的**字面量**容量校验必须与 stage-0 同口径。
    # 改前：stage-0 在 parse 期拒绝 `new(0)` / `new(3)`，qlmc 照收 ——
    # `new(0)` 编得过、运行期 `_map_slot_of` 的 `cap*16` 为 0 写越界，
    # 直接 page fault。判据是**编译期**拒绝：两侧 rc 都必须非 0。
    print("== map.new 容量字面量（与 stage-0 同口径，编译期拒绝） ==")
    cap_bad = {
        "cap0": "fn main() {\n    let mut m = map[int]int.new(0)\n"
                "    m.set(1, 10)\n    print(len(m))\n}\n",
        "cap3": "fn main() {\n    let mut m = map[int]int.new(3)\n"
                "    m.set(1, 10)\n    print(len(m))\n}\n",
    }
    for cname, csrc in cap_bad.items():
        p = os.path.join(BUILD, f"err_map_{cname}.qma")
        with open(p, "w", encoding="utf-8") as f:
            f.write(csrc)
        r0 = sp_run.run([PY, CLI, "build", p, "--target", "win",
                             "-o", os.path.join(BUILD, f"err_map_{cname}_s0.exe")],
                            capture_output=True, text=True)
        r1 = sp_run.run(_exe_runner(QLMC) + ["build", p, "-o",
                             os.path.join(BUILD, f"err_map_{cname}_q1.exe")],
                            capture_output=True, text=True)
        if r0.returncode != 0 and r1.returncode != 0:
            ok(f"map.new {cname}：两个编译器都在编译期拒绝")
        else:
            bad(f"map.new {cname} 应该两边都拒绝：stage0 rc={r0.returncode} "
                f"qlmc rc={r1.returncode}")
    # 合法容量（2 的幂 / 省略）两边都必须**接受**，2 的幂校验不能误伤。
    cap_ok = os.path.join(BUILD, "ok_map_cap_lit.qma")
    with open(cap_ok, "w", encoding="utf-8") as f:
        f.write("fn main() {\n"
                "    let mut a = map[int]int.new(1)\n    a.set(1, 10)\n"
                "    let mut b = map[int]int.new(16)\n    b.set(1, 20)\n"
                "    let mut c = map[int]int.new()\n    c.set(1, 30)\n"
                "    print(a.get(1) + b.get(1) + c.get(1))\n}\n")
    r0 = sp_run.run([PY, CLI, "build", cap_ok, "--target", "win",
                         "-o", os.path.join(BUILD, "ok_map_cap_lit_s0.exe")],
                        capture_output=True, text=True)
    r1 = sp_run.run(_exe_runner(QLMC) + ["build", cap_ok, "-o",
                         os.path.join(BUILD, "ok_map_cap_lit_q1.exe")],
                        capture_output=True, text=True)
    if r0.returncode == 0 and r1.returncode == 0:
        ok("map.new 合法容量（1/16/省略）：两个编译器都接受")
    else:
        bad(f"map.new 合法容量应该两边都接受：stage0 rc={r0.returncode} "
            f"qlmc rc={r1.returncode}")

    # v4.317：`parfor` 的两类**静默错值**形状必须两侧都在编译期拒绝，
    # 且消息体逐字相同。
    #
    # 背景（stage-0 是差分门禁的 oracle，它静默错值 = 判据地基坏了）：
    #   * **多归约**：共享 out 数组只有 T 个槽（每线程一个）、没有"归约变量"
    #     这一维。worker 让所有归约变量挤同一个槽，`sorted(reds)` 里最后
    #     一个活下来，父侧再把它加进每一个变量。实测
    #     `parfor i in 0..100 { s += i  t += 1 }` 打出 100/100
    #     （应为 4950/100），无诊断；变量名改 z/b 时赢家是 z（字典序最后），
    #     证明是 sorted 序而不是语句序。
    #   * **只读外部捕获**：worker 的 `env2 = dict(env)` 把父函数的 vreg 号
    #     原样留给非归约名字，worker 帧上那些槽未初始化。实测
    #     `let base = 7; parfor i in 0..10 { s += base }` 打出 55（应为 70）。
    # qlmc 一直拒绝这两类（worker 是解析期合成的真函数，结构上看不到外层
    # 局部变量），但多变量时它把第二个归约变量误报成"外部变量"，诊断误导。
    # 本版两侧统一成两条同文消息（见 tools/stage0/qlm_native.py 的
    # PARFOR_MULTI_RED_MSG / PARFOR_CAPTURE_MSG）。
    #
    # 负向夹具放 `tests/bad/`（`tools/dev/check_bad.py` 自动扫描；不注册就等于
    # 没写的老教训在这里不适用 —— 那个门禁扫目录，不扫名单）。本段额外验证
    # **qlmc 一侧**也拒绝、且两侧正文逐字相同。
    print("== parfor 多归约 / 外部捕获（两侧都拒绝、消息体逐字相同） ==")
    parfor_bad = [
        ("parfor_multi_red.qma",
         "parfor 的循环体里有多个 += 归约变量，本版 parfor 只支持单一归约变量"
         "（多变量并行归约需要真正的并行归约语义支持）"),
        ("parfor_capture.qma",
         "parfor 的循环体不能引用外部变量 `base`：并行 worker 是独立函数，"
         "看不到外层的局部变量。改写方式：把该值先拷进循环体能自己算出来的"
         "形式（例如用 `for` 串行），或把整个计算包成一个顶层函数、用 "
         "`parfor` 之外的 `spawn` 手动分块。"),
    ]
    for fname, want in parfor_bad:
        fsrc = os.path.join(ROOT, "tests", "bad", fname)
        r0 = sp_run.run([PY, CLI, "build", fsrc, "--target", "win",
                             "-o", os.path.join(BUILD, "err_" + fname[:-4] + "_s0.exe")],
                            capture_output=True, text=True)
        r1 = sp_run.run(_exe_runner(QLMC) + ["build", fsrc, "-o",
                             os.path.join(BUILD, "err_" + fname[:-4] + "_q1.exe")],
                            capture_output=True, text=True)
        m0 = parfor_msg_body((r0.stdout or "") + (r0.stderr or ""))
        m1 = parfor_msg_body((r1.stdout or "") + (r1.stderr or ""))
        if r0.returncode != 0 and r1.returncode != 0 and m0 == want and m1 == want:
            ok(f"parfor {fname}：两个编译器都拒绝，消息体逐字相同")
        else:
            bad(f"parfor {fname}：期望两侧都拒绝且消息体相同\n"
                f"      stage0 rc={r0.returncode} msg={m0!r}\n"
                f"      qlmc   rc={r1.returncode} msg={m1!r}")
    # 正向对照：**单一**归约 + 归约写在 if-then / while 体里，两侧必须都接受
    # （v4.317 修了 qlmc 收集器只递归 `nd.n` 的缺口；这形状以前在 qlmc 上
    # 退化成串行 for，现在应并行归约且输出逐字节一致）。
    ok_nested = os.path.join(ROOT, "tests/selfhost/s102_parfor_nested.qma")
    r0 = sp_run.run([PY, CLI, "build", ok_nested, "--target", "win",
                         "-o", os.path.join(BUILD, "ok_parfor_nested_s0.exe")],
                        capture_output=True, text=True)
    r1 = sp_run.run(_exe_runner(QLMC) + ["build", ok_nested, "-o",
                         os.path.join(BUILD, "ok_parfor_nested_q1.exe")],
                        capture_output=True, text=True)
    if r0.returncode == 0 and r1.returncode == 0:
        ok("parfor 嵌套单归约（if-then / while）：两个编译器都接受")
    else:
        bad(f"parfor 嵌套单归约应该两边都接受：stage0 rc={r0.returncode} "
            f"qlmc rc={r1.returncode}")

    # v5.6：`let` 不可变绑定 —— **两侧都必须拒绝**（语言级检查的通用机制）。
    #
    # 背景：v5.0 只在 qlmc 侧实现了这条检查，stage-0 侧漏做，于是
    # `let x = 1; x = 2` 在 qlmc 上 rc=2、在 stage-0 上 rc=0 且打印 2。
    # 差分夹具抓不到“只有一侧被修”这种分叉，所以这里用 NEGATIVE_BOTH_SIDES
    # 表逐条钉：两侧 rc 各自符合惯例，且消息正文（含 line N）逐字相同。
    print("== let 不可变绑定（两侧都拒绝、消息体逐字相同，v5.6） ==")
    for name, rel, want0, want1, want_msg in NEGATIVE_BOTH_SIDES:
        src = os.path.join(ROOT, rel)
        r0 = sp_run.run(
            [PY, CLI, "build", src, "--target", "win",
             "-o", os.path.join(BUILD, f"neg_{name}_stage0.exe")],
            capture_output=True, text=True)
        r1 = sp_run.run(
            _exe_runner(QLMC) + ["build", src, "-o",
                                 os.path.join(BUILD, f"neg_{name}_qlmc.exe")],
            capture_output=True, text=True)
        m0 = neg_msg_body((r0.stdout or "") + (r0.stderr or ""))
        m1 = neg_msg_body((r1.stdout or "") + (r1.stderr or ""))
        if r0.returncode == want0 and r1.returncode == want1 \
                and m0 == want_msg and m1 == want_msg:
            ok(f"{name}：两侧都拒绝（stage0 rc={want0} / qlmc rc={want1}），"
               f"消息体逐字相同")
        else:
            bad(f"{name}：期望 stage0 rc={want0}、qlmc rc={want1}、正文={want_msg!r}\n"
                f"      stage0 rc={r0.returncode} msg={m0!r}\n"
                f"      qlmc   rc={r1.returncode} msg={m1!r}")

    # v5.55（§4.16 第 1 条）：只锁“两侧都拒绝 + 都带行号”，不锁逐字相同。
    for name, rel, want0, want1, must in NEGATIVE_BOTH_REJECT:
        src = os.path.join(ROOT, rel)
        r0 = sp_run.run(
            [PY, CLI, "build", src, "--target", "win",
             "-o", os.path.join(BUILD, f"neg_{name}_stage0.exe")],
            capture_output=True, text=True)
        r1 = sp_run.run(
            _exe_runner(QLMC) + ["build", src, "-o",
                                 os.path.join(BUILD, f"neg_{name}_qlmc.exe")],
            capture_output=True, text=True)
        m0 = (r0.stdout or "") + (r0.stderr or "")
        m1 = (r1.stdout or "") + (r1.stderr or "")
        if r0.returncode == want0 and r1.returncode == want1 \
                and must in m0 and must in m1:
            ok(f"{name}：两侧都拒绝（stage0 rc={want0} / qlmc rc={want1}），"
               f"正文都含 {must!r}")
        else:
            bad(f"{name}：期望 stage0 rc={want0}、qlmc rc={want1}、正文都含 {must!r}\n"
                f"      stage0 rc={r0.returncode} tail={m0[-120:]!r}\n"
                f"      qlmc   rc={r1.returncode} tail={m1[-120:]!r}")

    # v5.23：返回类型检查的**正向对照**。集合必须与语言放行表一致：
    # 整数宽度 / int→f64 / int↔bool / str 拼接 / 定长数组 / void 裸返回。
    # 这些形状两侧都必须接受，否则就是把正确程序编不过。
    print("== 返回类型检查：合法返回不误伤（v5.23） ==")
    ok_ret = os.path.join(BUILD, "ok_return_ty_shapes.qma")
    with open(ok_ret, "w", encoding="utf-8") as f:
        f.write("fn f_int() -> int { return 1 }\n"
                "fn f_str() -> str { return \"a\" + \"b\" }\n"
                "fn f_bool(a: int) -> bool { return a < 10 }\n"
                "fn f_f64() -> f64 { return 1 }\n"
                "fn f_arr() -> [2]f64 { return [1.0, 2.0] }\n"
                "fn f_narrow() -> u8 { return 300 }\n"
                "fn f_void() { return }\n"
                "fn f_if(x: int) -> int {\n"
                "    if x > 0 { return 1 }\n"
                "    return 2\n"
                "}\n"
                "fn f_loop() -> int {\n"
                "    while true { return 3 }\n"
                "}\n"
                "fn main() {\n"
                "    let a = f_arr()\n"
                "    print(f_int())\n"
                "    print(f_str())\n"
                "    print(f_bool(3))\n"
                "    print(f_f64())\n"
                "    print(a[0])\n"
                "    print(f_narrow())\n"
                "    f_void()\n"
                "    print(f_if(1))\n"
                "    print(f_loop())\n"
                "}\n")
    r0 = sp_run.run(
        [PY, CLI, "build", ok_ret, "--target", "win",
         "-o", os.path.join(BUILD, "ok_return_ty_stage0.exe")],
        capture_output=True, text=True)
    r1 = sp_run.run(
        _exe_runner(QLMC) + ["build", ok_ret, "-o",
                             os.path.join(BUILD, "ok_return_ty_qlmc.exe")],
        capture_output=True, text=True)
    if r0.returncode == 0 and r1.returncode == 0:
        ok("返回类型检查：int/str/bool/f64/定长数组/u8/void/if/while 两侧都接受")
    else:
        bad("返回类型检查误伤合法写法："
            f"stage0 rc={r0.returncode} qlmc rc={r1.returncode}\n"
            f"      stage0={(r0.stdout or '')[-200:]!r} {(r0.stderr or '')[-200:]!r}\n"
            f"      qlmc  ={(r1.stdout or '')[-200:]!r} {(r1.stderr or '')[-200:]!r}")

    # 正向对照：上面这些**不能误伤**合法写法（let mut / 形参 / 循环变量 /
    # 字段写 / 下标写 / 闭包内自己的 let mut / 函数级可变量的块内遮蔽）。
    print("== let 不可变检查：合法写法不误伤（v5.6） ==")
    ok_let = os.path.join(BUILD, "ok_let_immutable_shapes.qma")
    with open(ok_let, "w", encoding="utf-8") as f:
        f.write("struct P { x: int }\n"
                "fn bump(x: int) -> int {\n"
                "    x = x + 1\n"
                "    return x\n"
                "}\n"
                "fn main() {\n"
                "    let mut a = 1\n"
                "    a = 2\n"
                "    let p = P { x: 1 }\n"
                "    p.x = 3\n"
                "    let arr = [1, 2, 3]\n"
                "    arr[0] = 9\n"
                "    for i in 0..2 {\n"
                "        i = i + 1\n"
                "    }\n"
                "    let mut b = 1\n"
                "    if true {\n"
                "        let mut b = 5\n"
                "        b = 6\n"
                "    }\n"
                "    b = 7\n"
                "    let mut m = 1\n"
                "    defer m = 9\n"
                "    let c = fn() -> int {\n"
                "        let mut y = 1\n"
                "        y = y + 1\n"
                "        return y\n"
                "    }\n"
                "    print(a + p.x + arr[0] + bump(1) + b + c() + m)\n"
                "}\n")
    r0 = sp_run.run(
        [PY, CLI, "build", ok_let, "--target", "win",
         "-o", os.path.join(BUILD, "ok_let_immutable_stage0.exe")],
        capture_output=True, text=True)
    r1 = sp_run.run(
        _exe_runner(QLMC) + ["build", ok_let, "-o",
                             os.path.join(BUILD, "ok_let_immutable_qlmc.exe")],
        capture_output=True, text=True)
    if r0.returncode == 0 and r1.returncode == 0:
        ok("let mut / 形参 / 循环变量 / 字段写 / 下标写 / 闭包局部 / "
           "函数级可变遮蔽：两个编译器都接受")
    else:
        bad("let 不可变检查误伤合法写法："
            f"stage0 rc={r0.returncode} qlmc rc={r1.returncode}\n"
            f"      stage0={(r0.stdout or '')[-200:]!r} {(r0.stderr or '')[-200:]!r}\n"
            f"      qlmc  ={(r1.stdout or '')[-200:]!r} {(r1.stderr or '')[-200:]!r}")
    # v5.8：`let x: T = <初值>` 的**类型注解检查**。
    #
    # 判据（与 v4.317 parfor 同款）：两个编译器都拒绝，且**消息正文逐字相同**
    # —— stage-0 的 CLI 前缀是 `[qlm] 编译错误：`、qlmc 直接打 `error: ...`，
    # 前缀是既有风格差异，只比从 `error:` 开始的部分。
    # 负向夹具同时由 `tools/dev/check_bad.py` 扫到（不靠本段单独养）。
    print("== let 类型注解（两侧都拒绝、消息体逐字相同） ==")
    annot_src = os.path.join(ROOT, "tests", "bad", "type_annot_mismatch.qma")
    r0 = sp_run.run([PY, CLI, "build", annot_src, "--target", "win",
                         "-o", os.path.join(BUILD, "err_annot_s0.exe")],
                        capture_output=True, text=True)
    r1 = sp_run.run(_exe_runner(QLMC) + ["build", annot_src, "-o",
                         os.path.join(BUILD, "err_annot_q1.exe")],
                        capture_output=True, text=True)
    want_annot = ("error: line 4: 类型不匹配：注解为 int，实际为 str"
                  "（`let x: int = ...`）")
    m0 = type_annot_msg_body((r0.stdout or "") + (r0.stderr or ""))
    m1 = type_annot_msg_body((r1.stdout or "") + (r1.stderr or ""))
    # qlmc 的编译期错误约定是 rc=2（与不可变绑定/内建实参同款）。
    if (r0.returncode != 0 and r1.returncode == 2
            and m0 == want_annot and m1 == want_annot):
        ok("type_annot_mismatch：两个编译器都拒绝，消息体逐字相同")
    else:
        bad(f"type_annot_mismatch：期望两侧都拒绝且消息体相同\n"
            f"      stage0 rc={r0.returncode} msg={m0!r}\n"
            f"      qlmc   rc={r1.returncode} msg={m1!r}")
    # 正向对照：合法注解（int→f64 强制 / 定长数组 / 窄整数）两侧都必须接受
    # —— 否则就是检查误报。s59_f64coerce 已在 CASES 里跑产物比对，这里只钉
    # "能编过"。
    ok_annot = os.path.join(ROOT, "tests", "selfhost", "s59_f64coerce.qma")
    r0 = sp_run.run([PY, CLI, "build", ok_annot, "--target", "win",
                         "-o", os.path.join(BUILD, "ok_annot_s0.exe")],
                        capture_output=True, text=True)
    r1 = sp_run.run(_exe_runner(QLMC) + ["build", ok_annot, "-o",
                         os.path.join(BUILD, "ok_annot_q1.exe")],
                        capture_output=True, text=True)
    if r0.returncode == 0 and r1.returncode == 0:
        ok("合法注解（s59_f64coerce）：两个编译器都接受")
    else:
        bad(f"合法注解被误报：stage0 rc={r0.returncode} qlmc rc={r1.returncode}")

    # v5.9（收 §7.70.4）：定长数组注解的元素类别。v5.8 只比"是数组"，
    # 于是 `[2]f64 = [1, 2]` 会被接受（元素实际是 int，读成 f64 位模式）。
    # 修 `_ty_of_expr` 的 E_ARRLIT 后两侧都收窄成"元素类别必须一致"；
    # 负向夹具同时由 `tools/dev/check_bad.py` 扫到。
    print("== 定长数组注解：元素类别必须一致（v5.9 收窄） ==")
    arr_bad = os.path.join(ROOT, "tests", "bad",
                           "type_annot_array_mismatch.qma")
    r0 = sp_run.run([PY, CLI, "build", arr_bad, "--target", "win",
                         "-o", os.path.join(BUILD, "err_arr_annot_s0.exe")],
                        capture_output=True, text=True)
    r1 = sp_run.run(_exe_runner(QLMC) + ["build", arr_bad, "-o",
                         os.path.join(BUILD, "err_arr_annot_q1.exe")],
                        capture_output=True, text=True)
    want_arr = ("error: line 4: 类型不匹配：注解为 [2]f64，实际为 array"
                "（`let a: [2]f64 = ...`）")
    m0 = type_annot_msg_body((r0.stdout or "") + (r0.stderr or ""))
    m1 = type_annot_msg_body((r1.stdout or "") + (r1.stderr or ""))
    if (r0.returncode == 1 and r1.returncode == 2
            and m0 == want_arr and m1 == want_arr):
        ok("type_annot_array_mismatch：两侧都拒绝，消息体逐字相同")
    else:
        bad(f"type_annot_array_mismatch：期望两侧都拒绝且消息体相同\n"
            f"      stage0 rc={r0.returncode} msg={m0!r}\n"
            f"      qlmc   rc={r1.returncode} msg={m1!r}")
    # 正向对照：元素类别匹配的 `[2]f64 = [1.0, 2.0]`（含窄整数 `[3]u8`）
    # 必须继续接受。s115 已在 CASES 里跑产物比对，这里只钉"能编过"。
    for rel in ("tests/selfhost/s115_tyinfer_gaps.qma",):
        src = os.path.join(ROOT, rel)
        r0 = sp_run.run([PY, CLI, "build", src, "--target", "win",
                             "-o", os.path.join(BUILD, "ok_arr_annot_s0.exe")],
                            capture_output=True, text=True)
        r1 = sp_run.run(_exe_runner(QLMC) + ["build", src, "-o",
                             os.path.join(BUILD, "ok_arr_annot_q1.exe")],
                            capture_output=True, text=True)
        if r0.returncode == 0 and r1.returncode == 0:
            ok(f"元素类别匹配的数组注解不误伤（{os.path.basename(rel)}）")
        else:
            bad(f"元素类别匹配的数组注解被误报：{rel} "
                f"stage0 rc={r0.returncode} qlmc rc={r1.returncode}")

    # v5.9（收 §7.70.5）：**接口隐式装箱只在 stage-0 侧有意义** ——
    # qlmc 不支持 interface（parse 期就拒），所以这里只跑 stage-0。
    # 修复前 `E_STRUCTLIT` 对接口注解报具体 struct（`_ty_of_expr` 的形态），
    # 实际 `_actual_annot_kind` 走 `_is_iface` 放行 + let 降级装箱。
    # 这条断言钉住"具体 struct 赋给接口注解必须接受且能跑对"。
    print("== 接口隐式装箱（stage-0 侧，§7.70.5） ==")
    iface_src = os.path.join(BUILD, "ok_iface_box.qma")
    with open(iface_src, "w", encoding="utf-8") as f:
        f.write(
            "interface Iface {\n"
            "    fn get(self) -> int\n"
            "}\n"
            "struct S { x: int }\n"
            "impl S : Iface {\n"
            "    fn get(s: S) -> int { return s.x }\n"
            "}\n"
            "fn make() -> S { return S { x: 42 } }\n"
            "fn main() {\n"
            "    let i: Iface = make()\n"
            "    print(i.get())\n"
            "}\n")
    iface_exe = os.path.join(BUILD, "ok_iface_box.exe")
    r0 = sp_run.run([PY, CLI, "build", iface_src, "--target", "win",
                         "-o", iface_exe], capture_output=True, text=True)
    if r0.returncode == 0:
        try:
            os.chmod(iface_exe, 0o755)
        except OSError:
            pass
        b = run_timed(_exe_runner(iface_exe), capture_output=True,
                      env=_RUN_ENV)
        if b.timed_out:
            bad(timed_out_msg("接口装箱运行", b))
        elif b.returncode == 0 and b.stdout == b"42\n":
            ok("let i: Iface = make()：stage-0 接受、装箱后调用输出 42")
        else:
            bad(f"接口装箱运行输出不对：rc={b.returncode} "
                f"stdout={b.stdout!r}")
    else:
        bad(f"接口隐式装箱被误报：stage0 rc={r0.returncode} "
            f"{(r0.stdout or '')[-200:]}{(r0.stderr or '')[-200:]}")

    # v4.267：**内建实参个数**必须编译期干净报错，而不是让编译器自己崩。
    #
    # 改前：`_lower_builtin` 里几十条分支直接读 `nd.b` / `nd.c` / `nd.n` 且
    # 没判空，少给一个实参时那些字段是 `-1` —— `_lower_expr(fc, -1)` 拿 -1
    # 当节点号去 `fc.nodes.get(-1)`，**qlmc 自己崩在**
    # `quelmara: vec index out of bounds (fail-fast)`（rc=1，看起来像运行期
    # 错误，其实是编译期崩溃）；stage-0 给的是
    # `[qlm] 编译错误：tcp_recv 需要 2 个实参`。
    #
    # **为什么不写成 tests/selfhost 夹具**：这类用例的目的是让编译**失败**，
    # 夹具本身编不过就进不了 CASES（CASES 的判据是"两边都能产出 PE 并跑"）。
    # 所以按 v4.161 `static_word` 越界、v4.259 `map.new` 容量两个先例，
    # 在这里做**独立断言段**：两个编译器各跑一遍，比 rc 与诊断。
    #
    # 判据：两边都拒绝；qlmc 额外要求 **rc=2**（qlmc 的编译期错误约定，
    # 与 v4.86 用户函数实参检查同款）、stderr 点名内建、带"个实参"。
    print("== 内建实参个数（编译期拒绝，与 stage-0 同口径） ==")
    arity_bad = {
        "tcp_recv":       'fn main() {\n    print(tcp_recv(0))\n}\n',
        "udp_recvfrom":   'fn main() {\n    print(udp_recvfrom(0))\n}\n',
        "tcp_send_n":     'fn main() {\n    print(tcp_send_n(0, "x"))\n}\n',
        "mem_copy":       'fn main() {\n    let p = mem_alloc(8)\n    mem_copy(p, p)\n'
                          '    print(0)\n}\n',
        "substr":         'fn main() {\n    print(substr("abc", 0))\n}\n',
        "fs_mkdir_extra": 'fn main() {\n    print(fs_mkdir("a", "b"))\n}\n',
        "now_ns_extra":   'fn main() {\n    print(now_ns(1))\n}\n',
    }
    for cname, csrc in arity_bad.items():
        p = os.path.join(BUILD, f"err_arity_{cname}.qma")
        with open(p, "w", encoding="utf-8") as f:
            f.write(csrc)
        r0 = sp_run.run([PY, CLI, "build", p, "--target", "win",
                             "-o", os.path.join(BUILD, f"err_arity_{cname}_s0.exe")],
                            capture_output=True, text=True)
        r1 = sp_run.run(_exe_runner(QLMC) + ["build", p, "-o",
                             os.path.join(BUILD, f"err_arity_{cname}_q1.exe")],
                            capture_output=True, text=True)
        bname = cname.split("_extra")[0]
        q_err = (r1.stdout or "") + (r1.stderr or "")
        if r0.returncode != 0 and r1.returncode != 0:
            ok(f"内建实参 {cname}：两个编译器都拒绝"
               f"（stage0 rc={r0.returncode} qlmc rc={r1.returncode}）")
        else:
            bad(f"内建实参 {cname} 应该两边都拒绝："
                f"stage0 rc={r0.returncode} qlmc rc={r1.returncode}")
        if r1.returncode == 2 and bname in q_err and "个实参" in q_err:
            ok(f"内建实参 {cname}：qlmc 诊断点名 {bname} 且带个数（rc=2）")
        else:
            bad(f"内建实参 {cname}：qlmc 诊断不合格 rc={r1.returncode} "
                f"err={q_err[-160:]!r}")

    # 合法实参个数**不能误伤**（1/2/3 参与 0 参各来一个）。
    print("== 内建实参个数：合法调用不误伤 ==")
    arity_ok = os.path.join(BUILD, "ok_builtin_arity.qma")
    with open(arity_ok, "w", encoding="utf-8") as f:
        f.write("fn main() {\n"
                "    let p = mem_alloc(16)\n"
                "    mem_store64(p, 0, 7)\n"
                "    print(mem_load64(p, 0))\n"
                "    mem_copy(p, p, 8)\n"
                '    print(substr("abcdef", 1, 3))\n'
                "    print(chr(65))\n"
                "    print(to_int(3.9))\n"
                "    print(now_ns() > 0)\n"
                "    print(cores() > 0)\n"
                "}\n")
    r0 = sp_run.run([PY, CLI, "build", arity_ok, "--target", "win",
                         "-o", os.path.join(BUILD, "ok_builtin_arity_s0.exe")],
                        capture_output=True, text=True)
    r1 = sp_run.run(_exe_runner(QLMC) + ["build", arity_ok, "-o",
                         os.path.join(BUILD, "ok_builtin_arity_q1.exe")],
                        capture_output=True, text=True)
    if r0.returncode == 0 and r1.returncode == 0:
        ok("内建合法实参个数（0/1/2/3 参）：两个编译器都接受")
    else:
        bad(f"内建合法实参个数被误伤：stage0 rc={r0.returncode} "
            f"qlmc rc={r1.returncode}")

    # ---- sleep_ms 大正整数（会睡满，不能进 CASES）----
    # v4.270：`sleep_ms(2^32)` 在 PE 上按 DWORD **截断**成 `Sleep(0)`
    # → 立即返回；ELF 的 `nanosleep` 是 int64 秒 → 真睡 49.7 天 → 超时。
    # 同一份源码两侧行为相反（分叉 ⑭）。修法是 PE 分块睡满（块
    # `0xFFFFFFFE`），**不设上限、不钳位** —— 语义是"要睡满就睡满"。
    #
    # **判据必须是超时**：`timeout 5` 杀掉进程（`TimeoutExpired`），
    # 且被杀之前 stdout 不能有 `done`。所以本夹具**不能进 CASES**
    # （CASES 的判据是"跑完 + 逐字节相同"，超时即 FAIL），在这里单独跑。
    # **两个编译器都必须超时** —— 只测一侧等于没测"两侧一致"。
    #
    # 再补一条 `0xFFFFFFFF` 边界：它恰好是 `INFINITE` 特殊值。修法用
    # `0xFFFFFFFE` 当块，循环条件 `m > C` 保证余数 `m <= C`，所以
    # `0xFFFFFFFF` 在数学上不可能到达 `Sleep`。注意**行为判据区分不出**
    # "睡 49.7 天"与"`Sleep(INFINITE)` 永久挂死"（5 秒窗口里都是超时）——
    # "永不传 0xFFFFFFFF"由 IR 静态核对保证（见 v4.270 CHANGELOG）。
    print("== sleep_ms 大正整数（会睡满，不能进 CASES） ==")
    sleep_huge_cases = [
        ("s89_sleep_huge", os.path.join(ROOT, "tests/selfhost/s89_sleep_huge.qma")),
    ]
    inf_src = os.path.join(BUILD, "sleep_infinite.qma")
    with open(inf_src, "w", encoding="utf-8") as f:
        f.write('fn main() {\n    sleep_ms(4294967295)   // 0xFFFFFFFF = INFINITE\n'
                '    print("done")\n}\n')
    sleep_huge_cases.append(("sleep_infinite", inf_src))
    for cname, csrc in sleep_huge_cases:
        outs = {}
        for tag, argv in (
                ("stage0", [PY, CLI, "build", csrc, "--target", "win"]),
                ("qlmc", _exe_runner(QLMC) + ["build", csrc, "--target", "win"])):
            out = os.path.join(BUILD, f"sleep_huge_{cname}_{tag}.exe")
            r = run_timed(argv + ["-o", out], cwd=ROOT,
                               capture_output=True, text=True, timeout=600)
            if r.timed_out:
                bad(f"{cname}: {tag} 构建超时（{r.timeout_s:.0f} s 预算内没有退出）")
                continue
            if r.returncode != 0 or not os.path.exists(out):
                bad(f"{cname}: {tag} 构建失败：{(r.stdout + r.stderr)[-200:]}")
                continue
            outs[tag] = out
        if len(outs) != 2:
            continue
        for tag, out in outs.items():
            # sp_run 迁移：超时不再抛 TimeoutExpired，而是返回 rc=124 +
            # `timed_out=True`（进程组已 SIGKILL、管道已收尾）；判据不变：
            # 「5 s 内没退出且没打 done」= 睡满，PASS。
            r = sp_run.run(_exe_runner(out), capture_output=True, timeout=5)
            if not getattr(r, "timed_out", False):
                bad(f"{cname}: {tag} 没有睡满（rc={r.returncode}，期望超时）"
                    f" stdout={r.stdout[:60]!r}")
            elif b"done" in (r.stdout or b""):
                bad(f"{cname}: {tag} 超时前已打印 done"
                    f"（stdout={(r.stdout or b'')[:60]!r}）")
            else:
                ok(f"{cname}: {tag} 睡满（timeout 5 杀掉，无 done 输出）")

    # ---- v5.66（defects4-D2）：`--slot-limit` 的上界必须给临时槽池留余量 ----
    #
    # 背景：CLI 原来写的合法区间是 64..512（MAX_SLOT），而分配器的临时槽池是
    # `tpool = MAX_SLOT - _slot_limit()`。取 512 时 tpool = 0，于是**任何**程序
    # （连 examples/fib.qma）都在 `_alloc` 里报「qlmc: 活跃临时值超过 0 个」
    # rc=2 —— 一条与 slot-limit 毫无关系的错误信息，看起来像编译器内部错。
    # 这是"CLI 声称支持、实际全坏"的静默缺陷。
    #
    # 判据：① 512 / 481 / 513 必须 rc=2，且诊断里出现新的上界 480 与"临时槽池"；
    #       ② 480（新的合法上界）必须真能编过并跑对 —— 否则只是把"全坏"挪了个位置。
    print("== --slot-limit 上界（v5.66 defects4-D2） ==")
    sl_src = os.path.join(BUILD, "slot_limit_bound.qma")
    with open(sl_src, "w", encoding="utf-8") as f:
        f.write('fn main() {\n    let a = 1\n    let b = 2\n    print(a + b)\n}\n')
    for bad_val in ("512", "481", "513", "999999"):
        try:
            r = sp_run.run(_exe_runner(QLMC) + ["build", sl_src, "--target", "pe",
                                                "--slot-limit", bad_val,
                                                "-o", os.path.join(BUILD, "sl_bad.exe")],
                           capture_output=True, text=True, timeout=120)
        except Exception as e:                              # noqa: BLE001
            bad(f"--slot-limit {bad_val}: 跑不起来：{e}")
            continue
        txt = (r.stdout or "") + (r.stderr or "")
        if r.returncode != 2:
            bad(f"--slot-limit {bad_val}: rc={r.returncode}（期望 2）{txt[-160:]}")
        elif "480" not in txt or "临时槽池" not in txt:
            bad(f"--slot-limit {bad_val}: 诊断没说清合法上界/原因：{txt[-200:]}")
        else:
            ok(f"--slot-limit {bad_val}: rc=2 且点名 480 + 临时槽池")
    sl_ok_exe = os.path.join(BUILD, "sl_ok.exe")
    r = sp_run.run(_exe_runner(QLMC) + ["build", sl_src, "--target", "pe",
                                        "--slot-limit", "480", "-o", sl_ok_exe],
                   capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        bad(f"--slot-limit 480（新上界）编不过：rc={r.returncode} "
            f"{(r.stdout or '')[-160:]}{(r.stderr or '')[-160:]}")
    else:
        rr = run_timed(_exe_runner(sl_ok_exe), capture_output=True, text=True,
                       timeout=60)
        if rr.timed_out:
            bad(timed_out_msg("--slot-limit 480 产物", rr))
        elif rr.returncode != 0 or (rr.stdout or "").strip() != "3":
            bad(f"--slot-limit 480: 产物 stdout={(rr.stdout or '')!r} rc={rr.returncode}（期望 3）")
        else:
            ok("--slot-limit 480（新上界）: 编过并跑出 3")

    # ---- v5.70（DEFECTS-R5 §2）：**数值参数的位数闸** ----
    #
    # 背景（defects4 §4.3 的低优先级残留）：`_cli_int` 只判"是不是数字字符"，
    # 不管长度。于是 `--heap-mb 18446744073709551616`（20 位，> INT64_MAX）
    # 一路走到 `raw.to_int()`，而 `to_int` 溢出是**运行期 fail-fast**：
    #     `quelmara: str.to_int() invalid decimal input (fail-fast)` rc=**1**
    # 退出码与其余 CLI 校验（rc=2）不一致，消息也看不出是哪个参数。
    #
    # 判据：① 超长/畸形值一律 rc=2 且诊断点名 `--heap-mb`；
    #       ② 合法值（1 / 4096 / 65536）仍然编得过 —— 否则只是把闸上得太狠。
    print("== --heap-mb 位数闸（v5.70 DEFECTS-R5 §2） ==")
    hm_src = os.path.join(BUILD, "heap_mb_digits.qma")
    with open(hm_src, "w", encoding="utf-8") as f:
        f.write('fn main() {\n    print(1)\n}\n')
    for bad_val in ("18446744073709551616", "99999999999999999999",
                    "92233720368547758071", "abc", "1e9", "0x10"):
        r = sp_run.run(_exe_runner(QLMC) + ["build", hm_src, "--target", "pe",
                                             "--heap-mb", bad_val,
                                             "-o", os.path.join(BUILD, "hm_bad.exe")],
                       capture_output=True, text=True, timeout=120)
        txt = (r.stdout or "") + (r.stderr or "")
        if r.returncode != 2:
            bad(f"--heap-mb {bad_val}: rc={r.returncode}（期望 2）{txt[-160:]}")
        elif "--heap-mb" not in txt:
            bad(f"--heap-mb {bad_val}: 诊断没点名参数：{txt[-200:]}")
        else:
            ok(f"--heap-mb {bad_val}: rc=2 且点名 --heap-mb（不再落 to_int 的 rc=1）")
    for good_val in ("1", "4096", "65536"):
        r = sp_run.run(_exe_runner(QLMC) + ["build", hm_src, "--target", "pe",
                                             "--heap-mb", good_val,
                                             "-o", os.path.join(BUILD, "hm_ok.exe")],
                       capture_output=True, text=True, timeout=120)
        if r.returncode != 0:
            bad(f"--heap-mb {good_val}（合法值）编不过：rc={r.returncode} "
                f"{(r.stdout or '')[-160:]}{(r.stderr or '')[-160:]}")
        else:
            ok(f"--heap-mb {good_val}（合法值）：编过（位数闸未误伤）")

    # ---- v5.66（defects4-D1）：**函数 IR 过大**必须明确拒绝（不是挂死）----
    #
    # 背景：`let x = 1+1+…+1`（n 项，语法完全合法）在基线编译器上是
    # Θ(2^n) 求解 —— n=20（43 条 IR）要 10.6 s、n=500 跑满 120 s 超时、
    # n=100 理论上是 10^19 年。**不崩溃、不报错，就是永远编不完**。
    # 同族的"平铺几千条语句"是 O(n²)（4 000 条 574 ms、8 000 条秒级）。
    #
    # 本轮不加增量 use/ndef（那要重构优化层生命周期，风险太高），只加
    # 一道**硬闸** `MAX_IR_OPS = 8192`（对普通源码 p99 1 891 有 4.3× 余量；
    # 全仓只有自举源码自己的 `_lower_expr` 8 558 条贴着它）。
    # 判据：① 超限必须 rc=2、诊断点名"IR 过大"+ 条数 + 上限，且**不产生产物**；
    #       ② 上限内的大函数（4 000 条语句 = 8 000 条 IR，紧贴但不超过闸）必须
    #          照常编过并跑对 —— 这条是"闸不会误伤"的证据。
    print("== 函数 IR 过大（v5.66 defects4-D1：拒绝而不是挂死） ==")
    ir_over_src = os.path.join(BUILD, "ir_over.qma")
    ir_over_exe = os.path.join(BUILD, "ir_over.exe")
    with open(ir_over_src, "w", encoding="utf-8") as f:
        f.write('fn main() {\n    let mut s = 0\n'
                + "".join("    s = s + %d\n" % (i + 1) for i in range(8300))
                + '    print(s)\n}\n')
    if os.path.exists(ir_over_exe):
        os.remove(ir_over_exe)
    try:
        r = sp_run.run(_exe_runner(QLMC) + ["build", ir_over_src, "--target", "pe",
                                            "-o", ir_over_exe],
                       capture_output=True, text=True, timeout=120)
        txt = (r.stdout or "") + (r.stderr or "")
        if r.returncode != 2:
            bad(f"IR 过大: rc={r.returncode}（期望 2）{txt[-160:]}")
        elif "IR 过大" not in txt or "8192" not in txt:
            bad(f"IR 过大: 诊断没点名原因/上限：{txt[-200:]}")
        elif os.path.exists(ir_over_exe):
            bad("IR 过大: rc=2 却仍产出了可执行产物（不允许静默产出）")
        else:
            ok("IR 过大: rc=2 + 点名「IR 过大」与上限 8192 + 无产物")
    except Exception as e:                                  # noqa: BLE001
        bad(f"IR 过大: 跑不起来：{e}")
    # 正向对照：同一形态但**在上限内**的大函数必须照常编过并跑对。
    ir_ok_src = os.path.join(BUILD, "ir_ok.qma")
    ir_ok_exe = os.path.join(BUILD, "ir_ok.exe")
    with open(ir_ok_src, "w", encoding="utf-8") as f:
        f.write('fn main() {\n    let mut s = 0\n'
                + "".join("    s = s + %d\n" % (i + 1) for i in range(4000))
                + '    print(s)\n}\n')
    try:
        r = sp_run.run(_exe_runner(QLMC) + ["build", ir_ok_src, "--target", "pe",
                                            "-o", ir_ok_exe],
                       capture_output=True, text=True, timeout=300)
        if r.returncode != 0:
            bad(f"IR 上限内大函数: 编不过 rc={r.returncode} "
                f"{(r.stdout or '')[-160:]}{(r.stderr or '')[-160:]}")
        else:
            rr = run_timed(_exe_runner(ir_ok_exe), capture_output=True,
                           text=True, timeout=60)
            want = 4000 * 4001 // 2
            if rr.timed_out:
                bad(timed_out_msg("IR 上限内大函数产物", rr))
            elif (rr.stdout or "").strip() != str(want):
                bad(f"IR 上限内大函数: stdout={(rr.stdout or '')!r}（期望 {want}）")
            else:
                ok(f"IR 上限内大函数（4 000 条语句）: 编过并跑出 {want}")
    except Exception as e:                                  # noqa: BLE001
        bad(f"IR 上限内大函数: 跑不起来：{e}")

    # ---- v4.306：目标平台门禁（两个"静默成功"必须明确拒绝）----
    #
    # 背景：跨平台现状审计发现两条**静默产出不可执行产物**的路：
    #   ① qlmc `--target macho`：只有容器写入器，运行库仍是 Win32 IAT、
    #      没有 __DATA/__BSS；实测 70/71 个 std 模块都能"静默编过"。
    #   ② stage-0 在 Darwin 上 `--target native`：`native` 是「裸 ELF64」
    #      后端名，产出 Linux ELF（macOS 上 Exec format error），但用户会
    #      以为编出了 macOS 程序。
    # 修法：两条都 fail-fast。这里钉住"必须报错且不产生产物"。
    print("== 目标平台门禁：macho（qlmc）与 Darwin native（stage-0）必须拒绝 ==")
    macho_src = os.path.join(BUILD, "target_gate_macho.qma")
    with open(macho_src, "w", encoding="utf-8") as f:
        f.write('fn main() { print("x") }\n')
    macho_out = os.path.join(BUILD, "target_gate_macho.bin")
    if os.path.exists(macho_out):
        os.remove(macho_out)
    r = sp_run.run(_exe_runner(QLMC) + ["build", macho_src,
                                            "--target", "macho", "-o", macho_out],
                       cwd=ROOT, capture_output=True, text=True)
    terr = r.stderr or ""
    if r.returncode == 2 and "macho" in terr and "未实现" in terr:
        ok("qlmc --target macho：明确拒绝（rc=2 且点名'未实现运行库'）")
    else:
        bad(f"qlmc --target macho 应明确拒绝：rc={r.returncode} "
            f"stderr={terr[-200:]!r}")
    if os.path.exists(macho_out):
        bad("qlmc --target macho 被拒绝后仍留下了产物文件 —— 必须不产出")
    else:
        ok("qlmc --target macho：拒绝后无产物")
    # stage-0：模拟 Darwin（platform.system()='Darwin'）——走的是同一份
    # `build()` 分支；断言 rc=1、诊断含 "--target native"/"ELF"/"macOS"。
    sim = os.path.join(BUILD, "darwin_native_gate.py")
    # 复位：上一轮若留下产物，这条判据会假红（v5.56 集成时实测：build/ 里
    # 有一份 2026-12-13 的 darwin_gate_out，finalgate 的干净工作树看不到）。
    # 判据是"拒绝后必须不产出"，前提是跑之前没有旧产物。
    try:
        os.remove(os.path.join(BUILD, "darwin_gate_out"))
    except OSError:
        pass
    with open(sim, "w", encoding="utf-8") as f:
        f.write("import sys, platform, os\n"
                "platform.system = lambda: 'Darwin'\n"
                "platform.machine = lambda: 'x86_64'\n"
                f"sys.path.insert(0, {os.path.join(ROOT, 'tools', 'stage0')!r})\n"
                "import qlm_cli\n"
                f"sys.argv = ['qlm_cli.py', 'build', "
                f"{os.path.join(ROOT, 'examples', 'hello.qma')!r}, "
                "'--target', 'native', '-o', " 
                f"{os.path.join(BUILD, 'darwin_gate_out')!r}]\n"
                "try:\n"
                "    print('RC=', qlm_cli.main())\n"
                "except SystemExit as e:\n"
                "    print('RC=', e.code)\n")
    r = sp_run.run([PY, sim], cwd=ROOT, capture_output=True, text=True)
    txt = (r.stdout or "") + (r.stderr or "")
    if "RC= 1" in txt and "--target native" in txt and "ELF" in txt and "macOS" in txt:
        ok("stage-0 Darwin --target native：明确拒绝（rc=1 且诊断点名 macOS/ELF）")
    else:
        bad(f"stage-0 Darwin --target native 应明确拒绝：out={txt[-260:]!r}")
    if os.path.exists(os.path.join(BUILD, "darwin_gate_out")):
        bad("stage-0 Darwin --target native 被拒绝后仍留下了产物 —— 必须不产出")
    else:
        ok("stage-0 Darwin --target native：拒绝后无产物")
    # ---- v4.307：运行时诊断的一致性（除零 / 用户函数实参个数）----
    #
    # 判据：两侧**都必须 fail-fast**，且消息体逐字节一致。
    # CLI 前缀各自保留（stage-0 `[qlm] 编译错误：` / qlmc `qlmc: `）——
    # 强行统一前缀会制造新分叉；比较的是**去掉前缀后的消息体**。
    print("== 运行时诊断一致性（除零 / 用户函数 arity，v4.307） ==")

    _DIAG_PREFIXES = ("[qlm] 编译错误：", "qlmc: ")

    def _diag_body(err):
        # v5.59（M29）：先剥掉 wine 的环境噪声行（`error: XDG_RUNTIME_DIR ...`、
        # `err:winediag:nodrv_*`、`err:hid:*` ...）。它们会排在真正的诊断
        # 正文前面，旧实现取 `splitlines()[0]` 于是拿噪声当正文 —— 8 条
        # 环境假红（诊断正文与 rc 其实都对）。规则与 `qlm_diag_norm.py`
        # 的第 2 步同一份，不另写。
        e = strip_noise_lines(err).strip()
        for pref in _DIAG_PREFIXES:
            if e.startswith(pref):
                e = e[len(pref):]
                break
        return e.splitlines()[0].strip() if e else ""

    def _try_build(side, src, out):
        if side == "s0":
            r = sp_run.run([PY, CLI, "build", src, "--target", "win",
                                "-o", out], capture_output=True, text=True)
        else:
            r = sp_run.run(_exe_runner(QLMC) + ["build", src, "-o", out],
                               capture_output=True, text=True)
        return r.returncode, r.stderr or "", os.path.exists(out)

    def _write_snip(name, text):
        path = os.path.join(BUILD, name + ".qma")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    # 1) 常量除零：两侧编译期拒绝，消息体一致
    for opname, op in (("div", "/"), ("mod", "%")):
        src = _write_snip("v4307_const_" + opname,
                          "fn main() {\n    print(10 " + op + " 0)\n}\n")
        rc0, se0, _ = _try_build("s0", src, os.path.join(BUILD, "v4307_c0.exe"))
        rc1, se1, _ = _try_build("q", src, os.path.join(BUILD, "v4307_c1.exe"))
        b0, b1 = _diag_body(se0), _diag_body(se1)
        if rc0 != 0 and rc1 != 0 and b0 == b1 == "integer division by zero":
            ok(f"常量除零 {op} 0：两侧编译期拒绝，消息体一致（{b0}）")
        else:
            bad(f"常量除零 {op} 0：期望两侧拒绝且消息体=integer division by zero，"
                f"实际 s0 rc={rc0} {b0!r} / qlmc rc={rc1} {b1!r}")

    # 2) 用户函数实参个数：两侧编译期拒绝，消息体逐字节一致（v4.267 / v4.307）
    for tag, call, given in (("extra", "f(1, 2, 3)", 3), ("missing", "f(1)", 1)):
        src = _write_snip("v4307_arity_" + tag,
                          "fn f(a: int, b: int) -> int { return a + b }\n"
                          "fn main() {\n    print(" + call + ")\n}\n")
        rc0, se0, _ = _try_build("s0", src, os.path.join(BUILD, "v4307_a0.exe"))
        rc1, se1, _ = _try_build("q", src, os.path.join(BUILD, "v4307_a1.exe"))
        b0, b1 = _diag_body(se0), _diag_body(se1)
        want = f"函数 f 需要 2 个实参，给了 {given} 个"
        if rc0 != 0 and rc1 != 0 and b0 == b1 == want:
            ok(f"用户函数 arity（{tag}）：两侧编译期拒绝，消息体一致（{b0}）")
        else:
            bad(f"用户函数 arity（{tag}）：期望 {want!r}，"
                f"实际 s0 rc={rc0} {b0!r} / qlmc rc={rc1} {b1!r}")

    # 2b) `substr` 字面量 + 常量下标切在多字节 UTF-8 字符中间（v4.323）：
    # 两侧都必须在**编译期**拒绝，消息体逐字节一致。运行期不做检查
    # （会拖慢所有 substr），所以这里只钉静态可判定的子集。
    for tag, e_lo, e_n in (("cut-start", 0, 1), ("cut-end", 2, 1)):
        src = _write_snip("v4323_substr_" + tag,
                          'fn main() {\n'
                          '    print(substr("中", ' + str(e_lo) + ", "
                          + str(e_n) + "))\n}\n")
        rc0, se0, _ = _try_build("s0", src, os.path.join(BUILD, "v4323_s0.exe"))
        rc1, se1, _ = _try_build("q", src, os.path.join(BUILD, "v4323_q.exe"))
        b0, b1 = _diag_body(se0), _diag_body(se1)
        want = (f"line 2: substr 切在多字节 UTF-8 字符中间"
                f"（字节 {e_lo}..{e_lo + e_n}），字符级切片请用 std/utf8")
        if rc0 != 0 and rc1 != 0 and b0 == b1 == want:
            ok(f"substr UTF-8 边界（{tag}）：两侧编译期拒绝，消息体一致（{b0}）")
        else:
            bad(f"substr UTF-8 边界（{tag}）：期望 {want!r}，"
                f"实际 s0 rc={rc0} {b0!r} / qlmc rc={rc1} {b1!r}")

    # 2c) lexer 期诊断带列号（v4.323）：token 结构不动，col 只在 lexer 内部；
    # 两侧消息体必须逐字节一致（parser 期诊断仍只有行号）。
    src = _write_snip("v4323_lex_col",
                      "fn main() {\n    print(1)\n    $\n}\n")
    rc0, se0, _ = _try_build("s0", src, os.path.join(BUILD, "v4323_lc0.exe"))
    rc1, se1, _ = _try_build("q", src, os.path.join(BUILD, "v4323_lc1.exe"))
    b0, b1 = _diag_body(se0), _diag_body(se1)
    want = "line 3, col 5: 非法字符 '$'"
    if rc0 != 0 and rc1 != 0 and b0 == b1 == want:
        ok(f"lexer 列号：两侧编译期拒绝，消息体一致（{b0}）")
    else:
        bad(f"lexer 列号：期望 {want!r}，"
            f"实际 s0 rc={rc0} {b0!r} / qlmc rc={rc1} {b1!r}")

    # 3) 运行期除零：两侧 rc=1 + 同一条 stderr（与 stage-0 的 __div0_fail 对齐）
    _EXPECT_DIV0 = b"quelmara: integer division by zero (fail-fast)\n"
    for opname, op in (("div", "/"), ("mod", "%")):
        # 除数必须是**运行期才知道**的值：`let z = 0` 这种会被 qlmc 的常量
        # 传播在编译期折掉（v4.307 的 `_fold_bin` 会直接拒绝），走不到运行期守卫。
        src = _write_snip("v4307_rt_" + opname,
                          "fn dz(z: int) -> int {\n    return 10 " + op + " z\n}\n"
                          "fn main() {\n    print(dz(len(args())))\n}\n")
        o0 = os.path.join(BUILD, "v4307_rt0.exe")
        o1 = os.path.join(BUILD, "v4307_rt1.exe")
        rc0, se0, ok0 = _try_build("s0", src, o0)
        rc1, se1, ok1 = _try_build("q", src, o1)
        if not (ok0 and ok1):
            bad(f"运行期除零 {op}：构建失败 s0={rc0} qlmc={rc1}")
            continue
        for _p in (o0, o1):
            try:
                os.chmod(_p, 0o755)
            except OSError:
                pass
        r0 = run_timed(_exe_runner(o0), capture_output=True)
        r1 = run_timed(_exe_runner(o1), capture_output=True)
        same = (r0.returncode == 1 and r1.returncode == 1
                and _EXPECT_DIV0 in r0.stderr and _EXPECT_DIV0 in r1.stderr
                and compare_diag(r0.stderr, r1.stderr) != "diff")
        if same:
            ok(f"运行期除零 {op}：两侧 rc=1 + stderr 同一条（fail-fast）")
        else:
            bad(f"运行期除零 {op}：期望两侧 rc=1 且 stderr 一致；实得 "
                f"s0 rc={r0.returncode} {r0.stderr[-120:]!r} / "
                f"qlmc rc={r1.returncode} {r1.stderr[-120:]!r}")

    # ------------------------------------------------------------------
    # v5.65（task-14）：**输入健壮性 / 运行时边界漏洞**（生成式坏输入）
    #
    # 为什么这些用例**不落成 `tests/robust_bad*.qma` 文件**：
    # `tests/lexdiff.py` / `parsediff.py` / `bodydiff.py` 会把 `tests/**/*.qma`
    # 当"合法源码"整份扫一遍（token / 声明 / body 的 oracle 对拍），而这些
    # 用例的前提恰恰是"词法与解析必须拒绝" —— 落进 tests/ 会把三道词法/语法
    # 门禁变成假红。所以按仓库既有惯例（`_write_snip` 写 build/）在运行期
    # 生成，只在这里断言。**能同时是合法程序的**边界（越界/OOM/f64 契约）
    # 已经落成 `tests/robust_*.qma` 并进 CASES 差分档。
    # ------------------------------------------------------------------
    print("== 输入健壮性：嵌套/字面量/UTF-8 必须 fail-fast（v5.65） ==")

    def _robust_reject(tag, text, want_sub, want_rc=(1, 2), raw=False):
        """把坏输入写进 build/，两侧各编一次：必须都拒绝、都给同一条正文。

        判据三条（缺一不可）：
          * 两侧 rc 各自符合惯例（stage-0 1 / qlmc 2）；
          * 两侧**都没有产物**（"拒绝"不能只体现在退出码上）；
          * 去掉 CLI 前缀后的正文**逐字相同**且含 `want_sub`。
        """
        path = os.path.join(BUILD, "robust_gen_" + tag + ".qma")
        if raw:
            with open(path, "wb") as f:
                f.write(text)
        else:
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
        o0 = os.path.join(BUILD, "robust_gen_" + tag + "_s0.exe")
        o1 = os.path.join(BUILD, "robust_gen_" + tag + "_q.exe")
        for _o in (o0, o1):
            if os.path.exists(_o):
                os.remove(_o)
        rc0, se0, have0 = _try_build("s0", path, o0)
        rc1, se1, have1 = _try_build("q", path, o1)
        # 这里**必须**用模块级的 `neg_msg_body`：它剥的是「两侧 CLI 前缀」
        # （`[qlm] 编译错误：` / `error: `），与本文件 `_diag_body` 的
        # `_DIAG_PREFIXES` 不同 —— 后者是给"诊断前面可能夹 wine 噪声"的
        # 场景用的，只认 `[qlm] 编译错误：`/`qlmc: `，**不含 `error: `**。
        # 第一版用 `_diag_body` 于是 11 条红全是同一个原因：正文其实逐字
        # 相同，只是 qlmc 侧多带了 `error: ` 前缀没被剥掉。
        b0, b1 = neg_msg_body(se0), neg_msg_body(se1)
        if (rc0 == want_rc[0] and rc1 == want_rc[1] and not have0 and not have1
                and b0 == b1 and want_sub in b0):
            ok(f"{tag}：两侧都 fail-fast（rc={rc0}/{rc1}、无产物）且正文逐字相同"
               f"「{b0[:56]}」")
        else:
            bad(f"{tag}：期望 rc={want_rc}、无产物、正文都含 {want_sub!r} 且逐字相同；"
                f"实得 stage0 rc={rc0} have={have0} {b0[:110]!r} / "
                f"qlmc rc={rc1} have={have1} {b1[:110]!r}")

    _NEST_MAX = 512
    # ① 表达式嵌套 600 层（> 上限）——修前 qlmc 是**静默退出 1**（栈耗尽）
    _robust_reject("nest_expr",
                   "fn main() {\n    let x = " + "(" * (600) + "1" +
                   ")" * (600) + "\n    print(x)\n}\n", "嵌套层次过深")
    # ② 未闭合的 600 层括号：同样是递归深度（不只有"配平"才算）
    _robust_reject("nest_unclosed",
                   "fn main() {\n    let x = " + "(" * (600) + "1\n}\n",
                   "嵌套层次过深")
    # ③ 语句嵌套 600 层 if 块（parse_block↔parse_stmt 递归）
    _robust_reject("nest_block",
                   "fn main() {\n" + "    if 1 == 1 {\n" * 600 +
                   "        print(1)\n" + "    }\n" * 600 + "}\n",
                   "嵌套层次过深")
    # ④ 前缀运算符链 600 个 `-`（unary 自递归）
    _robust_reject("nest_prefix",
                   "fn main() {\n    print(" + "-" * 600 + "1)\n}\n",
                   "嵌套层次过深")
    # ⑤ 超过 64 位的整型字面量：**静默回绕**是修前的行为（10^38 → 687399551400673279）
    _robust_reject("int_lit_dec",
                   "fn main() {\n    print(99999999999999999999999999999999999999)\n}\n",
                   "整数常量超出 64 位范围")
    _robust_reject("int_lit_hex",
                   "fn main() {\n    print(0x10000000000000000)\n}\n",
                   "整数常量超出 64 位范围")
    _robust_reject("int_lit_bin",
                   "fn main() {\n    print(0b1" + "0" * 64 + ")\n}\n",
                   "整数常量超出 64 位范围")
    _robust_reject("int_lit_oct",
                   "fn main() {\n    print(0o2" + "0" * 21 + ")\n}\n",
                   "整数常量超出 64 位范围")
    # ⑥ 源码不是合法 UTF-8（修前 qlmc **编过**并把裸字节搬进产物字符串）
    _robust_reject("utf8_str", b'fn main() {\n    print("\xff\xfe")\n}\n',
                   "源文件不是合法的 UTF-8", raw=True)
    _robust_reject("utf8_cmt", b"fn main() {\n    let x = 1 // \xc3\n    print(x)\n}\n",
                   "源文件不是合法的 UTF-8", raw=True)
    _robust_reject("utf8_overlong", b"fn main() {\n    print(1)\n}\n// \xc0\xaf\n",
                   "源文件不是合法的 UTF-8", raw=True)

    # ⑦ **正向对照**：512 层以内必须照常编过、跑出正确值（判据不能误伤正常源码）
    ok_src = os.path.join(BUILD, "robust_gen_ok_400.qma")
    with open(ok_src, "w", encoding="utf-8") as f:
        f.write("fn main() {\n    let x = " + "(" * 400 + "1" + ")" * 400 +
                "\n    print(x)\n}\n")
    o0 = os.path.join(BUILD, "robust_gen_ok_400_s0.exe")
    o1 = os.path.join(BUILD, "robust_gen_ok_400_q.exe")
    rc0, se0, have0 = _try_build("s0", ok_src, o0)
    rc1, se1, have1 = _try_build("q", ok_src, o1)
    if rc0 == 0 and rc1 == 0 and have0 and have1:
        ok("嵌套 400 层（< 512 上限）：两侧照常编过（判据不误伤正常源码）")
    else:
        bad(f"嵌套 400 层应照常编过：s0 rc={rc0} have={have0} / qlmc rc={rc1} "
            f"have={have1} {(se0 + se1)[-160:]!r}")

    # ⑧ `--out` 指到**目录**（不可写目标）：两端都必须"一条诊断 + rc=1"，
    #    不许 Python traceback。修前 stage-0 直接抛 IsADirectoryError 栈。
    print("== CLI 边界：--out 不可写 / import 路径注入（v5.65） ==")
    out_dir = os.path.join(BUILD, "robust_out_is_dir")
    os.makedirs(out_dir, exist_ok=True)
    src_ok = _write_snip("robust_out_probe", "fn main() {\n    print(1)\n}\n")
    r0 = sp_run.run([PY, CLI, "build", src_ok, "--target", "win", "-o", out_dir],
                        capture_output=True, text=True)
    r1 = sp_run.run(_exe_runner(QLMC) + ["build", src_ok, "-o", out_dir],
                        capture_output=True, text=True, env=_RUN_ENV)
    tb = "Traceback (most recent call last)"
    e0 = r0.stdout + r0.stderr
    e1 = r1.stdout + r1.stderr
    if (r0.returncode != 0 and r1.returncode != 0
            and tb not in e0 and tb not in e1
            and "产物写入失败" in e0 and "fail-fast" in e1):
        ok("--out 是目录：两侧 rc!=0 + 一条诊断（无 traceback）"
           f"「{e0.strip().splitlines()[-1][:60]}」")
    else:
        bad("--out 是目录：期望两侧 rc!=0、无 traceback、各自一条诊断；实得 "
            f"s0 rc={r0.returncode} {e0.strip()[-120:]!r} / "
            f"qlmc rc={r1.returncode} {e1.strip()[-120:]!r}")

    # ⑨ import 路径注入：`..` 与绝对路径必须在**词法层**就被拒
    #    （否则 import 名会被拼进路径再读盘 —— 路径遍历）。
    for tag, line in (("dotdot", "import ../../etc/passwd"),
                      ("abs", "import /etc/hostname")):
        src = _write_snip("robust_imp_" + tag,
                          line + "\nfn main() {\n    print(1)\n}\n")
        o0 = os.path.join(BUILD, "robust_imp_" + tag + "_s0.exe")
        o1 = os.path.join(BUILD, "robust_imp_" + tag + "_q.exe")
        for _o in (o0, o1):
            if os.path.exists(_o):
                os.remove(_o)
        rc0, se0, have0 = _try_build("s0", src, o0)
        rc1, se1, have1 = _try_build("q", src, o1)
        if rc0 != 0 and rc1 != 0 and not have0 and not have1:
            ok(f"import 路径注入（{tag}）：两侧都拒绝、无产物")
        else:
            bad(f"import 路径注入（{tag}）应被拒：s0 rc={rc0} have={have0} / "
                f"qlmc rc={rc1} have={have1} {(se0 + se1)[-120:]!r}")

    # ⑩ 句柄误用：double-close / 关掉之后再用 —— 必须是**确定的错误值**，不许崩。
    #    （`std.fs` 是 PE 专有：ELF 侧 `@ffi` 声明期就拒绝，所以只跑 PE 差分。）
    print("== stdlib 运行时边界：fs 句柄误用（v5.65） ==")
    fs_src = _write_snip("robust_fs_double_close",
                         'import std.fs\n'
                         'fn main() {\n'
                         '    let path = "build/robust_fs_double_close.tmp"\n'
                         '    let h = fs_open(path, "w")\n'
                         '    print(h != -1)\n'
                         '    print(fs_write(h, "hello"))\n'
                         '    print(fs_close(h))\n'
                         '    print(fs_close(h))\n'
                         '    print(len(fs_read(h, 8)))\n'
                         '}\n')
    o0 = os.path.join(BUILD, "robust_fs_dc_s0.exe")
    o1 = os.path.join(BUILD, "robust_fs_dc_q.exe")
    rc0, se0, have0 = _try_build("s0", fs_src, o0)
    rc1, se1, have1 = _try_build("q", fs_src, o1)
    _FS_WANT = b"true\n5\n0\n-1\n0\n"
    if not (rc0 == 0 and rc1 == 0 and have0 and have1):
        bad(f"fs double-close 夹具应编过：s0 rc={rc0} / qlmc rc={rc1} "
            f"{(se0 + se1)[-160:]!r}")
    else:
        for _p in (o0, o1):
            try:
                os.chmod(_p, 0o755)
            except OSError:
                pass
        a = run_timed(_exe_runner(o0), capture_output=True, env=_RUN_ENV)
        b = run_timed(_exe_runner(o1), capture_output=True, env=_RUN_ENV)
        if a.returncode == 0 and b.returncode == 0 and a.stdout == b.stdout == _FS_WANT:
            ok("fs double-close / 关闭后再读：两侧 rc=0 且输出确定"
               "（close 0 次成功、再关 -1、读回 0 字节）")
        else:
            bad(f"fs double-close：期望两侧输出 {_FS_WANT!r}；实得 "
                f"s0 rc={a.returncode} {a.stdout!r} / qlmc rc={b.returncode} {b.stdout!r}")

    # ---- v4.322：ELF 网络内建的正/负例（"能编能跑"不是"编过就算"）----
    print("== ELF UDP：std 模块编得过 / v6 明确拒绝 / IR 无 CALLIAT ==")
    for rel, expect_ok in (
            ("std/net/udp.qma", True),     # v4.322 新解锁
            ("std/net/dns.qma", True),     # 依赖 udp_open/udp_sendto/udp_recvfrom_to
            ("std/net/udp6.qma", False)):  # IPv6 未实现 -> 必须明确拒绝
        out = os.path.join(BUILD, "udp_lib_" + os.path.basename(rel) + ".bin")
        if os.path.exists(out):
            os.remove(out)
        r = sp_run.run(_exe_runner(QLMC) + ["build", os.path.join(ROOT, rel),
                                                "-lib", "--target", "elf",
                                                "-o", out],
                           cwd=ROOT, capture_output=True, text=True)
        have = os.path.exists(out)
        if expect_ok:
            if r.returncode == 0 and have:
                ok(f"{rel} -lib --target elf：rc=0 有产物（ELF 网络内建生效）")
            else:
                bad(f"{rel} -lib --target elf 应成功：rc={r.returncode} "
                    f"artifact={have} {(r.stdout + r.stderr)[-160:]!r}")
        else:
            if r.returncode != 0 and not have:
                ok(f"{rel} -lib --target elf：明确拒绝（rc={r.returncode}）且无产物")
            else:
                bad(f"{rel} -lib --target elf 应被拒绝：rc={r.returncode} "
                    f"artifact={have} —— 不允许'编过但运行期崩'")
    # IR 层证据：ELF 目标的 UDP 探针不得出现任何 CALLIAT（IAT），
    # 且必须真的发出 socket/sendto/recvfrom/bind 四个 syscall 号。
    r = sp_run.run(_exe_runner(QLMC) + ["irdump",
                                            os.path.join(ROOT, "tests/selfhost/s107_udp_loopback.qma"),
                                            "main", "--target", "elf"],
                       cwd=ROOT, capture_output=True, text=True)
    ir = r.stdout or ""
    n_iat = len([ln for ln in ir.splitlines() if "CALLIAT" in ln])
    nums = set()
    for ln in ir.splitlines():
        toks = ln.split()
        if len(toks) < 3 or toks[1] not in ("SYSARG", "SYSCALL") or "imm=" not in ln:
            continue
        try:
            v = int(ln.rsplit("imm=", 1)[1].split()[0])
        except (ValueError, IndexError):
            continue
        if toks[1] == "SYSCALL":
            nums.add(v & 0xFFFF)
    need = {41, 44, 45, 49}
    if n_iat == 0 and need.issubset(nums):
        ok(f"irdump --target elf：CALLIAT=0 且 SYSYSCALL 含 {sorted(need)}（真裸 syscall）")
    else:
        bad(f"irdump --target elf 不符：CALLIAT={n_iat} nums={sorted(nums)}"
            f"（应 CALLIAT=0 且含 {sorted(need)}）")

    # ---- v4.323：ELF TCP 内建的正例 + IR 层证据 ----
    #
    # 与 UDP 同一纪律：**"编得过"不算数**，要机器可验证"真走裸 syscall"。
    # 这里只做编译期/IR 期断言（qlmc_test 在 Windows CI 上也跑，不能 execve
    # ELF）；ELF 产物的运行时逐字节差分由 `tests/elf_diff.py` 的
    # `tcp_loopback` 用例负责。
    print("== ELF TCP：std/net 编得过 / IR 无 CALLIAT + syscall 号 ==")
    for rel in ("std/net.qma",           # tcp_listen/listen6/connect/send/recv...
                "std/net/addr.qma"):     # tcp_peer_raw（peer_ip / peer_port）
        out = os.path.join(BUILD, "tcp_lib_" + os.path.basename(rel) + ".bin")
        if os.path.exists(out):
            os.remove(out)
        r = sp_run.run(_exe_runner(QLMC) + ["build", os.path.join(ROOT, rel),
                                                "-lib", "--target", "elf",
                                                "-o", out],
                           cwd=ROOT, capture_output=True, text=True)
        have = os.path.exists(out)
        if r.returncode == 0 and have:
            ok(f"{rel} -lib --target elf：rc=0 有产物（ELF TCP 内建生效）")
        else:
            bad(f"{rel} -lib --target elf 应成功：rc={r.returncode} "
                f"artifact={have} {(r.stdout + r.stderr)[-160:]!r}")

    def _elf_ir_probe(tag, src, need, fns=("main",)):
        """irdump --target elf：CALLIAT 必须 0，SYSCALL 号集合必须含 need。

        `fns` 是**要扫的函数名列表**：`irdump` 一次只 dump 一个函数，
        所以多函数夹具（s110 的 main/_echo/_wake/_timer —— 拆开是为了
        压 416 帧槽）必须逐个 dump 再取并集。只扫 `main` 会把 eventfd /
        timerfd 的 syscall 号漏掉（v5.3 实测：第一次就是这么误报的）。
        """
        n = 0
        got = set()
        for fn in fns:
            r = sp_run.run(_exe_runner(QLMC) + ["irdump", src, fn,
                                                    "--target", "elf"],
                               cwd=ROOT, capture_output=True, text=True)
            ir = r.stdout or ""
            n += len([ln for ln in ir.splitlines() if "CALLIAT" in ln])
            for ln in ir.splitlines():
                toks = ln.split()
                if (len(toks) < 3 or toks[1] not in ("SYSARG", "SYSCALL")
                        or "imm=" not in ln):
                    continue
                try:
                    v = int(ln.rsplit("imm=", 1)[1].split()[0])
                except (ValueError, IndexError):
                    continue
                if toks[1] == "SYSCALL":
                    got.add(v & 0xFFFF)
        if n == 0 and need.issubset(got):
            ok(f"irdump --target elf（{tag}）：CALLIAT=0 且 SYSCALL 含 "
               f"{sorted(need)}（真裸 syscall）")
        else:
            bad(f"irdump --target elf（{tag}）不符：CALLIAT={n} "
                f"nums={sorted(got)}（应 CALLIAT=0 且含 {sorted(need)}）")

    # ① 四格夹具：listen/connect/accept/send/recv/recv_to/send_n/send_n_to/
    #    close 用到的 syscall 号一个不少（socket 41 / connect 42 / accept 43 /
    #    sendto 44 / recvfrom 45 / bind 49 / listen 50 / poll 7 /
    #    setsockopt 54 / close 3）。
    _elf_ir_probe("s108", os.path.join(ROOT, "tests/selfhost/s108_tcp_loopback.qma"),
                  {3, 7, 41, 42, 43, 44, 45, 49, 50, 54})
    # ② `tcp_peer_raw`（getpeername 52）**放不进四格夹具**：stage-0 的 native
    #    后端把它发成 winapi getpeername（Linux 上编不出），四格无法对齐。
    #    所以单独用一条 IR 探针钉住它；运行期证据见 v4.323 CHANGELOG。
    _elf_ir_probe("peer_raw", _write_snip(
        "v4323_tcp_peer_ir",
        "fn main() {\n"
        "    let fd = tcp_connect(\"127.0.0.1\", 9)\n"
        "    let raw = tcp_peer_raw(fd)\n"
        "    print(len(raw))\n"
        "}\n"), {41, 42, 52})

    # ---- v4.325：C 回调的 Win64 整数 ABI 门禁（irdump 层 + 源码契约）----
    #
    # 背景：v4.324 调研发现 qlmc 的整数回调"今天就能用"（P1-P3 实测），但
    # **没有任何门禁钉住它**。qlmc 的整数 ABI 是 Win64（实参 `RCX RDX R8 R9`
    # + `[rsp+32+8k]` 栈实参 + 32 B shadow + call 点 `rsp≡0`）——这正是
    # Windows 调回调时用的布局，所以是"零指令 identity"。任何人改
    # `_emit_call_args` / `OP_ARG` / CALLIAT 发射都可能静默破坏它。
    #
    # 判据分两层：
    #   ① **IR 层**：三条回调夹具里每个 `CALLIAT` 之前的 `ARG` 必须是
    #      `imm=0..nreg-1` 升序（发射期映射到 RCX/RDX/R8/R9），第 5+ 个实参
    #      必须是 `STKARG 32/40/48`，且 `STKALLOC` 正好 =
    #      align16(32 + 8*nstk)（32 B shadow 恒在）；`main`/回调的
    #      `frame>=32` 证明 shadow 没被优化掉；回调的 `PARAM 0..n-1` 证明
    #      形参读取还在。
    #   ② **源码契约**：`_arg_reg_of` / `_out_arg_reg` 的 return 序列必须
    #      严格是 `RCX RDX R8 R9`，`_emit_call_args` 必须还含 shadow/栈实参/
    #      `argbase + ai` 布局代码。IR 看不见寄存器名（`ARG imm` 只显示槽号），
    #      所以这一层专门抓"寄存器顺序被换成 SysV/RDI 序"的红旗。
    print("== C 回调：Win64 整数 ABI（irdump 布局 + 源码寄存器契约） ==")

    _CALL_OPS = {"CALL", "CALLRT", "CALLIAT", "CALLR", "CALLV"}

    def _ir_ops(ir):
        """从 irdump 文本抽 (op, imm)：`  3  ARG ... imm=0` → ("ARG", 0)。"""
        out = []
        for ln in (ir or "").splitlines():
            m = re.match(r"\s*\d+\s+([A-Z0-9]+)\b", ln)
            if not m:
                continue
            mi = re.search(r"\bimm=(-?\d+)", ln)
            out.append((m.group(1), int(mi.group(1)) if mi else 0))
        return out

    def _irdump_ir(tag, src, fn):
        r = sp_run.run(_exe_runner(QLMC) + ["irdump", src, fn],
                           cwd=ROOT, capture_output=True, text=True, env=_RUN_ENV)
        if r.returncode != 0:
            bad(f"irdump {tag}/{fn} 失败：rc={r.returncode} "
                f"{(r.stdout + r.stderr)[-200:]!r}")
            return None
        return r.stdout or ""

    def _ir_frame(tag, ir):
        m = re.search(r"frame=(\d+)B", ir or "")
        if not m:
            bad(f"{tag}: irdump 头部没有 frame=NB")
            return -1
        return int(m.group(1))

    def _win64_layout(tag, ir, expect, report=True):
        """expect: {CALLIAT imm 槽: 实参个数}；逐调用核对 Win64 装载形态。

        report=False 只返回错误条数（门禁自检用，不计 FAIL）。
        """
        ops = _ir_ops(ir)
        windows = {}
        for i, (op, imm) in enumerate(ops):
            if op != "CALLIAT":
                continue
            j = i - 1
            while j >= 0 and ops[j][0] not in _CALL_OPS:
                j -= 1
            windows.setdefault(imm, []).append(ops[j + 1:i])
        nbad = 0
        for slot, nargs in sorted(expect.items()):
            if slot not in windows:
                if report:
                    bad(f"{tag}: irdump 里缺少 CALLIAT imm={slot}（@ffi 槽位被挪动？）")
                nbad += 1
                continue
            for win in windows[slot]:
                args = [(k, v) for k, (op, v) in enumerate(win) if op == "ARG"]
                stks = [(k, v) for k, (op, v) in enumerate(win) if op == "STKARG"]
                allocs = [(k, v) for k, (op, v) in enumerate(win) if op == "STKALLOC"]
                nreg = min(nargs, 4)
                nstk = max(0, nargs - 4)
                want_args = list(range(nreg))
                want_stk = [32 + 8 * k for k in range(nstk)]
                want_alloc = 0 if nstk == 0 else ((32 + 8 * nstk + 15) // 16) * 16
                arg_imms = [v for _, v in args]
                stk_imms = [v for _, v in stks]
                errs = []
                if arg_imms != want_args:
                    errs.append(f"寄存器实参序列 {arg_imms} != {want_args}"
                                "（升序 = RCX→RDX→R8→R9）")
                if stk_imms != want_stk:
                    errs.append(f"栈实参 {stk_imms} != {want_stk}"
                                "（Win64 从 [rsp+32] 起）")
                if want_alloc:
                    if len(allocs) != 1 or allocs[0][1] != want_alloc:
                        errs.append(f"STKALLOC {[(k, v) for k, v in allocs]} "
                                    f"!= [{want_alloc}]（32 shadow + 8*nstk，补齐 16）")
                elif allocs:
                    errs.append(f"≤4 参的调用不该开栈区："
                                f"{[(k, v) for k, v in allocs]}")
                if nstk and stks and args and \
                        max(k for k, _ in stks) > min(k for k, _ in args):
                    errs.append("栈实参没有先于寄存器实参（v2.33 的 R8/R9 覆盖坑）")
                if errs:
                    if report:
                        bad(f"{tag}: CALLIAT imm={slot}（{nargs} 参）不符合 Win64："
                            + "；".join(errs))
                    nbad += 1
        return nbad

    def _qlmc_fn_body(text, name):
        at = text.find("fn " + name + "(")
        if at < 0:
            return ""
        b = text.find("{", at)
        depth = 0
        for k in range(b, len(text)):
            if text[k] == "{":
                depth += 1
            elif text[k] == "}":
                depth -= 1
                if depth == 0:
                    return text[b:k + 1]
        return ""

    _CB_IR = [
        # tag, 夹具, main 里 @ffi 槽 → 实参个数, 回调名, 回调形参个数
        ("s109", "s112_cb_thread", {38: 6, 39: 2, 40: 1}, "worker", 1),
        ("s110", "s113_cb_wait", {38: 4, 39: 6, 40: 1, 41: 1, 42: 2, 43: 1},
         "wait_cb", 2),
        ("s111", "s114_cb_timer", {38: 0, 39: 7, 40: 2}, "timer_cb", 2),
    ]
    for tag, stem, expect, cb_name, cb_np in _CB_IR:
        src = os.path.join(ROOT, "tests", "selfhost", stem + ".qma")
        ir = _irdump_ir(tag, src, "main")
        if ir is None:
            continue
        fr = _ir_frame(tag + "/main", ir)
        if fr >= 0:
            if fr >= 32:
                ok(f"{tag}/main: frame={fr}B（32 B shadow 在）")
            else:
                bad(f"{tag}/main: frame={fr}B < 32 —— Win64 shadow space 没了")
        nbad = _win64_layout(tag + "/main", ir, expect)
        if nbad == 0:
            ok(f"{tag}/main: 出向 @ffi 实参装载是 Win64"
               f"（{', '.join(f'imm={k}:{v}参' for k, v in sorted(expect.items()))}）")
        cbir = _irdump_ir(tag, src, cb_name)
        if cbir is None:
            continue
        cfr = _ir_frame(tag + "/" + cb_name, cbir)
        if cfr >= 0 and cfr < 32:
            bad(f"{tag}/{cb_name}: frame={cfr}B < 32 —— 回调帧没有 shadow 余量")
        params = [v for op, v in _ir_ops(cbir) if op == "PARAM"]
        want_p = list(range(cb_np))
        if params == want_p:
            ok(f"{tag}/{cb_name}: PARAM {params}（回调形参读取在位）")
        else:
            bad(f"{tag}/{cb_name}: PARAM {params} != {want_p}")

    # 门禁自检：**证明上面不是空转**。拿合成 IR 跑同一个判据，三种典型破坏
    # 必须都判红；否则"夹具绿"可能只是因为检查逻辑根本没看这些字段。
    def _fake_ir(rows):
        return "\n".join(f"  {i}  {r}" for i, r in enumerate(rows)) + "\n"

    _SELFTESTS = [
        ("寄存器实参乱序（3,2,1,0）",
         _fake_ir(["ARG  dst=0(  -  )  a=1  b=0  imm=3",
                   "ARG  dst=0(  -  )  a=2  b=0  imm=2",
                   "ARG  dst=0(  -  )  a=3  b=0  imm=1",
                   "ARG  dst=0(  -  )  a=4  b=0  imm=0",
                   "CALLIAT  dst=0(  -  )  a=0  b=0  imm=38(user@38)"]),
         {38: 4}),
        ("6 参只摆了一个栈实参",
         _fake_ir(["STKALLOC  dst=0(  -  )  a=0  b=0  imm=48",
                   "STKARG  dst=0(  -  )  a=1  b=0  imm=32",
                   "ARG  dst=0(  -  )  a=2  b=0  imm=0",
                   "ARG  dst=0(  -  )  a=3  b=0  imm=1",
                   "ARG  dst=0(  -  )  a=4  b=0  imm=2",
                   "ARG  dst=0(  -  )  a=5  b=0  imm=3",
                   "CALLIAT  dst=0(  -  )  a=0  b=0  imm=39(user@39)"]),
         {39: 6}),
        ("shadow 开成 40（不是 32+8*2 补齐的 48）",
         _fake_ir(["STKALLOC  dst=0(  -  )  a=0  b=0  imm=40",
                   "STKARG  dst=0(  -  )  a=1  b=0  imm=32",
                   "STKARG  dst=0(  -  )  a=2  b=0  imm=40",
                   "ARG  dst=0(  -  )  a=3  b=0  imm=0",
                   "ARG  dst=0(  -  )  a=4  b=0  imm=1",
                   "ARG  dst=0(  -  )  a=5  b=0  imm=2",
                   "ARG  dst=0(  -  )  a=6  b=0  imm=3",
                   "CALLIAT  dst=0(  -  )  a=0  b=0  imm=39(user@39)"]),
         {39: 6}),
    ]
    for _why, _fake, _exp in _SELFTESTS:
        if _win64_layout("self-check", _fake, _exp, report=False) > 0:
            ok(f"门禁自检：{_why} → 判红（检查器不是空转）")
        else:
            bad(f"门禁自检失败：{_why} 没被抓住 —— 这条门禁是空转")

    # 源码契约：IR 层只看得到 `ARG imm=N`，看不到 N→哪个寄存器；这一层直接
    # 钉映射函数。**故意不做模糊匹配**：改顺序/改名字都必须让门禁红，
    # 提醒作者同步更新这里与 07-gaps §7.68。
    try:
        with open(SRC_QLMC, encoding="utf-8") as f:
            _qsrc = f.read()
    except OSError as ex:
        _qsrc = ""
        bad(f"读不到 qlmc 源码（{SRC_QLMC}）：{ex}")
    if _qsrc:
        _MAP_WANT = ["RCX", "RDX", "R8", "R9"]
        for fname in ("_arg_reg_of", "_out_arg_reg"):
            body = _qlmc_fn_body(_qsrc, fname)
            got = re.findall(r"return\s+(R[A-Z0-9]+)\b", body)
            if got == _MAP_WANT:
                ok(f"qlmc {fname}: RCX→RDX→R8→R9（Win64 整数寄存器）")
            else:
                bad(f"qlmc {fname} 的寄存器映射变了：{got}（期望 {_MAP_WANT}）"
                    " —— C 回调 / 出向 @ffi 的 Win64 前提被破坏")
        body = _qlmc_fn_body(_qsrc, "_emit_call_args")
        need = ("OP_STKALLOC", "OP_STKARG", "OP_ARG", "argbase + ai")
        missing = [p for p in need if p not in body]
        if missing:
            bad(f"qlmc _emit_call_args 的 Win64 布局代码不见了：缺 {missing}")
        # v5.56（A64 块 4）：两条布局字面量搬进了 `_emit_call_stack` /
        # `_emit_call_stkoff`（A64 没有影子空间，需要按 arch 分叉）。契约
        # 因此改成在 helper 里钉住 —— 顺序/公式/名字任一变化仍然判红。
        elif "stk = 32 + 8 * nstk" not in _qlmc_fn_body(_qsrc, "_emit_call_stack"):
            bad("qlmc _emit_call_stack 的 Win64 影子空间公式不见了"
                "（期望 stk = 32 + 8 * nstk）")
        elif "32 + 8 * k" not in _qlmc_fn_body(_qsrc, "_emit_call_stkoff"):
            bad("qlmc _emit_call_stkoff 的 Win64 栈实参偏移不见了"
                "（期望 32 + 8 * k）")
        else:
            ok("qlmc _emit_call_args: shadow / 栈实参 / 寄存器实参布局代码在位")

    # v5.7：**回调 stdout 大整数门禁的自检**。两个坏值是 2026-12-13 windows
    # CI 的实测输出（s113/s114 把 BOOLEAN 高 56 位的堆指针原样打印）；正常
    # 值不能被误伤。门禁自己没在看时，这里必须红 —— 否则"门禁绿"是假绿。
    _gate_probe = [
        (b"1\n1\n1\n789\n11696336896\n", [11696336896]),
        (b"1\n1\n456\n11701381633\n", [11701381633]),
        (b"1\n1\n456\n1\n", []),
    ]
    if all(cb_stdout_big_ints(src) == want for src, want in _gate_probe):
        ok("回调 stdout 大整数门禁自检：两个 CI 真实坏值被抓、正常值不误伤")
    else:
        bad("回调 stdout 大整数门禁自检失败 —— 门禁逻辑没在看或有误伤")
    # ---- v5.3：ELF epoll reactor（内建 + 库 + 最小 echo）----
    #
    # 与 v4.322 / v4.323 的 UDP/TCP 同一纪律：**"编得过"不算数**。这里钉四件事：
    #   ① IR：CALLIAT=0，且 epoll / eventfd / timerfd 的 syscall 号一个不少
    #      （epoll_wait=232 / epoll_ctl=233 / timerfd_create=283 /
    #        timerfd_settime=286 / eventfd2=290 / epoll_create1=291 /
    #        read=0（eventfd_read 读走计数））；
    #   ② 库：`std/net/reactor_linux.qma` 在 `-lib --target elf` 下编得过；
    #   ③ 运行期：s110 夹具**真跑**（Linux 上直接 execve），stdout 逐字节比对
    #      —— 里面同时钉住两条错误路径（epoll_ctl 无效 fd → -9；epoll_wait
    #      超时 → 0 且真的等了 ~120ms）；
    #   ④ 平台边界：PE 目标与 stage-0 都必须**明确拒绝**（不是静默编过）。
    #
    # **s110 有意不在 CASES 里**：CASES 的判据是"stage-0 与 qlmc 各编一次 PE、
    # 逐字节差分"，而 epoll 内建只有 qlmc 的 ELF 后端有 —— 四格不成立。
    # 四格矩阵的实测结果写在夹具头部的表里（qlmc-ELF 跑；其余三格编译期拒绝）。
    print("== ELF epoll：内建 + reactor_linux 库 + 最小 echo ==")
    s110 = os.path.join(ROOT, "tests/selfhost/s110_epoll_echo.qma")
    _elf_ir_probe("s110", s110, {0, 232, 233, 283, 286, 290, 291},
                  fns=("main", "_echo", "_wake", "_timer"))

    def _is_elf(path):
        try:
            with open(path, "rb") as f:
                return f.read(4) == b"\x7fELF"
        except OSError:
            return False

    # ② 库：Linux 版 reactor 必须能作为 ELF 库编出来
    out_rx = os.path.join(BUILD, "elf_reactor_linux.bin")
    if os.path.exists(out_rx):
        os.remove(out_rx)
    r = sp_run.run(_exe_runner(QLMC) + [
        "build", os.path.join(ROOT, "std/net/reactor_linux.qma"),
        "-lib", "--target", "elf", "-o", out_rx],
        cwd=ROOT, capture_output=True, text=True)
    if r.returncode == 0 and _is_elf(out_rx):
        ok(f"std/net/reactor_linux.qma -lib --target elf：rc=0 且产物是 ELF"
           f"（{os.path.getsize(out_rx)} 字节）")
    else:
        bad(f"std/net/reactor_linux.qma -lib --target elf 应成功：rc={r.returncode} "
            f"artifact={os.path.exists(out_rx)} "
            f"{(r.stdout + r.stderr)[-200:]!r}")

    # ③ 运行期：s110 真跑（预期 stdout 是确定的 40 行）
    _S110_OUT = (
        "true\ntrue\n-9\n0\n0\ntrue\n"
        "true\ntrue\n1\n1\n0\ntrue\n"
        "0\n5\n1\n1\ntrue\nhello\n"
        "5\n5\nhello\n0\n0\n0\n"
        "0\ntrue\n0\n8\n1\n777\n"
        "1\n0\ntrue\n0\n0\n1\n"
        "555\ntrue\n1\ns110 ok\n"
    )
    out_s110 = os.path.join(BUILD, "s110_epoll_echo.elf")
    if os.path.exists(out_s110):
        os.remove(out_s110)
    r = sp_run.run(_exe_runner(QLMC) + [
        "build", s110, "--target", "elf", "-o", out_s110],
        cwd=ROOT, capture_output=True, text=True)
    if r.returncode != 0 or not _is_elf(out_s110):
        bad(f"s110 --target elf 构建失败：rc={r.returncode} "
            f"{(r.stdout + r.stderr)[-200:]!r}")
    elif os.name == "nt":
        ok("s110 --target elf：rc=0 且产物是 ELF（Windows host 跳过 execve —— 平台差异）")
    else:
        # v5.67（D3）：去掉 `try/except subprocess.TimeoutExpired` —— sp_run.run
        # 超时路径自己吃掉异常并返回 timed_out=True，那段 except 是死代码。
        os.chmod(out_s110, 0o755)
        rr = run_timed([out_s110], capture_output=True, timeout=60)
        got = rr.stdout.decode("utf-8", "replace")
        if rr.timed_out:
            bad(timed_out_msg("s110 实跑", rr))
        elif rr.returncode == 0 and got == _S110_OUT:
            ok("s110 实跑：epoll echo 全流程 stdout 逐字节一致（40 行）")
        else:
            bad(f"s110 实跑不符：rc={rr.returncode} "
                f"stdout={got[:160]!r}（期望 {_S110_OUT[:60]!r}…）")

    # ④ 平台边界：PE 目标必须**明确拒绝**（不是静默编过）
    out_pe = os.path.join(BUILD, "s110_epoll_pe.exe")
    if os.path.exists(out_pe):
        os.remove(out_pe)
    r = sp_run.run(_exe_runner(QLMC) + [
        "build", s110, "--target", "win", "-o", out_pe],
        cwd=ROOT, capture_output=True, text=True)
    msg = r.stdout + r.stderr
    if r.returncode != 0 and not os.path.exists(out_pe) and "只在 Linux" in msg:
        ok("s110 --target win：明确拒绝（epoll 内建只在 ELF）且无产物")
    else:
        bad(f"s110 --target win 应被拒绝：rc={r.returncode} "
            f"artifact={os.path.exists(out_pe)} {msg[-160:]!r}")
    # stage-0 没有 epoll 内建（本版只补 qlmc）：必须拒绝，且登记为平台缺口
    out_s0 = os.path.join(BUILD, "s110_epoll_s0.exe")
    if os.path.exists(out_s0):
        os.remove(out_s0)
    r = sp_run.run([PY, CLI, "build", s110, "--target", "native",
                        "-o", out_s0], cwd=ROOT, capture_output=True, text=True)
    if r.returncode != 0 and not os.path.exists(out_s0):
        ok("s110 --target native（stage-0）：拒绝（stage-0 无 epoll 内建 —— 平台缺口已登记）")
    else:
        bad(f"stage-0 应拒绝 epoll 内建：rc={r.returncode} "
            f"{(r.stdout + r.stderr)[-160:]!r}")

    # ⑤ reactor 本体端到端（Linux）：线程里跑 net_serve，主线程当客户端。
    # 这是 `std/net/reactor_linux.qma` 的**运行期**证据 —— 只有 -lib 编译不够。
    if os.name == "nt":
        ok("reactor_linux 端到端：Windows host 跳过（ELF 产物不能 execve）")
    else:
        rx_src = _write_snip("v53_reactor_echo", (
            "import std.net.reactor_linux\n"
            "\n"
            "fn cb_conn(fd: int) {\n"
            "}\n"
            "\n"
            "fn cb_data(fd: int, data: str) -> int {\n"
            "    let _n = tcp_send(fd, data)\n"
            "    return 1\n"
            "}\n"
            "\n"
            "fn cb_close(fd: int) {\n"
            "}\n"
            "\n"
            "fn srv(arg: int) {\n"
            "    let _r = net_serve(46351, 128, cb_conn, cb_data, cb_close)\n"
            "}\n"
            "\n"
            "fn main() {\n"
            "    thread_start(srv, 0)\n"
            "    sleep_ms(300)\n"
            "    let c = tcp_connect(\"127.0.0.1\", 46351)\n"
            "    print(tcp_send(c, \"ping\"))\n"
            "    print(tcp_recv_to(c, 64, 2000))\n"
            "    print(tcp_send(c, \"pong2\"))\n"
            "    print(tcp_recv_to(c, 64, 2000))\n"
            "    print(tcp_close(c))\n"
            "    print(\"reactor ok\")\n"
            "    exit(0)\n"
            "}\n"))
        out_rx2 = os.path.join(BUILD, "v53_reactor_echo.elf")
        r = sp_run.run(_exe_runner(QLMC) + [
            "build", rx_src, "--target", "elf", "-o", out_rx2],
            cwd=ROOT, capture_output=True, text=True)
        want_rx = "4\nping\n5\npong2\n0\nreactor ok\n"
        if r.returncode != 0 or not _is_elf(out_rx2):
            bad(f"reactor_linux 端到端构建失败：rc={r.returncode} "
                f"{(r.stdout + r.stderr)[-200:]!r}")
        else:
            # v5.67（D3）：死 except 已删，超时走 timed_out（见 run_timed 注释）
            os.chmod(out_rx2, 0o755)
            rr = run_timed([out_rx2], capture_output=True, timeout=60)
            got = rr.stdout.decode("utf-8", "replace")
            if rr.timed_out:
                bad(timed_out_msg("reactor_linux 端到端", rr))
            elif rr.returncode == 0 and got == want_rx:
                ok("reactor_linux 端到端：线程 net_serve + 客户端 echo 往返一致")
            else:
                bad(f"reactor_linux 端到端不符：rc={rr.returncode} "
                    f"stdout={got[:160]!r}（期望 {want_rx!r}）")

    # ---- v5.58（task-27）：f64 局部跨循环 → XMM 活跃区间跨回边 ----
    #
    # 缺陷（std-f64-elf 报告 §5 登记）：`let big = <f64 表达式>` 的 FBIN
    # 临时值被 `_rebuild_temp_ends` 记成"活到循环里最后一次读"，而回边会
    # 再回到那个读点 —— 分配器把它的 **XMM 临时寄存器**复用于循环体的除法
    # 临时值（IR 里 `FBIN dst=6(r63)` 与 `FBIN dst=10(r63)` 同址 XMM0），
    # 阈值每轮被改写 → 循环不终止（PE/ELF 同病，stage-0 正常）。
    #
    # 判据三层：
    #   ① 局部版本 stdout/rc 与 stage-0 native **逐字节相同**（修前是 -1，
    #      stage-0 是 934）；
    #   ② 同值内联版本与局部版本、stage-0 相同（分配不同、结果必须一致）；
    #   ③ 嵌套循环（`big` 只在**内层**条件里读）同上 —— 回边延长必须按
    #      内层→外层不动点传播，否则内层延了、外层循环体的临时值仍会复用；
    #   ④ IR 层：`big` 的乘法 FBIN 与循环体除法的 FBIN **不同址** —— 直接
    #      钉住"跨循环的 f64 临时值不与循环体临时值同址"，任何把区间缩回
    #      循环内的改动都会在这里翻红。
    print("== f64 局部跨循环：XMM 活跃区间（v5.58 / task-27） ==")
    xmm_local = os.path.join(BUILD, "xmm_loop_local.qma")
    xmm_inline = os.path.join(BUILD, "xmm_loop_inline.qma")
    xmm_nested = os.path.join(BUILD, "xmm_loop_nested.qma")
    with open(xmm_local, "w", encoding="utf-8") as f:
        f.write(
            "fn count_div(x: f64) -> int {\n"
            "    let mut v = x\n"
            "    let mut e = 0\n"
            "    let big = 4294967296.0 * 2147483648.0\n"
            "    while v >= big {\n"
            "        v = v / 2.0\n"
            "        e = e + 1\n"
            "        if e > 1100 { return -1 }\n"
            "    }\n"
            "    return e\n"
            "}\n"
            "\n"
            "fn main() { print(count_div(1.0e300)) }\n")
    with open(xmm_inline, "w", encoding="utf-8") as f:
        f.write(
            "fn count_div(x: f64) -> int {\n"
            "    let mut v = x\n"
            "    let mut e = 0\n"
            "    while v >= 4294967296.0 * 2147483648.0 {\n"
            "        v = v / 2.0\n"
            "        e = e + 1\n"
            "        if e > 1100 { return -1 }\n"
            "    }\n"
            "    return e\n"
            "}\n"
            "\n"
            "fn main() { print(count_div(1.0e300)) }\n")
    with open(xmm_nested, "w", encoding="utf-8") as f:
        f.write(
            "fn count(x: f64) -> int {\n"
            "    let big = 4294967296.0 * 2147483648.0\n"
            "    let mut v = x\n"
            "    let mut n = 0\n"
            "    while v >= big {\n"
            "        let mut k = 0\n"
            "        while k < 3 {\n"
            "            v = v / 2.0\n"
            "            k = k + 1\n"
            "        }\n"
            "        n = n + 1\n"
            "        if n > 1100 { return -1 }\n"
            "    }\n"
            "    return n\n"
            "}\n"
            "\n"
            "fn main() { print(count(1.0e300)) }\n")
    want_xmm = b"934\n"
    want_nest = b"312\n"
    # stage-0 native（golden，当场编 —— 不写死期望值来源）
    for tag, src, want in (("局部", xmm_local, want_xmm),
                           ("嵌套", xmm_nested, want_nest)):
        sx0 = os.path.join(BUILD, f"xmm_loop_stage0_{tag}.bin")
        g0 = None
        try:
            build_with([PY, CLI, "build", src, "--target", "native",
                        "-o", sx0], sx0)
            os.chmod(sx0, 0o755)
            g0 = sp_run.run([sx0], capture_output=True, timeout=60)
        except (RuntimeError, subprocess.TimeoutExpired) as ex:
            bad(f"f64 跨循环（{tag}）：stage-0 native 构建/运行失败：{ex}")
        if g0 is not None and getattr(g0, "timed_out", False):
            bad(f"f64 跨循环（{tag}）：stage-0 native 运行超时（60 s）")
            g0 = None
        if g0 is not None:
            if g0.returncode == 0 and g0.stdout == want:
                ok(f"f64 跨循环（{tag}）：stage-0 native = {want!r}"
                   f"（golden，当场编）")
            else:
                bad(f"f64 跨循环（{tag}）：stage-0 native 应为 {want!r}，实得 "
                    f"rc={g0.returncode} stdout={g0.stdout[:80]!r}")
    # qlmc 两目标（ELF / PE）× 三个版本（局部 / 内联 / 嵌套）
    for tag, src, stem, want in (("局部", xmm_local, "local", want_xmm),
                                 ("内联", xmm_inline, "inline", want_xmm),
                                 ("嵌套", xmm_nested, "nested", want_nest)):
        for tgt, ext in (("elf", "elf"), ("win", "exe")):
            outx = os.path.join(BUILD, f"xmm_loop_{tgt}_{stem}.{ext}")
            r = sp_run.run(_exe_runner(QLMC) + ["build", src,
                                                    "--target", tgt,
                                                    "-o", outx],
                               cwd=ROOT, capture_output=True, text=True)
            if r.returncode != 0 or not os.path.exists(outx):
                bad(f"f64 跨循环（{tag}/{tgt}）构建失败：rc={r.returncode} "
                    f"{(r.stdout + r.stderr)[-200:]!r}")
                continue
            # v5.67（D3）：死 except 已删（sp_run 从不抛 TimeoutExpired）
            os.chmod(outx, 0o755)
            # ELF 产物直接 execve；**不能走 `_exe_runner`**（那是给 PE 的：
            # wine 跑 ELF 会把退出码吞成 1，stdout 却是对的）。
            rr = run_timed([outx] if tgt == "elf" else _exe_runner(outx),
                           capture_output=True,
                           env=_RUN_ENV, timeout=60)
            if rr.timed_out:
                bad(timed_out_msg(f"f64 跨循环（{tag}/{tgt}）", rr))
                continue
            if rr.returncode == 0 and rr.stdout == want:
                ok(f"f64 跨循环（{tag}/{tgt}）：stdout = {want!r}，"
                   f"与 stage-0 逐字节相同")
            else:
                bad(f"f64 跨循环（{tag}/{tgt}）：期望 {want!r}，实得 "
                    f"rc={rr.returncode} stdout={rr.stdout[:80]!r}")
    # IR 层：乘法 FBIN（imm=2）与循环体除法 FBIN（imm=3）必须不同址
    r = sp_run.run(_exe_runner(QLMC) + ["irdump", xmm_local, "count_div",
                                            "--target", "elf"],
                       cwd=ROOT, capture_output=True, text=True)
    mul_loc = div_loc = None
    for ln in (r.stdout or "").splitlines():
        m = re.search(r"FBIN\s+dst=\d+\(r(\d+)\).*imm=(\d+)", ln)
        if not m:
            continue
        if m.group(2) == "2":
            mul_loc = m.group(1)
        elif m.group(2) == "3":
            div_loc = m.group(1)
    if mul_loc is not None and div_loc is not None and mul_loc != div_loc:
        ok(f"IR：big 的 FBIN 与循环体除法的 FBIN 不同址"
           f"（r{mul_loc} vs r{div_loc}）")
    else:
        bad(f"IR：big 的 FBIN 与循环体除法的 FBIN 同址（mul=r{mul_loc} "
            f"div=r{div_loc}）—— 跨循环 f64 临时值的 XMM 被循环体复用")

    # == XMM6-15 保存槽：跨调用 f64 临时值（v5.59 / task-34 A）==
    #
    # docs/reports/XMM-ALLOC-REPORT.md §6 的最小复现：`inner` 里 `let d = 2.0*3.0` 的
    # 临时值跨 `h()` 调用落 XMM8，但保存槽是在临时值放置**之前**分配的 →
    # 没有保存槽 → 被调函数不保存 XMM6-15，踩掉调用方的 f64 变量。
    #
    # 判据不是"能跑"，而是**精确 43**（stage-0 golden 当场编）+ qlmc 两
    # 目标同值。修前 qlmc PE/ELF 都是 46（调用方 XMM8 的 3.0 变成 inner
    # 的 6.0），所以这条对回归是硬判据；光比"两侧一致"会漏掉 stage-0
    # 也错的情形，故先钉 stage-0 的值再比 qlmc。
    print("== XMM6-15 保存槽：跨调用 f64 临时值（v5.59 / task-34 A） ==")
    pit_xmm = os.path.join(ROOT, "tests", "pit_xmm_save.qma")
    want_pit = b"43\n"
    pit_out0 = os.path.join(BUILD, "pit_xmm_save_stage0.bin")
    try:
        build_with([PY, CLI, "build", pit_xmm, "--target", "native",
                    "-o", pit_out0], pit_out0)
        os.chmod(pit_out0, 0o755)
        g0 = sp_run.run([pit_out0], capture_output=True, timeout=60)
        if getattr(g0, "timed_out", False):
            bad("XMM 保存槽：stage-0 native 运行超时（60 s）")
        elif g0.returncode == 0 and g0.stdout == want_pit:
            ok(f"XMM 保存槽：stage-0 native = {want_pit!r}（golden，当场编）")
        else:
            bad(f"XMM 保存槽：stage-0 native 应为 {want_pit!r}，实得 "
                f"rc={g0.returncode} stdout={g0.stdout[:80]!r}")
    except (RuntimeError, subprocess.TimeoutExpired) as ex:
        bad(f"XMM 保存槽：stage-0 native 构建/运行失败：{ex}")
    for tgt, ext in (("elf", "elf"), ("win", "exe")):
        outx = os.path.join(BUILD, f"pit_xmm_save_{tgt}.{ext}")
        r = sp_run.run(_exe_runner(QLMC) + ["build", pit_xmm,
                                                "--target", tgt, "-o", outx],
                           cwd=ROOT, capture_output=True, text=True)
        if r.returncode != 0 or not os.path.exists(outx):
            bad(f"XMM 保存槽（{tgt}）构建失败：rc={r.returncode} "
                f"{(r.stdout + r.stderr)[-200:]!r}")
            continue
        os.chmod(outx, 0o755)
        rr = run_timed([outx] if tgt == "elf" else _exe_runner(outx),
                       capture_output=True, env=_RUN_ENV, timeout=60)
        if rr.timed_out:
            bad(timed_out_msg(f"XMM 保存槽（{tgt}）", rr))
        elif rr.returncode == 0 and rr.stdout == want_pit:
            ok(f"XMM 保存槽（{tgt}）：stdout = {want_pit!r}，与 stage-0 相同")
        else:
            bad(f"XMM 保存槽（{tgt}）：期望 {want_pit!r}，实得 "
                f"rc={rr.returncode} stdout={rr.stdout[:80]!r}"
                f"（46 = 调用方 XMM8 被踩）")

    # ---- v5.61（task-101）：LICM 外提值跨 print 的**硬编码 stdout 判据** ----
    #
    # 该夹具已进 CASES（PE 差分）与 elf_diff（ELF 差分），但差分只能证明
    # "stage-0 与 qlmc 一致"（两个编译器一起错仍判绿）。这里再按**硬编码
    # 期望 stdout** 逐字节钉一次（PE + ELF 双格），print 的每个字面量都在
    # 判据里，不再拿 stage-0 当 oracle。修前 ELF 打 `22 1 1 24`、PE 打
    # `22 33 33 88` 并在此立即翻红。
    print("== LICM 外提值跨 print（硬编码 stdout，PE+ELF 双格） ==")
    LICM_PRINT_WANT = (
        b"A\n" b"22\n22\n22\n"
        b"B\n" b"21\n21\n21\n21\n"
        b"C\n" b"v\n22\ntrue\nv\n22\ntrue\nv\n22\ntrue\n"
        b"D\n" b"22\n22\n22\n22\n"
        b"E\n" b"22\n22\n22\n22\n"
        b"F\n"
        b"G\n" b"22\n22\n22\n22\n"
        b"H\n" b"eq\n0\neq\n1\neq\n2\neq\n3\n"
        b"I\n" b"22\n22\n22\n"
        b"licm-print-clobber ok\n"
    )
    lpc_src = os.path.join(ROOT, "tests", "licm_print_clobber.qma")
    for lpc_tgt, lpc_ext in (("win", "exe"), ("elf", "elf")):
        lpc_out = os.path.join(BUILD, f"licm_print_clobber_{lpc_tgt}.{lpc_ext}")
        r = sp_run.run(_exe_runner(QLMC) + ["build", lpc_src,
                                                "--target", lpc_tgt,
                                                "-o", lpc_out],
                           cwd=ROOT, capture_output=True, text=True)
        if r.returncode != 0 or not os.path.exists(lpc_out):
            bad(f"licm_print_clobber（{lpc_tgt}）构建失败：rc={r.returncode} "
                f"{(r.stdout + r.stderr)[-200:]!r}")
            continue
        os.chmod(lpc_out, 0o755)
        # v5.67（DEFECTS-ROUND3 D3）：超时=硬 FAIL，诊断里带预算秒数。
        # 旧版这里的 `except subprocess.TimeoutExpired` 是**死代码** ——
        # `sp_run.run` 超时路径自己吃掉异常、返回 rc=124 + timed_out=True。
        rr = run_timed([lpc_out] if lpc_tgt == "elf"
                       else _exe_runner(lpc_out),
                       capture_output=True, env=_RUN_ENV, timeout=60)
        if rr.timed_out:
            bad(timed_out_msg(f"licm_print_clobber（{lpc_tgt}）", rr))
            continue
        if rr.returncode == 0 and rr.stdout == LICM_PRINT_WANT:
            ok(f"licm_print_clobber（{lpc_tgt}）：stdout 与硬编码期望逐字节相同"
               f"（{len(LICM_PRINT_WANT)} 字节），rc=0")
        else:
            bad(f"licm_print_clobber（{lpc_tgt}）：期望 rc=0 且 stdout="
                f"{LICM_PRINT_WANT[:80]!r}…（{len(LICM_PRINT_WANT)} 字节），实得 "
                f"rc={rr.returncode} stdout={rr.stdout[:120]!r} "
                f"stderr={rr.stderr[-120:]!r}")

    # ---- v5.64.1（task-10 定位）：切片元素 f64 比较必须走 ucomisd ----
    #
    # 为什么**不进 CASES 差分**：stage-0（oracle）的 slice-of-f64 元素装载
    # 自身是坏的（`to_int(arr[0..2][1] * 4.0)` 打出 INT64_MIN，负数比较也按
    # 位模式错），拿它当 oracle 只会把两边一起钉死。所以这里按**硬编码
    # stdout** 逐字节钉 qlmc 自己（PE + ELF 双格），期望值是 IEEE 语义：
    # 非法/负数/零/相等/四则边界都写死在下面。
    #
    # 修前（92c3798a）这一处的反汇编是 `cmp r15,r13`——对两个全负数按
    # 位模式比较（-2.5 的位 > -1.0 的位）→ `-2.5 < -1.0` 打成 0；修后是
    # `ucomisd`，逐条 IEEE 正确。夹具头注释有根因与判据说明。
    print("== 切片元素 f64 比较（硬编码 stdout，PE+ELF 双格） ==")
    SF64_WANT = (b"1\n0\n1\n"           # -2.5<3.25 / > / -2.5<-1   （负数边界）
                 b"1\n0\n1\n"           # 跨零：-2.5<0 / 0<-2.5 / -1<0
                 b"1\n0\n1\n"           # 两个负数：位模式与数值序相反
                 b"1\n0\n0\n1\n"       # == / != / == / !=
                 b"1\n1\n0\n0\n"       # <= / >= / < / >
                 b"1\n"                   # 切片 / 数组 / vec 三通道一致
                 b"1\n"
                 b"1\n"
                 b"9\n"                   # 7.0 - (-2.5) = 9.5 → 9
                 b"-3\n")                 # -2.5 + (-1.0) = -3.5 → -3
    sf64_src = os.path.join(ROOT, "tests", "slice_f64_cmp.qma")
    for sf_tgt, sf_ext in (("win", "exe"), ("elf", "elf")):
        sf_out = os.path.join(BUILD, f"slice_f64_cmp_{sf_tgt}.{sf_ext}")
        r = sp_run.run(_exe_runner(QLMC) + ["build", sf64_src,
                                                "--target", sf_tgt,
                                                "-o", sf_out],
                           cwd=ROOT, capture_output=True, text=True)
        if r.returncode != 0 or not os.path.exists(sf_out):
            bad(f"slice_f64_cmp（{sf_tgt}）构建失败：rc={r.returncode} "
                f"{(r.stdout + r.stderr)[-200:]!r}")
            continue
        os.chmod(sf_out, 0o755)
        # v5.67（DEFECTS-ROUND3 D3）：超时=硬 FAIL，诊断里带预算秒数。
        # 旧版这里的 `except subprocess.TimeoutExpired` 是**死代码** ——
        # `sp_run.run` 超时路径自己吃掉异常、返回 rc=124 + timed_out=True。
        rr = run_timed([sf_out] if sf_tgt == "elf"
                       else _exe_runner(sf_out),
                       capture_output=True, env=_RUN_ENV, timeout=60)
        if rr.timed_out:
            bad(timed_out_msg(f"slice_f64_cmp（{sf_tgt}）", rr))
            continue
        if rr.returncode == 0 and rr.stdout == SF64_WANT:
            ok(f"slice_f64_cmp（{sf_tgt}）：stdout 与硬编码期望逐字节相同"
               f"（{len(SF64_WANT)} 字节），rc=0")
        else:
            bad(f"slice_f64_cmp（{sf_tgt}）：期望 rc=0 且 stdout="
                f"{SF64_WANT[:60]!r}…（{len(SF64_WANT)} 字节），实得 "
                f"rc={rr.returncode} stdout={rr.stdout[:120]!r}")

    # ---- v5.61（task-109）：eprint(x) 的类型渲染（非 str 曾三端全崩）----
    # 修前 `_bi_lower_eprint` 把实参原样塞进 `RT_EPRINT`（= `__eprint_str`，
    # 唯一实参语义是"str 指针"）：`eprint(1)` ELF SIGSEGV / PE page fault /
    # arm64 SIGSEGV，`eprint(true)` / `eprint(1.5)` 同病；`eprint(str)` 恰好是
    # 唯一正确形状，而既有夹具只用 str，所以一直没露。stage-0 的 eprint 与
    # print 同渲染（`qlm_native.py:3424`「与 print 同样的格式化，但写 stderr」），
    # 修法 = 复用 `_bi_interp_str`（str 恒等 / int→I64FMT / f64→F64FMT /
    # bool→true|false），str 路径的 IR 与修前逐字节相同。
    # 这里按**硬编码** stdout + stderr 逐字节钉（PE + ELF 双格），不把 stage-0
    # 当唯一 oracle；同一夹具在 CASES 里还有一格差分（含 stderr 判据）。
    print("== eprint(x) 类型渲染（硬编码 stdout+stderr，PE+ELF 双格） ==")
    EP_OUT = b"21\n22\n23\n0\n1\n2\n3\neprint-types ok\n"
    EP_ERR = (b"1\n-2\n7\n43\ntrue\nfalse\ntrue\nfalse\n1.5\n2\n1\n"
              b"plain\nn=7\n21\n22\n23\n0\n1\n2\n3\nbig\n")
    ep_src = os.path.join(ROOT, "tests", "eprint_types.qma")
    for ep_tgt, ep_ext in (("win", "exe"), ("elf", "elf")):
        ep_out = os.path.join(BUILD, f"eprint_types_{ep_tgt}.{ep_ext}")
        r = sp_run.run(_exe_runner(QLMC) + ["build", ep_src,
                                                "--target", ep_tgt,
                                                "-o", ep_out],
                           cwd=ROOT, capture_output=True, text=True)
        if r.returncode != 0 or not os.path.exists(ep_out):
            bad(f"eprint_types（{ep_tgt}）构建失败：rc={r.returncode} "
                f"{(r.stdout + r.stderr)[-200:]!r}")
            continue
        os.chmod(ep_out, 0o755)
        # v5.67（DEFECTS-ROUND3 D3）：超时=硬 FAIL，诊断里带预算秒数。
        # 旧版这里的 `except subprocess.TimeoutExpired` 是**死代码** ——
        # `sp_run.run` 超时路径自己吃掉异常、返回 rc=124 + timed_out=True。
        rr = run_timed([ep_out] if ep_tgt == "elf"
                       else _exe_runner(ep_out),
                       capture_output=True, env=_RUN_ENV, timeout=60)
        if rr.timed_out:
            bad(timed_out_msg(f"eprint_types（{ep_tgt}）", rr))
            continue
        # wine 自身的诊断行不算程序输出（与差分判据同一份 strip 规则）
        ep_stderr = strip_noise_lines(rr.stderr)
        if (rr.returncode == 0 and rr.stdout == EP_OUT
                and ep_stderr == EP_ERR.decode()):
            ok(f"eprint_types（{ep_tgt}）：stdout {len(EP_OUT)} B + stderr "
               f"{len(EP_ERR)} B 与硬编码期望逐字节相同，rc=0")
        else:
            bad(f"eprint_types（{ep_tgt}）：期望 rc=0，stdout={EP_OUT[:60]!r}…"
                f"（{len(EP_OUT)} B）、stderr={EP_ERR[:60]!r}…（{len(EP_ERR)} B）；"
                f"实得 rc={rr.returncode} stdout={rr.stdout[:120]!r} "
                f"stderr={ep_stderr[:200]!r}")

    # ---- v5.67（DEFECTS-ROUND3 D1）：`INT64_MIN / -1` 的**三端**语义一致 ----
    #
    # 为什么不能只靠 CASES 差分：CASES 比的是 stage-0 与 qlmc 的 **x86** 产物，
    # 而这条缺陷最糟的一面是 **A64 与 x86 给出两种答案**（x86 硬崩、A64 静默
    # 回绕成 INT64_MIN）。差分门禁对"两端都错"是瞎的，所以这里按**硬编码
    # stdout + rc + stderr** 逐个目标钉死，三端必须完全一致。
    #
    # 判据（三条缺一不可）：
    #   ① stdout 恰好是下面 DV_WANT（溢出那一行之前全部打完，之后为空）；
    #   ② rc == 1（fail-fast 的约定退出码，不是 136/5/0）；
    #   ③ stderr 是**那一条**诊断（不是一个空的 stderr，也不是 SIGFPE 崩溃）。
    #
    # 三端只在"怎么跑"上不同：ELF 直接 execve、PE 走 wine、A64 走 qemu。
    # ---- v5.67 / MEMVEC4 §4.3（G2 关键字景）：自动向量化族 × 提前退出 ----
    #
    # `_avxw_match` 今天的形状判据要求循环体内**恰好两条赋值**，所以只要体内
    # 多一个 `if { break }` / `continue` / `return` 就 `no match`（我加临时
    # 打印验证过）。于是「运行期上界 + 累加器 + 体内提前退出」这族形状**今天
    # 走不到向量化**，G2 描述的"向量段之后标量尾从 k0 重放"也就不会发生。
    #
    # 这条判据是**护栏**：谁把该族形状放宽到含提前退出（例如修 G1 的
    # loop-exit 守卫、解除 dcnt 闸），让 `_avxw_pre` 的推进 k 与标量尾的起点
    # 出现错位，`acc` 就会被重复累加（b52 实测 1499999500000 → 2999999000000
    # 的那一类）。9 个形状的期望 stdout 硬编码在测试里，不依赖对拍。
    print("== auto_vec_break：向量化族 × 提前退出/累加器初值（9 形状） ==")
    avb_src = os.path.join(ROOT, "tests", "auto_vec_break.qma.txt")
    avb_src_tmp = os.path.join(BUILD, "auto_vec_break.qma")
    with open(avb_src, encoding="utf-8") as _f:
        _avb_text = _f.read()
    with open(avb_src_tmp, "w", encoding="utf-8") as _f:
        _f.write(_avb_text)
    avb_out = os.path.join(BUILD, "auto_vec_break.elf")
    r = run_timed(_exe_runner(QLMC) + ["build", avb_src_tmp, "--target", "elf",
                                       "-o", avb_out],
                  cwd=ROOT, capture_output=True, text=True, env=_RUN_ENV)
    if r.timed_out:
        bad(timed_out_msg("auto_vec_break 构建", r))
    elif r.returncode != 0 or not os.path.exists(avb_out):
        bad(f"auto_vec_break 构建失败：rc={r.returncode} "
            f"{(r.stdout + r.stderr)[-300:]!r}")
    else:
        os.chmod(avb_out, 0o755)
        rr = run_timed([avb_out], capture_output=True, env=_RUN_ENV, timeout=120)
        if rr.timed_out:
            bad(timed_out_msg("auto_vec_break 运行", rr))
        else:
            got = (rr.stdout or b"").decode("utf-8", "replace")
            fails = [ln for ln in got.splitlines() if ln.startswith("FAIL")]
            if rr.returncode == 0 and "AUTOVEC_BREAK_OK" in got and not fails:
                ok(f"auto_vec_break：9 形状全部正确（rc=0，含 "
                   f"{got.count('ok')} 条 ok、0 条 FAIL）")
            else:
                bad(f"auto_vec_break：rc={rr.returncode}、FAIL 行={fails[:4]!r}、"
                    f"结尾={'AUTOVEC_BREAK_OK' in got}")
    print("== INT64_MIN/-1 溢出守卫：三端同诊断同 rc（v5.67 / D1） ==")
    DV_WANT = (b"-4611686018427387904\n"      # INT64_MIN / 2
               b"-9223372036854775808\n"      # INT64_MIN / 1
               b"0\n"                          # INT64_MIN % 1
               b"9223372036854775807\n"       # (INT64_MIN+1) / -1
               b"0\n"                          # (INT64_MIN+1) % -1
               b"divmod-bounds-ok\n"          # 正常路径一条都没被守卫误伤
               b"before-overflow\n")           # 之后是唯一的 exit(1) 点
    # `strip_noise_lines()` 返回 **str**（`tests/qlm_diag_norm.py` 的契约），
    # 所以这里的期望值也必须是 str —— 写成 bytes 会让 stderr 判据**永远**不成立
    # （`'…' == b'…'` 恒 False），三端全红而 stdout 判据明明是对的。
    DV_ERR = "quelmara: integer division by zero (fail-fast)"
    # **源码在运行期生成到 `build/`**（`robust_gen_*` 同一约定），不落
    # `tests/*.qma`：`check_cases.py` 只扫 `tests/*.qma` 与 `tests/selfhost/*.qma`，
    # 放进 tests/ 会把它记成"被引用但未差分"的**新缺口**，逼着把冻结的
    # `--max-gap 108` 棘轮基线抬到 109 —— 那等于把"新增缺口"合法化，方向反了。
    # 本夹具是 **qlmc-only** 判据（stage-0 无溢出守卫），本来就不该进 CASES
    # 差分表，所以放在 build/ 下与 `_robust_reject` 的生成式用例同口径。
    dv_src = os.path.join(BUILD, "robust_gen_divmod_overflow.qma")
    with open(dv_src, "w", encoding="utf-8") as f:
        f.write(
            "fn main() {\n"
            "    // ---- 正常路径：不能被溢出守卫误伤 ----\n"
            "    let lo = -9223372036854775807 - 1          // INT64_MIN\n"
            "    let mut two = 2\n"
            "    print(lo / two)                             // -4611686018427387904\n"
            "    let mut one = 1\n"
            "    print(lo / one)                             // -9223372036854775808\n"
            "    print(lo % one)                             // 0\n"
            "    let hi = -9223372036854775807               // INT64_MIN + 1\n"
            "    let mut neg = 0\n"
            "    neg = 0 - 1                                 // -1（运行期算出来，不是字面量）\n"
            "    print(hi / neg)                             // 9223372036854775807\n"
            "    print(hi % neg)                             // 0\n"
            "    print(\"divmod-bounds-ok\")\n"
            "    // ---- 溢出：INT64_MIN / -1 必须 fail-fast ----\n"
            "    print(\"before-overflow\")\n"
            "    print(lo / neg)                             // ← 唯一 exit(1) 点\n"
            "    print(\"UNREACHABLE\")\n"
            "}\n")
    # 三个目标：PE 走 wine、ELF 走 execve、arm64 走 qemu-aarch64。
    # 缺 qemu 就 SKIP（**不计 PASS**，与 a64_exec_sweep 同口径）。
    dv_pairs = [("pe", "exe", None), ("elf", "elf", None)]
    _qemu = shutil.which("qemu-aarch64")
    if _qemu:
        dv_pairs.append(("arm64", "bin", _qemu))
    else:
        print("  [SKIP] INT64_MIN/-1 溢出守卫（arm64）：缺 qemu-aarch64，跳过"
              "（**不计 PASS**，与 a64_exec_sweep 同口径）")
    for dv_tgt, dv_ext, dv_emu in dv_pairs:
        dv_out = os.path.join(BUILD, f"robust_divmod_overflow_{dv_tgt}.{dv_ext}")
        r = sp_run.run(_exe_runner(QLMC) + ["build", dv_src,
                                            "--target", dv_tgt,
                                            "-o", dv_out],
                       cwd=ROOT, capture_output=True, text=True)
        if r.returncode != 0 or not os.path.exists(dv_out):
            bad(f"INT64_MIN/-1（{dv_tgt}）构建失败：rc={r.returncode} "
                f"{(r.stdout + r.stderr)[-200:]!r}")
            continue
        os.chmod(dv_out, 0o755)
        if dv_emu is not None:
            dv_cmd = [dv_emu, dv_out]
        elif dv_tgt == "elf":
            dv_cmd = [dv_out]
        else:
            dv_cmd = _exe_runner(dv_out)
        rr = run_timed(dv_cmd, capture_output=True, env=_RUN_ENV, timeout=60)
        if rr.timed_out:
            bad(timed_out_msg(f"INT64_MIN/-1（{dv_tgt}）", rr))
            continue
        dv_err = strip_noise_lines(rr.stderr).strip()
        if rr.returncode == 1 and rr.stdout == DV_WANT and dv_err == DV_ERR:
            ok(f"INT64_MIN/-1（{dv_tgt}）：stdout {len(DV_WANT)} B + rc=1 + "
               f"同一条 stderr 诊断（不是 SIGFPE、不是静默回绕）")
        else:
            bad(f"INT64_MIN/-1（{dv_tgt}）：期望 rc=1 / stdout={DV_WANT[-40:]!r}…"
                f"（{len(DV_WANT)} B）/ stderr={DV_ERR!r}；实得 rc={rr.returncode} "
                f"stdout={rr.stdout[:120]!r} stderr={dv_err[:200]!r}")

    # ---- v5.67（DEFECTS-ROUND3 D4 / 07-gaps §7.68.3）：`@ffi ... -> bool`
    # 的返回值必须按 **32 位零扩展**------------------------------------------------
    #
    # Win64 的 C 侧 `BOOL` 是 32 位，被调方**只保证写 EAX**；RAX 高 32 位未定义。
    # Quelmara 的 `bool` 存整个 64 位字，`print` / `if` 都按 64 位非零判 ——
    # 高位脏就把 `false` 读成 `true`。修前 qlmc 一条指令都不做（stage-0 在
    # `qlm_pe.py` 的 @ffi 返回路径做了 32 位零扩展，两个编译器的契约因此分叉）。
    #
    # **为什么判据是 IR 而不是运行期**：wine 上高 32 位碰巧是 0，运行期永远
    # 观察不到这个缺陷（与 §7.68.3 当初"静态证据"的结论一致）。所以这里钉
    # IR：`CALLIAT` 之后、第一次使用结果之前，必须出现 `AND` 且其掩码常量是
    # `0xFFFFFFFF`。运行期证据在报告里用 mingw 编的"脏高 32 位" DLL 给出
    # （`dirty_false()` 返回 EAX=0 / RAX=0xDEADBEEF00000000）。
    print("== @ffi -> bool：返回值必须 32 位零扩展（§7.68.3） ==")
    fb_src = os.path.join(BUILD, "robust_gen_ffi_bool.qma")
    with open(fb_src, "w", encoding="utf-8") as f:
        f.write(
            "@ffi(\"dirty.dll\", \"dirty_false\")\n"
            "fn dirty_false() -> bool\n"
            "\n"
            "fn main() {\n"
            "    let b = dirty_false()\n"
            "    print(b)\n"
            "}\n")
    fb_ir_r = run_timed(_exe_runner(QLMC) + ["irdump", fb_src, "main",
                                            "--target", "win"],
                        cwd=ROOT, capture_output=True, text=True, env=_RUN_ENV)
    fb_ir = (fb_ir_r.stdout or "") + (fb_ir_r.stderr or "")
    if fb_ir_r.timed_out:
        bad(timed_out_msg("@ffi bool 零扩展", fb_ir_r))
    else:
        # 逐行解析：找到 CALLIAT，然后往后找 AND 与它的掩码 CONST
        fb_lines = fb_ir.splitlines()
        fb_iat_at = None
        for _i, _ln in enumerate(fb_lines):
            if "CALLIAT" in _ln:
                fb_iat_at = _i
                break
        fb_has_mask = any(re.search(r"imm=4294967295\b", _ln)
                          for _ln in fb_lines)
        fb_has_and = any(re.match(r"\s*\d+\s+AND\b", _ln) for _ln in fb_lines)
        fb_after = "\n".join(fb_lines[fb_iat_at:]) if fb_iat_at is not None else ""
        fb_and_after = bool(re.search(r"^\s*\d+\s+AND\b", fb_after, re.M))
        if fb_iat_at is not None and fb_has_and and fb_has_mask and fb_and_after:
            ok("@ffi -> bool：CALLIAT 之后有 `AND 0xFFFFFFFF`（32 位零扩展，"
               "高位脏不再把 false 读成 true）")
        else:
            bad("@ffi -> bool：CALLIAT 之后缺少 `AND 0xFFFFFFFF` 零扩展"
                f"（CALLIAT={'有' if fb_iat_at is not None else '无'}、"
                f"AND={fb_has_and}、掩码常量={fb_has_mask}、"
                f"AND 在 CALLIAT 之后={fb_and_after}）")
        # 负向对照：返回类型是 `int` 时**不得**插零扩展（否则会截断真实 int64）
        fb2_src = os.path.join(BUILD, "robust_gen_ffi_int.qma")
        with open(fb2_src, "w", encoding="utf-8") as f:
            f.write(
                "@ffi(\"kernel32.dll\", \"GetTickCount64\")\n"
                "fn tick() -> int\n"
                "\n"
                "fn main() {\n"
                "    print(tick())\n"
                "}\n")
        fb2_r = run_timed(_exe_runner(QLMC) + ["irdump", fb2_src, "main",
                                              "--target", "win"],
                          cwd=ROOT, capture_output=True, text=True, env=_RUN_ENV)
        fb2_ir = (fb2_r.stdout or "") + (fb2_r.stderr or "")
        if fb2_r.timed_out:
            bad(timed_out_msg("@ffi int 不得零扩展", fb2_r))
        elif re.search(r"imm=4294967295\b", fb2_ir):
            bad("@ffi -> int：**不该**有 0xFFFFFFFF 掩码（会把真实 int64 截断）")
        else:
            ok("@ffi -> int：没有 0xFFFFFFFF 掩码（零扩展只对 bool，未误伤 int64）")

    # 聚合实参：qlmc 必须编译期拒绝（修前是拿句柄当 str 指针 → page fault）。
    # stage-0 会把聚合句柄当整数打出来（无意义但"能跑"），所以这条**只钉
    # qlmc 侧**，不进 check_bad 的"两侧同拒"清单（属已知能力差异）。
    print("== eprint(聚合)：编译期拒绝而不是静默编出崩溃产物 ==")
    ep_agg_src = os.path.join(BUILD, "eprint_agg_reject.qma")
    with open(ep_agg_src, "w", encoding="utf-8") as f:
        f.write("struct S { a: int }\n"
                "fn main() {\n"
                "    let s = S { a: 1 }\n"
                "    eprint(s)\n"
                "}\n")
    ep_agg_out = os.path.join(BUILD, "eprint_agg_reject.elf")
    r = sp_run.run(_exe_runner(QLMC) + ["build", ep_agg_src, "--target", "elf",
                                           "-o", ep_agg_out],
                       cwd=ROOT, capture_output=True, text=True)
    ep_agg_msg = (r.stdout or "") + (r.stderr or "")
    if r.returncode == 2 and "eprint 只支持" in ep_agg_msg:
        ok("eprint(聚合)：编译期拒绝 rc=2（不再静默编出崩溃产物）")
    else:
        bad(f"eprint(聚合)：期望 rc=2 且诊断含「eprint 只支持」，实得 "
            f"rc={r.returncode} {ep_agg_msg[-200:]!r}")

    # ---- v5.70（DEFECTS-R5 §1）：求值次序契约的**三端**一致 ----
    #
    # 判据：ELF 直跑 / PE 走 wine / arm64 走 qemu，**三方** stdout + rc 逐字节
    # 相同，且 stdout 里恰好 11 条 "ok"、0 条 "FAIL"、并以 EVAL_ORDER_OK 收尾。
    # 三方相同只证明"三端一致"，不证明"答案对"；所以还要比对夹具里硬编码的
    # 期望值（每格 ck 的 want）—— 那是 **契约** 的落地，两侧编译器一起错也红。
    #
    # 缺 qemu 就 SKIP arm64（**不计 PASS**，与 `a64_exec_sweep` 同口径）。
    print("== eval_order：表达式求值次序契约的三端一致（v5.70 / DEFECTS-R5） ==")
    _eo_src = os.path.join(ROOT, "tests", "eval_order.qma")
    _eo_qemu = shutil.which("qemu-aarch64")
    _eo_pairs = [("elf", "elf", None), ("pe", "exe", None)]
    if _eo_qemu:
        _eo_pairs.append(("arm64", "bin", _eo_qemu))
    else:
        print("  [SKIP] eval_order（arm64）：缺 qemu-aarch64，跳过"
              "（**不计 PASS**，与 a64_exec_sweep 同口径）")
    _eo_outs = {}
    _eo_rcs = {}
    for _eo_tgt, _eo_ext, _eo_emu in _eo_pairs:
        _eo_out = os.path.join(BUILD, f"eval_order_{_eo_tgt}.{_eo_ext}")
        r = run_timed(_exe_runner(QLMC) + ["build", _eo_src, "--target", _eo_tgt,
                                           "-o", _eo_out],
                      cwd=ROOT, capture_output=True, text=True, env=_RUN_ENV)
        if r.timed_out:
            bad(timed_out_msg(f"eval_order({_eo_tgt}) 构建", r))
            continue
        if r.returncode != 0 or not os.path.exists(_eo_out):
            bad(f"eval_order({_eo_tgt}) 构建失败：rc={r.returncode} "
                f"{(r.stdout + r.stderr)[-200:]!r}")
            continue
        try:
            os.chmod(_eo_out, 0o755)
        except OSError:
            pass
        if _eo_emu is not None:
            _eo_cmd = [_eo_emu, _eo_out]
        elif _eo_tgt == "elf":
            _eo_cmd = [_eo_out]
        else:
            _eo_cmd = _exe_runner(_eo_out)
        rr = run_timed(_eo_cmd, capture_output=True, env=_RUN_ENV, timeout=120)
        if rr.timed_out:
            bad(timed_out_msg(f"eval_order（{_eo_tgt}）", rr))
            continue
        _eo_outs[_eo_tgt] = rr.stdout or b""
        _eo_rcs[_eo_tgt] = rr.returncode
        _eo_txt = _eo_outs[_eo_tgt].decode("utf-8", "replace")
        _eo_fail = [ln for ln in _eo_txt.splitlines() if ln == "FAIL"]
        # 夹具自己的断言（ck 的 want）是**契约**，不是"两侧碰巧一致"
        if rr.returncode != 0 or _eo_fail or "EVAL_ORDER_OK" not in _eo_txt:
            bad(f"eval_order（{_eo_tgt}）：rc={rr.returncode}、FAIL 格数="
                f"{len(_eo_fail)}、结尾={'EVAL_ORDER_OK' in _eo_txt}；"
                f"输出前 200 B={_eo_txt[:200]!r}")
        else:
            ok(f"eval_order（{_eo_tgt}）：{_eo_txt.count(chr(111)+chr(107))} 条 ok、"
               f"0 条 FAIL、EVAL_ORDER_OK 收尾（契约期望值全中）")
    if len(_eo_outs) == len(_eo_pairs) and len(set(_eo_outs.values())) == 1 \
            and len(set(_eo_rcs.values())) == 1:
        ok(f"eval_order：三端 stdout 逐字节相同（{len(list(_eo_outs.values())[0])} B，"
           f"rc={list(_eo_rcs.values())[0]}）—— ELF / wine(PE) / qemu-aarch64")
    else:
        bad(f"eval_order：三端不一致 —— "
            f"{ {k: (len(v), _eo_rcs.get(k)) for k, v in _eo_outs.items()} }")

    for case in CASES:
        name, rel = case[0], case[1]
        # v4.325：三元组 = "stage-0 结构性不可执行"的 qlmc-only 夹具
        # （当前只有 C 回调三条），第三项是 qlmc 的确定性期望 stdout。
        expect_only = case[2] if len(case) > 2 else None
        src = os.path.join(ROOT, rel)
        out0 = os.path.join(BUILD, f"qlmc_{name}_stage0.exe")
        out1 = os.path.join(BUILD, f"qlmc_{name}_native.exe")
        print(f"== {name}（{rel}） ==")
        t0 = time.perf_counter()
        try:
            build_with([PY, CLI, "build", src, "--target", "win", "-o", out0], out0)
            dt0 = (time.perf_counter() - t0) * 1000
            t1 = time.perf_counter()
            build_with(_exe_runner(QLMC) + ["build", src, "-o", out1], out1)
            dt1 = (time.perf_counter() - t1) * 1000
        except RuntimeError as ex:
            bad(f"{name} 构建失败：{ex}")
            continue

        pi = pe_info(out1)
        if not pi:
            bad(f"{name}: qlmc 产物不是 PE")
            continue
        if pi["machine"] != 0x8664 or pi["magic"] != 0x20B:
            bad(f"{name}: 机器码/可选头不对 machine={pi['machine']:#x} magic={pi['magic']:#x}")
            continue
        ok(f"{name}: qlmc 产物是 PE32+ AMD64（{pi['size']} 字节，{pi['nsec']} 节）")

        if expect_only is not None:
            # v4.325：stage-0 的**产物已经编出来了**（上面 build_with 成功），
            # 但它的回调 ABI 是 SysV 形状 —— 跑起来会在回调里写 0 页故障。
            # 这不是"本版回归"，是 v4.324 登记的**能力边界**；所以只跑 qlmc。
            try:
                os.chmod(out1, 0o755)
            except OSError:
                pass
            b = run_timed(_exe_runner(out1), capture_output=True, env=_RUN_ENV)
            b2 = run_timed(_exe_runner(out1), capture_output=True, env=_RUN_ENV)
            if (b.returncode == b2.returncode == 0
                    and b.stdout == b2.stdout == expect_only):
                ok(f"{name}: qlmc-only 回调夹具（stage-0 仅编译；两次运行逐字节一致）"
                   f" stdout={b.stdout!r}")
            else:
                bad(f"{name}: qlmc-only 期望 {expect_only!r}，实得 "
                    f"rc={b.returncode}/{b2.returncode} "
                    f"stdout={b.stdout[:120]!r} / {b2.stdout[:120]!r} "
                    f"stderr={b.stderr[-120:]!r}")
            # v5.7：回调夹具的 stdout 不许出现大整数。**即使期望值比对已经
            # 通过**也要查 —— 期望值本身可能被误改成未定义内存的值；大整数
            # 是句柄/指针/未初始化堆的特征，不是回调语义。
            big = cb_stdout_big_ints(b.stdout) + cb_stdout_big_ints(b2.stdout)
            if big:
                bad(f"{name}: 回调夹具 stdout 出现绝对值 >{CB_STDOUT_MAX_ABS} 的整数 "
                    f"{big[:4]}（共 {len(big)} 个）—— 句柄/指针/未初始化内存"
                    f"不允许进入判据；BOOLEAN 形参要用 u8（或掩掉高位），并初始化被读槽")
            else:
                ok(f"{name}: 回调 stdout 无 >{CB_STDOUT_MAX_ABS} 的整数"
                   f"（无句柄/指针/未初始化内存特征）")
            if show_time:
                print(f"      编译墙钟：stage-0 {dt0:.0f} ms  |  qlmc {dt1:.0f} ms")
            continue

        # 产物要在本机跑：Linux 上走 wine（binfmt 的 MZ handler 会重复
        # argv[0]），并且要补执行位 —— stage-0 写出来的文件默认没有 x 位。
        for _p in (out0, out1):
            try:
                os.chmod(_p, 0o755)
            except OSError:
                pass
        a = run_timed(_exe_runner(out0), capture_output=True, env=_RUN_ENV)
        b = run_timed(_exe_runner(out1), capture_output=True, env=_RUN_ENV)
        # v4.123：不再有"手写期望值"的逃生口——两个编译器必须逐字节一致。
        # v4.300：**加入 stderr 诊断判据**（归一化后比较，规则见
        # `tests/qlm_diag_norm.py`）。平台差异不进这里；已知真分叉走
        # `KNOWN_DIAG_DIFF` 棘轮。
        # v5.28（B009）：stdout 判据前先抹"带日期的 ISO 时间戳"。输出带墙钟
        # 的夹具（log_streams）两次运行必然不同字节，逐字节判据是**结构性
        # 假红**；只抹时间戳，正文/数字/顺序仍逐字节比。
        out_cmp = compare_stdout(a.stdout, b.stdout)
        out_same = out_cmp != "diff" and a.returncode == b.returncode
        diag = compare_diag(a.stderr, b.stderr)
        if not out_same:
            bad(f"{name}: 输出不同 rc {a.returncode} vs {b.returncode}\n"
                f"      stage0 stdout={a.stdout[:120]!r} stderr={a.stderr[:120]!r}\n"
                f"      qlmc   stdout={b.stdout[:120]!r} stderr={b.stderr[:160]!r}")
        elif diag == "diff":
            if name in KNOWN_DIAG_DIFF:
                ok(f"{name}: 已知诊断分叉（{KNOWN_DIAG_DIFF[name][:60]}）")
            else:
                bad(f"{name}: stderr 不同（stdout+rc 相同，归一化后仍不同）\n"
                    f"      stage0={normalize_diag(a.stderr)[:200]!r}\n"
                    f"      qlmc  ={normalize_diag(b.stderr)[:200]!r}")
        elif name in KNOWN_DIAG_DIFF:
            # 棘轮：登记了但已经一致 → 强制删条目（否则门禁永绿、清单腐烂）。
            bad(f"{name}: 登记在 KNOWN_DIAG_DIFF 但诊断已一致 —— 请删除该条目")
        else:
            tag = "" if diag == "same" else "（stderr 归一化后一致）"
            if out_cmp == "ts_same":
                tag = "（stdout 仅 ISO 时间戳不同，归一化后一致）" + tag
            ok(f"{name}: 与 stage-0 输出逐字节相同（{len(a.stdout)} 字节, "
               f"rc={a.returncode}）{tag}")
        if show_time:
            print(f"      编译墙钟：stage-0 {dt0:.0f} ms  |  qlmc {dt1:.0f} ms"
                  f"（含 {370} ms 量级的进程创建税，见 06-status §3.25）")

    # ---- v5.13：空体函数不是"无体声明"（§7.69）----
    #
    # `fn noop() {}` 的体（`_block` 返回 -1）曾经与 @ffi 声明的"没有体"
    # 共用同一个哨兵，调用点按 `body < 0` 直接发 `CALLIAT`（槽号
    # I_USER + -1 恰好落到 select）—— 运行期 page fault。修法是空块补一条
    # S_NOP 语句。这里同时钉 ① 夹具进 CASES（PE 四格运行期）② IR 层：
    # main 里必须是 `CALL`，不得出现任何 `CALLIAT`。
    print("== 空体函数：不得编译成 CALLIAT 假 IAT 槽（§7.69） ==")
    eb_src = os.path.join(ROOT, "tests/selfhost/s104_empty_body.qma")
    r = sp_run.run(_exe_runner(QLMC) + ["irdump", eb_src, "main",
                                            "--target", "win"],
                       capture_output=True, text=True)
    body = (r.stdout or "") + (r.stderr or "")
    n_iat = sum(1 for ln in body.splitlines() if "CALLIAT" in ln)
    n_call = 0
    for ln in body.splitlines():
        parts = ln.split()
        if len(parts) >= 2 and parts[1] == "CALL":
            n_call += 1
    if r.returncode == 0 and n_iat == 0 and n_call == 2:
        ok("空体函数编译成 CALL（CALLIAT=0，2 次直接调用）")
    else:
        bad(f"空体函数 IR 不符：rc={r.returncode} CALL={n_call} "
            f"CALLIAT={n_iat}\n      {body[:240]!r}")

    # ---- v5.13：args() / arg(i)（§7.52）----
    #
    # 7.52 的返回类型部分 v4.302 已收口（两侧都 `[]str`）；剩下的分叉是
    # qlmc **没有 `arg(i)` 内建**（t29 在 qlmc 侧编译期就挂）。v5.13 加了
    # 预置 `_qlm_arg_impl(i)` = `args()[i]`，越界交给切片的运行期检查。
    # 这里钉成功路径：两侧都编得过、带同一组参数跑出同一份 stdout。
    print("== args() / arg(i)：带命令行参数两侧逐字节（§7.52） ==")
    args_src = os.path.join(BUILD, "args_gate.qma")
    with open(args_src, "w", encoding="utf-8") as f:
        f.write("fn main() {\n"
                "    print(len(args()).to_str())\n"
                "    print(arg(0))\n"
                "    print(arg(1))\n"
                "}\n")
    a0 = os.path.join(BUILD, "args_gate_s0.exe")
    a1 = os.path.join(BUILD, "args_gate_q.exe")
    r0 = sp_run.run([PY, CLI, "build", args_src, "--target", "win",
                         "-o", a0], capture_output=True, text=True)
    r1 = sp_run.run(_exe_runner(QLMC) + ["build", args_src, "-o", a1],
                        capture_output=True, text=True)
    if r0.returncode == 0 and r1.returncode == 0:
        p0 = run_timed(_exe_runner(a0) + ["alpha", "beta"],
                       capture_output=True)
        p1 = run_timed(_exe_runner(a1) + ["alpha", "beta"],
                       capture_output=True)
        want = b"2\nalpha\nbeta\n"
        if p0.timed_out or p1.timed_out:
            bad(timed_out_msg("args()/arg(i)", p0 if p0.timed_out else p1))
        elif p0.stdout == want and p1.stdout == want and p0.returncode == 0 \
                and p1.returncode == 0:
            ok("args()/arg(i) 两侧一致：len=2 / alpha / beta")
        else:
            bad(f"args()/arg(i) 输出不符：期望 {want!r}，"
                f"stage0={p0.stdout!r}(rc={p0.returncode}) "
                f"qlmc={p1.stdout!r}(rc={p1.returncode})")
    else:
        bad(f"args()/arg(i) 编译失败：stage0 rc={r0.returncode} "
            f"stderr={r0.stderr[-160:]!r} / qlmc rc={r1.returncode} "
            f"stderr={r1.stderr[-160:]!r}")

    # ---- v5.13：to_int 边界契约（§7.60）----
    #
    # 契约（v5.13 定档）：`to_int` 接受 [-2^63+1, 2^63-1]；
    # "-9223372036854775808"（INT64_MIN 的**合法**十进制写法）两侧都
    # 显式拒绝，且诊断正文逐字相同。正确接受它需要把累加改无符号幅度 +
    # 按负号取 2^63 上限（qlmc 侧是手写机器码），单独一版做；在那之前
    # 这里是**显式契约**，不是"漏改" —— 门禁钉住它，任何单侧修复都会红。
    print("== to_int 边界契约：INT64_MIN 显式拒绝、两侧同文（§7.60） ==")
    ti_src = os.path.join(BUILD, "to_int_edge.qma")
    with open(ti_src, "w", encoding="utf-8") as f:
        f.write("fn main() {\n"
                '    print(to_int("-9223372036854775807"))\n'
                '    print(to_int("-9223372036854775808"))\n'
                "}\n")
    t0 = os.path.join(BUILD, "to_int_edge_s0.exe")
    t1 = os.path.join(BUILD, "to_int_edge_q.exe")
    r0 = sp_run.run([PY, CLI, "build", ti_src, "--target", "win",
                         "-o", t0], capture_output=True, text=True)
    r1 = sp_run.run(_exe_runner(QLMC) + ["build", ti_src, "-o", t1],
                        capture_output=True, text=True)
    if r0.returncode == 0 and r1.returncode == 0:
        p0 = run_timed(_exe_runner(t0), capture_output=True)
        p1 = run_timed(_exe_runner(t1), capture_output=True)
        want_out = b"-9223372036854775807\n"
        want_err = b"quelmara: str.to_int() invalid decimal input (fail-fast)\n"
        # v5.59（M29）：wine 会在 stderr 前加环境噪声行（同一批假红），
        # 所以"stderr 逐字节等于契约消息"要先按同一份规则剥噪声。
        def _err_body(x):
            return strip_noise_lines(x).strip().encode("utf-8")
        if p0.stdout == want_out and p1.stdout == want_out \
                and p0.returncode == 1 and p1.returncode == 1 \
                and _err_body(p0.stderr) == _err_body(want_err) \
                and _err_body(p1.stderr) == _err_body(want_err):
            ok("INT64_MIN 两侧同文拒绝；INT64_MIN+1 正常解析")
        else:
            bad(f"to_int 边界不符：stage0 out={p0.stdout!r} rc={p0.returncode} "
                f"err={p0.stderr!r} / qlmc out={p1.stdout!r} rc={p1.returncode} "
                f"err={p1.stderr!r}")
    else:
        bad(f"to_int 边界夹具编译失败：stage0 rc={r0.returncode} "
            f"stderr={r0.stderr[-160:]!r} / qlmc rc={r1.returncode} "
            f"stderr={r1.stderr[-160:]!r}")

    # ---- v5.32：数组实参 → []T 形参（t21_slice 的 SIGSEGV）----
    #
    # 隐式"数组 → 切片"以前只在 stage-0 的实参编组处实现
    # （`tools/stage0/qlm.py:7241`）。qlmc 的 E_CALL 无条件 `_lower_expr`，
    # 把数组**元素数据区**的地址当成 16 字节切片头传下去；被调方入口
    # `COPY 16` 于是把 a[0]/a[1] 读成 ptr/len。最小复现（f 只读 s[0]）：
    #     fn f(s: []int) { let x = s[0] }
    #     f([1, 2])           # qlmc ELF SIGSEGV / PE page fault read 0x1
    # stage-0 一直 rc=0。t21_slice 里 `bump_head(s)` 先把 a[0] 改成 101，
    # PE 的故障地址就是 **0x65** —— 与 v5.23 调研记录逐字对上。
    #
    # 这条断言**独立于 CASES**：t21 以后被移出 CASES 它也仍然红。
    # 三件事一起钉：① 不崩；② ptr 取数组基址（不是 a[0]）；
    # ③ len 取数组长度（不是 a[1]）。只断言"不崩"会漏掉静默错值。
    print("== 数组实参 → []T 形参：不得崩、ptr/len 不得错位（v5.32） ==")
    sa_src = os.path.join(BUILD, "slice_arr_arg.qma")
    with open(sa_src, "w", encoding="utf-8") as f:
        f.write("module slice_arr_arg\n"
                "fn first(s: []int) -> int { return s[0] }\n"
                "fn count(s: []int) -> int { return len(s) }\n"
                "fn main() {\n"
                '    assert(first([1, 2]) == 1, "literal arg")\n'
                "    let a = [7, 8, 9]\n"
                '    assert(first(a) == 7, "var arg")\n'
                '    assert(count(a) == 3, "len")\n'
                '    print("slice-arg ok")\n'
                "}\n")
    sa0 = os.path.join(BUILD, "slice_arr_arg_s0.exe")
    sa1 = os.path.join(BUILD, "slice_arr_arg_q.exe")
    r0 = sp_run.run([PY, CLI, "build", sa_src, "--target", "win",
                         "-o", sa0], capture_output=True, text=True)
    r1 = sp_run.run(_exe_runner(QLMC) + ["build", sa_src, "-o", sa1],
                        capture_output=True, text=True)
    if r0.returncode == 0 and r1.returncode == 0:
        p0 = run_timed(_exe_runner(sa0), capture_output=True,
                       env=_RUN_ENV)
        p1 = run_timed(_exe_runner(sa1), capture_output=True,
                       env=_RUN_ENV)
        want = b"slice-arg ok\n"
        if p0.stdout == want and p1.stdout == want \
                and p0.returncode == 0 and p1.returncode == 0:
            ok("数组实参 → []T：两侧 rc=0 且 stdout 逐字节相同"
               "（不崩、ptr/len 正确）")
        else:
            bad(f"数组实参 → []T 不符：期望 {want!r} rc=0；"
                f"stage0 rc={p0.returncode} out={p0.stdout[:80]!r} "
                f"stderr={p0.stderr[-120:]!r} / qlmc rc={p1.returncode} "
                f"out={p1.stdout[:80]!r} stderr={p1.stderr[-120:]!r}")
    else:
        bad(f"数组实参 → []T 夹具编译失败：stage0 rc={r0.returncode} "
            f"stderr={r0.stderr[-160:]!r} / qlmc rc={r1.returncode} "
            f"stderr={r1.stderr[-160:]!r}")

    # ---- v5.58（M21）：LICM 窄口径 —— 真的提了、语义没变、调用族不外提 ----
    #
    # v4.93 起 LICM 是死 pass（`_licm_inv2` 末尾恒 return 0）。v5.58 重写了
    # 插入机制（冻结扫描区间 + 插入后重算全部活跃区间；外提值的 vend 钉到
    # 回边），只对"纯算术 + 全函数单定义临时值 + 单次使用 + 循环无调用族"
    # 这层窄口径启用。本门禁独立于 CASES，钉三件事：
    #   ① **真的提了**：`--trace` 的 `licm: hoisted` 总数 >= 2；
    #   ② **语义没变**：产物 stdout 与 stage-0 逐字节相同，且等于手算值；
    #   ③ **调用族/变化操作数不外提**：同一判据跑负控，hoisted == 0。
    #
    # 正控里的 `outerdef` 是**区间判据的核心**：`n` 在外层循环里每轮 +1，
    # 内层 `n*2` 对**内层**循环不变、对**外层**循环可变。正确的插入点是
    # 内层头之前（每轮外层重算一次）→ 1300；若把 vend 记成"使用点"
    # （v4.174 的旧 bug）或插到外层头之前，都会算错。
    print("== LICM：窄口径外提真的发生、语义逐字节不变（v5.58/M21） ==")
    licm_pos = os.path.join(BUILD, "licm_pos.qma")
    with open(licm_pos, "w", encoding="utf-8") as f:
        f.write(
            "fn work(n: int, m: int) -> int {\n"
            "    let mut s = 0\n"
            "    let mut i = 0\n"
            "    while i < 2000 {\n"
            "        s = s + n * m\n"
            "        s = s + (i * 7) % 13\n"
            "        i = i + 1\n"
            "    }\n"
            "    return s\n"
            "}\n"
            "fn nested(n: int, k: int) -> int {\n"
            "    let mut s = 0\n"
            "    let mut i = 0\n"
            "    while i < 100 {\n"
            "        let mut j = 0\n"
            "        while j < 50 {\n"
            "            s = s + n * k\n"
            "            j = j + 1\n"
            "        }\n"
            "        s = s + i * n\n"
            "        i = i + 1\n"
            "    }\n"
            "    return s\n"
            "}\n"
            "fn outerdef() -> int {\n"
            "    let mut n = 1\n"
            "    let mut s = 0\n"
            "    let mut i = 0\n"
            "    while i < 10 {\n"
            "        n = n + 1\n"
            "        let mut j = 0\n"
            "        while j < 10 {\n"
            "            s = s + n * 2\n"
            "            j = j + 1\n"
            "        }\n"
            "        i = i + 1\n"
            "    }\n"
            "    return s\n"
            "}\n"
            "fn main() {\n"
            "    print(work(3, 5))\n"
            "    print(nested(2, 7))\n"
            "    print(outerdef())\n"
            "}\n")
    licm_neg = os.path.join(BUILD, "licm_neg.qma")
    with open(licm_neg, "w", encoding="utf-8") as f:
        f.write(
            "fn call_in_loop(n: int) -> int {\n"
            "    let mut s = 0\n"
            "    let mut i = 0\n"
            "    while i < 300 {\n"
            "        s = s + n * 3\n"          # 候选形状，但循环里有调用
            "        let t = now_ns()\n"
            "        s = s + (t % 2) * 0\n"
            "        i = i + 1\n"
            "    }\n"
            "    return s\n"
            "}\n"
            "fn varies(n: int) -> int {\n"
            "    let mut s = 0\n"
            "    let mut i = 0\n"
            "    while i < 100 {\n"
            "        s = s + n * i\n"          # 操作数 i 每轮变 → 不是不变量
            "        i = i + 1\n"
            "    }\n"
            "    return s\n"
            "}\n"
            "fn main() {\n"
            "    print(call_in_loop(7))\n"
            "    print(varies(3))\n"
            "}\n")

    def _licm_hoists(src, out):
        """编译一次，返回 (rc, 外提总数, stderr 尾部)。"""
        r = sp_run.run(_exe_runner(QLMC) + ["build", src, "-o", out,
                                               "--trace"],
                           capture_output=True, text=True)
        total = 0
        for ln in (r.stderr or "").splitlines():
            m = re.search(r"licm: hoisted=(\d+)", ln)
            if m:
                total += int(m.group(1))
        return r.returncode, total, (r.stderr or "")[-200:]

    lp0 = os.path.join(BUILD, "licm_pos_s0.exe")
    lp1 = os.path.join(BUILD, "licm_pos_q.exe")
    r0 = sp_run.run([PY, CLI, "build", licm_pos, "--target", "win",
                         "-o", lp0], capture_output=True, text=True)
    rc1, nhoist, err1 = _licm_hoists(licm_pos, lp1)
    want_pos = b"41994\n79900\n1300\n"
    if r0.returncode == 0 and rc1 == 0:
        for _p in (lp0, lp1):
            try:
                os.chmod(_p, 0o755)
            except OSError:
                pass
        p0 = run_timed(_exe_runner(lp0), capture_output=True, env=_RUN_ENV)
        p1 = run_timed(_exe_runner(lp1), capture_output=True, env=_RUN_ENV)
        if p0.timed_out or p1.timed_out:
            bad(timed_out_msg("LICM 正控", p0 if p0.timed_out else p1))
        elif p0.stdout == want_pos and p1.stdout == want_pos \
                and p0.returncode == 0 and p1.returncode == 0:
            ok(f"LICM 正控：两侧 stdout 逐字节相同且等于手算值 {want_pos!r}"
               f"（rc=0，无崩溃）")
        else:
            bad(f"LICM 正控输出不符：期望 {want_pos!r} rc=0；"
                f"stage0 rc={p0.returncode} out={p0.stdout[:120]!r} "
                f"stderr={p0.stderr[-120:]!r} / qlmc rc={p1.returncode} "
                f"out={p1.stdout[:120]!r} stderr={p1.stderr[-120:]!r}")
        if nhoist >= 2:
            ok(f"LICM 正控：--trace 外提总数 {nhoist} >= 2（窄口径真的触发）")
        else:
            bad(f"LICM 正控：--trace 外提总数 {nhoist} < 2 —— pass 没有真的"
                f"提出任何指令（死 pass 回归）stderr={err1!r}")
    else:
        bad(f"LICM 正控编译失败：stage0 rc={r0.returncode} "
            f"stderr={r0.stderr[-160:]!r} / qlmc rc={rc1} stderr={err1!r}")

    ln0 = os.path.join(BUILD, "licm_neg_s0.exe")
    ln1 = os.path.join(BUILD, "licm_neg_q.exe")
    r0 = sp_run.run([PY, CLI, "build", licm_neg, "--target", "win",
                         "-o", ln0], capture_output=True, text=True)
    rcn, nhoist_n, errn = _licm_hoists(licm_neg, ln1)
    want_neg = b"6300\n14850\n"
    if r0.returncode == 0 and rcn == 0:
        for _p in (ln0, ln1):
            try:
                os.chmod(_p, 0o755)
            except OSError:
                pass
        p0 = run_timed(_exe_runner(ln0), capture_output=True, env=_RUN_ENV)
        p1 = run_timed(_exe_runner(ln1), capture_output=True, env=_RUN_ENV)
        if p0.timed_out or p1.timed_out:
            bad(timed_out_msg("LICM 负控", p0 if p0.timed_out else p1))
        elif p0.stdout == want_neg and p1.stdout == want_neg \
                and p0.returncode == 0 and p1.returncode == 0:
            ok(f"LICM 负控：调用族/变化操作数不外提，产物 stdout 逐字节相同"
               f"（{want_neg!r}）")
        else:
            bad(f"LICM 负控输出不符：期望 {want_neg!r} rc=0；"
                f"stage0 rc={p0.returncode} out={p0.stdout[:120]!r} / "
                f"qlmc rc={p1.returncode} out={p1.stdout[:120]!r}")
        if nhoist_n == 0:
            ok("LICM 负控：--trace 外提总数 0（调用族屏障与不变量判据生效）")
        else:
            bad(f"LICM 负控：--trace 外提总数 {nhoist_n} != 0 —— "
                f"调用族屏障或操作数判据失效 stderr={errn!r}")
    else:
        bad(f"LICM 负控编译失败：stage0 rc={r0.returncode} / qlmc rc={rcn} "
            f"stderr={errn!r}")

    # ---- RET0 / 尾递归：自递归内联不得破坏 qlmc 独有的 RET0 与循环改写（task-78/80 P0） ----
    # 背景：v5.60 M20 自递归内联在 `_lower_block` 期间就展开自递归 CALL，
    # 这会毁掉 `_tail_plan`/`_tail_self` 依赖的 IR 形状：
    #   · 可能掉出末尾的 RET0 候选 → 误报"函数结尾缺少 return"（s_tail_ret0）；
    #   · 单自调用的尾部累加 → 循环改写失效，1e6 深递归直接爆栈（rc=139）。
    # stage-0 按设计拒绝这些形状（v5.27），所以它们不在 CASES；本段是
    # qlmc-only 回归位。修法是这两类形状**根本不进内联**，因此默认产物必须
    # 与 `--no-rec-inline` 产物逐字节相同。
    print("== RET0：自递归内联不得破坏隐式零返回与尾递归循环（task-78/80 P0） ==")
    ret0_src = os.path.join(ROOT, "tests", "s_tail_ret0.qma")
    ret0_on = os.path.join(BUILD, "ret0_recinline_on.exe")
    ret0_off = os.path.join(BUILD, "ret0_recinline_off.exe")
    want_ret0 = b"tail-ret0-ok\n"

    def _ret0_once(src, on, off, want, label):
        """编译默认/--no-rec-inline，跑默认产物，比字节。"""
        try:
            build_with(_exe_runner(QLMC) + ["build", src, "-o", on], on)
            ok(f"{label}：默认（自递归内联开）编译 rc=0（P0 不回潮）")
        except RuntimeError as ex:
            bad(f"{label}：默认编译失败（自递归内联回归？）：{ex}")
            return
        try:
            os.chmod(on, 0o755)
        except OSError:
            pass
        rr = run_timed(_exe_runner(on), capture_output=True,
                       env=_RUN_ENV, timeout=180)
        if rr.timed_out:
            bad(timed_out_msg(label, rr))
        elif rr.returncode == 0 and rr.stdout == want:
            ok(f"{label}：产物可执行且 stdout={want!r}（rc=0）")
        else:
            bad(f"{label}：期望 stdout={want!r} rc=0；实得 "
                f"rc={rr.returncode} stdout={rr.stdout[:120]!r} "
                f"stderr={rr.stderr[-160:]!r}")
        try:
            build_with(_exe_runner(QLMC) + ["build", src, "--no-rec-inline",
                                            "-o", off], off)
            same = open(on, "rb").read() == open(off, "rb").read()
            if same:
                ok(f"{label}：默认与 --no-rec-inline 产物逐字节相同"
                   "（该形状不参与自递归内联）")
            else:
                bad(f"{label}：默认与 --no-rec-inline 产物不同 —— "
                    "该形状仍在被内联，RET0/循环改写有回归风险")
        except RuntimeError as ex:
            bad(f"{label}：--no-rec-inline 编译失败：{ex}")

    # ① 隐式零返回的 RET0 自递归（s_tail_ret0.qma）
    _ret0_once(ret0_src, ret0_on, ret0_off, want_ret0, "RET0 候选（s_tail_ret0）")

    # ② 尾部累加自递归：必须走 `_tail_self` 循环改写，1e6 深不得爆栈。
    deep_src = os.path.join(BUILD, "ret0_deep.qma")
    with open(deep_src, "w", encoding="utf-8") as f:
        f.write(
            "fn rec_sum(n: int) -> int {\n"
            "    if n <= 0 { return 0 }\n"
            "    return n + rec_sum(n - 1)\n"
            "}\n"
            "fn tail_direct(n: int) -> int {\n"
            "    if n <= 0 { return 71 }\n"
            "    return tail_direct(n - 1)\n"
            "}\n"
            "fn main() {\n"
            "    assert(rec_sum(1000000) == 500000500000, \"million-deep sum\")\n"
            "    assert(tail_direct(1000000) == 71, \"million-deep direct\")\n"
            "    print(\"tail-deep-ok\")\n"
            "}\n")
    _ret0_once(deep_src, os.path.join(BUILD, "ret0_deep_on.exe"),
               os.path.join(BUILD, "ret0_deep_off.exe"), b"tail-deep-ok\n",
               "尾递归循环改写（deep 1e6）")

    # ---- v5.64.1（task-15）：v4.118 循环体多点内联限流（b33_startup 回归） ----
    # 背景：init()（while + 局部 + 末尾单 return）在 v5.61 后 4 个调用点全内联，
    # 4 份同构循环体把调用方寄存器压力翻 4 倍，3 份累加器落帧槽
    # （7.96 µs vs v5.60.1 的 1.95 µs）。修法：同一调用方对同一"含循环"候选
    # 最多内联 1 个调用点，其余保持 OP_CALL；`--no-inline` 时整条限流关闭
    # （旧路径逐字节不变，见 NOINLINE_BIT 的判据）。
    #
    # 产物级判据（stdout 差分在 CASES 里，这里钉"内联几处"）：
    #   · 正控 tests/inline_multisite.qma：只含 v4.118 循环体候选，所以默认
    #     （限流 1 处）与 --no-inline（旧路径全内联）的差异**只**来自限流
    #     → 两产物必须不同；若限流回退成"全内联"，两者会逐字节相同 → 判红。
    #   · 负控 tests/inline_multisite2.qma：只含非循环候选（+ 本来就不内联的
    #     形状）→ 默认与 --no-inline 都必须全内联 → 两产物必须逐字节相同。
    print("== INLINE-CAP：v4.118 循环体多点内联限流（task-15 b33） ==")
    cap_on = os.path.join(BUILD, "inline_cap_on.exe")
    cap_off = os.path.join(BUILD, "inline_cap_off.exe")
    cap2_on = os.path.join(BUILD, "inline_cap2_on.exe")
    cap2_off = os.path.join(BUILD, "inline_cap2_off.exe")
    cap_src = os.path.join(ROOT, "tests", "inline_multisite.qma")
    cap2_src = os.path.join(ROOT, "tests", "inline_multisite2.qma")
    try:
        build_with(_exe_runner(QLMC) + ["build", cap_src, "-o", cap_on], cap_on)
        build_with(_exe_runner(QLMC) + ["build", cap_src, "--no-inline",
                                        "-o", cap_off], cap_off)
        ba = open(cap_on, "rb").read()
        bb = open(cap_off, "rb").read()
        if ba == bb:
            bad("INLINE-CAP 正控：默认产物 == --no-inline 产物 —— 循环体多点"
                "内联限流失效（又回到 4 处全内联）")
        else:
            ok(f"INLINE-CAP 正控：默认 {len(ba)}B != --no-inline {len(bb)}B"
               "（循环体每调用方每被调只内联 1 处，其余保持 call）")
    except RuntimeError as ex:
        bad(f"INLINE-CAP 正控编译失败：{ex}")
    try:
        build_with(_exe_runner(QLMC) + ["build", cap2_src, "-o", cap2_on],
                   cap2_on)
        build_with(_exe_runner(QLMC) + ["build", cap2_src, "--no-inline",
                                        "-o", cap2_off], cap2_off)
        ca = open(cap2_on, "rb").read()
        cb = open(cap2_off, "rb").read()
        if ca == cb:
            ok("INLINE-CAP 负控：非循环叶子的默认产物与 --no-inline 逐字节相同"
               "（限流只作用于循环体，未误伤非循环多点内联）")
        else:
            bad(f"INLINE-CAP 负控：默认 {len(ca)}B 与 --no-inline {len(cb)}B 不同"
                " —— 限流误伤了非循环叶子（或其他内联路径）")
    except RuntimeError as ex:
        bad(f"INLINE-CAP 负控编译失败：{ex}")

    # ---- D5：vec.new(负数) 必须 fail-fast，new(0) 放行（v5.70） ----
    print("== D5：vec.new(负数) fail-fast / new(0) 放行（三端同文） ==")
    try:
        d5_src = os.path.join(ROOT, "tests", "robust_gen_d5_vecnew.qma.txt")
        d5_tmp = os.path.join(BUILD, "robust_gen_d5_vecnew.qma")
        with open(d5_src, encoding="utf-8") as _f:
            d5_text = _f.read()
        with open(d5_tmp, "w", encoding="utf-8") as _f:
            _f.write(d5_text)
        d5_msg = b"quelmara: vec.new() negative capacity (fail-fast)\n"
        # (argv, 期望 rc, 期望 stdout) —— 容量 = 0 - argv
        for argv, want_rc, want_out in (("5", 1, b""), ("1", 1, b""),
                                        ("1000", 1, b""), ("0", 0, b"0\n1\n9\n")):
            elf = os.path.join(BUILD, f"d5_vecnew_{argv}.elf")
            r = run_timed(_exe_runner(QLMC) + ["build", d5_tmp, "--target", "elf",
                                               "-o", elf],
                          cwd=ROOT, capture_output=True, text=True, env=_RUN_ENV)
            if r.timed_out or r.returncode != 0 or not os.path.exists(elf):
                bad(f"D5 new(-{argv}) 构建失败：rc={r.returncode} "
                    f"{(r.stdout + r.stderr)[-200:]!r}")
                continue
            os.chmod(elf, 0o755)
            rr = run_timed([elf, argv], capture_output=True, env=_RUN_ENV, timeout=120)
            if rr.timed_out:
                bad(timed_out_msg(f"D5 new(-{argv}) 运行", rr))
                continue
            if rr.returncode != want_rc or (rr.stdout or b"") != want_out:
                bad(f"D5 new(-{argv})：期望 rc={want_rc} stdout={want_out!r}，"
                    f"实得 rc={rr.returncode} stdout={rr.stdout!r} "
                    f"stderr={(rr.stderr or b'')[-120:]!r}")
            elif want_rc == 1 and (rr.stderr or b"") != d5_msg:
                bad(f"D5 new(-{argv})：诊断文本不符，实得 "
                    f"{(rr.stderr or b'')[-160:]!r}，应为 {d5_msg!r}")
            else:
                ok(f"D5 new(-{argv})：rc={want_rc} 且 stdout/stderr 逐字节相同")
    except (RuntimeError, OSError) as ex:
        bad(f"D5 vec.new 夹具失败：{ex}")

    # ---- v5.72（DEFECTS-R7 §2）：`cstr_read` 的扫描上界两侧同口径 ----
    #
    # 修前是**有意的差异**（DEFECTS-R6 §10 第 5 条）：qlmc 扫满 64 MB 无 NUL
    # 就 `EXIT 7`，stage-0 **无上界**——同一份源码在两台编译器上"一个有诊断、
    # 一个没有"。现在 stage-0 也加了 `CSTR_READ_MAX` / `CSTR_READ_EXIT`（与
    # qlmc 的 `_bi_cstr_read` / `_bi_mem_str` 同码）。
    #
    # 夹具 `tests/cstr_read_bound.qma.txt` 在运行时复制成 build/ 下的 `.qma`
    # 再编译：**.qma.txt 不是 CASES 成员**（它的判据是 exit(7) 与 stdout 前缀，
    # 不是两侧 stdout 差分 —— 差分窗里"两侧都退 7"本来就算通过，钉不住
    # "到底是 7 还是 0"）。这里对**两个编译器**各编一遍，rc 与 stdout 都钉死。
    print("== v5.72：cstr_read 扫满 64 MB 无 NUL → 两侧都 exit(7) ==")
    try:
        cr_src = os.path.join(ROOT, "tests", "cstr_read_bound.qma.txt")
        cr_tmp = os.path.join(BUILD, "cstr_read_bound.qma")
        with open(cr_src, encoding="utf-8") as _f:
            cr_text = _f.read()
        with open(cr_tmp, "w", encoding="utf-8") as _f:
            _f.write(cr_text)
        cr_want_out = b"alloc ok\n"
        # ("名字", 编译器调用) —— stage-0 走 qlm_cli 的 native 目标，
        # qlmc 走自己的 elf 目标；两边都是静态 ELF，直接 execve。
        for who, build_cmd in (
                ("stage-0", [PY, CLI, "build", cr_tmp, "--target", "native",
                             "-o", os.path.join(BUILD, "cstr_bound_s0")]),
                ("qlmc", _exe_runner(QLMC) + ["build", cr_tmp, "--target", "elf",
                                              "-o", os.path.join(BUILD, "cstr_bound_q")])):
            exe = build_cmd[build_cmd.index("-o") + 1]
            r = run_timed(build_cmd, cwd=ROOT, capture_output=True, text=True,
                          env=_RUN_ENV)
            if r.timed_out or r.returncode != 0 or not os.path.exists(exe):
                bad(f"cstr_read 上界（{who}）构建失败：rc={r.returncode} "
                    f"{(r.stdout + r.stderr)[-200:]!r}")
                continue
            os.chmod(exe, 0o755)
            rr = run_timed([exe], capture_output=True, env=_RUN_ENV, timeout=300)
            if rr.timed_out:
                bad(timed_out_msg(f"cstr_read 上界（{who}）", rr))
                continue
            if rr.returncode != 7 or (rr.stdout or b"") != cr_want_out:
                bad(f"cstr_read 上界（{who}）：期望 rc=7 stdout={cr_want_out!r}，"
                    f"实得 rc={rr.returncode} stdout={(rr.stdout or b'')[:80]!r}")
            else:
                ok(f"cstr_read 上界（{who}）：扫满 64 MB 无 NUL → rc=7，"
                   f"stdout 只到 \"alloc ok\"")
    except (RuntimeError, OSError) as ex:
        bad(f"cstr_read 上界夹具失败：{ex}")

    # ---- v5.72（DEFECTS-R7 §3 / DH1）：stage-0 展开器的**提前出口**闸 ----
    #
    # 修前：stage-0 编 `let s = cstr_read(big)`（`cstr_read` 的扫描环 =
    # `while` + `break`）直接抛 `KeyError: 'main.cstrd.5.u1'` —— 因为 4× 循环
    # 展开只给**重建区间内**的标签改名，而 `break` 的出口落在循环头之前。
    # 修法（方案 C）：展开候选里只要有"副本 K 的某条分支目标不在重建段内"
    # 就**放弃这次展开**（不展开只有性能损失、语义严格不变）。
    #
    # 判据两层：
    #   L1 **stage-0 编得过**（修前是 rc=1 + Python 异常），且产物 rc=7、
    #      stdout 恰为 "alloc ok\n"（与 qlmc 侧一致）；
    #   L2 **qlmc 侧未变**：同一份源码 qlmc 编 elf，rc/stdout 与 stage-0 逐字节相同。
    print("== v5.72（DH1）：stage-0 展开器提前出口闸（编译期崩溃 → 三端一致） ==")
    try:
        dh_src = os.path.join(ROOT, "tests", "dh1_break_unroll.qma.txt")
        dh_tmp = os.path.join(BUILD, "dh1_break_unroll.qma")
        with open(dh_src, encoding="utf-8") as _f:
            dh_text = _f.read()
        with open(dh_tmp, "w", encoding="utf-8") as _f:
            _f.write(dh_text)
        dh_want = (7, b"alloc ok\n")
        for who, build_cmd in (
                ("stage-0", [PY, CLI, "build", dh_tmp, "--target", "native",
                             "-o", os.path.join(BUILD, "dh1_s0")]),
                ("qlmc", _exe_runner(QLMC) + ["build", dh_tmp, "--target", "elf",
                                              "-o", os.path.join(BUILD, "dh1_q")])):
            exe = build_cmd[build_cmd.index("-o") + 1]
            r = run_timed(build_cmd, cwd=ROOT, capture_output=True, text=True,
                          env=_RUN_ENV)
            if r.timed_out or r.returncode != 0 or not os.path.exists(exe):
                # 修前的症状出现在**这一行**：stage-0 rc=1 且 stderr 里有
                # `KeyError: 'main.cstrd.5.u1'`。这里把它点名写进诊断，
                # 免得下一个人只看到一句"构建失败"。
                bad(f"DH1（{who}）构建失败：rc={r.returncode} "
                    f"{(r.stdout + r.stderr)[-200:]!r} —— 若出现 "
                    f"KeyError: 'main.cstrd.5.u1' 就是展开器提前出口回归")
                continue
            os.chmod(exe, 0o755)
            rr = run_timed([exe], capture_output=True, env=_RUN_ENV, timeout=300)
            if rr.timed_out:
                bad(timed_out_msg(f"DH1（{who}）", rr))
            elif (rr.returncode, rr.stdout or b"") != dh_want:
                bad(f"DH1（{who}）：期望 rc=7 stdout={dh_want[1]!r}，实得 "
                    f"rc={rr.returncode} stdout={(rr.stdout or b'')[:80]!r}")
            else:
                ok(f"DH1（{who}）：编得过 + rc=7 + stdout \"alloc ok\"")
    except (RuntimeError, OSError) as ex:
        bad(f"DH1 夹具失败：{ex}")

    # ---- 多核：线程数不得影响产物字节（v2.16） ----
    print("== 并行确定性（-j1 vs -j4，200 个函数） ==")
    big = os.path.join(ROOT, "tests/selfhost/s3_manyfns.qma")
    outs = []
    for j in ("1", "4"):
        p = os.path.join(BUILD, f"qlmc_par_j{j}.exe")
        try:
            build_with(_exe_runner(QLMC) + ["build", big, "-o", p, "-j", j], p)
            outs.append(p)
        except RuntimeError as ex:
            bad(f"-j{j} 构建失败：{ex}")
    if len(outs) == 2:
        d0 = open(outs[0], "rb").read()
        d1 = open(outs[1], "rb").read()
        if d0 == d1:
            ok(f"-j1 与 -j4 产物逐字节相同（{len(d0)} 字节）")
        else:
            bad(f"-j1 与 -j4 产物不同（{len(d0)} vs {len(d1)} 字节）")
        try:
            os.chmod(outs[1], 0o755)
        except OSError:
            pass
        r = run_timed(_exe_runner(outs[1]), capture_output=True)
        if r.timed_out:
            bad(timed_out_msg("shell-exit 叠加（win）", r))
        elif r.returncode == 0 and r.stdout == b"123013\n":
            ok("-j4 产物运行结果正确（200 个函数的累加）")
        else:
            bad(f"-j4 产物运行异常 rc={r.returncode} out={r.stdout[:60]!r}")

    print("-" * 52)
    print(f"PASS={npass} FAIL={nfail}")
    return 1 if nfail else 0


if __name__ == "__main__":
    sys.exit(main())
