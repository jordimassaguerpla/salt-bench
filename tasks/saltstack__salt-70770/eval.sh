#!/bin/bash
set -eo pipefail

cd /testbed

git apply - <<'TEST_PATCH'
diff --git a/tests/pytests/unit/modules/test_xml.py b/tests/pytests/unit/modules/test_xml.py
index e627a5b64023..fa26c62d437e 100644
--- a/tests/pytests/unit/modules/test_xml.py
+++ b/tests/pytests/unit/modules/test_xml.py
@@ -74,3 +74,43 @@ def test_set_attribute(xml_string, tmp_path):
     assert xml_result is True
     xml_result = xml.get_attribute(str(xml_file), ".//actor[@id='3']")
     assert xml_result == {"edited": "uh-huh", "id": "3"}
+
+
+@pytest.mark.parametrize(
+    "declaration",
+    [
+        '<?xml version="1.0" encoding="UTF-8"?>',
+        '<?xml version="1.0"?>',
+        '<?xml version="1.0" encoding="ISO-8859-1"?>',
+    ],
+)
+@pytest.mark.parametrize("func", ["set_value", "set_attribute"])
+def test_set_preserves_xml_declaration(func, declaration, xml_string, tmp_path):
+    """
+    xml.set_value and xml.set_attribute must keep the XML declaration (#67939)
+    """
+    xml_file = tmp_path / "test_xml.xml"
+    xml_file.write_text(f"{declaration}\n{xml_string.strip()}", encoding="utf-8")
+    if func == "set_value":
+        assert xml.set_value(str(xml_file), ".//actor[@id='2']", "Patrick Stewart")
+    else:
+        assert xml.set_attribute(str(xml_file), ".//actor[@id='3']", "edited", "yes")
+    content = xml_file.read_text(encoding="utf-8")
+    assert content.startswith("<?xml version=")
+    assert "<?xml" not in content[5:]
+    if "ISO-8859-1" in declaration:
+        assert "ISO-8859-1" in content.splitlines()[0]
+
+
+@pytest.mark.parametrize("func", ["set_value", "set_attribute"])
+def test_set_does_not_add_xml_declaration(func, xml_string, tmp_path):
+    """
+    Files without an XML declaration must not gain one
+    """
+    xml_file = tmp_path / "test_xml.xml"
+    xml_file.write_text(xml_string)
+    if func == "set_value":
+        assert xml.set_value(str(xml_file), ".//actor[@id='2']", "Patrick Stewart")
+    else:
+        assert xml.set_attribute(str(xml_file), ".//actor[@id='3']", "edited", "yes")
+    assert not xml_file.read_text().lstrip().startswith("<?xml")

TEST_PATCH

echo ">>>>> Start Test Output"

set +e

python -m pytest -rA --color=no \
    tests/pytests/unit/modules/test_xml.py

SWEBENCH_TEST_EXIT_CODE=$?

set -e

echo ">>>>> End Test Output"
echo ">>>>> Test Exit Code: $SWEBENCH_TEST_EXIT_CODE"
