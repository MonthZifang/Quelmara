#!/usr/bin/env bash
# Quelmara 自研原生后端 v0.1 回归测试
# 覆盖：正确性(双后端交叉验证) / 多核 clone / 单核降级 / divmod 语义 / 退出码(退出崩溃回归) / 静态 ELF
set -u
cd "$(dirname "$0")/.."
PASS=0; FAIL=0
ok()   { echo "  ✅ $1"; PASS=$((PASS+1)); }
bad()  { echo "  ❌ $1"; FAIL=$((FAIL+1)); }

NAT=python3\ tools/stage0/qlm_native.py
NAT2=python3\ tools/stage0/qlm_arm64.py
CBE=python3\ tools/stage0/qlm.py

echo "[1] fib(25) 递归正确性 + 双后端交叉验证"
$NAT build examples/fib.qma -o build/nat_fib >/dev/null 2>&1
out=$(./build/nat_fib); rc=$?
[ $rc -eq 0 ] && ok "退出码 0（无退出崩溃）" || bad "退出码 $rc"
[ "$out" = "75025" ] && ok "fib(25)=75025" || bad "fib 输出 [$out]"

echo "[2] divmod 语义（正负/边界，160 行）双后端交叉验证"
$CBE build tests/divmod.qma --cc >/dev/null 2>&1; mv build/divmod build/c_divmod 2>/dev/null
./build/c_divmod > build/.dc 2>/dev/null
$NAT build tests/divmod.qma -o build/nat_divmod >/dev/null 2>&1
./build/nat_divmod > build/.dn; rc=$?
[ $rc -eq 0 ] && ok "退出码 0" || bad "退出码 $rc"
diff build/.dc build/.dn >/dev/null && ok "160 行全等（魔数除法 + idiv 回退语义一致）" || bad "divmod 输出不一致"

echo "[3] loop_sum 热循环（魔数优化路径）"
$NAT build examples/loop_sum.qma -o build/nat_loop >/dev/null 2>&1
out=$(./build/nat_loop); rc=$?
[ $rc -eq 0 ] && ok "退出码 0" || bad "退出码 $rc"
[ "$out" = "1199999988" ] && ok "结果 1199999988 与 C 后端一致" || bad "输出 [$out]"

echo "[4] parfor_sum 多核（raw clone + 共享内存归约）"
$NAT build examples/parfor_sum.qma -o build/nat_par >/dev/null 2>&1
out=$(./build/nat_par); rc=$?
[ $rc -eq 0 ] && ok "退出码 0" || bad "退出码 $rc"
[ "$out" = "11519999978" ] && ok "clone 多核归约 == pthread 后端结果" || bad "输出 [$out]"
# v2.98：这个归约曾是**概率性**错的（clone 分流前写共享 pid 表，被子线程晚到的
# 0 覆盖 -> join 提前放行 -> 少一个分片）。旧二进制实测 22/300 = 7.3% 出错，
# 而单次回归只有 7% 检出率 —— 单跑一次判绿等于 93% 的把握放过它。
# 10 连跑把检出率抬到 ~20%（代价约 20 s）；根治后同形状压测 0/500。
pf_bad=0
for i in 1 2 3 4 5 6 7 8 9 10; do
  o=$(./build/nat_par); [ "$o" = "11519999978" ] || pf_bad=$((pf_bad+1))
done
[ $pf_bad -eq 0 ] && ok "parfor 10 连跑结果全对（竞态哨兵）" \
  || bad "parfor 10 连跑 $pf_bad 次结果错（pid 登记竞态复发？）"

echo "[4b] 两连 parfor 归约（v4.269 fork 窗口 / 分叉 ⑫）"
# 修前这条路径**每次必错**：opt_schedule（最后一个 pass，按关键路径高度重排）
# 把前一个 parfor 的归约合并链调度进后一个 parfor 的 clone→父子分流 jz 之间；
# clone 返回两次、子线程继承父线程 rbp，于是子线程把父线程的 RMW 又执行一遍
# → 第一个归约翻倍（132 = 2×66），不崩不报错。修法见 v4.269 CHANGELOG。
$NAT build tests/selfhost/s88_parfor_twice.qma -o build/nat_s88 >/dev/null 2>&1
out=$(./build/nat_s88 2>&1); rc=$?
[ $rc -eq 0 ] && ok "退出码 0（assert 全过）" || bad "退出码 $rc（$out）"
[ "$out" = "s88 parfor_twice ok" ] && ok "两连/三连/区间缩小/spawn+赋值 归约全对" \
  || bad "输出 [$out]"
# 连跑 3 次：修前是"每次必错"，但 fork 窗口本质是竞态，防止将来某次调度
# 恰好没把指令搬进窗口而偶然判绿。
s88_bad=0
for i in 1 2 3; do
  o=$(./build/nat_s88 2>&1); [ "$o" = "s88 parfor_twice ok" ] || s88_bad=$((s88_bad+1))
done
[ $s88_bad -eq 0 ] && ok "两连 parfor 3 连跑全对（fork 窗口哨兵）" \
  || bad "两连 parfor 3 连跑 $s88_bad 次错（fork 窗口被撑开？见 v4.269）"

echo "[5] 单核降级（tests/single_core/Quelmara.toml: multicore=false）"
cp examples/parfor_sum.qma tests/single_core/
$NAT build tests/single_core/parfor_sum.qma -o build/nat_par_1c >/dev/null 2>&1
out=$(timeout 120 ./build/nat_par_1c); rc=$?
[ $rc -eq 0 ] && ok "串行降级退出码 0" || bad "退出码 $rc"
[ "$out" = "11519999978" ] && ok "语义等价（结果不变）" || bad "输出 [$out]"

echo "[6] 静态裸 ELF（无 libc / 无解释器）"
if command -v readelf >/dev/null 2>&1; then
  readelf -l build/nat_fib 2>/dev/null | grep -q INTERP && bad "存在 PT_INTERP（动态链接）" || ok "无 PT_INTERP（自包含机器码）"
else
  head -c 4 build/nat_fib | grep -q ELF && ok "ELF 头有效" || bad "非 ELF"
fi

echo "[7] AArch64 发射器（自研模拟器执行级验证）"
for t in tests/t1.qma tests/dbg.qma; do
  n=$(basename $t .qma)
  $NAT2 build $t -o build/${n}_a64 >/dev/null 2>&1
  out=$(timeout 300 python3 tests/a64_emu.py build/${n}_a64 2>/dev/null)
  case $n in
    t1)  [ "$out" = "1" ]  && ok "a64 t1 => 1" || bad "a64 t1 [$out]";;
    dbg) [ "$out" = "18" ] && ok "a64 dbg => 18" || bad "a64 dbg [$out]";;
  esac
done
$NAT2 build examples/fib.qma -o build/fib_a64 >/dev/null 2>&1
out=$(timeout 600 python3 tests/a64_emu.py build/fib_a64 2>/dev/null)
[ "$out" = "75025" ] && ok "a64 fib(25) => 75025" || bad "a64 fib [$out]"
$NAT2 build tests/divmod.qma -o build/divmod_a64 >/dev/null 2>&1
timeout 600 python3 tests/a64_emu.py build/divmod_a64 > build/.dn64 2>/dev/null
diff build/.dc build/.dn64 >/dev/null && ok "a64 divmod 160 行与 x86/C 后端全等" || bad "a64 divmod 不一致"

# v1.86：atomic 内建在 A64 上走 LDAXR/STLXR（LL-SC 重试），
# 与 x86 的 lock xadd/cmpxchg 共用同一份用例（t97）。模拟器里独占监视器
# 恒成功，但状态字与重试分支是被真实执行过的。
$NAT2 build tests/t97_a64atomic.qma -o build/t97_a64 >/dev/null 2>&1
out=$(timeout 600 python3 tests/a64_emu.py build/t97_a64 2>/dev/null)
[ "$out" = "a64 atomic ok" ] && ok "a64 t97 atomic（LL-SC）=> a64 atomic ok" \
  || bad "a64 t97 atomic [$out]"
