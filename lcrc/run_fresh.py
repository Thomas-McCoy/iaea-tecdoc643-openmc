#!/usr/bin/env python
"""Fresh-core runs (case matrix 1-3) of the TECDOC-643 OpenMC model on the
case-matrix basis: every material at 294 K, nearest-temperature data,
2 x 20 fuel zones per plate, natural carbon, 500,000 x 250 (50 inactive), seed 1.

The model files are NOT edited. They are set up for real temperatures, 2 x 10
zones and split carbon, so the two switches in materials.py are changed in
memory and the temperatures are set before the geometry is built.

Positions are blade withdrawal d in cm: 60 = rods out, 0 = rods in.
A finished position is skipped, so resubmitting a job continues it.
"""
import argparse
import csv
import json
import math
import os
import pathlib
import re
import subprocess
import sys
import time
import types

HERE = pathlib.Path(__file__).resolve().parent
MODEL = pathlib.Path(os.environ.get('MODEL_DIR', HERE.parent / 'model'))
SWEEP = [60, 0] + list(range(2, 60, 2))          # cases 1 and 2 first, then case 3
# Model 2 k-eff from openmc-mcnp-comparison_all-fresh.html
REF = {('71', 60): (1.19835, 0.00010), ('71', 0): (0.98268, 0.00010),
       ('80', 60): (1.19723, 0.00010), ('80', 0): (0.98204, 0.00010)}
FIELDS = ['case', 'lib', 'd_cm', 'insertion_pct', 'k', 'k_sd', 'dk_ref_pcm', 'dk_sd_pcm',
          'ranks', 'threads', 'wall_s', 'total_s', 'init_s', 'transport_s', 'active_s',
          'rate_active', 'particles', 'batches', 'inactive', 'carbon', 'openmc',
          'git', 'host', 'jobid', 'xs']


def load_materials(natural_carbon):
    """Import the repo's materials.py with its own switches set to the run basis."""
    src = (MODEL / 'materials.py').read_text()
    for name, val in (('USE_NATURAL_CARBON', natural_carbon), ('N_AXIAL_ZONES', 20)):
        src, n = re.subn(rf'(?m)^{name}\s*=\s*\w+', f'{name} = {val}', src)
        if n != 1:
            sys.exit(f'materials.py: expected one "{name} =" line, found {n}')
    mod = types.ModuleType('materials')
    mod.__file__ = str(MODEL / 'materials.py')
    sys.modules['materials'] = mod
    exec(compile(src, mod.__file__, 'exec'), mod.__dict__)
    for m in mod.materials:
        m.temperature = 294.0                    # zoned fuel is cloned from these
    return mod


def build(d, a, carbon):
    import core
    cfg = core.CoreConfig(
        blade_insertion_percent=100.0 * (1.0 - d / 60.0), particles=a.particles,
        batches=a.batches, inactive=a.inactive, seed=1, depletion_zoning=True,
        temperature={'method': 'nearest', 'default': 294.0, 'tolerance': 1000.0})
    model = core.build_model(cfg)
    model.settings.sourcepoint = {'write': False}    # no 500k-site source bank on disk
    mats = list(model.materials)
    got = (len(mats), sum(m.name.startswith('fuel_') for m in mats),
           {m.temperature for m in mats},
           {n for m in mats for n in m.get_nuclides() if n[0] == 'C' and n[1:].isdigit()})
    if got != (24567, 24560, {294.0}, carbon):
        sys.exit(f'model is not on the run basis: {got}')
    return model, cfg


