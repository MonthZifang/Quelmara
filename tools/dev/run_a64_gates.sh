#!/usr/bin/env bash
# -*- coding: utf-8 -*-
# run_a64_gates.sh —— A64 运行库/指令 + 三端图形 + 统一核心对拍，一条命令复跑
#
# 为什么需要它：v5.55/v5.56 把 A64 从"能编"推到"能跑"（运行库接线、序言/帧槽、
# gfx 三端矩阵、统一核心两侧对拍），这些门禁散在 4 个 tests/*.py 与
# tools/dev/check_ucore_parity.py 里，且各自需要 wine / qemu-aarch64 / Xvfb /
# 交叉 binutils 的不同子集。合并对照时最怕"漏跑一条"和"缺工具时把 SKIP 当
# 绿"。这里把口径固定成一份清单、一份统一摘要。
#
# 跑什么（顺序即清单）：
#   1. a64_mem      python3 tests/a64_mem_test.py --qlmc <qlmc> [--no-qemu]
#   2. a64_arch     python3 tests/a64_arch_test.py --self-test
#                   python3 tests/a64_arch_test.py --qlmc <qlmc>
#   3. a64_prologue python3 tests/a64_fn_prologue_test.py --qlmc <qlmc> [--no-objdump]
#   4. gfx          python3 tests/gfx_test.py            （自己起 Xvfb）
#   5. ucore_parity python3 tools/dev/check_ucore_parity.py --qlmc <ELF 参照>
#   6. a64_str2int  python3 tests/a64_str2int_test.py --qlmc <qlmc> [--no-qemu]
#                   （v5.56 块 5：RT_STR2INT 的 7 个阶段 × x86/qemu 三通道逐字节）
#   7. toml_serial  python3 tests/toml_serial_test.py --qlmc <qlmc>
#                   （v5.56 统一核心 G5：Quelmara.toml [core] 单核 = --serial，
#                    主判据是 strace 的 clone 计数 + 产物逐字节）
#   8. a64_f64      python3 tests/a64_f64_test.py --qlmc <qlmc> [--no-qemu]
#                   （v5.57 A64 块 7：f64 编码/发射/print —— 64 行精确 golden
#                     + 5 条最小夹具，x86 vs qemu 三通道逐字节）
#   9. a64_exec     python3 tests/a64_syscall_gate_test.py --qlmc <qlmc>
#                   python3 tools/dev/a64_exec_sweep.py --qlmc <qlmc> --jobs 4
#                   （v5.61 task-96：A64 内部系统调用号闸 + 执行级全量差分。
#                     sweep 判据：DIFF/TIMEOUT/EXEC_ERR = 0；编译期拒绝（A64_REJECT）
#                     与两侧都编不出（SKIP_BOTH）不是红 —— 详见 docs/reports/A64-EXEC-SWEEP.md）
#  10. a64_bss_align python3 tests/a64_bss_align_test.py --self-test
#                   python3 tests/a64_bss_align_test.py --qlmc <qlmc> [--no-qemu]
#                   （v5.61 task-105：A64 ELF `.bss` 8 字节对齐 —— 「零堆分配 +
#                     static_word + 原子」组合下非对齐 `ldaxr` 会 SIGBUS；判据 =
#                     `.bss` 起点/槽位 8 对齐 + 8 个 residue 变体的 qemu 输出与
#                     x86 逐字节相同。task-105 报告 §6 建议挂进本脚本）
#  11. a64_net       python3 tests/a64_net_test.py --qlmc <qlmc> [--no-qemu]
#                   （v5.62 task-116 / A64-3a：阻塞 socket 族 —— tcp listen/
#                     connect/accept/send/send_n/recv/peer_raw/close 与 udp
#                     open/bind/sendto/recvfrom；自包含 loopback，三端
#                     elf / arm64(qemu) / win(wine) stdout 逐字节。v5.62
#                     A64-3b 起 poll 判据由负控改正控：tcp_send_n_to 必须在
#                     loopback 真发满并被对端收回（只「能编」发现不了 ppoll
#                     的 EFAULT → 静默返回 0）。缺 qemu 时只到编译/容器/正控层 → SKIP）
#  12. a64_epoll     python3 tests/a64_epoll_test.py --qlmc <qlmc> [--no-qemu]
#                   （v5.62 task-123 / A64-3b：epoll/eventfd/timerfd ——
#                     epoll_wait→epoll_pwait（6 参）与 epoll_event 12/4→16/8
#                     两处 ABI 分叉；核心断言是**两条事件同轮返回**且 data
#                     各自正确（步长错一位只测一条事件发现不了）；负控 =
#                     win 目标必须编译期诊断。缺 qemu 时只到编译/容器/负控层 → SKIP）
#
# 判据约定（与 tools/dev/gate_all.py、docs/11-agent-rules.md R4 同口径）：
#   * 退出码 0 = 没有 FAIL；1 = 有 FAIL；2 = 环境不满足（缺编译器/参数错）。
#   * SKIP ≠ PASS：某项因外部工具缺失而无法给出完整判据时记 SKIP —— 不是 PASS，
#     也不冒充 FAIL；摘要里单独计数，退出码不受 SKIP 影响。
#   * 能降级跑的照样跑、真实输出留在日志里（`--no-qemu` / `--no-objdump`），
#     只是不把它记成 PASS。判定规则见 GATE_RULES 注释（主循环前）。
#   * 不改判据、不跳过红项、不修失败 —— 这里只是"如实跑 + 如实汇总"。
#
# 为什么 v5.56 之后又加了两级：块 5（RT_STR2INT）与 G5（配置单核）是新落地
# 的能力，它们的判据此前只在各自的 tests/*.py 里手工跑，统一清单里没有 →
# "漏跑一条"正是这个脚本存在的理由。两级都**不新增判据**，只是接线。
#
# 编译器口径：
#   * `--qlmc` 指定本次门禁的 qlmc（默认 build/qlmc.exe，PE 走 wine、ELF 直接跑）。
#   * 统一核心对拍需要一个**可执行 ELF 参照编译器**。缺 `--qlmc-elf` 时：
#       - build/qlmc.exe 本身是 ELF → 直接当参照；
#       - 是 PE 且有 wine → 用它把 bootstrap/qlmc/qlmc.qma 编成 <workdir>/qlmc_ref
#         （约 4 s，按编译器 md5 缓存，重建用 --rebuild-ref）；
#       - 两者都没有 → 该项 SKIP（不假绿）。
#   * build/ 已被 .gitignore 忽略，产物不进库。
#
# 用法：
#   bash tools/dev/run_a64_gates.sh
#   bash tools/dev/run_a64_gates.sh --qlmc build/qlmc.exe --workdir /tmp/ci
#   bash tools/dev/run_a64_gates.sh --only a64_mem,gfx --verbose
#   bash tools/dev/run_a64_gates.sh --only a64_str2int,toml_serial
#   QLMC_ELF=/tmp/ci/qlmc_ref bash tools/dev/run_a64_gates.sh
#   bash tools/dev/run_a64_gates.sh --list
#
# 产出：<workdir>/logs/<id>.log（每项完整 stdout+stderr）；--summary-out 另存摘要。
#       CI 里若设了 $GITHUB_STEP_SUMMARY，摘要会追加成 Markdown 表格（job summary）。
set -uo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
cd "$ROOT" || exit 2

