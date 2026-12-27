import asyncio
import io
from datetime import timedelta
from threading import Barrier, Thread

import httpx
import pytest
from fastapi import UploadFile
from sqlalchemy import func, select, text

from backend import agent, auth, main, workflow
from backend.commerce import BusinessError, require
from backend.db import Base, database, migrate, now, session_dependency
from backend.models import ApprovalRequest, Category, InventoryMovement, Lead, Order, Product, Quotation, SupportTicket
from backend.routes import catalog, customers, orders, public, quotations, workspace
from backend.schemas import (
    AcceptInput, CustomerInput, DeclineInput, OrderAction, OwnerQuote, PaymentInput, QuoteAction, QuoteInput, QuoteLine, ResetInput,
)
from backend.seed import seed


@pytest.fixture
def store(tmp_path):
    engine, sessions = database(tmp_path / "test.sqlite3")
    Base.metadata.create_all(engine)
    with sessions() as session:
        seed(session)
    yield sessions
    engine.dispose()


@pytest.fixture
def db(store):
    with store() as session:
        yield session


def quoted(db, quantity=25, name="Asha", request="request-1"):
    customer = customers.add_customer(CustomerInput(name=name, email=f"{name.lower()}@example.com"), db)
    return quotations.add_quotation(OwnerQuote(
        customer_id=customer["id"], items=[QuoteLine(product_id=101, quantity=quantity)], request_id=request,
    ), db)["id"]


def shared(db, **values):
    quote_id = quoted(db, **values)
    quotations.quote_status(quote_id, QuoteAction(status="Approved"), db)
    quote = workflow.share_quote(db, require(db, Quotation, quote_id))
    db.commit()
    return quote_id, quote["share_token"]


def accepted(db, **values):
    quote_id, token = shared(db, **values)
    return quote_id, public.accept(token, AcceptInput(name="Asha Rao"), db)["order"]["id"]


def pay(db, order_id, amount, request, kind="payment"):
    return orders.add_payment(order_id, PaymentInput(amount_paise=amount, kind=kind, method="UPI", request_id=request), db)


def lead_stage(db, quote_id):
    return db.scalar(select(Lead.status).where(Lead.quotation_id == quote_id))


def kinds(db):
    return [task["kind"] for task in workflow.today(db)["tasks"] if task["kind"] != "Restock"]


def test_sale_runs_from_quotation_to_paid_delivery(db):
    quote_id = quoted(db)
    assert lead_stage(db, quote_id) == "Qualified" and kinds(db) == ["Approve"]
    quotations.quote_status(quote_id, QuoteAction(status="Approved"), db)
    assert kinds(db) == ["Send"]
    token = workflow.share_quote(db, require(db, Quotation, quote_id))["share_token"]
    db.commit()
    assert lead_stage(db, quote_id) == "Quotation sent" and kinds(db) == []
    view = public.accept(token, AcceptInput(name="Asha Rao"), db)
    order_id = view["order"]["id"]
    assert order_id == 1001 and require(db, Product, 101).quantity == 125
    assert lead_stage(db, quote_id) == "Converted" and kinds(db) == ["Pack"]
    # Accepting twice, from the customer or the owner, never makes a second order.
    db.rollback()
    assert public.accept(token, AcceptInput(name="Asha Rao"), db)["order"]["id"] == order_id
    db.rollback()
    quotations.quote_status(quote_id, QuoteAction(status="Accepted"), db)
    assert db.scalar(select(func.count(Order.id))) == 1 and require(db, Product, 101).quantity == 125
    db.rollback()
    total = view["total_paise"]
    assert pay(db, order_id, 100_000, "payment-1")["payment_status"] == "Part paid"
    assert pay(db, order_id, 100_000, "payment-1")["paid_paise"] == 100_000
    db.rollback()
    with pytest.raises(BusinessError, match="still due"):
        pay(db, order_id, total, "payment-2")
    db.rollback()
    with pytest.raises(BusinessError, match="Cannot move Confirmed to Delivered"):
        orders.order_status(order_id, OrderAction(status="Delivered"), db)
    db.rollback()
    for status, note in (("Packed", ""), ("Dispatched", "BlueDart 123"), ("Delivered", "")):
        orders.order_status(order_id, OrderAction(status=status, note=note), db)
    assert kinds(db) == ["Collect"]
    assert public.view(token, db)["order"]["tracking"] == "BlueDart 123"
    db.rollback()
    done = pay(db, order_id, total - 100_000, "payment-3")
    assert done["payment_status"] == "Paid" and done["balance_paise"] == 0 and kinds(db) == []
    metrics = workspace.overview(db)["metrics"]
    assert metrics["sales_paise"] == metrics["collected_paise"] == total and metrics["win_rate"] == 100
    assert orders.order_pdf(order_id, db).body.startswith(b"%PDF-")


