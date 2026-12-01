# Salt Bench — Quickstart

Evaluate a coding model on real Salt bugs using mini-SWE-agent and SWE-bench. The initial benchmark contains four validated tasks. The repository also includes ready-to-use supervised fine-tuning (SFT) datasets for training a Salt bug-fixing model.

## 1. Set up the environment

Prerequisites: Git, uv, Docker (running and accessible to your user), and a Gemini API key for the baseline.

Clone the public Salt Bench repository and enter its root directory. Run all subsequent commands from there.

```bash
uv sync
uv run swebench dataset build .
uv run swebench images build . -j 2
```

The dataset is generated at `data/salt-bench/test.parquet`. Building the images requires internet access. Agent containers are subsequently run without network access using `configs/salt-bench.yaml`.

## 2. Verify the benchmark (optional)

```bash
uv run swebench eval data/salt-bench/test.parquet \
    --task-repo . --gold --run-id quickstart-gold-001 --workers 2
```

Expected: 4/4 resolved, with no infrastructure errors.

## 3. Run the Gemini baseline

Set your API key without putting it into Git:

```bash
read -rsp 'Gemini API key: ' GEMINI_API_KEY; echo
export GEMINI_API_KEY
```

Generate patches:

```bash
uv run python scripts/run_agent.py \
    --subset ./data/salt-bench --split test \
    --model gemini/gemini-3.8-flash \
    --environment-class docker \
    -c swebench.yaml -c configs/salt-bench.yaml \
    --output results/quickstart-gemini-001 --workers 1
```

Evaluate the generated patches:

```bash
uv run swebench eval data/salt-bench/test.parquet \
    --task-repo . \
    --predictions results/quickstart-gemini-001/preds.json \
    --run-id quickstart-gemini-001 --workers 2
```

If your API key cannot access Gemini 3.8 Flash, use `gemini/gemini-2.5-flash` and a different output directory and run ID.

To smoke-test a single task, add `--filter '^saltstack__salt-70770$'` to the agent command and `-i saltstack__salt-70770` to the evaluation command. Use separate run IDs for smoke tests and full runs.

## 4. Run your own model

The model must be served through a backend supported by LiteLLM. The following example assumes an OpenAI-compatible chat-completions endpoint (for example, vLLM) and a model that supports native tool calling. This custom-model configuration has not yet been validated in Salt Bench.

If you already have a server, skip the serving example. Otherwise, on a machine with sufficient GPU memory and a compatible vLLM installation:

```bash
vllm serve /path/to/your/model --served-model-name salt-coder
```

Native tool calling may require model-specific vLLM flags, a tool-call parser and a compatible chat template. Consult your model's documentation. An endpoint that can generate plain text is not necessarily sufficient for this agent configuration.

On the machine running Salt Bench:

```bash
export OPENAI_API_BASE=http://YOUR_SERVER:8000/v1
export OPENAI_API_KEY=EMPTY  # Only for a server that does not require authentication
export MODEL_ID=salt-coder
curl -fsS "$OPENAI_API_BASE/models" -H "Authorization: Bearer $OPENAI_API_KEY"
```

Use your actual API key if the endpoint requires authentication. Keep the inference endpoint private or appropriately secured.

Create `configs/custom-model.yaml`:

```yaml
model:
  cost_tracking: ignore_errors
```

Run the agent:

```bash
MSWEA_COST_TRACKING=ignore_errors \
uv run python scripts/run_agent.py \
    --subset ./data/salt-bench --split test \
    --model "openai/$MODEL_ID" \
    --environment-class docker \
    -c swebench.yaml -c configs/salt-bench.yaml \
    -c configs/custom-model.yaml \
    --output results/quickstart-custom-001 --workers 1
```

Start with the single-task smoke test described above. Verify that the model executes tool calls and produces a patch before running the full dataset. If it cannot emit native tool calls, the agent protocol must be adapted and validated separately; do not interpret a protocol failure as a coding failure.

Evaluate:

```bash
uv run swebench eval data/salt-bench/test.parquet \
    --task-repo . \
    --predictions results/quickstart-custom-001/preds.json \
    --run-id quickstart-custom-001 --workers 2
```

## 5. Compare results

Inspect the per-task reports:

