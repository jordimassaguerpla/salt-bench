# Salt Bench

A reproducible benchmark for evaluating coding agents on real bugs from `saltstack/salt`, using SWE-bench 5.0.2.

The initial goal is to validate a small set of real GitHub issues with regression tests before evaluating or fine-tuning coding models. The benchmark is model-independent.

## 1. Set up the project

For an existing checkout, run `uv sync --locked` instead of initializing a new project.

Prerequisites: Git, GitHub CLI (`gh`), `jq`, `uv`, Docker and access to GitHub and Python package repositories.

```bash
mkdir salt-bench
cd salt-bench
uv init --package
uv add 'swebench==5.0.2' 'mini-swe-agent==2.4.6'
mkdir -p prs tasks candidates validation templates scripts configs
uv pip show swebench
```

The original development environment used Python 3.13. No modifications to SWE-bench have been necessary so far.

Authenticate with GitHub to avoid unauthenticated API limits:

```bash
gh auth login # if not already authenticated
export GITHUB_TOKEN="$(gh auth token)"
export GITHUB_TOKENS="$GITHUB_TOKEN"
gh api rate_limit --jq '.resources.core'
```

## 2. Collect pull requests

```bash
uv run swebench dataset collect saltstack/salt --max-pulls 200
```

The collector retrieves pull requests and attempts to extract task instances containing the issue description, base commit, reference fix and test patch.

Inspect the collected PRs:

```bash
jq -s '{total:length,merged:(map(select(.merged_at != null))|length),with_resolved_issues:(map(select((.resolved_issues|length)>0))|length)}' prs/salt-prs.jsonl

jq -s 'map(select(.merged_at != null and (.resolved_issues | length) > 0)) | length' prs/salt-prs.jsonl
```

Observed results in the original run:

| Metric | Count |
|---|---:|
| Collected PRs | 201 |
| Merged PRs | 146 |
| PRs with resolved issues | 75 |
| Merged PRs with resolved issues | 58 |

The requested limit was 200, but the collector returned 201. Future runs may return different PRs as the upstream repository changes.

### Rebuild task instances without collecting PRs again

In the original run, the PR collection succeeded but both task output files were initially empty. After exporting the GitHub token, running the dataset builder directly succeeded. Authentication/rate limiting was a suspected cause, not a confirmed diagnosis.

```bash
uv run python -m swebench.collect.build_dataset \
    prs/salt-prs.jsonl \
    tasks/salt-task-instances.jsonl
```

Monitor progress from another terminal if needed:

```bash
watch -n 2 -d 'wc -l tasks/*.jsonl*'
```

Final counts:

```text
49 tasks/salt-task-instances.jsonl
58 tasks/salt-task-instances.jsonl.all
107 total
```

The `.all` file includes instances with a non-empty fix and problem statement; the main file additionally requires a non-empty test patch. The 49 instances are candidates, not validated benchmark tasks.

## 3. Inspect and select candidates

List instance IDs and issue titles:

```bash
jq -r '[.instance_id, (.problem_statement | split("\n")[0])] | @tsv' \
    tasks/salt-task-instances.jsonl
```

Inspect patch sizes (line counts, not changed-line counts):

```bash
jq -r '[
  .pull_number,
  (.patch | split("\n") | length),
  (.test_patch | split("\n") | length),
  (.problem_statement | split("\n")[0])
] | @tsv' tasks/salt-task-instances.jsonl | sort -k2,2n
```

List files touched by test patches:

```bash
jq -r '
  .pull_number as $pr |
  .test_patch |
  split("\n")[] |
  select(startswith("+++ b/")) |
  "\($pr)\t\(.)"
' tasks/salt-task-instances.jsonl
```

Prefer small Python fixes, focused unit tests and minimal external infrastructure. Avoid broad merges, platform-specific bugs and potential duplicate/backported fixes in the first iteration.

Initial shortlist:

| PR | Bug | Test file |
|---|---|---|
| 70770 | XML declaration lost when rewriting XML | `tests/pytests/unit/modules/test_xml.py` |
| 70912 | Debian/Ubuntu kernel package matching | `tests/pytests/unit/modules/test_kernelpkg_linux_apt.py` |
| 70667 | Escaping spaces/tabs in fstab | `tests/pytests/unit/modules/test_mount.py` |
| 70708 | Fileserver prefix matching | `tests/pytests/unit/fileserver/test_prefix_matching.py` |
| 70716 | SaltClass duplicate entries | `tests/pytests/unit/utils/test_saltclass.py` |

