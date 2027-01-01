"""Tests of ChainSituationMap (chained location map) and of the related
SituationMap and Bound changes. Offline: synthetic geometries only."""

import matplotlib

matplotlib.use("Agg")

import geopandas as gpd
import matplotlib.pyplot as plt
import pytest
from matplotlib.patches import ConnectionPatch
from shapely.geometry import LineString, Point, box

from cartograpy import ChainSituationMap
from cartograpy.data import Bound
from cartograpy.mapper import SituationMap


def _gdf(geoms, **cols):
    return gpd.GeoDataFrame(cols, geometry=geoms, crs="EPSG:4326")


@pytest.fixture
def nested():
    """A continent, a country inside it, a region inside the country and
    two districts of that region (degrees, around Côte d'Ivoire)."""
    continent = _gdf([box(-20, -35, 50, 37), box(-30, -35, -20, 37)], name=["A", "B"])
    country = _gdf([box(-8, 4, -3, 10)], name=["Pays"])
    region = _gdf([box(-6, 6, -4.5, 7.5)], name=["Région"])
    districts = _gdf([box(-6, 6, -5.25, 7.5), box(-5.25, 6, -4.5, 7.5)],
                     name=["Ouest", "Est"])
    return continent, country, region, districts


def _build(nested, n, **kw):
    continent, country, region, districts = nested
    levels = [(continent, continent.iloc[[0]]), (continent.iloc[[0]], country),
              (country, region), (region, districts.iloc[[1]])][:n]
    csm = ChainSituationMap(**{"figsize": (8, 5), "dpi": 60, **kw})
    for i, (gdf, hl) in enumerate(levels):
        csm.add_context(gdf, highlight=hl, title=f"Niveau {i + 1}")
    csm.add_main_layer(districts, label_column="name", label="Districts")
    return csm


@pytest.mark.parametrize("n", [1, 2, 3, 4])
def test_one_arrow_per_box(nested, n):
    csm = _build(nested, n)
    fig = csm.render()
    assert len(csm.context_axes) == n
    assert len(csm.arrows) == n
    assert all(isinstance(a, ConnectionPatch) for a in csm.arrows)
    plt.close(fig)


def test_last_arrow_points_to_main_map(nested):
    csm = _build(nested, 3)
    csm.render()
    assert csm.arrow_targets[-1] is csm.ax
    assert csm.arrow_targets[0] is csm.context_axes[1]
    plt.close(csm.fig)


def test_arrow_starts_on_highlight(nested):
    _, country, _, _ = nested
    csm = _build(nested, 2, arrow_from="highlight")
    csm.render()
    x, y = csm.arrows[1].xy1
    assert country.geometry.iloc[0].contains(Point(x, y))
    plt.close(csm.fig)


def test_fifth_box_rejected(nested):
    csm = _build(nested, 4)
    with pytest.raises(ValueError, match="Au plus 4"):
        csm.add_context(nested[0])


def test_no_main_layer_rejected(nested):
    csm = ChainSituationMap()
    csm.add_context(nested[0])
    with pytest.raises(ValueError, match="add_main_layer"):
        csm.render()


@pytest.mark.parametrize("side", ["left", "right", "top", "bottom"])
def test_sides(nested, side, tmp_path):
    csm = _build(nested, 2)
    csm.side = side
    csm.add_north_arrow().add_scale_bar().add_legend().add_source("Source : test")
    out = tmp_path / f"chain_{side}.png"
    csm.save(out, dpi=60)
    assert out.stat().st_size > 0
    plt.close(csm.fig)


def test_invalid_options():
    with pytest.raises(ValueError):
        ChainSituationMap(side="middle")
    with pytest.raises(ValueError):
        ChainSituationMap(arrow_style="zigzag")
    with pytest.raises(ValueError):
        ChainSituationMap().add_scale_bar(units="mi")


def test_main_crs_auto_is_utm(nested):
    csm = _build(nested, 1)
    csm.render()
    # the main map is drawn in metres: x limits far outside degree range
    x0, x1 = csm.ax.get_xlim()
    assert abs(x1 - x0) > 1000
    plt.close(csm.fig)


def test_main_crs_none_keeps_degrees(nested):
    csm = _build(nested, 1)
    csm.main_crs = None
    csm.add_scale_bar()
    csm.render()
    x0, x1 = csm.ax.get_xlim()
    assert abs(x1 - x0) < 10
    plt.close(csm.fig)


