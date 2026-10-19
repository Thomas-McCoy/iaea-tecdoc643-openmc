"""
figures/make_tables.py
----------------------
LaTeX tables for Section 2 of the manuscript, generated from the model and
checked against the cross-validation workbook. One .tex per table:

    sec2_1_core.tex      2.1   core configuration
    sec2_1_map.tex       2.1   element map of the 6 x 7 lattice
    sec2_2_axial.tex     2.2   axial stack, bottom to top (cm)
    sec2_3_sfe.tex       2.3.1 standard fuel element (mm)
    sec2_3_cfe.tex       2.3.2 control fuel element (mm)
    sec2_3_gr.tex        2.3.3 graphite reflector element (mm)
    sec2_3_ft.tex        2.3.4 flux trap (mm)
    sec2_3_endbox.tex    2.3.5 end boxes (mm)
    sec2_4_<mat>.tex     2.4.x one per material: fuel, clad, aluminum,
                         water_core, water, graphite, b4c, end_box_homog

RULES
- Every Model value is imported from model/ (geometry, materials, core) —
  nothing is retyped here. Material compositions are also checked against
  docs/reference_materials.csv.
- Every imported value is asserted against its workbook row, found by label
  (scoped to the workbook section where a label repeats): it must equal BOTH
  the OpenMC and the MCNP-model cell within that row's Tol % (text rows:
  exactly). Those values are tagged \\prvMCNP.
- [DERIVED] values are computed here from values asserted above; the formula
  is in a comment next to each one and in a %-comment on the table row.
- The TECDOC column is read from the workbook's TECDOC column.
- All checks run before any file is written. One failure anywhere aborts the
  run with the full list and writes nothing.

    python figures/make_tables.py
    python figures/make_tables.py --workbook PATH --out-dir PATH

Needs openpyxl (not a model dependency). Excluded from the deliverable sync:
it reads a workbook that is not in the repository.
"""

import argparse
import contextlib
import csv
import io
import math
import os
import subprocess
import sys

THIS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(THIS_DIR)
sys.path.insert(0, os.path.join(REPO_ROOT, 'model'))

# geometry.py builds a default geometry at import, and the control-element
# builder prints one line per element; keep the table output readable.
with contextlib.redirect_stdout(io.StringIO()):
    import geometry as g
    import materials as mats
    from core import CoreConfig
    _CFE = g.make_control_fuel_element(0, withdrawn_fraction=0.0)
    _FT = g.make_flux_trap()

from openmc.data import AVOGADRO, atomic_mass, atomic_weight

try:
    import openpyxl
except ImportError:
    sys.exit("make_tables.py needs openpyxl to read the workbook: "
             "pip install openpyxl")

DEFAULT_WORKBOOK = '~/overleaf/model_cross_validation_10.xlsx'
DEFAULT_OUT_DIR = '~/overleaf/manuscript/tables'
REFERENCE_CSV = os.path.join(REPO_ROOT, 'docs', 'reference_materials.csv')

MCNP, DER = r'\prvMCNP', r'\prvDER'
TIMES = r' $\times$ '
DASH = '---'
MM = 10.0                       # cm -> mm unit factor
TYPE_NAME = {'S': 'SFE', 'C': 'CFE', 'F': 'FT', 'G': 'GR'}

FAILURES = []


def fail(msg):
    FAILURES.append(msg)


# =============================================================================
# Workbook access
# =============================================================================

class Workbook:
    """Rows found by label; a label that repeats must be scoped by section.

    A section header is a row with text in column A and nothing in B..E (the
    merged blue header rows). Every row belongs to the last header above it.
    """

    def __init__(self, path):
        self.path = path
        self.wb = openpyxl.load_workbook(path)        # formulas kept
        self.index = {}
        for ws in self.wb.worksheets:
            section, rows = None, {}
            for r in range(5, ws.max_row + 1):
                a = ws.cell(r, 1).value
                if not isinstance(a, str):
                    continue
                if all(ws.cell(r, c).value in (None, '') for c in range(2, 6)):
                    section = a
                    continue
                rows.setdefault(a, []).append((r, section))
            self.index[ws.title] = rows

    def _row(self, sheet, label, section):
        hits = self.index[sheet].get(label, [])
        if section is not None:
            hits = [h for h in hits if h[1] and h[1].startswith(section)]
        if len(hits) != 1:
            fail(f"{sheet}: label {label!r}"
                 f"{f' in section {section!r}' if section else ''} matches "
                 f"{len(hits)} rows — {[h[0] for h in hits]}")
            return None
        return hits[0][0]

    @staticmethod
    def _equal(model, cell, tol_pct):
        if isinstance(model, str) or isinstance(cell, str):
            return model == cell
        if cell is None:
            return False
        if cell == 0:
            return model == 0
        return abs(model - cell) / abs(cell) * 100 <= (tol_pct or 0)

    def check(self, sheet, label, model, section=None):
        """Assert model == OpenMC and MCNP-model cells; return the TECDOC cell."""
        r = self._row(sheet, label, section)
        if r is None:
            return None
        ws = self.wb[sheet]
        C, D, E, H = (ws.cell(r, c).value for c in (3, 4, 5, 8))
        for name, cell in (('OpenMC', D), ('MCNP model', E)):
            if not self._equal(model, cell, H):
                fail(f"{sheet} row {r} {label!r}: model {model!r} != {name} "
                     f"{cell!r} (Tol {H} %)")
        return C

    def tecdoc(self, sheet, label, section=None):
        r = self._row(sheet, label, section)
        return None if r is None else self.wb[sheet].cell(r, 3).value

    def spec(self, label, model):
        """Spec Verification tab: model-derived value vs its 'Model' cell."""
        r = self._row('Spec Verification', label, None)
        if r is None:
            return None
        ws = self.wb['Spec Verification']
        C, D, G = (ws.cell(r, c).value for c in (3, 4, 7))
        if not self._equal(model, D, G):
            fail(f"Spec Verification row {r} {label!r}: model {model:.4f} != {D!r} (Tol {G} %)")
        return C