def test_cancelling_returns_stock_and_tracks_the_refund(db):
    quote_id, order_id = accepted(db)
    pay(db, order_id, 50_000, "payment-1")
    orders.order_status(order_id, OrderAction(status="Cancelled", note="Budget cut"), db)
    assert require(db, Product, 101).quantity == 150 and lead_stage(db, quote_id) == "Lost"
    assert [move.quantity for move in db.scalars(select(InventoryMovement).order_by(InventoryMovement.id))] == [125, 150]
    assert kinds(db) == ["Refund"]
    db.rollback()
    with pytest.raises(BusinessError, match="Only refunds"):
        pay(db, order_id, 100, "payment-2")
    db.rollback()
    with pytest.raises(BusinessError, match="more than"):
        pay(db, order_id, 50_001, "refund-01", "refund")
    db.rollback()
    assert pay(db, order_id, 50_000, "refund-02", "refund")["payment_status"] == "Nothing due"
    assert kinds(db) == []


def test_two_customers_cannot_buy_the_same_stock(store):
    with store() as db:
        tokens = [shared(db, quantity=100, name=name, request=f"request-{name}")[1] for name in ("Asha", "Bilal")]
    barrier, results = Barrier(2), []

    def buy(token):
        with store() as db:
            barrier.wait()
            try:
                results.append(public.accept(token, AcceptInput(name="Buyer"), db)["status"])
            except BusinessError as exc:
                results.append(str(exc))

    threads = [Thread(target=buy, args=(token,)) for token in tokens]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results) == ["Accepted", "Wireless Keyboard no longer has enough stock for this quotation"]
    with store() as db:
        assert require(db, Product, 101).quantity == 50


def test_approved_price_is_kept_until_expiry(db):
    _, token = shared(db)
    require(db, Product, 101).price_paise = 99_900
    db.commit()
    view = public.accept(token, AcceptInput(name="Asha"), db)
    assert view["status"] == "Accepted" and view["items"][0]["unit_price_paise"] == 85_000
    _, late = shared(db, name="Bilal", request="request-2")
    db.scalar(select(Quotation).where(Quotation.share_token == late)).expires_at = now() - timedelta(minutes=1)
    db.commit()
    with pytest.raises(BusinessError, match="Expired"):
        public.accept(late, AcceptInput(name="Bilal"), db)


def test_expired_quotation_waits_for_the_owner(db):
    quote_id = quoted(db)
    require(db, Quotation, quote_id).expires_at = now() - timedelta(days=1)
    db.commit()
    assert kinds(db) == ["Renew"]
    db.rollback()
    quotations.quote_status(quote_id, QuoteAction(status="Rejected"), db)
    assert kinds(db) == [] and lead_stage(db, quote_id) == "Lost"


