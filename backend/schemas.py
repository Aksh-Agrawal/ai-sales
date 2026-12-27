from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


ID = Annotated[int, Field(gt=0)]
Units = Annotated[int, Field(ge=1, le=1_000_000)]
Stock = Annotated[int, Field(ge=0, le=1_000_000)]
Paise = Annotated[int, Field(ge=0, le=1_000_000_000)]
Bps = Annotated[int, Field(ge=0, le=10000)]
Name = Annotated[str, Field(min_length=1, max_length=120)]
Note = Annotated[str, Field(max_length=200)]
Text = Annotated[str, Field(min_length=1, max_length=4000)]
Statuses = Literal["New", "Contacted", "Qualified", "Quotation sent", "Negotiation", "Converted", "Lost"]
QuoteStatus = Literal["Draft", "Pending approval", "Approved", "Rejected", "Expired", "Accepted"]


class CategoryInput(Input):
    name: Annotated[str, Field(min_length=1, max_length=80)]


class ProductInput(Input):
    sku: Annotated[str, Field(min_length=1, max_length=64)]
    name: Name
    category_id: ID
    brand: Annotated[str, Field(max_length=80)] = ""
    description: Annotated[str, Field(max_length=4000)] = ""
    specs: Annotated[str, Field(max_length=4000)] = ""
    price_paise: Paise
    quantity: Stock
    moq: Units = 1
    low_stock: Stock = 10
    gst_bps: Bps = 0
    active: bool = True

    @field_validator("sku")
    @classmethod
    def normalize_sku(cls, value):
        return value.upper()


class StockInput(Input):
    delta: Annotated[int, Field(ge=-1_000_000, le=1_000_000)]
    reason: Annotated[str, Field(min_length=1, max_length=200)] = "Manual adjustment"


class RuleInput(Input):
    name: Name
    category_id: ID | None = None
    product_id: ID | None = None
    min_quantity: Units
    max_quantity: Units | None = None
    discount_bps: Bps
    starts_on: date | None = None
    ends_on: date | None = None
    active: bool = True

    @model_validator(mode="after")
    def validate_range(self):
        if self.category_id and self.product_id:
            raise ValueError("Choose a product, a category, or the whole business")
        if self.max_quantity is not None and self.max_quantity < self.min_quantity:
            raise ValueError("Maximum quantity must be at least the minimum")
        if self.starts_on and self.ends_on and self.starts_on > self.ends_on:
            raise ValueError("End date must be on or after the start date")
        return self


class QuoteLine(Input):
    product_id: ID
    quantity: Units


class QuoteInput(Input):
    items: Annotated[list[QuoteLine], Field(min_length=1, max_length=30)]

    @model_validator(mode="after")
    def check_total_units(self):
        if sum(item.quantity for item in self.items) > 1_000_000:
            raise ValueError("A quotation can include at most 1,000,000 total units")
        return self


class QuoteCreate(QuoteInput):
    customer_id: ID


class OwnerQuote(QuoteCreate):
    request_id: Annotated[str, Field(min_length=8, max_length=64)]


class QuoteAction(Input):
    status: QuoteStatus
    note: Note = ""


class AcceptInput(Input):
    name: Name


class DeclineInput(Input):
    message: Annotated[str, Field(min_length=1, max_length=1000)]


class OrderAction(Input):
    status: Literal["Packed", "Dispatched", "Delivered", "Cancelled"]
    note: Note = ""


class PaymentInput(Input):
    amount_paise: Annotated[int, Field(gt=0, le=1_000_000_000_000)]
    kind: Literal["payment", "refund"] = "payment"
    method: Literal["UPI", "Bank transfer", "Cash", "Card", "Cheque", "Other"]
    reference: Annotated[str, Field(max_length=120)] = ""
    request_id: Annotated[str, Field(min_length=8, max_length=64)]


class LoginInput(Input):
    # Keep the password exactly as typed.
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)
    password: Annotated[str, Field(min_length=1, max_length=200)]


class CustomerInput(Input):
    name: Name
    email: Annotated[str, Field(max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")] | None = None
    phone: Annotated[str, Field(min_length=7, max_length=32, pattern=r"^[0-9+(). -]+$")] | None = None
    company: Annotated[str, Field(max_length=120)] = ""

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value):
        return value.lower() if value else None

    @field_validator("phone")
    @classmethod
    def normalize_phone(cls, value):
        if value:
            digits = "".join(char for char in value if char.isdigit())
            if not 7 <= len(digits) <= 15:
                raise ValueError("Phone must contain 7 to 15 digits")
            return ("+" if value.startswith("+") else "") + digits
        return None

    @model_validator(mode="after")
    def require_contact(self):
        if not (self.email or self.phone):
            raise ValueError("An email or phone number is required")
        return self


class LeadInput(Input):
    customer_id: ID
    requirements: Text
    budget_paise: Paise | None = None
    expected_purchase_date: date | None = None
    interests: list[QuoteLine] = Field(default_factory=list, max_length=30)


class LeadDetail(Input):
    requirements: Text | None = None
    budget_paise: Paise | None = None
    expected_purchase_date: date | None = None
    follow_up_date: date | None = None
    interests: list[QuoteLine] | None = Field(None, max_length=30)
    status: Statuses | None = None


class SettingsInput(Input):
    name: Name = "Nova Electronics"
    description: str = Field("Fictional electronics wholesaler and retailer", max_length=4000)
    industry: str = Field("Electronics wholesale and retail", max_length=120)
    contact: str = Field("sales@nova.example", max_length=250)
    hours: str = Field("Monday–Saturday, 9 AM–6 PM IST", max_length=250)
    currency: str = Field("INR", pattern=r"^[A-Z]{3}$")
    agent_name: Name = "Maya"
    greeting: Text = "Hi, I'm Maya, Nova Electronics' AI sales assistant. What are you shopping for today?"
    personality: Text = "Warm, professional, and concise."
    language: Literal["en-IN", "en-US", "hi-IN"] = "en-IN"
    sales_policy: str = Field("Quotes expire in seven days. Stock is subject to availability.", max_length=4000)
    payment_details: str = Field("", max_length=1000)
    disabled_tools: list[str] = Field(default_factory=list, max_length=30)
    max_discount_bps: Bps = 2000
    stack_discounts: bool = False
    require_quote_approval: bool = True
    lead_intent_points: int = Field(35, ge=0, le=100)
    lead_budget_points: int = Field(25, ge=0, le=100)
    lead_quantity_points: int = Field(20, ge=0, le=100)
    lead_timeline_points: int = Field(20, ge=0, le=100)
    lead_bulk_quantity: Units = 10


class SearchInput(Input):
    query: Text
    top_k: int = Field(4, ge=1, le=12)


class SpeechInput(Input):
    text: str = Field(min_length=1, max_length=480)


class TurnInput(Input):
    text: Text
    request_id: str = Field(min_length=8, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")


class ConfirmationInput(Input):
    token: str = Field(min_length=16, max_length=64)
    accepted: bool


class ResetInput(Input):
    confirmation: Literal["RESET DEMO", "START EMPTY"]
