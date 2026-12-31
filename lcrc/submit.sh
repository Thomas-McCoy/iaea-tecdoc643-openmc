#!/bin/bash
# PROJECT=<LCRC project> bash submit.sh            test job, then cases C and D on both libraries
# PROJECT=<LCRC project> bash submit.sh backfill   same, in the backfill queue (allocation used up or expired)
# For mail when jobs end:   also set MAIL_TO=<address>
# The production jobs wait for the test and are dropped by PBS if it fails.
set -euo pipefail
cd "$(dirname "$0")"
[ -f data/endfb71/cross_sections.xml ] || { echo "Run setup.sh first"; exit 1; }
A="-A ${PROJECT:?set PROJECT to the LCRC project name}"
MAIL="${MAIL_TO:+-m ae -M $MAIL_TO}"
if [ "${1:-}" = backfill ]; then
    TQ="-q backfill"; PQ="-q backfill -l walltime=04:00:00"
else
    TQ="-q debug"; PQ=""
fi
T=$(qsub $A $TQ $MAIL -l walltime=00:30:00 -N test71 -v TEST=1,LIB=71 fresh.pbs)
echo "test   $T"
for lib in 71 80; do
    [ -f data/endfb$lib/cross_sections.xml ] || { echo "no endfb$lib data, skipped"; continue; }
    for c in C D; do
        J=$(qsub $A $PQ $MAIL -W depend=afterok:$T -N $c$lib -v CASE=$c,LIB=$lib fresh.pbs)
        echo "$c$lib    $J"
    done
done
qstat -u "$USER"