def test_customer_link_hides_internal_data_and_asks_for_changes(db):
    quote_id, token = shared(db)
    view = public.view(token, db)
    assert not {"available_quantity", "rule_ids", "next_tier"} & view["items"][0].keys()
    assert not {"share_token", "customer_id", "session_id", "decision_note"} & view.keys()
    with pytest.raises(BusinessError, match="not valid"):
        public.view("guess", db)
    db.rollback()
    public.decline(token, DeclineInput(message="Can you do 40 units?"), db)
    assert lead_stage(db, quote_id) == "Negotiation"
    task = next(task for task in workflow.today(db)["tasks"] if task["kind"] == "Follow up")
    assert "40 units" in task["detail"]
    db.rollback()
    quotations.edit_quotation(quote_id, QuoteInput(items=[QuoteLine(product_id=101, quantity=40)]), db)
    with pytest.raises(BusinessError, match="updating"):
        public.view(token, db)
    db.rollback()
    quotations.quote_status(quote_id, QuoteAction(status="Approved"), db)
    assert public.view(token, db)["items"][0]["quantity"] == 40


def test_special_discount_becomes_a_quotation_at_that_price(db):
    customer = customers.add_customer(CustomerInput(name="Asha", email="asha@example.com"), db)
    request = ApprovalRequest(customer_id=customer["id"], product_id=101, quantity=10, requested_bps=3000)
    db.add(request)
    db.commit()
    result = customers.decide_approval(request.id, "approve", db)
    quote = require(db, Quotation, result["quotation_id"])
    assert quote.status == "Approved" and quote.discount_paise == 255_000
    assert kinds(db) == ["Send"] and lead_stage(db, quote.id) == "Qualified"
    db.rollback()
    with pytest.raises(BusinessError, match="Only pending"):
        customers.decide_approval(request.id, "approve", db)


def test_tickets_close_and_customers_with_open_orders_stay(db):
    _, order_id = accepted(db)
    customer_id = db.scalar(select(Quotation.customer_id))
    ticket = SupportTicket(customer_id=customer_id, issue="Key stuck")
    db.add(ticket)
    db.commit()
    assert "Support" in kinds(db)
    db.rollback()
    customers.resolve_ticket(ticket.id, db)
    assert "Support" not in kinds(db)
    db.rollback()
    with pytest.raises(BusinessError, match="open orders"):
        customers.remove_customer(customer_id, db)
    db.rollback()
    orders.order_status(order_id, OrderAction(status="Cancelled"), db)
    customers.remove_customer(customer_id, db)
    record = orders.order_details(order_id, db)
    assert record["customer_snapshot"]["name"] == "Deleted customer" and "Asha" not in str(record["events"])


def test_agent_reads_an_order_only_for_its_customer(db):
    _, order_id = accepted(db)
    owner_id = db.scalar(select(Quotation.customer_id))
    call = require(db, agent.CallSession, agent.start_session(db)["id"])

    def ask():
        return agent.run_tool(db, call, "check_order_status", {"order_id": order_id}, set())

    result, event = ask()
    assert not event["success"] and "Confirm the caller" in result["error"]
    call.context = {"customer_id": owner_id + 1}
    db.commit()
    assert not ask()[1]["success"]
    call.context = {"customer_id": owner_id}
    db.commit()
    result, event = ask()
    assert event["success"] and result["status"] == "Confirmed" and result["payment_status"] == "Unpaid"


def test_import_accepts_shop_spreadsheets(db):
    def load(content):
        return catalog.import_products(db, UploadFile(io.BytesIO(content.encode()), filename="stock.csv"))

    assert load("sku,name,category,price,gst,quantity\nTEA-1,Assam tea,Groceries,\"1,249.50\",5,40\nTEA-2,Green tea,groceries,300,5,10\n") == {"imported": 2}
    product = db.scalar(select(Product).where(Product.sku == "TEA-1"))
    assert (product.price_paise, product.gst_bps, product.quantity) == (124_950, 500, 40)
    assert db.scalar(select(func.count(Category.id)).where(func.lower(Category.name) == "groceries")) == 1
    db.rollback()
    with pytest.raises(BusinessError, match="row 2: price must be a number"):
        load("sku,name,category,price,quantity\nX-1,Thing,Brand new,cheap,1\n")
    db.rollback()
    assert db.scalar(select(Category).where(Category.name == "Brand new")) is None


