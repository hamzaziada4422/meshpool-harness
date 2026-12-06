"""Search tags for the slide library's icons, computed from what each icon is called.

The library's own tags are only its folder words ("thinkcell dashboard statistic"). This adds the words a slide
writer would use: "bullseye" also answers "target", "goal" and "focus". The tags come from three places, with no
model and no network: a small keyword map, the synonyms the bundled Lucide and Tabler tag files carry for an icon of
the same name, and the meaning of the icon's folder (process flow, timeline milestone, dashboard statistic, ...).

tags_for() is a pure function of (name, words, category), so the same input always gives the same tags.
testkit/library_icon_tags.py writes them into labels.sqlite; icon search also adds them at read time, so a library
that was never updated still finds icons by meaning.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
ICONS = HERE.parent / "icons"
MAX_TAGS = 36

# name word -> meanings a slide may ask for. Keys are singular, lower case.
KEYWORDS: dict[str, str] = {
    "airplane": "flight travel air transport trip fly aviation",
    "bank": "finance banking money institution funding capital treasury",
    "bar": "chart graph metric comparison data",
    "barchart": "chart graph metric data results performance",
    "binocular": "vision outlook foresight scouting watch look research",
    "brain": "think idea knowledge intelligence mind learning ai insight strategy",
    "building": "company office business headquarters property corporate enterprise",
    "bullseye": "target goal focus aim objective precision strategy",
    "calculator": "cost budget finance calculate math price estimate accounting",
    "call": "support contact service phone helpdesk customer",
    "center": "hub service",
    "chat": "message conversation communication talk feedback comment discussion",
    "checklist": "tasks todo plan audit review compliance requirements",
    "checkmark": "done approved complete success yes ok quality verified",
    "tick": "done approved complete success verified yes quality",
    "cheer": "celebrate win success party milestone achievement",
    "city": "urban market region location town skyline",
    "clipboard": "plan checklist notes form audit report",
    "close": "cancel stop remove exit end no",
    "cloud": "cloud storage hosting saas platform online internet",
    "crystal": "value quality gem clarity insight",
    "diamond": "value premium quality luxury asset gem",
    "direction": "path route navigation strategy way roadmap",
    "document": "file report paper contract text record documentation",
    "envelope": "email mail message letter contact newsletter",
    "eye": "view visibility vision monitor watch awareness insight see",
    "flowchart": "process flow workflow steps decision diagram",
    "folder": "files archive documents project storage",
    "freight": "shipping logistics cargo delivery supply transport",
    "gavel": "law legal court judgment decision regulation compliance governance",
    "gear": "settings process engine operations mechanism system configuration",
    "handshake": "partnership deal agreement trust alliance collaboration contract",
    "home": "house residence start main property",
    "bulb": "idea innovation insight creativity solution invention",
    "light": "idea innovation insight",
    "lock": "security privacy secure protect access risk safe",
    "magnifying": "search find research analysis investigate review audit",
    "glass": "search find analysis",
    "map": "location geography region market place territory",
    "pin": "location place marker site",
    "marker": "highlight note mark focus",
    "money": "cash revenue cost price budget finance currency payment profit spend",
    "monitor": "screen display dashboard tracking system desktop",
    "mountain": "challenge goal peak summit growth obstacle climb",
    "origami": "design creative craft transformation",
    "partial": "weather forecast",
    "sun": "energy weather day forecast optimism",
    "pie": "share split portion segment market chart proportion",
    "present": "gift reward present bonus offer",
    "processor": "technology chip computing hardware cpu performance",
    "programmer": "developer software engineering code technology it",
    "receiver": "phone call contact support communication",
    "ribbon": "award quality certificate recognition prize badge",
    "rocket": "launch growth startup speed boost scale acceleration innovation",
    "satellite": "network signal communication broadcast global connectivity",
    "dish": "network signal communication connectivity",
    "setting": "configuration options control preferences process",
    "share": "distribute collaborate send network social",
    "person": "people customer user individual employee human",
    "shield": "protection security risk defence safe insurance compliance",
    "shopping": "retail commerce purchase customer sales store order",
    "basket": "retail commerce purchase order",
    "cart": "retail commerce purchase order ecommerce sales",
    "signature": "contract sign agreement approval commitment legal",
    "smart": "mobile device app phone",
    "phone": "mobile device app call contact",
    "star": "quality rating favourite excellence best feature rank",
    "stopwatch": "time speed deadline duration timing efficiency lead-time schedule",
    "store": "retail shop market sales outlet branch",
    "suitcase": "business travel work job career portfolio",
    "tablet": "device mobile app screen",
    "target": "goal focus aim audience segment objective customer",
    "audience": "customer segment market users people",
    "teacher": "training education learning coach mentor expert",
    "thumb": "approval like positive feedback agree good",
    "toggle": "switch option on off setting control",
    "touch": "interaction interface tap digital",
    "screen": "display interface digital",
    "trophy": "win award success achievement best champion result",
    "truck": "delivery logistics shipping transport supply chain freight distribution",
    "upload": "send publish transfer submit cloud import",
    "user": "person customer people account profile employee client",
    "warehouse": "storage inventory logistics stock supply distribution",
    "webcam": "video meeting call remote camera conference",
    "cam": "video meeting remote camera",
    "world": "global international worldwide earth market geography",
    "badge": "award label certification recognition status",
    "question": "unknown faq doubt query help open",
    "heart": "care health love favourite wellbeing",
    "care": "health support service wellbeing",
    "battery": "energy power charge capacity resource",
    "charging": "energy power renewal",
    "graph": "chart data trend metric results",
    "upward": "growth increase rise improvement trend",
    "trend": "growth trend pattern change forecast",
    "circle": "cycle group scope",
    "line": "connection link network",
    "dog": "animal pet loyalty",
    "cow": "animal farm agriculture food",
    "laptop": "computer work device remote digital it",
    "tower": "network signal telecom coverage",
    "cell": "network mobile signal",
    "pen": "write sign draft author content",
    "calligraphy": "write sign draft author content",
    "gear single": "process operations engine",
    "mountains": "challenge goal peak",
    "image": "picture photo graphic visual",
    "cube": "product block module package building",
    "pyramid": "hierarchy levels structure foundation priority",
    "funnel": "pipeline conversion sales stages filter leads",
    "venn": "overlap intersection shared sets",
    "puzzle": "fit solution piece integration problem",
    "swot": "strengths weaknesses opportunities threats analysis strategy",
    "traffic": "status red amber green risk rag signal",
    "gantt": "schedule plan project timeline tasks",
    "timeline": "schedule history milestones dates plan roadmap",
    "milestone": "timeline key date goal checkpoint plan",
    "agenda": "schedule plan topics meeting contents",
    "dashboard": "kpi metrics statistics overview monitor results",
    "statistic": "numbers data metric kpi analytics",
    "process": "flow steps workflow procedure phase operations",
    "org": "organisation hierarchy structure team reporting",
    "team": "people group staff colleagues organisation",
    "framework": "model structure method approach concept",
    "currency": "money finance price exchange payment",
    "globe": "global world international earth",
    "radar": "comparison profile spider assessment",
}
# the meaning of each folder in 00-READ-ME-FIRST.md, by the words that name it
CATEGORIES: dict[str, str] = {
    "process flow": "process step phase workflow stage",
    "timeline milestone": "timeline milestone date plan schedule",
    "mental model": "framework model concept idea method",
    "pyramid": "hierarchy level foundation structure",
    "agenda schedule": "agenda schedule meeting topic",
    "dashboard statistic": "dashboard statistic metric kpi",
    "cube": "block module package",
    "matrice swot": "matrix swot analysis quadrant",
    "team introduction": "team person profile introduction contact",
    "funnel": "funnel pipeline conversion stage",
    "gear cogwheel": "gear process operations",
    "puzzle": "puzzle fit solution piece",
    "venn": "overlap intersection",
    "currency": "money currency price finance",
    "traffic light": "status red amber green",
    "earth globe": "global world location",
    "decision tree": "decision tree choice branch",
    "radar": "radar profile comparison",
}


def _stem(w: str) -> str:
    if w.endswith("ies") and len(w) > 4:
        return w[:-3] + "y"
    if w.endswith(("sses", "xes", "ches", "shes")):
        return w[:-2]
    return w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w


def _split(text: str) -> list[str]:
    t = re.sub(r"([a-z])([A-Z])", r"\1 \2", text or "")
    t = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", t)
    return re.findall(r"[a-z]+", t.lower())


@lru_cache(maxsize=1)
def _set_tags() -> dict:
    """{icon name: [tags]} from the Lucide and Tabler tag files, Lucide first (it is the deck default)."""
    out: dict = {}
    for f in ("tags-lucide.json", "tags-tabler.json"):
        try:
            data = json.loads((ICONS / f).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for name, t in data.items():
            tl = t.get("t", []) if isinstance(t, dict) else t
            out.setdefault(name, [str(x) for x in tl])
    return out


def _category_tags(category: str) -> list[str]:
    cat = " ".join(_stem(w) for w in _split(category))
    out: list[str] = []
    for key, val in CATEGORIES.items():
        if all(_stem(k) in cat.split() for k in key.split()):
            out += _split(val)
    return out


def tags_for(name: str, words: str = "", category: str = "") -> list[str]:
    """The tags of one icon: its name and folder words, keyword-map meanings, and the Lucide or Tabler tags of an
    icon of the same name. Sorted and capped, so the result is stable."""
    own = [_stem(w) for w in _split(name)] + [_stem(w) for w in _split(words)]
    own = [w for w in dict.fromkeys(own) if len(w) > 1]
    joined = "".join(own)
    keys = list(own) + [joined, " ".join(own)]
    found: list[str] = []
    for k in keys:
        found += _split(KEYWORDS.get(k, ""))
    st = _set_tags()
    for cand in (joined, "-".join(own), *own):
        if cand in st:
            found += [w for t in st[cand][:6] for w in _split(t)]
            break
    found += _category_tags(category)
    found += [w for w in _split(category) if w not in ("thinkcell", "think", "cell")]
    stems = [_stem(w) for w in found if len(w) > 2]
    tags = [t for t in dict.fromkeys(stems) if t not in own]
    return sorted(tags)[:MAX_TAGS]
