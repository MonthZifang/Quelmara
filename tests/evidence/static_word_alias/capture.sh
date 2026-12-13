#!/usr/bin/env bash
# static_word 槽位别名 —— 三个症状的采集脚本（改前 / 改后用**同一套**命令）
#
# 用法：
#   tests/evidence/static_word_alias/capture.sh <qlmc.exe> <输出目录>
# 例：
#   tests/evidence/static_word_alias/capture.sh build/impl/qlmc.exe \
#       tests/evidence/static_word_alias/pre
#
# 采集三种"泛型模板登记覆盖编译器私有 static_word 槽"的可观测后果：
#   1. --trace 被吃掉（槽 10 = SW_TRACE）
#   2. --heap-mb 被吃掉（槽 8 = SW_HEAPMB）
#   3. str 越界检查被静默关掉（槽 9 = SW_NOBOUNDS）—— 安全性缺陷
#
# 每个症状都配一个**没有泛型**的对照组，证明触发器是"有没有泛型模板"，
# 而不是程序形状的差异。
set -u

QLMC=${1:?用法: capture.sh <qlmc.exe> <outdir>}
OUT=${2:?用法: capture.sh <qlmc.exe> <outdir>}

HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../../.." && pwd)
QLMC=$(cd "$(dirname "$QLMC")" && pwd)/$(basename "$QLMC")
mkdir -p "$OUT"
OUT=$(cd "$OUT" && pwd)
BUILD="$OUT/exe"
mkdir -p "$BUILD"

# PE 产物在 Linux 上必须**显式走 wine**：直接 exec 会被 binfmt_misc 的 `MZ`
# handler 插一层 argv，qlmc 把 `build` 当成源文件名（与 tests/qlmc_test.py 同因）。
if [ "$(uname -s)" = "Linux" ]; then
    QLM_RUN=(wine)
    EXE_RUN=(wine)
else
    QLM_RUN=()
    EXE_RUN=()
fi
export WINEDEBUG=-all

summary="$OUT/summary.txt"
: > "$summary"
echo "# static_word 槽位别名 —— 症状实测（qlmc = $QLMC）" >> "$summary"
echo "# 采集时间: $(date -u +%Y-%m-%dT%H:%M:%SZ)" >> "$summary"
echo "# qlmc sha256: $(sha256sum "$QLMC" | cut -d' ' -f1)" >> "$summary"
echo >> "$summary"

# ---------------------------------------------------------------------------
# 1. --trace
# ---------------------------------------------------------------------------
for tag in gen plain; do
    src="$HERE/prog_${tag}_trace.qma"
    exe="$BUILD/ev_${tag}_trace.exe"
    log="$OUT/trace_${tag}.stderr"
    "${QLM_RUN[@]}" "$QLMC" build "$src" --trace -o "$exe" > "$OUT/trace_${tag}.stdout" 2> "$log"
    brc=$?
    [ "$brc" -eq 0 ] || { echo "[1] trace/${tag}: 编译失败 rc=$brc（见 trace_${tag}.stderr）" >&2; exit 2; }
    n=$(grep -c '^\[trace\]' "$log" || true)
    echo "[1] trace/${tag}: --trace 输出 [trace] 行数 = $n（原始 stderr: trace_${tag}.stderr）" >> "$summary"
done
echo >> "$summary"

# ---------------------------------------------------------------------------
# 2. --heap-mb 123
# ---------------------------------------------------------------------------
for tag in gen plain; do
    src="$HERE/prog_${tag}_heap.qma"
    exe="$BUILD/ev_${tag}_heap.exe"
    "${QLM_RUN[@]}" "$QLMC" build "$src" --heap-mb 123 -o "$exe" > "$OUT/heap_${tag}.build.log" 2>&1
    [ $? -eq 0 ] || { echo "[2] heap/${tag}: 编译失败（见 heap_${tag}.build.log）" >&2; exit 2; }
    "${EXE_RUN[@]}" "$exe" > "$OUT/heap_${tag}.stdout" 2> "$OUT/heap_${tag}.stderr"
    rc=$?
    echo "[2] heap/${tag}: --heap-mb 123 → 程序打印 heap_limit_mb() = $(head -1 "$OUT/heap_${tag}.stdout")（rc=$rc，原始: heap_${tag}.stdout）" >> "$summary"
done
echo >> "$summary"

# ---------------------------------------------------------------------------
# 3. 泛型 + s[9] 越界
# ---------------------------------------------------------------------------
for tag in gen plain; do
    src="$HERE/prog_${tag}_oob.qma"
    exe="$BUILD/ev_${tag}_oob.exe"
    "${QLM_RUN[@]}" "$QLMC" build "$src" -o "$exe" > "$OUT/oob_${tag}.build.log" 2>&1
    [ $? -eq 0 ] || { echo "[3] oob/${tag}: 编译失败（见 oob_${tag}.build.log）" >&2; exit 2; }
    "${EXE_RUN[@]}" "$exe" > "$OUT/oob_${tag}.stdout" 2> "$OUT/oob_${tag}.stderr"
    rc=$?
    stdout=$(tr '\n' '|' < "$OUT/oob_${tag}.stdout")
    diag=$(grep -c 'index out of bounds' "$OUT/oob_${tag}.stderr" || true)
    echo "[3] oob/${tag}: rc=$rc stdout=[$stdout] 诊断行数=$diag" >> "$summary"
done

cat "$summary"
