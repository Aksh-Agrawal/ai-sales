import re
from collections import Counter
from datetime import date, timedelta
from uuid import uuid4

from sqlalchemy import func, or_, select

from .db import now, row
from .models import (
    BusinessSettings, Category, Customer, DiscountRule, InventoryMovement, Lead,
    Order, Product, Quotation, QuotationItem,
)
from .schemas import SettingsInput

DEFAULT_SETTINGS = SettingsInput().model_dump()


class BusinessError(Exception):
    def __init__(self, message, status=400, details=None):
        super().__init__(message)
        self.status = status
        self.details = details


def require(db, model, key):
    record = db.get(model, key, populate_existing=True)
    if record is None:
        raise BusinessError(f"{model.__name__} {key} was not found", 404)
    return record


def settings(db):
    # Defaults cover settings added after this database was created.
    return DEFAULT_SETTINGS | require(db, BusinessSettings, 1).config


def product_data(db, product):
    data = row(product)
    data["category"] = require(db, Category, product.category_id).name
    return data


def product_record(db, product_id):
    product = require(db, Product, product_id)
    if not product.active:
        raise BusinessError("This product is archived", 409)
    return product


def write_product(db, values, product=None, reason="Catalog edit"):
    require(db, Category, values["category_id"])
    conflict = db.scalar(select(Product).where(Product.sku == values["sku"]))
    if conflict and (product is None or product.id != conflict.id):
        raise BusinessError("This SKU already exists", 409)
    if product is None:
        product = Product(**values)
        db.add(product)
        db.flush()
        previous = (0, 0)
    else:
        previous = (product.quantity, product.price_paise)
        for key, value in values.items():
            setattr(product, key, value)
    if previous != (product.quantity, product.price_paise):
        db.add(InventoryMovement(
            product_id=product.id, previous=previous[0], previous_price_paise=previous[1],
            quantity=product.quantity, price_paise=product.price_paise, reason=reason,
        ))
    db.flush()
    return product_data(db, product)


def terms(text):
    return [
        word.removesuffix("s") if len(word) > 3 else word
        for word in re.findall(r"[\w]+", text.casefold())
        if word not in {"the", "for", "and", "with", "need", "want", "buy", "some"}
    ]


def search_products(db, query, category=None, budget_paise=None, quantity=None, exclude=None):
    statement = select(Product, Category.name).join(Category).where(Product.active.is_(True))
    if category:
        statement = statement.where(func.lower(Category.name) == category.lower())
    if budget_paise is not None:
        statement = statement.where(Product.price_paise <= budget_paise)
    if exclude is not None:
        statement = statement.where(Product.id != exclude)
    words = terms(query)
    matches = []
    for product, label in db.execute(statement):
        if quantity is not None and (product.quantity < quantity or product.moq > quantity):
            continue
        name = " ".join(terms(product.name))
        searchable = set(terms(f"{product.name} {product.sku} {product.brand} {label} {product.specs}"))
        matched = sum(word in searchable for word in words)
        if words and not matched:
            continue
        exact = bool(words and name == " ".join(words))
        score = (100 if exact else 0) + 10 * matched + 3 * sum(word in name.split() for word in words)
        matches.append((score, product.quantity > 0, product, label))
    matches.sort(key=lambda match: (-match[0], -match[1], match[2].price_paise, match[2].id))
    return {
        "products": [row(p) | {"category": label} for _, _, p, label in matches[:8]],
        "match_count": len(matches),
    }


def save_rule(db, values, existing=None):
    if values["discount_bps"] > settings(db)["max_discount_bps"]:
        raise BusinessError("Discount exceeds the business limit")
    if values["category_id"]:
        require(db, Category, values["category_id"])
    if values["product_id"]:
        require(db, Product, values["product_id"])
    if values["active"]:
        same_scope = select(DiscountRule).where(
            DiscountRule.category_id == values["category_id"], DiscountRule.product_id == values["product_id"],
            DiscountRule.active.is_(True),
        )
        for rule in db.scalars(same_scope):
            if existing and rule.id == existing.id:
                continue
            quantities_overlap = (rule.max_quantity or 10**12) >= values["min_quantity"] and (values["max_quantity"] or 10**12) >= rule.min_quantity
            dates_overlap = (rule.ends_on or "9999-12-31") >= (values["starts_on"] or "") and (values["ends_on"] or "9999-12-31") >= (rule.starts_on or "")
            if quantities_overlap and dates_overlap:
                raise BusinessError(f"Tier overlaps active rule #{rule.id} in this scope", 409)
    if existing is None:
        existing = DiscountRule(**values)
        db.add(existing)
    else:
        for key, val in values.items():
            setattr(existing, key, val)
    db.flush()
    return row(existing)


