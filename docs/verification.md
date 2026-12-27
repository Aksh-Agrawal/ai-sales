# Verification and troubleshooting

## Verified

- 53 backend tests pass and 1 is skipped. They cover the sale from quotation to paid delivery, two customers racing for the same stock, cancellation and refunds, what a customer link reveals, sign-in on every route, CSV import, backup and reset, and upgrading an older database.
- 29 frontend tests, the TypeScript check and the production build pass.
- The sale, customer acceptance, call resume, dark theme and phone width were checked in a browser. Gemini answered an order-status question for the right customer.
- Skipped: the semantic FAISS test, because the optional vector packages were not installed. PDFs were tested with the PyMuPDF fallback. The standard install uses ReportLab.
- Not checked: speaking into a real microphone, cloud speech, and hosting behind a public HTTPS address.

## Common setup problems

| Symptom | Check |
| --- | --- |
| Page opens at port 8000 but returns 404 | Build the frontend or use the packaged `frontend/dist`. Restart FastAPI after the build. |
| Model offline | Check that Ollama is running, `ollama list` includes the exact model from `.env`, and the backend can reach `OLLAMA_URL`. |
| Model takes a long time to reply | The first request may load the model. Warm it with `ollama run qwen3:4b`, then make a short test request before the interview. |
| Microphone permission or service error | Try a current Chrome or Edge build at `localhost`, grant permission, and check the OS input device. Use the text field if recognition is unavailable. |
| Policy documents says Local keyword | Install the vector stack, cache the embedding model, restart the backend, and re-index. Select `RAG_MODE=semantic` to make a missing semantic backend an explicit error. |
| Quote approval flags new terms | Review the changed fields, then select **Revise**. |
| "Set OWNER_PASSWORD" error | BizVoice was opened from another device or address. Set the password in `.env` and restart. |
| Starting over is blocked | End the active session from **Voice desk** or **Call history**, then retry. |

## Limits

BizVoice runs one business with one owner password on one server process. Signing in again is needed after a restart. Customer messages, payments and tax invoices are handled outside the app, as [the report](improvement-report.md) explains. Browser speech recognition may use a browser vendor's service, and speech interruption is button-controlled.
