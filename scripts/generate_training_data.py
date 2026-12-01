
import json
import random
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SOURCE = ROOT / "tasks/salt-task-instances.jsonl"
REPO = ROOT / "repositories/salt"
OUTPUT = ROOT / "training-data"

SEED = 42
VALIDATION_SIZE = 4

# Exclude all existing benchmark tasks.
TEST_IDS = {
    path.parent.name
    for path in (ROOT / "tasks").glob("*/tests.json")
}

SYSTEM_PROMPT = (
    "You are a software engineer specializing in Salt. "
    "Fix the reported issue using the provided source "
    "code excerpts. Return only a valid unified diff."
)


CONTEXT_LINES = 50


def extract_relevant_context(content, patch, filename):
    lines = content.splitlines()
    ranges = []

    sections = re.split(
        r"(?=^diff --git )",
        patch,
        flags=re.MULTILINE,
    )

    for section in sections:
        if not section.startswith(
            f"diff --git a/{filename} b/"
        ):
            continue

        for match in re.finditer(
            r"^@@ -(\d+)(?:,(\d+))? \+\d+(?:,\d+)? @@",
            section,
            re.MULTILINE,
        ):
            start = int(match.group(1))
            count = int(match.group(2) or 1)

            first = max(0, start - 1 - CONTEXT_LINES)
            last = min(
                len(lines),
                start - 1 + max(count, 1) + CONTEXT_LINES,
            )

            ranges.append((first, last))

    if not ranges:
        raise ValueError(f"No supported hunks in {filename}")

    # Merge overlapping ranges.
    merged = []

    for start, end in sorted(ranges):
        if merged and start <= merged[-1][1]:
            merged[-1] = (
                merged[-1][0],
                max(merged[-1][1], end),
            )
        else:
            merged.append((start, end))

    snippets = []

    for start, end in merged:
        snippets.append(
            f"Lines {start + 1}-{end}:\n"
            + "\n".join(lines[start:end])
        )

    return "\n\n".join(snippets)


def git_show(commit, filename):
    result = subprocess.run(
        [
            "git", "-C", str(REPO),
            "show", f"{commit}:{filename}",
        ],
        capture_output=True,
        text=True,
    )

    if result.returncode == 0:
        return result.stdout

    raise ValueError(result.stderr.strip())

def filter_patch(patch):
    sections = re.split(
        r"(?=^diff --git )",
        patch,
        flags=re.MULTILINE,
    )

    return "".join(
        section
        for section in sections
        if section.startswith("diff --git a/salt/")
    )


def extract_files(patch):
    return sorted(set(re.findall(
        r"^diff --git a/(.*?) b/.*$",
        patch,
        re.MULTILINE,
    )))

def generate_example(instance):
    patch = filter_patch(instance["patch"])
    commit = instance["base_commit"]
    files = extract_files(patch)

    if not patch.strip() or not files:
        raise ValueError("No Salt source code changes")

    if not instance["problem_statement"].strip():
        raise ValueError("Empty problem statement")

    context = []

    for filename in files:
        content = git_show(commit, filename)
        content = extract_relevant_context(
            content,
            patch,
            filename,
        )

        context.append(
            f"File: {filename}\n"
            f"```\n{content}\n```"
        )

    source_code = "\n\n".join(context)

    prompt = (
        f"Issue:\n{instance['problem_statement']}\n\n"
        f"Source code:\n{source_code}"
    )

    return {
        "instance_id": instance["instance_id"],
        "messages": [
            {
                "role": "system",
                "content": SYSTEM_PROMPT,
            },
            {
                "role": "user",
                "content": prompt,
            },
            {
                "role": "assistant",
                "content": patch,
            },
        ],
    }

def write_jsonl(path, examples):
    with path.open("w") as f:
        for example in examples:
            f.write(
                json.dumps(example, ensure_ascii=False) + "\n"
            )


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)

    examples = []
    rejected = []
    seen = set()

    with SOURCE.open() as f:
        for line in f:
            instance = json.loads(line)
            instance_id = instance["instance_id"]

            if instance_id in TEST_IDS:
                print(f"TEST: {instance_id}")
                continue

            if instance_id in seen:
                continue

            seen.add(instance_id)

            try:
                example = generate_example(instance)
                examples.append(example)
                print(f"OK: {instance_id}")

            except Exception as exc:
                print(f"SKIP: {instance_id}: {exc}")
                rejected.append({
                    "instance_id": instance_id,
                    "reason": str(exc),
                })

    if len(examples) <= VALIDATION_SIZE:
        raise ValueError("Not enough training examples")

    examples.sort(key=lambda x: x["instance_id"])
    random.Random(SEED).shuffle(examples)

    validation = examples[:VALIDATION_SIZE]
    train = examples[VALIDATION_SIZE:]

    write_jsonl(OUTPUT / "train.jsonl", train)
    write_jsonl(OUTPUT / "validation.jsonl", validation)
    write_jsonl(OUTPUT / "rejected.jsonl", rejected)

    manifest = {
        "seed": SEED,
        "train": [x["instance_id"] for x in train],
        "validation": [
            x["instance_id"] for x in validation
        ],
        "test": sorted(TEST_IDS),
    }

    (OUTPUT / "splits.json").write_text(
        json.dumps(manifest, indent=2) + "\n"
    )

    print("\nDataset summary")
    print(f"Training:   {len(train)}")
    print(f"Validation: {len(validation)}")
    print(f"Test:       {len(TEST_IDS)}")
    print(f"Rejected:   {len(rejected)}")


if __name__ == "__main__":
    main()

