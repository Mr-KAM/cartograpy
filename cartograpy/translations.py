"""Translation of the texts of a map (titles, legends, labels, sources, coordinates).

Used by :meth:`cartograpy.Map.translate`. The built-in dictionary covers the
vocabulary that maps usually carry: legend and layout words, land-cover classes,
relief, climate, hydrography, administrative units, population and health.
Each entry gives the French expression and its (en, es, pt, ar) translations;
``None`` keeps the text as it is.

``from_="online"`` sends every text the dictionary does not cover to the
``translate`` package (MyMemory service, internet needed), for any language.
"""
import re
from functools import lru_cache
from typing import Dict, Optional, Tuple

LANGS = ("fr", "en", "es", "pt", "ar")

T = Tuple[Optional[str], Optional[str], Optional[str], Optional[str]]

# Expressions replaced wherever they appear (whole words, longest first).
PHRASES: Dict[str, T] = {
    # Layout and legend
    "Légende": ("Legend", "Leyenda", "Legenda", "مفتاح الخريطة"),
    "Échelle": ("Scale", "Escala", "Escala", "المقياس"),
    "Source": ("Source", "Fuente", "Fonte", "المصدر"),
    "Sources": ("Sources", "Fuentes", "Fontes", "المصادر"),
    "Données": ("Data", "Datos", "Dados", "البيانات"),
    "Carte": ("Map", "Mapa", "Mapa", "خريطة"),
    "Projection de Robinson": ("Robinson projection", "Proyección de Robinson",
                               "Projeção de Robinson", "إسقاط روبنسون"),
    "Projection": ("Projection", "Proyección", "Projeção", "الإسقاط"),
    "pas de donnée": ("no data", "sin datos", "sem dados", "لا توجد بيانات"),
    "Pas de donnée": ("No data", "Sin datos", "Sem dados", "لا توجد بيانات"),
    "moins de": ("less than", "menos de", "menos de", "أقل من"),
    "plus de": ("more than", "más de", "mais de", "أكثر من"),
    "et plus": ("and over", "y más", "e mais", "فأكثر"),
    "Zone d'étude": ("Study area", "Área de estudio", "Área de estudo", "منطقة الدراسة"),
    "Entité localisée": ("Located unit", "Unidad localizada", "Unidade localizada",
                         "الوحدة المحددة"),
    "Valeur": ("Value", "Valor", "Valor", "القيمة"),
    "Total": ("Total", "Total", "Total", "المجموع"),
    "Part de la surface": ("Share of the area", "Proporción de la superficie",
                           "Proporção da área", "نسبة المساحة"),
    "part de la surface": ("share of the area", "proporción de la superficie",
                           "proporção da área", "نسبة المساحة"),
    "Distance à vol d'oiseau": ("Straight-line distance", "Distancia en línea recta",
                                "Distância em linha reta", "المسافة المستقيمة"),
    "Distance": ("Distance", "Distancia", "Distância", "المسافة"),
    # Small linking words (whole words only)
    "par": ("by", "por", "por", "حسب"),
    "et": ("and", "y", "e", "و"),
    "selon": ("by", "según", "segundo", "حسب"),
    # Administrative units and places
    "Côte d'Ivoire": ("Côte d'Ivoire", "Costa de Marfil", "Costa do Marfim", "ساحل العاج"),
    "Afrique de l'Ouest": ("West Africa", "África Occidental", "África Ocidental", "غرب أفريقيا"),
    "Afrique": ("Africa", "África", "África", "أفريقيا"),
    "Europe": ("Europe", "Europa", "Europa", "أوروبا"),
    "Monde": ("World", "Mundo", "Mundo", "العالم"),
    "dans le monde": ("worldwide", "en el mundo", "no mundo", "في العالم"),
    "Pays": ("Country", "País", "País", "البلد"),
    "pays": ("countries", "países", "países", "البلدان"),
    "Région": ("Region", "Región", "Região", "المنطقة"),
    "région": ("region", "región", "região", "المنطقة"),
    "District autonome": ("Autonomous district", "Distrito autónomo", "Distrito autónomo",
                          "مقاطعة مستقلة"),
    "district": ("district", "distrito", "distrito", "المقاطعة"),
    "District": ("District", "Distrito", "Distrito", "المقاطعة"),
    "Département": ("Department", "Departamento", "Departamento", "الإقليم"),
    "département": ("department", "departamento", "departamento", "الإقليم"),
    "Sous-préfecture": ("Sub-prefecture", "Subprefectura", "Subprefeitura", "الدائرة الفرعية"),
    "sous-préfecture": ("sub-prefecture", "subprefectura", "subprefeitura", "الدائرة الفرعية"),
    "Commune": ("Municipality", "Municipio", "Município", "البلدية"),
    "Frontière": ("Border", "Frontera", "Fronteira", "الحدود"),
    "frontières nationales": ("national borders", "fronteras nacionales",
                              "fronteiras nacionais", "الحدود الوطنية"),
    "Capitale": ("Capital", "Capital", "Capital", "العاصمة"),
    "Ville": ("City", "Ciudad", "Cidade", "المدينة"),
    # Land cover (LandCover, French labels)
    "Occupation du sol": ("Land cover", "Cobertura del suelo", "Cobertura do solo", "الغطاء الأرضي"),
    "occupation du sol": ("land cover", "cobertura del suelo", "cobertura do solo", "الغطاء الأرضي"),
    "Couvert arboré": ("Tree cover", "Cobertura arbórea", "Cobertura arbórea", "الغطاء الشجري"),
    "Arbustes": ("Shrubland", "Matorral", "Arbustos", "الشجيرات"),
    "Herbages": ("Grassland", "Pastizal", "Pastagem", "الأعشاب"),
    "Terres cultivées": ("Cropland", "Tierras de cultivo", "Terras cultivadas",
                         "الأراضي الزراعية"),
    "Bâti": ("Built-up", "Área construida", "Área construída", "المناطق المبنية"),
    "Sol nu ou végétation éparse": ("Bare or sparse vegetation", "Suelo desnudo o vegetación escasa",
                                    "Solo exposto ou vegetação esparsa", "أرض جرداء أو نباتات متفرقة"),
    "Neige et glace": ("Snow and ice", "Nieve y hielo", "Neve e gelo", "الثلج والجليد"),
    "Eau permanente": ("Permanent water", "Agua permanente", "Água permanente", "مياه دائمة"),
    "Zone humide herbacée": ("Herbaceous wetland", "Humedal herbáceo", "Zona húmida herbácea",
                             "أرض رطبة عشبية"),
    "Mangroves": ("Mangroves", "Manglares", "Mangues", "أشجار المانغروف"),
    "Mousses et lichens": ("Moss and lichen", "Musgos y líquenes", "Musgos e líquenes",
                           "الطحالب والأشنات"),
    "Forêt": ("Forest", "Bosque", "Floresta", "الغابة"),
    "forêt": ("forest", "bosque", "floresta", "الغابة"),
    "Savane": ("Savanna", "Sabana", "Savana", "السافانا"),
    "savane": ("savanna", "sabana", "savana", "السافانا"),
    "Cacao": ("Cocoa", "Cacao", "Cacau", "الكاكاو"),
    "cacaoyères": ("cocoa farms", "plantaciones de cacao", "plantações de cacau", "مزارع الكاكاو"),
    "Déforestation": ("Deforestation", "Deforestación", "Desmatamento", "إزالة الغابات"),
    # Relief
    "Altitude": ("Elevation", "Altitud", "Altitude", "الارتفاع"),
    "altitude": ("elevation", "altitud", "altitude", "الارتفاع"),
    "Relief": ("Relief", "Relieve", "Relevo", "التضاريس"),
    "relief": ("relief", "relieve", "relevo", "التضاريس"),
    "Pente": ("Slope", "Pendiente", "Declive", "الانحدار"),
    "pente": ("slope", "pendiente", "declive", "الانحدار"),
    "Pentes": ("Slopes", "Pendientes", "Declives", "المنحدرات"),
    "très forte": ("very steep", "muy fuerte", "muito forte", "شديد جدا"),
    "forte": ("steep", "fuerte", "forte", "شديد"),
    "modérée": ("moderate", "moderada", "moderada", "معتدل"),
    "faible": ("gentle", "suave", "suave", "خفيف"),
    "plat": ("flat", "plano", "plano", "مستو"),
    "Ombrage": ("Hillshade", "Sombreado", "Sombreamento", "التظليل"),
    "mer et lagunes": ("sea and lagoons", "mar y lagunas", "mar e lagoas", "البحر والبحيرات"),
    "Mer": ("Sea", "Mar", "Mar", "البحر"),
    "zone côtière de basse altitude": ("low elevation coastal zone",
                                       "zona costera de baja altitud",
                                       "zona costeira de baixa altitude",
                                       "المنطقة الساحلية المنخفضة"),
    # Climate
    "Pluie moyenne annuelle": ("Mean annual rainfall", "Lluvia media anual",
                               "Precipitação média anual", "متوسط الهطول السنوي"),
    "Pluie annuelle": ("Annual rainfall", "Lluvia anual", "Precipitação anual", "الهطول السنوي"),
    "Précipitations": ("Precipitation", "Precipitación", "Precipitação", "الهطول"),
    "Pluie": ("Rainfall", "Lluvia", "Chuva", "الأمطار"),
    "pluie": ("rainfall", "lluvia", "chuva", "الأمطار"),
    "Température moyenne": ("Mean temperature", "Temperatura media", "Temperatura média",
                            "متوسط درجة الحرارة"),
    "Température": ("Temperature", "Temperatura", "Temperatura", "درجة الحرارة"),
    "Climat": ("Climate", "Clima", "Clima", "المناخ"),
    "Saison sèche": ("Dry season", "Estación seca", "Estação seca", "الموسم الجاف"),
    "Saison des pluies": ("Rainy season", "Estación lluviosa", "Estação chuvosa", "موسم الأمطار"),
    "moyenne": ("mean", "media", "média", "المتوسط"),
    "annuelle": ("annual", "anual", "anual", "سنوي"),
    "mensuelle": ("monthly", "mensual", "mensal", "شهري"),
    # Hydrography
    "Bassins versants": ("Watersheds", "Cuencas hidrográficas", "Bacias hidrográficas",
                         "أحواض التصريف"),
    "Bassin versant": ("Watershed", "Cuenca hidrográfica", "Bacia hidrográfica", "حوض التصريف"),
    "bassins versants": ("watersheds", "cuencas hidrográficas", "bacias hidrográficas",
                         "أحواض التصريف"),
    "Cours d'eau principaux": ("Main rivers", "Ríos principales", "Rios principais",
                               "الأنهار الرئيسية"),
    "Cours d'eau": ("Rivers", "Ríos", "Rios", "المجاري المائية"),
    "cours d'eau": ("rivers", "ríos", "rios", "المجاري المائية"),
    "Fleuves": ("Rivers", "Ríos", "Rios", "الأنهار"),
    "fleuves": ("rivers", "ríos", "rios", "الأنهار"),
    "Fleuve": ("River", "Río", "Rio", "النهر"),
    "Rivière": ("River", "Río", "Rio", "النهر"),
    "Lac": ("Lake", "Lago", "Lago", "البحيرة"),
    "Lagune": ("Lagoon", "Laguna", "Lagoa", "البحيرة الساحلية"),
    "débit moyen": ("mean discharge", "caudal medio", "vazão média", "متوسط التصريف"),
    "ordre de Strahler": ("Strahler order", "orden de Strahler", "ordem de Strahler",
                          "رتبة ستراهلر"),
    "Réseau hydrographique": ("River network", "Red hidrográfica", "Rede hidrográfica",
                              "الشبكة المائية"),
    # Population, society, health
    "Densité de population": ("Population density", "Densidad de población",
                              "Densidade populacional", "الكثافة السكانية"),
    "Densité": ("Density", "Densidad", "Densidade", "الكثافة"),
    "densité": ("density", "densidad", "densidade", "الكثافة"),
    "Population raccordée": ("Population with access", "Población con acceso",
                             "População com acesso", "السكان الموصولون"),
    "Population": ("Population", "Población", "População", "السكان"),
    "population": ("population", "población", "população", "السكان"),
    "habitants": ("inhabitants", "habitantes", "habitantes", "نسمة"),
    "hab./km²": ("people/km²", "hab./km²", "hab./km²", "نسمة/كم²"),
    "Espérance de vie à la naissance": ("Life expectancy at birth", "Esperanza de vida al nacer",
                                        "Esperança de vida ao nascer", "العمر المتوقع عند الولادة"),
    "Espérance de vie": ("Life expectancy", "Esperanza de vida", "Esperança de vida",
                         "العمر المتوقع"),
    "ans": ("years", "años", "anos", "سنة"),
    "Accès à l'électricité": ("Access to electricity", "Acceso a la electricidad",
                              "Acesso à eletricidade", "الحصول على الكهرباء"),
    "électricité": ("electricity", "electricidad", "eletricidade", "الكهرباء"),
    "hôpital ou clinique": ("hospital or clinic", "hospital o clínica", "hospital ou clínica",
                            "مستشفى أو عيادة"),
    "hôpitaux et cliniques": ("hospitals and clinics", "hospitales y clínicas",
                              "hospitais e clínicas", "المستشفيات والعيادات"),
    "Hôpital": ("Hospital", "Hospital", "Hospital", "مستشفى"),
    "hôpital": ("hospital", "hospital", "hospital", "مستشفى"),
    "clinique": ("clinic", "clínica", "clínica", "عيادة"),
    "centre de santé le plus proche": ("nearest health facility", "centro de salud más cercano",
                                       "centro de saúde mais próximo", "أقرب مرفق صحي"),
    "Centres de santé": ("Health facilities", "Centros de salud", "Centros de saúde",
                         "المرافق الصحية"),
    "École": ("School", "Escuela", "Escola", "المدرسة"),
    "Routes": ("Roads", "Carreteras", "Estradas", "الطرق"),
    "Bâtiments": ("Buildings", "Edificios", "Edifícios", "المباني"),
    "bâtiments": ("buildings", "edificios", "edifícios", "المباني"),
    "tronçons de voirie": ("street segments", "tramos de calle", "trechos de rua",
                           "مقاطع الشوارع"),
}

