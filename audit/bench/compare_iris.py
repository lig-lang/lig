import os
import subprocess
import sys
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter


ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT / "examples" / "iris"
DATA = HERE / "iris.csv"


def timed(command):
    start = perf_counter()
    completed = subprocess.run(command, capture_output=True, check=True, timeout=120)
    return completed.stdout.decode().splitlines(), (perf_counter() - start) * 1000


def main(lig):
    with TemporaryDirectory() as directory:
        binary = Path(directory) / ("iris.exe" if os.name == "nt" else "iris")
        _, compile_ms = timed([lig, "compile", HERE / "classify.lig", "-o", binary])
        commands = {
            "CPython": [sys.executable, HERE / "classify.py", DATA],
            "LIG direct": [lig, HERE / "classify.lig", DATA],
            "LIG compiled": [binary, DATA],
        }
        expected, _ = timed(commands["CPython"])
        elapsed = {label: [] for label in commands}
        order = list(commands)
        for trial in range(6):
            for label in order[trial % 3 :] + order[: trial % 3]:
                output, milliseconds = timed(commands[label])
                if output != expected:
                    raise RuntimeError(f"{label} returned {output!r}; expected {expected!r}")
                if trial:
                    elapsed[label].append(milliseconds)
        print("\n".join(expected))
        for label, samples in elapsed.items():
            print(f"{label:12} {median(samples):8.2f} ms")
        print(f"LIG compilation {compile_ms:.2f} ms")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
