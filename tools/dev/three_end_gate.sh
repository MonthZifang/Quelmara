#!/usr/bin/env bash
# -*- coding: utf-8 -*-
# three_end_gate.sh —— 三端（x86-64 ELF / Windows PE(wine) / AArch64(qemu)）完整测试一条命令
#
# 为什么需要它
# ============
# 人类目标的发布门禁里有一条「在三端进行完整的测试」。但三端的重项一直是散装手工跑：
#   * `tools/dev/gate_all.py` 的 24 项**不含**三端重项（run_a64_gates / win 套件 /
#     a64_exec_sweep 都在外面，见 gate_all.py 文件头）；
#   * `tools/dev/run_a64_gates.sh` 只覆盖 A64 + 三端图形 + 统一核心；
#   * win 套件（tests/run_win_tests.py）、PE↔ELF 差分（tests/elf_diff.py）、
#     A64 执行级全量扫描（tools/dev/a64_exec_sweep.py）各自独立。
# 于是每次发版都要人工拼一遍清单，"漏跑一条"和"缺工具把 SKIP 当绿"都发生过
# （THREE-END-MERGE-VERIFY §0 与 run_a64_gates.sh 文件头都记着同类教训）。
# 本脚本把这条清单固定下来：一条命令、一份摘要、缺工具记 SKIP 不假绿。
#
# 跑什么（顺序即清单）
# ====================
#   a64         bash tools/dev/run_a64_gates.sh --qlmc <qlmc>
#               （A64 12 级：a64_mem/arch/prologue/**gfx**/ucore/str2int/toml/f64/
#                 exec/syscall/bss_align/net/epoll；gfx 三端矩阵在第 4 级里）
#   win         python3 tests/run_win_tests.py
#               （PE 结构/语义/多核/失败路径 + wine 执行通路）
#   elf_diff    python3 tests/elf_diff.py
#               （stage-0 native 产物 vs qlmc ELF 产物：stdout+rc 逐字节）
#   sweep       python3 tools/dev/a64_exec_sweep.py --qlmc <qlmc> --jobs N
#               （全量夹具 ELF vs ARM64 执行级差分；DIFF/TIMEOUT/EXEC_ERR 必须为 0）
#   bootstrap   自举不动点：<qlmc> 编 q1，q1 编 q2，q2 编 q3；q1==q2==q3==<qlmc>
#   qlmc_test   python3 tests/qlmc_test.py --qlmc <qlmc>（**只在 --full 时跑**，重）
#   gfx         python3 tests/gfx_test.py（默认不单列：已由 a64 第 4 级覆盖；
#               排障时用 `--only gfx` 单跑）
#
# 判据约定（与 gate_all.py / run_a64_gates.sh 同口径）
# ====================================================
#   * 退出码 0 = 没有 FAIL；1 = 有 FAIL；2 = 环境/参数错误（缺 qlmc 等）。
#   * SKIP ≠ PASS：该级要求的工具缺失时记 SKIP 并写明缺什么，不冒充 PASS。
#   * 每级完整 stdout+stderr 落在 <workdir>/logs/<id>.log；摘要落 summary.json。
#   * 本脚本**不新增、不修改任何判据**，只负责按清单调用既有脚本并如实汇总。
#   * 不改编译器 / std / tests / bench，产物只在 <workdir>（默认 /tmp/three_end_gate）。
#
# 用法
# ====
#   bash tools/dev/three_end_gate.sh                     # 默认清单（不含 qlmc_test）
#   bash tools/dev/three_end_gate.sh --full              # 加上 qlmc_test 全量
#   bash tools/dev/three_end_gate.sh --list              # 只列清单
#   bash tools/dev/three_end_gate.sh --only a64,win      # 单点复跑
#   bash tools/dev/three_end_gate.sh --qlmc build/qlmc.exe --workdir /tmp/3end --jobs 6
#
# 产物
# ====
#   <workdir>/logs/<id>.log      每级完整日志
#   <workdir>/summary.json       机器可读摘要（status/rc/seconds/log/tools）
#   <workdir>/summary.tsv        同上、制表符版本
#   <workdir>/a64_summary.txt    run_a64_gates.sh 自己的摘要（若跑了 a64 级）