def grab(log, label):
    m = re.search(rf'{label}\s*[|=]\s*([\d.eE+-]+)', log)
    return float(m.group(1)) if m else math.nan


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--case', required=True)
    p.add_argument('--lib', required=True, choices=['71', '80'])
    p.add_argument('--out', required=True, type=pathlib.Path)
    p.add_argument('--ranks', type=int, default=1)
    p.add_argument('--threads', type=int, default=1)
    p.add_argument('--positions', default='')
    p.add_argument('--particles', type=int, default=500000)
    p.add_argument('--batches', type=int, default=250)
    p.add_argument('--inactive', type=int, default=50)
    p.add_argument('--check', action='store_true', help='build one model and stop')
    a = p.parse_args()

    import openmc
    import openmc.data
    xs = os.environ['OPENMC_CROSS_SECTIONS']
    names = {n for l in openmc.data.DataLibrary.from_xml(xs).libraries for n in l['materials']}
    carbon = {'C0'} if 'C0' in names else {'C12', 'C13'}
    load_materials('C0' in names)
    sys.path.insert(0, str(MODEL))
    if a.check:
        build(60, a, carbon)
        print(f'CHECK OK: endfb{a.lib}, carbon {sorted(carbon)}, 24,560 fuel zones, 294 K')
        return 0

    git = subprocess.run(['git', '-C', str(MODEL), 'describe', '--always', '--dirty'],
                         capture_output=True, text=True).stdout.strip() or 'unknown'
    a.out.mkdir(parents=True, exist_ok=True)
    table = a.out / 'results.csv'
    for d in ([float(x) for x in a.positions.split(':')] if a.positions else SWEEP):
        run = a.out / f'd{d:04.1f}'
        if (run / 'done.json').exists():
            print(f'd={d:g} cm already done, skipped', flush=True)
            continue
        run.mkdir(exist_ok=True)
        model, cfg = build(d, a, carbon)
        model.export_to_model_xml(run / 'model.xml')
        cmd = ['openmc', '-s', str(a.threads)]
        if a.ranks > 1:
            cmd = ['mpiexec', '-n', str(a.ranks), '--map-by', f'slot:PE={a.threads}',
                   '--bind-to', 'core'] + cmd
        print(f'd={d:g} cm: {" ".join(cmd)}', flush=True)
        t0 = time.perf_counter()
        with open(run / 'openmc.log', 'w') as f:
            rc = subprocess.run(cmd, cwd=run, stdout=f, stderr=subprocess.STDOUT).returncode
        wall = time.perf_counter() - t0
        log = (run / 'openmc.log').read_text()
        sp = run / f'statepoint.{a.batches}.h5'
        if rc or not sp.exists():
            print(log[-2500:], f'\nFAILED d={d:g} cm, exit code {rc}', flush=True)
            return 1
        ranks = grab(log, 'MPI Processes')
        ranks = 1 if math.isnan(ranks) else int(ranks)
        threads = int(grab(log, 'OpenMP Threads'))
        with openmc.StatePoint(sp) as s:
            k, sd = s.keff.nominal_value, s.keff.std_dev
        row = dict(case=a.case, lib=f'endfb{a.lib}', d_cm=d,
                   insertion_pct=cfg.blade_insertion_percent, k=f'{k:.6f}', k_sd=f'{sd:.6f}',
                   dk_ref_pcm='', dk_sd_pcm='', ranks=ranks, threads=threads,
                   wall_s=f'{wall:.1f}', total_s=grab(log, 'Total time elapsed'),
                   init_s=grab(log, 'Total time for initialization'),
                   transport_s=grab(log, 'Time in transport only'),
                   active_s=grab(log, 'Time in active batches'),
                   rate_active=grab(log, r'Calculation Rate \(active\)'),
                   particles=a.particles, batches=a.batches, inactive=a.inactive,
                   carbon='+'.join(sorted(carbon)), openmc=openmc.__version__, git=git,
                   host=os.uname().nodename, jobid=os.environ.get('PBS_JOBID', ''), xs=xs)
        note, bad = '', False
        if (a.lib, d) in REF:
            r, rs = REF[a.lib, d]
            dk, ds = (k - r) * 1e5, math.hypot(sd, rs) * 1e5
            row['dk_ref_pcm'], row['dk_sd_pcm'] = f'{dk:.1f}', f'{ds:.1f}'
            note = f'  vs comparison {dk:+.0f} +/- {ds:.0f} pcm'
            if abs(dk) > 200 + 4 * ds:
                note += '  <-- TOO FAR, STOP AND CHECK'
                bad = True
        if (ranks, threads) != (a.ranks, a.threads):
            note += f'  <-- ran {ranks} x {threads}, asked {a.ranks} x {a.threads}'
            bad = True
        new = not table.exists()
        with open(table, 'a', newline='') as f:
            w = csv.DictWriter(f, FIELDS)
            if new:
                w.writeheader()
            w.writerow(row)
        print(f'd={d:g} cm: k = {k:.5f} +/- {sd:.5f}  {wall:.0f} s  '
              f'{ranks} ranks x {threads} threads{note}', flush=True)
        if bad:
            return 2
        (run / 'done.json').write_text(json.dumps(row, indent=1))
    print(f'finished: {table}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
