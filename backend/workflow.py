"""The sale from quotation to delivery. Every status change goes through here, so the lead, stock and order stay in step."""
import secrets
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import func, select

from .commerce import (
    BusinessError, calculate, product_record, quote_record, require, score_lead, settings, write_lead, write_product,
    write_quote,
)
from .db import now, row
from .models import (
    ApprovalRequest, Customer, Lead, Order, OrderEvent, Payment, Product, Quotation, SupportTicket,
)
from .pdf import money
from .schemas import QuoteLine

QUOTE_FLOW = {
    "Draft": {"Pending approval", "Approved", "Rejected"},
    "Pending approval": {"Approved", "Rejected"},
    "Approved": {"Accepted", "Rejected"},
    "Expired": {"Rejected"},
}
ORDER_FLOW = {
    "Confirmed": {"Packed", "Cancelled"},
    "Packed": {"Dispatched", "Cancelled"},
    "Dispatched": {"Delivered"},
}
CLOSED_LEADS = ("Converted", "Lost")
FOLLOW_UP_DAYS = 2


def lines(quote):
    return [QuoteLine(product_id=item["product_id"], quantity=item["quantity"]) for item in quote["items"]]


def in_days(days):
    return (date.today() + timedelta(days=days)).isoformat()


# Leads

def link_lead(db, quote):
    """Give a quotation a lead, reusing the customer's open enquiry when it has no live quotation."""
    if quote.customer_id is None or db.scalar(select(Lead.id).where(Lead.quotation_id == quote.id).limit(1)):
        return
    data = quote_record(db, quote)
    for lead in db.scalars(select(Lead).where(Lead.customer_id == quote.customer_id, Lead.status.not_in(CLOSED_LEADS)).order_by(Lead.id.desc())):
        linked = db.get(Quotation, lead.quotation_id) if lead.quotation_id else None
        if linked is None or quote_record(db, linked)["status"] in {"Rejected", "Expired"}:
            lead.quotation_id, lead.status = quote.id, "Qualified"
            score_lead(db, lead)
            db.flush()
            return
    write_lead(db, {
        "customer_id": quote.customer_id, "requirements": ", ".join(f"{item['quantity']} × {item['name']}" for item in data["items"]),
        "interests": [line.model_dump() for line in lines(data)],
    }, quote.session_id, data)


def move_lead(db, quote_id, status, follow_up=None, summary=None):
    for lead in db.scalars(select(Lead).where(Lead.quotation_id == quote_id)):
        lead.status, lead.follow_up_date = status, follow_up
        if summary:
            lead.summary = summary
        score_lead(db, lead)


# Quotations

def create_quote(db, customer, items, request_key):
    result = write_quote(db, customer, items, request_key)
    link_lead(db, require(db, Quotation, result["id"]))
    return result


def check_current_terms(db, quote):
    special = {item["product_id"]: item["discount_bps"] for item in quote["items"] if item.get("special")}
    result = calculate(db, lines(quote), special)
    fields = ("unit_price_paise", "discount_bps", "rule_ids", "tax_bps", "total_paise")
    differences = [
        {"product_id": current["product_id"], "snapshot": {f: previous[f] for f in fields}, "current": {f: current[f] for f in fields}}
        for previous, current in zip(quote["items"], result["items"])
        if any(previous[f] != current[f] for f in fields)
    ]
    if differences or quote["currency"] != result["currency"]:
        raise BusinessError("Pricing or currency changed. Reprice the quotation before approval.", 409, differences)


def set_quote_status(db, quote, status, note="", actor="Accepted on the customer's behalf"):
    current = quote_record(db, quote)
    if current["status"] == status:
        return current
    if status not in QUOTE_FLOW.get(current["status"], set()):
        raise BusinessError(f"Cannot move {current['status']} to {status}", 409)
    if status == "Approved":
        check_current_terms(db, current)
    if status == "Accepted":
        # The approved price is a promise until the quotation expires, so only stock is checked again.
        place_order(db, quote, current, actor)
    quote.status = status
    if status == "Rejected":
        quote.decision_note = note or None
        move_lead(db, quote.id, "Lost", summary=note)
    db.flush()
    return quote_record(db, quote)