def geo(W, label, model, section=None):
    return model, W.check('Geometry', label, model, section)


# =============================================================================
# Formatting
# =============================================================================

def _num(v, sig=6):
    return f"{v:.{sig}g}"


def _text(v):
    """Workbook text: 'a x b' products become $a \\times b$."""
    out = []
    for part in str(v).split(' / '):
        words = part.split(' ')
        if len(words) >= 3 and words[1] == 'x':
            part = f"${words[0]} \\times {words[2]}$ " + ' '.join(words[3:])
        out.append(part.strip())
    return ' / '.join(out)


def fmt(values, scale=1.0, sep=TIMES, sig=6):
    """Join values; numbers scaled, None -> '---', text kept."""
    if all(v in (None, '') for v in values):
        return DASH
    parts = []
    for v in values:
        if v in (None, ''):
            parts.append(DASH)
        elif isinstance(v, str):
            parts.append(_text(v))
        else:
            parts.append(_num(v * scale, sig))
    return sep.join(parts)


def header(source):
    sha = subprocess.run(['git', '-C', REPO_ROOT, 'rev-parse', '--short', 'HEAD'],
                         capture_output=True, text=True).stdout.strip() or 'unknown'
    dirty = subprocess.run(['git', '-C', REPO_ROOT, 'status', '--porcelain', '--',
                            'model', 'docs/reference_materials.csv',
                            'figures/make_tables.py'],
                           capture_output=True, text=True).stdout.strip()
    return (f"% Generated by figures/make_tables.py @ {sha}{'-dirty' if dirty else ''}\n"
            f"% from model/ and {os.path.basename(source)}. Do not edit by hand.\n")


def qmts_table(rows, source):
    """Quantity | Model | TECDOC | Source. rows: (quantity, model, tecdoc, tag[, formula])."""
    out = [header(source), r'\begin{tabular}{@{}llll@{}}', r'\toprule',
           r'Quantity & Model & TECDOC & Source \\', r'\midrule']
    for row in rows:
        q, m, t, tag = row[:4]
        line = f"{q} & {m} & {t} & {tag} \\\\"
        if len(row) > 4:
            line += f"  % = {row[4]}"
        out.append(line)
    out += [r'\bottomrule', r'\end{tabular}', '']
    return '\n'.join(out)


def _cross(name, derived, model, tol=1e-9):
    """A derived value must reproduce the model constant it corresponds to."""
    if abs(derived - model) > tol * max(1.0, abs(model)):
        fail(f"derived {name} = {derived!r} disagrees with the model ({model!r})")


# =============================================================================
# Material data shared by several tables
# =============================================================================

SAB_LABEL = {'c_Al27': 'Al-27', 'c_H_in_H2O': 'H in H2O', 'c_Graphite': 'graphite'}
NATURAL_C = 'C (natural)'

# material -> (workbook section prefix, {CSV nuclide: workbook row label})
MAT_ROWS = {
    'fuel': ('Fuel —', {'U235': 'U-235 number density', 'U238': 'U-238 number density',
                        'Al27': 'Al-27 number density (dispersion matrix)',
                        'Si28': 'Si-28 number density', 'Si29': 'Si-29 number density',
                        'Si30': 'Si-30 number density'}),
    'clad': ('Cladding —', {'Al27': 'Cladding Al-27 number density'}),
    'aluminum': ('Structural aluminum', {'Al27': 'Structural Al-27 number density'}),
    'water_core': ('Water — core coolant', {'H1': 'Core water H-1 number density',
                                            'O16': 'Core water O-16 number density'}),
    'water': ('Water — outer pool', {'H1': 'Outer-pool water H-1 number density',
                                     'O16': 'Outer-pool water O-16 number density'}),
    'graphite': ('Reflector — graphite', {NATURAL_C: 'Graphite carbon number density (total C)'}),
    'b4c': ('Control absorber', {'B10': 'B₄C B-10 number density',
                                 'B11': 'B₄C B-11 number density',
                                 NATURAL_C: 'B₄C carbon number density (total C)'}),
    'end_box_homog': ('End-box homogenized', {'Al27': 'End-box Al-27 number density',
                                              'H1': 'End-box H-1 number density',
                                              'O16': 'End-box O-16 number density'}),
}


