from datetime import date, timedelta

import pytest
from sqlalchemy import func, select

from backend import agent
from backend.commerce import BusinessError, calculate, quote_record, require, save_rule
from backend.db import Base, database
from backend.knowledge import Knowledge
from backend.models import BusinessSettings, Customer, Lead, Product, Quotation, ToolExecutionLog
from backend.routes import catalog, customers, quotations
from backend.schemas import (
    CustomerInput, OwnerQuote, ProductInput, QuoteAction, QuoteLine, RuleInput, StockInput,
)
from backend.seed import seed


@pytest.fixture
def db(tmp_path):
    engine, sessions = database(tmp_path / "test.sqlite3")
    Base.metadata.create_all(engine)
    with sessions() as session:
        seed(session)
        yield session
    engine.dispose()


def cart(quantity, product_id=101):
    return [QuoteLine(product_id=product_id, quantity=quantity)]


def test_seed_idempotent_and_product_roundtrip(db):
    record = db.get(BusinessSettings, 1)
    record.config = record.config | {"agent_name": "Jack", "greeting": record.config["greeting"].replace("Maya", "Jack")}
    db.commit()
    seed(db)
    assert record.config["agent_name"] == "Maya" and "I'm Maya" in record.config["greeting"]
    assert db.scalar(select(func.count(Product.id))) == 128
    db.rollback()
    payload = ProductInput(sku="temp-001", name="Test item", category_id=1, quantity=12, price_paise=19999)
    product = catalog.add_product(payload, db)
    assert product["sku"] == "TEMP-001"
    result = catalog.edit_product(product["id"], payload.model_copy(update={"quantity": 14, "price_paise": 24900}), db)
    assert result["quantity"] == 14 and result["price_paise"] == 24900
    assert len(catalog.product_details(product["id"], db)["history"]) == 2
    db.rollback()
    catalog.archive_product(product["id"], db)
    with pytest.raises(BusinessError, match="archived"):
        calculate(db, cart(1, product["id"]))


def test_inventory_adjustment_validates_without_changing_stock(db):
    with pytest.raises(BusinessError, match="Resulting stock"):
        catalog.adjust_stock(101, StockInput(delta=-151), db)
    db.rollback()
    assert catalog.adjust_stock(101, StockInput(delta=-132), db)["quantity"] == 18
    with pytest.raises(BusinessError, match="18 available"):
        calculate(db, cart(25))


@pytest.mark.parametrize(("quantity", "bps"), [(9, 0), (10, 500), (24, 500), (25, 1000), (49, 1000), (50, 1500), (99, 1500), (100, 2000)])
def test_discount_boundaries(db, quantity, bps):
    assert calculate(db, cart(quantity))["items"][0]["discount_bps"] == bps


def test_rule_precedence_dates_and_overlap(db):
    def write_rule(**values):
        rule = RuleInput(name="Extra discount", min_quantity=10, max_quantity=25, discount_bps=900, **values)
        return save_rule(db, rule.model_dump(mode="json"))

    category_rule = write_rule(category_id=1)
    assert calculate(db, cart(23))["items"][0]["rule_ids"] == [category_rule["id"]]
    product_rule = write_rule(product_id=101)
    assert calculate(db, cart(23))["items"][0]["rule_ids"] == [product_rule["id"]]
    with pytest.raises(BusinessError, match="overlaps"):
        write_rule(product_id=101)
    write_rule(product_id=101, ends_on=date.today() - timedelta(days=1), active=False)
    assert calculate(db, cart(23))["items"][0]["rule_ids"] == [product_rule["id"]]


def test_exact_demo_values_and_no_stale_stock_or_price(db):
    result = calculate(db, cart(23))
    line = result["items"][0]
    assert line["subtotal_paise"] == 1_955_000
    assert line["discount_paise"] == 97_750
    assert line["before_tax_paise"] == 1_857_250
    assert line["next_tier"]["quantity"] == 25
    assert line["next_tier"]["additional_units"] == 2
    assert line["next_tier"]["before_tax_paise"] == 1_912_500
    assert line["tax_paise"] == 334_305
    assert line["total_paise"] == 2_191_555
    db.rollback()
    product = require(db, Product, 101)
    product.price_paise = 90000
    product.quantity = 18
    db.commit()
    with pytest.raises(BusinessError) as issue:
        calculate(db, cart(25))
    assert issue.value.details["available_quantity"] == 18
    assert issue.value.details["unit_price_paise"] == 90000
    new = calculate(db, cart(15))
    assert new["before_tax_paise"] == 1_282_500
    assert new["items"][0]["next_tier"] is None


def test_duplicate_product_lines_validate_total_stock(db):
    with pytest.raises(BusinessError, match="150 available"):
        calculate(db, cart(80) + cart(80))