# Short labels that are only translated when they are the whole text
# (« N » for the north arrow, cardinal directions).
EXACT: Dict[str, T] = {
    "N": ("N", "N", "N", "ش"),
}

# Cardinal letters of coordinate labels (8°O, 5°N...), per language.
CARDINALS = {
    "fr": {"west": "O", "east": "E", "north": "N", "south": "S"},
    "en": {"west": "W", "east": "E", "north": "N", "south": "S"},
    "es": {"west": "O", "east": "E", "north": "N", "south": "S"},
    "pt": {"west": "O", "east": "L", "north": "N", "south": "S"},
    "ar": {"west": "غ", "east": "ش", "north": "ش", "south": "ج"},
}


@lru_cache(maxsize=None)
def _table(lang: str):
    """Expressions -> translation for one language, and the regex that finds them."""
    i = LANGS.index(lang) - 1
    table: dict[str, str] = {}
    for fr, tr in PHRASES.items():
        target = tr[i]
        if target is None:
            continue
        table.setdefault(fr, target)
        if not fr[:2].isupper():                       # « Pluie » as « pluie », and back
            flip = str.upper if fr[0].islower() else str.lower
            table.setdefault(flip(fr[0]) + fr[1:], flip(target[0]) + target[1:])
    keys = sorted(table, key=len, reverse=True)
    pattern = re.compile(r"(?<!\w)(" + "|".join(re.escape(k).replace(r"\ ", r"\s+") for k in keys)
                         + r")(?!\w)")
    return table, pattern


