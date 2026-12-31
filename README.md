# IAEA TECDOC-643 10 MW LEU core in OpenMC

OpenMC model of the generic 10 MW LEU research reactor in IAEA-TECDOC-643, Appendix A-2
(Argonne design): 23 standard and 5 control fuel elements, 2 flux traps, graphite reflector and
a water pool, with sliding B4C control blades. Every fuel plate is modelled explicitly.

## Run it

Needs Python with OpenMC (0.16.0 is tested) and an HDF5 cross-section library.

    export OPENMC_CROSS_SECTIONS=/path/to/cross_sections.xml
    python model/core.py --insertion 0          # blades out
    python model/core.py --insertion 100        # blades in (the default)
    python model/core.py --help                 # all options

The model's own temperatures (294 to 332 K) are interpolated, so the library must have data on
both sides of them. With a single-temperature library, use `--uniform-temperature 294`.

Depletion needs a full library and a thermal depletion chain:

    python model/core.py --deplete --insertion 0 --depletion-zoning \
        --schedule kyle-400d --chain-file /path/to/chain.xml --output-dir run_results/dep

Add `--restart` to the same command to continue an interrupted run.

## Where things are

| Folder | Contents |
|---|---|
| `model/` | the model: `core.py` (entry point), `geometry.py`, `materials.py`, `settings.py`, `tallies.py` |
| `lcrc/` | setup and job scripts for LCRC Improv: fresh core and depletion |
| `run/` | control-blade worth sweep |
| `tests/` | materials, zoning, overlap and restart checks |
| `figures/`, `analysis/` | figures and post-processing |
| `docs/` | project record; start with `PROJECT_BIBLE.md` |
| `archive/` | retired scripts, do not use |
