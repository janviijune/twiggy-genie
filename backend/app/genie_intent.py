import re
from dataclasses import dataclass, replace

from backend.app.food_rules import compatible, normalize_allergens

NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
           "seven": 7, "eight": 8, "nine": 9, "ten": 10}
NUMBER = r"(\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten)"
CUISINES = ("South Indian", "North Indian", "Chinese", "Seafood", "Street Food", "Healthy")
DESSERT_NAMES = {"gulab jamun", "rasmalai", "fruit custard", "chocolate brownie", "peanut chikki"}
BUDGET_WAIVER = re.compile(
    r"\b(?:(?:with )?(?:any|no|unlimited) budget|(?:budget|price) (?:doesn't|does not) matter|"
    r"(?:ignore|remove) (?:the |my )?budget|no price limit|without (?:a |the )?budget)\b"
)
ALLERGENS = {
    "peanut": r"peanuts?", "tree_nut": r"tree[ -]?nuts?|almonds?|cashews?|walnuts?|pistachios?", "dairy": r"dairy|milk",
    "gluten": r"gluten|wheat", "soy": r"soy|soya", "egg": r"eggs?",
    "shellfish": r"shellfish|prawns?|shrimp", "fish": r"fish", "sesame": r"sesame(?: seeds)?",
}
ALLERGY_CLAUSE = re.compile(
    r"(?:\bi(?:'m| am)\s+|^(?:and\s+)?)allergic to\s+(.+?)(?=[.!?]|[,;]?\s+(?:(?:and|but)\s+)?"
    r"(?:(?:i (?:also )?)?(?:want|would like|need)|(?:(?:can|could|would) you )?"
    r"(?:suggest|recommend|find|order|show)|what (?:can|should) i|give me|get me)\b|$)", re.I,
)


@dataclass
class Intent:
    quantity: int = 1
    query: str = ""
    restaurant: str = ""
    cuisine: str = ""
    total: int | None = None
    any_budget: bool = False
    eta: int | None = None
    spice: int | None = None
    max_spice: int | None = None
    diet: str | None = None
    allergens: tuple[str, ...] = ()
    dessert: bool = False
    light: bool = False
    browse: bool = False
    quantity_edit: bool = False
    less_spicy: bool = False
    unsafe_request: bool = False
    pairing: tuple[str, ...] = ()
    pair_names: tuple[str, ...] = ()
    protein: bool = False


def read_number(value: str) -> int:
    return int(value) if value.isdigit() else NUMBERS[value]


def normalize_chat(text: str) -> str:
    text = " ".join(text.lower().replace("’", "'").split())
    text = re.sub(r"^(?:hi|hey|hello)(?:\s+genie\b)?[,.! ]+", "", text)
    text = re.sub(r"\bwanna\b", "want to", text)
    text = re.sub(r"\b(?:foof|fodd|fod)\b", "food", text)
    text = re.sub(r"\b(?:spciy|spcy|spicey)\b", "spicy", text)
    text = re.sub(r"\b(?:somthing|somthng|someting|sumthing|smth)\b", "something", text)
    text = re.sub(r"\b(?:allerguc|allergik|alergic|allergc)\b", "allergic", text)
    text = re.sub(r"\b(?:suggesation|sugestion|suggestons)\b", "suggestions", text)
    return re.sub(r"\b(?:bdegt|budegt|buget|budgt|bugdet|bdget)\b", "budget", text)


def allergy_declaration(text: str) -> tuple[list[str], str]:
    text = normalize_chat(text)
    text = re.sub(r"\bi have (?:an? )?(?:food )?allerg(?:y|ies) to\b", "i am allergic to", text)
    text = re.sub(r"\bi have (?:an? )?([a-z][a-z -]{1,45}?) allerg(?:y|ies)\b", r"i am allergic to \1", text)
    text = re.sub(r"^([a-z][a-z -]{1,35}) allergy([.!?]|$)", r"allergic to \1\2", text)
    allergies = []
    for clause in ALLERGY_CLAUSE.finditer(text):
        clause_text = re.sub(r"[()]", ",", clause[1])
        for part in re.split(r"\s*(?:,|;|\band\b|\bor\b)\s*", clause_text):
            name = re.sub(r"^(?:both|also)\s+", "", part.strip(" ,;-"))
            if re.fullmatch(r"[a-z][a-z -]{0,55}", name):
                known = next((tag for tag, pattern in ALLERGENS.items() if re.fullmatch(pattern, name)), name)
                allergies.append(known)
    remaining = ALLERGY_CLAUSE.sub(" ", text).strip(" ,;.!?")
    remaining = re.sub(r"^(?:and|but)(?:\s+|$)", "", remaining)
    return normalize_allergens(allergies), remaining


