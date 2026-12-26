import re

ALLOWED_DISH_TYPES = {
    "veg": {"veg"},
    "jain": {"veg"},
    "eggetarian": {"veg", "egg"},
    "nonveg": {"veg", "egg", "nonveg"},
}
ALLERGEN_ALIASES = {
    "eggs": "egg",
    "milk": "dairy",
    "nut": "nuts",
    "peanuts": "peanut",
    "shell_fish": "shellfish",
    "soya": "soy",
    "tree_nuts": "tree_nut",
    "almond": "tree_nut", "almonds": "tree_nut", "cashew": "tree_nut", "cashews": "tree_nut",
    "walnut": "tree_nut", "walnuts": "tree_nut", "pistachio": "tree_nut", "pistachios": "tree_nut",
    "wheat": "gluten", "sesame_seeds": "sesame", "prawns": "shellfish", "shrimp": "shellfish",
}
CATALOG_ALLERGENS = {"dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"}
ALLERGY_NOTE = ("Checks use listed tags and identifiable ingredients. Ask the restaurant about sauces, "
                "garnishes, cooking oils and shared equipment before ordering. Cross-contact is unverified.")


def untracked_allergens(allergens: list[str]) -> set[str]:
    return set(normalize_allergens(allergens)) - CATALOG_ALLERGENS - {"nuts"}


def normalize_allergens(allergens: list[str]) -> list[str]:
    names = {re.sub(r"[\s_-]+", "_", value.strip().lower()) for value in allergens}
    return sorted({ALLERGEN_ALIASES.get(name, name) for name in names})


def compatible(dish: dict, customer: dict) -> bool:
    if dish["veg_type"] not in ALLOWED_DISH_TYPES[customer["diet"]]:
        return False
    if customer["diet"] == "jain" and not dish["jain_friendly"]:
        return False

    allergens = set(normalize_allergens(dish["allergens"]))
    # A named ingredient can rule a dish out, while its absence proves nothing.
    name = dish.get("name", "").casefold()
    obvious = {
        "dairy": r"\b(?:paneer|butter|rasmalai|custard)\b", "egg": r"\begg\b",
        "peanut": r"\bpeanuts?\b", "shellfish": r"\b(?:prawn|shrimp|crab)\b",
    }
    allergens.update(tag for tag, pattern in obvious.items() if re.search(pattern, name))
    if dish["veg_type"] == "egg":
        allergens.add("egg")
    avoided = set(normalize_allergens(customer["allergens"]))
    if "nuts" in avoided:
        avoided.update(("peanut", "tree_nut"))
    return not untracked_allergens(avoided) and allergens.isdisjoint(avoided)
