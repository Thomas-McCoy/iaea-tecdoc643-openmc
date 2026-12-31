# Model dimensions

Every value here is taken from `geometry.py`, which governs. If the two disagree, this file is
out of date. All lengths are in cm. "Derived" values are computed in `geometry.py` from the others.

Source: **TECDOC** = IAEA-TECDOC-643 Vol. 2, Appendix A-2 (Table 1, or Fig. 2 top-left panel).
**MCNP** = reference MCNP model.

## Lattice and pool

| Dimension | Constant | Value | Source |
|---|---|---|---|
| Lattice pitch, x / y | `PITCH_X`, `PITCH_Y` | 7.7 / 8.1 | TECDOC |
| Element envelope, x / y | `ELEM_X`, `ELEM_Y` | 7.6 / 8.0 | TECDOC |
| Water gap to the pitch boundary, each side | `GAP_X`, `GAP_Y` | 0.05 / 0.05 | derived |
| Lattice positions, x / y | `N_LAT_X`, `N_LAT_Y` | 6 / 7 | MCNP |
| Pool water beyond the lattice, each side | `POOL_WATER_THICK` | 38.5 | MCNP |
| Model half-width, x / y | `POOL_HALF_X`, `POOL_HALF_Y` | 61.6 / 66.85 | derived |

The 42 lattice positions are the 5 x 6 core (23 standard elements, 5 control elements, 2 flux
traps) and 12 graphite blocks.

## Axial, symmetric about z = 0

| Region | Constant | Length | From \|z\| | Source |
|---|---|---|---|---|
| Fuel meat, full height | `MEAT_HEIGHT` | 60.0 | 0 to 30 | TECDOC |
| Unfueled plate end, each | `CLAD_EXT` | 1.0 | 30 to 31 | derived |
| Homogenized end box, each | `ENDBOX_HEIGHT` | 14.0 | 31 to 45 | MCNP |
| Water, each | `POOL_WATER_AXIAL` | 45.0 | 45 to 90 | derived |

Plates, side plates and blocks are `PLATE_HEIGHT` = 62.0 tall (MCNP; TECDOC gives 60). The model
ends at z = ±90 (`CORE_TOP`, `CORE_BOTTOM`, MCNP). The end boxes fill the full pitch, 7.7 x 8.1.

## Standard element: 23 plates stacked in y

| Dimension | Constant | Value | Source |
|---|---|---|---|
| Side plate thickness (x) | `SIDE_PLATE_THICK` | 0.48 | TECDOC |
| Width between side plates | `ACTIVE_STACK_X` | 6.64 | derived |
| Meat thickness / width | `MEAT_THICK`, `MEAT_WIDTH` | 0.051 / 6.3 | TECDOC |
| Clad beside the meat, each side | `LATERAL_CLAD_MARGIN` | 0.17 | derived |
| Clad, inner / outer plates | `CLAD_THICK_INNER`, `CLAD_THICK_OUTER` | 0.038 / 0.0495 | TECDOC |
| Plate thickness, inner / outer | `PLATE_THICK_INNER`, `PLATE_THICK_OUTER` | 0.127 / 0.15 | TECDOC / derived |
| Water channel | `WATER_CHAN_THICK` | 0.219 | TECDOC |
| Stack height, 23 plates | `STD_STACK_HEIGHT` | 7.785 | derived |
| Water outside the stack, each end | `STD_END_WATER` | 0.1075 | derived |

The two outer plates have the thicker clad on both faces.

## Control element: 17 fuel plates and two blade slots

| Dimension | Constant | Value | Source |
|---|---|---|---|
| Fuel plates | `N_CTRL_FUEL_PLATES` | 17 | TECDOC |
| Fuel stack half-height | `CTRL_FUEL_STACK_HALF` | 2.8315 | derived |
| End block, fuel stack to element face | `CTRL_END_BLOCK` | 1.1685 | derived |

End block, from the fuel stack outward (the same at both ends):

| Layer | Constant | Thickness | Source |
|---|---|---|---|
| Water channel | `CTRL_FEEDER_CHANNEL` | 0.219 | derived |
| Aluminum guide plate | `CTRL_AL_PLATE_THICK` | 0.127 | TECDOC |
| Water | `CTRL_BLADE_WATER` | 0.1275 | derived |
| Blade slot | `ABSORBER_THICK` | 0.31 | MCNP |
| Water | `CTRL_BLADE_WATER` | 0.1275 | derived |
| Aluminum guide plate | `CTRL_AL_PLATE_THICK` | 0.127 | TECDOC |
| Water to the element face | `CTRL_OUTER_OFFSET` | 0.1305 | MCNP |
| **Sum** | | **1.1685** | |

The guide plates are 0.565 apart (`CTRL_GUIDE_SPAN`).

## Control blade (B4C)

| Dimension | Constant | Value | Source |
|---|---|---|---|
| Thickness / width / length | `ABSORBER_THICK`, `ABSORBER_WIDTH`, `BLADE_LENGTH` | 0.31 / 6.63 / 60.0 | MCNP |
| Water beside the B4C, each side | `ABSORBER_SIDE_WATER` | 0.005 | derived |
| Travel | `ROD_TRAVEL` | 60.0 | derived |
| Aluminum on top of the B4C | `BLADE_TOP_CLAD` | 1.0 | MCNP |
| End-box material on top of that | `ENDBOX_HEIGHT` | 14.0 | MCNP |

At withdrawal fraction f the B4C spans z = -30 + 60f to +30 + 60f: f = 0 is fully in, f = 1 fully
out. The aluminum and end-box pieces fill the 6.64-wide slot, move with the blade and are cut off
at z = +90. There is no side or bottom clad.

## Flux trap and graphite

| Dimension | Constant | Value | Source |
|---|---|---|---|
| Aluminum flux-trap block, x / y | `FT_BLOCK_X`, `FT_BLOCK_Y` | 7.6 / 8.0 | MCNP |
| Water hole radius | `FT_HOLE_RADIUS` | 2.82 | MCNP |
| Graphite block, x / y | `REFL_BLOCK_X`, `REFL_BLOCK_Y` | 7.6 / 8.0 | MCNP |

## Depletion zones (`--depletion-zoning`)

Each plate's meat is split 2 in x by 10 in z by default: 3.15 x 6.0 (`MEAT_ZONE_WIDTH`,
`MEAT_ZONE_HEIGHT`). `--axial-zones` changes the 10.