PRs 70716 and 70858 have similar issue titles and may be duplicates or backports; investigate before including both. The shortlist is provisional.

## 4. Repository layout and task format

```text
salt-bench/
├── pyproject.toml
├── uv.lock
├── sweb.yaml
├── prs/salt-prs.jsonl
├── tasks/                         # Accepted tasks only (plus collection JSONL files)
│   ├── salt-task-instances.jsonl
│   └── saltstack__salt-70770/
│       ├── task.yaml
│       ├── tests.json
│       ├── problem_statement.md
│       ├── gold.patch
│       ├── test.patch
│       ├── eval.sh
│       └── Dockerfile
├── candidates/                    # Quarantined tasks
├── templates/{Dockerfile,eval.sh}
├── scripts/{import_tasks.py,validate_tasks.py,run_agent.py}
├── configs/salt-bench.yaml
├── validation/                    # Before/after logs and reports
├── data/salt-bench/test.parquet
├── results/                       # Agent predictions and trajectories
└── logs/run_evaluation/           # Official evaluation reports
```

Root `sweb.yaml`:

```yaml
datasets:
  - salt-bench
splits:
  - test
```

Each task contains the original issue, reference fix, regression test patch, pinned base commit, Dockerfile and evaluation script. `tests.json` contains FAIL_TO_PASS (F2P) and PASS_TO_PASS (P2P) test node IDs. The agent must see only the base checkout and issue, not the reference fix or hidden regression tests.

## 5. Automated task generation and validation

The existing scripts implement the following workflow:

1. `import_tasks.py --pr PR` reads `tasks/salt-task-instances.jsonl`, extracts the patches and issue, identifies changed pytest files, and renders the Dockerfile and evaluation script. It initially sets `datasets: []`.
2. Build the candidate Docker image from the pinned base commit.
3. `validate_tasks.py --pr PR` runs tests in two fresh offline containers: test patch only, then gold patch followed by test patch. It uses SWE-bench's `parse_log_pytest_v2` parser (with `None` as the unused second argument in 5.0.2).
4. Accept only if the test sets match, all tests pass after the gold patch, and at least one test changes from failing to passing. The current validator rejects unsupported statuses, including skips. It writes `tests.json`, sets `datasets: [salt-bench]`, and saves logs under `validation/INSTANCE/`.
5. Move unsuccessful candidates outside `tasks/` before building the dataset.

**Current implementation:** the importer and validator operate directly in `tasks/`. Automatic staging in `candidates/` and promotion on success are proposed improvements, not implemented features. SWE-bench checks every task directory, including tasks with empty dataset membership.

### Templates

`templates/Dockerfile`:

```dockerfile
FROM python:3.13-slim
RUN apt-get update && apt-get install -y git build-essential \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /testbed
RUN git init \
    && git remote add origin https://github.com/saltstack/salt.git \
    && git fetch --depth 1 origin {{BASE_COMMIT}} \
    && git checkout --detach FETCH_HEAD \
    && git remote remove origin
RUN pip install -r requirements/static/ci/py3.13/linux.lock
RUN pip install --no-deps --no-build-isolation -e .
CMD ["/bin/bash"]
```

`templates/eval.sh`:

```bash
#!/bin/bash
set -eo pipefail
cd /testbed
git apply - <<'TEST_PATCH'
{{TEST_PATCH}}
TEST_PATCH
echo ">>>>> Start Test Output"
set +e
python -m pytest -rA --color=no {{TEST_FILES}}
SWEBENCH_TEST_EXIT_CODE=$?
set -e
echo ">>>>> End Test Output"
echo ">>>>> Test Exit Code: $SWEBENCH_TEST_EXIT_CODE"
```

The test patch is embedded in the evaluation script, not copied into the agent image. The harness applies the predicted patch before running this script.

### Add a new task

From the repository root, choose an unused PR from the collected JSONL:

```bash
PR=70912  # Example; skip if already imported
uv run python scripts/import_tasks.py --pr "$PR"
docker build -t "salt-bench:$PR" "tasks/saltstack__salt-$PR/"
uv run python scripts/validate_tasks.py --pr "$PR"
```