PYTHON=${PYTHON:-python3}
QLMC="build/qlmc.exe"
WORKDIR=${QUELMARA_GATE_WORKDIR:-/tmp/ci}
QLMC_ELF_OPT=${QLMC_ELF:-}
ONLY=""
TAIL_LINES=20
VERBOSE=0
REBUILD_REF=0
LIST=0
SUMMARY_OUT=""

GATE_IDS=(a64_mem a64_arch a64_prologue gfx ucore_parity a64_str2int toml_serial
          a64_f64 a64_exec a64_bss_align a64_net a64_epoll)
GATE_TITLES=(
  "A64 运行库接线（qemu-aarch64 对拍）"
  "A64 指令/arch 轴（含门禁自测）"
  "A64 序言/尾声（逐字 + objdump + GNU as）"
  "三端图形接口（wine + Xvfb + qemu-aarch64）"
  "统一核心两侧对拍（stage-0 native vs qlmc ELF）"
  "A64 块 5：str.to_int 运行库（x86 vs qemu 三通道）"
  "统一核心 G5：Quelmara.toml [core] 单核（clone + 逐字节）"
  "A64 块 7：f64（编码/发射/print，x86 vs qemu 三通道）"
  "A64 执行级差分（内部 syscall 号分叉 + 420 夹具两格执行对拍）"
  "A64 .bss 8 字节对齐（零堆分配 + static_word + 原子，qemu）"
  "A64 网络 A64-3a：阻塞 socket 族（tcp/udp 三端对拍）"
  "A64 epoll A64-3b：epoll/eventfd/timerfd（布局 12/4→16/8 + epoll_pwait 6 参）"
)
# 每项的命令超时（秒）。超时按 FAIL（标 TIMEOUT），不按 SKIP。
declare -A GATE_TIMEOUTS=(
  [a64_mem]=1200 [a64_arch]=900 [a64_prologue]=900 [gfx]=1800 [ucore_parity]=1800
  [a64_str2int]=900 [toml_serial]=1200 [a64_f64]=900 [a64_exec]=1800
  [a64_bss_align]=900 [a64_net]=900 [a64_epoll]=900
)

usage() {
  cat <<'EOF'
用法：bash tools/dev/run_a64_gates.sh [选项]

  --qlmc PATH        qlmc 可执行文件（默认 build/qlmc.exe；PE 走 wine、ELF 直接跑）
  --qlmc-elf PATH    统一核心对拍用的可执行 ELF 参照编译器（默认自动准备/缓存）
  --workdir DIR      日志与参照编译器目录（默认 /tmp/ci，或 $QUELMARA_GATE_WORKDIR）
  --only ID[,ID]     只跑指定项（便于单点复跑）
  --list             列出清单后退出
  --tail N           失败项打印日志尾部行数（默认 20）
  --summary-out PATH 另存一份纯文本摘要到该路径
  --verbose, -v      逐项实时输出（默认只落日志，失败时打印尾部）
  --rebuild-ref      重建统一核心对拍的 ELF 参照编译器（忽略缓存）
  -h, --help         显示本帮助

清单：a64_mem a64_arch a64_prologue gfx ucore_parity a64_str2int toml_serial
      a64_f64 a64_exec a64_bss_align a64_net a64_epoll
退出码：0 = 没有 FAIL（允许显式 SKIP）；1 = 有 FAIL；2 = 环境/参数错误。
EOF
}

quote_cmd() { printf '%q ' "$@"; }
have() { command -v "$1" >/dev/null 2>&1; }

md5_of() {
  if command -v md5sum >/dev/null 2>&1; then
    md5sum "$1" | awk '{print $1}'
  elif command -v md5 >/dev/null 2>&1; then
    md5 -q "$1"
  else
    echo "unknown"
  fi
}

now_us() {
  if [ -n "${EPOCHREALTIME:-}" ]; then
    local t="${EPOCHREALTIME//[.,]/}"
    printf '%s' "$((10#$t))"
  elif date +%s%N >/dev/null 2>&1; then
    local t
    t=$(date +%s%N)
    printf '%s' "$((t / 1000))"
  else
    "$PYTHON" -c 'import time;print(int(time.time()*1000000))'
  fi
}

fmt_dur() {  # 微秒 → "1.23s"
  local us=$1
  printf '%d.%02ds' "$((us / 1000000))" "$(((us % 1000000) / 10000))"
}

# ---------------------------------------------------------------------------
# 参数
# ---------------------------------------------------------------------------
while [ $# -gt 0 ]; do
  case "$1" in
    --qlmc) QLMC=${2:?--qlmc 需要参数}; shift 2 ;;
    --qlmc-elf) QLMC_ELF_OPT=${2:?--qlmc-elf 需要参数}; shift 2 ;;
    --workdir) WORKDIR=${2:?--workdir 需要参数}; shift 2 ;;
    --only) ONLY=${2:?--only 需要参数}; shift 2 ;;
    --tail) TAIL_LINES=${2:?--tail 需要参数}; shift 2 ;;
    --summary-out) SUMMARY_OUT=${2:?--summary-out 需要参数}; shift 2 ;;
    --verbose|-v) VERBOSE=1; shift ;;
    --rebuild-ref) REBUILD_REF=1; shift ;;
    --list) LIST=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "未知参数：$1" >&2; usage >&2; exit 2 ;;
  esac
done

if [ "$LIST" = 1 ]; then
  i=0
  for id in "${GATE_IDS[@]}"; do
    printf '%d. %-13s %s\n' "$((i + 1))" "$id" "${GATE_TITLES[$i]}"
    i=$((i + 1))
  done
  exit 0
fi

# ---------------------------------------------------------------------------
# 编译器与环境前置
# ---------------------------------------------------------------------------
QLMC_ABS=$(cd "$(dirname "$QLMC")" 2>/dev/null && pwd)/$(basename "$QLMC") 2>/dev/null
if [ -z "$QLMC_ABS" ] || [ ! -f "$QLMC_ABS" ]; then
  echo "FAIL：找不到编译器 $QLMC" >&2
  echo "      先构建一份：$PYTHON tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc.exe" >&2
  echo "      或用 --qlmc 指定现成的 qlmc。" >&2
  echo "      （**不允许静默跳过**：被跳过的门禁等于没有）" >&2
  exit 2
fi
[ -f "$QLMC_ELF_OPT" ] && QLMC_ELF_OPT=$(cd "$(dirname "$QLMC_ELF_OPT")" && pwd)/$(basename "$QLMC_ELF_OPT")

QLMC_MAGIC=$(head -c 4 "$QLMC_ABS" | od -An -tx1 | tr -d ' \n')
if [ "$QLMC_MAGIC" = "7f454c46" ]; then QLMC_IS_ELF=1; else QLMC_IS_ELF=0; fi

