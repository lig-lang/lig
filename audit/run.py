import json
import pathlib
import re
import subprocess
import sys
import tempfile

binary = pathlib.Path(sys.argv[1]).resolve()
cases_path = pathlib.Path(sys.argv[2]).resolve()
cases = json.loads(cases_path.read_text(encoding="utf-8"))
samples = cases_path.parent / "samples"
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
            result = subprocess.run(
                [str(binary), str(root / "main.lig"), *case.get("args", [])],
                input=case.get("stdin", "").encode(), cwd=root, capture_output=True, timeout=5
            )
            out, stderr = result.stdout.decode(), result.stderr.decode()
            status = case.get("status", 0)
            ok = all((result.returncode == status, out == case["out"],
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
