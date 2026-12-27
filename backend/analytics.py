from collections import Counter
from datetime import timedelta

from sqlalchemy import case, func, select

from .db import now, row
from .models import (
    CallSession, Category, DiscountRule, Lead, Message, Order, Payment, Product, Quotation, ToolExecutionLog,
)


def dashboard(db):
    products = list(db.execute(select(Product, Category.name).join(Category).where(Product.active.is_(True))))
    distribution = Counter()
    for product, name in products:
        distribution[name] += product.quantity
    short_stock = [row(product) | {"category": name} for product, name in products if product.quantity <= product.low_stock]
    short_stock.sort(key=lambda product: (product["quantity"], product["name"]))

    dates = [now().date() - timedelta(days=offset) for offset in range(6, -1, -1)]

    def per_day(column, value, *joins, where=()):
        day = func.date(column)
        statement = select(day, value).where(day >= dates[0].isoformat(), *where).group_by(day)
        for target, condition in joins:
            statement = statement.join(target, condition)
        found = dict(db.execute(statement).all())
        return [{"name": date.isoformat(), "value": found.get(date.isoformat(), 0)} for date in dates]

    enquired = CallSession.id.in_(select(Message.session_id).where(Message.role == "user"))
    leads = Counter(dict(db.execute(select(Lead.status, func.count()).group_by(Lead.status)).all()))
    expired = Quotation.expires_at <= now()
    quotes, open_value, won, lost = db.execute(select(
        func.count(Quotation.id),
        func.coalesce(func.sum(case((Quotation.status.in_(("Draft", "Pending approval", "Approved")) & ~expired, Quotation.total_paise))), 0),
        func.count(case((Quotation.status == "Accepted", 1))),
        func.count(case(((Quotation.status == "Rejected") | ((Quotation.status != "Accepted") & expired), 1))),
    )).one()
    live = Order.status != "Cancelled"
    order_quote = (Quotation, Quotation.id == Order.quotation_id)
    order_count, sales = db.execute(
        select(func.count(Order.id), func.coalesce(func.sum(Quotation.total_paise), 0)).join(*order_quote).where(live)
    ).one()
    collected = db.scalar(select(func.coalesce(func.sum(Payment.amount_paise), 0)).join(Order, Order.id == Payment.order_id).where(live))
    used = db.execute(select(ToolExecutionLog.tool, func.count(), func.count(case((ToolExecutionLog.success.is_(True), 1))))
                      .group_by(ToolExecutionLog.tool).order_by(func.count().desc())).all()
    successes = sum(succeeded for _, _, succeeded in used)
    requested_name = ToolExecutionLog.result["product_name"].as_string()
    requested = db.execute(
        select(requested_name, func.count()).where(ToolExecutionLog.tool == "check_inventory", ToolExecutionLog.success.is_(True))
        .group_by(requested_name).order_by(func.count().desc()).limit(8)
    )
    today = now().date().isoformat()
    active_discounts = [
        rule for rule in db.scalars(select(DiscountRule).where(DiscountRule.active.is_(True)))
        if (not rule.starts_on or rule.starts_on <= today) and (not rule.ends_on or rule.ends_on >= today)
    ]
    return {
        "metrics": {
            "products": len(products), "categories": db.scalar(select(func.count(Category.id))),
            "units": sum(p.quantity for p, _ in products), "inventory_paise": sum(p.quantity * p.price_paise for p, _ in products),
            "low_stock": sum(0 < p["quantity"] for p in short_stock),
            "out_of_stock": sum(p["quantity"] == 0 for p in short_stock),
            "discounts": len(active_discounts),
            "enquiries": db.scalar(select(func.count(CallSession.id)).where(enquired)),
            "qualified_leads": sum(leads[stage] for stage in ["Qualified", "Quotation sent", "Negotiation", "Converted"]),
            "quotations": quotes, "quotation_paise": open_value,
            "orders": order_count, "sales_paise": sales, "collected_paise": collected, "outstanding_paise": sales - collected,
            "win_rate": round(100 * won / (won + lost)) if won + lost else None,
            "completed_calls": db.scalar(select(func.count(CallSession.id)).where(CallSession.ended_at.is_not(None))),
            "average_latency_ms": db.scalar(select(func.avg(Message.latency_ms))),
            "successful_tools": successes, "failed_tools": sum(total for _, total, _ in used) - successes,
        },
        "stock": [{"name": k, "value": v} for k, v in distribution.most_common()],
        "low_stock_products": short_stock[:8],
        "requests": [{"name": name, "value": total} for name, total in requested],
        "enquiries": per_day(CallSession.started_at, func.count(CallSession.id), where=(enquired,)),
        "sales": per_day(Order.created_at, func.sum(Quotation.total_paise), order_quote, where=(live,)),
        "leads": [{"name": name, "value": leads[name]} for name in ["New", "Contacted", "Qualified", "Quotation sent", "Negotiation", "Converted", "Lost"]],
        "tool_usage": [{"name": name, "value": total} for name, total, _ in used[:12]],
        "recent_activity": [row(log) for log in db.scalars(select(ToolExecutionLog).order_by(ToolExecutionLog.id.desc()).limit(5))],
    }
