
import argparse
import json
import re
import subprocess
from pathlib import Path

import yaml

from swebench.harness.log_parsers.python import parse_log_pytest_v2


ROOT = Path(__file__).resolve().parents[1]
TASKS = ROOT / "tasks"
VALIDATION = ROOT / "validation"


def extract_test_files(test_patch):
    files = set()

    for line in test_patch.splitlines():
        if line.startswith("+++ b/"):
            path = line.removeprefix("+++ b/")

            if (
                path.startswith("tests/pytests/")
                and Path(path).name.startswith("test_")
                and path.endswith(".py")
            ):
                files.add(path)

    if not files:
        raise ValueError("No supported pytest files found")

    return sorted(files)


def run_tests(image, task_dir, test_files, gold=False):
    # Apply patches in the same order as the evaluation harness:
    # model/gold patch first, then test patch.
    script = """
set -e
cd /testbed

if [ "$APPLY_GOLD" = "1" ]; then
    git apply /patches/gold.patch
fi

git apply /patches/test.patch

echo ">>>>> Start Test Output"

set +e
python -m pytest -rA --color=no "$@"
rc=$?
set -e

echo ">>>>> End Test Output"
echo ">>>>> Test Exit Code: $rc"

exit "$rc"
"""

    command = [
        "docker", "run",
        "--rm",
        "--network", "none",
        "--pull", "never",
        "-v", f"{task_dir}:/patches:ro",
        "-e", f"APPLY_GOLD={int(gold)}",
        image,
        "bash", "-c", script,
        "validate",
        *test_files,
    ]

    result = subprocess.run(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
    )

    return result.returncode, result.stdout


def parse_results(output, returncode):
    match = re.search(
        r">>>>> Start Test Output\n"
        r"(.*?)"
        r">>>>> End Test Output",
        output,
        re.DOTALL,
    )

    if not match:
        raise ValueError(
            "Missing test output markers; "
            "patch application or container execution failed"
        )

    if returncode not in (0, 1):
        raise ValueError(
            f"Unexpected pytest exit code: {returncode}"
        )

    test_output = match.group(1)

    results = parse_log_pytest_v2(test_output, None)

    if not results:
        raise ValueError("No test results parsed")

    unsupported = {
        test: status
        for test, status in results.items()
        if status not in ("PASSED", "FAILED")
    }

    if unsupported:
        raise ValueError(
            f"Unsupported test statuses: {unsupported}"
        )

    failures = sum(
        status == "FAILED"
        for status in results.values()
    )

    if returncode == 0 and failures:
        raise ValueError(
            "Pytest succeeded but parser reports failures"
        )

    if returncode == 1 and not failures:
        raise ValueError(
            "Pytest failed but parser found no failed tests"
        )

    return results


def classify_tests(before, after):
    if set(before) != set(after):
        raise ValueError(
            "Different test sets before and after the fix"
        )

    fail_to_pass = sorted(
        test
        for test in before
        if before[test] == "FAILED"
        and after[test] == "PASSED"
    )

    pass_to_pass = sorted(
        test
        for test in before
        if before[test] == "PASSED"
        and after[test] == "PASSED"
    )

    remaining_failures = sorted(
        test
        for test, status in after.items()
        if status != "PASSED"
    )

    if remaining_failures:
        raise ValueError(
            f"Tests still failing after gold patch: "
            f"{remaining_failures}"
        )

    if not fail_to_pass:
        raise ValueError("No FAIL_TO_PASS tests found")

    return {
        "FAIL_TO_PASS": fail_to_pass,
        "PASS_TO_PASS": pass_to_pass,
    }


def write_json(path, data):
    path.write_text(
        json.dumps(data, indent=2) + "\n"
    )


def validate_task(pr, image=None):
    instance_id = f"saltstack__salt-{pr}"
    task_dir = TASKS / instance_id
    log_dir = VALIDATION / instance_id

    if not task_dir.is_dir():
        raise FileNotFoundError(task_dir)

    metadata_path = task_dir / "task.yaml"
    metadata = yaml.safe_load(metadata_path.read_text())

    if metadata.get("datasets"):
        raise ValueError(
            "Task is already published; "
            "refusing to overwrite its validation"
        )

    image = image or f"salt-bench:{pr}"

    log_dir.mkdir(parents=True, exist_ok=True)

    report = {
        "instance_id": instance_id,
        "base_commit": metadata["base_commit"],
        "image": image,
        "accepted": False,
    }

    try:
        # Ensure we are validating the expected base commit.
        actual_commit = subprocess.check_output(
            [
                "docker", "run", "--rm",
                "--network", "none",
                "--pull", "never",
                image,
                "git", "rev-parse", "HEAD",
            ],
            text=True,
        ).strip()

        if actual_commit != metadata["base_commit"]:
            raise ValueError(
                f"Unexpected image commit: {actual_commit}"
            )

        test_files = extract_test_files(
            (task_dir / "test.patch").read_text()
        )

        report["test_files"] = test_files

        print(f"Validating: {instance_id}", flush=True)
        print(f"Image: {image}", flush=True)

        print("Running BEFORE tests...", flush=True)

        before_rc, before_log = run_tests(
            image, task_dir, test_files, gold=False
        )

        (log_dir / "before.log").write_text(before_log)
        report["before_exit_code"] = before_rc

        before = parse_results(before_log, before_rc)
        report["before"] = before

        print("Running AFTER tests...", flush=True)

        after_rc, after_log = run_tests(
            image, task_dir, test_files, gold=True
        )

        (log_dir / "after.log").write_text(after_log)
        report["after_exit_code"] = after_rc

        after = parse_results(after_log, after_rc)
        report["after"] = after

        tests = classify_tests(before, after)

        write_json(task_dir / "tests.json", tests)

        metadata["datasets"] = ["salt-bench"]

        metadata_path.write_text(
            yaml.safe_dump(metadata, sort_keys=False)
        )

        report["accepted"] = True
        report["FAIL_TO_PASS"] = len(tests["FAIL_TO_PASS"])
        report["PASS_TO_PASS"] = len(tests["PASS_TO_PASS"])

        print(f"FAIL_TO_PASS: {report['FAIL_TO_PASS']}")
        print(f"PASS_TO_PASS: {report['PASS_TO_PASS']}")
        print("Status: ACCEPTED")

    except Exception as exc:
        report["error"] = str(exc)
        print(f"Status: REJECTED")
        print(f"Reason: {exc}")

    finally:
        write_json(log_dir / "report.json", report)

    return report["accepted"]


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("--pr", type=int, required=True)
    parser.add_argument("--image", default=None)

    args = parser.parse_args()

    accepted = validate_task(args.pr, args.image)

    raise SystemExit(0 if accepted else 1)


if __name__ == "__main__":
    main()