# v1.86：std/sync 在 A64 上也要能跑（解锁走 STLR、栈锁走 LDAR/STLR）
$NAT2 build tests/t122_syncport.qma -o build/t122_a64 >/dev/null 2>&1
out=$(timeout 600 python3 tests/a64_emu.py build/t122_a64 2>/dev/null)
[ "$out" = "sync port ok" ] && ok "a64 t122 std/sync => sync port ok" \
  || bad "a64 t122 std/sync [$out]"
# v3.18：用户可调的 syscall 内建（Linux 专属；Windows 上编译期 fail-fast）
# 两个后端各验一次：x86-64 直接跑，A64 走模拟器。
# 模拟器把未实现的调用号统一返回 -ENOSYS（与真实内核同语义），
# 所以 [3] 那组"非法编号必须返回负值"在两边都能过。
$NAT build tests/t171_syscall.qma -o build/t171_nat >/dev/null 2>&1
# 夹具会先打印 "syscall write ok"（那是 [2] 的 write 输出），末行才是结论
out=$(timeout 300 build/t171_nat 2>/dev/null | tail -1)
[ "$out" = "syscall ok" ] && ok "t171 syscall（x86-64）=> syscall ok" \
  || bad "t171 syscall x86-64 [$out]"
$NAT2 build tests/t171_syscall.qma -o build/t171_a64 >/dev/null 2>&1
out=$(timeout 600 python3 tests/a64_emu.py build/t171_a64 2>/dev/null | tail -1)
[ "$out" = "syscall ok" ] && ok "a64 t171 syscall => syscall ok" \
  || bad "a64 t171 syscall [$out]"
# v3.19：Linux 的 futex park（std/park_linux），与 Windows 的 WaitOnAddress 配对。
# **只接 x86-64**：AArch64 没有 spawn（`spawn 目前仅支持 x86_64 后端`），
# 而 park 的验证必须有第二个线程来唤醒。这不是遗漏，是能力边界。
$NAT build tests/t172_park_linux.qma -o build/t172_nat >/dev/null 2>&1
out=$(timeout 300 build/t172_nat 2>/dev/null | tail -1)
[ "$out" = "park linux ok" ] && ok "t172 futex park（x86-64）=> park linux ok" \
  || bad "t172 futex park [$out]"

echo "[8] 语言 v0.2：break/continue + struct（双后端交叉验证）"
for t in tests/t8.qma tests/t9.qma tests/t10.qma tests/t11.qma; do
  n=$(basename $t .qma)
  $NAT run $t 2>/dev/null | grep -v '^\[qlm' > build/.x.$n; rc=${PIPESTATUS[0]}
  $CBE run $t 2>/dev/null | grep -v '^\[qlm' > build/.y.$n
  [ $rc -eq 0 ] && ok "$n 退出码 0" || bad "$n 退出码 $rc"
  diff build/.x.$n build/.y.$n >/dev/null && ok "$n 双后端输出全等" || bad "$n 双后端不一致"
done

echo "[9] v0.2 新示例（游戏/算法/工程/多核，含 assert 自校验）"
for t in examples/game_loop.qma examples/collatz.qma examples/inventory.qma examples/prime_parallel.qma examples/traffic_light.qma; do
  n=$(basename $t .qma)
  $NAT run $t >/dev/null 2>&1 && ok "native $n 自校验通过" || bad "native $n 失败"
  $CBE run $t >/dev/null 2>&1 && ok "C 后端 $n 自校验通过" || bad "C 后端 $n 失败"
done

echo "[10] AArch64：struct 帧槽 frameaddr（模拟器执行级验证）"
for t in tests/t9.qma tests/t11.qma; do
  n=$(basename $t .qma)
  $NAT2 build $t -o build/${n}_a64 >/dev/null 2>&1
  timeout 600 python3 tests/a64_emu.py build/${n}_a64 > build/.a64.$n 2>/dev/null
  diff build/.x.$n build/.a64.$n >/dev/null 2>/dev/null \
    && ok "a64 $n 与 x86 输出全等" || bad "a64 $n 不一致"
done

echo "[11] v0.4：spawn/join 任务并行 + arena 帧级回收"
$NAT build tests/t13_spawn.qma -o build/nat_spawn >/dev/null 2>&1
out=$(./build/nat_spawn); rc=$?
[ $rc -eq 0 ] && ok "spawn 退出码 0" || bad "spawn 退出码 $rc"
[ "$out" = "$(printf '6765\n81\n110\nspawn ok')" ] && ok "spawn 结果正确（fib/square/void 任务）" || bad "spawn 输出 [$out]"
$CBE run tests/t13_spawn.qma 2>/dev/null | grep -v '^\[qlm' > build/.spawn_c
[ "$out" = "$(cat build/.spawn_c)" ] && ok "spawn 自研后端 == C 后端" || bad "spawn 双后端不一致"

cp tests/t13_spawn.qma tests/single_core/
$NAT build tests/single_core/t13_spawn.qma -o build/nat_spawn_1c >/dev/null 2>&1
out1=$(./build/nat_spawn_1c); rc=$?
[ $rc -eq 0 ] && [ "$out1" = "$out" ] && ok "spawn 单核降级结果不变" || bad "spawn 单核降级 rc=$rc [$out1]"

$NAT build tests/arena_lowheap/arena.qma -o build/nat_arena >/dev/null 2>&1
out=$(./build/nat_arena); rc=$?
[ $rc -eq 0 ] && ok "arena：1MB 上限下 4MB 分配量跑完（回收生效）" || bad "arena rc=$rc [$out]"
[ "$out" = "$(printf 'arena ok\n200000')" ] && ok "arena 输出正确" || bad "arena 输出 [$out]"

$NAT build tests/arena_lowheap/no_arena.qma -o build/nat_noarena >/dev/null 2>&1
./build/nat_noarena >/dev/null 2>&1; rc=$?
[ $rc -ne 0 ] && ok "无 arena 时 1MB 堆上限 fail-fast" || bad "无 arena 竟然没有 OOM"

$NAT build tests/t15_chan.qma -o build/nat_chan >/dev/null 2>&1
out=$(timeout 120 ./build/nat_chan); rc=$?
[ $rc -eq 0 ] && ok "chan 退出码 0" || bad "chan 退出码 $rc"
[ "$out" = "$(printf '749500\nchan ok')" ] && ok "chan 多生产者 + FIFO 正确" || bad "chan 输出 [$out]"
$CBE run tests/t15_chan.qma 2>/dev/null | grep -v '^\[qlm' > build/.chan_c
[ "$out" = "$(cat build/.chan_c)" ] && ok "chan 自研后端 == C 后端" || bad "chan 双后端不一致"

$NAT build tests/single_core/t15_chan_seq.qma -o build/nat_chan_seq >/dev/null 2>&1
out=$(timeout 60 ./build/nat_chan_seq); rc=$?
[ $rc -eq 0 ] && [ "$out" = "chan seq ok" ] && ok "chan 单核降级 FIFO 正确" || bad "chan 单核降级 rc=$rc [$out]"

$NAT build tests/t16_arrays.qma -o build/nat_arrays >/dev/null 2>&1
out=$(timeout 60 ./build/nat_arrays); rc=$?
[ $rc -eq 0 ] && ok "数组退出码 0" || bad "数组退出码 $rc"
[ "$out" = "$(printf '33\narrays ok')" ] && ok "数组：len/读写/复合赋值/值拷贝/循环求和正确" || bad "数组输出 [$out]"
$CBE run tests/t16_arrays.qma 2>/dev/null | grep -v '^\[qlm' > build/.arr_c
[ "$out" = "$(cat build/.arr_c)" ] && ok "数组自研后端 == C 后端" || bad "数组双后端不一致"

