"""Charts of land cover statistics, drawn with plutovizu (extra 'charts')."""

from __future__ import annotations

import sys
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any, Dict, Iterator, List, Optional, Sequence, Tuple

import matplotlib as mpl
import pandas as pd
from matplotlib.text import Text

from ._optional import _import_optional_dependency

if TYPE_CHECKING:
    from .landcover import LandCover

TEXT = {
    "en": dict(title="Land cover", area="Area", other="Other classes", change="Land cover change", loss="Losses",
               gain="Gains", net="Net change", rate="Annual rate of change (% per year)", year="Year",
               transitions="Land cover transitions"),
    "fr": dict(title="Occupation du sol", area="Surface", other="Autres classes",
               change="Évolution de l'occupation du sol", loss="Pertes", gain="Gains", net="Changement net",
               rate="Taux annuel de changement (% par an)", year="Année",
               transitions="Transitions d'occupation du sol"),
}
UNIT = {"m2": "m²", "ha": "ha", "km2": "km²"}


_state = {"theme": False}  # True: plutovizu was first imported here, its theme is applied chart by chart


def require_plutovizu() -> Any:
    """Imports plutovizu without letting it change the Matplotlib style of the user's maps."""
    if sys.modules.get("plutovizu") is not None:
        return sys.modules["plutovizu"]
    with mpl.rc_context():  # plutovizu applies its theme globally when imported
        module = _import_optional_dependency("plutovizu", "charts")
    _state["theme"] = True
    return module


@contextmanager
def _style() -> Iterator[Any]:
    """plutovizu theme for the chart being drawn only."""
    pz = require_plutovizu()
    with mpl.rc_context():
        if _state["theme"]:  # otherwise the user chose a theme: keep it
            pz.set_theme(pz.DEFAULT_THEME)
        mpl.rcParams["axes.grid"] = False
        yield pz


def _pin_fonts(chart: Any) -> Any:
    """Generic families are resolved when drawing, i.e. outside of ``_style``: name the font now."""
    family = mpl.rcParams["font.family"]
    name = mpl.rcParams["font.sans-serif"][0] if family in (["sans-serif"], "sans-serif") else family
    for text in chart.fig.findobj(Text):
        text.set_fontfamily(name)
    return chart


def number(value: float, lang: str) -> str:
    digits = 0 if abs(value) >= 100 else 1 if abs(value) >= 1 else 2
    text = "<0.01" if 0 < value < 0.005 else f"{value:,.{digits}f}"
    return text.replace(",", "\u00a0").replace(".", ",") if lang == "fr" else text


def composition(lc: "LandCover", table: pd.DataFrame, kind: str, year: int, unit: str,
                title: Optional[str] = None, figsize: Optional[Tuple[float, float]] = None,
                min_percent: float = 2.0) -> Any:
    """Pie or bar chart of the classes of one year."""
    words = TEXT[lc.lang]
    colors = {c.name: c.color for c in lc._classes}
    title = f"{words['title']} {year}" if title is None else title
    data = table
    if kind == "pie":
        small = table["percent"] < min_percent
        if small.sum() > 1:
            rest = table[small][["area", "percent"]].sum()
            data = pd.concat([table[~small], pd.DataFrame([{"class": words["other"], **rest}])], ignore_index=True)
            colors[words["other"]] = "#bdbdbd"
    with _style() as pz:
        if kind == "pie":
            chart = pz.Chart(data, figsize=figsize or (7, 4.6))
            chart.set_colors([colors[c] for c in data["class"]])
            chart.pie("area", labels="class", autopct="")
            wedges = [p for p in chart.ax.patches]
            for wedge, color in zip(wedges, [colors[c] for c in data["class"]]):
                wedge.set(facecolor=color, edgecolor="white", linewidth=0.8)
            for text in list(chart.ax.texts):  # names go to the legend: small slices would overlap
                text.remove()
            labels = [f"{c}  {number(p, lc.lang)} %" for c, p in zip(data["class"], data["percent"])]
            chart.ax.legend(wedges, labels, loc="center left", bbox_to_anchor=(1.0, 0.5), frameon=False)
        else:
            chart = pz.Chart(data[::-1].reset_index(drop=True), figsize=figsize or (7, 1.2 + 0.32 * len(data)))
            chart.bar("class", "area", horizontal=True, color=[colors[c] for c in chart.data["class"]], alpha=1)
            chart.ax.bar_label(
                chart.ax.containers[0], padding=4, fontsize=8,
                labels=[f"{number(a, lc.lang)}  ({number(p, lc.lang)} %)"
                        for a, p in zip(chart.data["area"], chart.data["percent"])],
            )
            chart.ax.margins(x=0.25)
            chart.ax.set_xlabel(f"{words['area']} ({UNIT[unit]})")
        chart.ax.set_title(title, loc="left", fontweight="bold")
        chart.data = table
        return _pin_fonts(chart)