set -u

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
PYTHON=${PYTHON:-python3}
QLMC=${QLMC:-build/qlmc.exe}
WORKDIR=${QUELMARA_GATE_WORKDIR:-/tmp/three_end_gate}
JOBS=4
FULL=0
LIST=0
VERBOSE=0
ONLY=""

BASE_LEVELS=(a64 win elf_diff sweep bootstrap)
FULL_LEVELS=(qlmc_test)
ALL_LEVELS=("${BASE_LEVELS[@]}" "${FULL_LEVELS[@]}" gfx)

usage() {
  sed -n '2,80p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
}

while [ $# -gt 0 ]; do
  case "$1" in
    --qlmc) QLMC=${2:?--qlmc 需要参数}; shift 2 ;;
    --workdir) WORKDIR=${2:?--workdir 需要参数}; shift 2 ;;
    --jobs) JOBS=${2:?--jobs 需要参数}; shift 2 ;;
    --only) ONLY=${2:?--only 需要参数}; shift 2 ;;
    --full) FULL=1; shift ;;
    --list) LIST=1; shift ;;
    --verbose) VERBOSE=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "未知参数：$1（--help 看用法）" >&2; exit 2 ;;
  esac
done

if [ "$LIST" = 1 ]; then
  echo "三端完整测试清单（默认 ${BASE_LEVELS[*]}；--full 追加 ${FULL_LEVELS[*]}）："
  echo "  a64        12 级 A64/图形/统一核心门禁（run_a64_gates.sh；gfx 在第 4 级）"
  echo "  win        Windows PE 套件（tests/run_win_tests.py，Linux 上走 wine）"
  echo "  elf_diff   PE↔ELF 产物差分（tests/elf_diff.py）"
  echo "  sweep      A64 执行级全量扫描（tools/dev/a64_exec_sweep.py）"
  echo "  bootstrap  自举不动点 q1==q2==q3==冻结编译器"
  echo "  qlmc_test  qlmc 全套差分（tests/qlmc_test.py，--full 才跑）"
  echo "  gfx        三端图形矩阵单跑（默认由 a64 第 4 级覆盖）"
  exit 0
fi