def test_lines_points_and_legend(nested):
    _, _, region, districts = nested
    roads = _gdf([LineString([(-6, 6.2), (-4.6, 7.4)])], name=["Route"])
    sites = _gdf([Point(-5.5, 6.8), Point(-4.9, 7.1)], name=["S1", "S2"])
    csm = ChainSituationMap(dpi=60)
    csm.add_context(region, highlight=districts.iloc[[0]])
    csm.add_main_layer(districts, label="Districts")
    csm.add_main_layer(roads, edgecolor="red", label="Routes")
    csm.add_main_layer(sites, facecolor="black", label="Sites", label_column="name")
    csm.add_legend()
    csm.render()
    labels = [t.get_text() for t in csm.ax.get_legend().get_texts()]
    assert labels == ["Entité localisée", "Districts", "Routes", "Sites"]
    plt.close(csm.fig)


@pytest.mark.parametrize("name, expected", [("Département d'Oumé", "Département d'Oumé"), (None, None)])
def test_legend_highlight_label(nested, name, expected):
    _, _, region, districts = nested
    csm = ChainSituationMap(dpi=60)
    csm.add_context(region, highlight=districts.iloc[[0]])
    csm.add_main_layer(districts, label="Districts")
    csm.add_legend(highlight_label=name)
    csm.render()
    labels = [t.get_text() for t in csm.ax.get_legend().get_texts()]
    assert labels == ([expected] if expected else []) + ["Districts"]
    plt.close(csm.fig)


def test_adding_after_render_rebuilds(nested):
    csm = _build(nested, 1)
    first = csm.render()
    csm.add_context(nested[2])
    second = csm.render()
    assert second is not first
    assert len(csm.arrows) == 2
    plt.close(second)


def test_situationmap_layout_chain_returns_chain():
    csm = SituationMap(layout="chain", title="T")
    assert isinstance(csm, ChainSituationMap)
    assert csm.title == "T"


def test_situationmap_invalid_layout():
    with pytest.raises(ValueError, match="layout"):
        SituationMap(layout="grid")


def test_situationmap_inset_extent():
    sm = SituationMap(style="classic", inset_extent=(-20, 55, -36, 38), figsize=(6, 4), dpi=60)
    x0, x1, y0, y1 = sm.inset_ax.get_extent()
    assert x0 == pytest.approx(-20, abs=1) and x1 == pytest.approx(55, abs=1)
    plt.close(sm.fig)


@pytest.mark.parametrize("code, expected", [
    ("ESH", None),      # was resolved to BGD (substring of "Bangladesh")
    ("SN", "SEN"),      # ISO2 used to return the first substring match (BIH)
    ("CI", "CIV"),
    ("FR", "FRA"),
    ("CIV", "CIV"),
])
def test_short_codes_not_matched_inside_names(code, expected):
    assert Bound().get_iso3(code) == expected


def test_auto_highlight_is_next_context(nested):
    continent, country, region, districts = nested
    csm = ChainSituationMap(dpi=60, arrow_from="highlight")
    csm.add_context(continent)          # highlights the country (next box)
    csm.add_context(country)            # highlights the region (next box)
    csm.add_context(region)             # highlights the main map's area
    csm.add_main_layer(districts.iloc[[1]])
    csm.render()
    starts = [Point(a.xy1) for a in csm.arrows]
    assert country.geometry.iloc[0].contains(starts[0])
    assert region.geometry.iloc[0].contains(starts[1])
    assert districts.geometry.iloc[1].contains(starts[2])
    plt.close(csm.fig)


def test_highlight_false_and_auto_off(nested):
    continent, country, _, districts = nested
    csm = ChainSituationMap(dpi=60, arrow_from="highlight")
    csm.add_context(continent, highlight=False)
    csm.add_main_layer(districts)
    csm.render()
    assert csm.arrows[0].coords1 == "axes fraction"
    plt.close(csm.fig)
    csm = ChainSituationMap(dpi=60, auto_highlight=False, arrow_from="highlight")
    csm.add_context(continent)
    csm.add_main_layer(districts)
    csm.add_legend()
    csm.render()
    assert csm.arrows[0].coords1 == "axes fraction"
    assert csm.ax.get_legend() is None  # nothing to show without highlight or label
    plt.close(csm.fig)


