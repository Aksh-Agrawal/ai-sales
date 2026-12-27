from fastapi import APIRouter, Request, Response
from sqlalchemy import delete, func, select

from .. import agent, auth
from ..analytics import dashboard
from ..commerce import BusinessError, require, score_lead, settings
from ..db import Base, DATA_DIR, backup, row
from ..models import (
    ApprovalRequest, BusinessSettings, CallSession, Category, Customer, DiscountRule, Document, DocumentChunk,
    InventoryMovement, Lead, Message, Order, OrderEvent, Payment, Product, Quotation, QuotationItem, SupportTicket,
    ToolExecutionLog,
)
from ..provider import provider
from ..sales_tools import TOOLS
from ..schemas import LoginInput, ResetInput, SettingsInput
from ..seed import seed
from ..workflow import today
from . import DB, write_lock

router = APIRouter(prefix="/api", tags=["Workspace"])


@router.get("/auth")
def auth_status(request: Request):
    required = bool(auth.password())
    return {"required": required, "signed_in": not required or auth.signed_in(request)}


@router.post("/login")
def login(payload: LoginInput, request: Request, response: Response):
    response.set_cookie(auth.COOKIE, auth.sign_in(payload.password), max_age=auth.LIFETIME, httponly=True, samesite="strict",
                        secure=request.url.scheme == "https")
    return {"signed_in": True}


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(auth.COOKIE)
    return {"signed_in": False}


@router.get("/health")
async def health():
    return await provider.health()


@router.get("/dashboard")
def overview(db: DB):
    return dashboard(db)


@router.get("/today")
def work_queue(db: DB):
    return today(db)


@router.get("/settings")
def business_settings(db: DB):
    return settings(db) | {"available_tools": list(TOOLS)}


@router.put("/settings")
def update_settings(payload: SettingsInput, db: DB):
    write_lock(db)
    if set(payload.disabled_tools) - TOOLS.keys():
        raise BusinessError("Settings include an unknown tool")
    record = require(db, BusinessSettings, 1)
    record.config = payload.model_dump()
    for lead in db.scalars(select(Lead)):
        score_lead(db, lead)
    db.commit()
    return record.config | {"available_tools": list(TOOLS)}


EXPLORE = {model.__tablename__: model for model in (
    Category, Product, InventoryMovement, DiscountRule, Customer, Lead, Quotation, QuotationItem,
    Order, OrderEvent, Payment, CallSession, Message, ToolExecutionLog, Document, DocumentChunk, ApprovalRequest, SupportTicket,
)}


@router.get("/database")
def database_tables(db: DB):
    return [{"name": name, "count": db.scalar(select(func.count()).select_from(model))} for name, model in EXPLORE.items()]


@router.get("/database/{table_name}")
def database_preview(table_name: str, db: DB):
    model = EXPLORE.get(table_name)
    if model is None:
        raise BusinessError("Table is not available for preview", 404)
    preview = []
    for record in db.scalars(select(model).order_by(model.id).limit(10)):
        data = row(record)
        for field in ("pending", "request_key", "share_token", "storage_name"):
            data.pop(field, None)
        preview.append(data)
    return preview


@router.post("/demo/reset")
def reset_demo(payload: ResetInput, db: DB):
    write_lock(db)
    if db.scalar(select(CallSession.id).where(CallSession.ended_at.is_(None)).limit(1)):
        raise BusinessError("End the open calls under Call history first, then try again", 409)
    saved = backup(db.get_bind(), "before-reset")
    files = list(db.scalars(select(Document.storage_name).where(Document.storage_name.is_not(None))))
    for table in reversed(Base.metadata.sorted_tables):
        db.execute(delete(table))
    seed(db, demo=payload.confirmation == "RESET DEMO")
    agent.contact_confirmations.clear()
    agent.sensitive_turns.clear()
    for name in files:
        path = DATA_DIR / "documents" / name
        if path.exists():
            path.replace(saved.with_name(f"{saved.stem}-{name}"))
    return {"reset": True, "backup": saved.name}
