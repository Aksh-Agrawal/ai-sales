import hashlib

from sqlalchemy import select

from .db import DATA_DIR, Sessions, engine, migrate
from .models import BusinessSettings, Category, DiscountRule, Document, DocumentChunk, Product
from .schemas import SettingsInput

CATALOG = {
    "Keyboards": ("KBD", ["Wired Office Keyboard", "Compact Mechanical Keyboard", "Bluetooth Travel Keyboard", "Full-size Silent Keyboard"], 599, 249, "ANSI layout, multimedia keys, 1.5 m cable or 2.4 GHz receiver"),
    "Computer mice": ("MSE", ["Silent Wireless Mouse", "Wired Optical Mouse", "Ergonomic Vertical Mouse", "Precision Gaming Mouse"], 299, 139, "Adjustable 800–2400 DPI, optical tracking, ambidextrous or ergonomic shell"),
    "Monitors": ("MON", ["22-inch FHD Display", "24-inch IPS Display", "27-inch QHD Display", "24-inch Office Monitor"], 6199, 749, "HDMI input, VESA 75 mm mounting, 60–100 Hz refresh rate"),
    "Laptop accessories": ("LAP", ["Foldable Laptop Riser", "Aluminium Notebook Stand", "Laptop Cooling Pad", "Padded Laptop Sleeve"], 399, 129, "Fits 13–16-inch laptops, compact footprint, reinforced contact points"),
    "USB hubs": ("HUB", ["4-Port USB 3 Hub", "USB-C Travel Dock", "7-in-1 USB-C Adapter", "Powered USB-A Hub"], 649, 229, "USB 3 data up to 5 Gbps, host powered or external power input"),
    "Headphones": ("HDP", ["Wireless Stereo Headset", "Wired On-ear Headphones", "Bluetooth ANC Headphones", "USB Office Headset"], 699, 289, "40 mm drivers, integrated microphone, inline or onboard controls"),
    "Speakers": ("SPK", ["USB Desktop Speakers", "Portable Bluetooth Speaker", "Compact Soundbar", "Stereo Multimedia Speakers"], 549, 249, "Stereo playback, 3.5 mm or Bluetooth input, 5–20 W output"),
    "Storage devices": ("SSD", ["512 GB External SSD", "256 GB USB Flash Drive", "1 TB Portable Hard Drive", "2 TB External SSD"], 1299, 719, "USB 3.2 interface, backward-compatible USB connectivity"),
    "Webcams": ("CAM", ["720p USB Webcam", "1080p Autofocus Webcam", "Wide-angle Conference Camera", "Full HD Privacy Webcam"], 1099, 379, "30 fps video, built-in microphone, adjustable monitor mount"),
    "Networking equipment": ("NET", ["Dual-band Wi-Fi Router", "5-Port Gigabit Switch", "USB Wi-Fi Adapter", "Cat6 Patch Cable Kit"], 499, 309, "Gigabit Ethernet or dual-band 2.4/5 GHz wireless connectivity"),
    "Chargers": ("CHG", ["20 W USB-C Charger", "45 W GaN Charger", "65 W USB-C PD Adapter", "Dual-port Travel Charger"], 449, 179, "USB Power Delivery, overcurrent protection, 100–240 V input"),
    "Computer peripherals": ("PER", ["USB Numeric Keypad", "Extended Desk Mat", "USB Card Reader", "Bluetooth Presenter"], 349, 129, "Plug-and-play accessory, Windows and macOS compatibility"),
}

FEATURED = [
    ("Wireless Keyboard", "Keyboards", 850, 150, "2.4 GHz USB receiver, full-size 104-key layout, spill-resistant keys, AA power"),
    ("Wireless Mouse", "Computer mice", 450, 320, "2.4 GHz USB receiver, 1600 DPI optical sensor, silent switches"),
    ("24-inch Monitor", "Monitors", 8500, 45, "24-inch IPS, 1920 × 1080, 75 Hz, HDMI and VESA mounting"),
    ("USB-C Hub", "USB hubs", 1200, 95, "USB-C input, HDMI 4K at 30 Hz, 2 USB-A 3.0 ports, 60 W PD pass-through"),
    ("Laptop Stand", "Laptop accessories", 750, 80, "Adjustable aluminium stand, rubber feet, fits 13–16-inch laptops"),
    ("Bluetooth Headphones", "Headphones", 1500, 120, "Bluetooth 5.3, 40 mm drivers, 24-hour playback, built-in microphone"),
    ("HD Webcam", "Webcams", 2200, 55, "1080p at 30 fps, privacy shutter, dual microphones, USB-A"),
    ("1 TB External SSD", "Storage devices", 6500, 35, "USB 3.2 Gen 2, up to 1,050 MB/s read, USB-C cable"),
]

