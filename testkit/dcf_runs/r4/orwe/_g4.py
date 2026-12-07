import re
import sys

path = sys.argv[1]
s = open(path).read()
i = int(sys.argv[2])
n = int(sys.argv[3]) if len(sys.argv) > 3 else 3000
print(s[i:i + n])