$NAT build tests/array_bounds.qma -o build/nat_ab >/dev/null 2>&1
timeout 30 ./build/nat_ab >/dev/null 2>&1; rc=$?
[ $rc -ne 0 ] && ok "数组越界 fail-fast（退出码非 0）" || bad "数组越界未失败"

echo "[12] Result 枚举错误传播（?）"
$NAT run tests/t17_result.qma >/dev/null 2>&1 && ok "native Result/ ? 传播正确" || bad "native Result/ ? 失败"
$CBE run tests/t17_result.qma >/dev/null 2>&1 && ok "C Result/ ? 传播正确" || bad "C Result/ ? 失败"

echo "[13] option[T] 单态化 + match 解构"
$NAT run tests/t19_option.qma >/dev/null 2>&1 && ok "native option 构造/match 正确" || bad "native option 失败"
$CBE run tests/t19_option.qma >/dev/null 2>&1 && ok "C option 构造/match 正确" || bad "C option 失败"

echo "[14] result[T,E] 单态化 + ? 传播 + match 解构"
$NAT run tests/t20_result_generic.qma >/dev/null 2>&1 && ok "native result[T,E] 构造/?/match 正确" || bad "native result[T,E] 失败"
$CBE run tests/t20_result_generic.qma >/dev/null 2>&1 && ok "C result[T,E] 构造/?/match 正确" || bad "C result[T,E] 失败"
$NAT run tests/t20_result_generic.qma 2>/dev/null | grep -v '^\[qlm' > build/.res20_n
$CBE run tests/t20_result_generic.qma 2>/dev/null | grep -v '^\[qlm' > build/.res20_c
diff build/.res20_n build/.res20_c >/dev/null && ok "result[T,E] 自研后端 == C 后端" || bad "result[T,E] 双后端不一致"

echo "[15] 切片 []T（{ptr,len} 两字零拷贝视图 + 聚合 ABI）"
$NAT run tests/t21_slice.qma >/dev/null 2>&1 && ok "native 切片 构造/索引/传参/返回正确" || bad "native 切片 失败"
$CBE run tests/t21_slice.qma >/dev/null 2>&1 && ok "C 切片 构造/索引/传参/返回正确" || bad "C 切片 失败"
$NAT run tests/t21_slice.qma 2>/dev/null | grep -v '^\[qlm' > build/.sli21_n
$CBE run tests/t21_slice.qma 2>/dev/null | grep -v '^\[qlm' > build/.sli21_c
diff build/.sli21_n build/.sli21_c >/dev/null && ok "切片 自研后端 == C 后端" || bad "切片 双后端不一致"
$NAT build tests/slice_bounds.qma -o build/nat_sb >/dev/null 2>&1
timeout 30 ./build/nat_sb >/dev/null 2>&1; rc=$?
[ $rc -ne 0 ] && ok "切片越界 fail-fast（动态长度检查）" || bad "切片越界未失败"

echo "[16] map[K]V（开放寻址 + 线性探测 + 墓碑 + 扩容）"
$NAT run tests/t22_map.qma >/dev/null 2>&1 && ok "native map set/get/has/del/扩容/墓碑正确" || bad "native map 失败"
$CBE run tests/t22_map.qma >/dev/null 2>&1 && ok "C map set/get/has/del/扩容/墓碑正确" || bad "C map 失败"
$NAT run tests/t22_map.qma 2>/dev/null | grep -v '^\[qlm' > build/.map22_n
$CBE run tests/t22_map.qma 2>/dev/null | grep -v '^\[qlm' > build/.map22_c
diff build/.map22_n build/.map22_c >/dev/null && ok "map 自研后端 == C 后端" || bad "map 双链不一致"
$NAT build tests/map_bounds.qma -o build/nat_mb >/dev/null 2>&1
timeout 30 ./build/nat_mb >/dev/null 2>&1; rc=$?
[ $rc -ne 0 ] && ok "map get 缺失键 fail-fast（退出码非 0）" || bad "map get 缺失键未失败"
$CBE build tests/map_bounds.qma --cc >/dev/null 2>&1; mv build/map_bounds build/c_mb 2>/dev/null
timeout 30 ./build/c_mb >/dev/null 2>&1; rc=$?
[ $rc -ne 0 ] && ok "C 侧 map get 缺失键 fail-fast" || bad "C 侧 map get 缺失键未失败"

echo "[17] 浮点 f64/f32（运算/比较/转换/格式化，双链一致）"
$NAT run tests/t23_float.qma >/dev/null 2>&1 && ok "native 浮点 运算/比较/转换/格式化正确" || bad "native 浮点 失败"
$CBE run tests/t23_float.qma >/dev/null 2>&1 && ok "C 浮点 运算/比较/转换/格式化正确" || bad "C 浮点 失败"
$NAT run tests/t23_float.qma 2>/dev/null | grep -v '^\[qlm' > build/.flt23_n
$CBE run tests/t23_float.qma 2>/dev/null | grep -v '^\[qlm' > build/.flt23_c
diff build/.flt23_n build/.flt23_c >/dev/null && ok "浮点 自研后端 == C 后端" || bad "浮点 双链不一致"

echo "[18] h.join() 方法式语法（脱糖为内置 join）"
$NAT run tests/t24_join_method.qma >/dev/null 2>&1 && ok "native h.join() 方法式 join 正确" || bad "native h.join() 失败"
$CBE run tests/t24_join_method.qma >/dev/null 2>&1 && ok "C h.join() 方法式 join 正确" || bad "C h.join() 失败"
$NAT run tests/t24_join_method.qma 2>/dev/null | grep -v '^\[qlm' > build/.jm24_n
$CBE run tests/t24_join_method.qma 2>/dev/null | grep -v '^\[qlm' > build/.jm24_c
diff build/.jm24_n build/.jm24_c >/dev/null && ok "join 方法式 自研后端 == C 后端" || bad "join 方法式 双链不一致"

echo "[19] chan.close()（v0.11）：排空/零值/fail-fast，双链一致"
$NAT run tests/t25_chan_close.qma >/dev/null 2>&1 && ok "native chan close 排空/零值正确" || bad "native chan close 失败"
$CBE run tests/t25_chan_close.qma >/dev/null 2>&1 && ok "C chan close 排空/零值正确" || bad "C chan close 失败"
$NAT run tests/t25_chan_close.qma 2>/dev/null | grep -v '^\[qlm' > build/.cc25_n
$CBE run tests/t25_chan_close.qma 2>/dev/null | grep -v '^\[qlm' > build/.cc25_c
diff build/.cc25_n build/.cc25_c >/dev/null && ok "chan close 自研后端 == C 后端" || bad "chan close 双链不一致"
$NAT build tests/chan_close_fail.qma -o build/nat_ccf >/dev/null 2>&1
timeout 30 ./build/nat_ccf >/dev/null 2>&1; rc=$?
[ $rc -ne 0 ] && ok "close 后 send fail-fast（退出码非 0）" || bad "close 后 send 未失败"
$NAT build tests/chan_double_close.qma -o build/nat_cdc >/dev/null 2>&1
timeout 30 ./build/nat_cdc >/dev/null 2>&1; rc=$?
[ $rc -ne 0 ] && ok "重复 close fail-fast（退出码非 0）" || bad "重复 close 未失败"
$CBE build tests/chan_close_fail.qma --cc >/dev/null 2>&1; mv build/chan_close_fail build/c_ccf 2>/dev/null
timeout 30 ./build/c_ccf >/dev/null 2>&1; rc=$?
[ $rc -ne 0 ] && ok "C 侧 close 后 send fail-fast" || bad "C 侧 close 后 send 未失败"
$CBE build tests/chan_double_close.qma --cc >/dev/null 2>&1; mv build/chan_double_close build/c_cdc 2>/dev/null
timeout 30 ./build/c_cdc >/dev/null 2>&1; rc=$?
[ $rc -ne 0 ] && ok "C 侧重复 close fail-fast" || bad "C 侧重复 close 未失败"

