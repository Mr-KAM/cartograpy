"""Classes, colours and number formats shared by WebMap and WebApp.

No dependency beyond numpy and matplotlib: quantiles, equal intervals and Jenks natural
breaks are computed here, so ``mapclassify`` is not required.
"""
from __future__ import annotations

import math
from typing import List, Optional, Sequence, Union

import numpy as np

SCHEMES = ("quantiles", "equal", "jenks")
_ALIASES = {"quantile": "quantiles", "equal_interval": "equal", "equalinterval": "equal",
            "natural_breaks": "jenks", "naturalbreaks": "jenks", "fisher_jenks": "jenks"}
NO_DATA = "#cfd4dc"


def _jenks(values: np.ndarray, k: int) -> List[float]:
    """Jenks natural breaks (Fisher's exact method, dynamic programming)."""
    x = np.sort(values)
    n = len(x)
    if n > 3000:  # the exact method is O(k n^2): work on evenly spaced order statistics
        x = x[np.linspace(0, n - 1, 3000).round().astype(int)]
        n = len(x)
    cum = np.concatenate([[0.0], np.cumsum(x)])
    cum2 = np.concatenate([[0.0], np.cumsum(x * x)])

    def ssd(i, j):  # sum of squared deviations of x[i:j]
        s, s2, m = cum[j] - cum[i], cum2[j] - cum2[i], j - i
        return s2 - s * s / m

    cost = np.full((k + 1, n + 1), np.inf)
    back = np.zeros((k + 1, n + 1), dtype=int)
    cost[0, 0] = 0.0
    for c in range(1, k + 1):
        for j in range(c, n + 1):
            best, arg = np.inf, c - 1
            for i in range(c - 1, j):
                v = cost[c - 1, i] + ssd(i, j)
                if v < best:
                    best, arg = v, i
            cost[c, j], back[c, j] = best, arg
    cuts, j = [], n
    for c in range(k, 0, -1):
        i = back[c, j]
        cuts.append(i)
        j = i
    cuts = sorted(cuts)[1:]
    return [float(x[0])] + [float(x[i - 1]) for i in cuts] + [float(x[-1])]


def class_breaks(values, scheme: Union[str, Sequence[float]] = "quantiles", k: int = 5) -> List[float]:
    """Edges of ``k`` classes (``k + 1`` numbers, from the minimum to the maximum).

    ``scheme`` is ``"quantiles"``, ``"equal"`` or ``"jenks"`` (aliases: ``equal_interval``,
    ``natural_breaks``...), or a list of inner thresholds, such as ``[10, 50, 100]``.
    Missing values are ignored; repeated edges (few distinct values) are merged.
    """
    v = np.asarray(values, dtype=float)
    v = v[np.isfinite(v)]
    if v.size == 0:
        raise ValueError("aucune valeur numérique à classer")
    lo, hi = float(v.min()), float(v.max())
    if not isinstance(scheme, str):
        inner = sorted(float(t) for t in scheme if lo < float(t) < hi)
        return [lo] + inner + [hi]
    name = _ALIASES.get(scheme.lower().replace("-", "_"), scheme.lower())
    if name not in SCHEMES:
        raise ValueError(f"scheme doit être parmi {SCHEMES} ou une liste de seuils, reçu : {scheme!r}")
    k = max(1, min(int(k), len(np.unique(v))))
    if name == "quantiles":
        edges = list(np.quantile(v, np.linspace(0, 1, k + 1)))
    elif name == "equal":
        edges = list(np.linspace(lo, hi, k + 1))
    else:
        edges = _jenks(v, k) if k > 1 else [lo, hi]
    out = [float(edges[0])]
    for e in edges[1:]:
        if e > out[-1]:
            out.append(float(e))
    if len(out) == 1:
        out.append(out[0])
    return out


def class_index(value, edges: Sequence[float]) -> Optional[int]:
    """Class of a value (0 to len(edges) - 2); ``None`` for a missing value."""
    try:
        x = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(x):
        return None
    i = int(np.searchsorted(edges[1:-1], x, side="right"))
    return min(i, len(edges) - 2)


def colors(cmap: Union[str, Sequence[str]] = "YlOrRd", n: int = 5) -> List[str]:
    """``n`` hex colours from a matplotlib or ColorBrewer colormap name, or a list of colours."""
    import matplotlib
    from matplotlib.colors import to_hex

    if not isinstance(cmap, str):
        base = [to_hex(c) for c in cmap]
        if len(base) >= n:
            return base[:n]
        lin = matplotlib.colors.LinearSegmentedColormap.from_list("custom", base)
        return [to_hex(lin(i / max(1, n - 1))) for i in range(n)]
    name = cmap[:-3] if cmap[-3:-2] == "_" and cmap[-2:].isdigit() else cmap  # branca style "YlOrRd_09"
    try:
        cm = matplotlib.colormaps[name]
    except KeyError as e:
        raise ValueError(f"cmap {cmap!r} inconnue (noms matplotlib ou ColorBrewer : YlOrRd, viridis, Blues...)") from e
    if getattr(cm, "N", 256) < 30:  # qualitative map: take its colours in order
        return [to_hex(cm(i % cm.N)) for i in range(n)]
    if n == 1:
        return [to_hex(cm(0.65))]
    return [to_hex(cm(0.12 + 0.83 * i / (n - 1))) for i in range(n)]


def category_colors(categories: Sequence, cmap: Union[str, Sequence[str], dict, None] = None) -> dict:
    """Colour of each category, in order of first appearance."""
    cats = list(dict.fromkeys(c for c in categories if c is not None and not (isinstance(c, float) and math.isnan(c))))
    if isinstance(cmap, dict):
        missing = [c for c in cats if c not in cmap]
        extra = dict(zip(missing, colors("tab10", len(missing)))) if missing else {}
        return {**{c: cmap[c] for c in cats if c in cmap}, **extra}
    pal = colors(cmap or ("tab10" if len(cats) <= 10 else "tab20"), max(1, len(cats)))
    return dict(zip(cats, pal))


def fmt(value, lang: str = "fr", digits: int = 2) -> str:
    """Number written the way the language does (1 234,5 in French, 1,234.5 in English)."""
    try:
        x = float(value)
    except (TypeError, ValueError):
        return str(value)
    if not math.isfinite(x):
        return "–"
    d = 0 if abs(x) >= 100 or x == int(x) else digits
    s = f"{x:,.{d}f}"
    if d:
        s = s.rstrip("0").rstrip(".")
    if lang in ("fr", "es", "pt"):
        s = s.replace(",", "\u202f").replace(".", ",")
    elif lang == "ar":
        s = s.replace(",", "")
    return s


def class_labels(edges: Sequence[float], lang: str = "fr") -> List[str]:
    return [f"{fmt(a, lang)} – {fmt(b, lang)}" for a, b in zip(edges[:-1], edges[1:])]