Inspect results:

```bash
jq . "validation/saltstack__salt-$PR/report.json"
jq 'map_values(length)' "tasks/saltstack__salt-$PR/tests.json"
```

The validator also accepts `--image IMAGE` to override the default `salt-bench:PR` image. It refuses to overwrite tasks already assigned to a dataset. The importer refuses existing task directories.

### Batch import

The following is a reusable version of the original batch workflow with manual quarantine automated by the shell. Run only for PRs not already imported or quarantined.

```bash
mkdir -p candidates
for PR in 70667 70708 70716; do
    TASK="tasks/saltstack__salt-$PR"
    if [ -e "$TASK" ] || [ -e "candidates/saltstack__salt-$PR" ]; then
        echo "Skipping existing task $PR"
        continue
    fi
    if uv run python scripts/import_tasks.py --pr "$PR" &&
       docker build -t "salt-bench:$PR" "$TASK/" &&
       uv run python scripts/validate_tasks.py --pr "$PR"; then
        echo "Accepted $PR"
    else
        if [ -d "$TASK" ]; then mv "$TASK" candidates/; fi
        echo "Review candidate $PR"
    fi
done
```

This enhanced shell loop is a suggested convenience; the original import/build/validate loop was tested, followed by manual quarantine.

```bash
jq -s 'map({instance_id,accepted,FAIL_TO_PASS,PASS_TO_PASS,error})' validation/*/report.json
find tasks/ -name tests.json
```

### Candidate requiring review

PR 70708 failed during pytest collection (exit code 2): its test imports `_matches_prefix`, which is absent from the base checkout. It was moved to `candidates/saltstack__salt-70708`. Do not count collection errors as ordinary failing regression tests. Prefer tests of public behavior rather than requiring a particular private helper. The validator currently labels all exceptions REJECTED; distinguish infrastructure errors and manual-review cases in a future revision.

## 6. Manual validation reference

For a new or problematic task, inspect the patches and run the same checks manually. Example for the original XML task:

```bash
ID=saltstack__salt-70770
docker build -t salt-bench:70770 "tasks/$ID/"
docker run --rm --network none --pull never \
    -v "$PWD/tasks/$ID:/patches:ro" salt-bench:70770 \
    bash -c 'git apply /patches/test.patch && python -m pytest -rA --color=no tests/pytests/unit/modules/test_xml.py'
docker run --rm --network none --pull never \
    -v "$PWD/tasks/$ID:/patches:ro" salt-bench:70770 \
    bash -c 'git apply /patches/gold.patch && git apply /patches/test.patch && python -m pytest -rA --color=no tests/pytests/unit/modules/test_xml.py'
```

Expected: six failures and six passes before, twelve passes after. Use the validator to generate test IDs rather than copying the counts into `tests.json`.

## 7. Build the benchmark and run the gold control

```bash
uv run swebench dataset build .
uv run python - <<'PY'
import pandas as pd
df = pd.read_parquet('data/salt-bench/test.parquet')
print(df[['instance_id', 'base_commit']].to_string(index=False))
print(f'Total instances: {len(df)}')
PY
uv run swebench images build . -j 2
uv run swebench eval data/salt-bench/test.parquet \
    --task-repo . --gold --run-id salt-gold-all-001 --workers 2
```

Use `-i saltstack__salt-70770` to restrict build or evaluation to one instance. Use a fresh run ID when rerunning changed inputs, because existing evaluation reports may be reused. The official harness builds local task images with `--task-repo .`; verify that none were pulled unexpectedly.

Current frozen dataset:

| PR | Base commit | F2P | P2P |
|---|---|---:|---:|
| 70667 | `32b1c134ca9c7d6b36483ce51f383dfe40b3c73a` | 6 | 28 |
| 70716 | `3e1494c9f53ef67c27036f3106b33d1fab411805` | 2 | 6 |
| 70770 | `dcfc042145afd94e2e2416b5be582dd00fd2001d` | 6 | 6 |
| 70912 | `c955ae493ce33bca359e37248a993e2c38371a63` | 15 | 1 |
| Total | | 29 | 41 |

## 8. Negative control

Generate a nonempty, behavior-preserving patch for each task. This checks that the harness does not accept a submission merely because a patch exists.

