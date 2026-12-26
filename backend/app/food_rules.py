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
}


def normalize_allergens(allergens: list[str]) -> list[str]:
    names = {re.sub(r"[\s_-]+", "_", value.strip().lower()) for value in allergens}
    return sorted({ALLERGEN_ALIASES.get(name, name) for name in names})


def compatible(dish: dict, customer: dict) -> bool:
    if dish["veg_type"] not in ALLOWED_DISH_TYPES[customer["diet"]]:
        return False
    if customer["diet"] == "jain" and not dish["jain_friendly"]:
        return False

    allergens = set(dish["allergens"])
    if dish["veg_type"] == "egg":
        allergens.add("egg")
    avoided = set(normalize_allergens(customer["allergens"]))
    if "nuts" in avoided:
        avoided.update(("peanut", "tree_nut"))
    return allergens.isdisjoint(avoided)
