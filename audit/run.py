import argparse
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
if options.native:
    cases = [
        case for case in cases
        if not case["source"].startswith("memory/")
        and not any(pathlib.Path(fixture["name"]).name == "MEMORY.lig"
                    for fixture in case.get("fixtures", []))
    ]
failures = probes = 0
for case in cases:
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        (root / "main.lig").write_bytes((samples / case["source"]).read_bytes())
        for fixture in case.get("fixtures", []):
            path = root / fixture["name"]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes((samples / fixture["source"]).read_bytes())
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
            out, stderr = result.stdout.decode(), result.stderr.decode()
            status = case.get("status", 0)
            ok = all((result.returncode == status, out == case["out"],
                      not build_failure or stderr.startswith("Error: "),
                      case.get("diagnostic") is None or case["diagnostic"] in stderr,
                      case.get("errorPattern") is None or re.search(case["errorPattern"], stderr) is not None,
                      "stderr" not in case or case["stderr"] == stderr,
                      "stderr" in case or status != 0 or not stderr))
            label = "PASS" if ok else "PROBE" if case.get("probe") else "FAIL"
            print(f"{label} {case['name']}", flush=True)
            if not ok:
                print(f"  expected: status={status}; stdout={case['out']!r}; diagnostic={case.get('diagnostic')!r}")
                print(f"  observed: status={result.returncode}; stdout={out!r}; stderr={stderr!r}", flush=True)
                if case.get("probe"):
                    probes += 1
                else:
                    failures += 1
        except subprocess.TimeoutExpired:
            print(f"FAIL {case['name']}: timeout", flush=True)
            failures += 1
print(f"SUMMARY total={len(cases)} passed={len(cases)-failures-probes} failed={failures} probe_differences={probes}", flush=True)
sys.exit(bool(failures))