```bash
mkdir -p results/negative-control
uv run python - <<'PY'
import json, re, subprocess
from pathlib import Path
predictions = []
for task in sorted(Path('tasks').glob('saltstack__salt-*')):
    if not (task / 'tests.json').exists():
        continue
    image = f'sweb.eval.x86_64.{task.name}:latest'
    files = re.findall(r'^diff --git a/(.*?) b/.*$', (task / 'gold.patch').read_text(), re.M)
    filename = next(f for f in files if f.startswith('salt/') and f.endswith('.py'))
    patch = subprocess.check_output([
        'docker', 'run', '--rm', '--network', 'none', '--pull', 'never',
        image, 'bash', '-c',
        'printf "\\n# Negative control\\n" >> "$1"; git diff -- "$1"',
        'negative-control', filename], text=True)
    assert patch.strip(), task.name
    predictions.append(dict(instance_id=task.name, model_name_or_path='negative-control', model_patch=patch))
Path('results/negative-control/preds.json').write_text(json.dumps(predictions, indent=2))
PY
uv run swebench eval data/salt-bench/test.parquet \
    --task-repo . --predictions results/negative-control/preds.json \
    --run-id negative-control-all-001 --workers 2
jq 'map_values(.tests_status | map_values(map_values(length)))' \
    logs/run_evaluation/negative-control-all-001/negative-control/*/report.json
```

The generator assumes an existing Python file under `salt/` is modified by each gold patch; adapt it for other task types. Expected and observed: 0/4 resolved, 0/29 F2P passing, 41/41 P2P passing, no infrastructure errors.

## 9. Configure mini-SWE-agent

Use mini-SWE-agent 2.4.6 and the native SWE-bench configuration. The reusable entry point initializes SSL before importing the agent; it does not disable certificate verification.

`scripts/run_agent.py`:

```python
import ssl
ssl.create_default_context()
from minisweagent.run.benchmarks.swebench import app
if __name__ == '__main__':
    app()
```

`configs/salt-bench.yaml`:

```yaml
environment:
  run_args:
    - "--rm"
    - "--network"
    - "none"
    - "--pull"
    - "never"
```

The model API is accessed by the host. Keep the agent container offline and do not mount task directories or forward API credentials into it. The image contains only the shallow base checkout with no Git remote. Verify with `docker run --rm IMAGE git log --oneline` and `docker run --rm IMAGE git remote -v`. Inspect the effective environment configuration in trajectory JSON (`jq '.info.config.environment' TRAJECTORY`). Network isolation was confirmed in the serialized configuration, not by an independent live network probe. This does not eliminate possible contamination in pretrained model weights.

## 10. Run Gemini experiments

Set `GEMINI_API_KEY` securely in the host environment. Do not commit credentials. Check model access directly before running a benchmark:

```bash
for MODEL in gemini-2.5-flash gemini-2.5-pro gemini-3.8-flash; do
    curl -s -H "x-goog-api-key: $GEMINI_API_KEY" \
        -H 'Content-Type: application/json' \
        "https://generativelanguage.googleapis.com/v1beta/models/$MODEL:generateContent" \
        -d '{"contents":[{"parts":[{"text":"Say hello"}]}]}' | jq '{modelVersion,error}'
done
```

Gemini 4 Argon was listed by the API but returned HTTP 403, so it was not evaluated. Listing a model does not guarantee access. Gemini 3.8 Flash returned its requested model version in the smoke test.

```bash
for MODEL in gemini-2.5-flash gemini-2.5-pro gemini-3.8-flash; do
    RUN_ID="${MODEL}-reproduction-001"
    uv run python scripts/run_agent.py \
        --subset ./data/salt-bench --split test \
        --model "gemini/$MODEL" --environment-class docker \
        -c swebench.yaml -c configs/salt-bench.yaml \
        --output "results/$RUN_ID" --workers 2 && \
    uv run swebench eval data/salt-bench/test.parquet \
        --task-repo . --predictions "results/$RUN_ID/preds.json" \
        --run-id "$RUN_ID" --workers 2
done
```

Use `--filter '^saltstack__salt-70770$'` for a single-instance agent run and the corresponding `-i` for evaluation. Keep the same agent configuration, image, dataset and step budget when comparing models. The reported experiments used default reasoning settings; effective reasoning budgets and API model versions were not recorded for every run.

