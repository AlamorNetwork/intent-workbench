"""Reproducible measurements for local Atlas analysis workloads."""

import platform
from statistics import median
from time import perf_counter_ns

from .catalog import digest, require
from .engine import build_engineering_contract


def measure_analysis(intent, profile, catalog, repetitions=30):
    require(type(repetitions) is int and 5 <= repetitions <= 200,
            'Benchmark repetitions must be between 5 and 200')
    expected=build_engineering_contract(intent,profile,catalog)
    elapsed=[]
    for _ in range(repetitions):
        started=perf_counter_ns()
        report=build_engineering_contract(intent,profile,catalog)
        elapsed.append(perf_counter_ns()-started)
        require(report==expected,'Benchmark workload returned inconsistent decisions')
    return {
        'workload':{'operation':'analysis','intent':digest(intent),'profile':digest(profile),
                    'catalog':digest(catalog)},
        'environment':{'system':platform.platform(),'machine':platform.machine(),
                       'processor':platform.processor(),'python':platform.python_version()},
        'repetitions':repetitions, 'unit':'ns',
        'min':min(elapsed),'median':median(elapsed),'max':max(elapsed),
        'limitations':['Local wall-clock measurement; machine load and hardware affect the result.'],
    }


def compare_measurements(before, after):
    fields=('workload','environment','repetitions','unit')
    require(isinstance(before,dict) and isinstance(after,dict),'Expected benchmark reports')
    differing=[field for field in fields if field not in before or field not in after
               or before[field]!=after[field]]
    for label,report in (('before',before),('after',after)):
        if type(report.get('median')) not in (int,float) or not 0 < report['median'] < float('inf'):
            differing.append(f'{label}.median')
    if differing:
        return {'comparable':False,'mismatches':differing}
    return {'comparable':True,'median_delta':after['median']-before['median'],
            'unit':before['unit']}