def load_reference():
    ref = {}
    with open(REFERENCE_CSV, newline='') as fh:
        for row in csv.DictReader(fh):
            m = ref.setdefault(row['material'], {'nuclides': {}, 'T': float(row['temperature_K']),
                                                 'sab': row['thermal_scattering']})
            m['nuclides'][row['nuclide']] = float(row['atom_density_per_b_cm'])
    return ref


def model_densities(mat):
    """OpenMC atom densities with C12 + C13 (or C0) folded into 'C (natural)'."""
    ad = dict(mat.get_nuclide_atom_densities())
    carbon = sum(ad.pop(n) for n in ('C0', 'C12', 'C13') if n in ad)
    if carbon:
        ad[NATURAL_C] = carbon
    return ad


def checked_material(W, ref, name):
    """Model composition, asserted against the CSV and the workbook."""
    mat = getattr(mats, name)
    section, labels = MAT_ROWS[name]
    dens = model_densities(mat)
    if set(dens) != set(ref[name]['nuclides']) or set(dens) != set(labels):
        fail(f"{name}: nuclides model {sorted(dens)}, CSV {sorted(ref[name]['nuclides'])}, "
             f"workbook {sorted(labels)}")
    for nuc, N in dens.items():
        want = ref[name]['nuclides'].get(nuc)
        if want is None or abs(N - want) / want > 1e-6:
            fail(f"{name}: {nuc} model {N:.7e} vs reference CSV {want}")
        if nuc in labels:
            W.check('Materials', labels[nuc], N, section)
    W.check('Materials', 'Cell Temperature', mat.temperature, section)
    if abs(mat.temperature - ref[name]['T']) > 1e-9:
        fail(f"{name}: temperature model {mat.temperature} vs CSV {ref[name]['T']}")
    sab = ', '.join(SAB_LABEL[s[0]] for s in mat._sab) or 'none'
    W.check('Materials', 'Thermal scattering', sab, section)
    if sab != ref[name]['sab']:
        fail(f"{name}: thermal scattering model {sab!r} vs CSV {ref[name]['sab']!r}")
    return mat, dens, sab


def u235_mass_per_element(W, ref, n_plates):
    """U-235 grams in one element: N(U-235) * meat volume per plate * plates."""
    _, dens, _ = checked_material(W, ref, 'fuel')
    t, _ = geo(W, 'Fuel meat thickness', g.MEAT_THICK)
    w, _ = geo(W, 'Fuel meat width', g.MEAT_WIDTH)
    h, _ = geo(W, 'Fuel meat height', g.MEAT_HEIGHT)
    # m = N(U-235) [1/(b cm)] * 1e24 / N_A * M(U-235) * (t * w * h) * plates
    return dens['U235'] * 1e24 / AVOGADRO * atomic_mass('U235') * (t * w * h) * n_plates


# =============================================================================
# 2.1  Core configuration and lattice
# =============================================================================

def _count(token):
    return sum(row.count(token) for row in g.CORE_MAP)


def table_core(W, ref):
    rows = []
    px, tx = geo(W, 'Lattice pitch (X)', g.PITCH_X)
    py, ty = geo(W, 'Lattice pitch (Y)', g.PITCH_Y)
    rows.append((r'Lattice pitch, $x$ / $y$ (cm)', fmt([px, py], sep=' / '),
                 fmt([tx, ty], sep=' / '), MCNP))
    for q, label, tok in (('Standard fuel elements (SFE)', 'Number of standard fuel elements', 'S'),
                          ('Control fuel elements (CFE)', 'Number of control fuel elements', 'C'),
                          ('Flux traps (FT)', 'Number of flux traps', 'F'),
                          ('Graphite reflector positions (GR)', 'Number of graphite reflector positions', 'G')):
        n, t = geo(W, label, _count(tok))
        rows.append((q, fmt([n]), fmt([t]), MCNP))
    lattice = f"{g.N_LAT_X} x {g.N_LAT_Y} lattice ({g.N_LAT_X * g.N_LAT_Y})"
    v, t = geo(W, 'Core / lattice positions', lattice)
    rows.append(('Positions', fmt([v]), fmt([t]), MCNP))
    v, t = geo(W, 'Lateral pool water, each side', g.POOL_WATER_THICK)
    rows.append(('Lateral pool water, each side (cm)', fmt([v]), fmt([t]), MCNP))
    ex, tx = geo(W, 'Model dimension (X)', 2 * g.POOL_HALF_X)
    ey, ty = geo(W, 'Model dimension (Y)', 2 * g.POOL_HALF_Y)
    ez, tz = geo(W, 'Model dimension (Z)', g.CORE_TOP - g.CORE_BOTTOM)
    rows.append((r'Model envelope, $x \times y \times z$ (cm)', fmt([ex, ey, ez]),
                 fmt([tx, ty, tz]), MCNP))
    p, t = geo(W, 'Core power', CoreConfig().power_w / 1e6)     # W -> MW
    rows.append(('Core power (MW)', fmt([p]), fmt([t]), MCNP))
    return qmts_table(rows, W.path)