## 11. Other models (planned, not evaluated)

### Local specialized model

Candidate: [ricdomolm/mini-coder-1.7b](https://huggingface.co/ricdomolm/mini-coder-1.7b), followed by its 4B variant and a Salt-fine-tuned model. A proposed vLLM setup (requires compatible hardware):

```bash
uvx --from vllm vllm serve ricdomolm/mini-coder-1.7b --max-model-len 32768
curl http://localhost:8000/v1/models
```

Example `configs/mini-coder.yaml`:

```yaml
model:
  model_name: hosted_vllm/ricdomolm/mini-coder-1.7b
  model_kwargs:
    api_base: http://localhost:8000/v1
```

```bash
uv run python scripts/run_agent.py \
    --subset ./data/salt-bench --split test \
    --model hosted_vllm/ricdomolm/mini-coder-1.7b \
    --environment-class docker -c swebench.yaml \
    -c configs/salt-bench.yaml -c configs/mini-coder.yaml \
    --output results/mini-coder-1.7b-all-001 --workers 1
uv run swebench eval data/salt-bench/test.parquet --task-repo . \
    --predictions results/mini-coder-1.7b-all-001/preds.json \
    --run-id mini-coder-1.7b-all-001 --workers 2
```

This integration is untested. Verify model-specific prompt/action format, context and output limits, LiteLLM model registration and cost metadata before comparing results. Keep fine-tuning data disjoint from benchmark issues, patches, tests and related backports.

## 12. Inspect and compare results

```bash
for RUN in gemini-all-001 gemini-2.5-pro-all-002 gemini-3.8-flash-all-002; do
    echo "$RUN"
    jq 'map_values(.tests_status | map_values(map_values(length)))' \
        logs/run_evaluation/"$RUN"/*/*/report.json
done
```

Predictions are stored in `results/RUN/preds.json`, trajectories in per-instance directories, and detailed reports in `logs/run_evaluation/RUN/MODEL/INSTANCE/report.json`. Inspect `test_output.txt` and the generated patch for unresolved tasks. Record resolved rate, F2P and P2P rates, cost, tokens, runtime, model version, reasoning settings and configuration. F2P/P2P micro-averages weight tasks with more tests more heavily; consider macro-averages as well. Missing test results can be counted as failures by the grader, so inspect ambiguous failures separately.

## 13. Reproducibility and next steps

Freeze the four accepted task directories, collected JSONL snapshot, `uv.lock`, configurations and scripts for comparison. Record image IDs and pin base image digests for stronger reproducibility (the current Python image tag is mutable). Preserve original issue text; review whether tests impose unstated requirements, as observed in XML encoding and declaration preservation. Do not tune on test tasks. Expand the dataset and repeat runs before making general claims about model quality. Publication to GitHub/Hugging Face and licensing review remain future work.

## 14. Experimental results (2026-12-01)

Four accepted tasks, 29 F2P tests and 41 P2P tests. All gold and negative controls completed without infrastructure failures. The gold control resolved 4/4; the negative control resolved 0/4 and preserved all 41 P2P tests.

| Model / control | Resolved | F2P | P2P | Ambiguous failures |
|---|---:|---:|---:|---:|
| Gold patch | 4/4 (100%) | 29/29 | 41/41 | 0 |
| Negative control | 0/4 (0%) | 0/29 | 41/41 | 0 |
| Gemini 2.5 Flash | 0/4 (0%) | 19/29 (65.5%) | 11/41 (26.8%) | 1 |
| Gemini 2.5 Pro | 0/4 (0%) | Not collected | Not collected | 0 |
| Gemini 3.8 Flash | 3/4 (75%) | Not collected | Not collected | 0 |

| Task | Gemini 2.5 Flash | Gemini 2.5 Pro | Gemini 3.8 Flash |
|---|---|---|---|
| 70667 Mount | Unresolved | Unresolved | Unresolved |
| 70716 SaltClass | Unresolved | Unresolved | Resolved |
| 70770 XML | Unresolved | Unresolved | Resolved |
| 70912 Kernelpkg | Unresolved | Unresolved | Resolved |

Gemini 2.5 Flash detailed results: Mount 0/6 F2P and 0/28 P2P; SaltClass 1/2 and 6/6; XML 4/6 and 4/6; Kernelpkg 14/15 and 1/1. The Mount failure requires investigation; the zero P2P count does not prove that 28 independent regressions occurred.

Original run IDs: `salt-gold-all-001`, `negative-control-all-001`, `gemini-all-001`, `gemini-2.5-pro-all-002`, `gemini-3.8-flash-all-002`. The two latest aggregate JSON reports confirm four completed instances each, no empty patches, infrastructure failures, ambiguous failures or errors. Detailed F2P/P2P counts for Pro and 3.8 Flash are not present in those aggregate reports.

The benchmark distinguishes model performance in this small sample. These are single-run results on four manually selected bugs, not statistically robust estimates of general coding ability or evidence of fine-tuning gains.

## Quality and Cost Comparison

The following table summarizes the results of running three Gemini models
against the four validated Salt Bench instances using mini-SWE-agent.

| Metric | Gemini 2.5 Flash | Gemini 2.5 Pro | Gemini 3.8 Flash |
|---|---:|---:|---:|
| Resolved instances | 0/4 | 0/4 | 3/4 |
| Resolved rate | 0% | 0% | 75% |
| Total cost (USD) | $0.111 | $0.519 | $2.192 |
| Average cost per instance | $0.028 | $0.130 | $0.548 |
| Cost per resolved instance | N/A | N/A | $0.731 |
| Total API calls | 98 | 48 | 248 |
| Average API calls per instance | 24.5 | 12 | 62 |

The total estimated cost of evaluating all three models was $2.82.

### Key Findings

- **Gemini 3.8 Flash** achieved the highest resolved rate (75%),
  but was approximately 19.7 times more expensive than Gemini 2.5 Flash
  and required 2.5 times more API calls.
- **Gemini 2.5 Pro** was approximately 4.7 times more expensive than
  Gemini 2.5 Flash, without improving the resolved rate.
- **Gemini 2.5 Flash** was the most cost-effective model in terms of
  cost per attempt, but did not fully resolve any of the four instances.

### Baseline for Fine-Tuning

These results establish an initial baseline for evaluating specialized
and fine-tuned models.

The objective is to achieve a comparable or higher resolved rate while
reducing inference costs and improving agent efficiency.

Relevant evaluation metrics include:

- Resolved rate.
- FAIL_TO_PASS and PASS_TO_PASS rates.
- Cost per attempted instance.
- Cost per resolved instance.
- Number of API calls.
- Execution time.
- Token consumption.

For self-hosted models, infrastructure and computational costs should
be considered instead of commercial API pricing.

### Limitations

These results are preliminary and should not be generalized beyond
the current dataset.

- The benchmark currently contains only four validated instances.
- Each model was evaluated once per instance.
- Costs are estimated by LiteLLM and may differ from actual provider billing.
- API calls are not necessarily equivalent to agent steps.
- Results reflect the combined performance of the model and the agent
  configuration, rather than the model in isolation.
- Potential training data contamination has not been ruled out.

Future work should expand the dataset, repeat experiments to measure
variability, and compare specialized models before and after fine-tuning.

## Supervised Fine-Tuning (SFT) Dataset

In addition to the evaluation benchmark, Salt Bench provides
a supervised fine-tuning dataset for specializing language
models in Salt bug fixing.

The dataset is generated from real GitHub issues and their
corresponding merged pull requests, without requiring
synthetic bugs or LLM-generated solutions.

### Dataset Splits

| Split | Instances | Purpose |
|-------|----------:|---------|
| Training | 36 | Supervised fine-tuning |
| Validation | 4 | Training loss evaluation and checkpoint selection |
| Test | 4 | Functional evaluation with SWE-bench |
| Rejected | 5 | Excluded during dataset generation |
| **Total** | **49** | |

The four benchmark instances are excluded from both the
training and validation datasets.

### Dataset Files

```text
training-data/
├── train.jsonl
├── validation.jsonl
├── rejected.jsonl
└── splits.json
```

- `train.jsonl`: supervised fine-tuning examples.
- `validation.jsonl`: held-out SFT validation examples.
- `rejected.jsonl`: rejected instances and rejection reasons.
- `splits.json`: dataset membership and random seed for
  reproducibility.

The functional evaluation dataset remains available at:

```text
data/salt-bench/test.parquet
```

### Training Example Format

Each example contains a conversation with three messages:

- **System:** instructions to fix a Salt bug and return
  a unified diff.
- **User:** the original GitHub issue and relevant source
  code excerpts from the repository before the fix.
- **Assistant:** the reference patch extracted from the
  merged pull request.

The dataset uses the following JSONL structure:

```json
{
  "instance_id": "saltstack__salt-XXXXX",
  "messages": [
    {
      "role": "system",
      "content": "Bug fixing instructions"
    },
    {
      "role": "user",
      "content": "Issue description and original source code"
    },
    {
      "role": "assistant",
      "content": "Reference unified diff"
    }
  ]
}
```

### Dataset Generation

The generation process:

1. Loads the collected SWE-bench task instances.
2. Excludes existing benchmark instances.
3. Filters reference patches to retain changes under `salt/`.
4. Retrieves the original source code at each base commit.
5. Extracts 50 lines of context before and after each
   modified region, merging overlapping regions.
6. Creates conversational SFT examples.
7. Splits the examples into training and validation sets
   using a fixed random seed (42).

Changelog entries, packaging changes and other modifications
outside the `salt/` directory are excluded.

The generation process is deterministic and does not require
an LLM, GPU, Docker containers or paid API calls.

To regenerate the datasets:

```bash
mkdir -p repositories

git clone https://github.com/saltstack/salt.git \
    repositories/salt

uv run scripts/generate_training_data.py
```

### Checking Context Length

Before fine-tuning, check the token length of each example
using the tokenizer of the target model:

```bash
uv run --with transformers \
    python scripts/check_training_data.py \
    --model <huggingface-model-id>
```

The script reports individual example lengths and dataset
coverage for the following context sizes:

- 4,096 tokens
- 8,192 tokens
- 16,384 tokens
- 32,768 tokens

Examples exceeding the selected training context length
should be filtered rather than truncating the reference
patch.

### Loading the Dataset

The JSONL files can be loaded using Hugging Face Datasets
and used with training frameworks such as Unsloth.

```python
from datasets import load_dataset

dataset = load_dataset(
    "json",
    data_files={
        "train": "training-data/train.jsonl",
        "validation": "training-data/validation.jsonl",
    },
)

print(dataset)
```

The model-specific chat template must be applied before
training.

For this experiment, supervised loss should preferably be
computed only on the assistant response (the reference
patch).

### Proposed Fine-Tuning Experiment

The initial experiment aims to determine whether supervised
fine-tuning on real Salt bug fixes improves the ability of
small language models to resolve Salt issues.

The proposed workflow is:

1. Evaluate the base model on Salt Bench.
2. Fine-tune the model using SFT with LoRA or QLoRA.
3. Monitor training and validation loss.
4. Evaluate the fine-tuned model on Salt Bench using the
   same agent configuration as the baseline.
5. Compare the results before and after fine-tuning.

Suggested evaluation metrics:

| Metric | Description |
|--------|-------------|
| Resolved instances | Number and percentage of bugs fixed |
| FAIL_TO_PASS | Previously failing tests that now pass |
| PASS_TO_PASS | Previously passing tests that still pass |
| Inference time | Time required to attempt each task |
| API calls | Number of model calls per task |
| Inference cost | Estimated cost, when applicable |

### Limitations

This is an experimental dataset intended to validate the
fine-tuning and evaluation workflow.

- The training dataset is small and is not expected to
  provide statistically robust conclusions.
- Training and validation patches have not been
  functionally validated with unit tests.
- Filtering patches may remove changes required for a
  complete fix.
- Relevant source code is selected using the reference
  patch, providing oracle bug localization.
- The model learns patch generation rather than repository
  exploration or tool usage.
- Source code excerpts may omit relevant dependencies,
  imports or definitions.
- Duplicate issues, related fixes and backports have not
  yet been systematically identified across dataset splits.
- Potential contamination from model pre-training has not
  been ruled out.

Unlike the SFT datasets, the four functional benchmark
instances have been validated using both reference patches
and negative controls.

### Future Work

- Expand the training, validation and evaluation datasets.
- Detect duplicate issues and related fixes across splits.
- Validate training patches with unit tests.
- Generate executable agent trajectories from real bugs.
- Compare direct patch SFT against agent trajectory SFT.
- Evaluate specialized small language models against
  general-purpose models.
- Measure quality, inference time and resource consumption.
