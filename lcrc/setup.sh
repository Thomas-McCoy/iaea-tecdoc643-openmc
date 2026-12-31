#!/bin/bash
# Run once on an Improv login node, in this folder:  bash setup.sh
# Everything lands in this folder. Safe to run again: finished parts are skipped.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p data

echo "== 1/4 OpenMC 0.16.0 with Open MPI"
if [ ! -x env/bin/openmc ]; then
    if [ ! -x mf/bin/conda ]; then
        curl -fL -o miniforge.sh https://github.com/conda-forge/miniforge/releases/latest/download/Miniforge3-Linux-x86_64.sh
        bash miniforge.sh -b -p "$PWD/mf"
    fi
    mf/bin/conda create -y -q -p "$PWD/env" --file openmc-0.16.0.lock
fi
export PATH="$PWD/env/bin:$PATH" PYTHONNOUSERSITE=1
openmc --version | head -1

echo "== 2/4 model commit"
git -C .. describe --always --dirty

index() {   # index FOLDER: write cross_sections.xml for a folder of .h5 files
    python - "$1" <<'P'
import glob, sys, openmc.data
lib = openmc.data.DataLibrary()
for f in sorted(glob.glob(sys.argv[1] + '/*.h5')):
    lib.register_file(f)
lib.export_to_xml(sys.argv[1] + '/cross_sections.xml')
P
}

echo "== 3/4 ENDF/B-VII.1 (the 14 files this model reads)"
D=data/endfb71
if [ ! -f $D/cross_sections.xml ]; then
    mkdir -p $D
    U=https://raw.githubusercontent.com/openmc-data-storage/ENDF-B-VII.1-NNDC/70ae5246d1ce56330035979b7b6c32b4a252156f/h5_files/neutron
    while read -r _ f; do curl -fsS --retry 3 -o "$D/$f" "$U/$f"; done < endfb71.sha256
    (cd $D && sha256sum --quiet -c ../../endfb71.sha256)
    index $D
fi
OPENMC_CROSS_SECTIONS=$PWD/$D/cross_sections.xml python run_fresh.py --case check --lib 71 --out /dev/null --check | tail -1

echo "== 4/4 ENDF/B-VIII.0 (official OpenMC library, large download)"
if [ ! -f data/endfb80/cross_sections.xml ]; then
    mkdir -p data/unpack80
    if curl -fL --retry 3 -o data/endfb80.tar.xz https://anl.box.com/shared/static/uhbxlrx7hvxqw27psymfbhi7bx7s6u6a.xz \
       && tar -xJf data/endfb80.tar.xz -C data/unpack80 \
       && X=$(find "$PWD/data/unpack80" -name cross_sections.xml | head -1) && [ -n "$X" ]; then
        ln -sfn "$(dirname "$X")" data/endfb80
    else
        echo "VIII.0 download failed. VII.1 is ready, so submit.sh will send VII.1 only."
        echo "Run setup.sh again later to retry."
        exit 0
    fi
fi
OPENMC_CROSS_SECTIONS=$PWD/data/endfb80/cross_sections.xml python run_fresh.py --case check --lib 80 --out /dev/null --check | tail -1
echo "Setup finished. Next: PROJECT=<LCRC project> bash submit.sh"