case "$QLMC" in
  /*) QLMC_ABS="$QLMC" ;;
  *)  QLMC_ABS="$ROOT/$QLMC" ;;
esac
if [ ! -f "$QLMC_ABS" ]; then
  echo "FAIL：找不到 qlmc：$QLMC_ABS" >&2
  echo "      先构建：$PYTHON tools/stage0/qlm_cli.py build bootstrap/qlmc/qlmc.qma --target win -o build/qlmc.exe" >&2
  exit 2
fi

LOGDIR="$WORKDIR/logs"
mkdir -p "$LOGDIR" || { echo "FAIL：无法创建 $LOGDIR" >&2; exit 2; }
TSV="$WORKDIR/summary.tsv"
: > "$TSV"

have() { command -v "$1" >/dev/null 2>&1; }

# PE 产物在 Linux 上靠 wine；ELF 直接跑（自举 q1/q2/q3 都是 PE，因为 --target win）
QLMC_IS_ELF=0
if [ "$(od -An -tx1 -N4 "$QLMC_ABS" 2>/dev/null | tr -d ' \n')" = "7f454c46" ]; then
  QLMC_IS_ELF=1
fi
# 跑任意一份编译器产物：ELF 直接 exec，PE 走 wine
run_exe() {
  local exe=$1
  shift
  if [ "$(od -An -tx1 -N4 "$exe" 2>/dev/null | tr -d ' \n')" = "7f454c46" ]; then
    "$exe" "$@"
  else
    wine "$exe" "$@"
  fi
}
run_qlmc() { run_exe "$QLMC_ABS" "$@"; }

selected() {
  local id=$1
  if [ -z "$ONLY" ]; then
    for x in "${BASE_LEVELS[@]}"; do [ "$x" = "$id" ] && return 0; done
    if [ "$FULL" = 1 ]; then
      for x in "${FULL_LEVELS[@]}"; do [ "$x" = "$id" ] && return 0; done
    fi
    return 1
  fi
  case ",$ONLY," in *",$id,"*) return 0 ;; *) return 1 ;; esac
}

# 每级依赖的外部工具：缺了就 SKIP（不跑出一份"看起来绿"的假 PASS）
level_tools() {
  case "$1" in
    a64) echo "wine qemu-aarch64 Xvfb" ;;
    win) echo "wine" ;;
    elf_diff) echo "wine" ;;
    sweep) echo "qemu-aarch64" ;;
    bootstrap) echo "wine" ;;
    qlmc_test) echo "wine" ;;
    gfx) echo "wine Xvfb qemu-aarch64" ;;
  esac
}

missing_tools() {
  local missing=""
  for t in $(level_tools "$1"); do
    have "$t" || missing="$missing $t"
  done
  echo "${missing# }"
}

level_cmd() {
  case "$1" in
    a64)      echo "$PYTHON -c skip" ;;  # 由 run_level 特判（要传 workdir/summary）
    win)      echo "$PYTHON tests/run_win_tests.py" ;;
    elf_diff) echo "$PYTHON tests/elf_diff.py" ;;
    sweep)    echo "$PYTHON tools/dev/a64_exec_sweep.py --qlmc $QLMC_ABS --jobs $JOBS --workdir $WORKDIR/sweep" ;;
    qlmc_test) echo "$PYTHON tests/qlmc_test.py --qlmc $QLMC_ABS" ;;
    gfx)      echo "$PYTHON tests/gfx_test.py" ;;
  esac
}

RECORDS=()

record() { # id status rc seconds log note
  RECORDS+=("$1	$2	$3	$4	$5	${6:-}")
}

run_level() {
  local id=$1
  local missing
  missing=$(missing_tools "$id")
  if [ -n "$missing" ]; then
    local msg="缺工具：$missing（不冒充 PASS）"
    record "$id" "SKIP" "-" "0.0" "$LOGDIR/$id.log" "$msg"
    printf '%s\n' "SKIP：$msg" > "$LOGDIR/$id.log"
    echo "[$id] SKIP   $msg"
    return
  fi

  local log="$LOGDIR/$id.log"
  local t0 t1 secs rc
  t0=$(date +%s.%N)
  echo "---- [$id] $(date -u +%H:%M:%SZ) ----" >> "$log"

  if [ "$id" = bootstrap ]; then
    local B="$WORKDIR/bootstrap"
    mkdir -p "$B"
    rm -f "$B/q1.exe" "$B/q2.exe" "$B/q3.exe"
    run_qlmc build bootstrap/qlmc/qlmc.qma --target win -o "$B/q1.exe" >> "$log" 2>&1
    local rc1=$?
    run_exe "$B/q1.exe" build bootstrap/qlmc/qlmc.qma --target win -o "$B/q2.exe" >> "$log" 2>&1
    local rc2=$?
    run_exe "$B/q2.exe" build bootstrap/qlmc/qlmc.qma --target win -o "$B/q3.exe" >> "$log" 2>&1
    local rc3=$?
    local m0 m1 m2 m3
    m0=$(md5sum "$QLMC_ABS" | cut -d' ' -f1)
    m1=$(md5sum "$B/q1.exe" 2>/dev/null | cut -d' ' -f1)
    m2=$(md5sum "$B/q2.exe" 2>/dev/null | cut -d' ' -f1)
    m3=$(md5sum "$B/q3.exe" 2>/dev/null | cut -d' ' -f1)
    {
      echo "qlmc  $QLMC_ABS  $m0"
      echo "q1    $B/q1.exe   $m1"
      echo "q2    $B/q2.exe   $m2"
      echo "q3    $B/q3.exe   $m3"
      stat -c '%n %s' "$QLMC_ABS" "$B/q1.exe" "$B/q2.exe" "$B/q3.exe" 2>/dev/null
    } >> "$log"
    # v5.69：判据分两段。
    #
    # ① **不动点**（必须成立）：q1 == q2 == q3 —— 编译器编出的自己再编自己，
    #    产物逐字节不变。这是自举的定义，也是 `gate_all` 的 bootstrap 级
    #    （q1 == q2）与 `bootstrap_test [3]`（stage-2 == stage-3）钉住的同一件事。
    # ② **发布编译器对齐**（v5.69 起区分开记录）：q1 是否 **等于**
    #    `build/qlmc.exe`。它**不是**自举的定义：`build/qlmc.exe` 常常是
    #    **stage-0 直接冷编**出来的（`qlm_cli.py build … --target win`），
    #    而 stage-0 自己就是另一个编译器——两条不同的代码生成路径编同一份源码，
    #    产物差几个字节是常态。v5.69 实测：qlmc `8918ad1d`、q1..q3 `fcd729bc`，
    #    q1==q2==q3 成立而 q1≠qlmc，旧判据因此**误报 FAIL**。
    #
    # 所以：① 决定 PASS/FAIL；② 只写进摘要备注（`q1==qlmc` / `q1≠qlmc`），
    # 不改判据、不跳过红项 —— 历史上很多版本两者恰好相等（那时 `build/qlmc.exe`
    # 就是 stage-1 自举产物），所以这条备注有排障价值。
    local fixed=0
    if [ "$rc1" = 0 ] && [ "$rc2" = 0 ] && [ "$rc3" = 0 ] &&
       [ -n "$m1" ] && [ "$m1" = "$m2" ] && [ "$m2" = "$m3" ]; then
      fixed=1
    fi
    local note
    if [ "$m1" = "$m0" ]; then note="q1==qlmc"; else note="q1≠qlmc（发布编译器由 stage-0 冷编，非本判据）"; fi
    t1=$(date +%s.%N)
    secs=$(awk -v a="$t0" -v b="$t1" 'BEGIN{printf "%.2f", b-a}')
    if [ "$fixed" = 1 ]; then
      record "$id" "PASS" 0 "$secs" "$log" "不动点 q1==q2==q3=$m1；qlmc=$m0（$note）"
      echo "[$id] PASS   ${secs}s  md5 q1==q2==q3=$m1  qlmc=$m0（$note）"
    else
      record "$id" "FAIL" 1 "$secs" "$log" "不动点失败：qlmc=$m0 q1=$m1 q2=$m2 q3=$m3"
      echo "[$id] FAIL   ${secs}s  见 $log"
    fi
    return
  fi

  if [ "$id" = a64 ]; then
    bash tools/dev/run_a64_gates.sh --qlmc "$QLMC_ABS" \
         --workdir "$WORKDIR/a64" --summary-out "$WORKDIR/a64_summary.txt" \
         >> "$log" 2>&1
    rc=$?
    t1=$(date +%s.%N)
    secs=$(awk -v a="$t0" -v b="$t1" 'BEGIN{printf "%.2f", b-a}')
    local note=""
    if [ -f "$WORKDIR/a64_summary.txt" ]; then
      note=$(grep -E "PASS|FAIL|SKIP" "$WORKDIR/a64_summary.txt" | tail -3 | tr '\n' ' ')
    fi
    if [ "$rc" = 0 ]; then
      record "$id" "PASS" "$rc" "$secs" "$log" "12 级（含 gfx 第 4 级）"
      echo "[$id] PASS   ${secs}s  摘要 $WORKDIR/a64_summary.txt"
    else
      record "$id" "FAIL" "$rc" "$secs" "$log" "见 $log"
      echo "[$id] FAIL   ${secs}s  见 $log"
    fi
    return
  fi

  # 其余级别：按 level_cmd 直接跑
  local cmd
  cmd=$(level_cmd "$id")
  eval "$cmd" >> "$log" 2>&1
  rc=$?
  t1=$(date +%s.%N)
  secs=$(awk -v a="$t0" -v b="$t1" 'BEGIN{printf "%.2f", b-a}')
  if [ "$rc" = 0 ]; then
    record "$id" "PASS" "$rc" "$secs" "$log" ""
    echo "[$id] PASS   ${secs}s  $log"
  else
    record "$id" "FAIL" "$rc" "$secs" "$log" "见 $log"
    echo "[$id] FAIL   ${secs}s  见 $log"
  fi
}

echo "================================================================"
echo "三端完整测试（three_end_gate）"
echo "  root     = $ROOT"
echo "  qlmc     = $QLMC_ABS（md5 $(md5sum "$QLMC_ABS" | cut -d' ' -f1)）"
echo "  workdir  = $WORKDIR（日志 $LOGDIR）"
echo "  levels   = $( [ -z "$ONLY" ] && { echo "${BASE_LEVELS[*]}"; [ "$FULL" = 1 ] && echo "${FULL_LEVELS[*]}"; } || echo "$ONLY" )"
echo "  tools    = wine=$(have wine && echo yes || echo no) qemu=$(have qemu-aarch64 && echo yes || echo no) Xvfb=$(have Xvfb && echo yes || echo no)"
echo "================================================================"

for id in "${ALL_LEVELS[@]}"; do
  selected "$id" || continue
  run_level "$id"
done

{
  echo -e "id\tstatus\trc\tseconds\tlog\tnote"
  for r in "${RECORDS[@]}"; do echo -e "$r"; done
} > "$TSV"

"$PYTHON" - "$TSV" "$WORKDIR/summary.json" "$QLMC_ABS" "$JOBS" <<'PY'
import hashlib, json, shutil, subprocess, sys, time
tsv, out, qlmc, jobs = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]


def ver(cmd):
    """工具版本首行；缺工具返回 None（摘要里如实留空，不猜）。"""
    if shutil.which(cmd[0]) is None:
        return None
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
    except Exception:
        return None
    line = ((r.stdout or "") + (r.stderr or "")).strip().splitlines()
    return line[0] if line else None


rows = []
with open(tsv, encoding="utf-8") as f:
    next(f)
    for line in f:
        p = line.rstrip("\n").split("\t")
        if len(p) < 5:
            continue
        rows.append({"id": p[0], "status": p[1], "rc": p[2],
                     "seconds": float(p[3] or 0), "log": p[4],
                     "note": p[5] if len(p) > 5 else ""})
fail = sum(1 for r in rows if r["status"] == "FAIL")
skip = sum(1 for r in rows if r["status"] == "SKIP")
passed = sum(1 for r in rows if r["status"] == "PASS")
with open(qlmc, "rb") as f:
    h = hashlib.md5(f.read()).hexdigest()
doc = {
    "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    "qlmc": qlmc, "qlmc_md5": h, "jobs": int(jobs),
    "host": {"python": sys.version.split()[0],
             "gcc": ver(["gcc", "--version"]),
             "wine": ver(["wine", "--version"]),
             "qemu_aarch64": ver(["qemu-aarch64", "--version"])},
    "levels": rows,
    "summary": {"pass": passed, "fail": fail, "skip": skip},
    "exit_code": 0 if fail == 0 else 1,
}
with open(out, "w", encoding="utf-8") as f:
    json.dump(doc, f, ensure_ascii=False, indent=2)
print("\nsummary: %d PASS / %d FAIL / %d SKIP -> %s"
      % (passed, fail, skip, out))
PY

fail=0
for r in "${RECORDS[@]}"; do
  case "$r" in *"	FAIL	"*) fail=1 ;; esac
done
exit "$fail"
