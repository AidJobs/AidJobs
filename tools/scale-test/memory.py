"""Process memory in decimal MB, without third-party packages.

Linux: resident set size and its high-water mark. Windows: the working set, which is the
same idea. Private committed bytes are recorded beside it: if Windows trimmed the working
set, they exceed it. They are not used for peaks, because reading the saved facts reserves
a 64 MiB buffer that is never touched and would not be resident on Linux.
"""
from __future__ import annotations

import sys
import threading

MB = 1_000_000


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    class _Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
            (n, ctypes.c_size_t) for n in (
                "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage",
                "PagefileUsage", "PeakPagefileUsage", "PrivateUsage")]

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.GetCurrentProcess.restype = wintypes.HANDLE
    _k32.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(_Counters),
                                             wintypes.DWORD]
    _handle = _k32.GetCurrentProcess()

    def _counters():
        c = _Counters()
        c.cb = ctypes.sizeof(c)
        if not _k32.K32GetProcessMemoryInfo(_handle, ctypes.byref(c), c.cb):
            raise OSError("GetProcessMemoryInfo failed")
        return c

    def read():
        """(now, peak since the process started)."""
        c = _counters()
        return c.WorkingSetSize / MB, c.PeakWorkingSetSize / MB

    def trimmed():
        """How far private bytes exceed the working set; 0 when nothing was trimmed."""
        c = _counters()
        return max(0.0, (c.PrivateUsage - c.WorkingSetSize) / MB)

    MEASURE = "working set"
else:
    def read():
        vals = {}
        with open("/proc/self/status") as fh:
            for line in fh:
                if line.startswith(("VmRSS:", "VmHWM:")):
                    k, v = line.split(":")
                    vals[k] = int(v.split()[0]) * 1024 / MB
        return vals["VmRSS"], vals["VmHWM"]

    def trimmed():
        return 0.0

    MEASURE = "resident set size"


def now() -> float:
    return read()[0]


def lifetime_peak() -> float:
    return read()[1]


class Peak:
    """Highest memory seen while the block runs, sampled every 5 ms."""

    def __enter__(self):
        self.start = self.peak = now()
        self._life = lifetime_peak()
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._watch, daemon=True)
        self._t.start()
        return self

    def _watch(self):
        while not self._stop.wait(0.005):
            self.peak = max(self.peak, now())

    def __exit__(self, *exc):
        self._stop.set()
        self._t.join()
        self.end, life = read()
        self.peak = max(self.peak, self.end)
        if life > self._life:  # the OS saw a higher point than any sample
            self.peak = max(self.peak, life)
        return False


def deep_size(roots: dict) -> dict:
    """Bytes held by each root's object graph; shared objects count for the first root."""
    import types
    seen = set()
    out = {}
    for name, root in roots.items():
        total, stack = 0, [root]
        while stack:
            o = stack.pop()
            i = id(o)
            if i in seen or isinstance(o, (types.ModuleType, type, types.FunctionType)):
                continue
            seen.add(i)
            total += sys.getsizeof(o)
            if isinstance(o, dict):
                stack.extend(o.keys())
                stack.extend(o.values())
            elif isinstance(o, (list, tuple, set, frozenset)):
                stack.extend(o)
            elif hasattr(o, "__dict__"):
                stack.append(vars(o))
        out[name] = total
    return out
