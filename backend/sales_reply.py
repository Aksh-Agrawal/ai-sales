import re

from .commerce import terms
from .pdf import money

CATALOG_WORDS = re.compile(
    r"\b(?:variet(?:y|ies)|types?|options?|models?|range|selection)\b"
    r"|\b(?:show|list)\b|\b(?:what|which)\b.*\b(?:have|carry|sell|offer|available)\b"
)
CATALOG_OVERVIEW = re.compile(
    r"(?:(?:hi|hello|hey) )?what (?:"
    r"(?:(?:products|items|electronics) )?(?:do you (?:sell|carry|have|offer)|can i buy)"
    r"|(?:is|are) the best (?:things?|items?|products?)(?: (?:which|that))? i can buy"
    r")(?: from you| here)?"
)
CATEGORY_AVAILABILITY = re.compile(r"(?:do you (?:have|carry|sell)) (?:(?:some|any) )?(.+)")
CATEGORY_PURCHASE = re.compile(
    r"(?:(?:hi|hello|hey) )?(?:please )?(?:i (?:want|need) (?:to buy )?|"
    r"i (?:d|would) like (?:to buy )?|i (?:am|m) looking for |can i buy )"
    r"(?:(?:a|an|some|any|the) )?(.+?)(?: please)?"
)
CATEGORY_ALIASES = {"monitors": ("display", "screen", "display monitor")}
DETAIL_WORDS = re.compile(
    r"\b(?:quotes?|quotations?|discounts?|offers|deals?|promotions?|bulk|order|stock|quantity|warranty|returns?|delivery|"
    r"specs?|specifications?|compare|difference|recommend|under|below|budget|wireless|"
    r"wired|mechanical|gaming|bluetooth|backlit|ergonomic|compatible|compatibility|supports?)\b"
    r"|\b(?:number pad|numeric keypad|how much is|how much does|for (?:my|our|an?) \w+)\b"
    r"|\b\d+\s*(?:units?|pieces?|pcs)\b"
)
NAMES_ONLY = re.compile(r"\b(?:only|just)\s+(?:the\s+)?(?:model\s+)?names?\b|\bno\s+prices?\b")
FIXED_ORDER = re.compile(
    r"\b(?:exactly|only|just)\s+(?:need\s+|want\s+|the\s+)?\d+\b|\b\d+\s+(?:units?\s+)?only\b|"
    r"\b(?:no|skip|without)\s+(?:the\s+)?(?:extras?|offers?|upsell(?:s|ing)?)\b|"
    r"\b(?:no more than|can(?:not|'t|’t) go (?:above|over)|(?:strict|hard|fixed|total|overall) budget)\b"
)

CONVERSATION_RULES = (
    "Talk like a helpful salesperson on a phone call. Answer the latest question first. Use short, plain sentences "
    "that sound natural aloud, usually two or three, and ask at most one question. Skip greetings after the opening, "
    "filler, technical IDs and tool narration. Speak in the configured language. Clarify a garbled product name or "
    "ambiguous quantity before acting. Reuse the buyer's stated use case, budget, quantity, and earlier choices. "
    "Resolve 'the second one' from the last options shown. When a buyer is browsing, ask the one missing detail "
    "that would help most: intended use, budget, quantity, or deadline. If enough is known, recommend one in-stock "
    "option and give a specific, verified reason it fits; offer one trade-off or a cheaper alternative when useful. "
    "Before naming any product or claiming the store carries a category, check the live catalog. If the buyer is "
    "too vague to search, ask what they want to buy. Never assume what this store sells from its industry. "
    "For a requested catalog list, name up to three options. If the buyer asks for names only, give just names. "
    "Answer a unit-price question with the live unit price. For a budget objection, acknowledge it and look for an "
    "in-stock option within budget. For a stock shortage, offer a smaller available quantity or a matching "
    "alternative that can fulfill the quantity. Verify features and compatibility with product tools. "
    "For quantity pricing, lead with the requested quantity and total before tax and mention any applied discount. "
    "When a pricing result says offer_will_be_spoken, leave that optional tier and any closing question to the app. "
    "When it returns a suggested_offer, present the eligible quantity, discount and separate before-tax total "
    "as an option, in the configured language. For a direct question about tiers, explain only verified rules "
    "and stock. Never imply that buying more reduces the overall spend unless the calculated totals show that. "
    "Respect exact quantities, hard budgets and refusals. Set include_offer to false when a buyer mentions a fixed "
    "quantity, a spending cap, or declines extras. Mention one optional add-on only when it fits their stated use, "
    "they have shown buying intent, and its price, stock and any claimed compatibility are verified. "
    "When the buyer shows intent, offer one next step, such as checking their quantity or preparing a quotation. "
    "Acknowledge hesitation and accept a decline without further pitching. Do not invent urgency or scarcity. "
)


