from pathlib import Path
from statistics import median
from subprocess import run
from sys import argv
from tempfile import TemporaryDirectory
from time import perf_counter
import os

ROOT = Path(__file__).resolve().parents[2]
SAMPLE = ROOT / "examples/compiled-dot.lig"
UPDATE = "        total = total + a[i] * b[i]"


def timed(command):
    start = perf_counter()
    result = run(command, check=True, capture_output=True, timeout=90)
    return result.stdout, (perf_counter() - start) * 1000


def compare(lig, source, label, expected):
    binary = source.with_suffix(".exe" if os.name == "nt" else ".bin")
    timed([str(lig), "compile", str(source), "-o", str(binary)])
    commands = ([str(lig), str(source)], [str(binary)])
    times = ([], [])
    for trial in range(6):
        for index in (0, 1) if trial % 2 == 0 else (1, 0):
            output, ms = timed(commands[index])
            if output != expected:
                raise ValueError(f"{commands[index]} produced {output!r}; expected {expected!r}")
            if trial:
                times[index].append(ms)
    direct, compiled = (median(samples) for samples in times)
    print(f"DOT_TIMING {label} direct_ms={direct:.2f} compiled_ms={compiled:.2f} speedup={direct / compiled:.2f}x")


def main():
    lig = Path(argv[1]).resolve()
    template = SAMPLE.read_text(encoding="utf-8")
    if template.count(UPDATE) != 1:
        raise ValueError("The benchmark sample must have one inner-loop update")

    expected = f"{2000 * sum(i * (i + 1) for i in range(512))}\n"
    variants = (
        ("plain", UPDATE, "", expected),
        ("compound", "        total += a[i] * b[i]", "", expected),
        ("intermediate", "        product = a[i] * b[i]\n        total += product",
         "\nprint(product)\n", expected + f"{511 * 512}\n"),
    )
    print(f"DOT_RESULT {expected.strip()}")
    with TemporaryDirectory() as work:
        for label, update, extra, result in variants:
            source = Path(work) / f"{label}.lig"
            source.write_text(template.replace(UPDATE, update) + extra, encoding="utf-8")
            compare(lig, source, label, result.encode())


if __name__ == "__main__":
    main()