def share_quote(db, quote):
    if quote_record(db, quote)["status"] != "Approved":
        raise BusinessError("Approve the quotation before sending it", 409)
    link_lead(db, quote)
    quote.share_token = quote.share_token or secrets.token_urlsafe(24)
    if quote.sent_at is None:
        quote.sent_at = now()
        move_lead(db, quote.id, "Quotation sent", in_days(FOLLOW_UP_DAYS))
    db.flush()
    return quote_record(db, quote)


def shared_quote(db, token):
    quote = db.scalar(select(Quotation).where(Quotation.share_token == token))
    if quote is None:
        raise BusinessError("This link is not valid. Ask the seller for a new one.", 404)
    if quote_record(db, quote)["status"] in {"Draft", "Pending approval"}:
        raise BusinessError("The seller is updating this quotation. Try this link again later.", 409)
    return quote


def customer_view(db, quote):
    """What the customer may see. Stock levels, rule IDs, internal notes and record IDs stay out."""
    data = quote_record(db, quote)
    order = db.scalar(select(Order).where(Order.quotation_id == quote.id))
    view = {key: data[key] for key in (
        "id", "status", "currency", "created_at", "expires_at", "subtotal_paise", "discount_paise", "tax_paise", "total_paise",
    )} | {
        "business": data["business_snapshot"], "customer_name": data["customer_snapshot"]["name"],
        "items": [{key: item[key] for key in ("name", "sku", "quantity", "unit_price_paise", "discount_bps", "total_paise")} for item in data["items"]],
        "order": None,
    }
    if order:
        full = order_record(db, order)
        view["order"] = {key: full[key] for key in ("id", "status", "tracking", "paid_paise", "balance_paise", "payment_status")} | {
            "events": [{"status": event["status"], "created_at": event["created_at"]} for event in full["events"]],
            "payment_details": settings(db)["payment_details"],
        }
    return view


def decline_quote(db, quote, message):
    if quote_record(db, quote)["status"] != "Approved":
        raise BusinessError("This quotation can no longer be changed online", 409)
    quote.status, quote.decision_note = "Rejected", message
    move_lead(db, quote.id, "Negotiation", in_days(0), f"Customer asked for changes: {message}")
    db.flush()


def decide_discount(db, request, approve):
    if request.status != "Pending review":
        raise BusinessError("Only pending requests can be approved or declined", 409)
    if not approve:
        request.status = "Declined"
        return row(request)
    result = write_quote(
        db, require(db, Customer, request.customer_id), [QuoteLine(product_id=request.product_id, quantity=request.quantity)],
        f"discount:{request.id}", special={request.product_id: request.requested_bps},
    )
    link_lead(db, require(db, Quotation, result["id"]))
    request.status, request.quotation_id = "Approved", result["id"]
    db.flush()
    return row(request)


# Orders

def add_event(db, order, status, note=""):
    db.add(OrderEvent(order_id=order.id, status=status, note=note))


def place_order(db, quote, data, actor):
    products = []
    for item in data["items"]:
        product = product_record(db, item["product_id"])
        if product.quantity < item["quantity"]:
            raise BusinessError(f"{product.name} no longer has enough stock for this quotation", 409)
        products.append((product, item["quantity"]))
    # Short sequential numbers can be read out over the phone. The caller holds the write lock.
    order = Order(id=(db.scalar(select(func.max(Order.id))) or 1000) + 1, quotation_id=quote.id, status="Confirmed")
    db.add(order)
    db.flush()
    for product, quantity in products:
        change_stock(db, product, -quantity, f"Order {order.id}")
    add_event(db, order, "Confirmed", actor)
    move_lead(db, quote.id, "Converted")


def change_stock(db, product, delta, reason):
    write_product(db, {"sku": product.sku, "category_id": product.category_id, "quantity": product.quantity + delta}, product, reason)


def payment_status(status, total, paid):
    if status == "Cancelled":
        return "Refund due" if paid else "Nothing due"
    return "Paid" if paid >= total else "Part paid" if paid else "Unpaid"