def _check(lang: str) -> None:
    if lang not in LANGS:
        raise ValueError(f"Langue '{lang}' sans traduction intégrée ({', '.join(LANGS)}) ; "
                         "from_='online' traduit vers toutes les langues")


def builtin(text: str, lang: str) -> str:
    """Translates a French map text with the built-in dictionary."""
    if lang == "fr" or not text:
        return text
    _check(lang)
    exact = EXACT.get(text.strip())
    if exact:
        return exact[LANGS.index(lang) - 1] or text
    table, pattern = _table(lang)

    def sub(m):
        found = m.group(1)
        tr = table[re.sub(r"\s+", " ", found)]
        return tr.replace(" ", "\n", 1) if "\n" in found else tr   # keep the line break

    out = pattern.sub(sub, text)
    if lang == "ar":                                               # 1 950 -> 1950 (keeps order in RTL text)
        out = re.sub(r"(?<=\d)[ \u202f\u00a0](?=\d{3}(?!\d))", "", out)
    if lang == "en":
        out = re.sub(r"(?<=\d),(?=\d)", ".", out)                      # 61,9 -> 61.9
        out = re.sub(r"(?<=\d)[ \u202f\u00a0](?=\d{3}(?!\d))", ",", out)  # 1 050 -> 1,050
    return out