def applicable_rules(db, product):
    today = date.today().isoformat()
    statement = select(DiscountRule).where(
        DiscountRule.active.is_(True),
        or_(DiscountRule.starts_on.is_(None), DiscountRule.starts_on <= today),
        or_(DiscountRule.ends_on.is_(None), DiscountRule.ends_on >= today),
        or_(DiscountRule.product_id == product.id, DiscountRule.category_id == product.category_id,
            (DiscountRule.product_id.is_(None) & DiscountRule.category_id.is_(None))),
    )
    return sorted(db.scalars(statement), key=lambda r: (not bool(r.product_id), not bool(r.category_id), r.min_quantity))


def discount_for(rules, quantity, config):
    matches = [r for r in rules if r.min_quantity <= quantity and (r.max_quantity is None or quantity <= r.max_quantity)]
    if not config["stack_discounts"]:
        matches = matches[:1]
    percent = min(sum(r.discount_bps for r in matches), config["max_discount_bps"])
    return percent, matches


def rate(amount, bps):
    return (amount * bps + 5000) // 10000


def price_line(product, quantity, rules, config, special_bps=None):
    bps, matches = discount_for(rules, quantity, config) if special_bps is None else (special_bps, [])
    tiers = set()
    for rule in rules:
        tiers.add(rule.min_quantity)
        if rule.max_quantity is not None:
            tiers.add(rule.max_quantity + 1)
    eligible = sorted(n for n in tiers if quantity < n <= product.quantity and n >= product.moq)
    next_tier = None
    for threshold in eligible if special_bps is None else []:
        next_bps, next_rules = discount_for(rules, threshold, config)
        if next_bps > bps:
            gross = threshold * product.price_paise
            next_tier = {
                "quantity": threshold, "additional_units": threshold - quantity, "discount_bps": next_bps,
                "before_tax_paise": gross - rate(gross, next_bps), "rule_ids": [r.id for r in next_rules],
            }
            break
    subtotal = product.price_paise * quantity
    discount = rate(subtotal, bps)
    net = subtotal - discount
    tax = rate(net, product.gst_bps)
    return {
        "product_id": product.id, "name": product.name, "sku": product.sku,
        "available_quantity": product.quantity, "quantity": quantity, "unit_price_paise": product.price_paise,
        "subtotal_paise": subtotal, "discount_bps": bps, "discount_paise": discount,
        "rule_ids": [r.id for r in matches], "rules": [row(r) for r in matches], "before_tax_paise": net,
        "tax_bps": product.gst_bps, "tax_paise": tax, "total_paise": net + tax, "next_tier": next_tier,
        "special": special_bps is not None,
    }


def calculate(db, items, special=None):
    """Price items at current terms. `special` maps product IDs to discounts the owner approved by hand."""
    quantities = Counter()
    for item in items:
        quantities[item.product_id] += item.quantity
    config = settings(db)
    lines = []
    for product_id, quantity in sorted(quantities.items()):
        product = product_record(db, product_id)
        if quantity > product.quantity or quantity < product.moq:
            raise BusinessError(
                f"{product.name} has {product.quantity} available and a minimum order of {product.moq}",
                409, {"product_id": product_id, "available_quantity": product.quantity, "requested_quantity": quantity,
                      "moq": product.moq, "unit_price_paise": product.price_paise},
            )
        lines.append(price_line(product, quantity, applicable_rules(db, product), config, (special or {}).get(product_id)))
    totals = {
        field: sum(line[field] for line in lines)
        for field in ("subtotal_paise", "discount_paise", "before_tax_paise", "tax_paise", "total_paise")
    }
    return {"items": lines, "currency": config["currency"], **totals}


