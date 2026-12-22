"""Roll out a local image pair, restoring the running pair on failed health or smoke checks."""

import os
import subprocess
import sys

from scripts.release_check import ROOT, compose, run, verify


def deploy(tag):
    os.environ["RELEASE_TAG"] = tag
    subprocess.run(
        [*compose, "up", "--no-build", "--pull", "never", "-d", "--wait", "--wait-timeout", "150"],
        cwd=ROOT,
        check=True,
    )
    verify()


def main(tag):
    if tag == "rollback":
        raise SystemExit("rollback is reserved for the last running image pair")
    for service in ("api", "web"):
        subprocess.run(
            ["docker", "image", "inspect", "--format", "{{.Id}}", f"tracedot-{service}:{tag}"],
            check=True,
        )
    previous = {}
    for service in ("api", "web"):
        cid = run("ps", "-q", service).decode().strip()
        if cid:
            previous[service] = subprocess.check_output(
                ["docker", "inspect", "--format", "{{.Image}}", cid], text=True
            ).strip()
    if len(previous) == 2:
        for service, image in previous.items():
            subprocess.run(["docker", "tag", image, f"tracedot-{service}:rollback"], check=True)
    try:
        deploy(tag)
    except (
        subprocess.SubprocessError,
        AssertionError,
        RuntimeError,
        ValueError,
        KeyError,
        OSError,
    ):
        if len(previous) == 2:
            print("Restoring previous application images", file=sys.stderr)
            deploy("rollback")
        raise


if __name__ == "__main__":
    main(sys.argv[1])