@pytest.mark.parametrize("side", ["left", "right", "top", "bottom"])
@pytest.mark.parametrize("orientation", ["auto", "horizontal", "vertical"])
def test_box_arrows_are_straight_and_centered(nested, side, orientation):
    csm = _build(nested, 3, side=side, context_orientation=orientation)
    csm.render()
    for a, src, tgt in zip(csm.arrows, csm.context_axes, csm.context_axes[1:] + [csm.ax]):
        (xa, ya), (xb, yb) = a.xy1, a.xy2
        assert a.coords1 == a.coords2 == "figure fraction"
        assert xa == pytest.approx(xb) or ya == pytest.approx(yb)  # straight
        sb, tb = src.get_position(), tgt.get_position()
        if xa == pytest.approx(xb):  # vertical: centered on the shared x span
            assert yb <= tb.y1 + 0.2  # ends on the target's edge or just above its title
            lo, hi = max(sb.x0, tb.x0), min(sb.x1, tb.x1)
            assert xa == pytest.approx((lo + hi) / 2)
        else:
            lo, hi = max(sb.y0, tb.y0), min(sb.y1, tb.y1)
            if lo < hi:
                assert ya == pytest.approx((lo + hi) / 2)
    plt.close(csm.fig)


def test_gridlines_labels(nested):
    csm = _build(nested, 1)
    csm.add_gridlines(step=0.5, label_sides="auto")
    csm.render()
    texts = [t.get_text() for t in csm.ax.texts]
    assert "5°30'O" in texts and "7°00'N" in texts
    # auto: no labels on the left edge (facing the boxes), labels on the right
    rot90 = [t for t in csm.ax.texts if t.get_rotation() == 90]
    x0, x1 = csm.ax.get_xlim()
    assert rot90 and all(t.get_position()[0] > x1 for t in rot90)
    assert sum(1 for line in csm.ax.lines if line.get_linestyle() == "--") >= 4
    plt.close(csm.fig)


def test_dms_format():
    assert ChainSituationMap._dms(-4.1, "lon", "fr") == "4°06'O"
    assert ChainSituationMap._dms(-4.1, "lon", "en") == "4°06'W"
    assert ChainSituationMap._dms(5.5, "lat", "fr") == "5°30'N"
    assert ChainSituationMap._dms(-0.999999, "lat", "fr") == "1°00'S"


def test_invalid_arrow_from_and_lang():
    with pytest.raises(ValueError):
        ChainSituationMap(arrow_from="corner")
    with pytest.raises(ValueError):
        ChainSituationMap().add_gridlines(lang="de")


@pytest.mark.parametrize("side, orientation, expect", [
    ("left", "auto", "vertical"), ("top", "auto", "horizontal"),
    ("left", "horizontal", "horizontal"), ("top", "vertical", "vertical"),
])
def test_context_orientation(nested, side, orientation, expect):
    csm = _build(nested, 3, side=side, context_orientation=orientation)
    csm.render()
    pos = [a.get_position() for a in csm.context_axes]
    xs = [p.x0 for p in pos]
    ys = [p.y0 for p in pos]
    if expect == "vertical":
        assert ys == sorted(ys, reverse=True) and len(set(round(y, 3) for y in ys)) == 3
    else:
        assert xs == sorted(xs) and len(set(round(x, 3) for x in xs)) == 3
    plt.close(csm.fig)


def test_invalid_orientation():
    with pytest.raises(ValueError, match="context_orientation"):
        ChainSituationMap(context_orientation="diagonal")


def test_gridlines_label_sides_and_legend_kwargs(nested):
    csm = _build(nested, 1)
    csm.add_gridlines(step=0.5, label_sides=("bottom",))
    csm.add_legend(loc="upper center", bbox_to_anchor=(0.5, -0.05), ncol=2)
    csm.render()
    assert not [t for t in csm.ax.texts if t.get_rotation() == 90]
    assert csm.ax.get_legend()._ncols == 2
    plt.close(csm.fig)
    with pytest.raises(ValueError):
        ChainSituationMap().add_gridlines(label_sides=("middle",))