def evolution(lc: "LandCover", kind: str, unit: str, years: Sequence[int], areas: pd.DataFrame,
              flows: pd.DataFrame, indicators: pd.DataFrame, title: Optional[str],
              figsize: Optional[Tuple[float, float]], min_share: float) -> Any:
    """Charts of ``LandCoverChange``."""
    words = TEXT[lc.lang]
    colors = {c.name: c.color for c in lc._classes}
    area_label = f"{words['area']} ({UNIT[unit]})"
    with _style() as pz:
        if kind == "sankey":
            chart = _sankey(pz, lc, years, flows, colors, figsize, min_share)
            default = f"{words['transitions']} {years[0]}–{years[-1]} ({UNIT[unit]})"
        elif kind == "bar":
            wide = areas.rename(columns=str).reset_index()
            chart = pz.Chart(wide, figsize=figsize or (max(6.0, 1.1 * len(wide)), 4.2))
            chart.set_colors(["#b8c4d0", "#6f8aa5", "#23405c"][-len(years):])
            chart.bar("class", [str(y) for y in years], alpha=1)
            chart.ax.set_ylabel(area_label)
            default = words["change"]
        elif kind == "line":
            wide = areas.T.reset_index(names="year")
            chart = pz.Chart(wide, figsize=figsize or (7, 4.2))
            names = [c for c in wide.columns if c != "year"]
            chart.set_colors([colors[c] for c in names])
            chart.line("year", names)
            for line, name in zip(chart.ax.lines, names):
                line.set_color(colors[name])
            chart.ax.legend(chart.ax.lines, names, loc="center left", bbox_to_anchor=(1.01, 0.5), frameon=False)
            chart.ax.set_xticks(list(years))
            chart.ax.set(xlabel=words["year"], ylabel=area_label)
            default = words["change"]
        else:
            last = indicators[(indicators["start"] == years[0]) & (indicators["end"] == years[-1])].copy()
            last = last.iloc[::-1].reset_index(drop=True)
            size = figsize or (7.5, 1.4 + 0.36 * len(last))
            if kind == "gain_loss":
                last["loss"] = -last["loss"]
                chart = pz.Chart(last, figsize=size)
                chart.bar("class", "gain", horizontal=True, color="#2166ac", alpha=1)
                chart.bar("class", "loss", horizontal=True, color="#b2182b", alpha=1)
                net = chart.ax.scatter(last["net_change"], last["class"], marker="D", s=22, color="white",
                                       edgecolor="#222222", zorder=5)
                handles = [chart.ax.containers[0], chart.ax.containers[1], net]
                chart.ax.legend(handles, [words["gain"], words["loss"], words["net"]], loc="upper center",
                                bbox_to_anchor=(0.5, -0.5 / size[1] - 0.06), ncol=3, frameon=False)
                chart.ax.set_xlabel(area_label)
                default = f"{words['gain']} / {words['loss'].lower()} {years[0]}–{years[-1]}"
            else:  # rate
                last = last.dropna(subset=["annual_rate"]).reset_index(drop=True)
                chart = pz.Chart(last, figsize=size)
                chart.bar("class", "annual_rate", horizontal=True, alpha=1,
                          color=["#2166ac" if v >= 0 else "#b2182b" for v in last["annual_rate"]])
                chart.ax.bar_label(chart.ax.containers[0], padding=4, fontsize=8,
                                   labels=[f"{number(v, lc.lang)} %" for v in last["annual_rate"]])
                chart.ax.margins(x=0.15)
                chart.ax.set_xlabel(words["rate"])
                default = f"{words['change']} {years[0]}–{years[-1]}"
            chart.ax.axvline(0, color="#444444", linewidth=0.8)
        chart.ax.set_title(default if title is None else title, loc="left", fontweight="bold",
                           pad=22 if kind == "sankey" else 8)
        if kind == "bar":
            chart.ax.tick_params(axis="x", labelrotation=30)
            for label in chart.ax.get_xticklabels():
                label.set_ha("right")
        return _pin_fonts(chart)


