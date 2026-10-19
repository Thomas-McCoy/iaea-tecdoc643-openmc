"""
figures/make_tables.py
----------------------
LaTeX tables for Section 2 of the manuscript, generated from the model and
checked against the cross-validation workbook.

    sec2_1_core.tex    Section 2.1 core configuration: Quantity | Model | TECDOC | Source
    sec2_1_map.tex     Section 2.1 element map of the 6 x 7 lattice

Every Model value is imported from model/ — nothing is retyped here. Every
quantity has one PROVENANCE entry naming its workbook row (looked up by the
row's label, so inserted rows cannot misalign it), its tag, and where the
TECDOC reference value comes from. The TECDOC column is read from the
workbook's TECDOC column, never typed.

THE WORKBOOK IS AUTHORITATIVE. Before anything is written, each Model value
must equal both the workbook's OpenMC and MCNP-model cells within that row's
Tol % (text rows: exactly), and the element map must equal the workbook's
Positions tab cell for cell. Any mismatch aborts with a list of every failure
and writes nothing.

    python figures/make_tables.py
    python figures/make_tables.py --workbook PATH --out-dir PATH

Needs openpyxl (not a model dependency). This script is excluded from the
deliverable sync: it reads a workbook that is not in the repository.
"""

import argparse
import contextlib
import io
import os
import subprocess
import sys

THIS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(THIS_DIR)
sys.path.insert(0, os.path.join(REPO_ROOT, 'model'))

# geometry.py builds a default geometry at import and prints one line per
# control element; keep the table output readable.
with contextlib.redirect_stdout(io.StringIO()):
    from geometry import (PITCH_X, PITCH_Y, N_LAT_X, N_LAT_Y, CORE_MAP,
                          CORE_MAP_COLS, core_map_label, POOL_WATER_THICK,
                          POOL_HALF_X, POOL_HALF_Y, CORE_TOP, CORE_BOTTOM)
    from core import CoreConfig

try:
    import openpyxl
except ImportError:
    sys.exit("make_tables.py needs openpyxl to read the workbook: "
             "pip install openpyxl")

DEFAULT_WORKBOOK = '~/overleaf/model_cross_validation_9.xlsx'
DEFAULT_OUT_DIR = '~/overleaf/manuscript/tables'

TYPE_NAME = {'S': 'SFE', 'C': 'CFE', 'F': 'FT', 'G': 'GR'}


def _count(token):
    return sum(row.count(token) for row in CORE_MAP)


def _lattice_text():
    # The workbook's wording for this row; the numbers are the model's.
    return f"{N_LAT_X} x {N_LAT_Y} lattice ({N_LAT_X * N_LAT_Y})"


# One entry per table row. 'rows' are Geometry-tab labels, one per model value.
# 'tag' is the provenance of the MODEL value; the TECDOC column is reference.
PROVENANCE = [
    dict(quantity=r'Lattice pitch, $x$ / $y$ (cm)',
         rows=['Lattice pitch (X)', 'Lattice pitch (Y)'],
         model=[PITCH_X, PITCH_Y], tag=r'\prvMCNP',
         tecdoc_ref='A-2 Table 1, lattice pitch'),
    dict(quantity='Standard fuel elements (SFE)',
         rows=['Number of standard fuel elements'],
         model=[_count('S')], tag=r'\prvMCNP',
         tecdoc_ref='A-2 Table 1, number of standard fuel elements'),
    dict(quantity='Control fuel elements (CFE)',
         rows=['Number of control fuel elements'],
         model=[_count('C')], tag=r'\prvMCNP',
         tecdoc_ref='A-2 Table 1, number of control fuel elements'),
    dict(quantity='Flux traps (FT)',
         rows=['Number of flux traps'],
         model=[_count('F')], tag=r'\prvMCNP',
         tecdoc_ref='A-2 Table 1, irradiation channels (core center, core edge)'),
    dict(quantity='Graphite reflector positions (GR)',
         rows=['Number of graphite reflector positions'],
         model=[_count('G')], tag=r'\prvMCNP',
         tecdoc_ref=None),
    dict(quantity='Positions',
         rows=['Core / lattice positions'],
         model=[_lattice_text()], tag=r'\prvMCNP',
         tecdoc_ref='A-2 Table 1, active core geometry; grid plate'),
    dict(quantity='Lateral pool water, each side (cm)',
         rows=['Lateral pool water, each side'],
         model=[POOL_WATER_THICK], tag=r'\prvMCNP',
         tecdoc_ref=None),
    dict(quantity=r'Model envelope, $x \times y \times z$ (cm)',
         rows=['Model dimension (X)', 'Model dimension (Y)', 'Model dimension (Z)'],
         model=[2 * POOL_HALF_X, 2 * POOL_HALF_Y, CORE_TOP - CORE_BOTTOM],
         tag=r'\prvMCNP', tecdoc_ref=None),
    dict(quantity='Core power (MW)',
         rows=['Core power'],
         model=[CoreConfig().power_w / 1e6], tag=r'\prvMCNP',
         tecdoc_ref='A-2 Table 1, steady-state power level'),
]

