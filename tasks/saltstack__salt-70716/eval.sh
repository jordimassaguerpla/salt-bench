#!/bin/bash
set -eo pipefail

cd /testbed

git apply - <<'TEST_PATCH'
diff --git a/tests/pytests/unit/utils/test_saltclass.py b/tests/pytests/unit/utils/test_saltclass.py
index 145ab730d4b3..5639effc9577 100644
--- a/tests/pytests/unit/utils/test_saltclass.py
+++ b/tests/pytests/unit/utils/test_saltclass.py
@@ -1,3 +1,7 @@
+import textwrap
+
+import pytest
+
 import salt.utils.saltclass as saltclass
 
 
@@ -61,3 +65,104 @@ def test_dict_merge_plain_extend_key_present_50755():
     assert saltclass.dict_merge({"pkgs": ["one"]}, {"pkgs": ["two"]}) == {
         "pkgs": ["one", "two"]
     }
+
+
+@pytest.fixture
+def saltclass_tree(tmp_path):
+    """
+    Write ``classes`` and a minion node to a saltclass tree and return the
+    ``salt_data`` that ``get_pillars`` expects.
+    """
+
+    def _write(classes, node):
+        (tmp_path / "classes").mkdir()
+        (tmp_path / "nodes").mkdir()
+        for name, text in classes.items():
+            (tmp_path / "classes" / f"{name}.yml").write_text(textwrap.dedent(text))
+        (tmp_path / "nodes" / "minion.yml").write_text(textwrap.dedent(node))
+        return {
+            "path": str(tmp_path),
+            "__opts__": {},
+            "__salt__": {},
+            "__grains__": {},
+            "__pillar__": {},
+            "minion_id": "minion",
+        }
+
+    return _write
+
+
+def test_get_pillars_merged_list_has_no_duplicates_70022(saltclass_tree):
+    """
+    Merging class pillars into __pillar__ must not alter the class definitions
+    that are merged again to build the final pillars. Otherwise the entries of
+    the second class show up twice.
+    """
+    salt_data = saltclass_tree(
+        {
+            "test1": """
+            pillars:
+              data:
+                - data 1 from test1
+                - data 2 from test1
+            """,
+            "test2": """
+            pillars:
+              data:
+                - data 1 from test2
+                - data 2 from test2
+            """,
+        },
+        """
+        environment: base
+
+        classes:
+          - test1
+          - test2
+        """,
+    )
+
+    assert saltclass.get_pillars("minion", salt_data)["data"] == [
+        "data 1 from test1",
+        "data 2 from test1",
+        "data 1 from test2",
+        "data 2 from test2",
+    ]
+
+
+def test_get_pillars_class_list_override_70022(saltclass_tree):
+    """
+    Merging class pillars into __pillar__ must not strip a '^' marker from the
+    class definition, or the final merge turns the override into an extend.
+    """
+    salt_data = saltclass_tree(
+        {
+            "test1": """
+            pillars:
+              data:
+                - from test1
+            """,
+            "test2": """
+            pillars:
+              data:
+                - ^
+                - from test2
+            """,
+            "test3": """
+            pillars:
+              data:
+                - from test3
+            """,
+        },
+        """
+        classes:
+          - test1
+          - test2
+          - test3
+        """,
+    )
+
+    assert saltclass.get_pillars("minion", salt_data)["data"] == [
+        "from test2",
+        "from test3",
+    ]
TEST_PATCH

echo ">>>>> Start Test Output"

set +e

python -m pytest -rA --color=no \
    tests/pytests/unit/utils/test_saltclass.py

SWEBENCH_TEST_EXIT_CODE=$?

set -e

echo ">>>>> End Test Output"
echo ">>>>> Test Exit Code: $SWEBENCH_TEST_EXIT_CODE"

