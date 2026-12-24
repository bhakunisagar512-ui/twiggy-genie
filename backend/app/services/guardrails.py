"""Deterministic dietary / allergen safety. This is the ONLY place these rules live;
REST, MCP tools and the agent all go through it. Unknown/ambiguous data => blocked."""
from dataclasses import dataclass
import re

DIETS = ("veg", "nonveg", "jain", "eggetarian")
KNOWN_ALLERGENS = ("dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish")

_ALIASES = {
    "peanuts": "peanut", "groundnut": "peanut", "groundnuts": "peanut",
    "treenut": "tree_nut", "treenuts": "tree_nut", "tree nut": "tree_nut", "tree nuts": "tree_nut",
    "tree_nuts": "tree_nut", "nuts": "tree_nut", "nut": "tree_nut",
    "milk": "dairy", "lactose": "dairy", "eggs": "egg", "wheat": "gluten",
    "shrimp": "shellfish", "prawn": "shellfish", "prawns": "shellfish", "seafood": "shellfish",
    "shellfish": "shellfish", "soya": "soy", "soybean": "soy",
}
_DIET_ALIASES = {"vegetarian": "veg", "non-veg": "nonveg", "non_veg": "nonveg", "non-vegetarian": "nonveg",
                 "nonvegetarian": "nonveg", "egg": "eggetarian", "eggitarian": "eggetarian"}

# Name-based second line of defence (the dataset has no ingredient lists).
_NAME_KEYWORDS = {
    "peanut": ("peanut", "groundnut"),
    "shellfish": ("prawn", "shrimp", "crab", "lobster", "squid", "shellfish"),
    "egg": ("egg", "omelette", "omelet"),
    "soy": ("soy", "tofu", "schezwan", "manchurian"),
    "tree_nut": ("almond", "cashew", "pista", "walnut", "badam", "kaju"),
    "dairy": ("paneer", "cheese", "ghee", "curd", "raita", "lassi", "milk", "cream", "butter",
              "kheer", "rasmalai", "malai", "kulfi", "custard", "rabdi", "yogurt", "yoghurt"),
    "gluten": ("naan", "roti", "paratha", "bread", "pasta", "noodle", "wheat", "kulcha", "pav", "puri",
               "upma", "semolina", "rava", "maida"),
}
_MEAT = ("chicken", "mutton", "lamb", "fish", "prawn", "crab", "shrimp", "keema", "beef", "pork", "seafood")


def normalize_diet(d: str | None) -> str:
    d = (d or "").strip().lower()
    return _DIET_ALIASES.get(d, d)


def normalize_allergens(items) -> list[str]:
    out: list[str] = []
    for a in items or []:
        k = str(a).strip().lower().replace("-", "_")
        k = _ALIASES.get(k, _ALIASES.get(k.replace("_", " "), k))
        if k and k not in out:
            out.append(k)
    return out


@dataclass(frozen=True)
class Verdict:
    ok: bool
    code: str | None = None
    reason: str | None = None


OK = Verdict(True)


def _has(name: str, words) -> bool:
    return any(re.search(r"\b" + re.escape(w), name) for w in words)


def check_dish(diet: str, allergens: list[str], dish) -> Verdict:
    """dish: object with name, veg_type, jain_friendly, allergens."""
    diet = normalize_diet(diet)
    name = (dish.name or "").lower()
    vt = dish.veg_type
    if diet not in DIETS:
        return Verdict(False, "DIET_UNKNOWN", f"Unknown diet profile '{diet}'")
    if vt not in ("veg", "egg", "nonveg"):
        return Verdict(False, "DIET_UNVERIFIABLE", "Dish diet classification missing")
    if diet == "veg" and vt != "veg":
        return Verdict(False, "DIET_VIOLATION", f"{dish.name} is not vegetarian ({vt})")
    if diet == "jain" and not (vt == "veg" and dish.jain_friendly):
        return Verdict(False, "DIET_VIOLATION", f"{dish.name} is not Jain-friendly")
    if diet == "eggetarian" and vt == "nonveg":
        return Verdict(False, "DIET_VIOLATION", f"{dish.name} contains meat")
    if diet != "nonveg" and _has(name, _MEAT):
        return Verdict(False, "DIET_AMBIGUOUS", f"{dish.name}: name suggests meat; blocked for safety")
    if diet in ("veg", "jain") and _has(name, ("egg", "omelette", "omelet")):
        return Verdict(False, "DIET_AMBIGUOUS", f"{dish.name}: name suggests egg; blocked for safety")
    allergens = normalize_allergens(allergens)
    if allergens:
        tags = dish.allergens
        if tags is None or not isinstance(tags, list):
            return Verdict(False, "ALLERGEN_UNVERIFIABLE", f"Allergen data missing for {dish.name}")
        tags = set(normalize_allergens(tags))
        if vt == "egg":
            tags.add("egg")
        for a in allergens:
            if a not in KNOWN_ALLERGENS:
                return Verdict(False, "ALLERGEN_UNVERIFIABLE", f"Cannot verify allergen '{a}' for {dish.name}")
            if a in tags:
                return Verdict(False, "ALLERGEN_BLOCKED", f"{dish.name} contains {a}")
            if _has(name, _NAME_KEYWORDS.get(a, ())):
                return Verdict(False, "ALLERGEN_BLOCKED", f"{dish.name} may contain {a} (name match)")
    return OK
