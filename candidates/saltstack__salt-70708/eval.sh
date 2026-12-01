#!/bin/bash
set -eo pipefail

cd /testbed

git apply - <<'TEST_PATCH'
diff --git a/tests/pytests/unit/fileserver/test_prefix_matching.py b/tests/pytests/unit/fileserver/test_prefix_matching.py
new file mode 100644
index 000000000000..6d4a1ba570fe
--- /dev/null
+++ b/tests/pytests/unit/fileserver/test_prefix_matching.py
@@ -0,0 +1,34 @@
+import pytest
+
+from salt.fileserver import _matches_prefix
+
+FILES = [
+    "demo/a_file",
+    "demo/a/b_file",
+    "demo/a/b/c_file",
+    "demo/a/b/c_file2",
+    "demo/a/b/c/targetfile1",
+    "demo/a/b/c/targetfile2",
+]
+
+
+@pytest.mark.parametrize(
+    "prefix,expected",
+    [
+        ("", FILES),
+        ("/", FILES),
+        ("demo/a/b/c/", ["demo/a/b/c/targetfile1", "demo/a/b/c/targetfile2"]),
+        ("/demo/a/b/c/", ["demo/a/b/c/targetfile1", "demo/a/b/c/targetfile2"]),
+        (
+            "demo/a/b/c",
+            [
+                "demo/a/b/c_file",
+                "demo/a/b/c_file2",
+                "demo/a/b/c/targetfile1",
+                "demo/a/b/c/targetfile2",
+            ],
+        ),
+    ],
+)
+def test_matches_prefix(prefix, expected):
+    assert [f for f in FILES if _matches_prefix(f, prefix)] == expected
TEST_PATCH

echo ">>>>> Start Test Output"

set +e

python -m pytest -rA --color=no \
    tests/pytests/unit/fileserver/test_prefix_matching.py

SWEBENCH_TEST_EXIT_CODE=$?

set -e

echo ">>>>> End Test Output"
echo ">>>>> Test Exit Code: $SWEBENCH_TEST_EXIT_CODE"

