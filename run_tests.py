"""Run every backend test. Usage: python run_tests.py   (needs: pip install -r requirements-dev.txt)
Each test file prints PASS/FAIL lines; any FAIL or non-zero exit fails the run."""
import glob, os, subprocess, sys

here = os.path.dirname(os.path.abspath(__file__))
failed, total = [], 0
for path in sorted(glob.glob(os.path.join(here, "tests", "test_*.py"))):
    name = os.path.basename(path)
    p = subprocess.run([sys.executable, path], capture_output=True, text=True, cwd=here)
    lines = p.stdout.splitlines()
    passes = sum(1 for l in lines if l.startswith("PASS"))
    fails = [l for l in lines if l.startswith("FAIL")]
    total += passes
    status = "ok  " if p.returncode == 0 and not fails else "FAIL"
    print(f"{status} {name}: {passes} checks")
    if status == "FAIL":
        failed.append(name)
        for l in fails: print("    " + l)
        if p.returncode != 0 and not fails: print("    " + (p.stderr.strip().splitlines() or ["exit code " + str(p.returncode)])[-1])
print(f"\n{total} checks passed; {len(failed)} file(s) failed")
sys.exit(1 if failed else 0)
