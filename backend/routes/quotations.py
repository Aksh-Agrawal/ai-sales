import os

from fastapi import APIRouter, Request
from fastapi.responses import Response
from sqlalchemy import delete, select

from .. import workflow
from ..commerce import BusinessError, calculate, quote_record, require, write_quote
from ..models import Customer, Quotation, QuotationItem
from ..pdf import render_quote
from ..schemas import OwnerQuote, QuoteAction, QuoteInput
from . import DB, write_lock

router = APIRouter(prefix="/api/quotations", tags=["Quotations"])


def pdf_response(content, name):
    return Response(content, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}.pdf"'})


@router.post("/calculate")
def quote_calculator(payload: QuoteInput, db: DB):
    return calculate(db, payload.items)


@router.get("")
def quotations(db: DB):
    return [quote_record(db, q) for q in db.scalars(select(Quotation).order_by(Quotation.created_at.desc()))]


@router.post("", status_code=201)
def add_quotation(payload: OwnerQuote, db: DB):
    write_lock(db)
    result = workflow.create_quote(db, require(db, Customer, payload.customer_id), payload.items, "owner:" + payload.request_id)
    db.commit()
    return result


@router.put("/{quote_id}")
def edit_quotation(quote_id: str, payload: QuoteInput, db: DB):
    write_lock(db)
    quote = require(db, Quotation, quote_id)
    if quote.status == "Accepted" or not quote.customer_id:
        raise BusinessError("Only quotations with a customer that are not yet accepted can be revised", 409)
    db.execute(delete(QuotationItem).where(QuotationItem.quotation_id == quote_id))
    result = write_quote(db, require(db, Customer, quote.customer_id), payload.items, None, existing=quote)
    db.commit()
    return result


@router.post("/{quote_id}/status")
def quote_status(quote_id: str, payload: QuoteAction, db: DB):
    write_lock(db)
    result = workflow.set_quote_status(db, require(db, Quotation, quote_id), payload.status, payload.note)
    db.commit()
    return result


@router.post("/{quote_id}/share")
def share_quotation(quote_id: str, db: DB, request: Request):
    write_lock(db)
    quote = workflow.share_quote(db, require(db, Quotation, quote_id))
    db.commit()
    base = os.getenv("PUBLIC_URL", "").strip() or str(request.base_url)
    return quote | {"url": f"{base.rstrip('/')}/#q/{quote['share_token']}"}


@router.get("/{quote_id}/pdf")
def quote_pdf(quote_id: str, db: DB):
    return pdf_response(render_quote(quote_record(db, require(db, Quotation, quote_id))), quote_id)