def order_summary(order, quote, paid):
    return row(order) | {
        "customer_snapshot": quote.customer_snapshot, "currency": quote.currency, "total_paise": quote.total_paise, "paid_paise": paid,
        "balance_paise": -paid if order.status == "Cancelled" else quote.total_paise - paid,
        "payment_status": payment_status(order.status, quote.total_paise, paid),
    }


def list_orders(db):
    paid = select(Payment.order_id, func.sum(Payment.amount_paise).label("paid")).group_by(Payment.order_id).subquery()
    records = db.execute(
        select(Order, Quotation, func.coalesce(paid.c.paid, 0)).join(Quotation, Quotation.id == Order.quotation_id)
        .outerjoin(paid, paid.c.order_id == Order.id).order_by(Order.id.desc())
    )
    return [order_summary(*record) for record in records]


def order_record(db, order):
    quote = require(db, Quotation, order.quotation_id)
    payments = list(db.scalars(select(Payment).where(Payment.order_id == order.id).order_by(Payment.id)))
    data = quote_record(db, quote)
    return order_summary(order, quote, sum(payment.amount_paise for payment in payments)) | {
        **{key: data[key] for key in ("items", "business_snapshot", "subtotal_paise", "discount_paise", "tax_paise")},
        "payments": [{key: value for key, value in row(payment).items() if key != "request_key"} for payment in payments],
        "events": [row(event) for event in db.scalars(select(OrderEvent).where(OrderEvent.order_id == order.id).order_by(OrderEvent.id))],
    }


def set_order_status(db, order, status, note=""):
    if status not in ORDER_FLOW.get(order.status, set()):
        raise BusinessError(f"Cannot move {order.status} to {status}", 409)
    order.status = status
    if status == "Dispatched":
        order.tracking = note
    if status == "Cancelled":
        for item in quote_record(db, require(db, Quotation, order.quotation_id))["items"]:
            change_stock(db, require(db, Product, item["product_id"]), item["quantity"], f"Order {order.id} cancelled")
        move_lead(db, order.quotation_id, "Lost", summary=note or "Order cancelled")
    add_event(db, order, status, note)
    db.flush()
    return order_record(db, order)


def record_payment(db, order, payload):
    prior = db.scalar(select(Payment).where(Payment.request_key == payload.request_id))
    amount = payload.amount_paise if payload.kind == "payment" else -payload.amount_paise
    if prior:
        if prior.order_id != order.id or prior.amount_paise != amount:
            raise BusinessError("This request ID was already used for a different payment", 409)
        return order_record(db, order)
    current = order_record(db, order)
    fmt = lambda value: money(value, current["currency"])
    if payload.kind == "refund" and payload.amount_paise > current["paid_paise"]:
        raise BusinessError(f"Refund is more than the {fmt(current['paid_paise'])} received", 409)
    if payload.kind == "payment":
        if order.status == "Cancelled":
            raise BusinessError("This order is cancelled. Only refunds can be recorded.", 409)
        if payload.amount_paise > current["balance_paise"]:
            raise BusinessError(f"Payment is more than the {fmt(current['balance_paise'])} still due", 409)
    db.add(Payment(order_id=order.id, request_key=payload.request_id, amount_paise=amount, method=payload.method, reference=payload.reference))
    db.flush()
    return order_record(db, order)


# Today

