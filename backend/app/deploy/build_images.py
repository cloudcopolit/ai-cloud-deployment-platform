"""Builds several images from one archive on one machine, so that what they share is made once. Runs
with plain Python inside the customer's build, which gets this file as text (see BUILDSPEC):
standard library only.

    BUILD_SERVICES="cart orders" REPOSITORY=<registry>/<name> python3 build_images.py <source>
"""

import concurrent.futures
import json
import os
import re
import subprocess
import sys
import time

AT_ONCE = 3
MIRROR = "public.ecr.aws/docker/library/"


def command(source, build, image, mirrored=()):
    words = ["docker", "build", "--progress", "plain", "--platform", "linux/amd64", "-t", image]
    words += ["-f", os.path.join(source, build["dockerfile"])]
    for name, value in sorted((build.get("build_args") or {}).items()):
        words += ["--build-arg", name + "=" + value]
    if build.get("target"):
        words += ["--target", build["target"]]
    for name in mirrored:
        words += ["--build-context", name + "=docker-image://" + MIRROR + name]
    return [*words, os.path.join(source, build["context"])]


def official(source, build):
    """Docker's own images that a Dockerfile starts from. Amazon has a copy of each."""
    with open(os.path.join(source, build["dockerfile"]), encoding="utf-8") as file:
        names = re.findall(
            r"(?im)^\s*FROM\s+(?:--platform=\S+\s+)?([a-z0-9][\w.-]*:[\w.-]+)(?=\s|$)", file.read()
        )
    return sorted(set(names))


def run(words, log):
    done = subprocess.run(words, stdout=log, stderr=subprocess.STDOUT, check=False)  # noqa: S603
    return done.returncode


def make(source, build, repository):
    name, image = build["service"], repository + ":" + build["tag"]
    path, started = "/tmp/build-" + name + ".log", time.time()  # noqa: S108 - its own machine
    print("==> " + name + ": building", flush=True)
    with open(path, "w+", encoding="utf-8", errors="replace") as log:
        failed = run(command(source, build, image), log)
        log.seek(0)
        if failed and "toomanyrequests" in log.read():
            print("==> " + name + ": Docker Hub is busy, taking Amazon's copies", flush=True)
            failed = run(command(source, build, image, official(source, build)), log)
        failed = failed or run(["docker", "push", "--quiet", image], log)
        log.seek(0)
        lines = log.read().splitlines()
    took = round(time.time() - started)
    if failed:
        print("==> " + name + ": failed after " + str(took) + " s", flush=True)
        print("\n".join(lines[-60:]), flush=True)
        return False
    print("==> " + name + ": ready after " + str(took) + " s", flush=True)
    return True


def main():
    source, wanted = sys.argv[1], os.environ["BUILD_SERVICES"].split()
    with open(os.path.join(source, ".cloudpilot", "builds.json"), encoding="utf-8") as file:
        builds = {build["service"]: build for build in json.load(file)}
    with concurrent.futures.ThreadPoolExecutor(AT_ONCE) as pool:
        waiting = [pool.submit(make, source, builds[n], os.environ["REPOSITORY"]) for n in wanted]
        for one in concurrent.futures.as_completed(waiting):
            if not one.result():
                for other in waiting:
                    other.cancel()
                return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
