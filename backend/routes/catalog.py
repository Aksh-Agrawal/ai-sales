import csv
import io
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from fastapi import APIRouter, File, Query, UploadFile
from fastapi.responses import Response
from pydantic import ValidationError
from sqlalchemy import func, or_, select

from ..commerce import BusinessError, require, save_rule, write_product
from ..db import row
from ..models import Category, DiscountRule, InventoryMovement, Product
from ..schemas import CategoryInput, ProductInput, RuleInput, StockInput
from . import DB, write_lock

router = APIRouter(prefix="/api", tags=["Catalog"])


@router.get("/categories")
def categories(db: DB):
    return [row(item) for item in db.scalars(select(Category).order_by(Category.name))]


@router.post("/categories", status_code=201)
def add_category(payload: CategoryInput, db: DB):
    write_lock(db)
    if db.scalar(select(Category).where(func.lower(Category.name) == payload.name.lower())):
        raise BusinessError("This category already exists", 409)
    record = Category(name=payload.name)
    db.add(record)
    db.commit()
    return row(record)


@router.put("/categories/{category_id}")
def edit_category(category_id: int, payload: CategoryInput, db: DB):
    write_lock(db)
    record = require(db, Category, category_id)
    if db.scalar(select(Category).where(func.lower(Category.name) == payload.name.lower(), Category.id != category_id)):
        raise BusinessError("This category already exists", 409)
    record.name = payload.name
    db.commit()
    return row(record)


@router.delete("/categories/{category_id}")
def remove_category(category_id: int, db: DB):
    write_lock(db)
    record = require(db, Category, category_id)
    if any(db.scalar(select(model.id).where(model.category_id == category_id).limit(1)) for model in (Product, DiscountRule)):
        raise BusinessError("Move products and remove discount rules from this category first", 409)
    db.delete(record)
    db.commit()
    return {"deleted": True}


@router.get("/products")
def products(db: DB, q: str = Query("", max_length=160), category_id: int | None = None,
             stock: str = "", sort: str = "", page: int = Query(1, ge=1), size: int = Query(12, ge=1, le=250)):
    stmt = select(Product, Category.name).join(Category)
    if stock == "archived":
        stmt = stmt.where(Product.active.is_(False))
    else:
        stmt = stmt.where(Product.active.is_(True))
    if q:
        stmt = stmt.where(or_(*(column.icontains(q, autoescape=True) for column in (Product.name, Product.sku, Product.brand))))
    if category_id is not None:
        stmt = stmt.where(Product.category_id == category_id)
    if stock == "low":
        stmt = stmt.where(Product.quantity > 0, Product.quantity <= Product.low_stock)
    elif stock == "out":
        stmt = stmt.where(Product.quantity == 0)
    elif stock == "available":
        stmt = stmt.where(Product.quantity > Product.low_stock)
    choices = {
        "price_asc": Product.price_paise.asc(), "price_desc": Product.price_paise.desc(),
        "quantity_asc": Product.quantity.asc(), "quantity_desc": Product.quantity.desc(),
        "name": Product.name.asc(),
    }
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    records = db.execute(stmt.order_by(choices.get(sort, Product.id.asc()), Product.id).offset((page - 1) * size).limit(size))
    return {"total": total, "page": page, "size": size, "items": [row(p) | {"category": name} for p, name in records]}


CSV_FIELDS = list(ProductInput.model_fields)
CSV_NUMBERS = {"category_id", "price_paise", "quantity", "moq", "low_stock", "gst_bps"}


