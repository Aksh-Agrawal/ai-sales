from fastapi import APIRouter
from sqlalchemy import delete, select

from .. import workflow
from ..commerce import BusinessError, get_or_create_customer, require, score_lead, write_lead
from ..db import now, row
from ..models import (
    ApprovalRequest, CallSession, Customer, Lead, Order, OrderEvent, Product, Quotation, SupportTicket,
)
from ..schemas import CustomerInput, LeadDetail, LeadInput
from . import DB, write_lock

router = APIRouter(prefix="/api", tags=["Customers and leads"])


@router.get("/customers")
def customers(db: DB):
    return [row(customer) for customer in db.scalars(select(Customer).order_by(Customer.created_at.desc()))]


@router.post("/customers", status_code=201)
def add_customer(payload: CustomerInput, db: DB):
    write_lock(db)
    record = get_or_create_customer(db, payload.model_dump())
    db.commit()
    return row(record)


@router.put("/customers/{customer_id}")
def edit_customer(customer_id: int, payload: CustomerInput, db: DB):
    write_lock(db)
    customer = require(db, Customer, customer_id)
    for key, value in payload.model_dump().items():
        setattr(customer, key, value)
    db.commit()
    return row(customer)


@router.delete("/customers/{customer_id}")
def remove_customer(customer_id: int, db: DB):
    write_lock(db)
    customer = require(db, Customer, customer_id)
    owned = select(Quotation.id).where(Quotation.customer_id == customer_id)
    orders = list(db.scalars(select(Order).where(Order.quotation_id.in_(owned))))
    if any(order["status"] not in {"Delivered", "Cancelled"} or order["balance_paise"]
           for order in (workflow.order_record(db, order) for order in orders)):
        raise BusinessError("Finish or cancel this customer's open orders and settle their payments first", 409)
    for event in db.scalars(select(OrderEvent).where(OrderEvent.order_id.in_([order.id for order in orders]))):
        event.note = ""
    linked_sessions = set()
    for quote in db.scalars(select(Quotation).where(Quotation.customer_id == customer_id)):
        quote.customer_snapshot = {"name": "Deleted customer", "company": "", "email": None, "phone": None}
        quote.share_token = quote.decision_note = None
        if quote.session_id:
            linked_sessions.add(quote.session_id)
    for call in db.scalars(select(CallSession)):
        if call.context.get("customer_id") == customer_id:
            linked_sessions.add(call.id)
    if linked_sessions:
        db.execute(delete(CallSession).where(CallSession.id.in_(linked_sessions)))
    db.delete(customer)
    db.commit()
    return {"deleted": True, "removed_linked_sessions": len(linked_sessions)}


@router.get("/leads")
def leads(db: DB):
    lead_rows = db.execute(select(Lead, Customer).join(Customer).order_by(Lead.created_at.desc()))
    return [row(lead) | {"customer": row(customer)} for lead, customer in lead_rows]


@router.post("/leads", status_code=201)
def add_lead(payload: LeadInput, db: DB):
    write_lock(db)
    result = write_lead(db, payload.model_dump(mode="json"))
    db.commit()
    return result


@router.put("/leads/{lead_id}")
def edit_lead(lead_id: int, payload: LeadDetail, db: DB):
    write_lock(db)
    lead = require(db, Lead, lead_id)
    values = payload.model_dump(mode="json", exclude_unset=True)
    if any(values.get(key, True) is None for key in ("status", "requirements", "interests")):
        raise BusinessError("Status, requirements and interests cannot be null")
    for item in values.get("interests", []):
        require(db, Product, item["product_id"])
    for key, value in values.items():
        setattr(lead, key, value)
    score_lead(db, lead)
    db.commit()
    return row(lead)


@router.get("/approvals")
def approvals(db: DB):
    requests = db.execute(
        select(ApprovalRequest, Customer.name, Product.name).join(Customer, Customer.id == ApprovalRequest.customer_id)
        .join(Product, Product.id == ApprovalRequest.product_id).order_by(ApprovalRequest.id.desc())
    )
    tickets = db.execute(select(SupportTicket, Customer).join(Customer).order_by(SupportTicket.id.desc()))
    return {
        "requests": [row(item) | {"customer_name": customer, "product_name": product} for item, customer, product in requests],
        "tickets": [row(item) | {"customer": row(customer)} for item, customer in tickets],
    }


@router.post("/approvals/{request_id}/{action}")
def decide_approval(request_id: int, action: str, db: DB):
    if action not in {"approve", "decline"}:
        raise BusinessError("Choose approve or decline", 404)
    write_lock(db)
    result = workflow.decide_discount(db, require(db, ApprovalRequest, request_id), action == "approve")
    db.commit()
    return result


@router.post("/tickets/{ticket_id}/resolve")
def resolve_ticket(ticket_id: int, db: DB):
    write_lock(db)
    ticket = require(db, SupportTicket, ticket_id)
    ticket.resolved_at = ticket.resolved_at or now()
    db.commit()
    return row(ticket)