export WINEDEBUG=${WINEDEBUG:--all}
export PYTHONIOENCODING=${PYTHONIOENCODING:-utf-8}
export PYTHONUTF8=${PYTHONUTF8:-1}
export PYTHONUNBUFFERED=1

WINE_PRESENT=0
have wine && WINE_PRESENT=1
# WINE_OK = "这个门禁真的能用 wine 跑编译器"（qlmc 是 PE 且 wine 在）。
# 头部工具行显示的是"工具在不在"（WINE_PRESENT），两者不是一回事。
WINE_OK=0
if [ "$QLMC_IS_ELF" = 0 ] && [ "$WINE_PRESENT" = 1 ]; then WINE_OK=1; fi
CAN_RUN_QLMC=0
if [ "$QLMC_IS_ELF" = 1 ] || [ "$WINE_OK" = 1 ]; then CAN_RUN_QLMC=1; fi

QEMU_OK=0; have qemu-aarch64 && QEMU_OK=1
XVFB_OK=0; have Xvfb && XVFB_OK=1
OBJDUMP_OK=0; have aarch64-linux-gnu-objdump && OBJDUMP_OK=1
AS_OK=0; have aarch64-linux-gnu-as && AS_OK=1
STRACE_OK=0; have strace && STRACE_OK=1
TIMEOUT_OK=0; have timeout && TIMEOUT_OK=1

mkdir -p "$WORKDIR/logs" build || {
  echo "FAIL：无法创建 $WORKDIR/logs 或 build/" >&2
  exit 2
}
LOGDIR="$WORKDIR/logs"

# ---------------------------------------------------------------------------
# 显示栈：CI runner 没有 DISPLAY，而 wine 的图形判据（gfx [2]）和
# tests/gfx_test.py 的 [3]/[5] 都需要一个 X server。
#   1. 已有可用 DISPLAY（本地桌面 / 远程转发）→ 直接用；
#   2. 没有 → 脚本自己起一个 Xvfb（90–119 号显示，避开 :0/:99 常见占用），
#      退出时收掉；
#   3. 连 Xvfb 都没有 → gfx 门禁显式 SKIP（不是 FAIL，也不假跑）。
# tests/gfx_test.py 内部还会给 [3]/[5] 单独起 Xvfb（它自己做判据隔离）；
# 这里常驻的那个主要给 wine 的 win 判据用，也兜住"整机没有任何 X"的 CI。
# ---------------------------------------------------------------------------
XVFB_PID=""
HAVE_DISPLAY=0
if [ -n "${DISPLAY:-}" ]; then
  case "$DISPLAY" in
    :*)
      _d="${DISPLAY#:}"; _d="${_d%%.*}"
      [ -S "/tmp/.X11-unix/X$_d" ] && HAVE_DISPLAY=1
      ;;
    *) HAVE_DISPLAY=1 ;;  # 远程/转发的显示，交给 wine / 测试自己判断
  esac
fi

cleanup_xvfb() {
  if [ -n "$XVFB_PID" ]; then
    kill "$XVFB_PID" 2>/dev/null || true
    wait "$XVFB_PID" 2>/dev/null || true
    XVFB_PID=""
  fi
}

start_xvfb_if_needed() {
  [ "$HAVE_DISPLAY" = 1 ] && return 0
  [ "$XVFB_OK" = 1 ] || return 1
  local n sock i
  for ((n = 90; n < 120; n++)); do
    sock="/tmp/.X11-unix/X$n"
    [ -e "$sock" ] && continue
    Xvfb ":$n" -screen 0 320x200x24 \
      >"$WORKDIR/xvfb.log" 2>&1 &
    XVFB_PID=$!
    for ((i = 0; i < 50; i++)); do
      sleep 0.1
      if [ -e "$sock" ]; then
        export DISPLAY=":$n"
        HAVE_DISPLAY=1
        trap cleanup_xvfb EXIT INT TERM
        return 0
      fi
      kill -0 "$XVFB_PID" 2>/dev/null || break
    done
    cleanup_xvfb
  done
  return 1
}

DISPLAY_INFO="无（缺 Xvfb）"
if [ "$HAVE_DISPLAY" = 1 ]; then
  DISPLAY_INFO="${DISPLAY}（已有）"
elif start_xvfb_if_needed; then
  DISPLAY_INFO="${DISPLAY}（脚本自起 Xvfb，pid $XVFB_PID）"
fi

# ---------------------------------------------------------------------------
# 执行辅助
# ---------------------------------------------------------------------------
G_CURRENT_LOG=""
G_CURRENT_TIMEOUT=0
G_RC=0

run_log() {  # run_log LOG CMD... —— 跑一条命令，输出进日志；返回其退出码
  local log=$1
  shift
  local rc
  {
    printf '\n$ %s\n' "$(quote_cmd "$@")"
  } >>"$log"
  if [ "$TIMEOUT_OK" = 1 ]; then
    if [ "$VERBOSE" = 1 ]; then
      timeout "$G_CURRENT_TIMEOUT" "$@" 2>&1 | tee -a "$log"
      rc=${PIPESTATUS[0]}
    else
      timeout "$G_CURRENT_TIMEOUT" "$@" >>"$log" 2>&1
      rc=$?
    fi
  else
    if [ "$VERBOSE" = 1 ]; then
      "$@" 2>&1 | tee -a "$log"
      rc=${PIPESTATUS[0]}
    else
      "$@" >>"$log" 2>&1
      rc=$?
    fi
  fi
  printf '[exit=%d]\n' "$rc" >>"$log"
  return "$rc"
}

# 统一核心对拍需要一个可执行的 ELF 参照编译器。
# 返回 0 并 echo 路径；失败返回 2（参数错）/3（缺 wine 且无现成参照）/4（构建失败）。
prepare_qlmc_ref() {
  local log=$1
  if [ -n "$QLMC_ELF_OPT" ]; then
    if [ ! -f "$QLMC_ELF_OPT" ]; then
      return 2
    fi
    [ -x "$QLMC_ELF_OPT" ] || chmod +x "$QLMC_ELF_OPT" 2>/dev/null || true
    printf '%s\n' "$QLMC_ELF_OPT"
    return 0
  fi
  if [ "$QLMC_IS_ELF" = 1 ]; then
    printf '%s\n' "$QLMC_ABS"
    return 0
  fi
  local ref="$WORKDIR/qlmc_ref"
  local md5f="$WORKDIR/qlmc_ref.md5"
  local want
  want=$(md5_of "$QLMC_ABS")
  if [ "$REBUILD_REF" = 0 ] && [ -x "$ref" ] && [ -f "$md5f" ] &&
     [ "$(cat "$md5f" 2>/dev/null)" = "$want" ]; then
    printf '\n[ref] 复用缓存 %s（qlmc md5=%s）\n' "$ref" "$want" >>"$log"
    printf '%s\n' "$ref"
    return 0
  fi
  if [ "$WINE_OK" = 0 ]; then
    return 3
  fi
  printf '\n[ref] 用 %s 构建 ELF 参照编译器（bootstrap/qlmc/qlmc.qma --target elf）\n' \
    "$QLMC_ABS" >>"$log"
  # 这里输出**不能**走 tee（否则会把构建画面混进 stdout，污染本函数的
  # "$ref 路径" 返回值）。构建输出一律只进日志。
  local saved_verbose=$VERBOSE rc=0
  VERBOSE=0
  run_log "$log" wine "$QLMC_ABS" build bootstrap/qlmc/qlmc.qma --target elf \
    -o "$ref" || rc=$?
  VERBOSE=$saved_verbose
  if [ "$rc" -ne 0 ] || [ ! -s "$ref" ]; then
    rm -f "$ref"
    return 4
  fi
  chmod +x "$ref" 2>/dev/null || true
  printf '%s\n' "$want" >"$md5f"
  printf '%s\n' "$ref"
  return 0
}

