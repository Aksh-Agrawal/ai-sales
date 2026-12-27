"""Endpoints a customer reaches from a shared link. The random token in the link is the only credential."""
from fastapi import APIRouter

from .. import workflow
from ..commerce import quote_record
from ..pdf import render_quote
from ..schemas import AcceptInput, DeclineInput
from . import DB, write_lock
from .quotations import pdf_response

router = APIRouter(prefix="/api/public/quotes/{token}", tags=["Customer link"])


@router.get("")
def view(token: str, db: DB):
    return workflow.customer_view(db, workflow.shared_quote(db, token))


@router.post("/accept")
def accept(token: str, payload: AcceptInput, db: DB):
    write_lock(db)
    quote = workflow.shared_quote(db, token)
    workflow.set_quote_status(db, quote, "Accepted", actor=f"Accepted online by {payload.name}")
    db.commit()
    return workflow.customer_view(db, quote)


@router.post("/decline")
def decline(token: str, payload: DeclineInput, db: DB):
    write_lock(db)
    quote = workflow.shared_quote(db, token)
    workflow.decline_quote(db, quote, payload.message)
    db.commit()
    return workflow.customer_view(db, quote)


@router.get("/pdf")
def download(token: str, db: DB):
    quote = workflow.shared_quote(db, token)
    return pdf_response(render_quote(quote_record(db, quote)), quote.id)
