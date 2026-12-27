from fastapi import APIRouter

from .. import workflow
from ..commerce import require
from ..models import Order
from ..pdf import render_order
from ..schemas import OrderAction, PaymentInput
from . import DB, write_lock
from .quotations import pdf_response

router = APIRouter(prefix="/api/orders", tags=["Orders"])


@router.get("")
def orders(db: DB):
    return workflow.list_orders(db)


@router.get("/{order_id}")
def order_details(order_id: int, db: DB):
    return workflow.order_record(db, require(db, Order, order_id))


@router.post("/{order_id}/status")
def order_status(order_id: int, payload: OrderAction, db: DB):
    write_lock(db)
    result = workflow.set_order_status(db, require(db, Order, order_id), payload.status, payload.note)
    db.commit()
    return result


@router.post("/{order_id}/payments", status_code=201)
def add_payment(order_id: int, payload: PaymentInput, db: DB):
    write_lock(db)
    result = workflow.record_payment(db, require(db, Order, order_id), payload)
    db.commit()
    return result


@router.get("/{order_id}/pdf")
def order_pdf(order_id: int, db: DB):
    return pdf_response(render_order(workflow.order_record(db, require(db, Order, order_id))), f"order-{order_id}")