echo "[20] chan select（v0.11）：轮询/yield、声明序优先、全关闭返回 0"
$NAT run tests/t26_select.qma >/dev/null 2>&1 && ok "native select 各场景正确" || bad "native select 失败"
$CBE run tests/t26_select.qma >/dev/null 2>&1 && ok "C select 各场景正确" || bad "C select 失败"
$NAT run tests/t26_select.qma 2>/dev/null | grep -v '^\[qlm' > build/.sel26_n
$CBE run tests/t26_select.qma 2>/dev/null | grep -v '^\[qlm' > build/.sel26_c
diff build/.sel26_n build/.sel26_c >/dev/null && ok "select 自研后端 == C 后端" || bad "select 双链不一致"

echo "[21] str 长度/字节下标/十进制解析（v0.12）：双链一致"
$NAT run tests/t27_str.qma >/dev/null 2>&1 && ok "native str len/下标正确" || bad "native str len/下标 失败"
$CBE run tests/t27_str.qma >/dev/null 2>&1 && ok "C str len/下标正确" || bad "C str len/下标 失败"
$NAT run tests/t28_toint.qma >/dev/null 2>&1 && ok "native str.to_int 正确（含边界/往返）" || bad "native str.to_int 失败"
$CBE run tests/t28_toint.qma >/dev/null 2>&1 && ok "C str.to_int 正确（含边界/往返）" || bad "C str.to_int 失败"
$NAT run tests/t27_str.qma 2>/dev/null | grep -v '^\[qlm' > build/.str27_n
$CBE run tests/t27_str.qma 2>/dev/null | grep -v '^\[qlm' > build/.str27_c
diff build/.str27_n build/.str27_c >/dev/null && ok "str 自研后端 == C 后端" || bad "str 双链不一致"
$NAT run tests/t28_toint.qma 2>/dev/null | grep -v '^\[qlm' > build/.tint28_n
$CBE run tests/t28_toint.qma 2>/dev/null | grep -v '^\[qlm' > build/.tint28_c
diff build/.tint28_n build/.tint28_c >/dev/null && ok "to_int 自研后端 == C 后端" || bad "to_int 双链不一致"
$NAT build tests/str_bounds.qma -o build/nat_sb >/dev/null 2>&1
timeout 30 ./build/nat_sb >/dev/null 2>&1; rc=$?
[ $rc -ne 0 ] && ok "str 越界 fail-fast（退出码非 0）" || bad "str 越界未失败"
$CBE build tests/str_bounds.qma --cc >/dev/null 2>&1; mv build/str_bounds build/c_sb 2>/dev/null
timeout 30 ./build/c_sb >/dev/null 2>&1; rc=$?
[ $rc -ne 0 ] && ok "C 侧 str 越界 fail-fast" || bad "C 侧 str 越界未失败"

# AArch64 发射层：同一份夹具走自研模拟器，验证 load8/neg/jcc 这几个新用到的指令
for t in tests/t27_str.qma tests/t28_toint.qma; do
  n=$(basename $t .qma)
  $NAT2 build $t -o build/${n}_a64 >/dev/null 2>&1 \
    && ok "a64 $n 编译通过" || bad "a64 $n 编译失败"
  timeout 600 python3 tests/a64_emu.py build/${n}_a64 > build/.a64str.$n 2>/dev/null
  $NAT run $t 2>/dev/null | grep -v '^\[qlm' > build/.natstr.$n
  diff build/.natstr.$n build/.a64str.$n >/dev/null \
    && ok "a64 $n 与 x86 输出全等" || bad "a64 $n 与 x86 不一致"
done
$NAT2 build tests/str_bounds.qma -o build/sb_a64 >/dev/null 2>&1
timeout 120 python3 tests/a64_emu.py build/sb_a64 >/dev/null 2>&1; rc=$?
[ $rc -ne 0 ] && ok "a64 str 越界 fail-fast" || bad "a64 str 越界未失败"

echo "[22] @extern(\"C\")：自研后端必须明确拒绝（不静默产出坏二进制）"
if $NAT build tests/extern_decl.qma -o build/nat_ext 2>build/.ext_err; then
  bad "@extern 在自研后端竟然编译通过"
else
  grep -q '@extern' build/.ext_err && ok "@extern 自研后端给出明确诊断" \
      || bad "@extern 诊断内容不符：$(head -1 build/.ext_err)"
fi

echo "[23] args() 在自研后端（Linux/AArch64 入口口径，v2.90）"
# v2.89 及以前这条**只在 Windows 上被覆盖**（run_win_tests.py 带三个参数跑
# t29_args.qma），Linux/AArch64 的 lower_args 走的是另一条路径，于是
# "双重偏移"这个 bug 活了整整一年：args() 少一个参数、args()[0] 越界读。
# 下面三条把 Linux 侧口径钉死：个数 / 顺序 / 首元素，以及零参数不静默。
$NAT build tests/t29_args.qma -o build/nat_args >/dev/null 2>&1
out=$(./build/nat_args alpha beta "two words" 2>&1); rc=$?
[ $rc -eq 0 ] && ok "args 退出码 0（无越界 SIGSEGV）" || bad "args 退出码 $rc"
[ "$out" = "$(printf '3\nalpha\nbeta\ntwo words\nalpha')" ] \
  && ok "args 个数/顺序/首元素正确（3 个参数，不含程序名）" || bad "args 输出 [$out]"
# 零参数：夹具里 assert(len(a)==3) 必须失败，且 arg(0) 越界 fail-fast 而不是读到垃圾
timeout 30 ./build/nat_args 2>/dev/null >/dev/null; rc=$?
[ $rc -ne 0 ] && ok "args 零参数 fail-fast（不静默返回垃圾）" || bad "args 零参数未失败"

echo "[24] POSIX 原生 socket（v2.92）：listen/accept/send/recv/connect 全链路"
# v2.91 及以前 `tcp_connect` 的**派发**里有一句无条件的 windows 检查，
# Linux 上一编 `import std.net` 就死在 "无法发射指令 ('winapi', … 'WSAStartup')"；
# 运行库那边 `__tcp_connect` 之前还用 `return` 提前退出了整个运行库生成。
# 下面把服务端（listen/accept）与客户端（connect）都跑一遍真连接。
$NAT build tests/net_echo_linux.qma -o build/net_echo_linux >/dev/null 2>&1 \
  && ok "POSIX 网络：echo 服务端编译通过" || bad "POSIX 网络：echo 服务端编译失败"
if [ -x build/net_echo_linux ]; then
  (./build/net_echo_linux > build/.netecho.out 2>&1 &)
  sleep 0.6
  python3 - <<'PYEOF'
import socket, sys, threading
res = []
def cli(i):
    try:
        s = socket.create_connection(("127.0.0.1", 19559), timeout=3)
        m = f"posix-{i}\n".encode()
        s.sendall(m)
        d = s.recv(64)
        res.append(d == m)
        s.close()
    except Exception:
        res.append(False)
ts = [threading.Thread(target=cli, args=(i,)) for i in range(3)]
[t.start() for t in ts]
[t.join() for t in ts]
sys.exit(0 if len(res) == 3 and all(res) else 1)
PYEOF
  [ $? -eq 0 ] && ok "POSIX 网络：3 连接 echo 全部正确（raw syscall）" \
               || bad "POSIX 网络：echo 回显失败"
  pkill -f net_echo_linux 2>/dev/null
fi

$NAT build tests/net_connect_linux.qma -o build/net_connect_linux >/dev/null 2>&1 \
  && ok "POSIX 网络：客户端编译通过" || bad "POSIX 网络：客户端编译失败"
if [ -x build/net_connect_linux ]; then
  python3 - >/dev/null 2>&1 <<'PYEOF' &