@pytest.mark.parametrize("figsize, expected", [
    ((10, 6), (10.0, 6.0)),
    ("A4", (297 / 25.4, 210 / 25.4)),
    ("a3", (420 / 25.4, 297 / 25.4)),
    ({"paper": "A4", "orientation": "portrait"}, (210 / 25.4, 297 / 25.4)),
])
def test_paper_figsize(nested, figsize, expected):
    csm = _build(nested, 1)
    csm.figsize = ChainSituationMap(figsize=figsize).figsize
    fig = csm.render()
    assert fig.get_size_inches() == pytest.approx(expected)
    plt.close(fig)


def test_paper_figsize_situationmap_and_errors():
    sm = SituationMap(figsize={"paper": "A4", "orientation": "portrait"}, dpi=50)
    assert sm.fig.get_size_inches() == pytest.approx((210 / 25.4, 297 / 25.4))
    plt.close(sm.fig)
    with pytest.raises(ValueError, match="non supporté"):
        ChainSituationMap(figsize="Z9")
    with pytest.raises(ValueError, match="orientation"):
        ChainSituationMap(figsize={"paper": "A4", "orientation": "diagonal"})


@pytest.mark.parametrize("side, orientation", [
    ("left", "vertical"), ("right", "vertical"), ("top", "horizontal"), ("bottom", "horizontal"),
])
def test_fit_layout_main_matches_strip(nested, side, orientation):
    csm = _build(nested, 3, side=side, context_orientation=orientation)
    csm.render()
    m = csm.ax.get_position()
    boxes = [a.get_position() for a in csm.context_axes]
    if orientation == "vertical":
        assert m.y1 == pytest.approx(max(b.y1 for b in boxes), abs=1e-3)
        assert m.y0 == pytest.approx(min(b.y0 for b in boxes), abs=1e-3)
    else:
        assert m.x0 == pytest.approx(min(b.x0 for b in boxes), abs=1e-3)
        assert m.x1 == pytest.approx(max(b.x1 for b in boxes), abs=1e-3)
    # the data still fits inside the widened limits, aspect kept
    x0, x1 = csm.ax.get_xlim()
    y0, y1 = csm.ax.get_ylim()
    assert (x1 - x0) / (y1 - y0) == pytest.approx(m.width / m.height
                                                    * csm.fig.get_figwidth()
                                                    / csm.fig.get_figheight(), rel=1e-2)
    plt.close(csm.fig)


def test_fit_layout_off_keeps_data_extent(nested):
    csm = _build(nested, 1, fit_layout=False)
    csm.main_crs = None
    csm.render()
    x0, x1 = csm.ax.get_xlim()
    assert x1 - x0 < 2  # districts span 1.5 degrees, plus margins
    plt.close(csm.fig)


def _layout(csm):
    fig = csm.render()
    r = fig.canvas.get_renderer()
    axes = [tuple(round(v, 4) for v in a.get_position().bounds)
            for a in [csm.ax] + csm.context_axes]
    del r
    # anchor point of each text, in inches (glyph boxes are rounded to whole
    # pixels by the renderer, so they are not compared)
    texts = sorted((t.get_text(), *(v / fig.dpi for v in
                    t.get_transform().transform(t.get_position())))
                   for a in [csm.ax] + csm.context_axes for t in a.texts)
    arrows = [tuple(round(v, 4) for v in (*a.xy1, *a.xy2)) for a in csm.arrows]
    return axes, texts, arrows, [round(v, 4) for v in csm.ax.get_xlim()]


@pytest.mark.parametrize("figsize", [(10, 6), "A4", {"paper": "A4", "orientation": "portrait"}])
def test_layout_does_not_depend_on_dpi(nested, figsize):
    layouts = []
    for dpi in (50, 100, 300):
        csm = _build(nested, 3, side="left")
        csm.figsize = ChainSituationMap(figsize=figsize).figsize
        csm.dpi = dpi
        csm.add_gridlines(step=0.5).add_scale_bar().add_north_arrow().add_legend()
        csm.add_source("Source : test")
        layouts.append(_layout(csm))
        plt.close(csm.fig)
    # same layout at every dpi; small tolerance for the margin fitting, which
    # measures rendered text (rounded to whole pixels)
    ref = layouts[-1]
    for lay in layouts[:-1]:
        for a, b in zip(lay[0], ref[0]):          # axes positions (fraction)
            assert a == pytest.approx(b, abs=4e-3)
        assert [t[0] for t in lay[1]] == [t[0] for t in ref[1]]
        for a, b in zip(lay[1], ref[1]):          # text boxes (inches)
            assert a[1:] == pytest.approx(b[1:], abs=0.02)
        for a, b in zip(lay[2], ref[2]):          # arrows (fraction)
            assert a == pytest.approx(b, abs=4e-3)
        assert lay[3] == pytest.approx(ref[3], rel=5e-3)


