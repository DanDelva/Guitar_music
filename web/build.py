"""Construye index.html: incrusta core.js y gh3x.js (con el script de DLC de GH3 en base64)."""
import base64
from pathlib import Path

here = Path(__file__).resolve().parent
core = (here / "core.js").read_text(encoding="utf-8")
gh3x = (here / "gh3x.js").read_text(encoding="utf-8")
mystery = base64.b64encode((here.parent / "gh3live" / "resources" / "gh3-mystery-script.qb").read_bytes()).decode()
gh3x = gh3x.replace("/*MYSTERY_B64*/", mystery)
for js in (core, gh3x):
    assert "</script" not in js.lower()
html = (here / "index.src.html").read_text(encoding="utf-8")
html = html.replace("/*CORE*/", core).replace("/*GH3X*/", gh3x)
(here / "index.html").write_text(html, encoding="utf-8")
print(len(html), "bytes")
