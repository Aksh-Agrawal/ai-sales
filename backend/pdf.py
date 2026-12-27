from html import escape
from io import BytesIO


def money(minor, currency):
    return f"{currency} {minor // 100:,}.{minor % 100:02d}"


def quote_lines(quote):
    fmt = lambda amount: money(amount, quote["currency"])
    customer = quote["customer_snapshot"]
    yield quote["business_snapshot"]["name"]
    yield quote["business_snapshot"]["contact"]
    yield f"Quotation {quote['id']} | {quote['status']}"
    yield f"Issued {quote['created_at'][:10]}  •  Valid until {quote['expires_at'][:10]}"
    yield f"Prepared for {customer['name']}" + (f"  •  {customer['company']}" if customer.get("company") else "")
    yield "  •  ".join(value for value in (customer.get("email"), customer.get("phone")) if value)
    yield ""
    for item in quote["items"]:
        yield f"{item['name']} ({item['sku']})"
        yield f"{item['quantity']} × {fmt(item['unit_price_paise'])}  •  Discount {item['discount_bps'] / 100:g}%  •  {fmt(item['total_paise'])} incl. tax"
    yield ""
    yield f"Subtotal  {fmt(quote['subtotal_paise'])}"
    yield f"Discount  {fmt(quote['discount_paise'])}"
    yield f"Before tax  {fmt(quote['subtotal_paise'] - quote['discount_paise'])}"
    yield f"Tax  {fmt(quote['tax_paise'])}"
    yield f"Total  {fmt(quote['total_paise'])}"
    yield ""
    yield "This quotation is subject to availability and does not reserve stock."


def order_lines(order):
    fmt = lambda amount: money(amount, order["currency"])
    customer = order["customer_snapshot"]
    yield order["business_snapshot"]["name"]
    yield order["business_snapshot"]["contact"]
    yield f"Order {order['id']} | {order['status']}"
    yield f"Placed {order['created_at'][:10]} from quotation {order['quotation_id']}"
    yield f"For {customer['name']}" + (f", {customer['company']}" if customer.get("company") else "")
    yield ""
    for item in order["items"]:
        yield f"{item['quantity']} × {item['name']} ({item['sku']})  {fmt(item['total_paise'])} incl. tax"
    yield ""
    yield f"Total  {fmt(order['total_paise'])} including {fmt(order['tax_paise'])} tax"
    for payment in order["payments"]:
        label = "Received" if payment["amount_paise"] > 0 else "Refunded"
        yield f"{label} {payment['created_at'][:10]} by {payment['method']}  {fmt(abs(payment['amount_paise']))}"
    yield f"Balance due  {fmt(max(order['balance_paise'], 0))}"
    if order["tracking"]:
        yield f"Dispatch details: {order['tracking']}"
    yield ""
    yield "This is an order summary, not a GST tax invoice."


def render_quote(quote):
    return render(f"Quotation {quote['id']}", list(quote_lines(quote)))


def render_order(order):
    return render(f"Order {order['id']}", list(order_lines(order)))


def render(title, lines):
    try:
        from reportlab.lib import colors
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
    except ImportError:
        return render_with_mupdf(lines)
    output = BytesIO()
    document = SimpleDocTemplate(output, title=title)
    styles = getSampleStyleSheet()
    styles["Heading1"].textColor = colors.HexColor("#322675")
    elements = [
        Paragraph(escape(value), styles["Heading1" if index in {0, 2} else "Normal"]) if value else Spacer(1, 12)
        for index, value in enumerate(lines)
    ]
    document.build(elements)
    return output.getvalue()


def render_with_mupdf(lines):
    import pymupdf

    story = pymupdf.Story(
        "".join(f"<{'h2' if index in {0, 2} else 'p'}>{escape(value)}</{'h2' if index in {0, 2} else 'p'}>"
                for index, value in enumerate(lines))
    )
    output = BytesIO()
    writer = pymupdf.DocumentWriter(output)
    media = pymupdf.paper_rect("a4")
    area = media + (50, 50, -50, -50)
    more = True
    while more:
        device = writer.begin_page(media)
        more, _ = story.place(area)
        story.draw(device)
        writer.end_page()
    writer.close()
    return output.getvalue()
