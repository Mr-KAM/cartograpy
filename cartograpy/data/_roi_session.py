"""What the two ROI editors have in common: texts, current class and mode, actions."""

from __future__ import annotations

from typing import Any, List, Optional, Tuple

from shapely.geometry import Polygon

from ._roi_view import ImageView

TEXT = {
    "fr": dict(
        title="Zones d'entraînement", new="Nouvelle classe", name="Nom", color="Couleur", add="Ajouter",
        classes="Classe active", mode="Outil", point="Point", polygon="Polygone", delete="Supprimer", undo="Annuler",
        remove_class="Supprimer la classe", recolor="Changer la couleur", bands="Bandes", red="R", green="V", blue="B",
        opacity="Opacité", file="Fichier", save="Enregistrer", saved="{n} zones enregistrées dans {path}",
        no_class="Créez d'abord une classe.", outside="Ce point est hors de l'image.",
        help_point="Cliquez sur la carte pour ajouter des points.",
        help_polygon="Cliquez les sommets ; double-clic pour fermer le polygone.",
        help_draw="Prenez l'outil de dessin à gauche de la carte, cliquez les sommets et refermez sur le premier.",
        help_delete="Cliquez sur la zone à supprimer.", counts="{p} pt, {q} pol.", close="Terminer", gray="gris",
        few="Polygone trop petit : au moins 3 sommets.", move="Déplacer",
        help_move="Glissez l'image ; la molette zoome.", all="Voir toute l'image",
    ),
    "en": dict(
        title="Training areas", new="New class", name="Name", color="Color", add="Add", classes="Current class",
        mode="Tool", point="Point", polygon="Polygon", delete="Delete", undo="Undo", remove_class="Delete class",
        recolor="Change color", bands="Bands", red="R", green="G", blue="B", opacity="Opacity", file="File",
        save="Save", saved="{n} areas saved in {path}", no_class="Create a class first.",
        outside="This point is outside the image.", help_point="Click on the map to add points.",
        help_polygon="Click the vertices; double-click to close the polygon.",
        help_draw="Take the drawing tool on the left of the map, click the vertices and close on the first one.",
        help_delete="Click on the area to delete.", counts="{p} pt, {q} pol.", close="Done", gray="gray",
        few="Polygon too small: at least 3 vertices.", move="Move",
        help_move="Drag the image; the wheel zooms.", all="Show the whole image",
    ),
}


class Session:
    """State of an editor. Every action returns the message to display."""

    def __init__(self, roi: Any, lang: str):
        if lang not in TEXT:
            raise ValueError("lang doit être 'fr' ou 'en'")
        self.roi = roi
        self.text = TEXT[lang]
        self.view = ImageView(roi.image, roi.bands)
        self.current: Optional[str] = next(iter(roi._classes), None)
        self.mode = "point"

    def add_class(self, name: str, color: Optional[str]) -> str:
        try:
            self.roi.add_class(name, color)
        except ValueError as e:
            return str(e)
        self.current = str(name).strip()
        return self.text["help_" + self.mode]

    def remove_class(self) -> str:
        if self.current is None:
            return self.text["no_class"]
        self.roi.remove_class(self.current)
        self.current = next(iter(self.roi._classes), None)
        return ""

    def set_color(self, color: str) -> str:
        if self.current is None:
            return self.text["no_class"]
        self.roi.set_color(self.current, color)
        return ""

    def _inside(self, lon: float, lat: float) -> bool:
        west, south, east, north = self.view.lonlat_bounds
        return west <= lon <= east and south <= lat <= north

    def click(self, lon: float, lat: float, tolerance: float) -> str:
        """Click in "point" or "delete" mode; ``tolerance`` in degrees."""
        if self.mode == "delete":
            index = self.roi._nearest(lon, lat, tolerance)
            if index is not None:
                self.roi.remove(index)
            return self.text["help_delete"]
        if self.current is None:
            return self.text["no_class"]
        if not self._inside(lon, lat):
            return self.text["outside"]
        self.roi.add(self.current, (lon, lat))
        return ""

    def polygon(self, vertices: List[Tuple[float, float]]) -> str:
        if self.current is None:
            return self.text["no_class"]
        vertices = list(dict.fromkeys((float(v[0]), float(v[1])) for v in vertices))
        if len(vertices) < 3 or Polygon(vertices).buffer(0).is_empty:
            return self.text["few"]
        self.roi.add(self.current, Polygon(vertices))
        return ""

    def save(self, path: str) -> str:
        try:
            written = self.roi.save(path.strip())
        except Exception as e:  # shown in the editor: an exception would be lost there
            return str(e)
        return self.text["saved"].format(n=len(self.roi), path=written)

    def counts(self) -> List[Tuple[str, str, str]]:
        """(class, color, number of areas) of each class."""
        return [(r["class"], r["color"], self.text["counts"].format(p=r["points"], q=r["polygons"]))
                for r in self.roi.classes.to_dict("records")]