import socket
s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind(("127.0.0.1", 19560)); s.listen(1)
c, _ = s.accept()
d = c.recv(64)
c.sendall(b"pong:" + d)
c.close(); s.close()
PYEOF
  SRVPID=$!
  sleep 0.7
  out=$(timeout 30 ./build/net_connect_linux 2>&1); rc=$?
  wait $SRVPID 2>/dev/null
  [ $rc -eq 0 ] && ok "POSIX 网络：connect 退出码 0" || bad "POSIX 网络：connect rc=$rc"
  echo "$out" | grep -q "pong:ping-from-quelmara" \
    && ok "POSIX 网络：connect 收发明文正确" || bad "POSIX 网络：connect 输出 [$out]"
fi

echo "[25] chunked 解码 std/http_chunk（v2.95）：执行级自校验"
# std/http_chunk 是纯内存模块（不碰 socket），所以这份夹具在 native 上
# 能真跑到 assert 全过——Linux CI 第一次覆盖 chunked 语义；win 侧由
# run_win_tests.py 的 case_selfcheck 执行同一份夹具。
$NAT build tests/t158_chunk.qma -o build/nat_chunk >/dev/null 2>&1 \
  && ok "chunked：native 编译通过" || bad "chunked：native 编译失败"
out=$(timeout 60 ./build/nat_chunk 2>&1); rc=$?
[ $rc -eq 0 ] && [ "$out" = "chunk ok" ] \
  && ok "chunked：夹具自校验全过（两块/ext/trailer/分片/病态 -1/-2）" \
  || bad "chunked 执行 rc=$rc [$out]"

echo "[26] 内置根证书库 std/x509roots（v2.97）：真实链验到表内锚"
# 纯内存 + 纯计算（不联网）：锚按主题 DN 配对；两条 2026-10-28 抓的真实公网链
# （pypi.org / www.apple.com，全程 sha256-RSA）经 x509_verify_stored 验到表内锚；
# 篡改叶证书拒绝；12 根中当前栈（v2.99 起含 P-384 与 RSA-SHA384）可自验的 11 个计数。
# 夹具时间冻结在四条证书公共有效期内——测的是路径构造与密码学闭合。
$NAT build tests/t159_roots.qma -o build/nat_roots >/dev/null 2>&1 \
  && ok "根库：native 编译通过" || bad "根库：native 编译失败"
out=$(timeout 120 ./build/nat_roots 2>&1); rc=$?
[ $rc -eq 0 ] && [ "$out" = "$(printf 'selfcheck pass=11\nroots ok')" ] \
  && ok "根库：两链验证 + 负向 + 自检计数全过" \
  || bad "根库执行 rc=$rc [$out]"

echo "[27] ECDSA P-384 验签 + 真实 P-384 链（v2.99）"
# t160：Python 纯 bigint 独立算出的自洽向量（两侧走完全不同的代码路径），
#       含 6 类负向（篡改 hash/r/s/公钥、r=0、s=0）。
# t161：2026-10-28 抓的真实链——deno.com 三层（YE2/Root YE 是 P-384，
#       叶证书是 P-256 密钥 + SHA-384 摘要）与 cloudflare（P-256 + SHA-384）。
#       两条链都用链尾自签根做锚，含"缺中间证书"与域名不符负向。
$NAT build tests/t160_p384.qma -o build/nat_p384 >/dev/null 2>&1 \
  && ok "P-384：native 编译通过" || bad "P-384：native 编译失败"
out=$(timeout 180 ./build/nat_p384 2>&1); rc=$?
[ $rc -eq 0 ] && [ "$out" = "p384 ok" ] \
  && ok "P-384：验签 + 6 类负向全过" || bad "P-384 执行 rc=$rc [$out]"

$NAT build tests/t161_p384chain.qma -o build/nat_p384c >/dev/null 2>&1 \
  && ok "P-384 链：native 编译通过" || bad "P-384 链：native 编译失败"
out=$(timeout 180 ./build/nat_p384c 2>&1); rc=$?
[ $rc -eq 0 ] && [ "$out" = "p384chain ok" ] \
  && ok "P-384 链：deno/cloudflare 两链验到自签根 + 负向全过" \
  || bad "P-384 链执行 rc=$rc [$out]"

# v3.06：TCP 批量收发（recv_all / recv_all_max / recv_exact）真实 socket 4 场景。
# 需要本机 loopback 与 spawn；沙箱拦 socket 时记 SKIP 而不是红。
$NAT build tests/t163_recvbatch.qma -o build/nat_recvbatch >/dev/null 2>&1 \
  && ok "TCP 批量收发：native 编译通过" || bad "TCP 批量收发：native 编译失败"
out=$(timeout 60 ./build/nat_recvbatch 2>&1); rc=$?
[ $rc -eq 0 ] && [ "$out" = "recv batch ok" ] \
  && ok "TCP 批量收发：recv_all/recv_all_max/recv_exact 4 场景全过" \
  || bad "TCP 批量收发 rc=$rc [$out]"

# v3.07：TCP 批量发送（send_all 短写循环 + str_ptr 零拷贝）。
# 4 MB 负载是关键回归：第一版用 substr 切尾巴，O(n^2) 堆爆 512 MB 上限。
$NAT build tests/t164_sendall.qma -o build/nat_sendall >/dev/null 2>&1 \
  && ok "TCP 批量发送：native 编译通过" || bad "TCP 批量发送：native 编译失败"
out=$(timeout 120 ./build/nat_sendall 2>&1); rc=$?
# worker 线程会先 print 两个数字（小负载字节数 / 4MB 字节数），
# 所以断言用"最后一行"，不是整段输出。
last=$(printf '%s\n' "$out" | tail -1)
[ $rc -eq 0 ] && [ "$last" = "send batch ok" ] \
  && ok "TCP 批量发送：send_all 4MB 零拷贝 + str_ptr 语义全过" \
  || bad "TCP 批量发送 rc=$rc [$out]"

# v3.08：TCP 批量接收的超时保护（recv_all_to / recv_exact_to）。
# 关键回归：对端发部分数据但保持连接（不 FIN）时，无超时的 recv_all 会
# 永久阻塞（实测 12s 未返回，退出码 124）；带超时的变体必须按时返回。
$NAT build tests/t165_recvtimeout.qma -o build/nat_recvto >/dev/null 2>&1 \
  && ok "TCP 接收超时：native 编译通过" || bad "TCP 接收超时：native 编译失败"
out=$(timeout 90 ./build/nat_recvto 2>&1); rc=$?
last=$(printf '%s\n' "$out" | tail -1)
[ $rc -eq 0 ] && [ "$last" = "recv timeout ok" ] \
  && ok "TCP 接收超时：recv_all_to/recv_exact_to 3 场景全过" \
  || bad "TCP 接收超时 rc=$rc [$out]"

# v3.09：批量接收的累积方式（O(n²) -> O(n)）。
# 关键回归：4 MB 按 4 KB 分块收，旧实现每轮 `out = out + part` 累计复制约
# 2 GB，撞 512 MB 堆上限（实测 heap_limit_mb exceeded）；新实现走缓冲区，
# 总拷贝 O(n)。t166 同时覆盖 recv_all / recv_all_max 截断 / 带超时路径。
$NAT build tests/t166_recvbulk.qma -o build/nat_recvbulk >/dev/null 2>&1 \
  && ok "TCP 批量接收：native 编译通过" || bad "TCP 批量接收：native 编译失败"
out=$(timeout 180 ./build/nat_recvbulk 2>&1); rc=$?
last=$(printf '%s\n' "$out" | tail -1)
[ $rc -eq 0 ] && [ "$last" = "recv bulk ok" ] \
  && ok "TCP 批量接收：4MB/4KB 分块 + 截断 + 超时 5 场景全过" \
  || bad "TCP 批量接收 rc=$rc [$out]"

