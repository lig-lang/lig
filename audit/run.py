import argparse
import concurrent.futures
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

parser = argparse.ArgumentParser()
parser.add_argument("binary", type=pathlib.Path)
parser.add_argument("cases", type=pathlib.Path)
parser.add_argument("--native", action="store_true", help="compile each case with a native LIG compiler")
options = parser.parse_args()
binary = options.binary.resolve()
cases_path = options.cases.resolve()
cases = json.loads(cases_path.read_text(encoding="utf-8"))
samples = cases_path.parent / "samples"
builder = pathlib.Path(__file__).resolve().parents[1] / "compiler" / "build-native.sh"
build_command = [str(builder)]
if options.native and os.name == "nt":
    bash = os.environ.get("LIG_AUDIT_BASH") or shutil.which("bash.exe")
    if bash is None:
        parser.error("the Windows native audit requires MSYS2 Bash")
    build_command = [bash, builder.as_posix()]


def sample_files(case):
    """List the files of a case with their names in its directory. A folder with main.lig is one sample."""
    source = samples / case["source"]
    if source.name != "main.lig":
        return [(source, "main.lig")]
    return [(path, path.relative_to(source.parent)) for path in source.parent.rglob("*") if path.is_file()]


unused = {path for path in samples.rglob("*") if path.is_file()} - {path for case in cases for path, _ in sample_files(case)}
if unused:
    parser.error("samples without a case: " + ", ".join(sorted(str(path.relative_to(samples)) for path in unused)))


def run(case):
    """Return the label of a case and the lines to print for it."""
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        for source, name in sample_files(case):
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, root / name)
        try:
            build_failure = False
            if options.native:
                executable = root / ("program.exe" if os.name == "nt" else "program")
                result = subprocess.run(
                    [*build_command, "--native", str(binary), str(root / "main.lig"), str(executable)],
                    cwd=root, capture_output=True, timeout=30
                )
                build_failure = result.returncode != 0
                command = None if build_failure else [str(executable)]
            else:
                command = [str(binary), str(root / "main.lig")]
            if command is not None:
                result = subprocess.run(
                    [*command, *case.get("args", [])],
                    input=case.get("stdin", "").encode(), cwd=root, capture_output=True, timeout=5
                )
        except subprocess.TimeoutExpired:
            return "FAIL", [f"FAIL {case['name']}: timeout"]
    out, stderr = result.stdout.decode(), result.stderr.decode()
    status = case.get("status", 0)
    ok = all((result.returncode == status, out == case["out"],
              not build_failure or stderr.startswith("Error: "),
              case.get("diagnostic") is None or case["diagnostic"] in stderr,
              case.get("errorPattern") is None or re.search(case["errorPattern"], stderr) is not None,
              "stderr" not in case or case["stderr"] == stderr,
              "stderr" in case or status != 0 or not stderr))
    if ok:
        return "PASS", [f"PASS {case['name']}"]
    label = "PROBE" if case.get("probe") else "FAIL"
    return label, [
        f"{label} {case['name']}",
        f"  expected: status={status}; stdout={case['out']!r}; diagnostic={case.get('diagnostic')!r}",
        f"  observed: status={result.returncode}; stdout={out!r}; stderr={stderr!r}",
    ]


# Each case waits for its own processes, so one thread per processor runs them side by side.
labels = []
with concurrent.futures.ThreadPoolExecutor(os.cpu_count()) as pool:
    for label, lines in pool.map(run, cases):
        labels.append(label)
        print("\n".join(lines), flush=True)
failures = labels.count("FAIL")
print(f"SUMMARY total={len(cases)} passed={labels.count('PASS')} failed={failures} probe_differences={labels.count('PROBE')}", flush=True)
sys.exit(bool(failures))
