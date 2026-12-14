"""Where a listed company is traded and in which languages its market writes about it, for any country.

The research used to carry Egypt-only defaults: Egyptian brokers in the target-price search, three Egyptian results
pages in ir_pages.SEEDS and a table of Middle-Eastern cities to tell an event's country. This module replaces them with
data about markets, never about one company:

    m = market("Mexico")          # {"exchange": "BMV", "suffix": "MX", "profile": "", "langs": ["es"], ...}
    search_name("Edita Food Industries S.A.E.")    # "Edita Food Industries": what a quoted search can match
    words("ar", "financing")      # the search words for a checklist item in that language
    country_in("a 49% stake in an Iraqi snacks maker")   # "Iraq"

A country missing from MARKETS still works: English searches only, no exchange-qualified ticker, the website found by
search instead of a profile page.
"""
from __future__ import annotations

import functools
import json
import re
from pathlib import Path

# exchange code, Yahoo suffix, stockanalysis.com market path (company profile pages, which name the website), the
# languages the local press writes in (English always searched as well)
MARKETS = {
    "EGYPT": ("EGX", "CA", "egx", ["ar"]),
    "SAUDI ARABIA": ("TADAWUL", "SR", "tadawul", ["ar"]),
    "UNITED ARAB EMIRATES": ("ADX", "AD", "adx", ["ar"]),
    "KUWAIT": ("BOURSA KUWAIT", "KW", "bk", ["ar"]),
    "QATAR": ("QSE", "QA", "qse", ["ar"]),
    "BAHRAIN": ("BHB", "", "", ["ar"]),
    "OMAN": ("MSX", "", "", ["ar"]),
    "JORDAN": ("ASE", "", "", ["ar"]),
    "MOROCCO": ("CSE", "", "", ["fr", "ar"]),
    "TUNISIA": ("BVMT", "", "", ["fr", "ar"]),
    "NIGERIA": ("NGX", "LG", "ngx", []),
    "KENYA": ("NSE KENYA", "NR", "", []),
    "SOUTH AFRICA": ("JSE", "JO", "jse", []),
    "UNITED KINGDOM": ("LSE", "L", "lon", []),
    "FRANCE": ("EPA", "PA", "epa", ["fr"]),
    "GERMANY": ("XETRA", "DE", "etr", ["de"]),
    "SPAIN": ("BME", "MC", "bme", ["es"]),
    "ITALY": ("BIT", "MI", "bit", ["it"]),
    "NETHERLANDS": ("AMS", "AS", "ams", ["nl"]),
    "BELGIUM": ("EBR", "BR", "ebr", ["fr", "nl"]),
    "SWITZERLAND": ("SWX", "SW", "swx", ["de", "fr"]),
    "DENMARK": ("CPH", "CO", "cph", ["da"]),
    "SWEDEN": ("STO", "ST", "sto", ["sv"]),
    "NORWAY": ("OSL", "OL", "osl", ["no"]),
    "TURKEY": ("BIST", "IS", "ist", ["tr"]),
    "MEXICO": ("BMV", "MX", "", ["es"]),
    "BRAZIL": ("B3", "SA", "bvmf", ["pt"]),
    "CHILE": ("BCS", "SN", "", ["es"]),
    "COLOMBIA": ("BVC", "CL", "", ["es"]),
    "PERU": ("BVL", "LM", "", ["es"]),
    "ARGENTINA": ("BCBA", "BA", "", ["es"]),
    "INDIA": ("NSE", "NS", "nse", []),
    "PAKISTAN": ("PSX", "", "", []),
    "INDONESIA": ("IDX", "JK", "idx", ["id"]),
    "MALAYSIA": ("BURSA", "KL", "klse", ["ms"]),
    "JAPAN": ("TSE", "T", "tyo", ["ja"]),
    "HONG KONG": ("HKEX", "HK", "hkg", ["zh"]),
    "CHINA": ("SSE", "SS", "", ["zh"]),
    "SOUTH KOREA": ("KRX", "KS", "krx", ["ko"]),
    "CANADA": ("TSX", "TO", "tsx", ["fr"]),
    "AUSTRALIA": ("ASX", "AX", "asx", []),
    "UNITED STATES": ("US", "", "", []),
}
ALIASES = {"EG": "EGYPT", "SA": "SAUDI ARABIA", "KSA": "SAUDI ARABIA", "UAE": "UNITED ARAB EMIRATES", "AE": "UNITED ARAB EMIRATES",
           "KW": "KUWAIT", "QA": "QATAR", "BH": "BAHRAIN", "OM": "OMAN", "JO": "JORDAN", "MA": "MOROCCO", "TN": "TUNISIA",
           "NG": "NIGERIA", "KE": "KENYA", "ZA": "SOUTH AFRICA", "GB": "UNITED KINGDOM", "UK": "UNITED KINGDOM",
           "FR": "FRANCE", "DE": "GERMANY", "ES": "SPAIN", "IT": "ITALY", "NL": "NETHERLANDS", "BE": "BELGIUM",
           "CH": "SWITZERLAND", "DK": "DENMARK", "SE": "SWEDEN", "NO": "NORWAY", "TR": "TURKEY", "TURKIYE": "TURKEY",
           "MX": "MEXICO", "BR": "BRAZIL", "CL": "CHILE", "CO": "COLOMBIA", "PE": "PERU", "AR": "ARGENTINA",
           "IN": "INDIA", "PK": "PAKISTAN", "ID": "INDONESIA", "MY": "MALAYSIA", "JP": "JAPAN", "HK": "HONG KONG",
           "CN": "CHINA", "KR": "SOUTH KOREA", "KOREA": "SOUTH KOREA", "CA": "CANADA", "AU": "AUSTRALIA",
           "US": "UNITED STATES", "USA": "UNITED STATES", "UNITED STATES OF AMERICA": "UNITED STATES", "": "UNITED STATES"}


