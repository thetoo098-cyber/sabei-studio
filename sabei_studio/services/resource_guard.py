"""Process Memory & Free-Hosting Resource Protection Guard (Section 22, Audit #7).

Measures real process RSS memory on Windows and Linux so diagnostics and tests
verify staying safely inside Render Free Tier's 512 MB RAM ceiling.
"""

from __future__ import annotations

import ctypes
import os
import sys
import tracemalloc
from typing import Any

# Hard operational ceilings tuned for 512 MB free container hosting
MAX_SERVER_IMAGE_DIMENSION = 4096
MAX_BOOTSTRAP_ITERATIONS = 400
MAX_SIMILARITY_CORPUS_WINDOW = 250
MAX_BATCH_BRAND_ITEMS = 20
MAX_PAGINATION_LIMIT = 100


def get_process_rss_bytes() -> int | None:
    """Measure real resident set size (RSS) bytes on Windows or Linux without paid/extra deps."""
    if sys.platform.startswith("linux"):
        try:
            with open("/proc/self/status", "r", encoding="utf-8") as fh:
                for line in fh:
                    if line.startswith("VmRSS:"):
                        kb = int(line.split()[1])
                        return kb * 1024
        except OSError:
            return None

    if sys.platform == "win32":
        try:
            class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
                _fields_ = [
                    ("cb", ctypes.c_ulong),
                    ("PageFaultCount", ctypes.c_ulong),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            counters = PROCESS_MEMORY_COUNTERS()
            counters.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
            k32 = ctypes.windll.kernel32
            k32.GetCurrentProcess.restype = ctypes.c_void_p
            psapi = ctypes.windll.psapi
            psapi.GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong]
            psapi.GetProcessMemoryInfo.restype = ctypes.c_int
            handle = k32.GetCurrentProcess()
            ok = psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb)
            if ok:
                return int(counters.WorkingSetSize)
        except Exception:
            return None
    return None


def get_process_memory_metrics(host_limit_mb: int = 512) -> dict[str, Any]:
    rss_bytes = get_process_rss_bytes()
    rss_mb = round(rss_bytes / (1024 * 1024), 2) if rss_bytes is not None else None
    utilization_pct = (
        round(min(100.0, (rss_mb / max(1, host_limit_mb)) * 100.0), 1)
        if rss_mb is not None
        else None
    )
    traced_current_mb = None
    if tracemalloc.is_tracing():
        cur, _ = tracemalloc.get_traced_memory()
        traced_current_mb = round(cur / (1024 * 1024), 2)
    return {
        "pid": os.getpid(),
        "rss_bytes": rss_bytes,
        "rss_mb": rss_mb,
        "host_memory_limit_mb": host_limit_mb,
        "memory_utilization_pct": utilization_pct,
        "within_free_host_ceiling": (rss_mb < host_limit_mb * 0.85) if rss_mb is not None else None,
        "traced_python_mb": traced_current_mb,
        "operational_limits": {
            "max_server_image_dimension_px": MAX_SERVER_IMAGE_DIMENSION,
            "max_bootstrap_iterations": MAX_BOOTSTRAP_ITERATIONS,
            "max_similarity_corpus_window": MAX_SIMILARITY_CORPUS_WINDOW,
            "max_batch_brand_items": MAX_BATCH_BRAND_ITEMS,
            "max_pagination_limit": MAX_PAGINATION_LIMIT,
            "background_polling_enabled": False,
        },
    }