def test_saved_image_scales_with_dpi(nested, tmp_path):
    from PIL import Image
    sizes = []
    for dpi in (100, 300):
        csm = _build(nested, 2, figsize="A5")
        out = tmp_path / f"m{dpi}.png"
        csm.save(out, dpi=dpi, bbox_inches=None)
        sizes.append(Image.open(out).size)
        plt.close(csm.fig)
    (w1, h1), (w3, h3) = sizes
    assert (w3, h3) == (pytest.approx(3 * w1, abs=2), pytest.approx(3 * h1, abs=2))
    assert w1 == pytest.approx(210 / 25.4 * 100, abs=1)  # A5 landscape: 210 x 148 mm


def test_fill_figure_uses_the_page(nested):
    csm = _build(nested, 3, figsize="A4")
    fig = csm.render()
    bb = fig.get_tightbbox(fig.canvas.get_renderer())
    W, H = fig.get_size_inches()
    gaps = [bb.x0, W - bb.x1, bb.y0, H - bb.y1]
    assert min(gaps) == pytest.approx(csm.figure_pad, abs=0.05)  # content fills one direction
    assert max(gaps) < 0.25 * min(W, H)
    plt.close(fig)


def test_gridlines_default_four_sides_and_arrow_clash(nested):
    csm = _build(nested, 1)
    csm.add_gridlines(step=0.25)
    csm.render()
    x0, x1 = csm.ax.get_xlim()
    y0, y1 = csm.ax.get_ylim()
    labels = [t for t in csm.ax.texts if t.get_gid() == "grid-label"]
    sides = set()
    for t in labels:
        x, y = t.get_position()
        sides.add("left" if x < x0 else "right" if x > x1 else "bottom" if y < y0 else "top")
    assert sides == {"bottom", "top", "left", "right"}
    r = csm.fig.canvas.get_renderer()
    arrow = csm.arrows[-1].get_window_extent(r)
    for t in labels:
        if t.get_window_extent(r).overlaps(arrow):
            assert not t.get_visible()
    plt.close(csm.fig)


def test_base_fontsize_scales_every_text(nested):
    sizes = {}
    for base in (10, 15):
        csm = _build(nested, 2, base_fontsize=base)
        csm.title = "Titre"
        csm.add_gridlines(step=0.5).add_scale_bar().add_legend().add_source("S")
        csm.render()
        sizes[base] = (csm.ax._left_title.get_fontsize(),
                       csm.context_axes[0]._left_title.get_fontsize(),
                       [t.get_fontsize() for t in csm.ax.texts],
                       csm.ax.get_legend().get_texts()[0].get_fontsize())
        plt.close(csm.fig)
    assert sizes[10][0] == 13 and sizes[10][1] == 10
    assert sizes[15][0] == pytest.approx(1.5 * sizes[10][0])
    assert sizes[15][2] == pytest.approx([1.5 * v for v in sizes[10][2]], abs=0.1)
    assert sizes[15][3] == pytest.approx(1.5 * sizes[10][3], abs=0.1)


def test_explicit_fontsize_wins(nested):
    csm = _build(nested, 1)
    csm.add_legend(fontsize=5)
    csm.render()
    assert csm.ax.get_legend().get_texts()[0].get_fontsize() == 5
    plt.close(csm.fig)


def test_vertical_arrow_stops_above_title_only_when_crossing_it(nested):
    # column of boxes: the arrow from box 1 goes down onto box 2, whose
    # left-aligned title lies under it
    csm = _build(nested, 2, side="left", context_orientation="vertical")
    csm.render()
    r = csm.fig.canvas.get_renderer()
    xb, yb = csm.arrows[0].xy2
    tops = csm._title_tops(csm.context_axes[1], r)
    box_top = csm.context_axes[1].get_position().y1
    crossing = [t for t in tops if t[0] <= xb <= t[1]]
    if crossing:
        assert yb == pytest.approx(crossing[0][2])
    else:
        assert yb == pytest.approx(box_top)
    plt.close(csm.fig)