def country_key(country: str) -> str:
    c = re.sub(r"\s+", " ", str(country or "").strip().upper())
    return ALIASES.get(c, c)


def market(country: str) -> dict:
    """The country's main exchange, its Yahoo suffix, the profile-page market path and the local press languages."""
    k = country_key(country)
    ex, suf, prof, langs = MARKETS.get(k, ("", "", "", []))
    return {"country": k.title(), "exchange": ex, "suffix": suf, "profile": prof, "langs": list(langs), "known": k in MARKETS}


def exchange_of(country: str) -> str:
    return market(country)["exchange"]


# ------------------------------------------------------------------------------------------- the name to search by
_LEGAL = re.compile(r"(?i)[\s,]+(?:S\.?\s?A\.?\s?B\.?\s+de\s+C\.?\s?V\.?|S\.?\s?A\.?\s?E\.?|S\.?\s?A\.?|S\.?\s?p\.?\s?A\.?|"
                    r"N\.?\s?V\.?|A\.?\s?G\.?|S\.?\s?E\.?|P\.?\s?L\.?\s?C\.?|P\.?\s?J\.?\s?S\.?\s?C\.?|Q\.?\s?P\.?\s?S\.?\s?C\.?|"
                    r"L\.?\s?L\.?\s?C\.?|Inc\.?|Incorporated|Corp\.?|Corporation|Co\.?|Company|Ltd\.?|Limited|Plc|"
                    r"A/S|ASA|AB|Oyj|GmbH|B\.?V\.?|S\.?R\.?L\.?|Tbk|Bhd|K\.?K\.?)\s*$")


def search_name(company: str) -> str:
    """The company's name without its legal form, as the press writes it: a quoted search for "Edita Food Industries
    S.A.E." matches almost nothing, and the Edita real-model run (Dec 2026) found no corporate event that way."""
    s = re.sub(r"\s+", " ", str(company or "")).strip().strip(",")
    for _ in range(3):                                    # "Grupo Bimbo, S.A.B. de C.V." and "X Holding Co. Ltd."
        t = _LEGAL.sub("", s).strip(" ,")
        if t == s or len(t) < 3:
            break
        s = t
    return s


