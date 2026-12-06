#!/usr/bin/env python3

import subprocess
from pathlib import Path

BASE = Path("eval/benchmark_clones")

REPOS = {
    "fastapi_full-stack-fastapi-template": (
        "https://github.com/fastapi/full-stack-fastapi-template.git",
        "b1125d8839482cb7bbae603ddc6d0081bf87532e",
    ),
    "heroku_nodejs-getting-started": (
        "https://github.com/heroku/nodejs-getting-started.git",
        "8b8dec11fcf027522a857e0c831ee01b7124f673",
    ),
    "mdn_beginner-html-site": (
        "https://github.com/mdn/beginner-html-site.git",
        "6cf801f2ce32e60e3be46038b85f0ee5f9dd0ef9",
    ),
    "spring-projects_spring-petclinic": (
        "https://github.com/spring-projects/spring-petclinic.git",
        "500158f732419217507c7656904b8e6aa1bcc0d6",
    ),
    "dockersamples_example-voting-app": (
        "https://github.com/dockersamples/example-voting-app.git",
        "63e9150ca17af4ed05880d4245e486481f73fcb4",
    ),
    "pallets_flask": (
        "https://github.com/pallets/flask.git",
        "d086db856be187255b8ec61ef409357393020f32",
    ),
    "expressjs_express": (
        "https://github.com/expressjs/express.git",
        "1c6f1b0fe4000977b9a7b4f34097e4d527dd9824",
    ),
    "heroku_python-getting-started": (
        "https://github.com/heroku/python-getting-started.git",
        "561bc55e4aaf22f98c040611fd613994547b31bb",
    ),
    "brocoders_nestjs-boilerplate": (
        "https://github.com/brocoders/nestjs-boilerplate.git",
        "9620f159eefe38f47747d02ab162852367c5472c",
    ),
    "vercel_commerce": (
        "https://github.com/vercel/commerce.git",
        "f7521d57d29f0eb3d23c1399cf9bb299d61fcd21",
    ),
    "GoogleCloudPlatform_microservices-demo": (
        "https://github.com/GoogleCloudPlatform/microservices-demo.git",
        "38e7348eb289eb5b87c0c6e8cb19ced0449dc389",
    ),
    "testdrivenio_fastapi-tdd-docker": (
        "https://github.com/testdrivenio/fastapi-tdd-docker.git",
        "16433b6621e9afd801de8eba9738a6bfefb1f601",
    ),
    "gothinkster_golang-gin-realworld-example-app": (
        "https://github.com/gothinkster/golang-gin-realworld-example-app.git",
        "626c372d259472148d93303f74aa9b9a1cdcef24",
    ),
    "mdn_todo-react": (
        "https://github.com/mdn/todo-react.git",
        "d28218cfb353d474c0cb51b495325db6eb908622",
    ),
}

def run(cmd, cwd=None, timeout=180):
    return subprocess.run(
        cmd,
        cwd=cwd,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=timeout,
    )

def has_commit(repo_dir, sha):
    result = run(
        ["git", "cat-file", "-e", f"{sha}^{{commit}}"],
        cwd=repo_dir,
        timeout=30,
    )
    return result.returncode == 0

def recover(name, url, sha):
    target = BASE / name

    print(f"\n{'=' * 70}")
    print(f"REPOSITORY: {name}")
    print(f"TARGET SHA: {sha}")

    try:
        if not target.exists():
            print("Cloning repository...")
            result = run(
                ["git", "clone", "--filter=blob:none", "--no-checkout", url, str(target)],
                timeout=240,
            )
            if result.returncode != 0:
                print("CLONE FAILED:")
                print(result.stdout[-3000:])
                return "FAILED"

        if not (target / ".git").exists():
            print("ERROR: target exists but is not a Git repository.")
            return "FAILED"

        if not has_commit(target, sha):
            print("Historical commit not present locally. Fetching exact SHA...")
            result = run(
                ["git", "fetch", "--no-tags", "origin", sha],
                cwd=target,
                timeout=180,
            )
            if result.returncode != 0:
                print("FETCH FAILED:")
                print(result.stdout[-3000:])
                return "FAILED"

        if not has_commit(target, sha):
            print("ERROR: commit still unavailable after fetch.")
            return "FAILED"

        print("Checking out historical commit...")
        result = run(
            ["git", "checkout", "--force", "--detach", sha],
            cwd=target,
            timeout=180,
        )
        if result.returncode != 0:
            print("CHECKOUT FAILED:")
            print(result.stdout[-3000:])
            return "FAILED"

        actual = run(["git", "rev-parse", "HEAD"], cwd=target, timeout=30)
        actual_sha = actual.stdout.strip()

        if actual_sha != sha:
            print(f"SHA MISMATCH: {actual_sha}")
            return "FAILED"

        status = run(["git", "status", "--porcelain"], cwd=target, timeout=30)
        if status.stdout.strip():
            print("WARNING: working tree is not clean:")
            print(status.stdout[:2000])
            return "VERIFIED_DIRTY"

        print(f"SUCCESS: verified {actual_sha}")
        return "SUCCESS"

    except subprocess.TimeoutExpired:
        print("ERROR: command timed out.")
        return "TIMEOUT"
    except Exception as exc:
        print(f"ERROR: {exc}")
        return "FAILED"

def main():
    BASE.mkdir(parents=True, exist_ok=True)

    results = {}

    # Delivery-Plus was already recovered and verified manually.
    delivery_dir = BASE / "Delivery-Plus0_delivery-plus"
    delivery_sha = "0d2fa8a27090beecd39d16472a1412dcf64df775"

    if delivery_dir.exists() and has_commit(delivery_dir, delivery_sha):
        actual = run(["git", "rev-parse", "HEAD"], cwd=delivery_dir)
        if actual.stdout.strip() == delivery_sha:
            results["Delivery-Plus0_delivery-plus"] = "SUCCESS (PRE-VERIFIED)"
        else:
            results["Delivery-Plus0_delivery-plus"] = "NEEDS CHECK"
    else:
        results["Delivery-Plus0_delivery-plus"] = "NEEDS CHECK"

    for name, (url, sha) in REPOS.items():
        results[name] = recover(name, url, sha)

    print("\n\n" + "=" * 70)
    print("RECOVERY SUMMARY")
    print("=" * 70)

    for name, status in results.items():
        print(f"{status:24} {name}")

    successes = sum(
        status.startswith("SUCCESS")
        for status in results.values()
    )

    print(f"\nVerified repositories: {successes}/{len(results)}")
    print(f"Failed/incomplete: {len(results) - successes}")

    # Persist a simple recovery report.
    report = BASE / "recovery_report.txt"
    with report.open("w") as f:
        for name, status in results.items():
            f.write(f"{status}\t{name}\n")

    print(f"Report saved to: {report}")

if __name__ == "__main__":
    main()
