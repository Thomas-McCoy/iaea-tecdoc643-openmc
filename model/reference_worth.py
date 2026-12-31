"""Blade-worth reference values used by the rod-sweep scripts.

MATCHED_MCNP is the reference to compare with: the matched MCNP model with every
material at 294 K. Compare only with the SAME library, and only with OpenMC runs
at 294 K (--uniform-temperature 294).

TECDOC_B4C is context only: natural B4C and a different flux-trap treatment. It
is not a target.
"""

# library: (k rods out, sd), (k rods in, sd), (worth, sd) in pcm
MATCHED_MCNP = {
    '71': ((1.19830, 0.00009), (0.98264, 0.00008), (18315.0, 10.0)),
    '80': ((1.19732, 0.00008), (0.98223, 0.00009), (18289.0, 11.0)),
}
LIBRARY_NAME = {'71': 'ENDF/B-VII.1', '80': 'ENDF/B-VIII.0'}

# TECDOC-643 Vol. 1 Table 7.7, LEU B4C, ANL Monte Carlo
TECDOC_B4C_PCT = (14.95, 0.40)        # %dk/k
TECDOC_B4C_DOLLARS = (20.55, 0.55)


def comparison_lines(worth_pcm, sd_pcm, library=None, kelvin=None):
    """Lines comparing a total worth (all in to all out) with the references."""
    lines = []
    if library is None:
        lines.append('Matched MCNP model: not compared (library not given, use --lib)')
    else:
        ref, ref_sd = MATCHED_MCNP[library][2]
        lines.append(f'Matched MCNP model, {LIBRARY_NAME[library]}, 294 K: '
                     f'{ref:.0f} +/- {ref_sd:.0f} pcm')
        lines.append(f'  model - MCNP: {worth_pcm - ref:+.0f} +/- '
                     f'{(sd_pcm**2 + ref_sd**2) ** 0.5:.0f} pcm')
        if kelvin != 294.0:
            lines.append('  NOTE: not like for like. The sweep is not recorded as '
                         'a 294 K run (--uniform-temperature 294).')
    pct, pct_sd = TECDOC_B4C_PCT
    lines.append(f'TECDOC-643 Table 7.7 LEU B4C, context only: '
                 f'{pct:.2f} +/- {pct_sd:.2f} %dk/k')
    return lines
