import pathlib
import platform
import statistics
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent


def invoke(command):
    start = time.perf_counter()
    result = subprocess.run(command, capture_output=True, check=True, timeout=15)
    return result.stdout, 1000 * (time.perf_counter() - start)


def measure(lig, workload, baseline=None):
    commands = (
        [str(lig), str(ROOT / f"{workload}.lig")],
        [sys.executable, str(ROOT / f"{workload}.py")],
    )
    if baseline is not None:
        commands += ([str(baseline), str(ROOT / f"{workload}.lig")],)
    expected, _ = invoke(commands[1])
    for command in commands:
        output, _ = invoke(command)
        if output != expected:
            raise ValueError(f"{workload}: {output!r} differs from expected output {expected!r}")
    timings = [[] for _ in commands]
    for attempt in range(5):
        for offset in range(len(commands)):
            i = (offset + attempt) % len(commands)
            output, elapsed = invoke(commands[i])
            if output != expected:
                raise ValueError(f"{workload}: differing output at run {attempt + 1}")
            timings[i].append(elapsed)
    return tuple(statistics.median(samples) for samples in timings)


if __name__ == "__main__":
    binary = pathlib.Path(sys.argv[1]).resolve()
    print(f"{platform.python_implementation()} {platform.python_version()} on {platform.system()} {platform.machine()}")
    baseline = pathlib.Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else None
    if baseline is None:
        print("workload | lig median ms | python median ms | lig/python")
    else:
        print("workload | lig median ms | python median ms | baseline median ms | baseline/lig | lig/python")
    for workload in ("loop", "calls", "dot"):
        lig_ms, python_ms, *prior = measure(binary, workload, baseline)
        if prior:
            print(f"{workload} | {lig_ms:.2f} | {python_ms:.2f} | {prior[0]:.2f} | {prior[0] / lig_ms:.2f}x | {lig_ms / python_ms:.2f}x")
        else:
            print(f"{workload} | {lig_ms:.2f} | {python_ms:.2f} | {lig_ms / python_ms:.2f}x")