# 从工具输出里抠子项计数（不猜：抠不到就留空）。
# 设置 C_PASS / C_FAIL / C_SKIP；它们只用于摘要展示 + "子项 FAIL>0 兜底判红"。
parse_counts() {
  local id=$1 log=$2
  C_PASS=""; C_FAIL=""; C_SKIP=""
  case "$id" in
    a64_mem|a64_prologue|a64_str2int|a64_f64)
      local line
      line=$(grep -E '^PASS=[0-9]+ FAIL=[0-9]+ SKIP=[0-9]+$' "$log" | tail -n 1)
      if [ -n "$line" ]; then
        C_PASS=$(printf '%s\n' "$line" | sed -E 's/^PASS=([0-9]+).*/\1/')
        C_FAIL=$(printf '%s\n' "$line" | sed -E 's/.*FAIL=([0-9]+).*/\1/')
        C_SKIP=$(printf '%s\n' "$line" | sed -E 's/.*SKIP=([0-9]+).*/\1/')
      fi
      ;;
    toml_serial)
      # 末行「64/64 PASS，0 FAIL」：分子=通过、分母=总数、另一个数=失败。
      # 没有 SKIP 维（缺 strace 时测试直接 rc=2，由主循环改判 SKIP 并**不跑**）。
      local line
      line=$(grep -E '^[0-9]+/[0-9]+ PASS，[0-9]+ FAIL$' "$log" | tail -n 1)
      if [ -n "$line" ]; then
        C_PASS=$(printf '%s\n' "$line" | sed -E 's#^([0-9]+)/.*#\1#')
        C_FAIL=$(printf '%s\n' "$line" | sed -E 's/.* PASS，([0-9]+) FAIL/\1/')
        C_SKIP=""
      fi
      ;;
    a64_arch)
      # 两段（--self-test + 真编译器）各自一行 PASS=.. FAIL=..
      local p f
      p=$(grep -E '^PASS=[0-9]+ FAIL=[0-9]+$' "$log" |
        sed -E 's/^PASS=([0-9]+).*/\1/' | awk '{s+=$1} END{print s+0}')
      f=$(grep -E '^PASS=[0-9]+ FAIL=[0-9]+$' "$log" |
        sed -E 's/.*FAIL=([0-9]+).*/\1/' | awk '{s+=$1} END{print s+0}')
      if [ -n "$p" ]; then C_PASS=$p; C_FAIL=$f; fi
      ;;
    gfx)
      local line
      line=$(grep -E '^== 汇总：[0-9]+ PASS / [0-9]+ FAIL / [0-9]+ SKIP ==$' "$log" |
        tail -n 1)
      if [ -n "$line" ]; then
        C_PASS=$(printf '%s\n' "$line" | sed -E 's/^== 汇总：([0-9]+).*/\1/')
        C_FAIL=$(printf '%s\n' "$line" | sed -E 's/.* \/ ([0-9]+) FAIL.*/\1/')
        C_SKIP=$(printf '%s\n' "$line" | sed -E 's/.* \/ ([0-9]+) SKIP.*/\1/')
      fi
      ;;
    ucore_parity)
      # 摘要行「PASS：0 个失败」/「FAIL：1 个失败」+ 两张表的逐行 PASS 证据。
      local nf
      nf=$(grep -E '^(PASS|FAIL)：[0-9]+ 个失败' "$log" | tail -n 1 |
        sed -E 's/^[A-Z]+：([0-9]+).*/\1/')
      [ -n "$nf" ] && C_FAIL=$nf
      C_PASS=$(grep -cE '[[:space:]]PASS[[:space:]]*$' "$log")
      C_SKIP=""
      ;;
    a64_exec)
      # sweep 汇总行：「  SAME          238」…（状态 + 计数）；红 = DIFF/TIMEOUT/
      # EXEC_ERR 之和。编译期拒绝（A64_REJECT）与两侧都编不出（SKIP_BOTH）不是红。
      C_PASS=$(awk '$1=="SAME"{p+=$2} END{print p+0}' "$log")
      C_FAIL=$(awk '$1=="DIFF"||$1=="TIMEOUT"||$1=="EXEC_ERR"{f+=$2} END{print f+0}' "$log")
      C_SKIP=$(awk '$1=="SKIP_BOTH"||$1=="SKIP_TIMEOUT"{s+=$2} END{print s+0}' "$log")
      ;;
    a64_net|a64_epoll)
      # 末行「汇总：PASS=.. FAIL=0 SKIP=..」（*_test.py 的唯一口径）。
      local line
      line=$(grep -E '^汇总：PASS=[0-9]+ FAIL=[0-9]+ SKIP=[0-9]+$' "$log" | tail -n 1)
      if [ -n "$line" ]; then
        C_PASS=$(printf '%s\n' "$line" | sed -E 's/^汇总：PASS=([0-9]+).*/\1/')
        C_FAIL=$(printf '%s\n' "$line" | sed -E 's/.* FAIL=([0-9]+).*/\1/')
        C_SKIP=$(printf '%s\n' "$line" | sed -E 's/.* SKIP=([0-9]+).*/\1/')
      fi
      ;;
    a64_bss_align)
      # 两段各自一行：「自检：4 通过 / 0 失败」+「汇总：36 通过 / 0 失败 / 0 跳过」
      local p f
      p=$(grep -E '^(自检|汇总)：[0-9]+ 通过 / [0-9]+ 失败' "$log" |
        sed -E 's/^[^：]+：([0-9]+) 通过.*/\1/' | awk '{s+=$1} END{print s+0}')
      f=$(grep -E '^(自检|汇总)：[0-9]+ 通过 / [0-9]+ 失败' "$log" |
        sed -E 's/.* 通过 \/ ([0-9]+) 失败.*/\1/' | awk '{s+=$1} END{print s+0}')
      if [ -n "$p" ]; then C_PASS=$p; C_FAIL=$f; fi
      ;;
  esac
}

counts_text() {
  local bits=""
  [ -n "$C_PASS" ] && bits="PASS=$C_PASS"
  if [ -n "$C_FAIL" ]; then
    [ -n "$bits" ] && bits="$bits "
    bits="${bits}FAIL=$C_FAIL"
  fi
  if [ -n "$C_SKIP" ]; then
    [ -n "$bits" ] && bits="$bits "
    bits="${bits}SKIP=$C_SKIP"
  fi
  printf '%s' "$bits"
}

