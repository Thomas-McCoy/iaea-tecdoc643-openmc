"""Multi-node MPI check: every rank must join, then swap 4 MB with a rank on
another node. Rank 0 prints:  NET_OK <nodes> <ranks> <seconds>"""
import socket
import sys

import numpy as np
from mpi4py import MPI

comm = MPI.COMM_WORLD
n, r = comm.size, comm.rank
if n != int(sys.argv[2]):
    sys.exit(f'started {n} ranks, wanted {sys.argv[2]}')
nodes = len(set(comm.allgather(sys.argv[3] if len(sys.argv) > 3 else socket.gethostname())))
if nodes != int(sys.argv[1]):
    sys.exit(f'started on {nodes} nodes, wanted {sys.argv[1]}')
shift = n // nodes
a, b = np.full(1 << 19, float(r)), np.empty(1 << 19)
comm.Barrier()
t = MPI.Wtime()
for _ in range(5):
    comm.Sendrecv(a, (r + shift) % n, 0, b, (r - shift) % n, 0)
t = comm.allreduce(MPI.Wtime() - t, MPI.MAX)
good = comm.allreduce(int(b[0] == (r - shift) % n and b[-1] == b[0]), MPI.SUM)
if r == 0:
    print(f'NET_OK {nodes} {n} {t:.3f}' if good == n else 'NET_BAD data', flush=True)