def table_map(W, ref):
    pos = W.wb['Positions']
    for j, col in enumerate(g.CORE_MAP_COLS):
        if pos.cell(4, 2 + j).value != col:
            fail(f"Positions header column {j}: {pos.cell(4, 2 + j).value!r} != {col!r}")
    for i, row in enumerate(g.CORE_MAP):
        if pos.cell(5 + i, 1).value != i + 1:
            fail(f"Positions row label {i}: {pos.cell(5 + i, 1).value!r} != {i + 1}")
        for j, token in enumerate(row):
            want = f"{TYPE_NAME[token]} ({g.core_map_label(i, j)})"
            if pos.cell(5 + i, 2 + j).value != want:
                fail(f"Positions {g.CORE_MAP_COLS[j]}{i + 1}: workbook "
                     f"{pos.cell(5 + i, 2 + j).value!r}, model {want!r}")
    cols = 'c' * (len(g.CORE_MAP_COLS) + 1)
    out = [header(W.path), f'\\begin{{tabular}}{{@{{}}{cols}@{{}}}}', r'\toprule',
           ' & '.join([''] + list(g.CORE_MAP_COLS)) + r' \\', r'\midrule']
    for i, row in enumerate(g.CORE_MAP):
        out.append(' & '.join([str(i + 1)] + [TYPE_NAME[t] for t in row]) + r' \\')
    out += [r'\bottomrule', r'\end{tabular}', '']
    return '\n'.join(out)


# =============================================================================
# 2.2  Axial stack (cm)
# =============================================================================

def table_axial(W, ref):
    Z, _ = geo(W, 'Model dimension (Z)', g.CORE_TOP - g.CORE_BOTTOM)
    PH, _ = geo(W, 'Fuel plate height', g.PLATE_HEIGHT)
    MH, tMH = geo(W, 'Fuel meat height', g.MEAT_HEIGHT)
    _, tEZ = geo(W, 'Element dimension (Z)', g.ELEM_Z)
    EB, tEB = geo(W, 'Homogenized region dimension (Z)', g.ENDBOX_HEIGHT)
    pool = (Z - PH - 2 * EB) / 2            # = (Z - plate height - 2 * end box) / 2
    clad = (PH - MH) / 2                    # = (plate height - meat height) / 2
    _cross('axial pool water', pool, g.POOL_WATER_AXIAL)
    _cross('clad extension', clad, g.CLAD_EXT)
    f_pool = '(model height - plate height - 2 x end box) / 2'
    f_clad = '(plate height - meat height) / 2'
    layers = [('Pool water', pool, None, 'pool water', DER, f_pool),
              ('End box', EB, tEB, 'end-box mixture', MCNP, None),
              ('Clad extension', clad, None, 'Al cladding', DER, f_clad),
              ('Active fuel', MH, f"{_num(tEZ)} (element)" if tEZ is not None else None,
               'fuel and structure', MCNP, None),
              ('Clad extension', clad, None, 'Al cladding', DER, f_clad),
              ('End box', EB, tEB, 'end-box mixture', MCNP, None),
              ('Pool water', pool, None, 'pool water', DER, f_pool)]
    out = [header(W.path), r'\begin{tabular}{@{}llllll@{}}', r'\toprule',
           r'Region & $z$ range & Thickness & TECDOC & Material & Source \\',   # all cm (caption)
           r'\midrule']
    z = -Z / 2                              # model bottom = -(model height) / 2
    for name, th, tec, material, tag, formula in layers:
        z1 = z + th                         # z ranges: cumulative sums from the bottom
        line = (f"{name} & ${z:+g}$ to ${z1:+g}$ & {_num(th)} & "
                f"{fmt([tec])} & {material} & {tag} \\\\")
        if formula:
            line += f"  % = {formula}"
        out.append(line)
        z = z1
    _cross('axial stack top', z, Z / 2)
    # Control-blade exception: verified on a built control element. Aluminum
    # in the blade's slot exists only ABOVE the absorber (the top clad cells).
    al_blade = sorted(c.name.split('_', 1)[1] for c in _CFE.cells.values()
                      if c.fill is mats.aluminum and 'blade' in c.name)
    if al_blade != ['blade_clad_slot_b', 'blade_clad_slot_t']:
        fail(f"blade aluminum cells are {al_blade}, expected top clad only")
    bt, _ = geo(W, 'Blade top cladding thickness', g.BLADE_TOP_CLAD)
    geo(W, 'Blade side / bottom cladding', 'none')
    out.append(f"Blade top clad & on the absorber & {_num(bt)} & "
               f"{DASH} & structural Al, top only & {MCNP} \\\\")
    out += [r'\bottomrule', r'\end{tabular}', '']
    return '\n'.join(out)


# =============================================================================
# 2.3.1  Standard fuel element (mm)
# =============================================================================