def _sankey(pz: Any, lc: "LandCover", years: Sequence[int], flows: pd.DataFrame, colors: Dict[str, str],
            figsize: Optional[Tuple[float, float]], min_share: float) -> Any:
    flows = flows[flows["area"] > 0]
    kept = flows[flows["area"] >= flows["area"].sum() * min_share / 100]
    if kept.empty:
        raise ValueError("Aucun changement à représenter entre ces dates.")
    # One node per class and per year: trailing spaces keep the names distinct.
    order: List[str] = []
    label: Dict[Tuple[str, int], str] = {}
    totals: Dict[Tuple[str, int], float] = {}
    for step, year in enumerate(years):
        out = kept[kept["start"] == year].groupby("from")["area"].sum()
        into = kept[kept["end"] == year].groupby("to")["area"].sum()
        for c in lc._classes:
            total = max(out.get(c.name, 0.0), into.get(c.name, 0.0))
            if total > 0:
                totals[c.name, year] = total
                label[c.name, year] = c.name + " " * step
                order.append(label[c.name, year])
    links = pd.DataFrame({
        "from": [label[f, y] for f, y in zip(kept["from"], kept["start"])],
        "to": [label[t, y] for t, y in zip(kept["to"], kept["end"])],
        "area": kept["area"].to_numpy(),
    })
    node_color = {name: colors[c] for (c, _), name in label.items()}
    most = max(sum(1 for _, y in label if y == year) for year in years)
    height = max(3.4, 0.36 * most)
    gap = min(0.05, 0.55 / max(most - 1, 1))
    chart = pz.Chart(links, figsize=figsize or (4.6 + 1.9 * (len(years) - 2), height))
    chart.sankey("from", "to", "area", order=order, colors=node_color, node_width=0.02, gap=gap, alpha=0.5,
                 show_values=False)
    by_name = {name: (c, y) for (c, y), name in label.items()}
    for text in list(chart.ax.texts):
        name, year = by_name[text.get_text()]
        value = number(totals[name, year], lc.lang)
        if year == years[0]:
            text.set(x=-0.02, ha="right", text=f"{name}  {value}")
        elif year == years[-1]:
            text.set(x=1.015, ha="left", text=f"{value}  {name}")
        else:
            text.set(text=f"{value}", ha="left")
        text.set_fontsize(8)
        text.set_clip_on(False)
    for step, year in enumerate(years):
        chart.ax.text(step / (len(years) - 1), 1.02, str(year), ha="center", va="bottom", fontweight="bold",
                      transform=chart.ax.transAxes)
    return chart


def matrix(lc: "LandCover", table: pd.DataFrame, years: Tuple[int, int], unit: str, title: Optional[str],
           figsize: Optional[Tuple[float, float]]) -> Any:
    """Heatmap of a transition matrix (stable areas on the diagonal are not colored)."""
    import numpy as np

    n_rows, n_cols = table.shape
    with _style() as pz:
        chart = pz.Chart(table, figsize=figsize or (2.6 + 0.75 * n_cols, 1.8 + 0.42 * n_rows))
        ax = chart.ax
        values = table.to_numpy(dtype=float)
        moved = values.copy()
        for i, a in enumerate(table.index):
            for j, b in enumerate(table.columns):
                if a == b:
                    moved[i, j] = np.nan
        peak = np.nanmax(moved) if np.isfinite(moved).any() else 0.0
        cmap = mpl.colormaps["YlOrRd"].copy()
        cmap.set_bad("#eeeeee")
        ax.imshow(np.ma.masked_invalid(np.sqrt(moved)), cmap=cmap, vmin=0, vmax=max(peak, 1e-9) ** 0.5, aspect="auto")
        for i in range(n_rows):
            for j in range(n_cols):
                if values[i, j] > 0:
                    dark = np.isfinite(moved[i, j]) and (moved[i, j] / peak) ** 0.5 > 0.65
                    ax.text(j, i, number(values[i, j], lc.lang), ha="center", va="center", fontsize=7,
                            color="white" if dark else "#222222")
        ax.set_xticks(range(n_cols), table.columns, rotation=30, ha="right")
        ax.set_yticks(range(n_rows), table.index)
        ax.tick_params(length=0)
        ax.set(xlabel=str(years[1]), ylabel=str(years[0]))
        for spine in ax.spines.values():
            spine.set_visible(False)
        words = TEXT[lc.lang]
        ax.set_title(title or f"{words['transitions']} ({UNIT[unit]})", loc="left", fontweight="bold")
        return _pin_fonts(chart)
