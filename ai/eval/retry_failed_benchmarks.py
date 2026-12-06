import shutil
import subprocess
from pathlib import Path

BASE = Path("eval/benchmark_clones")

FAILED = {
    "pallets_flask": (
        "https://github.com/pallets/flask.git",
        "d086db856be187255b8ec61ef409357393020f32",
    ),
    "GoogleCloudPlatform_microservices-demo": (
        "https://github.com/GoogleCloudPlatform/microservices-demo.git",
        "38e7348eb289eb5b87c0c6e8cb19ced0449dc389",
    ),
}

def run(cmd, cwd=None, timeout=150):
    return subprocess.run(
        cmd,
        cwd=cwd,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=timeout,
    )

def recover(name, url, sha):
    target = BASE / name

    print(f"\n{'='*60}\n{name}\nExpected SHA: {sha}")

    for attempt in range(1, 3):
        print(f"\nAttempt {attempt}/2")

        try:
            if not target.exists() or not (target / ".git").exists():
                if target.exists():
                    print("Removing incomplete benchmark directory...")
                    shutil.rmtree(target)

                result = run(
                    ["git", "clone", "--filter=blob:none",
                     "--no-checkout", url, str(target)],
                    timeout=150,
                )

                if result.returncode:
                    print(result.stdout[-2000:])
                    continue

            # Check whether exact commit is already available
            check = run(
                ["git", "cat-file", "-e", f"{sha}^{{commit}}"],
                cwd=target,
                timeout=30,
            )

            if check.returncode:
                print("Fetching historical commit...")
                result = run(
                    ["git", "fetch", "--no-tags", "origin", sha],
                    cwd=target,
                    timeout=150,
                )

                if result.returncode:
                    print(result.stdout[-2000:])
                    continue

            print("Checking out exact historical commit...")
            result = run(
                ["git", "checkout", "--force", "--detach", sha],
                cwd=target,
                timeout=150,
            )

            if result.returncode:
                print(result.stdout[-2000:])
                continue

            actual = run(["git", "rev-parse", "HEAD"], cwd=target)

            if actual.stdout.strip() != sha:
                print("SHA mismatch!")
                continue

            status = run(["git", "status", "--porcelain"], cwd=target)

            if status.stdout.strip():
                print("Working tree is dirty!")
                print(status.stdout)
                continue

            print(f"VERIFIED: {sha}")
            return "SUCCESS"

        except subprocess.TimeoutExpired:
            print("Timed out. Moving to next attempt.")
        except Exception as e:
            print(f"Error: {e}")

    return "FAILED"

def main():
    results = {}

    for name, (url, sha) in FAILED.items():
        results[name] = recover(name, url, sha)

    print("\n" + "="*60)
    print("RETRY SUMMARY")
    for name, status in results.items():
        print(f"{status:12} {name}")

if __name__ == "__main__":
    main()
