#!/bin/bash
# Data for depletion. Run once per library on a login node, after setup.sh:
#   bash setup_deplete.sh 71        ENDF/B-VII.1   (1.7 GB download)
#   bash setup_deplete.sh 80        ENDF/B-VIII.0  (3.4 GB; reuses setup.sh's copy)
#
# Depletion needs cross sections for every nuclide that builds up, so the 14
# files setup.sh gets for VII.1 are not enough. This gets the full official
# library and its THERMAL depletion chain (links from openmc.org/data).
# Safe to run again: finished parts are skipped.
set -euo pipefail
cd "$(dirname "$0")"
LIB=${1:-}
BOX=https://anl.box.com/shared/static
case "$LIB" in
    71) TAR=9igk353zpy8fn9ttvtrqgzvw1vtejoz6.xz  CHAIN=os1u896bwsbopurpgas72bi6aij2zzdc.xml
        SHA=d3981ad9d8f51136d81492ac71fbd9fc719e9502480986f73c340a8852dfbd92 ;;
    80) TAR=uhbxlrx7hvxqw27psymfbhi7bx7s6u6a.xz  CHAIN=nyezmyuofd4eqt6wzd626lqth7wvpprr.xml
        SHA=98bf49c92c821280087ee180763ce11b849be5faf5c2ff8ef8a3cd90bd93e87e ;;
    *)  echo "usage: bash setup_deplete.sh 71|80"; exit 2 ;;
esac
[ -x env/bin/openmc ] || { echo "Run setup.sh first"; exit 1; }
export PATH="$PWD/env/bin:$PATH" PYTHONNOUSERSITE=1
mkdir -p data

echo "== 1/3 full ENDF/B library $LIB"
FULL=data/full$LIB
if [ ! -f $FULL/cross_sections.xml ]; then
    if [ "$LIB" = 80 ] && [ -f data/endfb80/cross_sections.xml ]; then
        ln -sfn endfb80 $FULL
    else
        mkdir -p data/unpack_full$LIB
        if [ ! -f data/full$LIB.tar.xz ]; then
            curl -fL --retry 3 -o data/full$LIB.part $BOX/$TAR
            mv data/full$LIB.part data/full$LIB.tar.xz
        fi
        tar -xJf data/full$LIB.tar.xz -C data/unpack_full$LIB
        X=$(find "$PWD/data/unpack_full$LIB" -name cross_sections.xml | head -1)
        [ -n "$X" ] || { echo "no cross_sections.xml in the download"; exit 1; }
        ln -sfn "$(dirname "$X")" $FULL
        rm data/full$LIB.tar.xz
    fi
fi

echo "== 2/3 thermal chain"
C=data/chain_endfb${LIB}_pwr.xml
[ -f $C ] || curl -fL --retry 3 -o $C.part $BOX/$CHAIN
[ -f $C ] || { echo "$SHA  $C.part" | sha256sum --quiet -c && mv $C.part $C; }

echo "== 3/3 check"
python - $FULL/cross_sections.xml $C <<'P'
import sys, xml.etree.ElementTree as ET, openmc.data
lib = openmc.data.DataLibrary.from_xml(sys.argv[1]).libraries
have = {n for l in lib if l['type'] == 'neutron' for n in l['materials']}
chain = {n.get('name') for n in ET.parse(sys.argv[2]).getroot()}
need = {'U235', 'U238', 'Pu239', 'Pu240', 'Pu241', 'Xe135', 'I135', 'Sm149', 'Pm149'}
if need - have or need - chain:
    sys.exit(f'missing: library {sorted(need - have)}, chain {sorted(need - chain)}')
print(f'{len(have)} nuclides with cross sections, {len(chain)} in the chain, '
      f'{len(have & chain)} in both')
P
echo "Ready. Next: submit_deplete.sh (see README.md)"
