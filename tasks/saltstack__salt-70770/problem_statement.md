[BUG] xml.set_value removes xml header from file
**Description**
The command `xml.set_value`  removes the xml version header from the resulting file. Is that by design?

**Setup**
Consider the file `/tmp/set_value_test.xml` with the following content:
```
<?xml version="1.0" encoding="UTF-8"?>
<one>
  <two>
    <key>
      <default>true</default>
    </key>
  </two>
</one>
```

**Current behavior**
After running the command:
`salt <host> xml.set_value /tmp/set_value_test.xml './/two/key/default' '"false"'`

`/tmp/set_value_test.xml` contains the following:
```
<one>
  <two>
    <key>
      <default>false</default>
    </key>
  </two>
```

**Expected behavior**
The file `/tmp/set_value_test.xml` to contain the following:
```
<?xml version="1.0" encoding="UTF-8"?>
<one>
  <two>
    <key>
      <default>false</default>
    </key>
  </two>
</one>
```

**Versions Report**

```yaml
Salt Version:
          Salt: 3006.10
```
