"""Check core.py's depletion restart on a small pin cell.

Everything except the model is the real code path: core.run_depletion() with
build_model() replaced by a two-material UO2 pin cell. Needs a library with the
main fuel, xenon and iodine nuclides, and a depletion chain:

    OPENMC_CROSS_SECTIONS=... python tests/test_restart.py --chain FILE [--ranks 2]

Three runs of the same 3-step schedule are compared:
    whole    not interrupted
    stopped  clean stop after step 1 (--stop-after), then --restart
    killed   process killed during step 3, then --restart
A restart draws different random numbers, so k is compared within statistics.
"""
import argparse
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'model'))
DAYS = [1.0, 1.0, 2.0]
POWER = 500.0       # W for ~4.6 g of uranium: strong xenon


def pin_cell(cfg):
    import openmc
    import core
    core.resolve_cross_sections(cfg)
    fuel = []
    for i in range(2):
        m = openmc.Material(i + 1, name=f'fuel{i}', temperature=294)
        m.add_nuclide('U235', 0.04)
        m.add_nuclide('U238', 0.96)
        m.add_nuclide('O16', 2.0)
        m.set_density('g/cm3', 10.4)
        m.depletable, m.volume = True, np.pi * 0.4**2 / 2
        fuel.append(m)
    water = openmc.Material(3, temperature=294)
    water.add_nuclide('H1', 2.0)
    water.add_nuclide('O16', 1.0)
    water.set_density('g/cm3', 1.0)
    water.add_s_alpha_beta('c_H_in_H2O')
    r = openmc.ZCylinder(r=0.4)
    x = openmc.XPlane(0.0)
    box = openmc.model.RectangularPrism(1.3, 1.3, boundary_type='reflective')
    z0, z1 = (openmc.ZPlane(z, boundary_type='reflective') for z in (-0.5, 0.5))
    z = +z0 & -z1
    geom = openmc.Geometry([openmc.Cell(fill=fuel[0], region=-r & -x & z),
                            openmc.Cell(fill=fuel[1], region=-r & +x & z),
                            openmc.Cell(fill=water, region=+r & -box & z)])
    s = openmc.Settings(particles=cfg.particles, batches=cfg.batches,
                        inactive=cfg.inactive, temperature={'method': 'nearest',
                                                            'tolerance': 1000.0})
    return openmc.Model(geom, openmc.Materials(fuel + [water]), s)