# ------------------------------------------------------------------------------------------- the words per language
# The growth-driver checklist's search words in the languages local presses write in. One query per item and
# language; English lives in growth_checklist.ITEMS.
WORDS = {
    "ar": {"ownership": "استحواذ OR حصة OR بيع", "ventures": "مشروع مشترك OR شراكة OR سوق جديد OR شركة تابعة",
           "capacity": "مصنع جديد OR خط إنتاج OR طاقة إنتاجية", "capex": "استثمارات OR نفقات رأسمالية OR خطة توسع",
           "guidance": "توقعات OR مستهدفات OR خطة", "segments": "إيرادات OR مبيعات القطاعات", "price_volume": "الأسعار OR الكميات",
           "exports": "صادرات OR التصدير", "financing": "قرض OR تمويل OR سندات OR صكوك OR زيادة رأس المال OR أسهم خزينة",
           "fx": "سعر الصرف OR العملة", "regulatory": "قرار OR الهيئة OR ضريبة OR تسعير",
           "target": "السعر المستهدف OR القيمة العادلة"},
    "fr": {"ownership": "acquisition OR rachat OR participation OR cession", "ventures": "coentreprise OR partenariat OR filiale",
           "capacity": "usine OR \"ligne de production\" OR capacité", "capex": "investissements OR capex",
           "guidance": "objectifs OR perspectives OR prévisions", "segments": "\"chiffre d'affaires\" activité OR région",
           "price_volume": "prix volumes", "exports": "exportations", "financing": "emprunt OR obligataire OR prêt OR \"rachat d'actions\" OR \"augmentation de capital\"",
           "fx": "change OR devises", "regulatory": "réglementation OR régulateur OR taxe", "target": "\"objectif de cours\""},
    "es": {"ownership": "adquisición OR compra OR participación OR venta", "ventures": "\"empresa conjunta\" OR alianza OR subsidiaria",
           "capacity": "planta OR \"línea de producción\" OR capacidad", "capex": "inversión OR capex",
           "guidance": "guía OR perspectivas OR metas", "segments": "ventas región OR segmento", "price_volume": "precios volumen",
           "exports": "exportaciones", "financing": "bonos OR deuda OR préstamo OR \"recompra de acciones\" OR emisión",
           "fx": "\"tipo de cambio\" OR divisas", "regulatory": "regulación OR impuesto OR norma", "target": "\"precio objetivo\""},
    "pt": {"ownership": "aquisição OR compra OR participação OR venda", "ventures": "\"joint venture\" OR parceria OR subsidiária",
           "capacity": "fábrica OR \"linha de produção\" OR capacidade", "capex": "investimentos OR capex",
           "guidance": "projeções OR metas OR guidance", "segments": "receita segmento OR região", "price_volume": "preço volume",
           "exports": "exportações", "financing": "debêntures OR empréstimo OR \"recompra de ações\" OR emissão",
           "fx": "câmbio OR moeda", "regulatory": "regulação OR imposto OR norma", "target": "\"preço-alvo\""},
    "de": {"ownership": "Übernahme OR Beteiligung OR Verkauf", "ventures": "\"Joint Venture\" OR Partnerschaft OR Tochtergesellschaft",
           "capacity": "Werk OR Produktionslinie OR Kapazität", "capex": "Investitionen OR Capex", "guidance": "Prognose OR Ausblick OR Ziele",
           "segments": "Umsatz Segment OR Region", "price_volume": "Preis Volumen", "exports": "Export",
           "financing": "Anleihe OR Kredit OR Aktienrückkauf OR Kapitalerhöhung", "fx": "Währung OR Wechselkurs",
           "regulatory": "Regulierung OR Steuer OR Behörde", "target": "Kursziel"},
    "it": {"ownership": "acquisizione OR partecipazione OR cessione", "ventures": "\"joint venture\" OR partnership OR controllata",
           "capacity": "stabilimento OR \"linea di produzione\" OR capacità", "capex": "investimenti OR capex",
           "guidance": "guidance OR obiettivi OR previsioni", "segments": "ricavi segmento OR area", "price_volume": "prezzi volumi",
           "exports": "export", "financing": "bond OR prestito OR \"buyback\" OR \"aumento di capitale\"", "fx": "cambio OR valuta",
           "regulatory": "regolamentazione OR imposta", "target": "\"target price\""},
}


def words(lang: str, item: str) -> str:
    return (WORDS.get(lang) or {}).get(item, "")


# ------------------------------------------------------------------------------------------- countries in a text
@functools.lru_cache(maxsize=1)
def _country_names() -> tuple:
    """Every country Damodaran rates (178), and the ones this module knows: names to tell an event's country by."""
    names = {k.title() for k in MARKETS}
    try:
        d = json.loads((Path(__file__).parent / "data" / "damodaran.json").read_text(encoding="utf-8"))
        names |= set((d.get("countries") or {}).get("rows") or {})
    except (OSError, ValueError):
        pass
    return tuple(sorted(names, key=len, reverse=True))


def country_in(text: str, besides: str = "") -> str:
    """The first country a text names, by its name or the adjective made from it ("Iraqi", "Moroccan", "Nigerian"),
    other than `besides` (the company's home country, when a page about a venture abroad names both)."""
    skip = country_key(besides).title() if besides else ""
    best = None
    for n in _country_names():
        if len(n) < 4 or n == skip:
            continue
        stem = n[:-1] if n[-1] in "aeoy" and len(n) > 4 else n
        m = re.search(rf"\b{re.escape(n)}\b|\b{re.escape(stem)}(?:n|an|ian|vian|i|ese|ish)\b", text or "")
        if m and (best is None or m.start() < best[0]):
            best = (m.start(), n)
    return best[1] if best else ""
