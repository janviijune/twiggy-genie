import re

from backend.app.database import database_session
from backend.app.food_rules import compatible
from backend.app.genie_intent import item_matches, parse_intent
from backend.app.restaurant_search import CITY_CENTERS, travel_minutes

QUESTION = re.compile(
    r"^(?:what|which|where|when|how|is|are|does|do|can i (?:see|eat|have)|(?:can|could|would) you (?:tell|compare|check|let me know)|"
    r"tell me about|compare|list|show me the menu|and (?:the |what about )?)\b", re.I,
)


def is_catalog_question(text: str) -> bool:
    if re.search(r"\b(?:my cart|my order|track|cancel|checkout|preview|confirm)\b", text, re.I):
        return False
    if re.search(r"\b(?:recommend|suggest|what (?:should i|can i) (?:eat|order|get))\b", text, re.I):
        return False
    if re.match(r"(?:what(?:['’]s| is) (?:good|popular)|(?:how|what) about)\b", text, re.I):
        return False
    if re.fullmatch(r"(?:what else|anything else)[.?! ]*", text, re.I):
        return False
    return bool(QUESTION.search(text))


def catalog_terms(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", text.casefold()))


def catalog_names(rows: list[dict], text: str, key: str) -> list[str]:
    phrases = {catalog_terms(row[key].split(" (", 1)[0]): row[key].split(" (", 1)[0] for row in rows}
    matches = []
    for words in sorted(phrases, key=len, reverse=True):
        match = re.search(rf"\b{re.escape(words)}\b", text)
        if match:
            matches.append((match.start(), phrases[words]))
            text = text[:match.start()] + " " * len(words) + text[match.end():]
    return [name for _, name in sorted(matches)]


def catalog_vocabulary(city: str) -> dict:
    with database_session() as database:
        rows = database.execute(
            "SELECT DISTINCT split_part(d.name, ' (', 1) AS dish, r.cuisine "
            "FROM dishes d JOIN restaurants r ON r.id = d.restaurant_id WHERE r.city = %s",
            (city,),
        ).fetchall()
    return {"dishes": sorted({row["dish"] for row in rows}), "cuisines": sorted({row["cuisine"] for row in rows})}


def suggested_dish_answer(text: str, profile: dict, cards: list[dict], topic: dict) -> tuple[str, dict] | None:
    question = catalog_terms(text)
    if not cards or not QUESTION.search(question):
        return None
    if re.fullmatch(r"(?:which (?:one|dish|option) (?:should i (?:pick|choose|get|go for)|would you (?:pick|choose|recommend))|"
                    r"what would you (?:pick|choose|get))", question):
        pick = cards[0]
        answer = (f"I’d start by checking {pick['name']} from {pick['restaurant_name']}. It’s ₹{pick['price']:,} "
                  f"with an estimated delivery of {pick['eta_minutes']} minutes.")
        if profile["allergens"]:
            answer += " Ask the restaurant to confirm ingredients and cross-contact before ordering."
        return (answer + " If price or speed matters more, I can compare the picks on either.",
                {"dish_id": pick["dish_id"], "city": profile["city"]})
    if re.search(r"\b(?:of (?:these|those|them)|among (?:these|those|them)|these options)\b", question):
        if re.search(r"\b(?:fastest|quickest|faster|sooner)\b", question):
            pick = min(cards, key=lambda dish: dish["eta_minutes"])
            return (f"Of those picks, {pick['name']} from {pick['restaurant_name']} has the shortest "
                    f"estimated delivery time at {pick['eta_minutes']} minutes.", {"dish_id": pick["dish_id"], "city": profile["city"]})
        if re.search(r"\b(?:cheapest|cheaper|lowest price|least expensive)\b", question):
            pick = min(cards, key=lambda dish: dish["price"])
            return (f"Of those picks, {pick['name']} from {pick['restaurant_name']} has the lowest "
                    f"price at ₹{pick['price']:,}.", {"dish_id": pick["dish_id"], "city": profile["city"]})
    reference = re.search(r"\b(?:the )?(first|second|third|last) (?:one|pick|dish|option)\b", question)
    if reference:
        index = {"first": 0, "second": 1, "third": 2, "last": len(cards) - 1}[reference[1]]
        if index < len(cards):
            return catalog_answer(f"{text} {cards[index]['dish_id']}", profile, {})
    if not (topic.get("dish_id") or topic.get("dishes")) and re.fullmatch(r"(?:and )?(?:the )?allergens", question):
        identifiers = " ".join(card["dish_id"] for card in cards)
        return catalog_answer(f"{text} {identifiers}", profile, {})
    return None


def catalog_answer(text: str, profile: dict, topic: dict, hint: str = "") -> tuple[str, dict]:
    question = catalog_terms(text)
    explicit_city = next((city for city in CITY_CENTERS if re.search(rf"\b{city.casefold()}\b", question)), None)
    across_cities = any(phrase in question for phrase in ("all cities", "across cities", "whole catalog"))
    city = None if across_cities else explicit_city or topic.get("city") or profile["city"]
    with database_session() as database:
        restaurants = database.execute(
            "SELECT id, name, city, cuisine, is_open, open_hours, rating, lat, lng FROM restaurants ORDER BY name"
        ).fetchall()
        if re.search(r"\b(?:cities|city|locations)\b", question) and re.search(r"\b(?:which|list|support|cover)\b", question):
            cities = ", ".join(sorted({row["city"] for row in restaurants}))
            return f"Twiggy’s catalog covers {cities}.", topic
        if re.search(r"\bhow many (?:restaurants|dishes|menu items)\b", question):
            places = [row for row in restaurants if not explicit_city or row["city"] == explicit_city]
            scope = explicit_city or "the catalog"
            count = database.execute(
                "SELECT count(*) AS count FROM dishes WHERE restaurant_id = ANY(%s)",
                ([row["id"] for row in places],),
            ).fetchone()["count"]
            return f"I can see {len(places):,} restaurants and {count:,} menu entries in {scope}.", topic

        names = catalog_names(restaurants, question, "name")
        identifier = re.search(r"\br\d{3}\b", question)
        if not names and identifier:
            names = [row["name"] for row in restaurants if row["id"].casefold() == identifier[0]]
        if not names and re.search(r"\b(?:it|there|that place|that restaurant)\b", question):
            names = topic.get("restaurants", [])
        selected = [row for row in restaurants if row["name"] in names] if names else [
            row for row in restaurants if city is None or row["city"] == city
        ]
        if names and re.search(r"\b(?:open|closed|hours|rating|address)\b", question):
            facts = []
            for row in selected:
                status = "open" if row["is_open"] else "closed"
                facts.append(f"{row['name']} in {row['city']} is marked {status}. Listed hours are {row['open_hours']}, with a {row['rating']}/5 rating.")
            if "address" in question:
                facts.append("The catalog lists coordinates but no street address for restaurants.")
            return "\n".join(facts), {"restaurants": names, "city": selected[0]["city"]}
        dishes = database.execute(
            "SELECT id, restaurant_id, name, price, allergens, veg_type, jain_friendly, spice_level, prep_minutes, rating "
            "FROM dishes WHERE restaurant_id = ANY(%s) ORDER BY price, id",
            ([row["id"] for row in selected],),
        ).fetchall()

    if re.search(r"\b(?:calories|calorie|nutrition|nutritional|protein|ingredients|recipe|healthy|healthiest|what s in|what is in)\b", question):
        return "The catalog shares dish names, prices, spice levels, diet tags and listed allergens. It doesn’t include nutrition, recipes or full ingredient lists.", topic
    dish_names = catalog_names(dishes, question, "name")
    dish_ids = re.findall(r"\bd\d{4}\b", question)
    if not dish_names and hint:
        dish_names = catalog_names(dishes, catalog_terms(hint), "name")
    if not dish_names:
        category = re.search(r"\b(dosa|biryani|noodles|upma|sambar|puri|manchurian|thali)\b", question)
        if category:
            dish_names = sorted({row["name"].split(" (", 1)[0] for row in dishes
                                 if re.search(rf"\b{category[1]}\b", catalog_terms(row["name"]))})
    if not dish_names and not dish_ids and re.search(r"\b(?:it|they|that|those|and)\b", question):
        if topic.get("dish_id"):
            dish_ids = [topic["dish_id"].casefold()]
        dish_names = topic.get("dishes", [])

    intent = parse_intent(text, profile)
    broad_menu = not (dish_names or dish_ids or names) and bool(
        intent.cuisine or intent.dessert or re.search(r"\b(?:dishes|meals|food|options|cheapest|quickest)\b", question)
    )
    if not (dish_names or dish_ids or names or broad_menu):
        open_places = [row for row in selected if row["is_open"]]
        if re.search(r"\bcuisines?\b", question):
            cuisines = ", ".join(sorted({row["cuisine"] for row in open_places}))
            return f"Open restaurants in {city or 'the catalog'} cover {cuisines}.", {"city": city}
        if re.search(r"\brestaurants\b", question):
            samples = sorted(open_places, key=lambda row: -row["rating"])[:4]
            examples = ", ".join(f"{row['name']} ({row['rating']}/5)" for row in samples)
            return f"There are {len(open_places)} restaurants marked open in {city or 'the catalog'}. Top-rated examples: {examples}.", {"city": city}
        return f"Which dish or restaurant in {city or 'the catalog'} should I look up?", {"city": city}

    places = {row["id"]: row for row in selected}
    if dish_ids:
        matches = [row for row in dishes if row["id"].casefold() in dish_ids]
    elif dish_names:
        matches = [row for row in dishes if row["name"].split(" (", 1)[0] in dish_names]
    else:
        matches = dishes
    if not names:
        matches = [row for row in matches if places[row["restaurant_id"]]["is_open"]]
    if broad_menu or intent.allergens or intent.spice:
        matches = [row for row in matches if item_matches(row, intent, profile)
                   and (intent.spice is None or row["spice_level"] >= intent.spice)]
    if broad_menu and intent.cuisine:
        matches = [row for row in matches if places[row["restaurant_id"]]["cuisine"] == intent.cuisine]
    budget = re.search(r"\b(under|below|within|up to) (?:(?:rs|rupees) )?(\d+)", question)
    if budget:
        cap = int(budget[2]) - (budget[1] in {"under", "below"})
        matches = [row for row in matches if row["price"] <= cap]
    if intent.eta is not None and city == profile["city"]:
        matches = [row for row in matches if row["prep_minutes"] + travel_minutes(places[row["restaurant_id"]], profile) <= intent.eta]
    if not matches:
        return f"I couldn’t find a matching menu entry in {city or 'the catalog'}. What dish or city should I check?", {"city": city}

    facts = []
    seen = set()
    allergens_question = re.search(r"\b(?:allergy|allergies|allergens?|peanuts?|dairy|milk|gluten|soy|shellfish|safe|nuts?|eggs?|contains?|can i (?:eat|have))\b", question)
    diet_question = re.search(r"\b(?:veg|vegetarian|nonveg|non vegetarian|vegan|jain|eggetarian|diet)\b", question)
    eta_question = re.search(r"\b(?:eta|fast|fastest|soon|long|delivery|minutes)\b", question)
    if eta_question and city == profile["city"]:
        matches.sort(key=lambda row: row["prep_minutes"] + travel_minutes(places[row["restaurant_id"]], profile))
    for dish in matches:
        name = dish["name"].split(" (", 1)[0]
        if name in seen and not dish_ids:
            continue
        seen.add(name)
        restaurant = places[dish["restaurant_id"]]
        fact = f"{dish['name']} at {restaurant['name']} ({restaurant['city']}): ₹{dish['price']:,}, spice {dish['spice_level']}/5"
        if eta_question and restaurant["city"] == profile["city"] and restaurant["is_open"]:
            fact += f", about {dish['prep_minutes'] + travel_minutes(restaurant, profile)} min delivery"
        elif eta_question:
            fact += f", {dish['prep_minutes']} min prep"
        if not restaurant["is_open"]:
            fact += ", restaurant marked closed"
        if allergens_question:
            fact += ". Listed allergen tags: " + (", ".join(dish["allergens"]) or "none listed")
        if diet_question:
            fact += f". Diet tag: {dish['veg_type']}. Jain-friendly: {'yes' if dish['jain_friendly'] else 'no'}"
        fact += "."
        if not compatible(dish, profile):
            fact += " This entry doesn’t fit your saved preferences."
        facts.append(fact)
        if len(facts) == 4:
            break
    if allergens_question:
        facts.append("Allergen tags can vary by restaurant. The catalog doesn’t include cross-contact information.")
    topic = {"dishes": dish_names or sorted(seen), "restaurants": names, "city": city}
    if len(dish_ids) == 1:
        topic = {"dish_id": dish_ids[0], "city": city}
    return "Here’s what I found in the catalog:\n\n" + "\n\n".join(facts), topic