def child(a):
    import openmc.deplete
    import core
    core.build_model = pin_cell
    if a.kill_at:
        call, n = openmc.deplete.CoupledOperator.__call__, [0]

        def dying(self, *args):
            n[0] += 1
            if n[0] == a.kill_at:
                os._exit(9)
            return call(self, *args)
        openmc.deplete.CoupledOperator.__call__ = dying
    core.run_depletion(core.CoreConfig(
        particles=2000, batches=70, inactive=20, chain_file=a.chain,
        power_w=a.power, output_dir=a.out, restart=a.restart,
        stop_after_h=a.stop_after, substeps=a.substeps,
        depletion_timesteps=[(d, 'd') for d in DAYS]))


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--chain', required=True)
    p.add_argument('--ranks', type=int, default=1)
    p.add_argument('--substeps', type=int, default=1)
    p.add_argument('--out')
    p.add_argument('--restart', action='store_true')
    p.add_argument('--stop-after', type=float)
    p.add_argument('--kill-at', type=int)
    p.add_argument('--power', type=float, default=POWER)
    a = p.parse_args()
    if a.out:
        return child(a)

    import h5py
    from openmc.deplete import Results
    tmp = pathlib.Path(tempfile.mkdtemp(prefix='restart_'))
    failed = []

    def check(name, ok, detail=''):
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}  {detail}", flush=True)
        if not ok:
            failed.append(name)

    def run(case, *extra):
        cmd = [sys.executable, __file__, '--chain', a.chain, '--substeps',
               str(a.substeps), '--out', str(tmp / case), *extra]
        if a.ranks > 1:
            cmd = ['mpiexec', '-n', str(a.ranks), '--oversubscribe'] + cmd
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        return r.returncode, r.stdout + r.stderr

    def load(path):
        with h5py.File(path, 'r') as f:
            return {k: f[k][...] for k in ('time', 'eigenvalues', 'number',
                                           'reaction rates')}

    print(f'{a.ranks} rank(s), substeps {a.substeps}, {tmp}')
    # Independent runs go side by side
    pool = ThreadPoolExecutor(3)
    first = {c: pool.submit(run, c, *x) for c, x in (
        ('whole', []), ('stopped', ['--stop-after', '1e-6']),
        ('killed', ['--kill-at', '6']))}
    first = {c: f.result() for c, f in first.items()}
    for c, (rc, log) in first.items():
        if not (tmp / c / 'depletion_results.h5').exists():
            sys.exit(f'{c}: no results, exit {rc}\n{log[-3000:]}')
    before = {c: load(tmp / c / 'depletion_results.h5') for c in first}
    loaded = {c: np.asarray(Results(tmp / c / 'depletion_results.h5')[-1].rates)
              for c in first}
    second = {c: pool.submit(run, c, '--restart') for c in ('stopped', 'killed')}
    second = {c: f.result() for c, f in second.items()}

    rc, log = first['whole']
    check('whole: finishes', rc == 0 and 'depletion complete' in log, log[-800:] if rc else '')
    whole = before['whole']
    k, sd = whole['eigenvalues'].T
    print('  k whole   ', ' '.join(f'{x:.4f}+/-{s:.4f}' for x, s in zip(k, sd)))
    check('xenon visibly lowers k', k[0] - k[1] > 10 * np.hypot(sd[0], sd[1]),
          f'{(k[1] - k[0]) * 1e5:+.0f} pcm in the first day')
    n_ranks_seen = log.count('[core] depletion:')
    check('only rank 0 prints', n_ranks_seen == 1, f'{n_ranks_seen} banner(s)')

    points = 2
    for case in ('stopped', 'killed'):
        rc, log = first[case]
        check(f'{case}: first part ends as intended',
              (rc == 0 and 'continue with --restart' in log) if case == 'stopped'
              else rc != 0, f'exit {rc}')
        h5, old, rates = tmp / case / 'depletion_results.h5', before[case], loaded[case]
        check(f'{case}: {points} points saved', len(old['time']) == points,
              old['time'].tolist())
        check(f'{case}: loaded rates are nonzero and equal the saved ones',
              rates.any() and np.array_equal(rates, old['reaction rates'][-1]),
              f'shape {rates.shape}, {np.count_nonzero(rates)} nonzero')

        rc, log = second[case]
        check(f'{case}: restart finishes', rc == 0 and 'depletion complete' in log,
              log[-1500:] if rc else '')
        after, bak = load(h5), load(f'{h5}.bak01')
        check(f'{case}: backup equals the file before the restart',
              all(np.array_equal(bak[x], old[x]) for x in old))
        # The last saved point is written again, with its rates scaled to power
        check(f'{case}: saved points unchanged',
              np.array_equal(after['eigenvalues'][:points], old['eigenvalues'])
              and np.array_equal(after['number'][:points], old['number']))
        check(f'{case}: same time points as whole',
              np.array_equal(after['time'], whole['time']))
        k2, sd2 = after['eigenvalues'].T
        z = (k2 - k) / np.hypot(sd, sd2)
        print(f'  k {case:8}', ' '.join(f'{x:.4f}+/-{s:.4f}' for x, s in zip(k2, sd2)))
        check(f'{case}: k agrees with whole within 4 sigma', np.abs(z).max() < 4,
              'sigma: ' + ' '.join(f'{x:+.1f}' for x in z))

    rc, log = run('stopped', '--restart')
    check('complete run is skipped', rc == 0 and 'already complete' in log
          and not (tmp / 'stopped/depletion_results.h5.bak02').exists(), f'exit {rc}')
    rc, log = run('stopped', '--restart', '--power', '400')
    check('changed power is refused', rc != 0 and 'power_w: saved' in log, f'exit {rc}')
    rc, log = run('stopped')
    check('reusing the folder without --restart is refused',
          rc != 0 and 'refusing to write' in log, f'exit {rc}')
    with h5py.File(tmp / 'killed/depletion_results.h5', 'a') as f:
        del f['reaction rates']
    rc, log = run('killed', '--restart')
    check('file without rates is refused', rc != 0 and 'no reaction rates' in log,
          f'exit {rc}')

    if failed:
        print(f'FAILED: {len(failed)} (files kept in {tmp})')
        return 1
    shutil.rmtree(tmp)
    print('ALL CHECKS PASSED')
    return 0


if __name__ == '__main__':
    sys.exit(main())