def test_reset_keeps_a_backup_and_can_start_empty(db, tmp_path, monkeypatch):
    monkeypatch.setattr(workspace, "DATA_DIR", tmp_path)
    accepted(db)
    result = workspace.reset_demo(ResetInput(confirmation="START EMPTY"), db)
    assert db.scalar(select(func.count(Product.id))) == db.scalar(select(func.count(Order.id))) == 0
    assert workspace.business_settings(db)["name"] == "My business"
    engine, sessions = database(tmp_path / "backups" / result["backup"])
    with sessions() as saved:
        assert saved.scalar(select(func.count(Order.id))) == 1
    engine.dispose()


def test_old_database_upgrades_in_place(tmp_path):
    engine, sessions = database(tmp_path / "old.sqlite3")
    Base.metadata.create_all(engine)
    with sessions() as db:
        seed(db)
        quote_id = quoted(db)
        for statement in (
            "DROP TABLE payments", "DROP TABLE order_events", "DROP TABLE orders", "DROP INDEX ix_quotations_share_token",
            "ALTER TABLE quotations DROP COLUMN share_token", "ALTER TABLE quotations DROP COLUMN sent_at",
            "ALTER TABLE quotations DROP COLUMN decision_note", "ALTER TABLE support_tickets DROP COLUMN resolved_at",
            "ALTER TABLE approval_requests DROP COLUMN quotation_id",
        ):
            db.execute(text(statement))
        db.commit()
    migrate(engine)
    migrate(engine)
    assert len(list((tmp_path / "backups").iterdir())) == 1
    with sessions() as db:
        quotations.quote_status(quote_id, QuoteAction(status="Approved"), db)
        assert workflow.share_quote(db, require(db, Quotation, quote_id))["share_token"]
    engine.dispose()


def test_owner_sign_in_guards_everything_but_the_customer_link(store, monkeypatch):
    with store() as db:
        _, token = shared(db)

    def test_session():
        with store() as db:
            yield db

    monkeypatch.setitem(main.app.dependency_overrides, session_dependency, test_session)
    auth.failures.clear()

    async def exercise():
        def client(host="localhost", peer="127.0.0.1"):
            return httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app, client=(peer, 1)), base_url=f"http://{host}")

        monkeypatch.delenv("OWNER_PASSWORD", raising=False)
        async with client() as local, client("shop.example.com") as tunnel, client(peer="192.168.1.9") as lan:
            assert (await local.get("/api/orders")).status_code == 200
            assert (await tunnel.get("/api/orders")).status_code == 403
            assert (await lan.get("/api/orders")).status_code == 403
            forged = await local.post("/api/sessions", headers={"Origin": "https://evil.example"})
            assert forged.status_code == 403
        monkeypatch.setenv("OWNER_PASSWORD", "correct horse")
        async with client("shop.example.com", "10.0.0.2") as http:
            open_routes = {"/api/auth", "/api/login"}
            for path, methods in main.app.openapi()["paths"].items():
                if path in open_routes or path.startswith("/api/public/"):
                    continue
                for method in methods:
                    response = await http.request(method, path.replace("{", "").replace("}", ""))
                    assert response.status_code == 401, (method, path)
            for path in ("/api/openapi.json", "/api/docs"):
                assert (await http.get(path)).status_code == 401, path
            assert (await http.get(f"/api/public/quotes/{token}")).status_code == 200
            assert (await http.get("/api/orders", cookies={auth.COOKIE: "9999999999.forged"})).status_code == 401
            http.cookies.clear()
            assert (await http.post("/api/login", json={"password": "wrong"})).status_code == 401
            assert (await http.post("/api/login", json={"password": "correct horse"})).status_code == 200
            assert (await http.get("/api/orders")).status_code == 200
            await http.post("/api/logout")
            assert (await http.get("/api/orders")).status_code == 401
            for _ in range(auth.MAX_FAILURES):
                await http.post("/api/login", json={"password": "wrong"})
            assert (await http.post("/api/login", json={"password": "correct horse"})).status_code == 429

    try:
        asyncio.run(exercise())
    finally:
        auth.failures.clear()
