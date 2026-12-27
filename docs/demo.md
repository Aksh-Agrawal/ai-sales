# Nova Electronics interview walkthrough

1. Open **Today**. Show the fictional catalog's 128 products, 12 categories, stock totals, and inventory value. Sales counters start at zero on a fresh database.
2. Open **Products & stock**. Find **Wireless Keyboard**, SKU `NOVA-KBD-101`, and show its initial price of ₹850 and 150 units. Use **Database explorer** to show record counts and the stored product row.
3. Open **Pricing & Discounts**. Show 0%, 5%, 10%, 15%, and 20% tiers and their quantity boundaries. Select the keyboard in the calculator and price 23 units.
4. Open **Voice desk**, confirm the model indicator is connected, and start a call. Say or type “I want to purchase 23 wireless keyboards for my office. What would be the price?”
5. Listen for the 23-unit total first and Maya's optional 25-unit tier in the same reply. Under **Live lookups**, expand the pricing tool to see the exact totals, rule IDs, and current stock behind both amounts. In a fresh call, try "I need exactly 23 wireless keyboards" and check that Maya sticks to 23.
6. Ask “What is the warranty policy for keyboards?” Inspect the retrieval event, then show the referenced document in **Policy documents**.
7. Say “I'd like a quotation for 25 Wireless Keyboards.” Supply a fictional buyer name and an address such as `buyer@example.com`. Confirm the exact contact details when prompted. Ask to create the 25-unit quotation if needed, review the staged quote, and confirm it. The saved quotation and qualified lead appear in their respective modules when those tools are enabled.
8. Open **Quotations** and the saved quotation. Select **Approve quotation**, then **Create customer link**. Open the link in a second tab and select **Accept and place order**. Under **Orders**, record a part payment, pack and dispatch the order, and refresh the customer's tab to see its progress. The keyboard stock drops by 25. Keep the call open while switching pages.
9. In **Products & stock**, edit **Wireless Keyboard** to ₹900 and 18 available units. Return to the existing call and ask for 25 of that keyboard. The current lookup should show 18 units and the agent can retrieve suitable alternatives.
10. Ask for 15 Wireless Keyboards instead. Inspect the live calculation and check the new ₹900 unit price and 5% discount.
11. End the call. In **Call history**, inspect the transcript, observed sales context, summary, and complete tool timeline. Check the linked lead and quotation. Use **Business settings → Load the demo shop** after all sessions have ended when you want a clean run.

| Scenario | Unit price | Available | Discount | Before tax |
| --- | ---: | ---: | ---: | ---: |
| Initial quote for 23 | ₹850 | 150 | 5% | ₹18,572.50 |
| Suggested tier for 25 | ₹850 | 150 | 10% | ₹19,125.00 |
| Updated request for 25 | ₹900 | 18 | — | Insufficient stock |
| Updated quote for 15 | ₹900 | 18 | 5% | ₹12,825.00 |

The demo keyboard has 18% GST. The calculator and PDF show tax and the tax-inclusive total separately.
