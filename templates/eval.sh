#!/bin/bash
set -eo pipefail

cd /testbed

git apply - <<'TEST_PATCH'
{{TEST_PATCH}}
TEST_PATCH

echo ">>>>> Start Test Output"

set +e

python -m pytest -rA --color=no \
    {{TEST_FILES}}

SWEBENCH_TEST_EXIT_CODE=$?

set -e

echo ">>>>> End Test Output"
echo ">>>>> Test Exit Code: $SWEBENCH_TEST_EXIT_CODE"