def today(db):
    """Everything waiting on the owner, most urgent first, and where the open money sits."""
    config = settings(db)
    tasks = []
    stages = defaultdict(lambda: [0, 0])

    def add(kind, title, detail, href, value=None):
        tasks.append({"kind": kind, "title": title, "detail": detail, "href": href, "value_paise": value})

    def count(stage, value):
        stages[stage][0] += 1
        stages[stage][1] += value

    quotes = list(db.scalars(
        select(Quotation).where(Quotation.status.in_(("Draft", "Pending approval", "Approved")), Quotation.expires_at > now())
        .order_by(Quotation.expires_at)
    ))
    orders = list_orders(db)[::-1]
    for quote in quotes:
        customer, href = quote.customer_snapshot["name"], f"#quotations/{quote.id}"
        if quote.status != "Approved":
            count("To send", quote.total_paise)
            add("Approve", f"Approve quotation for {customer}", f"{quote.id}, expires {quote.expires_at:%d %b}", href, quote.total_paise)
            continue
        count("With customer" if quote.sent_at else "To send", quote.total_paise)
        if quote.sent_at is None:
            add("Send", f"Send quotation to {customer}", f"{quote.id} is approved but not sent", href, quote.total_paise)
        elif quote.expires_at <= now() + timedelta(days=2):
            add("Chase", f"Ask {customer} for a decision", f"{quote.id} expires {quote.expires_at:%d %b}", href, quote.total_paise)
    for request, customer, product in db.execute(
        select(ApprovalRequest, Customer.name, Product.name).join(Customer, Customer.id == ApprovalRequest.customer_id)
        .join(Product, Product.id == ApprovalRequest.product_id).where(ApprovalRequest.status == "Pending review")
    ):
        add("Decide", f"{customer} asked for {request.requested_bps / 100:g}% off", f"{request.quantity} × {product}", "#crm/requests")
    for order in orders:
        customer, href = order["customer_snapshot"]["name"], f"#orders/{order['id']}"
        if order["status"] == "Confirmed":
            count("To ship", order["total_paise"])
            add("Pack", f"Pack order {order['id']} for {customer}", order["payment_status"], href, order["total_paise"])
        elif order["status"] == "Packed":
            count("To ship", order["total_paise"])
            add("Dispatch", f"Dispatch order {order['id']} to {customer}", order["payment_status"], href, order["total_paise"])
        elif order["status"] == "Dispatched":
            count("On the way", order["total_paise"])
        elif order["status"] == "Cancelled" and order["paid_paise"]:
            add("Refund", f"Refund {customer}", f"Order {order['id']} was cancelled after payment", href, order["paid_paise"])
        if order["status"] != "Cancelled" and order["balance_paise"]:
            count("To collect", order["balance_paise"])
            if order["status"] == "Delivered":
                add("Collect", f"Collect payment from {customer}", f"Order {order['id']} is delivered", href, order["balance_paise"])
    for lead, customer in db.execute(
        select(Lead, Customer.name).join(Customer).where(Lead.status.not_in(CLOSED_LEADS)).order_by(Lead.follow_up_date)
    ):
        quote = db.get(Quotation, lead.quotation_id) if lead.quotation_id else None
        if quote is None:
            count("Enquiries", lead.budget_paise or 0)
        elif quote_record(db, quote)["status"] == "Expired":
            add("Renew", f"Renew or close the quotation for {customer}", f"{quote.id} expired {quote.expires_at:%d %b}", f"#quotations/{quote.id}", quote.total_paise)
            continue
        if lead.follow_up_date and lead.follow_up_date <= in_days(0):
            add("Follow up", f"Follow up with {customer}", lead.summary or lead.requirements, f"#crm/{lead.id}")
    for ticket, customer in db.execute(select(SupportTicket, Customer.name).join(Customer).where(SupportTicket.resolved_at.is_(None))):
        add("Support", f"Help {customer}", ticket.issue, "#crm/requests")
    short = db.scalar(select(func.count(Product.id)).where(Product.active.is_(True), Product.quantity <= Product.low_stock))
    if short:
        add("Restock", f"{short} products are low or out of stock", "At or below their low-stock level", "#inventory")
    urgency = ("Refund", "Pack", "Dispatch", "Approve", "Decide", "Send", "Chase", "Renew", "Follow up", "Collect", "Support", "Restock")
    tasks.sort(key=lambda task: urgency.index(task["kind"]))
    return {
        "currency": config["currency"], "tasks": tasks,
        "pipeline": [{"name": name, "count": stages[name][0], "value_paise": stages[name][1], "href": href} for name, href in (
            ("Enquiries", "#crm"), ("To send", "#quotations"), ("With customer", "#quotations"),
            ("To ship", "#orders"), ("On the way", "#orders"), ("To collect", "#orders"),
        )],
    }
