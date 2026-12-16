"""Run every notebook cell in a fresh Python kernel from the project root."""

from pathlib import Path

import nbformat
from nbclient import NotebookClient

root = Path(__file__).resolve().parents[1]
path = root / "notebooks/01_timeout_analysis.ipynb"
book = nbformat.reads(path.read_text(encoding="utf-8-sig"), as_version=4)
nbformat.validate(book)
NotebookClient(book, timeout=120, kernel_name="python3").execute(cwd=str(root))
output = root / ".build/timeout_analysis.ipynb"
output.parent.mkdir(exist_ok=True)
nbformat.write(book, output)
print(output)
