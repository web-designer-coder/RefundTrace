"""Verify a version-to-version rollback and recovery on an isolated loopback stack."""

import argparse
import os
import subprocess
from time import perf_counter
from unittest.mock import patch

from scripts import release_check, rollout


class SimulatedSmokeFailure(RuntimeError):
    pass


def image_id(name):
    return subprocess.check_output(
        ["docker", "image", "inspect", "--format", "{{.Id}}", name], text=True
    ).strip()


def running_images():
    return tuple(
        subprocess.check_output(
            [
                "docker",
                "inspect",
                "--format",
                "{{.Image}}",
                release_check.run("ps", "-q", name).decode().strip(),
            ],
            text=True,
        ).strip()
        for name in ("api", "web")
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous")
    parser.add_argument("candidate")
    args = parser.parse_args()
    if (
        not os.environ.get("COMPOSE_PROJECT_NAME", "").startswith("tracedot-qa-")
        or not os.environ.get("RELEASE_PORT")
        or int(os.environ["RELEASE_PORT"]) == 3310
    ):
        parser.error("Use a disposable tracedot-qa project with a separate loopback port")
    previous, candidate = (
        tuple(image_id(f"tracedot-{name}:{tag}") for name in ("api", "web"))
        for tag in (args.previous, args.candidate)
    )
    if previous == candidate or running_images() != previous:
        parser.error("Start the preceding image pair before rehearsing an upgrade")
    checks = []

    def fail_once():
        checks.append(running_images())
        if len(checks) == 1:
            assert checks[-1] == candidate
            raise SimulatedSmokeFailure("Disposable release smoke failure")
        assert checks[-1] == previous
        release_check.verify()

    with patch.object(rollout, "verify", fail_once):
        try:
            rollout.main(args.candidate)
        except SimulatedSmokeFailure:
            assert checks == [candidate, previous]
        else:
            raise AssertionError("The simulated failure did not trigger rollback")
    print("Rollback restored the preceding API and web images", flush=True)
    start = perf_counter()
    rollout.main(args.candidate)
    assert running_images() == candidate
    print(
        f"Cold application replacement through health and smoke took {perf_counter() - start:.1f}s",
        flush=True,
    )
    release_check.drill()
    release_check.verify()


if __name__ == "__main__":
    main()
