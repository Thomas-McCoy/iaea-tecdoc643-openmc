#!/bin/bash
# Fresh core, 31 blade positions, ENDF/B-VII.1 and VIII.0. Run it on each machine:
#   Improv login: C and D (1 node), D3 (3 nodes), D6 (6 nodes)
#   Bebop login:  E (4 nodes), F (6 nodes), G (12 nodes)
#
#   PROJECT=<LCRC project> bash submit.sh             normal queues
#   PROJECT=<LCRC project> bash submit.sh backfill    allocation used up or expired
# Optional: MAIL_TO=<address> for mail when jobs end
#           ONLY="D3 D6"      submit just these cases
#           DRY=1             print the qsub lines, submit nothing
# Real jobs wait for a short test and are dropped by PBS if it fails. The
# multi-node jobs have their own test, so a network problem can't stop C and D.
set -euo pipefail
cd "$(dirname "$0")"
[ -f data/endfb71/cross_sections.xml ] || { echo "Run setup.sh first"; exit 1; }
A="-A ${PROJECT:?set PROJECT to the LCRC project name} ${MAIL_TO:+-m ae -M $MAIL_TO}"

case "${MACHINE:-$(hostname -f 2>/dev/null || hostname)}" in
    *improv*|ilogin*) M=improv; CORES=128; TQ=debug;  Q=compute; ONE="C D"; MULTI="D3:3 D6:6" ;;
    *bebop*|*bdw*)    M=bebop;  CORES=36;  TQ=bdwall; Q=bdwall;  ONE="";    MULTI="E:4 F:6 G:12" ;;
    *) echo "Can't tell which machine this is. Add MACHINE=improv or MACHINE=bebop"; exit 1 ;;
esac
W=08:00:00
if [ "${1:-}" = backfill ]; then TQ=backfill; Q=backfill; W=04:00:00; fi

LIBS=""
for lib in 71 80; do
    if [ -f data/endfb$lib/cross_sections.xml ]; then LIBS="$LIBS $lib"; else echo "no endfb$lib data, skipped"; fi
done
want() { [ -z "${ONLY:-}" ] || [[ " $ONLY " == *" $1 "* ]]; }
send() {    # send LABEL qsub-arguments: submit, print and keep the job ID in J
    local label=$1; shift
    if [ "${DRY:-0}" = 1 ]; then J="<$label>"; echo "qsub $A $*"; else J=$(qsub $A "$@"); echo "$label  $J"; fi
}
nodes() { echo "select=$1:ncpus=$CORES:mpiprocs=$CORES"; }

T=""
for c in $ONE; do
    want $c || continue
    if [ -z "$T" ]; then
        send test71 -q $TQ -l walltime=00:30:00 -N test71 -v TEST=1,LIB=71 fresh.pbs; T=$J
    fi
    for lib in $LIBS; do
        send $c$lib -q $Q -l walltime=$W -W depend=afterok:$T -N $c$lib -v CASE=$c,LIB=$lib fresh.pbs
    done
done

T=""
for cn in $MULTI; do
    c=${cn%:*}; n=${cn#*:}
    want $c || continue
    if [ -z "$T" ]; then
        send testmulti -q $TQ -l $(nodes 2) -l walltime=00:30:00 -N testmulti -v TEST=1,CASE=$M,LIB=71 multinode.pbs; T=$J
    fi
    for lib in $LIBS; do
        send ${c}_$lib -q $Q -l $(nodes $n) -l walltime=$W -W depend=afterok:$T -N ${c}_$lib -v CASE=$c,LIB=$lib multinode.pbs
    done
done
[ "${DRY:-0}" = 1 ] || qstat -u "$USER"
