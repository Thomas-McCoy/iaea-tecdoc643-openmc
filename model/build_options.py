"""
build_options.py
----------------
Options that materials.py and geometry.py read ONCE, when they are imported.

core.py sets them from CoreConfig before it imports either module (see
core.configure_build). Changing them after that import has no effect, so
core.py refuses to. The defaults here are the model's defaults.
"""

n_axial_zones  = 10      # axial depletion zones per plate (--axial-zones)
natural_carbon = False   # True: carbon as C0 (--natural-carbon)