def quote_record(db, quote):
    data = row(quote)
    if quote.status not in {"Accepted", "Rejected", "Expired"} and quote.expires_at <= now():
        data["status"] = "Expired"
    data.pop("request_key")
    data["order_id"] = db.scalar(select(Order.id).where(Order.quotation_id == quote.id))
    data["items"] = list(db.scalars(
        select(QuotationItem.snapshot).where(QuotationItem.quotation_id == quote.id).order_by(QuotationItem.id)
    ))
    return data


def write_quote(db, customer, items, request_key, session_id=None, existing=None, special=None):
    if request_key:
        prior = db.scalar(select(Quotation).where(Quotation.request_key == request_key))
        if prior:
            incoming = Counter()
            for item in items:
                incoming[item.product_id] += item.quantity
            previous = {line["product_id"]: line["quantity"] for line in quote_record(db, prior)["items"]}
            if prior.customer_id != customer.id or incoming != previous:
                raise BusinessError("This request ID was already used for a different quotation", 409)
            return quote_record(db, prior)
    result = calculate(db, items, special)
    config = settings(db)
    quote = existing
    if quote is None:
        quote = Quotation(id="Q-" + uuid4().hex[:10].upper(), request_key=request_key, session_id=session_id)
        db.add(quote)
    quote.customer_id = customer.id
    quote.customer_snapshot = {key: getattr(customer, key) for key in ("name", "company", "email", "phone")}
    quote.business_snapshot = {key: config[key] for key in ("name", "contact")}
    quote.currency = result["currency"]
    quote.status = "Approved" if special or not config["require_quote_approval"] else "Pending approval"
    quote.sent_at = quote.decision_note = None
    quote.expires_at = now() + timedelta(days=7)
    for field in ("subtotal_paise", "discount_paise", "tax_paise", "total_paise"):
        setattr(quote, field, result[field])
    db.flush()
    for line in result["items"]:
        db.add(QuotationItem(
            quotation_id=quote.id, product_id=line["product_id"], quantity=line["quantity"], snapshot=line
        ))
    db.flush()
    return quote_record(db, quote)


def get_or_create_customer(db, values):
    matches = []
    for field in ("email", "phone"):
        if values.get(field):
            found = db.scalar(select(Customer).where(getattr(Customer, field) == values[field]))
            if found:
                matches.append(found)
    if matches:
        existing = matches[0]
        if any(match.id != existing.id for match in matches) or any(
            existing_value is not None and values.get(field) is not None and existing_value != values[field]
            for field in ("email", "phone") for existing_value in [getattr(existing, field)]
        ) or existing.name.casefold() != values["name"].casefold():
            raise BusinessError("Contact details conflict with an existing customer", 409)
        return existing
    customer = Customer(**values)
    db.add(customer)
    db.flush()
    return customer


def score_lead(db, lead):
    config = settings(db)
    evidence = [
        (lead.status not in {"New", "Contacted", "Lost"} or bool(lead.quotation_id), "intent", "Qualified sales intent"),
        (lead.budget_paise is not None, "budget", "Customer provided a budget"),
        (sum(item["quantity"] for item in lead.interests) >= config["lead_bulk_quantity"], "quantity", "Bulk quantity threshold met"),
        (bool(lead.expected_purchase_date), "timeline", "Purchase timeline supplied"),
    ]
    lead.score_reasons = [{"reason": label, "points": config[f"lead_{key}_points"]} for condition, key, label in evidence if condition]
    lead.score = min(sum(item["points"] for item in lead.score_reasons), 100)


def write_lead(db, values, session_id=None, quote=None):
    require(db, Customer, values["customer_id"])
    for item in values.get("interests", []):
        require(db, Product, item["product_id"])
    lead = Lead(
        **values, session_id=session_id, quotation_id=quote["id"] if quote else None,
        status="Qualified" if quote else "New",
    )
    score_lead(db, lead)
    db.add(lead)
    db.flush()
    return row(lead)
