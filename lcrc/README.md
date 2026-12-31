# LCRC runs (Improv)

Fresh core, 31 blade positions (case matrix cases 1 to 3), 1 node.
Basis: all materials at 294 K, nearest-temperature data, 2 x 20 fuel zones per plate,
500,000 x 250 cycles (50 inactive), OpenMC 0.16.0.

On an Improv login node:

    git clone https://github.com/Thomas-McCoy/iaea-tecdoc643-openmc.git
    cd iaea-tecdoc643-openmc/lcrc
    bash setup.sh                                # once
    PROJECT=<LCRC project> bash submit.sh        # test job, then the four real jobs

| Job | Layout | Library |
|---|---|---|
| C71, C80 | 1 process x 128 threads | ENDF/B-VII.1, VIII.0 |
| D71, D80 | 128 MPI ranks x 1 thread | ENDF/B-VII.1, VIII.0 |

- Results: `runs/<job>/results.csv`. A resubmitted job skips finished positions.
- Do not `git pull` in this clone while jobs are queued: each job reads the model when it starts.
- Data are the public OpenMC libraries. Public VIII.0 has no natural carbon, so C-12/C-13 is used.
  Set `XS=/path/cross_sections.xml` in the `qsub -v` list to use other data.

## Depletion

Blades out, `kyle-400d`, ADDER fission Q. Library VII.1 or VIII.0, one node per job.

**The final settings are not decided.** Axial zoning, temperature and substeps are waiting on
Kyle, so the scripts have no default for them (nor for library and layout) and stop if one is missing.

    bash setup_deplete.sh 71                     # once per library: full library + thermal chain
    export PROJECT=<LCRC project> LIB=71 RANKS=8 THREADS=16 AXIAL_ZONES=10 TEMP=294 SUBSTEPS=1
    bash submit_deplete.sh test                  # two 1-day steps, with a restart between them
    GB_PER_POINT=<from the test> bash submit_deplete.sh      # chain of 72 h jobs

The values above only show the form. `TEMP=model` keeps the model's own temperatures.

- **Restart:** each job stops between steps before its walltime and the next one continues with
  `--restart`. Jobs after the run is complete do nothing. A failed job ends the chain.
  Each restart first copies `depletion_results.h5` to `.bak01`, `.bak02`, ... Delete old ones if
  space is short.
- **Settings are locked:** a restart is refused if zoning, temperature, data, statistics or
  substeps differ from the saved run.
- **Memory:** on a restart every rank loads the whole results file. `submit_deplete.sh` prints
  steps x size x ranks and warns if that exceeds the node. The size per step is an estimate
  (1.3 GB at 24,560 materials) until the test job has measured it. Fewer ranks with more threads
  need less.
- **Memory, depletion workers:** each rank also starts one worker process per core it has, and
  these hold copies of part of its memory. The warning above does not count them. The test job
  prints the peak memory in use on the whole node, which does.
- **If a job was killed before its first step finished**, the folder has no results but is not
  empty, and the run is refused. Use another `RUN_NAME`, or delete the folder.