# 判定规则（GATE_RULES）：
#   TIMEOUT                      → FAIL
#   退出码非 0                   → FAIL（含工具自报的 rc=2 环境错误）
#   子项 FAIL>0 而退出码 0       → FAIL（不被工具退出码静默吃掉）
#   子项 PASS=0 且 SKIP>0        → SKIP（整项什么都没验成）
#   其余                         → PASS
# 另外：缺"该门禁主判据所必需的外部工具"时由各分支显式改判 SKIP（不是 FAIL）：
#   a64_mem / a64_str2int / a64_f64 缺 qemu-aarch64（对拍层消失）、gfx 缺 Xvfb/qemu
#   （执行级判据消失）、toml_serial 缺 strace（clone 证据 = 主判据）。
#   只在个别项里"少一层证据"的（a64_prologue 缺 objdump / GNU as、
#   ucore_parity 缺 strace）判据仍成立 → 记 PASS + 备注，不降级。
verdict_from_rc() {
  if [ "$G_RC" -eq 124 ] && [ "$TIMEOUT_OK" = 1 ]; then
    G_VERDICT=FAIL
    G_NOTE="TIMEOUT（超过 ${G_CURRENT_TIMEOUT}s）"
  elif [ "$G_RC" -ne 0 ]; then
    G_VERDICT=FAIL
    G_NOTE="rc=$G_RC"
  elif [ -n "$C_FAIL" ] && [ "$C_FAIL" -gt 0 ]; then
    G_VERDICT=FAIL
    G_NOTE="子项 FAIL=$C_FAIL（工具退出码为 0，按子项判红）"
  elif [ -n "$C_PASS" ] && [ "$C_PASS" = "0" ] && [ -n "$C_SKIP" ] && [ "$C_SKIP" -gt 0 ]; then
    G_VERDICT=SKIP
    G_NOTE="全部子项 SKIP"
  else
    G_VERDICT=PASS
    G_NOTE=""
  fi
}