def table_sfe(W, ref):
    S = 'Standard fuel element'
    rows = []
    n, tn = geo(W, 'Number of fuel plates', g.N_PLATES_STD, S)
    rows.append(('Fuel plates', fmt([n]), fmt([tn]), MCNP))
    pi, tpi = geo(W, 'Fuel plate thickness (inner plates)', g.PLATE_THICK_INNER)
    po, tpo = geo(W, 'Fuel plate thickness (outer plates)', g.PLATE_THICK_OUTER)
    rows.append(('Plate thickness, inner / outer (mm)', fmt([pi, po], MM, ' / '),
                 fmt([tpi, tpo], MM, ' / '), MCNP))
    mt, tmt = geo(W, 'Fuel meat thickness', g.MEAT_THICK)
    mw, tmw = geo(W, 'Fuel meat width', g.MEAT_WIDTH)
    mh, tmh = geo(W, 'Fuel meat height', g.MEAT_HEIGHT)
    rows.append((r'Meat $t \times w \times h$ (mm)', fmt([mt, mw, mh], MM), fmt([tmt, tmw, tmh], MM), MCNP))
    ci, tci = geo(W, 'Clad thickness (inner plates)', g.CLAD_THICK_INNER)
    co, tco = geo(W, 'Clad thickness (outer plates)', g.CLAD_THICK_OUTER)
    rows.append(('Clad, inner / outer (mm)', fmt([ci, co], MM, ' / '), fmt([tci, tco], MM, ' / '), MCNP))
    pw, tpw = geo(W, 'Fuel plate width', g.ACTIVE_STACK_X)
    ph, tph = geo(W, 'Fuel plate height', g.PLATE_HEIGHT)
    rows.append((r'Plate width $\times$ height (mm)', fmt([pw, ph], MM), fmt([tpw, tph], MM), MCNP))
    edge = (pw - mw) / 2                    # = (plate width - meat width) / 2
    _cross('unfueled edge', edge, g.LATERAL_CLAD_MARGIN)
    rows.append(('Unfueled edge, each side (mm)', fmt([edge], MM), DASH, DER,
                 '(plate width - meat width) / 2'))
    rows.append(('Water channels', fmt([n - 1]), DASH, DER, 'plates - 1'))
    ch, tch = geo(W, 'Interior coolant channel thickness', g.WATER_CHAN_THICK)
    rows.append(('Water channel thickness (mm)', fmt([ch], MM), fmt([tch], MM), MCNP))
    ow, tow = geo(W, 'Exterior coolant channel thickness', g.STD_END_WATER)
    rows.append(('Outer water channel (mm)', fmt([ow], MM), fmt([tow], MM), MCNP))
    st, tst = geo(W, 'Side plate thickness', g.SIDE_PLATE_THICK)
    sw, tsw = geo(W, 'Side plate width', g.ELEM_Y)
    sl, tsl = geo(W, 'Side plate length', g.ELEM_Z)
    rows.append((r'Side plate $t \times w \times h$ (mm)', fmt([st, sw, sl], MM), fmt([tst, tsw, tsl], MM), MCNP))
    ex, tex = geo(W, 'Element dimension (X)', g.ELEM_X)
    ey, tey = geo(W, 'Element dimension (Y)', g.ELEM_Y)
    ez, tez = geo(W, 'Element dimension (Z)', g.ELEM_Z)
    rows.append((r'Element envelope, $x \times y \times z$ (mm)', fmt([ex, ey, ez], MM),
                 fmt([tex, tey, tez], MM), MCNP))
    stack = 2 * po + (n - 2) * pi + (n - 1) * ch   # = 2 outer + (n-2) inner + (n-1) channels
    _cross('plate stack', stack, g.STD_STACK_HEIGHT)
    rows.append(('Plate stack, total (mm)', fmt([stack], MM), DASH, DER,
                 '2 x outer plate + 21 x inner plate + 22 x channel'))
    m = u235_mass_per_element(W, ref, n)
    t = W.spec('U-235 loading per standard element', m)
    rows.append((r'$^{235}$U per element (g)', f"{m:.2f}", fmt([t]), DER,
                 'N(U-235) x meat volume x plates'))
    return qmts_table(rows, W.path)


# =============================================================================
# 2.3.2  Control fuel element (mm)
# =============================================================================