# v3.10：发送侧超时（send_all_to / send_to / tcp_send_n_to）。
# 关键回归：对端不读、窗口填满后阻塞 send() 永不返回（实测 12s 不返回，
# 退出码 124）。注意实现**不是** SO_SNDTIMEO（Win32 上无效），而是
# 「先 select/poll 等可写、再 send」——所以耗时断言同时钉住了那条路径。
$NAT build tests/t167_sendtimeout.qma -o build/nat_sendto >/dev/null 2>&1 \
  && ok "TCP 发送超时：native 编译通过" || bad "TCP 发送超时：native 编译失败"
out=$(timeout 120 ./build/nat_sendto 2>&1); rc=$?
last=$(printf '%s\n' "$out" | tail -1)
[ $rc -eq 0 ] && [ "$last" = "send timeout ok" ] \
  && ok "TCP 发送超时：零窗口短写 + send_to 返回 0 + 正常路径 4 组全过" \
  || bad "TCP 发送超时 rc=$rc [$out]"

# v4.232：`syscall()` 内建（qlmc 侧新增，Linux 裸系统调用）
#
# 判据是**逐行比对**：getpid>0、write 返回 3、不存在的路径返回负数、
# 参数顺序正确（write 的 fd 不被 len 覆盖）。任何一条错都会让输出与
# 期望不符 —— 比"rc=0 就算过"严格得多，因为 syscall 出错时进程不会崩，
# 只是返回一个负数。
$NAT build tests/selfhost/s50_syscall.qma -o build/nat_syscall >/dev/null 2>&1 \
  && ok "syscall 内建：native 编译通过" || bad "syscall 内建：native 编译失败"
out=$(timeout 60 ./build/nat_syscall 2>&1); rc=$?
want=$(printf '1\nok\n3\n1\nabcdef6')
[ $rc -eq 0 ] && [ "$out" = "$want" ] \
  && ok "syscall 内建：getpid / write / 负数返回 / 参数顺序 4 组全过" \
  || bad "syscall 内建 rc=$rc [$(printf '%s' "$out" | tr '\n' ' ')]"

# v4.233：文件系统内建的 ELF 实现（write_text / fs_mkdir / fs_remove /
# file_exists）。这些以前**只有 PE 实现**，Linux 上一调就 SIGSEGV。
#
# 判据是**逐行比对**：fs 操作失败时进程不崩、只返回负数，所以
# "rc=0 就算过"会让所有失败路径静默通过。
# v4.254：夹具现在**自带清理**（开头 fs_remove 掉自己用到的路径），
# 所以这里不需要外部清场；期望值补上第 10 组 `file_size` 的 4 行。
$NAT build tests/selfhost/s51_fs.qma -o build/nat_fs >/dev/null 2>&1 \
  && ok "文件系统内建：native 编译通过" || bad "文件系统内建：native 编译失败"
out=$(timeout 60 ./build/nat_fs 2>&1); rc=$?
want=$(printf '0\n0\n5\n1\n13\n0\n0\n-1\n0\n9\ntrue\nroundtrip\n0\ntrue\nbc\nabc!\n10\n-1\n0\n-1')
[ $rc -eq 0 ] && [ "$out" = "$want" ] \
  && ok "文件系统内建：mkdir 幂等 / write / 覆盖 / exists / remove / read_text / file_size 20 组全过" \
  || bad "文件系统内建 rc=$rc [$(printf '%s' "$out" | tr '\n' ' ')]"

# v4.235：ELF 侧三个"隐式 PE 依赖"内建（thread_yield / sleep_ms / args）
#
# 这三个以前在 qlmc 的 ELF 后端上**无条件**发 `CALLIAT <Win32 IAT 槽>`，
# 而 ELF 的 IAT 表里没有那些槽 —— Linux 上编译出来的程序一调就 SIGSEGV。
#
# 判据是**逐行比对**且**传固定命令行**：`args()` 的内容依赖参数，
# 所以要钉住「跳过 argv[0]」和「带空格的单个参数不被拆开」两件事。
$NAT build tests/selfhost/s52_rtelf.qma -o build/nat_rtelf >/dev/null 2>&1 \
  && ok "ELF 运行时内建：native 编译通过" || bad "ELF 运行时内建：native 编译失败"
out=$(timeout 60 ./build/nat_rtelf alpha "b c" delta 2>&1); rc=$?
want=$(printf '1\ntrue\ntrue\n2\n3\nalpha\nb c\ndelta\nalpha!\nb\ntrue\ntrue\ntrue\ntrue')
[ $rc -eq 0 ] && [ "$out" = "$want" ] \
  && ok "ELF 运行时内建：thread_yield / sleep_ms / args / wall_ms 15 组全过" \
  || bad "ELF 运行时内建 rc=$rc [$(printf '%s' "$out" | tr '\n' ' ')]"

# v4.239：插值字符串 f"..." 的 qlmc 实现
#
# 这个特性在 stage-0 上从 v1.61 就有，但 qlmc 从来没有实现过 ——
# v4.238 才发现（当时只加了诊断），v4.239 才真正做出来。
#
# 判据是**逐行比对**：int/str/f64/bool 四种渲染、段内表达式、
# {{ }} 转义、空串、多段混排、负数 —— 任何一项错都会让某一行不符。
$NAT build tests/selfhost/s53_interp.qma -o build/nat_interp >/dev/null 2>&1 \
  && ok "插值字符串：native 编译通过" || bad "插值字符串：native 编译失败"
out=$(timeout 60 ./build/nat_interp 2>&1); rc=$?
want=$(printf 'n=42\ns=hi\nv=1.5\nb=true\n84\n43\n{}\n{42}\n\nplain\na42bhic\nneg=-7\n42hi1.5')
[ $rc -eq 0 ] && [ "$out" = "$want" ] \
  && ok "插值字符串：四种类型 / 段内表达式 / 转义 / 混排 13 组全过" \
  || bad "插值字符串 rc=$rc [$(printf '%s' "$out" | tr '\n' ' ')]"

# v4.240：字符串字典序比较（< <= > >=）
#
# `str` 从 v1.66 起满足 Ord（按字节字典序），stage-0 一直支持，qlmc 只认
# `+` 与 `==`/`!=` —— 写 `"abc" < "abd"` 会报错。判据是逐行比对：
# 首个不同字节 / 前缀短的小 / 完全相同 / 空串 / 大小写按字节 六类。
$NAT build tests/selfhost/s54_strcmp.qma -o build/nat_strcmp >/dev/null 2>&1 \
  && ok "字符串比较：native 编译通过" || bad "字符串比较：native 编译失败"
out=$(timeout 60 ./build/nat_strcmp 2>&1); rc=$?
want=$(printf 'true\ntrue\ntrue\ntrue\ntrue\ntrue\ntrue\ntrue\ntrue\ntrue\ntrue\ntrue')
[ $rc -eq 0 ] && [ "$out" = "$want" ] \
  && ok "字符串比较：字典序 / 前缀 / 等长 / 空串 / 大小写 12 组全过" \
  || bad "字符串比较 rc=$rc [$(printf '%s' "$out" | tr '\n' ' ')]"

# v4.241：`print(bool)` 在 ELF 上的寄存器 bug
#
# OP_PRINT 的 bool 分支把值放进 RCX，而 ELF 的 __print_bool 一直读 RAX
# （PE 版读的正是 RCX，所以只有 ELF 错）。RAX 里恰好是 0 的时候看起来
# 完全正常，只有在 bool 之前刚做过"RAX 非零"的操作时才会暴露。
# 本夹具专挑那些路径：函数返回值 / 取字段 / 字符串比较 / map 查询 / 位运算。
$NAT build tests/selfhost/s55_boolprint.qma -o build/nat_boolprint >/dev/null 2>&1 \
  && ok "bool 打印：native 编译通过" || bad "bool 打印：native 编译失败"
