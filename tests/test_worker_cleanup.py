"""Orphan Fluent MPI processes left behind when a run is cancelled (simulated process table)."""
import psutil

from tunnelless.worker import kill_orphan_mpiexec

FLUENT = r"C:\Program Files\ANSYS Inc\v252\fluent\fluent25.2.0\multiport\mpi\win64\intel\bin"


class Proc:
    def __init__(self, table, pid, name, ppid, path=FLUENT):
        self.table, self.pid, self.ppid = table, pid, ppid
        self.info = {"pid": pid, "name": name, "exe": rf"{path}\{name}", "cmdline": []}
        table[pid] = self

    def parent(self):
        return self.table.get(self.ppid)

    def kill(self):
        del self.table[self.pid]


def test_kills_orphans_and_their_proxies_only(monkeypatch):
    table = {}
    monkeypatch.setattr(psutil, "process_iter", lambda attrs=None: [table[k] for k in sorted(table)])
    monkeypatch.setattr(psutil, "wait_procs", lambda procs, timeout=None: (procs, []))
    # cancelled run: the proxy is listed before its mpiexec, whose host (pid 1) is gone
    Proc(table, 10, "hydra_pmi_proxy.exe", ppid=20)
    Proc(table, 20, "mpiexec.exe", ppid=1)
    # live session, and an orphan mpiexec of another program: untouched
    Proc(table, 30, "cx2520.exe", ppid=2)
    Proc(table, 40, "mpiexec.exe", ppid=30)
    Proc(table, 50, "hydra_pmi_proxy.exe", ppid=40)
    Proc(table, 60, "mpiexec.exe", ppid=3, path=r"C:\other\mpi")
    kill_orphan_mpiexec()
    assert sorted(table) == [30, 40, 50, 60]
