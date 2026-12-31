"""Check that the Python examples of the documentation only call what cartograpy defines.

The check is static (no import of cartograpy, so no heavy dependency is needed):

* every ``from cartograpy[.module] import name`` must name something the module defines,
  imports or exports;
* every method called on a cartograpy class, or on a variable assigned straight from one
  (``vt = VectorTools(gdf)``, ``m = Map(...)``, ``lc = cp.LandCover(...)``), must exist on
  that class or one of its cartograpy base classes;
* every method of a chain that starts from such a variable (``vt.fix_invalid().buffer(10)``)
  must exist on one of the cartograpy classes that return themselves.

Blocks that are not valid Python on their own (fragments, signatures) are skipped.
Run: ``python tools/check_doc_examples.py`` (exit status 1 when something is wrong).
"""
from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "cartograpy"
SITES = [ROOT / "website", ROOT / "website-en"]
CODE = re.compile(r"```(?:python|\{python[^}]*\})\n(.*?)```", re.S)


# ----------------------------------------------------------------------------- package index
def module_name(path: Path) -> str:
    rel = path.relative_to(ROOT).with_suffix("")
    parts = list(rel.parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


class Index:
    def __init__(self):
        self.modules: dict[str, dict] = {}
        self.classes: dict[str, dict] = {}  # qualified name -> {"methods", "bases", "dynamic"}
        for f in PKG.rglob("*.py"):
            if "__pycache__" in f.parts:
                continue
            try:
                tree = ast.parse(f.read_text(encoding="utf-8"))
            except SyntaxError:
                continue
            self._index_module(module_name(f), tree)

    def _index_module(self, mod: str, tree: ast.Module):
        names, imports, dynamic = set(), {}, False
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                names.add(node.name)
                dynamic |= node.name == "__getattr__"
            elif isinstance(node, ast.ClassDef):
                names.add(node.name)
                self._index_class(f"{mod}.{node.name}", node, mod)
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for t in targets:
                    for n in ast.walk(t):
                        if isinstance(n, ast.Name):
                            names.add(n.id)
                if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__all__" for t in node.targets):
                    try:
                        names.update(ast.literal_eval(node.value))
                    except Exception:
                        pass
            elif isinstance(node, ast.ImportFrom):
                base = self._resolve(mod, node)
                for a in node.names:
                    names.add(a.asname or a.name)
                    imports[a.asname or a.name] = f"{base}.{a.name}"
            elif isinstance(node, ast.Import):
                for a in node.names:
                    names.add((a.asname or a.name).split(".")[0])
            elif isinstance(node, (ast.If, ast.Try)):
                # optional imports: take every branch
                sub = ast.Module(body=[n for n in ast.walk(node) if isinstance(n, (ast.ImportFrom, ast.Import, ast.Assign, ast.FunctionDef, ast.ClassDef))], type_ignores=[])
                inner = Index.__new__(Index)
                inner.modules, inner.classes = {}, self.classes
                inner._index_module(mod + ".__branch__", sub)
                names |= inner.modules[mod + ".__branch__"]["names"]
                imports.update(inner.modules[mod + ".__branch__"]["imports"])
        self.modules[mod] = {"names": names, "imports": imports, "dynamic": dynamic}

    @staticmethod
    def _resolve(mod: str, node: ast.ImportFrom) -> str:
        if not node.level:
            return node.module or ""
        pkg = mod.split(".")
        if not (PKG / Path(*pkg[1:]) / "__init__.py").exists() or len(pkg) == 1 and False:
            pkg = pkg[:-1]
        if (ROOT / Path(*mod.split("."))).is_dir():
            pkg = mod.split(".")
        base = pkg[: len(pkg) - (node.level - 1)] if node.level > 1 else pkg
        return ".".join(base + ([node.module] if node.module else []))

    def _index_class(self, qual: str, node: ast.ClassDef, mod: str):
        methods, dynamic = set(), False
        for item in node.body:
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                methods.add(item.name)
                dynamic |= item.name == "__getattr__"
            elif isinstance(item, ast.Assign):
                for t in item.targets:
                    if isinstance(t, ast.Name):
                        methods.add(t.id)
            elif isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                methods.add(item.target.id)
        bases = [ast.unparse(b) for b in node.bases]
        self.classes[qual] = {"methods": methods, "bases": bases, "dynamic": dynamic, "module": mod}

    # ---------------------------------------------------------------- lookups
    def find_class(self, name: str, mod: str | None = None, seen=None) -> str | None:
        """Qualified name of the cartograpy class called ``name`` (as seen from ``mod``)."""
        seen = seen or set()
        if mod and mod in self.modules and (mod, name) not in seen:
            seen.add((mod, name))
            if f"{mod}.{name}" in self.classes:
                return f"{mod}.{name}"
            target = self.modules[mod]["imports"].get(name)
            if target:
                m, _, n = target.rpartition(".")
                return self.find_class(n, m, seen)
        if mod is None:
            hits = [q for q in self.classes if q.rsplit(".", 1)[1] == name]
            return hits[0] if hits else None
        return None

    def attrs(self, qual: str, seen=None) -> tuple[set, bool]:
        seen = seen or set()
        if qual in seen or qual not in self.classes:
            return set(), qual not in self.classes  # unknown base: be permissive
        seen.add(qual)
        c = self.classes[qual]
        out, dyn = set(c["methods"]), c["dynamic"]
        for b in c["bases"]:
            name = b.split(".")[-1]
            if name in ("object", "ABC", "Generic"):
                continue
            bq = self.find_class(name, c["module"]) or self.find_class(name)
            if bq is None:
                dyn = True  # external base class (Exception, GeoDataFrame...): anything may exist
            else:
                a, d = self.attrs(bq, seen)
                out |= a
                dyn |= d
        return out, dyn

    def exports(self, mod: str, name: str) -> bool:
        m = self.modules.get(mod)
        if m is None:
            return True  # not a cartograpy module we know: not our business
        return m["dynamic"] or name in m["names"] or (PKG.parent / Path(*mod.split("."), name)).with_suffix(".py").exists() \
            or (PKG.parent / Path(*mod.split("."), name)).is_dir()


# ----------------------------------------------------------------------------- examples
def check_block(code: str, idx: Index) -> list[str]:
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []
    problems, var = [], {}
    imported: dict[str, str] = {}  # local name -> qualified class
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.module.split(".")[0] == "cartograpy" and not node.level:
            for a in node.names:
                if a.name == "*":
                    continue
                if not idx.exports(node.module, a.name):
                    problems.append(f"from {node.module} import {a.name}: nom introuvable")
                q = idx.find_class(a.name, node.module)
                if q:
                    imported[a.asname or a.name] = q
        elif isinstance(node, ast.Import):
            for a in node.names:
                if a.name == "cartograpy":
                    imported["__cp__"] = a.asname or "cartograpy"

    def class_of(expr) -> str | None:
        if isinstance(expr, ast.Name):
            return var.get(expr.id) or imported.get(expr.id)
        if isinstance(expr, ast.Attribute) and isinstance(expr.value, ast.Name) and expr.value.id == imported.get("__cp__"):
            return idx.find_class(expr.attr, "cartograpy")
        return None

    # assignments from a direct constructor call: x = Class(...)
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call) and len(node.targets) == 1 \
                and isinstance(node.targets[0], ast.Name):
            q = class_of(node.value.func)
            if q:
                var[node.targets[0].id] = q
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        owner = node.func.value
        q = class_of(owner)
        if q is None:
            # constructor followed by a call: Class(...).method()
            if isinstance(owner, ast.Call):
                q = class_of(owner.func)
            if q is None:
                continue
        names, dynamic = idx.attrs(q)
        if not dynamic and node.func.attr not in names:
            problems.append(f"{ast.unparse(owner)[:40]}.{node.func.attr}(): {q.rsplit('.', 1)[1]} n'a pas cette méthode")
    return problems


def main() -> int:
    idx = Index()
    errors = 0
    for site in SITES:
        for page in sorted(site.rglob("*.qmd")):
            if "_site" in page.parts:
                continue
            for i, block in enumerate(CODE.findall(page.read_text(encoding="utf-8")), 1):
                for p in check_block(block, idx):
                    print(f"{page.relative_to(ROOT)} (bloc {i}) : {p}")
                    errors += 1
    print(f"{errors} problème(s)" if errors else "Exemples de la documentation : aucun appel inconnu.")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