UNITS = {"mm", "cm", "km", "m", "ha", "kg", "hab", "km²", "m²", "m³", "s", "h", "°C", "W", "kWh",
         "x", "ODD", "SDG", "cartograpy", "plutovizu", "cartopy"}


def _leftover_words(text: str, lang: str):
    """Words the dictionary leaves untranslated, without units, numbers and names
    (a capitalised word that does not open the text, or a word with capitals or digits
    inside, such as NASA, OpenStreetMap or SRTM30)."""
    rest = _table(lang)[1].sub(" ", text)
    words = re.findall(r"[^\W\d_][\w'’°²³/.-]*", rest)
    starts = re.findall(r"[^\W\d_][\w'’°²³/.-]*", text)
    first = starts[0] if starts else None
    left = []
    for i, w in enumerate(words):
        core = w.strip("'’.-/")
        if len(core) < 2 or core in UNITS or core.lower() in UNITS:
            continue
        if any(c.isdigit() for c in core) or any(c.isupper() for c in core[1:]):
            continue
        if core[0].isupper() and not (i == 0 and w == first):
            continue
        left.append(core)
    return left


def is_known(text: str, lang: str) -> bool:
    """Does the built-in dictionary cover the whole text (no ordinary word left, units and
    names aside)?"""
    if lang not in LANGS[1:]:
        return False
    if text.strip() in EXACT:
        return True
    return not _leftover_words(text, lang)


@lru_cache(maxsize=None)
def online(text: str, lang: str, source: str = "fr") -> str:
    """Translates a text with the ``translate`` package (MyMemory, internet needed).
    Cached: one request per distinct text and language in a session."""
    try:
        from translate import Translator
    except ImportError as e:
        raise ImportError("from_='online' demande le package translate : "
                          "pip install translate") from e
    try:
        out = Translator(to_lang=lang, from_lang=source).translate(text)
    except Exception:          # service unreachable or quota: keep the original text
        return text
    if not out or out.upper().startswith(("MYMEMORY WARNING", "QUERY LENGTH LIMIT")):
        return text
    return out