# ---------------------------------------------------------------------------
# 清单过滤
# ---------------------------------------------------------------------------
selected=()
if [ -n "$ONLY" ]; then
  IFS=',' read -r -a want <<<"$ONLY"
  for w in "${want[@]}"; do
    w=${w// /}
    [ -z "$w" ] && continue
    found=0
    for id in "${GATE_IDS[@]}"; do
      [ "$w" = "$id" ] && found=1
    done
    if [ "$found" = 0 ]; then
      echo "FAIL：--only 里有未知项：$w（可用：${GATE_IDS[*]}）" >&2
      exit 2
    fi
    selected+=("$w")
  done
else
  selected=("${GATE_IDS[@]}")
fi

# ---------------------------------------------------------------------------
# 头部环境事实
# ---------------------------------------------------------------------------
GIT_HEAD=$(git -C "$ROOT" rev-parse --short HEAD 2>/dev/null || echo "?")
GIT_BRANCH=$(git -C "$ROOT" rev-parse --abbrev-ref HEAD 2>/dev/null || echo "?")
QLMC_KIND="ELF"; [ "$QLMC_IS_ELF" = 0 ] && QLMC_KIND="PE(wine)"
QLMC_MD5=$(md5_of "$QLMC_ABS")

echo "== A64 / 三端图形 / 统一核心门禁 =="
echo "root      = $ROOT"
echo "branch    = $GIT_BRANCH @ $GIT_HEAD"
echo "compiler  = $QLMC_ABS（$QLMC_KIND, md5 $QLMC_MD5）"
printf 'tools     = wine=%s qemu-aarch64=%s Xvfb=%s objdump=%s GNU-as=%s strace=%s\n' \
  "$([ "$WINE_PRESENT" = 1 ] && command -v wine || echo MISSING)" \
  "$([ "$QEMU_OK" = 1 ] && command -v qemu-aarch64 || echo MISSING)" \
  "$([ "$XVFB_OK" = 1 ] && command -v Xvfb || echo MISSING)" \
  "$([ "$OBJDUMP_OK" = 1 ] && command -v aarch64-linux-gnu-objdump || echo MISSING)" \
  "$([ "$AS_OK" = 1 ] && command -v aarch64-linux-gnu-as || echo MISSING)" \
  "$([ "$STRACE_OK" = 1 ] && command -v strace || echo MISSING)"
echo "display   = $DISPLAY_INFO"
echo "workdir   = $WORKDIR（日志 $LOGDIR）"
echo

# ---------------------------------------------------------------------------
# 主循环
# ---------------------------------------------------------------------------
results_id=()
results_verdict=()
results_counts=()
results_dur=()
results_rc=()
results_note=()
results_title=()

t_all_start=$(now_us)
n=${#selected[@]}
idx=0
for id in "${selected[@]}"; do
  idx=$((idx + 1))
  # 找到标题
  title=""
  for j in "${!GATE_IDS[@]}"; do
    [ "${GATE_IDS[$j]}" = "$id" ] && title=${GATE_TITLES[$j]}
  done

  log="$LOGDIR/$id.log"
  : >"$log"
  printf '# gate: %s\n# start: %s\n# qlmc: %s\n' \
    "$id" "$(date -u '+%Y-%m-%dT%H:%M:%SZ')" "$QLMC_ABS" >"$log"

  G_CURRENT_LOG=$log
  G_CURRENT_TIMEOUT=${GATE_TIMEOUTS[$id]}
  G_RC=0
  G_VERDICT=""
  G_NOTE=""
  C_PASS=""; C_FAIL=""; C_SKIP=""

  echo "[$idx/$n] $id  $title …"
  t0=$(now_us)

  case "$id" in
    a64_mem)
      if [ "$CAN_RUN_QLMC" = 0 ]; then
        G_VERDICT=SKIP
        G_NOTE="缺 wine（qlmc 是 PE，无法运行）；--qlmc 可用 ELF 编译器"
        printf '[SKIP] %s\n' "$G_NOTE" >>"$log"
      elif [ "$QEMU_OK" = 0 ]; then
        run_log "$log" "$PYTHON" tests/a64_mem_test.py --qlmc "$QLMC_ABS" --no-qemu
        G_RC=$?
        parse_counts "$id" "$log"
        verdict_from_rc
        if [ "$G_VERDICT" = PASS ]; then
          G_VERDICT=SKIP
          G_NOTE="缺 qemu-aarch64：8 个夹具的 qemu 对拍层跳过（只验编译 + A64 容器层）"
        fi
      else
        run_log "$log" "$PYTHON" tests/a64_mem_test.py --qlmc "$QLMC_ABS"
        G_RC=$?
        parse_counts "$id" "$log"
        verdict_from_rc
      fi
      ;;

    a64_arch)
      if [ "$CAN_RUN_QLMC" = 0 ]; then
        G_VERDICT=SKIP
        G_NOTE="缺 wine（qlmc 是 PE，无法运行）；--qlmc 可用 ELF 编译器"
        printf '[SKIP] %s\n' "$G_NOTE" >>"$log"
      else
        run_log "$log" "$PYTHON" tests/a64_arch_test.py --self-test
        rc1=$?
        run_log "$log" "$PYTHON" tests/a64_arch_test.py --qlmc "$QLMC_ABS"
        rc2=$?
        G_RC=0
        [ "$rc1" -ne 0 ] && G_RC=$rc1
        [ "$rc2" -ne 0 ] && G_RC=$rc2
        [ "$rc1" -eq 124 ] && G_RC=124
        [ "$rc2" -eq 124 ] && G_RC=124
        parse_counts "$id" "$log"
        verdict_from_rc
      fi
      ;;

    a64_prologue)
      if [ "$CAN_RUN_QLMC" = 0 ]; then
        G_VERDICT=SKIP
        G_NOTE="缺 wine（qlmc 是 PE，无法运行）；--qlmc 可用 ELF 编译器"
        printf '[SKIP] %s\n' "$G_NOTE" >>"$log"
      else
        cmd=("$PYTHON" tests/a64_fn_prologue_test.py --qlmc "$QLMC_ABS")
        if [ "$OBJDUMP_OK" = 0 ]; then
          cmd+=(--no-objdump)
        fi
        run_log "$log" "${cmd[@]}"
        G_RC=$?
        parse_counts "$id" "$log"
        verdict_from_rc
        if [ "$G_VERDICT" = PASS ] && [ "$OBJDUMP_OK" = 0 ]; then
          G_NOTE="缺 aarch64-linux-gnu-objdump：第 3 层反汇编显式 SKIP"
        elif [ "$G_VERDICT" = PASS ] && [ "$AS_OK" = 0 ]; then
          G_NOTE="缺 aarch64-linux-gnu-as：第 4 层 GNU as 交叉验证显式 SKIP"
        fi
      fi
      ;;

    gfx)
      if [ "$CAN_RUN_QLMC" = 0 ]; then
        G_VERDICT=SKIP
        G_NOTE="缺 wine（qlmc 是 PE，无法运行）；--qlmc 可用 ELF 编译器"
        printf '[SKIP] %s\n' "$G_NOTE" >>"$log"
      elif [ "$XVFB_OK" = 0 ] && [ "$HAVE_DISPLAY" = 0 ]; then
        # 没有任何 X：wine 的 win 判据会以 rc≠0 收场，但那不是产物红，
        # 是环境红 —— 按项目约定记 SKIP，并且**不跑**（避免把环境噪声记成 FAIL）。
        G_VERDICT=SKIP
        G_NOTE="缺 Xvfb 且没有可用 DISPLAY：win/elf/arm64 建窗判据都无法验证"
        printf '[SKIP] %s\n' "$G_NOTE" >>"$log"
      else
        run_log "$log" "$PYTHON" tests/gfx_test.py
        G_RC=$?
        parse_counts "$id" "$log"
        verdict_from_rc
        if [ "$G_VERDICT" = PASS ] && [ "$XVFB_OK" = 0 ]; then
          G_VERDICT=SKIP
          G_NOTE="缺 Xvfb：elf/arm64 建窗、像素证据（[3]/[4]/[5]）无法验证"
        elif [ "$G_VERDICT" = PASS ] && [ "$QEMU_OK" = 0 ]; then
          G_VERDICT=SKIP
          G_NOTE="缺 qemu-aarch64：arm64 执行判据（[1b]/[5] 各层）无法验证；x86 elf 部分已跑"
        fi
      fi
      ;;

    ucore_parity)
      ref=$(prepare_qlmc_ref "$log")
      ref_rc=$?
      if [ "$ref_rc" -eq 0 ]; then
        run_log "$log" "$PYTHON" tools/dev/check_ucore_parity.py \
          --qlmc "$ref" --workdir "$WORKDIR/ucore"
        G_RC=$?
        parse_counts "$id" "$log"
        verdict_from_rc
        if [ "$G_VERDICT" = PASS ] && [ "$STRACE_OK" = 0 ]; then
          G_NOTE="缺 strace：clone 证据（线程确实起来）跳过，只验 stdout+rc"
        fi
      elif [ "$ref_rc" -eq 3 ]; then
        G_VERDICT=SKIP
        G_NOTE="缺 wine 且没有现成 ELF 参照编译器（--qlmc-elf 可指定）"
        printf '[SKIP] %s\n' "$G_NOTE" >>"$log"
      elif [ "$ref_rc" -eq 2 ]; then
        G_VERDICT=FAIL
        G_NOTE="--qlmc-elf 指定的文件不存在"
        printf '[FAIL] %s\n' "$G_NOTE" >>"$log"
      else
        G_VERDICT=FAIL
        G_NOTE="前置失败：qlmc 编不出 ELF 参照编译器（见日志）"
        printf '[FAIL] %s\n' "$G_NOTE" >>"$log"
      fi
      ;;

    a64_str2int)
      # 块 5（v5.56）：RT_STR2INT 的运行库接线。主判据是同一 qlmc 编出的
      # 两份产物（x86-64 ELF vs AArch64 ELF）在 7 个阶段上的 stdout/stderr/rc
      # 三通道逐字节相同；缺 qemu 时只能验编译 + A64 容器层 → 降级跑 + SKIP。
      if [ "$CAN_RUN_QLMC" = 0 ]; then
        G_VERDICT=SKIP
        G_NOTE="缺 wine（qlmc 是 PE，无法运行）；--qlmc 可用 ELF 编译器"
        printf '[SKIP] %s\n' "$G_NOTE" >>"$log"
      elif [ "$QEMU_OK" = 0 ]; then
        run_log "$log" "$PYTHON" tests/a64_str2int_test.py --qlmc "$QLMC_ABS" --no-qemu
        G_RC=$?
        parse_counts "$id" "$log"
        verdict_from_rc
        if [ "$G_VERDICT" = PASS ]; then
          G_VERDICT=SKIP
          G_NOTE="缺 qemu-aarch64：7 个阶段的三通道对拍 + helper 对拍跳过（只验编译/容器层）"
        fi
      else
        run_log "$log" "$PYTHON" tests/a64_str2int_test.py --qlmc "$QLMC_ABS"
        G_RC=$?
        parse_counts "$id" "$log"
        verdict_from_rc
      fi
      ;;

    a64_f64)
      # 块 7（v5.57）：f64 编码/发射/print。主判据是同一个 qlmc 编出的两份
      # 产物（x86-64 ELF vs AArch64 ELF）在 64 行主夹具 + 5 条最小夹具上的
      # stdout/stderr/rc 三通道逐字节相同；缺 qemu 时只能验编译 + A64 容器层
      # → 降级跑 + SKIP（同 a64_str2int 口径）。
      if [ "$CAN_RUN_QLMC" = 0 ]; then
        G_VERDICT=SKIP
        G_NOTE="缺 wine（qlmc 是 PE，无法运行）；--qlmc 可用 ELF 编译器"
        printf '[SKIP] %s\n' "$G_NOTE" >>"$log"
      elif [ "$QEMU_OK" = 0 ]; then
        run_log "$log" "$PYTHON" tests/a64_f64_test.py --qlmc "$QLMC_ABS" --no-qemu
        G_RC=$?
        parse_counts "$id" "$log"
        verdict_from_rc
        if [ "$G_VERDICT" = PASS ]; then
          G_VERDICT=SKIP
          G_NOTE="缺 qemu-aarch64：三通道对拍与 fdiv 判据跳过（只验编译/容器层）"
        fi
      else
        run_log "$log" "$PYTHON" tests/a64_f64_test.py --qlmc "$QLMC_ABS"
        G_RC=$?
        parse_counts "$id" "$log"
        verdict_from_rc
      fi
      ;;

    toml_serial)
      # G5（v5.56）：`Quelmara.toml [core] multicore=false / threads=1` 必须等价
      # 于 `--serial`（0 clone + 产物逐字节相同）。**clone 计数是主判据**，
      # 而它要靠 strace —— 没有 strace 就没有"线程真的没起来"的证据，测试自身
      # 也会 rc=2。按上面 GATE_RULES 的口径显式 SKIP，不把环境错误记成产物红。
      if [ "$CAN_RUN_QLMC" = 0 ]; then
        G_VERDICT=SKIP
        G_NOTE="缺 wine（qlmc 是 PE，无法运行）；--qlmc 可用 ELF 编译器"
        printf '[SKIP] %s\n' "$G_NOTE" >>"$log"
      elif [ "$STRACE_OK" = 0 ]; then
        G_VERDICT=SKIP
        G_NOTE="缺 strace：clone 证据是主判据（配置单核必须 0 clone），无法验证"
        printf '[SKIP] %s\n' "$G_NOTE" >>"$log"
      else
        run_log "$log" "$PYTHON" tests/toml_serial_test.py --qlmc "$QLMC_ABS"
        G_RC=$?
        parse_counts "$id" "$log"
        verdict_from_rc
      fi
      ;;

    a64_exec)
      # v5.61（task-96）：A64 内部系统调用号的**执行级**门禁。
      #   · 第一段 `a64_syscall_gate_test.py`：网络/epoll 族在 A64 上必须
      #     编译期点名拒绝（rc=2、无产物），且不许误伤 x86-64 两目标、
      #     时间/文件 I/O 与用户裸 `syscall()`；
      #   · 第二段 `a64_exec_sweep.py`：420 夹具两格（qlmc ELF vs qlmc arm64）
      #     执行对拍，判据 = DIFF/TIMEOUT/EXEC_ERR 为 0；`A64_REJECT`（显式
      #     点名拒绝）与 `SKIP_BOTH`（两侧都编不出）不是红。
      # 缺 qemu 时执行级判据整层消失 → SKIP（不假绿）。
      if [ "$CAN_RUN_QLMC" = 0 ]; then
        G_VERDICT=SKIP
        G_NOTE="缺 wine（qlmc 是 PE，无法运行）；--qlmc 可用 ELF 编译器"
        printf '[SKIP] %s\n' "$G_NOTE" >>"$log"
      elif [ "$QEMU_OK" = 0 ]; then
        G_VERDICT=SKIP
        G_NOTE="缺 qemu-aarch64：A64 执行级对拍整层无法验证"
        printf '[SKIP] %s\n' "$G_NOTE" >>"$log"
      else
        run_log "$log" "$PYTHON" tests/a64_syscall_gate_test.py --qlmc "$QLMC_ABS"
        rc1=$?
        mkdir -p "$WORKDIR/a64exec" 2>/dev/null || true
        run_log "$log" "$PYTHON" tools/dev/a64_exec_sweep.py --qlmc "$QLMC_ABS" \
          --jobs 4 --workdir "$WORKDIR/a64exec" \
          --json-out "$WORKDIR/a64exec/sweep.json"
        rc2=$?
        G_RC=0
        [ "$rc1" -ne 0 ] && G_RC=$rc1
        [ "$rc2" -ne 0 ] && G_RC=$rc2
        [ "$rc1" -eq 124 ] && G_RC=124
        [ "$rc2" -eq 124 ] && G_RC=124
        parse_counts "$id" "$log"
        verdict_from_rc
        # 工具 rc=2 = 环境不满足（缺 wine/qemu/夹具）—— 按 GATE_RULES 记 SKIP，
        # 不把环境错误记成产物红（真实分叉在 rc=1 + C_FAIL）。
        if [ "$G_VERDICT" = FAIL ] && [ "$rc2" -eq 2 ] && [ "$rc1" -eq 0 ]; then
          G_VERDICT=SKIP
          G_NOTE="a64_exec_sweep 环境不满足（rc=2：缺 wine/qemu/夹具）"
        fi
      fi
      ;;

    a64_bss_align)
      # v5.61（task-105）：A64 ELF `.bss` 起点的 8 字节对齐。程序只用
      # `static_word(i)` + 原子、完全不做堆分配时 `.bss` 起点没有对齐保证，
      # `&bss[32]+i*8` 非 8 对齐 → qemu/真机 `ldaxr` 直接 SIGBUS（实测
      # qemu rc=-7）。判据：`.bss` 起点/`static_word` 槽 8 对齐 + 8 个
      # residue 变体的 qemu stdout 与 x86 逐字节相同。
      # 缺 qemu 时执行级判据整层消失，只验编译/容器层 → 降级跑 + SKIP
      # （与 a64_f64 / a64_str2int 同一降级口径，不假绿）。
      if [ "$CAN_RUN_QLMC" = 0 ]; then
        G_VERDICT=SKIP
        G_NOTE="缺 wine（qlmc 是 PE，无法运行）；--qlmc 可用 ELF 编译器"
        printf '[SKIP] %s\n' "$G_NOTE" >>"$log"
      else
        run_log "$log" "$PYTHON" tests/a64_bss_align_test.py --self-test
        rc1=$?
        if [ "$QEMU_OK" = 0 ]; then
          run_log "$log" "$PYTHON" tests/a64_bss_align_test.py \
            --qlmc "$QLMC_ABS" --no-qemu
        else
          run_log "$log" "$PYTHON" tests/a64_bss_align_test.py --qlmc "$QLMC_ABS"
        fi
        rc2=$?
        G_RC=0
        [ "$rc1" -ne 0 ] && G_RC=$rc1
        [ "$rc2" -ne 0 ] && G_RC=$rc2
        [ "$rc1" -eq 124 ] && G_RC=124
        [ "$rc2" -eq 124 ] && G_RC=124
        parse_counts "$id" "$log"
        verdict_from_rc
        if [ "$G_VERDICT" = PASS ] && [ "$QEMU_OK" = 0 ]; then
          G_VERDICT=SKIP
          G_NOTE="缺 qemu-aarch64：8 个 residue 变体的执行级对拍跳过（只验编译/容器层）"
        fi
      fi
      ;;

    a64_net)
      # v5.62（A64-3a）：阻塞 socket 族（tcp/udp）三端判据。
      #   · 夹具是**自包含 loopback**（同一进程里 listen/connect/accept 或两个
      #     UDP socket），不依赖外部 client，也不受共享机负载影响；
      #   · 判据 = 同一编译器编 elf / arm64(qemu) / win(wine) 三端，stdout
      #     逐字节 + rc 相同；win 缺 wine 时该端由测试自己 SKIP（不计 PASS）；
      #   · 正控（v5.62 A64-3b 起，原负控改正控）：`tcp_send_n_to`（poll 族，
      #     A64 上是 ppoll/timespec 布局）必须真发满并被 loopback 对端收回 ——
      #     只「能编」发现不了 timespec 构造错时的 EFAULT（静默返回 0）。
      if [ "$CAN_RUN_QLMC" = 0 ]; then
        G_VERDICT=SKIP
        G_NOTE="缺 wine（qlmc 是 PE，无法运行）；--qlmc 可用 ELF 编译器"
        printf '[SKIP] %s\n' "$G_NOTE" >>"$log"
      elif [ "$QEMU_OK" = 0 ]; then
        run_log "$log" "$PYTHON" tests/a64_net_test.py --qlmc "$QLMC_ABS" --no-qemu
        G_RC=$?
        parse_counts "$id" "$log"
        if [ "$G_RC" -eq 0 ]; then
          G_VERDICT=SKIP
          G_NOTE="缺 qemu-aarch64：只跑了编译/容器/正控层，三端执行对拍未验证"
        else
          verdict_from_rc
        fi
      else
        run_log "$log" "$PYTHON" tests/a64_net_test.py --qlmc "$QLMC_ABS"
        G_RC=$?
        parse_counts "$id" "$log"
        verdict_from_rc
      fi
      ;;

    a64_epoll)
      # v5.62（A64-3b）：epoll/eventfd/timerfd 三端判据。
      #   · 夹具自包含（eventfd/timerfd 自唤醒，不依赖外部 client）；
      #   · 判据 = 同一编译器编 elf / arm64(qemu)，stdout/stderr/rc 逐字节相同；
      #     核心断言是**两条事件同轮返回**（12/4→16/8 步长错一位只测一条发现不了）；
      #   · 负控：win 目标上 epoll 族必须编译期点名诊断（rc=2、无产物）。
      if [ "$CAN_RUN_QLMC" = 0 ]; then
        G_VERDICT=SKIP
        G_NOTE="缺 wine（qlmc 是 PE，无法运行）；--qlmc 可用 ELF 编译器"
        printf '[SKIP] %s\n' "$G_NOTE" >>"$log"
      elif [ "$QEMU_OK" = 0 ]; then
        run_log "$log" "$PYTHON" tests/a64_epoll_test.py --qlmc "$QLMC_ABS" --no-qemu
        G_RC=$?
        parse_counts "$id" "$log"
        if [ "$G_RC" -eq 0 ]; then
          G_VERDICT=SKIP
          G_NOTE="缺 qemu-aarch64：只跑了编译/容器/负控层，双端执行对拍未验证"
        else
          verdict_from_rc
        fi
      else
        run_log "$log" "$PYTHON" tests/a64_epoll_test.py --qlmc "$QLMC_ABS"
        G_RC=$?
        parse_counts "$id" "$log"
        verdict_from_rc
      fi
      ;;

    *)
      G_VERDICT=FAIL
      G_NOTE="内部错误：未知门禁 $id"
      ;;
  esac

  dur_us=$(( $(now_us) - t0 ))
  counts=$(counts_text)

  # 失败项把日志尾部打出来（失败正文常在 stdout，两股都打）。
  if [ "$G_VERDICT" = FAIL ]; then
    echo "        --- 日志尾部（$TAIL_LINES 行）：$log ---"
    tail -n "$TAIL_LINES" "$log" | sed 's/^/        | /'
  fi

  printf '        %-4s %s  退出码=%s 耗时=%s 日志=%s\n' \
    "$G_VERDICT" "${counts:-（未解析到子项计数）}" "$G_RC" \
    "$(fmt_dur "$dur_us")" "$log"
  [ -n "$G_NOTE" ] && printf '        备注：%s\n' "$G_NOTE"

  results_id+=("$id")
  results_verdict+=("$G_VERDICT")
  results_counts+=("$counts")
  results_dur+=("$dur_us")
  results_rc+=("$G_RC")
  results_note+=("$G_NOTE")
  results_title+=("$title")
