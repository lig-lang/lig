from pathlib import Path
from platform import machine, python_implementation, python_version, system
from statistics import median
from subprocess import run
from sys import argv, executable
from tempfile import TemporaryDirectory
from time import perf_counter
import os

ROOT = Path(__file__).resolve().parent
WORKLOADS = (0, 3000, 20000)
REPEATS = 9


def timed(command):
    start = perf_counter()
    process = run(command, capture_output=True, check=True, timeout=90)
    return process.stdout, 1000 * (perf_counter() - start)


def measure(commands, epochs):
    output, _ = timed(commands[0])
    predictions = [float(line) for line in output.splitlines()]
    if len(predictions) != 4:
        raise ValueError(f"Expected four probabilities, got {output!r}")
    if epochs and not (predictions[0] < .01 < .99 < predictions[1]
                      and predictions[3] < .01 < .99 < predictions[2]):
        raise ValueError(f"Training did not learn XOR at {epochs} epochs: {predictions}")

    for command in commands[1:]:
        actual, _ = timed(command)
        if actual != output:
            raise ValueError(f"At {epochs} epochs, {command} produced {actual!r}; expected {output!r}")

    timings = [[] for _ in commands]
    for repeat in range(REPEATS):
        for offset in range(len(commands)):
            index = (repeat + offset) % len(commands)
            actual, ms = timed(commands[index])
            if actual != output:
                raise ValueError(f"Output changed at {epochs} epochs: {commands[index]}")
            timings[index].append(ms)
    return predictions, [median(samples) for samples in timings]


def main():
    lig = Path(argv[1]).resolve()
    print(f"{python_implementation()} {python_version()} on {system()} {machine()}")
    with TemporaryDirectory() as work:
        binary = Path(work) / ("xor.exe" if os.name == "nt" else "xor")
        _, compile_ms = timed([str(lig), "compile", str(ROOT / "xor.lig"), "-o", str(binary)])
        print(f"COMPILE_MS {compile_ms:.2f}", flush=True)
        for epochs in WORKLOADS:
            arg = str(epochs)
            commands = (
                [executable, str(ROOT / "xor.py"), arg],
                [str(lig), str(ROOT / "xor.lig"), arg],
                [str(binary), arg],
            )
            predictions, medians = measure(commands, epochs)
            print(f"XOR_PREDICTIONS {epochs} " + " ".join(f"{x:.9f}" for x in predictions), flush=True)
            print(f"XOR_TIMING {epochs} " + " ".join(f"{ms:.2f}" for ms in medians), flush=True)


if __name__ == "__main__":
    main()
