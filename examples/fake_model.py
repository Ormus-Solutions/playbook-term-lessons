"""Stands in for a model in the demo: it reads the prompt and always gives the answer in answer.json.

Its third lesson is wrong on purpose. Its quote leaves out the "not" of the page.
"""

import sys
from pathlib import Path

sys.stdin.read()
print(Path(__file__).with_name("answer.json").read_text(encoding="utf-8"))
