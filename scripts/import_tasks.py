
import argparse
import json
import re
import shlex
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TASKS = ROOT / "tasks"
TEMPLATES = ROOT / "templates"
SOURCE = TASKS / "salt-task-instances.jsonl"


def load_instance(pr):
    with SOURCE.open() as f:
        for line in f:
            instance = json.loads(line)
            if int(instance["pull_number"]) == pr:
                return instance

    raise ValueError(f"PR {pr} not found")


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


def render_template(name, values):
    content = (TEMPLATES / name).read_text()

    for key, value in values.items():
        content = content.replace(
            "{{" + key + "}}", value
        )

    return content


def import_task(pr):
    instance = load_instance(pr)
    instance_id = instance["instance_id"]
    task_dir = TASKS / instance_id

    if task_dir.exists():
        raise FileExistsError(
            f"Task already exists: {task_dir}"
        )

    base_commit = instance["base_commit"]

    if not re.fullmatch(r"[0-9a-f]{40}", base_commit):
        raise ValueError("Invalid base commit")

    test_files = extract_test_files(
        instance["test_patch"]
    )

    dockerfile = render_template(
        "Dockerfile",
        {"BASE_COMMIT": base_commit},
    )

    eval_script = render_template(
        "eval.sh",
        {
            "TEST_PATCH": instance["test_patch"].rstrip("\n"),
            "TEST_FILES": " ".join(
                shlex.quote(path) for path in test_files
            ),
        },
    )

    image_id = instance_id.replace("__", "_1776_")

    task_yaml = f"""\
instance_id: {instance_id}
repo: {instance["repo"]}
version: "1"
base_commit: {base_commit}
split: test
datasets: []
image: swebench/sweb.eval.x86_64.{image_id}:latest
log_parser: parse_log_pytest_v2
eval_type: pass_and_fail
"""

    task_dir.mkdir()

    files = {
        "gold.patch": instance["patch"],
        "test.patch": instance["test_patch"],
        "problem_statement.md": instance["problem_statement"],
        "Dockerfile": dockerfile,
        "eval.sh": eval_script,
        "task.yaml": task_yaml,
    }

    for name, content in files.items():
        (task_dir / name).write_text(content)

    (task_dir / "eval.sh").chmod(0o755)

    print(f"Imported: {instance_id}")
    print(f"Base commit: {base_commit}")
    print("Test files:")

    for path in test_files:
        print(f"  {path}")

    print("Status: pending validation")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pr", type=int, required=True)
    args = parser.parse_args()

    import_task(args.pr)


if __name__ == "__main__":
    main()


