"""Check calldll in direct execution, --run, --compile and "lig compile" with a DLL that a C compiler builds."""
import concurrent.futures
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

lig = pathlib.Path(sys.argv[1]).resolve()
modes = sys.argv[2].split(",") if len(sys.argv) > 2 else ["direct", "--run", "--compile", "compile"]
windows = os.name == "nt"
DLL = "sample.dll" if windows else "sample.so"
compiler = os.environ.get("CC") or ("gcc" if windows else "cc")

LIBRARY = '''
export function greet(str) as (name)
    return calldll("@", "greet", name)
export function number()
    return tonum(calldll("@", "count", ""))
export function echo(str) as (text)
    return calldll("@", "echo", text)
export call = calldll
'''
MAIN = '''import "部品/window.lig", "../共有/shared.lig"
print(greet("太郎"))
print([number(), number(), shared()])
print(echo("改行\\r\\n\\tと \\"記号\\" %") == "改行\\r\\n\\tと \\"記号\\" %")
print(count(echo("あ" * 100000)))
print(calldll("部品/@", "echo", "") == "")
print(call("部品/@", "echo", "値"))
print(beside())
'''
SHARED = '''
export function shared()
    return tonum(calldll("../アプリ/部品/@", "count", ""))
export function beside()
    return calldll("@", "echo", "隣")
'''
OUT = 'こんにちは、太郎\n[1, 2, 3]\ntrue\n100000\ntrue\n値\n隣\n'

FAILURES = {
    'calldll("no.dll", "echo", "")': "cannot open no.dll: file not found",
    'calldll("部品", "echo", "")': "cannot open 部品: file not found",
    'calldll("main.lig", "echo", "")': "cannot open main.lig: ",
    # The DLL is not searched for in the working directory.
    'calldll("@", "echo", "")': "cannot open @: file not found",
    'calldll("部品/@", "nope", "")': '部品/@ has no function "nope"',
    'calldll("部品/@", "nothing", "")': '"nothing" in 部品/@ returned NULL',
    'calldll("部品/@", "broken", "")': '"broken" in 部品/@ returned text that is not valid UTF-8',
    'calldll("部品/@", "echo", "a\\u{0}b")': 'calldll cannot pass "\\u{0}"',
    'calldll("部品/@", "echo", 1)': "Error: ",
    'calldll("部品/@", "echo")': "invalid arguments to calldll",
}


def check(mode, source, status, out, error):
    with tempfile.TemporaryDirectory() as temporary:
        root = pathlib.Path(temporary)
        app, away = root / "アプリ", root / "away"
        for folder in (app / "部品", root / "共有", away):
            folder.mkdir(parents=True)
        shutil.copy(built, app / "部品" / DLL)
        shutil.copy(built, root / "共有" / DLL)
        shutil.copy(built, away / DLL)
        for path, text in ((app / "main.lig", source), (app / "部品/window.lig", LIBRARY), (root / "共有/shared.lig", SHARED)):
            path.write_text(text.replace("@", DLL), encoding="utf-8", newline="")
        main = app / "main.lig"
        command = [lig, main]
        if mode == "--run":
            command = [lig, main, "--run"]
        if mode in ("--compile", "compile"):
            # The GCC assembler on Windows cannot open every path, so the program moves after compilation.
            build = root / "build/app"
            shutil.copytree(app, build)
            shutil.copytree(root / "共有", root / "build/共有")
            options = [build / "main.lig", "--compile"] if mode == "--compile" else ["compile", build / "main.lig", "-o", build / "main.exe"]
            result = subprocess.run([lig, *options], capture_output=True, timeout=180)
            if result.returncode:
                return f"compile failed: {result.stderr.decode()}"
            command = [app / "main.exe"]
            shutil.move(build / "main.exe", command[0])
            shutil.rmtree(root / "build")
            main.unlink()
            (app / "部品/window.lig").unlink()
        result = subprocess.run(command, cwd=away, capture_output=True, timeout=60)
        observed = result.returncode, result.stdout.decode(), result.stderr.decode()
        expected = error.replace("@", DLL)
        if observed[:2] != (status, out) or (expected not in observed[2] if status else observed[2]) or (status and "(line 1)" not in observed[2]):
            return f"observed: {observed}"


def check_far(mode):
    """A compiled program does not show the folder of a file that was on another drive, as the two are on Windows CI."""
    with tempfile.TemporaryDirectory() as near, tempfile.TemporaryDirectory(dir=pathlib.Path.cwd()) as far:
        if windows and os.environ.get("CI") and pathlib.Path(near).resolve().drive == pathlib.Path(far).resolve().drive:
            return "this check needs two drives"
        far, main = pathlib.Path(far).resolve() / "far.lig", pathlib.Path(near) / "main.lig"
        far.write_text("export function broken()\n    return [1][5]\n", encoding="utf-8")
        main.write_text(f'import "{far.as_posix()}"\nbroken()\n', encoding="utf-8")
        program = main.with_name("main.exe")
        options = [main, "--compile"] if mode == "--compile" else ["compile", main, "-o", program]
        result = subprocess.run([lig, *options], capture_output=True, timeout=180)
        if result.returncode:
            return f"compile failed: {result.stderr.decode()}"
        result = subprocess.run([program], capture_output=True, timeout=60)
        error = result.stderr.decode()
        if result.returncode != 1 or "(far.lig)" not in error:
            return f"observed: {result.returncode}, {error}"


with tempfile.TemporaryDirectory() as folder:
    built = pathlib.Path(folder) / DLL
    subprocess.run([compiler, "-shared", "-fPIC", pathlib.Path(__file__).with_name("dll-sample.c"), "-o", built], check=True)
    cases = [(mode, MAIN, 0, OUT, "") for mode in modes]
    cases += [(mode, text, 1, "", error) for mode in modes if mode != "compile" for text, error in FAILURES.items()]
    # "lig compile" builds the runtime of direct execution again, so one failure is enough.
    cases += [("compile", text, 1, "", error) for text, error in list(FAILURES.items())[:1] if "compile" in modes]
    with concurrent.futures.ThreadPoolExecutor(os.cpu_count()) as pool:
        far = [(mode, pool.submit(check_far, mode)) for mode in modes if mode in ("--compile", "compile")]
        problems = list(pool.map(lambda case: check(*case), cases))
        cases += [(mode, "a file on another drive") for mode, _ in far]
        problems += [job.result() for _, job in far]
sys.stdout.reconfigure(encoding="utf-8")
for case, problem in zip(cases, problems):
    print("FAIL" if problem else "PASS", case[0], case[1].splitlines()[0], problem or "")
sys.exit(any(problems))