def table_cfe(W, ref):
    C = 'Control element'
    rows = []
    n, tn = geo(W, 'Number of fuel plates', g.N_CTRL_FUEL_PLATES, C)
    ptype = f"all inner-type ({_num(g.PLATE_THICK_INNER)} / {_num(g.CLAD_THICK_INNER)})"
    geo(W, 'CFE fuel plates (type)', ptype)
    pi, _ = geo(W, 'Fuel plate thickness (inner plates)', g.PLATE_THICK_INNER)
    ci, _ = geo(W, 'Clad thickness (inner plates)', g.CLAD_THICK_INNER)
    rows.append(('Fuel plates (all inner-type)', fmt([n]), fmt([tn]), MCNP))
    rows.append(('Fuel plate / clad thickness (mm)', fmt([pi, ci], MM, ' / '), DASH, MCNP))
    names = [c.name.split('_', 1)[1] for c in _CFE.cells.values()]
    n_guides = sum(nm in ('guide_bottom', 'guide_top', 'slider_bottom', 'slider_top') for nm in names)
    n_blades = sum(nm in ('absorber_bottom', 'absorber_top') for nm in names)
    ng, tng = geo(W, 'Number of unfueled plates', n_guides)
    rows.append(('Al guide plates', fmt([ng]), fmt([tng]), MCNP))
    gt, tgt = geo(W, 'Unfueled plate thickness', g.CTRL_AL_PLATE_THICK)
    gw, tgw = geo(W, 'Unfueled plate width', g.CTRL_FUEL_WIDTH_X)
    gh, tgh = geo(W, 'Unfueled plate height', g.PLATE_HEIGHT)
    rows.append((r'Guide plate $t \times w \times h$ (mm)', fmt([gt, gw, gh], MM), fmt([tgt, tgw, tgh], MM), MCNP))
    nb, tnb = geo(W, 'Number of control blades', n_blades)
    rows.append(('Absorber blades', fmt([nb]), fmt([tnb]), MCNP))
    bt, tbt = geo(W, 'Absorber (B₄C) blade thickness', g.ABSORBER_THICK)
    bw, tbw = geo(W, 'Absorber (B₄C) blade width', g.ABSORBER_WIDTH)
    bh, tbh = geo(W, 'Absorber (B₄C) blade height', g.BLADE_LENGTH)
    rows.append((r'Blade $t \times w \times h$ (mm)', fmt([bt, bw, bh], MM), fmt([tbt, tbw, tbh], MM), MCNP))
    tr, ttr = geo(W, 'Blade travel (full stroke)', g.ROD_TRAVEL)
    rows.append(('Blade travel, full stroke (mm)', fmt([tr], MM), fmt([ttr], MM), MCNP))
    tc, _ = geo(W, 'Blade top cladding thickness', g.BLADE_TOP_CLAD)
    geo(W, 'Blade side / bottom cladding', 'none')
    rows.append(('Blade clad: top / sides and bottom (mm)', f"{_num(tc * MM)} / none", DASH, MCNP))
    oc, toc = geo(W, 'Exterior coolant channel thickness (CFE)', g.CTRL_OUTER_OFFSET)
    rows.append(('Outer water channel (mm)', fmt([oc], MM), fmt([toc], MM), MCNP))
    gc, tgc = geo(W, 'Control guide coolant channel thickness', g.CTRL_GUIDE_SPAN)
    bwat = (gc - bt) / 2                    # = (guide channel - blade thickness) / 2
    _cross('blade water', bwat, g.CTRL_BLADE_WATER)
    rows.append(('Blade water, each side (mm)', fmt([bwat], MM), DASH, DER,
                 '(guide channel - blade thickness) / 2'))
    rows.append(('Guide channel, between guide plates (mm)', fmt([gc], MM), fmt([tgc], MM), MCNP))
    ey, _ = geo(W, 'Element dimension (Y)', g.ELEM_Y)
    ch, _ = geo(W, 'Interior coolant channel thickness', g.WATER_CHAN_THICK)
    sandwich = oc + 2 * gt + gc             # = outer channel + 2 x guide plate + guide channel
    interior = ey - 2 * sandwich            # = element y - 2 x sandwich
    fuel_stack = n * pi + (n - 1) * ch      # = 17 x plate + 16 x channel
    feeder = (interior - fuel_stack) / 2    # = (interior - fuel stack) / 2
    _cross('fuel stack', fuel_stack, 2 * g.CTRL_FUEL_STACK_HALF)
    _cross('feeder channel', feeder, g.CTRL_FEEDER_CHANNEL)
    rows.append(('Feeder channel, fuel to guide (mm)', fmt([feeder], MM), DASH, DER,
                 '(interior - fuel stack) / 2'))
    rows.append(('Blade sandwich, each / both (mm)', fmt([sandwich, 2 * sandwich], MM, ' / '), DASH, DER,
                 'outer channel + 2 x guide plate + guide channel'))
    rows.append(('Interior, between sandwiches (mm)', fmt([interior], MM), DASH, DER,
                 'element y - 2 x sandwich'))
    rows.append(('Fuel stack (mm)', fmt([fuel_stack], MM), DASH, DER,
                 '17 x plate + 16 x channel'))
    slot, _ = geo(W, 'Coolant channel width', g.ACTIVE_STACK_X)
    gap = (slot - bw) / 2                   # = (slot width - blade width) / 2
    _cross('blade side gap', gap, g.ABSORBER_SIDE_WATER)
    rows.append(('Blade to side plate, each side (mm)', fmt([gap], MM), DASH, DER,
                 '(slot width - blade width) / 2'))
    m = u235_mass_per_element(W, ref, n)
    t = W.spec('U-235 loading per control element', m)
    rows.append((r'$^{235}$U per element (g)', f"{m:.2f}", fmt([t]), DER,
                 'N(U-235) x meat volume x plates'))
    return qmts_table(rows, W.path)


# =============================================================================
# 2.3.3  Graphite reflector element (mm)
# =============================================================================