done

total_us=$(( $(now_us) - t_all_start ))
npass=0; nfail=0; nskip=0
for v in "${results_verdict[@]}"; do
  case "$v" in
    PASS) npass=$((npass + 1)) ;;
    FAIL) nfail=$((nfail + 1)) ;;
    SKIP) nskip=$((nskip + 1)) ;;
  esac
done

summary="$(
  {
    echo
    printf '== 汇总：%d PASS / %d FAIL / %d SKIP ==（总耗时 %s）\n' \
      "$npass" "$nfail" "$nskip" "$(fmt_dur "$total_us")"
    for i in "${!results_id[@]}"; do
      printf '  %-4s %-13s %-26s %8s  退出码=%-3s %s\n' \
        "${results_verdict[$i]}" "${results_id[$i]}" \
        "${results_counts[$i]:--}" "$(fmt_dur "${results_dur[$i]}")" \
        "${results_rc[$i]}" "${results_note[$i]}"
    done
    if [ "$nfail" -gt 0 ]; then
      printf 'FAIL 项：'
      for i in "${!results_id[@]}"; do
        [ "${results_verdict[$i]}" = FAIL ] && printf '%s ' "${results_id[$i]}"
      done
      printf '（明细见日志 %s）\n' "$LOGDIR"
    fi
    if [ "$nskip" -gt 0 ]; then
      echo "（SKIP 不是 PASS：见上面每行备注，补齐工具后复跑）"
    fi
  }
)"
printf '%s\n' "$summary"