for _p in PROVENANCE:
    assert len(_p['rows']) == len(_p['model']), _p['quantity']
assert _count('S') + _count('C') + _count('F') + _count('G') == N_LAT_X * N_LAT_Y


# -----------------------------------------------------------------------------
# Workbook checks
# -----------------------------------------------------------------------------

def _row_index(ws):
    """label -> row for the labels PROVENANCE uses. The workbook repeats some
    labels in different sections (e.g. 'Number of fuel plates' for SFE and
    CFE); only a repeat of a label used here is an error."""
    wanted = {label for p in PROVENANCE for label in p['rows']}
    seen = {}
    for r in range(1, ws.max_row + 1):
        label = ws.cell(r, 1).value
        if label in wanted:
            seen.setdefault(label, []).append(r)
    ambiguous = {k: v for k, v in seen.items() if len(v) > 1}
    if ambiguous:
        raise SystemExit(f"workbook: row labels used by PROVENANCE appear more "
                         f"than once, lookup is ambiguous: {ambiguous}")
    return {k: v[0] for k, v in seen.items()}


def _equal(model, cell, tol_pct):
    if isinstance(model, str) or isinstance(cell, str):
        return model == cell
    if cell is None:
        return False
    if cell == 0:
        return model == 0
    return abs(model - cell) / abs(cell) * 100 <= (tol_pct or 0)


def check_workbook(wb):
    """Every model value vs. the workbook's OpenMC and MCNP cells. Returns the
    TECDOC reference values per quantity; raises SystemExit on any mismatch."""
    ws = wb['Geometry']
    idx = _row_index(ws)
    failures, tecdoc = [], {}
    for p in PROVENANCE:
        refs = []
        for label, mv in zip(p['rows'], p['model']):
            r = idx.get(label)
            if r is None:
                failures.append(f"no Geometry row labelled {label!r}")
                continue
            C, D, E, H = (ws.cell(r, c).value for c in (3, 4, 5, 8))
            for name, cell in (('OpenMC', D), ('MCNP model', E)):
                if not _equal(mv, cell, H):
                    failures.append(f"Geometry row {r} {label!r}: model {mv!r} "
                                    f"!= {name} {cell!r} (Tol {H} %)")
            refs.append(C)
        if p['tecdoc_ref'] is None and any(c not in (None, '') for c in refs):
            failures.append(f"{p['quantity']}: workbook has a TECDOC value {refs} "
                            f"but PROVENANCE names no TECDOC source")
        if p['tecdoc_ref'] is not None and any(c in (None, '') for c in refs):
            failures.append(f"{p['quantity']}: PROVENANCE cites {p['tecdoc_ref']!r} "
                            f"but the workbook TECDOC cell is blank")
        tecdoc[p['quantity']] = refs

    pos = wb['Positions']
    for j, col in enumerate(CORE_MAP_COLS):
        if pos.cell(4, 2 + j).value != col:
            failures.append(f"Positions header column {j}: {pos.cell(4, 2 + j).value!r} != {col!r}")
    for i, row in enumerate(CORE_MAP):
        if pos.cell(5 + i, 1).value != i + 1:
            failures.append(f"Positions row label {i}: {pos.cell(5 + i, 1).value!r} != {i + 1}")
        for j, token in enumerate(row):
            want = f"{TYPE_NAME[token]} ({core_map_label(i, j)})"
            have = pos.cell(5 + i, 2 + j).value
            if have != want:
                failures.append(f"Positions {CORE_MAP_COLS[j]}{i + 1}: workbook {have!r}, model {want!r}")

    if failures:
        raise SystemExit("WORKBOOK MISMATCH — nothing written:\n  " + "\n  ".join(failures))
    return tecdoc


