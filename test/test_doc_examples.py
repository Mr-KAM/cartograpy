"""The documentation examples must only call functions and methods that cartograpy defines."""
import importlib.util
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "tools" / "check_doc_examples.py"


def _load():
    spec = importlib.util.spec_from_file_location("check_doc_examples", TOOL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_examples_call_existing_api():
    mod = _load()
    idx = mod.Index()
    problems = []
    for site in mod.SITES:
        for page in site.rglob("*.qmd"):
            if "_site" in page.parts:
                continue
            for block in mod.CODE.findall(page.read_text(encoding="utf-8")):
                problems += [f"{page.name}: {p}" for p in mod.check_block(block, idx)]
    assert not problems, "\n".join(problems)


def test_checker_detects_unknown_calls():
    mod = _load()
    code = "from cartograpy.data import Bound, Inexistant\nb = Bound()\nb.methode_inexistante()\n"
    found = mod.check_block(code, mod.Index())
    assert any("Inexistant" in p for p in found)
    assert any("methode_inexistante" in p for p in found)