```bash
for RUN in quickstart-gemini-001 quickstart-custom-001; do
    echo "=== $RUN ==="
    jq 'map_values(.tests_status | map_values(map_values(length)))' \
        logs/run_evaluation/"$RUN"/*/*/report.json
done
```

The evaluation command also prints the overall resolved count.

| Metric | Meaning |
| --- | --- |
| Resolved | All required regression and existing tests pass |
| FAIL_TO_PASS | Tests that fail on the original code and pass with the reference fix |
| PASS_TO_PASS | Existing passing tests that should remain passing |

Initial reference results (four tasks, single runs):

| Model/control | Resolved |
| --- | ---: |
| Gold patches | 4/4 |
| Negative control | 0/4 |
| Gemini 3.8 Flash | 3/4 |
| Gemini 2.5 Flash | 0/4 |
| Gemini 2.5 Pro | 0/4 |

These are preliminary results on a small dataset, not general model rankings. Local model costs may be untracked, not zero.

## 6. Prepare the fine-tuning data

The JSONL datasets are already generated. You do not need Docker, a teacher model or an API key to use them.

| File | Examples | Purpose |
| --- | ---: | --- |
| `training-data/train.jsonl` | 36 | SFT training |
| `training-data/validation.jsonl` | 4 | Validation loss and checkpoint selection |
| `training-data/rejected.jsonl` | 5 | Rejection reasons |
| `training-data/splits.json` | — | Split membership and random seed |
| `data/salt-bench/test.parquet` | 4 | Functional evaluation only |

Each SFT example contains `instance_id` and `messages`: system instructions, the issue and original source excerpts (user), and the reference unified diff (assistant). The four benchmark instances are excluded from SFT.

### Check the target model's context length

```bash
MODEL_ID=your-huggingface-model-id
uv run --with transformers python scripts/check_training_data.py \
    --model "$MODEL_ID"
```

The script reports token counts and coverage at 4,096, 8,192, 16,384 and 32,768 tokens. Start with a context length supported by your model and GPU (for example, 8,192 if coverage is sufficient). Filter oversized examples in both splits rather than truncating reference patches. Record the retained instance IDs and use the same validation subset across comparable runs.

### Load the data in your Unsloth training environment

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

Use a model-compatible chat template and SFT with LoRA or QLoRA. Prefer assistant-only loss, verifying that the trainer and template support the required masking. Monitor validation loss and save the selected checkpoint. The exact Unsloth configuration depends on the base model and GPU; no training run has been validated yet.

### Regenerate the datasets (optional)

```bash
mkdir -p repositories
git clone https://github.com/saltstack/salt.git repositories/salt
uv run scripts/generate_training_data.py
```

Skip the clone if the repository is already available at that path. The generator uses the collected task instances, retains patch changes under `salt/`, retrieves original code at the base commit and extracts 50 lines around each changed region. It uses seed 42 for the train/validation split. Review `splits.json` and `rejected.jsonl` after regeneration.

The SFT patches are not functionally validated and filtering may omit necessary changes. Gold-patch-based context selection provides oracle localization; the data teaches patch generation, not agent tool use. Related fixes and backports have not been systematically deduplicated across splits.

## 7. Evaluate fine-tuning improvements

Before training, establish the original model baseline using section 4. After training, serve the selected fine-tuned checkpoint (or load its adapter using a compatible backend) and repeat section 4 with a new model ID and run ID.

Run the original model and the fine-tuned model on the same tasks, using the same agent configuration, step budget and sampling settings where possible. Use distinct output directories and evaluation run IDs for every experiment; reusing IDs can reuse cached results.

Keep these benchmark bugs, reference patches and evaluation tests out of your fine-tuning data. Select checkpoints using SFT validation loss, not benchmark test results. If benchmark results guide further training decisions, treat those tasks as development data and reserve a new final holdout. Record model revision, serving configuration, agent configuration, elapsed time, step count and resolved count. Investigate infrastructure and protocol errors separately from incorrect patches.

Generated patches and trajectories are under `results/`; evaluation logs and per-task reports are under `logs/run_evaluation/`. Do not commit credentials or model weights.

See `README.md` for dataset construction, task validation, SFT dataset limitations and adding new Salt bugs.