def table_gr(W, ref):
    rows = []
    n, tn = geo(W, 'Number of graphite reflector positions', _count('G'))
    rows.append(('Positions', fmt([n]), fmt([tn]), MCNP))
    bx, tbx = geo(W, 'Reflector dimension (X)', g.REFL_BLOCK_X)
    by, tby = geo(W, 'Reflector dimension (Y)', g.REFL_BLOCK_Y)
    bz, tbz = geo(W, 'Reflector dimension (Z)', 2 * g.HALF_PLATE_Z)
    rows.append((r'Block $x \times y \times z$ (mm)', fmt([bx, by, bz], MM), fmt([tbx, tby, tbz], MM), MCNP))
    px, _ = geo(W, 'Lattice pitch (X)', g.PITCH_X)
    py, _ = geo(W, 'Lattice pitch (Y)', g.PITCH_Y)
    gx, gy = (px - bx) / 2, (py - by) / 2   # = (pitch - block) / 2, per axis
    _cross('reflector gap x', gx, g.GAP_X)
    _cross('reflector gap y', gy, g.GAP_Y)
    rows.append(('Water gap, each side, $x$ / $y$ (mm)', fmt([gx, gy], MM, ' / '), DASH, DER,
                 '(pitch - block) / 2'))
    rows.append(('Water gap between neighbours, $x$ / $y$ (mm)', fmt([2 * gx, 2 * gy], MM, ' / '), DASH, DER,
                 '2 x gap each side'))
    return qmts_table(rows, W.path)


# =============================================================================
# 2.3.4  Flux trap (mm)
# =============================================================================

def table_ft(W, ref):
    rows = []
    bx, tbx = geo(W, 'Flux-trap block dimension (X)', g.FT_BLOCK_X)
    by, tby = geo(W, 'Flux-trap block dimension (Y)', g.FT_BLOCK_Y)
    bz, tbz = geo(W, 'Flux-trap block dimension (Z)', 2 * g.HALF_PLATE_Z)
    rows.append((r'Al block $x \times y \times z$ (mm)', fmt([bx, by, bz], MM), fmt([tbx, tby, tbz], MM), MCNP))
    # Block material: verified on the built flux-trap universe, and the
    # material (composition, temperature, thermal scattering) is asserted
    # against the workbook's Structural aluminum section.
    block = [c for c in _FT.cells.values() if c.name == 'flux_trap_aluminum_block']
    if len(block) != 1 or block[0].fill is not mats.aluminum:
        fail(f"flux-trap block cell is not filled with the structural aluminum material: {block}")
    al, _, _ = checked_material(W, ref, 'aluminum')
    # TECDOC 'Al': A-2 text (aluminum blocks); the one TECDOC entry with no workbook cell.
    rows.append(('Block material', f"structural Al ({al.temperature:.1f} K)", 'Al', MCNP))
    r, tr = geo(W, 'Flux-trap water hole radius', g.FT_HOLE_RADIUS)
    rows.append(('Water hole radius (mm)', fmt([r], MM), fmt([tr]), MCNP))
    side = W.tecdoc('Geometry', 'Flux-trap hole, TECDOC square side')
    if isinstance(side, (int, float)):
        r_eq = side / math.sqrt(math.pi)    # = side / sqrt(pi): circle of the square's area
        rows.append(('Area-equivalent radius (mm)', fmt([r_eq], MM, sig=4),
                     f"{_num(side * MM)} mm square", DER, 'side / sqrt(pi)'))
    else:
        fail(f"Flux-trap hole, TECDOC square side: expected a number, got {side!r}")
    pos = ', '.join(g.core_map_labels('F'))
    p, tp = geo(W, 'Flux-trap positions', pos)
    rows.append(('Positions', fmt([p]), fmt([tp]), MCNP))
    return qmts_table(rows, W.path)


# =============================================================================
# 2.3.5  End boxes (mm)
# =============================================================================

