# Salt Bench — Quickstart

Evaluate a coding model on real Salt bugs using mini-SWE-agent and SWE-bench. The initial benchmark contains four validated tasks.

## 1. Set up the environment

Prerequisites: Git, uv, Docker (running and accessible to your user), and a Gemini API key for the baseline.

Clone the shared Salt Bench repository and enter its root directory. Run all subsequent commands from there.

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

## 6. Evaluate fine-tuning improvements

Run the original model and the fine-tuned model on the same tasks, using the same agent configuration, step budget and sampling settings where possible. Use distinct output directories and evaluation run IDs for every experiment; reusing IDs can reuse cached results.

Keep these benchmark bugs, reference patches and evaluation tests out of your fine-tuning data. Record model revision, serving configuration, agent configuration, elapsed time, step count and resolved count. Investigate infrastructure and protocol errors separately from incorrect patches.

Generated patches and trajectories are under `results/`; evaluation logs and per-task reports are under `logs/run_evaluation/`. Do not commit credentials or model weights.

See `README.md` for dataset construction, task validation and adding new Salt bugs.
