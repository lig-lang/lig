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


def measure(lig, workload):
    commands = (
        [str(lig), str(ROOT / f"{workload}.lig")],
        [sys.executable, str(ROOT / f"{workload}.py")],
    )
    expected, _ = invoke(commands[1])
    output, _ = invoke(commands[0])
    if output != expected:
        raise ValueError(f"{workload}: LIG output {output!r} differs from Python output {expected!r}")
    timings = ([], [])
    for attempt in range(5):
        for i in (0, 1) if attempt % 2 == 0 else (1, 0):
            output, elapsed = invoke(commands[i])
            if output != expected:
                raise ValueError(f"{workload}: differing output at run {attempt + 1}")
            timings[i].append(elapsed)
    return tuple(statistics.median(samples) for samples in timings)


if __name__ == "__main__":
    binary = pathlib.Path(sys.argv[1]).resolve()
    print(f"{platform.python_implementation()} {platform.python_version()} on {platform.system()} {platform.machine()}")
    print("workload | lig median ms | python median ms | lig/python")
    print("--- | ---: | ---: | ---:")
    for workload in ("loop", "calls", "dot"):
        lig_ms, python_ms = measure(binary, workload)
        print(f"{workload} | {lig_ms:.2f} | {python_ms:.2f} | {lig_ms / python_ms:.2f}x")