@router.get("/products/export")
def export_products(db: DB):
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=CSV_FIELDS, extrasaction="ignore")
    writer.writeheader()
    for product in db.scalars(select(Product).order_by(Product.id)):
        data = row(product)
        # Spreadsheet programs can interpret user-controlled text as formulas.
        writer.writerow({key: "'" + value if isinstance(value, str) and value[:1] in {"=", "+", "-", "@", "\t", "\r"} else value for key, value in data.items()})
    return Response(buffer.getvalue(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="bizvoice-products.csv"'})


def plain_columns(line, categories, db):
    """Accept a category name, a price in rupees and a GST percentage, the way shops keep them in a spreadsheet."""
    line = dict(line)
    for column, field in (("price", "price_paise"), ("gst", "gst_bps")):
        value = (line.pop(column, None) or "").strip().replace(",", "")
        if value:
            try:
                line[field] = str(int((Decimal(value) * 100).to_integral_value(ROUND_HALF_UP)))
            except (InvalidOperation, ValueError, OverflowError) as exc:
                raise BusinessError(f"{column} must be a number", 422) from exc
    name = (line.pop("category", None) or "").strip()
    if name:
        if name.casefold() not in categories:
            record = Category(name=CategoryInput(name=name).name)
            db.add(record)
            db.flush()
            categories[name.casefold()] = record.id
        line["category_id"] = str(categories[name.casefold()])
    return line


@router.post("/products/import")
def import_products(db: DB, file: UploadFile = File()):
    raw = file.file.read(2_000_001)
    if len(raw) > 2_000_000:
        raise BusinessError("CSV exceeds 2 MB", 413)
    write_lock(db)
    categories = {category.name.casefold(): category.id for category in db.scalars(select(Category))}
    try:
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
        columns = set(reader.fieldnames or [])
        complete = {"sku", "name", "quantity"} <= columns and columns & {"category", "category_id"} and columns & {"price", "price_paise"}
        if not complete or not columns <= {*CSV_FIELDS, "category", "price", "gst"}:
            raise BusinessError("Include the columns sku, name, category, price and quantity. "
                                "You can add gst, brand, description, specs, moq, low_stock and active.")
        rows = []
        for index, line in enumerate(reader, 2):
            if index > 1001 or None in line:
                raise BusinessError(f"CSV row {index} is invalid or exceeds the 1,000-row limit")
            try:
                line = plain_columns(line, categories, db)
                rows.append(ProductInput.model_validate({
                    key: value for key, value in line.items()
                    if value not in (None, "") or key not in CSV_NUMBERS | {"active"}
                }))
            except ValidationError as exc:
                raise BusinessError(f"CSV row {index}: {exc.errors()[0]['msg']}", 422) from exc
            except BusinessError as exc:
                raise BusinessError(f"CSV row {index}: {exc}", 422) from exc
    except (UnicodeDecodeError, csv.Error) as exc:
        raise BusinessError("Upload a valid UTF-8 CSV file", 422) from exc
    if not rows:
        raise BusinessError("CSV contains no product rows")
    for item in rows:
        existing = db.scalar(select(Product).where(Product.sku == item.sku))
        write_product(db, item.model_dump(), existing, "CSV import")
    db.commit()
    return {"imported": len(rows)}


@router.get("/products/{product_id}")
def product_details(product_id: int, db: DB):
    record = require(db, Product, product_id)
    movements = db.scalars(select(InventoryMovement).where(InventoryMovement.product_id == product_id).order_by(InventoryMovement.id.desc()).limit(100))
    return row(record) | {"history": [row(m) for m in movements], "category": require(db, Category, record.category_id).name}


@router.post("/products", status_code=201)
def add_product(payload: ProductInput, db: DB):
    write_lock(db)
    product = write_product(db, payload.model_dump(), reason="Product created")
    db.commit()
    return product


@router.put("/products/{product_id}")
def edit_product(product_id: int, payload: ProductInput, db: DB):
    write_lock(db)
    product = write_product(db, payload.model_dump(), require(db, Product, product_id))
    db.commit()
    return product


@router.post("/products/{product_id}/stock")
def adjust_stock(product_id: int, payload: StockInput, db: DB):
    write_lock(db)
    product = require(db, Product, product_id)
    values = ProductInput.model_validate({key: getattr(product, key) for key in ProductInput.model_fields} | {
        "quantity": product.quantity + payload.delta,
    }) if 0 <= product.quantity + payload.delta <= 1_000_000 else None
    if values is None:
        raise BusinessError("Resulting stock must be between 0 and 1,000,000", 422)
    result = write_product(db, values.model_dump(), product, payload.reason)
    db.commit()
    return result


@router.delete("/products/{product_id}")
def archive_product(product_id: int, db: DB):
    write_lock(db)
    product = require(db, Product, product_id)
    product.active = False
    db.commit()
    return row(product)


@router.get("/rules")
def rules(db: DB):
    return [row(rule) for rule in db.scalars(select(DiscountRule).order_by(DiscountRule.product_id, DiscountRule.category_id, DiscountRule.min_quantity))]


@router.post("/rules", status_code=201)
def add_rule(payload: RuleInput, db: DB):
    write_lock(db)
    result = save_rule(db, payload.model_dump(mode="json"))
    db.commit()
    return result


@router.put("/rules/{rule_id}")
def edit_rule(rule_id: int, payload: RuleInput, db: DB):
    write_lock(db)
    result = save_rule(db, payload.model_dump(mode="json"), require(db, DiscountRule, rule_id))
    db.commit()
    return result


@router.delete("/rules/{rule_id}")
def remove_rule(rule_id: int, db: DB):
    write_lock(db)
    db.delete(require(db, DiscountRule, rule_id))
    db.commit()
    return {"deleted": True}