out=$(timeout 60 ./build/nat_boolprint 2>&1); rc=$?
want=$(printf 'true\nfalse\ntrue\nfalse\ntrue\nfalse\ntrue\nfalse\ntrue\nfalse\nfalse\ntrue\nfalse')
[ $rc -eq 0 ] && [ "$out" = "$want" ] \
  && ok "bool 打印：函数返回 / 取字段 / 字符串比较 / map / 位运算 13 组全过" \
  || bad "bool 打印 rc=$rc [$(printf '%s' "$out" | tr '\n' ' ')]"

# v4.242：f64 字面量的编译期解析
#
# 旧版 _f64_bits 对"十进制无法精确表示"的字面量返回 -1，退回运行库
# RT_FPARSE，而它是 call [rip+I_STRTOD]（msvcrt 的 strtod）—— ELF 没有
# IAT 表，call [rip+0] 跳到文件头的字符串数据区 → SIGSEGV。
# 分界不是"数值大小"而是"能不能编译期折叠"：1.5 一直正常、0.1 一直崩。
$NAT build tests/selfhost/s56_f64lit.qma -o build/nat_f64lit >/dev/null 2>&1 \
  && ok "f64 字面量：native 编译通过" || bad "f64 字面量：native 编译失败"
out=$(timeout 60 ./build/nat_f64lit 2>&1); rc=$?
want=$(printf '1.5\n0.25\n3.5\n12.75\n0.125\n100\n0.1\n0.2\n0.9\n0.01\n1.1\n2.2\n0.05\n0.3\n7.77\n9.99\n123.456\n55.555\n0.0001\n0.9999\n3.141593\n100000\n10000000000\n1e+20\n0.00001\n0.0025')
[ $rc -eq 0 ] && [ "$out" = "$want" ] \
  && ok "f64 字面量：精确值 / 非精确 / 小数边界 / 大指数 / 负指数 26 组全过" \
  || bad "f64 字面量 rc=$rc [$(printf '%s' "$out" | tr '\n' ' ')]"

# v4.244：parfor 的隐式 `+=` 归约
#
# 02-language.md 写着「归约算子目前只认 +=」，stage-0 也是这么实现的，
# 而 qlmc 之前只认显式的 `reduce x` 子句 —— 同一份源码两边一个编得过、
# 一个编不过。v4.244 让 qlmc 也接受隐式形态。
$NAT build tests/selfhost/s57_parfor.qma -o build/nat_parfor >/dev/null 2>&1 \
  && ok "parfor 归约：native 编译通过" || bad "parfor 归约：native 编译失败"
out=$(timeout 60 ./build/nat_parfor 2>&1); rc=$?
want=$(printf '45\n20\n30\n10\n0\n7')
[ $rc -eq 0 ] && [ "$out" = "$want" ] \
  && ok "parfor 归约：基本 / 体内 let / 复杂表达式 / for / 空区间 / 单元素 6 组全过" \
  || bad "parfor 归约 rc=$rc [$(printf '%s' "$out" | tr '\n' ' ')]"

# v4.245：闭包的块尾表达式返回值
#
# 02-language.md §6.5 写着「-> T 非 void 时块尾表达式即返回值」，而 qlmc
# 的闭包合成只是把 body 挂上去，块尾 S_EXPR 被丢掉、默认 return 0：
#   fn(x: int) -> int { x * 2 }    -> qlmc 返回 0，stage-0 返回 42
$NAT build tests/selfhost/s58_closure.qma -o build/nat_closure >/dev/null 2>&1 \
  && ok "闭包返回值：native 编译通过" || bad "闭包返回值：native 编译失败"
out=$(timeout 60 ./build/nat_closure 2>&1); rc=$?
want=$(printf '42\n42\n31\n7\n40')
[ $rc -eq 0 ] && [ "$out" = "$want" ] \
  && ok "闭包返回值：块尾表达式 / 显式 return / 多语句 / void / 块尾调用 5 组全过" \
  || bad "闭包返回值 rc=$rc [$(printf '%s' "$out" | tr '\n' ' ')]"

# v4.246：`let x: f64 = <int 表达式>` 的类型强制
#
# 声明是 f64、右边整个在 int 域求值时，以前变量的声明类型被覆盖成 int，
# 值算对了但 print 按整数打印位模式（实测 4619567317775286272）。
$NAT build tests/selfhost/s59_f64coerce.qma -o build/nat_f64coerce >/dev/null 2>&1 \
  && ok "f64 强制转换：native 编译通过" || bad "f64 强制转换：native 编译失败"
out=$(timeout 60 ./build/nat_f64coerce 2>&1); rc=$?
want=$(printf '7\n8\n14\n7\n1.5\n3.5\n-7')
[ $rc -eq 0 ] && [ "$out" = "$want" ] \
  && ok "f64 强制转换：变量 / 加法 / 乘法 / 字面量 / 已是 f64 / 运算 / 负数 7 组全过" \
  || bad "f64 强制转换 rc=$rc [$(printf '%s' "$out" | tr '\n' ' ')]"

# v4.247：`assert` 失败的 stderr 格式与退出码
#
# 发现过程：qlmc 的 assert 失败退出码是 139（SIGSEGV），而文档写着「失败 →
# stderr 消息 + 退出码 1」。根因是 RT_DIE 手写机器码里无条件调 Win32
# （GetStdHandle/WriteFile/ExitProcess），没有按 target 分叉。症状极具
# 误导性：**消息能正常打出来**，紧接着才崩。
#
# 判据：本夹具故意让 assert 失败，所以**不能看 rc=0** —— 要查
#   · rc == 1
#   · stderr 逐字节等于 `assert failed: boom` + 换行
#   · stdout 只有 `1`（`print(2)` 不该执行）
$NAT build tests/selfhost/s60_assert.qma -o build/nat_assert >/dev/null 2>&1 \
  && ok "assert 失败：native 编译通过" || bad "assert 失败：native 编译失败"
aout=$(timeout 60 ./build/nat_assert 2>/dev/null); arc=$?
aerr=$(timeout 60 ./build/nat_assert 2>&1 >/dev/null)
awant_err=$(printf 'assert failed: boom')
[ $arc -eq 1 ] && [ "$aout" = "1" ] && [ "$aerr" = "$awant_err" ] \
  && ok "assert 失败：退出码 1 + stderr 格式 + stdout 截断 3 项全过" \
  || bad "assert 失败 rc=$arc out=[$aout] err=[$aerr]"

# v4.248：`to_int` 非法输入的 fail-fast
#
# 两层 bug 叠在一起：① `_gen_str_to_int` 的失败路径无条件发
# `call [rip+I_EXIT]`（ELF 无 IAT → SIGSEGV）；② `RT_EPRINT` 的 ELF 实现
# 早就写好了却从来没被接上（注册处无条件调 PE 版）。
#
# 判据：故意失败，**不能看 rc=0** —— 要查 rc==1 + stderr 格式 + stdout 截断。
$NAT build tests/selfhost/s61_str2int.qma -o build/nat_str2int >/dev/null 2>&1 \
  && ok "to_int 失败：native 编译通过" || bad "to_int 失败：native 编译失败"
sout=$(timeout 60 ./build/nat_str2int 2>/dev/null); src=$?
serr=$(timeout 60 ./build/nat_str2int 2>&1 >/dev/null)
swant=$(printf 'quelmara: str.to_int() invalid decimal input (fail-fast)')
[ $src -eq 1 ] && [ "$sout" = "1" ] && [ "$serr" = "$swant" ] \
  && ok "to_int 失败：退出码 1 + stderr 格式 + stdout 截断 3 项全过" \
  || bad "to_int 失败 rc=$src out=[$sout] err=[$serr]"

# v4.249：`option[T]` / `result[T,E]`
#
# 文档 §6.2 明确列着这两个，但 qlmc 里只有关键字定义、parse 阶段无任何分支
# 处理它们（与 v4.244 的 chan 同类）。本版脱糖成合成具名枚举，复用 enum 通路。
$NAT build tests/selfhost/s62_optres.qma -o build/nat_optres >/dev/null 2>&1 \
  && ok "option/result：native 编译通过" || bad "option/result：native 编译失败"