# -----------------------------------------------------------------------------
# LaTeX
# -----------------------------------------------------------------------------

def _tex_value(v):
    """Numbers as the model holds them (no rounding); 'a x b' text as a product."""
    if isinstance(v, str):
        out = []
        for word in v.split(' / '):
            parts = word.split(' ')
            if len(parts) >= 3 and parts[1] == 'x':
                word = f"${parts[0]} \\times {parts[2]}$ " + ' '.join(parts[3:])
            out.append(word.strip())
        return ' / '.join(out)
    return f"{v:g}"


def _join(values, product):
    if all(v in (None, '') for v in values):
        return '---'
    sep = r' $\times$ ' if product else ' / '
    return sep.join(_tex_value(v) for v in values)


def _header(source):
    sha = subprocess.run(['git', '-C', REPO_ROOT, 'rev-parse', '--short', 'HEAD'],
                         capture_output=True, text=True).stdout.strip() or 'unknown'
    dirty = subprocess.run(['git', '-C', REPO_ROOT, 'status', '--porcelain', '--',
                            'model', 'figures/make_tables.py'],
                           capture_output=True, text=True).stdout.strip()
    return (f"% Generated by figures/make_tables.py @ {sha}{'-dirty' if dirty else ''}\n"
            f"% from model/ and {os.path.basename(source)}. Do not edit by hand.\n")


def core_table(tecdoc, source):
    lines = [_header(source), r'\begin{tabular}{@{}llll@{}}', r'\toprule',
             r'Quantity & Model & TECDOC & Source \\', r'\midrule']
    for p in PROVENANCE:
        product = p['quantity'].startswith('Model envelope')
        lines.append(f"{p['quantity']} & {_join(p['model'], product)} & "
                     f"{_join(tecdoc[p['quantity']], product)} & {p['tag']} \\\\")
    lines += [r'\bottomrule', r'\end{tabular}', '']
    return '\n'.join(lines)


def map_table(source):
    cols = 'c' * (len(CORE_MAP_COLS) + 1)
    lines = [_header(source), f'\\begin{{tabular}}{{@{{}}{cols}@{{}}}}', r'\toprule',
             ' & '.join([''] + list(CORE_MAP_COLS)) + r' \\', r'\midrule']
    for i, row in enumerate(CORE_MAP):
        lines.append(' & '.join([str(i + 1)] + [TYPE_NAME[t] for t in row]) + r' \\')
    lines += [r'\bottomrule', r'\end{tabular}', '']
    return '\n'.join(lines)


def main(argv=None):
    p = argparse.ArgumentParser(description='Section 2 manuscript tables')
    p.add_argument('--workbook', default=DEFAULT_WORKBOOK,
                   help=f'cross-validation workbook (default {DEFAULT_WORKBOOK})')
    p.add_argument('--out-dir', default=DEFAULT_OUT_DIR,
                   help=f'where the .tex tables go (default {DEFAULT_OUT_DIR})')
    a = p.parse_args(argv)
    workbook = os.path.expanduser(a.workbook)
    out_dir = os.path.expanduser(a.out_dir)

    wb = openpyxl.load_workbook(workbook)          # formulas kept; values are inputs
    tecdoc = check_workbook(wb)
    print(f"workbook check passed: {len(PROVENANCE)} quantities, "
          f"{sum(len(q['rows']) for q in PROVENANCE)} rows, Positions tab "
          f"{N_LAT_X} x {N_LAT_Y}  ({os.path.basename(workbook)})")

    os.makedirs(out_dir, exist_ok=True)
    for name, text in (('sec2_1_core.tex', core_table(tecdoc, workbook)),
                       ('sec2_1_map.tex', map_table(workbook))):
        path = os.path.join(out_dir, name)
        with open(path, 'w') as fh:
            fh.write(text)
        print(f"wrote {path}")


if __name__ == '__main__':
    main()
