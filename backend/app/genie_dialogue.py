import re

from backend.app.genie_intent import ALLERGENS, normalize_chat


def allergy_help(text: str, allergens: list[str]) -> str | None:
    """Answer a restaurant-safety question without making a safety determination."""
    text = normalize_chat(text)
    if "lactose intolerance" in text and re.search(r"\b(?:milk|dairy) allerg", text):
        return ("A milk allergy involves the immune system reacting to milk proteins. Lactose intolerance "
                "is difficulty digesting lactose, the sugar in milk. Lactose-free milk can still contain milk "
                "proteins. If you’re avoiding milk because of an allergy, ask the restaurant about milk "
                "ingredients and shared equipment.")
    if "dairy" in allergens and re.search(r"\b(?:substitute|replace|alternative|instead of)\b", text) and re.search(
        r"\b(?:milk|butter|cream|dairy)\b", text,
    ):
        return ("If the milk is there just to add liquid, water or a broth with verified ingredients may work in a "
                "savory recipe. A creamy sauce or baked dessert needs a different approach. Check the substitute’s "
                "label for milk ingredients and cross-contact. What are you making?")
    if not allergens or not re.search(
        r"\b(?:what|how) (?:should|can|do) i (?:ask|tell|check|verify)|"
        r"\b(?:what should i watch for|where can it hide|are (?:any of )?these safe|is (?:that|this) safe)\b",
        text,
    ):
        return None
    names = ", ".join("milk and dairy" if name == "dairy" else name.replace("_", " ") for name in allergens)
    dairy = " With a milk allergy, ask specifically about butter, ghee, cream, curd, paneer and whey." if "dairy" in allergens else ""
    return (f"I’d ask the restaurant about the exact dish you picked. You can send this:\n\n"
            f"“I have an allergy to {names}. Could you check the full ingredients, including sauces and toppings, "
            f"and tell me whether it shares cooking oil, utensils or a cooking surface with those ingredients?”\n\n"
            f"If they can’t confirm the details, I’d choose a different option.{dairy} "
            "I can narrow down the menu by price or spice while you check.")


def is_general_food_question(text: str) -> bool:
    text = normalize_chat(text)
    if re.search(r"\b(?:my order|my cart|this restaurant|checkout|opening hours|delivery|in the catalog|price|expensive|cost)\b", text):
        return False
    return bool(re.match(r"(?:why (?:does|do|is)|how (?:do i|to)|any tips for|what can i (?:substitute|serve|make)|"
                         r"what makes|what(?:'s| is) the difference between)\b", text))


def is_small_talk(text: str) -> bool:
    return bool(re.fullmatch(r"(?:how are you(?: doing)?|how's it going|who are you|what's your name|"
                             r"are you (?:a )?(?:bot|real|ai)|tell me a (?:food )?joke)[.?! ]*", normalize_chat(text)))


def safe_conversational_text(value: str, *, opening=False, allergies=()) -> bool:
    """Keep model prose away from checkout, inventory and safety decisions."""
    if not value or len(value) > (200 if opening else 850):
        return False
    if re.search(r"\b(?:guarantee\w*|allergen[ -]?free|allergy[ -]?safe|cross[ -]?contact|"
                 r"safe (?:for|to eat)|worry[ -]?free|risk[ -]?free|i (?:placed|added|ordered|charged)|your order (?:is|was)|"
                 r"(?:is|in) stock|available now)\b|₹", value, re.I):
        return False
    if opening and (re.search(r"[\d\n?]", value) or re.search(
        r"\b(?:contains?|ingredients?|verified|confirmed|try|order|serve|no (?:risk|allergens?|dairy))\b", value, re.I,
    )):
        return False
    patterns = {**ALLERGENS, "dairy": r"milk|dairy|cream|butter|ghee|whey|casein|yogurt|cheese|curd|paneer"}
    if any(re.search(rf"\b(?:{patterns.get(name, re.escape(name.replace('_', ' ')))})\b", value, re.I) for name in allergies):
        return False
    return True