def asks_catalog_overview(question):
    return bool(CATALOG_OVERVIEW.fullmatch(" ".join(re.findall(r"\w+", question.casefold()))))


def catalog_category(question, categories):
    normalized = " ".join(re.findall(r"\w+", question.casefold()))
    direct = CATEGORY_AVAILABILITY.fullmatch(normalized) or CATEGORY_PURCHASE.fullmatch(normalized)
    subject = direct[1] if direct else normalized
    if (not direct and not CATALOG_WORDS.search(normalized)) or DETAIL_WORDS.search(subject):
        return None
    words = " ".join(terms(subject))
    matches = []
    for category in categories:
        names = (" ".join(terms(category)), *CATEGORY_ALIASES.get(category.casefold(), ()))
        if any(words == name if direct else f" {name} " in f" {words} " for name in names):
            matches.append(category)
    return matches[0] if len(matches) == 1 else None


def catalog_reply(question, products, currency, follow_up="What will you use it for?"):
    options = products[:3]
    if not options:
        return "I don't have any matching models in the catalog right now."
    if NAMES_ONLY.search(question.casefold()):
        return "I have " + ", ".join(item["name"] for item in options) + "."
    labels = [f"{item['name']} at {money(item['price_paise'], currency)}" for item in options]
    listing = ", ".join(labels[:-1]) + " and " + labels[-1] if len(labels) > 1 else labels[0]
    return f"I have {listing}. {follow_up}"


def quote_offer(result, arguments, question, offered):
    items = result.get("items", [])
    if len(items) != 1 or arguments.get("include_offer") is False or FIXED_ORDER.search(question.casefold()):
        return None
    line = items[0]
    tier = line.get("next_tier")
    # A nearby bulk tier is relevant without assuming a buyer can materially increase the order.
    if not tier or tier["additional_units"] > max(1, line["quantity"] // 4):
        return None
    key = f"{line['product_id']}:{tier['quantity']}:{tier['discount_bps']}"
    if key in offered:
        return None
    whole, decimals = divmod(tier["discount_bps"], 100)
    percent = f"{whole}.{decimals:02d}".rstrip("0") if decimals else str(whole)
    return key, {
        "product_name": line["name"], "quantity": tier["quantity"],
        "additional_units": tier["additional_units"], "discount_percent": percent,
        "before_tax": tier["formatted_before_tax"],
    }


def offer_sentence(offer):
    return (f"If you can use {offer['additional_units']} more of the {offer['product_name']}, "
            f"{offer['quantity']} get {offer['discount_percent']}% off and come to {offer['before_tax']} before tax.")


def model_tool_result(tool, result, currency):
    if tool not in {"search_products", "find_alternative_products", "recommend_related_products"} or "products" not in result:
        return result
    products = [
        {
            "id": product["id"], "name": product["name"], "category": product["category"],
            "price_paise": product["price_paise"], "unit_price": money(product["price_paise"], currency),
            "available_quantity": product["quantity"], "minimum_order_quantity": product["moq"],
        }
        for product in result["products"]
    ]
    return result | {"products": products}


def clean_speech(answer):
    clean = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", answer)
    clean = re.sub(r"(?m)^\s*(?:[-*#]+|\d+\.)\s*", "", clean)
    clean = " ".join(clean.replace("**", "").replace("`", "").split())
    clean = re.sub(r"(\d)\s*%", r"\1 percent", clean)
    return re.sub(r"\bINR\s+(\d[\d,]*)(?:\.(\d{2}))?\b", spoken_rupees, clean)


def spoken_reply(answer, offer=""):
    clean = clean_speech(answer)
    if offer:
        first = re.split(r"(?<=[.!?])\s+", clean, maxsplit=1)[0]
        spoken_offer = clean_speech(offer)
        if len(clean.split()) <= 48 and len(clean) <= 460:
            return clean
        if len(first) + len(spoken_offer) + 1 <= 460:
            return f"{first} {spoken_offer}"
        return f"The requested total is on screen. {spoken_offer}"
    if len(clean.split()) <= 48 and len(clean) <= 460:
        return clean
    sentences = re.split(r"(?<=[.!?])\s+", clean)
    selected = []
    for sentence in sentences[:2]:
        if len(" ".join([*selected, sentence]).split()) > 45 or len(" ".join([*selected, sentence])) > 420:
            break
        selected.append(sentence)
    return " ".join([*selected, "I’ve put the details on screen."])


def spoken_rupees(match):
    whole = match[1]
    paise = int(match[2] or 0)
    if paise:
        return f"{whole} rupees and {paise} paise"
    return f"{whole} rupee" if whole == "1" else f"{whole} rupees"
