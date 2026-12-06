"""Reproducible measurements for local passage retrieval."""

import platform
from statistics import median
from time import perf_counter
import tracemalloc

from .catalog import require
from .vault_search import search_passages


def measure_search(vault, query, *, pack='core', snapshot=None, repetitions=30):
    require(type(repetitions) is int and 3<=repetitions<=100,'Use 3 to 100 benchmark repetitions')
    pin=vault.snapshot(snapshot,pack=pack)
    elapsed=[]
    tracemalloc.start()
    try:
        for _ in range(repetitions):
            start=perf_counter()
            result=search_passages(vault,query,snapshot=pin['id'])
            elapsed.append((perf_counter()-start)*1000)
        _, peak=tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return {
        'system':platform.platform(),'processor':platform.processor(),'python':platform.python_version(),
        'snapshot':pin['id'],'sources':len(pin['sources']),'engine':result['engine'],
        'repetitions':repetitions,'median_ms':round(median(elapsed),3),'max_ms':round(max(elapsed),3),
        'peak_python_bytes':peak,**vault.stats(),
    }
