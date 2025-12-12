import xml.etree.ElementTree as ET
import json
root = ET.parse('results/results_post.xml').getroot()
tests = int(root.attrib.get('tests', '0'))
failures = int(root.attrib.get('failures', '0'))
skipped = int(root.attrib.get('skipped', '0'))
passed = tests - failures - skipped
out = {'tests_run': tests, 'tests_passed': passed, 'tests_failed': failures, 'skipped': skipped}
with open('results/results_post.json', 'w') as f:
    f.write(json.dumps(out, indent=2))
print(out)
