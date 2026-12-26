from itertools import product

from backend.app.genie_intent import DESSERT_NAMES

ROLE_LABELS = {
    "spicy": "Spicy dish", "dessert": "Dessert", "tangy": "Tangy side", "crispy": "Crispy snack",
    "creamy": "Creamy dish", "snack": "Snack or starter", "beverage": "Drink", "main": "Main dish",
    "light": "Lighter option", "named": "Requested dish",
}
SNACKS = {"bhel puri", "pani puri", "vada pav", "dabeli", "medu vada", "sprouts chaat", "veg manchurian"}
LIGHT = {"millet khichdi", "idli sambar", "rava upma", "quinoa salad", "sprouts chaat", "paneer tikka salad"}
TANGY = {"lemon rice", "bhel puri", "pani puri"}
CRISPY = {"medu vada", "fish fry", "masala dosa", "mysore masala dosa", "bhel puri", "vada pav"}
CREAMY = {"fruit custard", "rasmalai", "paneer butter masala", "dal makhani", "butter chicken"}


def dish_base(name: str) -> str:
    return name.split(" (", 1)[0].casefold()


def protein_ingredient(name: str) -> bool:
    return any(word in dish_base(name) for word in ("paneer", "dal", "chole", "sprouts", "chicken", "fish", "egg"))


def preparation_idea(intent, allergens=()) -> str:
    """A general idea never carries a restaurant, price or verified safety claim."""
    if "dairy" in allergens and (intent.dessert or "dessert" in intent.pairing):
        return "One preparation idea is to ask about a fruit ice made without milk, with ingredients and equipment verified first."
    if intent.spice and (intent.dessert or "dessert" in intent.pairing):
        return "One serving idea is a spicy main with a separate sweet course, so you can adjust the heat independently."
    if intent.pairing:
        return "One serving idea is to keep the two dishes separate and ask for sauces or toppings on the side."
    return "One preparation idea is to ask for a simpler base and have the restaurant check each sauce, topping, and cooking oil."


def role_match(dish: dict, role: str, spice: int | None = None, name: str = "") -> bool:
    base = dish_base(dish["name"])
    if role == "spicy":
        return dish["spice_level"] >= (spice or 3) and base not in DESSERT_NAMES
    if role == "main":
        return base not in DESSERT_NAMES and base not in SNACKS
    if role == "named":
        return base == name
    return base in {"dessert": DESSERT_NAMES, "snack": SNACKS, "light": LIGHT, "tangy": TANGY,
                    "crispy": CRISPY, "creamy": CREAMY}.get(role, ())


def role_reason(dish: dict, role: str) -> str:
    if role == "spicy":
        return f"Listed heat level {dish['spice_level']}/5."
    if role == "dessert":
        return "A sweet course to pair with the other item."
    if role in {"tangy", "crispy", "creamy", "light"}:
        return "Suggested by the dish style. Preparation can vary by restaurant."
    return "A separate menu item to enjoy with the other course."


def find_pairings(choices, intent, remaining, *, fixed=None, replace_slot=None, wanted="", exclude=(), rank=""):
    """Match two roles against actual item variants, with the budget applied to the sum."""
    pools = []
    def sort_key(item):
        return (item["eta_minutes"], item["price"]) if rank == "faster" else (item["price"], item["eta_minutes"])

    for slot, role in enumerate(intent.pairing):
        name = intent.pair_names[slot] if slot < len(intent.pair_names) else ""
        eligible = {}
        for dish, restaurant in choices:
            base = dish_base(dish["name"])
            if slot == 0 and intent.cuisine and restaurant["cuisine"].casefold() != intent.cuisine.casefold():
                continue
            if fixed and slot != replace_slot and dish["id"] != fixed[slot]["dish_id"]:
                continue
            if fixed and slot == replace_slot and (base == dish_base(fixed[slot]["name"]) or wanted and wanted not in base):
                continue
            if not role_match(dish, role, intent.spice, name):
                continue
            old = eligible.get(base)
            if old is None or sort_key(dish) < sort_key(old[0]):
                eligible[base] = (dish, restaurant)
        pools.append(eligible.values())
    pairs = []
    for left, right in product(*pools):
        first, second = left[0], right[0]
        key = f"{first['id']}:{second['id']}"
        total = (first["price"] + second["price"]) * intent.quantity
        if dish_base(first["name"]) == dish_base(second["name"]) or key in exclude:
            continue
        if remaining is None or total <= remaining:
            pairs.append((key, left, right, total, max(first["eta_minutes"], second["eta_minutes"])))
    pairs.sort(key=lambda pair: (pair[4], pair[3]) if rank == "faster" else (pair[3], pair[4]))
    # Show a different main or dessert where the catalog permits it.
    selected = []
    used = set()
    for pair in pairs:
        names = {dish_base(pair[1][0]["name"]), dish_base(pair[2][0]["name"])}
        if not selected or not names <= used:
            selected.append(pair)
            used.update(names)
        if len(selected) == 3:
            return selected
    return (selected + [pair for pair in pairs if pair not in selected])[:3]