def pairing_roles(text: str, spicy: bool, sweet: bool) -> tuple[str, ...]:
    if spicy and sweet:
        return ("spicy", "dessert")
    if re.search(r"\b(?:sour|tangy)\b", text) and (sweet or spicy):
        return ("dessert" if sweet else "spicy", "tangy")
    if "crispy" in text and "creamy" in text:
        return ("crispy", "creamy")
    if re.search(r"\b(?:snack|starter|appetizer)s?\b", text) and re.search(r"\b(?:drink|beverage)s?\b", text):
        return ("snack", "beverage")
    if re.search(r"\b(?:starter|appetizer)s?\b", text) and re.search(r"\b(?:main|dinner|meal)\b", text):
        return ("snack", "main")
    if sweet and re.search(r"\b(?:combo|combination|meal|main|lunch|dinner|with dessert)\b", text):
        return ("light" if "light" in text else "main", "dessert")
    if re.search(r"\b(?:combo|combination|pairing|pair two)\b", text):
        return ("spicy" if spicy else "light" if "light" in text else "main", "dessert" if sweet else "snack")
    return ()


def parse_intent(text: str, profile: dict) -> Intent:
    text = normalize_chat(text)
    result = Intent(any_budget=bool(BUDGET_WAIVER.search(text)))
    text = BUDGET_WAIVER.sub("", text).strip(" ,.?!")
    budget = re.search(r"(under|below|up to|within|max(?:imum)?|budget(?: of)?)\s*(?:₹\s*|rs\.?\s*)?(\d+)(?![\d\s]*min)", text)
    eta = re.search(r"\b(\d+)\s*(?:min(?:ute)?s?)\b", text)
    if budget:
        result.total = max(0, int(budget[2]) - (budget[1] in {"under", "below"}))
        result.any_budget = False
    if eta:
        result.eta = int(eta[1])
    sweets = re.sub(r"\b(?:(?:no|without|not) (?:desserts?|sweets?)|sweet and sour)\b", " ", text)
    result.dessert = bool(re.search(r"\b(?:desserts?|sweets?|something sugary)\b", sweets))
    result.light = bool(re.search(r"\b(light|healthy)\b", text))
    generic_browse = re.fullmatch(
        r"(?:what do you (?:suggest|recommend)|what (?:can|should) i (?:eat|order|get)|"
        r"any suggestions|what are your suggestions|give me (?:some )?(?:suggestions|options)|"
        r"what(?:'s| is) (?:good|popular)|i(?: am|'m) hungry)(?: (?:today|tonight|right now))?[?.!]*",
        text,
    )
    result.browse = bool(generic_browse or re.match(
        r"^(?:(?:please|can you|could you) )?(?:show|find|suggest|recommend|browse)\b", text,
    ))
    if generic_browse:
        return result
    result.less_spicy = "less spicy" in text or "milder" in text
    if re.search(r"\b(extra spicy|very spicy)\b", text):
        result.spice = 5
    elif re.search(r"\b(spicy|fiery|something hot|with a kick)\b", text) and not result.less_spicy:
        result.spice = 3
    result.pairing = pairing_roles(text, result.spice is not None, result.dessert)
    result.protein = bool(re.search(r"\b(?:high[ -]protein|protein[ -]rich|extra protein)\b", text))
    if re.search(r"\bjain\b", text):
        result.diet = "jain"
    elif re.search(r"(?<!non-)\bvegetarian\b|\bveg\b", text) and not re.search(r"\bnon[ -]?veg", text):
        result.diet = "veg"
    elif re.search(r"\beggetarian\b", text):
        result.diet = "eggetarian"
    result.allergens = tuple(
        name for name, pattern in ALLERGENS.items()
        if re.search(rf"(?:no |without |allerg(?:ic to|y to) )(?:{pattern})\b|\b(?:{pattern})[ -]free\b", text)
    )
    avoided = set(profile["allergens"]) | set(result.allergens)
    result.unsafe_request = (
        "shellfish" in avoided and bool(re.search(r"\b(prawns?|shrimp|crab|lobster)\b", text))
        or "egg" in avoided and bool(re.search(r"\begg\s+(?:fried|curry|biryani|roll)", text))
    )
    edit = re.search(rf"\b(?:make it|change it to|set it to) {NUMBER}\b", text)
    count = edit or re.search(rf"\bfor {NUMBER}\b", text) or re.search(
        rf"^(?:(?:please )?(?:order|get me|add) )?{NUMBER}\s+(?!min\b)", text
    )
    if count:
        result.quantity = max(1, read_number(count[1]))
        result.quantity_edit = edit is not None

    from_restaurant = re.search(r"\bfrom\s+([^,.!?]+)", text)
    if from_restaurant:
        result.restaurant = re.split(r"\s+(?:under|within|please|for|no|without)\b", from_restaurant[1])[0].strip()
    result.cuisine = next((name for name in CUISINES if name.lower() in text), "")
    if result.restaurant:
        return result

    cleaned = re.sub(
        r"\b(?:i(?:'m| am) (?:craving|in the mood for)|feel like(?: eating)?|(?:i )?want to eat|"
        r"(?:what|how) about|what(?:'s| is) good|with a kick|something hot|got any|"
        r"sweet tooth|sweet treats?|something sugary|after dinner|i(?:'d| would) like|"
        r"i could (?:use|go for)|rather have)\b", " ", text,
    )
    if budget:
        cleaned = cleaned.replace(budget[0], " ", 1)
    if eta:
        cleaned = cleaned.replace(eta[0], " ", 1)
    cleaned = re.sub(rf"\b(?:make it|change it to|set it to|for) {NUMBER}\b", " ", cleaned)
    cleaned = re.sub(r"\b(?:no|without|i am allergic to|allergic to)\s+(?:tree[ -]?nuts?|\w+)", " ", cleaned)
    cleaned = re.sub(r"\b(?:tree[ -]?nuts?|gluten|dairy|peanut|soy|egg)[ -]free\b", " ", cleaned)
    for cuisine in CUISINES:
        cleaned = cleaned.replace(cuisine.lower(), " ")
    cleaned = re.sub(
        r"\b(?:i|am|want|order|something|get|me|add|a|an|the|please|for|office|that|arrives|in|"
        r"jain|vegetarian|veg|eggetarian|light|healthy|extra|very|spicy|fiery|milder|less|"
        r"nice|dinner|lunch|food|meal|desserts?|sweets?|show|find|suggest|recommend|browse|"
        r"swap|replace|paneer for something|with|and|to|now|can|could|you|some|option|options|"
        r"suggestions|recommendations|dishes|restaurants|good|tasty|delicious|eat|instead|anything)\b", " ", cleaned
    )
    cleaned = re.sub(r"[^a-z\s]", " ", cleaned)
    result.query = " ".join(word.removesuffix("s") if word in {"biryanis", "dosas", "samosas"}
                            else word for word in cleaned.split() if word not in NUMBERS)
    if result.protein:
        result.query = re.sub(r"\b(?:high|protein|rich|low|budget|cheap|affordable|delicious)\b", " ", result.query).strip()
    # A broad craving invites suggestions. Explicit ordering requests still build a preview.
    casual = re.search(r"\b(?:want to eat|craving|in the mood for|feel like|what about|how about)\b", text)
    explicit_order = re.search(r"\b(?:order|add|get me)\b", text)
    sweet_craving = result.dessert and re.search(r"\bsweets?\b", sweets)
    if not explicit_order and (casual or sweet_craving or (result.spice and not result.query)):
        result.browse = True
    if result.pairing or result.protein or result.light and not result.query and not explicit_order:
        result.browse = True
    return result