def table_endbox(W, ref):
    rows = []
    fx, tfx = geo(W, 'Homogenized region dimension (X)', g.PITCH_X)
    fy, tfy = geo(W, 'Homogenized region dimension (Y)', g.PITCH_Y)
    rows.append((r'Footprint, full pitch, $x \times y$ (mm)', fmt([fx, fy], MM), fmt([tfx, tfy], MM), MCNP))
    h, th = geo(W, 'Homogenized region dimension (Z)', g.ENDBOX_HEIGHT)
    rows.append(('Height (mm)', fmt([h], MM), fmt([th], MM), MCNP))
    ph, _ = geo(W, 'Fuel plate height', g.PLATE_HEIGHT)
    z0, z1 = ph / 2, ph / 2 + h             # = plate height / 2, + end-box height
    _cross('end-box top', z1, g.ENDBOX_ABOVE_TOP)
    rows.append(('$z$ range, lower / upper (mm)',
                 f"${-z1 * MM:+g}$ to ${-z0 * MM:+g}$ / ${z0 * MM:+g}$ to ${z1 * MM:+g}$",
                 DASH, DER, '+/-(plate height / 2) to +/-(plate height / 2 + end-box height)'))
    _, eb, _ = checked_material(W, ref, 'end_box_homog')
    _, al, _ = checked_material(W, ref, 'clad')
    _, cw, _ = checked_material(W, ref, 'water_core')
    v_al = eb['Al27'] / al['Al27']          # = N(Al, end box) / N(Al, metal)
    v_w = eb['H1'] / cw['H1']               # = N(H, end box) / N(H, core water)
    tcomp = W.tecdoc('Geometry', 'End-box composition (v/o Al / H₂O)')
    rows.append(('Composition, v/o Al / H$_2$O', f"{v_al * 100:.2f} / {v_w * 100:.2f}", fmt([tcomp]), DER,
                 'N(Al, end box) / N(Al, metal); N(H, end box) / N(H, core water)'))
    geo(W, 'Region above blade', f"{_num(g.BLADE_TOP_CLAD)} cm Al + homogenized end box")
    tc, _ = geo(W, 'Blade top cladding thickness', g.BLADE_TOP_CLAD)
    rows.append(('Cap above each blade (mm)',
                 f"{_num(h * MM)} end-box mixture on {_num(tc * MM)} Al", DASH, MCNP))
    return qmts_table(rows, W.path)


# =============================================================================
# 2.4.x  One table per material
# =============================================================================

def _nuclide_tex(nuc):
    if nuc == NATURAL_C:
        return nuc
    sym = nuc.rstrip('0123456789')
    return f"$^{{{nuc[len(sym):]}}}${sym}"


def table_material(W, ref, name):
    mat, dens, sab = checked_material(W, ref, name)
    mass = {n: N * (atomic_weight('C') if n == NATURAL_C else atomic_mass(n)) for n, N in dens.items()}
    total_mass = sum(mass.values())
    total_n = sum(dens.values())            # = sum of nuclide atom densities
    rho = total_mass * 1e24 / AVOGADRO      # = sum(N_i A_i) / N_A
    _cross(f'{name} mass density', rho, mat.get_mass_density(), tol=1e-6)
    out = [header(W.path), r'\begin{tabular}{@{}lll@{}}', r'\toprule',
           r'Nuclide & Atom density (atom/b-cm) ' + MCNP + r' & wt\,\% ' + DER + r' \\', r'\midrule']
    order = list(ref[name]['nuclides'])     # CSV order
    for nuc in order:
        out.append(f"{_nuclide_tex(nuc)} & \\num{{{dens[nuc]:.6e}}} & "
                   f"{mass[nuc] / total_mass * 100:.4f} \\\\  % wt = N_i A_i / sum(N A)")
    out += [r'\midrule',
            f"Total & \\num{{{total_n:.6e}}} {DER} & {100:.4f} \\\\  % = sum of nuclide densities",
            f"Mass density (g/cm$^3$) & {rho:.4f} {DER} & \\\\  % = sum(N_i A_i) / N_A",
            f"Temperature (K) & {mat.temperature:.1f} {MCNP} & \\\\",
            f"Thermal scattering & {sab.replace('H2O', 'H$_2$O')} {MCNP} & \\\\",
            r'\bottomrule', r'\end{tabular}', '']
    return '\n'.join(out)


# =============================================================================

TABLES = [
    ('sec2_1_core.tex', table_core), ('sec2_1_map.tex', table_map),
    ('sec2_2_axial.tex', table_axial), ('sec2_3_sfe.tex', table_sfe),
    ('sec2_3_cfe.tex', table_cfe), ('sec2_3_gr.tex', table_gr),
    ('sec2_3_ft.tex', table_ft), ('sec2_3_endbox.tex', table_endbox),
] + [(f'sec2_4_{m}.tex', (lambda m: lambda W, ref: table_material(W, ref, m))(m))
     for m in ('fuel', 'clad', 'aluminum', 'water_core', 'water', 'graphite', 'b4c', 'end_box_homog')]


def main(argv=None):
    p = argparse.ArgumentParser(description='Section 2 manuscript tables')
    p.add_argument('--workbook', default=DEFAULT_WORKBOOK,
                   help=f'cross-validation workbook (default {DEFAULT_WORKBOOK})')
    p.add_argument('--out-dir', default=DEFAULT_OUT_DIR,
                   help=f'where the .tex tables go (default {DEFAULT_OUT_DIR})')
    a = p.parse_args(argv)
    W = Workbook(os.path.expanduser(a.workbook))
    ref = load_reference()
    texts = {}
    for name, build in TABLES:
        texts[name] = build(W, ref)
    if FAILURES:
        raise SystemExit("WORKBOOK / MODEL MISMATCH — nothing written:\n  "
                         + "\n  ".join(dict.fromkeys(FAILURES)))
    out_dir = os.path.expanduser(a.out_dir)
    os.makedirs(out_dir, exist_ok=True)
    for name, text in texts.items():
        with open(os.path.join(out_dir, name), 'w') as fh:
            fh.write(text)
    print(f"all checks passed ({os.path.basename(W.path)}); wrote {len(texts)} tables to {out_dir}")


if __name__ == '__main__':
    main()