if [ -n "$SUMMARY_OUT" ]; then
  mkdir -p "$(dirname "$SUMMARY_OUT")" 2>/dev/null || true
  printf '%s\n' "$summary" >"$SUMMARY_OUT"
fi

# CI job summary（Markdown）：--summary-out 之外再给一份可读的表格。
if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
  {
    echo "### A64 / 三端图形 / 统一核心门禁"
    echo
    echo "compiler: \`$QLMC_ABS\`（$QLMC_KIND, md5 \`$QLMC_MD5\`） · branch \`$GIT_BRANCH@$GIT_HEAD\`"
    echo
    echo "| # | 门禁 | 结果 | 子项 | 耗时 | 退出码 | 备注 |"
    echo "|---|---|---|---|---|---|---|"
    for i in "${!results_id[@]}"; do
      echo "| $((i + 1)) | ${results_id[$i]} | ${results_verdict[$i]} | ${results_counts[$i]:--} | $(fmt_dur "${results_dur[$i]}") | ${results_rc[$i]} | ${results_note[$i]} |"
    done
    echo
    printf '**%d PASS / %d FAIL / %d SKIP**（总耗时 %s）\n' \
      "$npass" "$nfail" "$nskip" "$(fmt_dur "$total_us")"
  } >>"$GITHUB_STEP_SUMMARY" 2>/dev/null || true
fi

if [ "$nfail" -gt 0 ]; then
  exit 1
fi
exit 0
