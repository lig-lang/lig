import argparse
import concurrent.futures
import json
import os
import pathlib
import re
import shutil
import signal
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
stdlib = cases_path.parent.parent / "stdlib"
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
vague = [case["name"] for case in cases if case.get("status")
         and not (case.get("diagnostic") or case.get("errorPattern") or "stderr" in case)]
if vague:
    parser.error("cases that fail without an expected error: " + ", ".join(vague))


def execute(command, root, timeout, stdin=b""):
    """Run a command. A timeout also stops the processes that the command started."""
    process = subprocess.Popen(command, cwd=root, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               start_new_session=os.name != "nt")
    try:
        out, stderr = process.communicate(stdin, timeout)
    except subprocess.TimeoutExpired:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True)
        else:
            os.killpg(process.pid, signal.SIGKILL)
        process.communicate()
        raise
    return subprocess.CompletedProcess(command, process.returncode, out, stderr)


def run(case):
    """Return whether a case passes and the lines to print for it."""
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        for source, name in sample_files(case):
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, root / name)
        for name in case.get("stdlib", []):
            shutil.copyfile(stdlib / name, root / name)
        try:
            build_failure = False
            if options.native:
                executable = root / ("program.exe" if os.name == "nt" else "program")
                result = execute([*build_command, "--native", str(binary), str(root / "main.lig"), str(executable)], root, 30)
                build_failure = result.returncode != 0
                command = None if build_failure else [str(executable)]
            else:
                command = [str(binary), str(root / "main.lig")]
            if command is not None:
                result = execute([*command, *case.get("args", [])], root, 5, case.get("stdin", "").encode())
        except subprocess.TimeoutExpired:
            return False, [f"FAIL {case['name']}: timeout"]
    out, stderr = result.stdout.decode(), result.stderr.decode()
    status = case.get("status", 0)
    ok = all((result.returncode == status, out == case["out"],
              not build_failure or stderr.startswith("Error: "),
              case.get("diagnostic") is None or case["diagnostic"] in stderr,
              case.get("errorPattern") is None or re.search(case["errorPattern"], stderr) is not None,
              "stderr" not in case or case["stderr"] == stderr,
              "stderr" in case or status != 0 or not stderr))
    if ok:
        return True, [f"PASS {case['name']}"]
    return False, [
        f"FAIL {case['name']}",
        f"  expected: status={status}; stdout={case['out']!r}; diagnostic={case.get('diagnostic')!r}",
        f"  observed: status={result.returncode}; stdout={out!r}; stderr={stderr!r}",
    ]


# Each case waits for its own processes, so one thread per processor runs them side by side.
failures = 0
with concurrent.futures.ThreadPoolExecutor(os.cpu_count()) as pool:
    for passed, lines in pool.map(run, cases):
        failures += not passed
        print("\n".join(lines), flush=True)
print(f"SUMMARY total={len(cases)} passed={len(cases) - failures} failed={failures}", flush=True)
sys.exit(bool(failures))
