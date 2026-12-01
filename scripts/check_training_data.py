import argparse
import json
from pathlib import Path

from transformers import AutoTokenizer

parser = argparse.ArgumentParser()
parser.add_argument("--model", required=True)
args = parser.parse_args()

tokenizer = AutoTokenizer.from_pretrained(args.model)

limits = [4096, 8192, 16384, 32768]

for split in ["train", "validation"]:
    path = Path(f"training-data/{split}.jsonl")
    results = []

    for line in path.read_text().splitlines():
        example = json.loads(line)

        tokens = tokenizer.apply_chat_template(
            example["messages"],
            tokenize=True,
            add_generation_prompt=False,
            return_dict=False,
        )

        results.append((
            example["instance_id"],
            len(tokens),
        ))

    print(f"\n{split.upper()}")

    for instance_id, count in sorted(
        results, key=lambda x: x[1], reverse=True
    ):
        print(f"{instance_id}\t{count}")

    print("\nContext window coverage:")

    for limit in limits:
        count = sum(n <= limit for _, n in results)
        print(f"{limit:>6} tokens: {count}/{len(results)}")