def search_follow_up(text: str) -> str:
    text = normalize_chat(text).strip(" .?!")
    if re.fullmatch(r"(?:(?:show me|any|something|anything) )?(?:cheaper|more affordable)(?: options| ones| combo| pairing)?", text):
        return "cheaper"
    if re.fullmatch(r"(?:(?:show me|any|something|anything) )?(?:faster|quicker)(?: options| ones)?", text):
        return "faster"
    if BUDGET_WAIVER.fullmatch(text):
        return "any_budget"
    if re.fullmatch(r"(?:show me )?(?:more (?:options|ideas)|what else|anything else)", text):
        return "more"
    return ""


def refine_suggestions(text: str, previous: Intent) -> Intent | None:
    text = normalize_chat(text).strip(" .?!")
    budget = re.fullmatch(r"(?:(?:how about|what about|try|anything|make it) )?(under|within|up to)\s*(?:₹\s*|rs\.?\s*)?(\d+)", text)
    if budget:
        return replace(previous, total=max(0, int(budget[2]) - (budget[1] == "under")), any_budget=False, browse=True)
    budget_edit = re.fullmatch(r"(?:my )?budget(?: is| of| to)?\s*(?:₹\s*|rs\.?\s*)?(\d+)", text)
    if budget_edit:
        return replace(previous, total=int(budget_edit[1]), any_budget=False, browse=True)
    speed = re.fullmatch(r"(?:(?:how about|what about|try) )?(?:under|within)\s+(\d+)\s*(?:min(?:ute)?s?)", text)
    if speed:
        return replace(previous, eta=int(speed[1]), browse=True)
    if previous.browse and re.fullmatch(r"(?:show me |any |something |make it )?(?:milder|less spicy|not spicy)(?: options| ones)?", text):
        roles = tuple("main" if role == "spicy" else role for role in previous.pairing)
        return replace(previous, spice=None, max_spice=2, less_spicy=False, browse=True, pairing=roles)
    avoid = re.fullmatch(r"(?:(?:what about|how about|make it) )?(?:without|no) (.+)", text)
    if avoid:
        allergens = tuple(name for name, pattern in ALLERGENS.items() if re.fullmatch(pattern, avoid[1]))
        if not allergens and re.fullmatch(r"[a-z][a-z -]{1,30}", avoid[1]):
            allergens = tuple(normalize_allergens([avoid[1].removesuffix(" please")]))
        if allergens:
            return replace(previous, allergens=tuple(sorted(set(previous.allergens) | set(allergens))), browse=True)
    return None


def item_matches(dish: dict, intent: Intent, profile: dict) -> bool:
    requested = {"diet": intent.diet or "nonveg", "allergens": list(intent.allergens)}
    if not compatible(dish, requested) or not compatible(dish, profile):
        return False
    if intent.max_spice is not None and dish["spice_level"] > intent.max_spice:
        return False
    if intent.dessert and dish["name"].split(" (", 1)[0].casefold() not in DESSERT_NAMES:
        return False
    return True
