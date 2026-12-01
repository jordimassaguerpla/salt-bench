for MODEL in gemini-3.8-flash gemini-3.1-pro-preview gemini-2.5-pro; do
    RUN_ID="${MODEL}-all-002"

    uv run python scripts/run_agent.py \
        --subset ./data/salt-bench \
        --split test \
        --model "gemini/$MODEL" \
        --environment-class docker \
        -c swebench.yaml \
        -c configs/salt-bench.yaml \
        --output "results/$RUN_ID" \
        --workers 2 && \
    uv run swebench eval data/salt-bench/test.parquet \
        --task-repo . \
        --predictions "results/$RUN_ID/preds.json" \
        --run-id "$RUN_ID" \
        --workers 2
done

