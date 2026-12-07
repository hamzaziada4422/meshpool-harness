"""Send what is known back into the DCF engine so it stops guessing."""
import json
import subprocess
import sys

PATCHER = r'''
import json, sys, pathlib

payload = json.loads(sys.stdin.read())

# 1. Learn the exact argument names the dcf_from_scanned tool expects.
try:
    import meshpool_office
except Exception as exc:
    print("NO_PACKAGE", exc)
    sys.exit(3)

print("PACKAGE_OK", getattr(meshpool_office, "__file__", "?"))
print("DIR", [n for n in dir(meshpool_office) if "dcf" in n.lower()])
'''

print("placeholder")
