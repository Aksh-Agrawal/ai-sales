# BizVoice: from demo to working product

## What was wrong

The voice agent, stock checks, discount rules and tax maths are real and tested. The business process around them was not. A sale could go only this far:

> call → quotation → "Accepted" → **nothing**

| # | Gap | Why it blocks real use |
| --- | --- | --- |
| 1 | Accepting a quotation created no order and moved no stock | The same 50 units could be sold to three customers |
| 2 | No payments, dispatch or delivery | The owner needs a second system the moment a sale is won |
| 3 | The customer never received the quotation | The PDF sat in the owner's dashboard. The customer had no way to say yes |
| 4 | Approving a special discount changed a label and nothing else | The owner said yes, the customer still paid full price |
| 5 | An approved quotation could not be accepted if the catalog price had since changed, and could not be edited either | Dead end, and it broke the "valid for seven days" promise |
| 6 | Support tickets could be opened but never closed, and follow-up dates reminded nobody | Records went in and never came out |
| 7 | Lead stages were changed by hand | The pipeline was wrong as soon as someone forgot |
| 8 | No sign-in | It could not be put online, so customers could not be sent a link |
| 9 | Refreshing the browser lost the live call | The conversation was saved but could not be continued |
| 10 | The only way to start was the fictional shop, and one click erased everything with no backup | A real business could not begin, or could lose its records |
| 11 | All 50+ endpoints and the business rules lived in one 650-line file | Every new step meant editing the same file |

## What real sellers need

Descriptions of the quote-to-cash process agree on the order of work: quotation, online acceptance, sales order, stock allocation, payment, pick and pack, dispatch, collection. They name the same failure points too: acceptances lost in messages, order lines retyped by hand, and payments not matched to orders ([Shopify](https://www.shopify.com/blog/quote-to-cash), [Recerc](https://recerc.com/en/blog/b2b-quote-to-cash-control-sale-before-invoice), [Kugamon](https://www.kugamon.com/learn/topics/quote-to-cash-billing/), [Golden Inventory](https://inventory-system.com/for/small-wholesaler)).

Sources also agree that quick replies and steady follow-up win more quotations ([Granular](https://www.granular.to/blog/how-50m-distributors-lift-quote-to-order-32-to-48)). Most published figures come from companies selling sales software and they contradict each other, so this report quotes none of them. The direction is enough to set the priority: **show the owner what is waiting, and let the customer accept without a phone call.**

## The workflow now

```mermaid
flowchart LR
    A[Call or enquiry] --> B[Lead + quotation]
    B --> C{Owner approves}
    C --> D[Link sent by WhatsApp or email]
    D -->|Customer accepts online| E[Order, stock deducted]
    D -->|Asks for changes| B
    E --> F[Packed] --> G[Dispatched] --> H[Delivered]
    E --> P[Payments, part or full]
    E -->|Cancelled| R[Stock returned, refund tracked]
```

Each step moves the lead stage by itself and puts the next job on the **Today** page.

## Improvements

All 13 are built. [Verification notes](verification.md) list what was tested and what was not.

| # | Improvement | Fixes gap |
| --- | --- | --- |
| 1 | Orders: accepting a quotation creates one order and deducts stock in the same transaction. Cancelling returns the stock | 1 |
| 2 | Fulfilment steps, part payments, refunds, balance due and an order history | 2 |
| 3 | Private customer page to accept, ask for changes, download the PDF and track the order | 3 |
| 4 | Approving a special discount creates an approved quotation at that price | 4 |
| 5 | An approved price is honoured until it expires. Any quotation not yet accepted can be revised | 5 |
| 6 | Today page: one list of everything waiting on the owner. Tickets can be resolved | 6 |
| 7 | Lead stages and follow-up dates move with the quotation and order | 7 |
| 8 | Owner password. Without one, the server refuses anything that is not from this computer | 8 |
| 9 | Resume a live call after a refresh | 9 |
| 10 | Start with an empty workspace, import products by category name and rupee price, automatic backup before a reset or database upgrade | 10 |
| 11 | Backend split into routes, workflow and pricing. Existing databases upgrade in place | 11 |
| 12 | Maya answers "where is my order?" for the confirmed customer on that order | 2 |
| 13 | Interface regrouped around the workflow, with one clear next action on every quotation and order | all |

## Left out on purpose

- **GST tax invoice.** A legal invoice needs your GSTIN, HSN codes, a compliant invoice series and the CGST/SGST or IGST split. The app produces an order summary and says so on the page. Issue the tax invoice from your accounting software.
- **Sending messages automatically.** WhatsApp and email open with the message written, and you press send. Automatic sending needs a paid business account and customer consent.
- **Taking card or UPI payments online.** Payments are recorded by hand. A payment gateway needs a merchant account.
- **Phone line.** Calls run in the browser. A real number needs a telephony provider.
- **Several staff accounts.** There is one owner password.