out=$(timeout 60 ./build/nat_optres 2>&1); rc=$?
want=$(printf '7\n-1\nhi\ntrue\n99\nbad')
[ $rc -eq 0 ] && [ "$out" = "$want" ] \
  && ok "option/result：int/str/bool/none/ok/err 6 组全过" \
  || bad "option/result rc=$rc [$(printf '%s' "$out" | tr '\n' ' ')]"

# v4.250：**字符串 const**（`const S = "..."`）
#
# v3.50 就实现了字符串 const，但一直没有夹具。v4.250 修掉一个由此暴露的真
# bug：`_prescan_consts` 在 `parse` **之前**跑，`const S = "hi"` 会把 "hi"
# 顶到串表下标 0；而 `parse` 开头的保留串占位用 `len(strs) == 0` 判断
# "是不是第一次" —— 此时为假，五个保留串一个都没占位。`SID_TRUE=0` 指向
# 了 "hi"，`SID_FALSE=1` 直接越界，**编译器自己**崩在 vec 越界上。
#
# 判据是逐行比对：字符串 const 能编能跑，且插值串里的 `bool.to_str()`
# 仍拿到真正的 "true"/"false"（SID_TRUE 依赖）。
$NAT build tests/selfhost/s63_strconst.qma -o build/nat_strconst >/dev/null 2>&1 \
  && ok "字符串 const：native 编译通过" || bad "字符串 const：native 编译失败"
out=$(timeout 60 ./build/nat_strconst 2>&1); rc=$?
want=$(printf 'hello\nworld\nhello world\n[hello]\n0\n1\ntrue\nfalse\nb=true\n42\ntrue\nfalse\ntrue\nfalse\nfalse\nt2=false\ntrue\nfalse')
[ $rc -eq 0 ] && [ "$out" = "$want" ] \
  && ok "字符串 const：const / 长度 / 拼接 / 插值 / bool 保留串 18 行全过" \
  || bad "字符串 const rc=$rc [$(printf '%s' "$out" | tr '\n' ' ')]"

# v4.250：四条边界检查的冷路径必须 fail-fast（不是静默退 / 自旋死循环）
#
# v4.42 为省体积把 `_vec_check` 的冷路径改成了 `JMP 自己` 的自旋死循环；
# v4.250 发现它与 native 后端真实分叉（native 打诊断 + exit(1)，qlmc 挂死），
# 且是调试黑洞。本段把**四条**冷路径分别钉住：
#
#   e = 定长数组下标  → "index out of bounds"
#   s = 切片下标      → "index out of bounds"
#   t = str 下标      → "index out of bounds"
#   v = vec 下标      → "vec index out of bounds"
#
# 消息分两条不是啰嗦：native 后端里 vec 下标**降级成 `.get(i)`**
# （qlm_native.py:1706），落进 `__vec_fail`；其余三条走 `__bounds_fail`。
# 合并这两条消息会让逐行差分立刻报 DIVERGE（本夹具第一版就踩到过）。
#
# 判据不能用 `rc=0`：越界本来就该退 1。要逐条查 **rc==1 + stdout 前缀 +
# stderr 全文** —— stdout 前缀证明"跑到越界点之前的那几行确实执行了"。
$NAT build tests/selfhost/s64_boundsfail.qma -o build/nat_boundsfail >/dev/null 2>&1 \
  && ok "边界 fail-fast：native 编译通过" || bad "边界 fail-fast：native 编译失败"
bf_case() {  # $1=模式字母 $2=期望 stdout $3=期望 stderr 标签 $4=说明
  bo=$(timeout 20 ./build/nat_boundsfail "$1" 2>/dev/null); brc=$?
  be=$(timeout 20 ./build/nat_boundsfail "$1" 2>&1 >/dev/null)
  if [ $brc -eq 1 ] && [ "$bo" = "$2" ] && [ "$be" = "$3" ]; then
    ok "边界 fail-fast：$4（rc=1 + stdout + stderr）"
  else
    bad "边界 fail-fast：$4 rc=$brc out=[$bo] err=[$be]"
  fi
}
bf_case e "$(printf '2')" \
  'quelmara: index out of bounds (fail-fast)' '定长数组下标'
bf_case s "$(printf '2')" \
  'quelmara: index out of bounds (fail-fast)' '切片下标'
bf_case t "$(printf '98')" \
  'quelmara: index out of bounds (fail-fast)' 'str 下标'
bf_case v "$(printf '1\n7')" \
  'quelmara: vec index out of bounds (fail-fast)' 'vec 下标'

# v4.251：三处 f64 缺口（常量槽跨函数泄漏 / 一元类型推断 / to_int 方法形式）
#
# ① s66：`_fc_reset` 漏清 `C_F64K_N`，上一个函数的 f64 常量槽登记残留，
#    同一字面量在不同函数里命中旧槽号 → 读到本帧局部变量。**静默错误值**
#    （-1.5 * 2.0 给 -2.25，且是个合法浮点）。夹具让 4 个函数共用同一批
#    字面量；基线在 11 行里错 8 行。
# ② s65：stage-0 的 `.to_int()` 方法形式缺 f64 路径；qlmc 的 int/bool
#    方法形式被拒（文档 §6.2 的方法表把 to_int 列在 int/f64 行）。
#    非浮点接收者恒等返回、不改静态类型（bool.to_int() 仍是 bool）。
$NAT build tests/selfhost/s66_f64const_slot.qma -o build/nat_f64cslot >/dev/null 2>&1 \
  && ok "f64 常量槽隔离：native 编译通过" || bad "f64 常量槽隔离：native 编译失败"
out=$(timeout 60 ./build/nat_f64cslot 2>&1); rc=$?
want=$(printf '%s\n' -3 -4.5 -6 -0.75 0.5 2 0.0625 -0.75 -4.5 -6.75 4)
[ $rc -eq 0 ] && [ "$out" = "$want" ] \
  && ok "f64 常量槽隔离：跨函数同字面量 11 行全过" \
  || bad "f64 常量槽隔离 rc=$rc [$(printf '%s' "$out" | tr '\n' ' ')]"

$NAT build tests/selfhost/s65_f64_toint.qma -o build/nat_f64toint >/dev/null 2>&1 \
  && ok "f64.to_int 方法形式：native 编译通过" || bad "f64.to_int 方法形式：native 编译失败"
out=$(timeout 60 ./build/nat_f64toint 2>&1); rc=$?
want=$(printf '%s\n' 3 -3 -1 -3 -1 true 0 -1000000000000000000 7 7 true 7 10 hit3)
[ $rc -eq 0 ] && [ "$out" = "$want" ] \
  && ok "f64.to_int 方法形式：向零截断 / 一元负号 / int·bool 恒等 14 行全过" \
  || bad "f64.to_int 方法形式 rc=$rc [$(printf '%s' "$out" | tr '\n' ' ')]"

echo "[28] aarch64 *at 系列 syscall ABI（mkdirat/unlinkat/faccessat + ppoll）"
# aarch64 没有 mkdir/unlink/access 独立入口，只有 *at；参数顺序照抄 x86
# 会得到 -EFAULT 且**静默**（fs 内建只把负值当失败，程序不崩）。门禁三层：
# 静态 IR 的 args→x0..x5 顺序、qemu -strace 的真实参数、ppoll 5 参数。
# 无 qemu 时运行期层显式 SKIP（静态层永远跑）。
if python3 tests/at_abi_test.py > build/.at_abi.log 2>&1; then
  ok "aarch64 *at ABI：x0=AT_FDCWD / x1=path / x2=mode + ppoll 5 参数全过"
else
  bad "aarch64 *at ABI（详见 build/.at_abi.log）"
  tail -40 build/.at_abi.log
fi

echo "----------------------------------------"
echo "PASS=$PASS FAIL=$FAIL"
[ $FAIL -eq 0 ]