def test_snapshot_persistence_idempotency_and_approval_revalidation(db):
    customer = customers.add_customer(CustomerInput(name="Demo buyer", email="buyer@example.com"), db)
    payload = OwnerQuote(customer_id=customer["id"], items=cart(25), request_id="a-test-request")
    quote = quotations.add_quotation(payload, db)
    duplicate = quotations.add_quotation(payload, db)
    assert duplicate["id"] == quote["id"]
    assert db.scalar(select(func.count(Quotation.id))) == 1
    assert require(db, Product, 101).quantity == 150
    product = require(db, Product, 101)
    product.price_paise = 90000
    db.commit()
    historic = quote_record(db, require(db, Quotation, quote["id"]))
    assert historic["items"][0]["unit_price_paise"] == 85000
    db.rollback()
    with pytest.raises(BusinessError, match="Pricing or currency changed"):
        quotations.quote_status(quote["id"], QuoteAction(status="Approved"), db)
    db.rollback()
    pdf = quotations.quote_pdf(quote["id"], db)
    assert pdf.body.startswith(b"%PDF-")
    assert len(pdf.body) > 1000


def test_agent_validation_authorization_and_session_isolation(db):
    first = agent.start_session(db)
    second = agent.start_session(db)
    call = require(db, agent.CallSession, first["id"])
    _, invalid = agent.run_tool(db, call, "check_inventory", {"product_id": 101, "required_quantity": -1}, set())
    assert not invalid["success"]
    _, forbidden = agent.run_tool(db, call, "update_product", {"product_id": 101, "price": 0}, set())
    assert not forbidden["success"]
    _, disabled = agent.run_tool(db, call, "get_product_details", {"product_id": 101}, {"get_product_details"})
    assert not disabled["success"]
    _, other_session = agent.run_tool(db, call, "generate_call_summary", {"session_id": second["id"]}, set())
    assert not other_session["success"]
    assert db.scalar(select(func.count(ToolExecutionLog.id)).where(ToolExecutionLog.session_id == second["id"])) == 0
    assert require(db, Product, 101).price_paise == 85000


def test_agent_confirmed_contact_quote_and_lead(db):
    call = require(db, agent.CallSession, agent.start_session(db)["id"])
    result, event = agent.run_tool(db, call, "create_customer", {"name": "Demo buyer", "email": "buyer@example.com"}, set())
    assert event["success"] and result["confirmation_required"]
    assert event["arguments"]["email"] == "[contact details omitted]"
    assert db.scalar(select(func.count(Customer.id))) == 0
    with pytest.raises(BusinessError, match="no longer available"):
        agent.confirm(db, call, "unrelated token", True)
    agent.confirm(db, call, agent.public_pending(call)["token"], True)
    duplicate, event = agent.run_tool(db, call, "create_customer", {"name": "Demo buyer", "email": "buyer@example.com"}, set())
    assert not event["success"] and duplicate["details"]["customer_id"] == call.context["customer_id"]
    assert agent.public_pending(call) is None
    result, event = agent.run_tool(db, call, "create_quotation", {
        "customer_id": call.context["customer_id"], "items": [{"product_id": 101, "quantity": 25}],
    }, set())
    assert event["success"] and result["preview"]["before_tax_paise"] == 1_912_500
    assert db.scalar(select(func.count(Quotation.id))) == 0
    token = agent.public_pending(call)["token"]
    confirmation = agent.confirm(db, call, token, True)
    assert confirmation["context"]["quotation_id"]
    with pytest.raises(BusinessError, match="no longer available"):
        agent.confirm(db, call, token, True)
    assert db.scalar(select(func.count(Quotation.id))) == 1
    lead = db.scalar(select(Lead))
    assert lead.status == "Qualified" and lead.quotation_id == confirmation["context"]["quotation_id"]
    ended = agent.end_session(db, call)
    assert ended["summary"]["quotation_id"] == lead.quotation_id


def test_knowledge_upload_reindex_retrieve_and_delete(db, tmp_path, monkeypatch):
    monkeypatch.setenv("RAG_MODE", "lexical")
    kb = Knowledge(tmp_path)
    before = kb.search(db, "What is the warranty policy?", 3)
    assert before["mode"] == "lexical"
    assert "12-month" in before["chunks"][0]["text"]
    uploaded = kb.upload(db, "demo.md", b"Calibration of the Quasar requires a reference tone of 500 Hz.")
    assert uploaded["chunks"] == 1
    assert kb.reindex(db)["chunks"] == 4
    found = kb.search(db, "Quasar calibration", 2)
    assert found["chunks"][0]["source"] == "demo.md"
    assert not kb.search(db, "Gobbledygook unrelated", 2)["chunks"]
    kb.delete(db, uploaded["id"])
    assert not kb.search(db, "Quasar calibration", 2)["chunks"]


def test_semantic_faiss_when_model_is_installed(db, tmp_path, monkeypatch):
    monkeypatch.setenv("RAG_MODE", "semantic")
    kb = Knowledge(tmp_path)
    try:
        kb.semantic_model()
    except BusinessError:
        pytest.skip("Install FAISS and cache the configured Sentence Transformers model to run this test")
    result = kb.search(db, "How long is coverage for defective keyboards?", 3)
    assert result["mode"] == "semantic"
    assert "Warranty" in result["chunks"][0]["source"]
    assert (tmp_path / "knowledge.faiss").exists()
