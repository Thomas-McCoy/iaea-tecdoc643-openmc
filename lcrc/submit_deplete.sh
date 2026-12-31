#!/bin/bash
# Submit a depletion run as a chain of 72 h jobs. Run setup_deplete.sh first.
#
#   PROJECT=<LCRC project> LIB=71 RANKS=8 THREADS=16 AXIAL_ZONES=10 TEMP=294 \
#       SUBSTEPS=1 bash submit_deplete.sh [test]
#
# "test" sends one short job with two 1-day steps that reports peak memory and
# the results size per point. Do that first, then set GB_PER_POINT to what it says.
#
# These have no default, because the final settings are not decided:
#   LIB 71 or 80; RANKS x THREADS; AXIAL_ZONES; TEMP in K, or "model"; SUBSTEPS
# Optional:
#   PARTICLES BATCHES INACTIVE    core.py's defaults if unset
#   JOBS=4          jobs in the chain. Each continues the one before it, and
#                   does nothing if the run is already complete.
#   RUN_NAME=...    run folder under runs/
#   GB_PER_POINT    measured results size per saved point, GB
#   NODE_GB=256     node memory (check it for your nodes)
#   TEST_WALL=01:00:00  TEST_QUEUE=debug
#   DRY=1           print the qsub commands only
# A failed job ends the chain. Fix the cause and submit the same line again.
set -euo pipefail
cd "$(dirname "$0")"
MODE=${1:-run}
case "$MODE" in run|test) ;; *) echo "usage: bash submit_deplete.sh [test]"; exit 2 ;; esac
for v in PROJECT LIB RANKS THREADS AXIAL_ZONES TEMP SUBSTEPS; do
    [ -n "${!v:-}" ] || { echo "set $v (see the top of this file)"; exit 2; }
done
case "$LIB" in 71|80) ;; *) echo "LIB must be 71 or 80"; exit 2 ;; esac
[ -f "data/full$LIB/cross_sections.xml" ] && [ -f "data/chain_endfb${LIB}_pwr.xml" ] \
    || { echo "Run first: bash setup_deplete.sh $LIB"; exit 1; }
[ $((RANKS * THREADS)) -le 128 ] || { echo "RANKS x THREADS is over 128 cores"; exit 2; }
JOBS=${JOBS:-4} NODE_GB=${NODE_GB:-256}
STOP_H=71                  # of 72; core.py also keeps its own margin per step
STEPS=25                   # kyle-400d

# On a restart every rank loads the whole results file.
MATS=$((614 * 2 * AXIAL_ZONES))
if [ -n "${GB_PER_POINT:-}" ]; then FROM=measured; else
    FROM="estimate: 1.3 GB at 24,560 materials"
    GB_PER_POINT=$(awk "BEGIN{printf \"%.3f\", 1.3 * $MATS / 24560}")
fi
NEED=$(awk "BEGIN{printf \"%.0f\", $STEPS * $GB_PER_POINT * $RANKS}")
echo "$MATS fuel materials. Memory to load the results on a late restart:"
echo "  $STEPS steps x $GB_PER_POINT GB ($FROM) x $RANKS ranks per node = $NEED GB, node has $NODE_GB GB"
if awk "BEGIN{exit !($STEPS * $GB_PER_POINT * $RANKS > $NODE_GB)}"; then
    echo "  WARNING: that is more than the node has. Use fewer ranks and more threads."
fi

V="LIB=$LIB,RANKS=$RANKS,THREADS=$THREADS,AXIAL_ZONES=$AXIAL_ZONES,TEMP=$TEMP"
V="$V,SUBSTEPS=$SUBSTEPS,STOP_H=$STOP_H,PARTICLES=${PARTICLES:-},BATCHES=${BATCHES:-},INACTIVE=${INACTIVE:-}"
RUN_NAME=${RUN_NAME:-dep${LIB}_z${AXIAL_ZONES}_T${TEMP}_s${SUBSTEPS}}
sub() { if [ -n "${DRY:-}" ]; then echo "qsub $*" >&2; echo DRY; else qsub "$@"; fi; }

mkdir -p runs
if [ "$MODE" = test ]; then
    OUT=test2d_${RUN_NAME}_${RANKS}x${THREADS}_$(date +%m%d%H%M%S)
    J=$(sub -A "$PROJECT" -q "${TEST_QUEUE:-debug}" -l "walltime=${TEST_WALL:-01:00:00}" \
            -N dtest$LIB -v "TEST=1,OUT=$OUT,$V" deplete.pbs)
    echo "test  $J  ->  look for \"peak memory in use on the node\" and \"GB per point\" in dtest$LIB.o*"
    exit 0
fi
DEP=()
for i in $(seq "$JOBS"); do
    J=$(sub -A "$PROJECT" "${DEP[@]}" -N "dep$LIB-$i" -v "OUT=$RUN_NAME,$V" deplete.pbs)
    echo "job $i of $JOBS  $J  ->  runs/$RUN_NAME"
    DEP=(-W "depend=afterok:$J")
done