POLICIES = {
    "Nova Electronics · Warranty Policy.txt": "Warranty policy. Nova Electronics provides a 12-month limited warranty on keyboards, mice, USB hubs and most electronic accessories from the invoice date. Monitors and external SSDs carry a 24-month limited warranty. The warranty covers manufacturing defects under normal use. It excludes accidental damage, liquid damage, misuse and unauthorized repairs. To file a warranty claim, contact sales@nova.example with the invoice, SKU and a description of the problem.",
    "Nova Electronics · Returns Policy.txt": "Returns policy. Eligible retail purchases may be returned within seven calendar days of delivery. Keep the original packaging, accessories and invoice. Business bulk returns require prior written approval. A defective item can be assessed for replacement or warranty service.",
    "Nova Electronics · Delivery and Terms.txt": "Delivery policy. Orders with available stock usually dispatch within two business days after payment confirmation. Standard domestic delivery takes three to seven business days after dispatch. Quotes are valid for seven days. A quotation does not reserve stock or confirm an order. Bulk delivery timing is confirmed by a sales representative.",
}


def seed(db, demo=True):
    existing = db.get(BusinessSettings, 1)
    if existing:
        previous_greeting = "Hi, I'm Jack, Nova Electronics' AI sales assistant. What are you shopping for today?"
        if existing.config.get("agent_name") == "Jack" and existing.config.get("greeting") == previous_greeting:
            defaults = SettingsInput()
            existing.config = existing.config | {"agent_name": defaults.agent_name, "greeting": defaults.greeting}
            db.commit()
        return
    if not demo:
        db.add(BusinessSettings(id=1, config=SettingsInput(
            name="My business", description="", industry="", contact="", hours="",
            greeting="Hi, I'm Maya, the sales assistant. What are you looking for today?",
        ).model_dump()))
        db.commit()
        return
    db.add(BusinessSettings(id=1, config=SettingsInput().model_dump()))
    categories = {}
    for label in CATALOG:
        category = Category(name=label)
        db.add(category)
        categories[label] = category
    db.flush()
    for index, (name, label, price, stock, specs) in enumerate(FEATURED, 101):
        db.add(Product(
            id=index, sku=f"NOVA-{CATALOG[label][0]}-{index}", name=name, category_id=categories[label].id,
            brand="Nova", description=f"{name} for retail, office and bulk purchasing.",
            specs=specs, price_paise=price * 100, quantity=stock, moq=1, low_stock=10, gst_bps=1800,
        ))
    editions = ["Essential", "Plus", "Pro"]
    brands = ["Nova", "Altura", "CircuitWorks", "Vetra"]
    for group, (label, (prefix, names, base, step, specs)) in enumerate(CATALOG.items()):
        for index in range(10):
            brand = brands[(group + index // len(names)) % len(brands)]
            edition = editions[index // len(names)]
            stock = 38 + (group * 43 + index * 31) % 180
            if (group * 10 + index) % 29 == 0:
                stock = 0
            elif (group * 10 + index) % 13 == 0:
                stock = 4 + group % 5
            name = f"{names[index % len(names)]} {edition}"
            db.add(Product(
                sku=f"{brand[:3].upper()}-{prefix}-{index + 1:03}", name=name, category_id=categories[label].id,
                brand=brand, description=f"{brand} {name}, suitable for business and home use.",
                specs=specs, price_paise=(base + step * index) * 100, quantity=stock, moq=1 if index < 8 else 2,
                low_stock=10, gst_bps=1800,
            ))
    for low, high, percent in [(1, 9, 0), (10, 24, 5), (25, 49, 10), (50, 99, 15), (100, None, 20)]:
        db.add(DiscountRule(
            name=f"Bulk {low}–{high}" if high else f"Bulk {low}+", min_quantity=low,
            max_quantity=high, discount_bps=percent * 100, active=True,
        ))
    for name, content in POLICIES.items():
        doc = Document(name=name, digest=hashlib.sha256(content.encode()).hexdigest())
        db.add(doc)
        db.flush()
        db.add(DocumentChunk(document_id=doc.id, page=None, text=content))
    db.commit()


def initialize():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    migrate(engine)
    with Sessions() as db:
        seed(db)


if __name__ == "__main__":
    initialize()
    with Sessions() as db:
        print(f"BizVoice initialized at {DATA_DIR} with {len(db.scalars(select(Product.id)).all())} products")
