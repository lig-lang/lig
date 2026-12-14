from pathlib import Path
from statistics import median
from subprocess import run
from sys import argv
from tempfile import TemporaryDirectory
from time import perf_counter
import os

ROOT = Path(__file__).resolve().parents[2]
SAMPLE = ROOT / "examples/compiled-dot.lig"


def timed(command):
    start = perf_counter()
    result = run(command, check=True, capture_output=True, timeout=90)
    return result.stdout, (perf_counter() - start) * 1000


def main():
    lig = Path(argv[1]).resolve()
    with TemporaryDirectory() as work:
        binary = Path(work) / ("dot.exe" if os.name == "nt" else "dot")
        timed([str(lig), "compile", str(SAMPLE), "-o", str(binary)])
        commands = ([str(lig), str(SAMPLE)], [str(binary)])
        expected = f"{2000 * sum(i * (i + 1) for i in range(512))}\n".encode()
        times = ([], [])
        for trial in range(6):
            for index in (0, 1) if trial % 2 == 0 else (1, 0):
                output, ms = timed(commands[index])
                if output != expected:
                    raise ValueError(f"{commands[index]} produced {output!r}; expected {expected!r}")
                if trial:
                    times[index].append(ms)
        direct, compiled = (median(samples) for samples in times)
        print(f"DOT_RESULT {expected.decode().strip()}")
        print(f"DOT_TIMING direct_ms={direct:.2f} compiled_ms={compiled:.2f} speedup={direct / compiled:.2f}x")


if __name__ == "__main__":
    main()
