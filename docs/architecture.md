# Data model and API

## Code layout

| Part | Responsibility |
| --- | --- |
| `backend/routes/` | HTTP only: read the request, take the write lock, call the code below, commit |
| `backend/workflow.py` | The sale: allowed status changes, orders, stock moves, payments, lead stages, the Today list |
| `backend/commerce.py` | Catalog, discount rules, tax and quotation pricing |
| `backend/agent.py`, `sales_tools.py`, `sales_reply.py` | The voice agent and what it may do |
| `backend/auth.py` | Owner sign-in and the local-only rule |
| `backend/db.py` | Connection, backups, and adding new tables and columns to an existing database |

## Status changes

| Record | Path |
| --- | --- |
| Quotation | Pending approval → Approved → Accepted. It can be closed (Rejected) before it is accepted, and expires after seven days |
| Order | Confirmed → Packed → Dispatched → Delivered. It can be cancelled before dispatch |
| Lead | Qualified → Quotation sent → Converted. A request for changes sets Negotiation. A closed quotation or cancelled order sets Lost |

Writes take SQLite's write lock first, so two customers accepting at the same moment cannot both take the last units. Repeated acceptances and repeated payment requests return the first result.

## Database relationships

```mermaid
erDiagram
    direction TB
    CATEGORIES ||--o{ PRODUCTS : classifies
    PRODUCTS ||--o{ INVENTORY_MOVEMENTS : has
    PRODUCTS o|--o{ DISCOUNT_RULES : scopes
    CATEGORIES o|--o{ DISCOUNT_RULES : scopes
    PRODUCTS ||--o{ QUOTATION_ITEMS : references
    QUOTATIONS ||--o{ QUOTATION_ITEMS : contains
    CUSTOMERS o|--o{ QUOTATIONS : receives
    CUSTOMERS ||--o{ LEADS : owns
    CUSTOMERS ||--o{ APPROVAL_REQUESTS : requests
    CUSTOMERS ||--o{ SUPPORT_TICKETS : opens
    QUOTATIONS ||--o| ORDERS : becomes
    ORDERS ||--o{ ORDER_EVENTS : records
    ORDERS ||--o{ PAYMENTS : receives
    CALL_SESSIONS o|--o{ QUOTATIONS : generates
    CALL_SESSIONS o|--o{ LEADS : generates
    CALL_SESSIONS ||--o{ MESSAGES : records
    CALL_SESSIONS ||--o{ TOOL_EXECUTION_LOGS : audits
    CALL_SESSIONS ||--o{ TURNS : deduplicates
    DOCUMENTS ||--o{ DOCUMENT_CHUNKS : contains
```

`business_settings` is the singleton configuration record for this prototype. A discount rule with empty product and category scope applies to the entire business. Stock adjustments and price updates append inventory movements. An order keeps no copy of its lines. They stay on the accepted quotation, which can no longer change.

## REST and events

| Resource | Key routes |
| --- | --- |
| Status and statistics | `GET /api/health`, `GET /api/dashboard`, `GET /api/today` |
| Sign-in | `GET /api/auth`, `POST /api/login`, `POST /api/logout` |
| Catalog | `/api/products`, `/api/categories`, `POST /api/products/{id}/stock` |
| Quote operations | `/api/quotations`, `POST /api/quotations/calculate`, `POST /api/quotations/{id}/status`, `POST /api/quotations/{id}/share`, `GET /api/quotations/{id}/pdf` |
| Orders | `/api/orders`, `POST /api/orders/{id}/status`, `POST /api/orders/{id}/payments`, `GET /api/orders/{id}/pdf` |
| Customer link | `/api/public/quotes/{token}` with `/accept`, `/decline` and `/pdf` |
| Sales records | `/api/customers`, `/api/leads`, `/api/approvals`, `POST /api/tickets/{id}/resolve` |
| Knowledge | `/api/documents`, `POST /api/knowledge/search`, `POST /api/knowledge/reindex` |
| Calls | `POST /api/sessions`, `POST /api/sessions/{id}/turn`, `POST /api/sessions/{id}/confirm`, `POST /api/sessions/{id}/resume`, `POST /api/sessions/{id}/end` |
| Logs and owner settings | `/api/activity`, `/api/database`, `/api/settings`, `POST /api/demo/reset` |

The turn endpoint accepts a message and a client-generated request ID. Server-sent events report the transcript, processing state, selected tool, actual tool result, and final response or failure. Customer contact confirmation uses a short-lived in-memory token. SQLite persists the confirmed customer and stores quotation confirmation data and the action audit. Email addresses and phone numbers are redacted from persisted call transcripts where recognized. Raw microphone audio is not retained by BizVoice.

The quote engine takes current product IDs and quantities, applies eligible rule scopes in precedence order, rounds line amounts in integer paise, and calculates GST on the discounted amount. The knowledge pipeline takes unstructured policy text from supported uploads. The application never derives inventory counts from retrieved policy text.

See the [OpenAPI document](http://localhost:8000/api/openapi.json) for payloads and response shapes.
