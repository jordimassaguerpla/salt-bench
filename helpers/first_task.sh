ID=saltstack__salt-70770
TASK="tasks/$ID"
SOURCE=tasks/salt-task-instances.jsonl

mkdir -p "$TASK"

for pair in \
    patch:gold.patch \
    test_patch:test.patch \
    problem_statement:problem_statement.md
do
    FIELD="${pair%%:*}"
    FILE="${pair#*:}"

    jq -j --arg id "$ID" --arg field "$FIELD" \
        'select(.instance_id == $id) | .[$field]' \
        "$SOURCE" > "$TASK/$FILE"
done

