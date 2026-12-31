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
