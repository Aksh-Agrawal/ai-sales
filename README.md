# BizVoice AI

BizVoice AI is a voice sales desk for small wholesalers. It takes a sale from the first call to a paid delivery: enquiry, quotation, owner approval, customer acceptance online, order, payment and dispatch. The **Today** page lists everything waiting on the owner.

It opens with **Nova Electronics**, a fictional shop with 128 products, so you can try it. [The improvement report](docs/improvement-report.md) explains the workflow and what is left out.

## Use it for your own business

1. Open **Business settings → Start over → Start with an empty workspace**. The current database is copied to `data/backups` first.
2. Fill in the business profile and the payment details customers should see.
3. Import your products under **Products & stock → Import CSV**. The columns are `sku, name, category, price, quantity`. Prices are in rupees. You can add `gst` (percent), `brand`, `description`, `specs`, `moq` and `low_stock`.
4. Set your discount tiers and upload your policy documents.

### Let customers open their quotations

Quotation links open only on your computer until BizVoice is hosted.

1. Set `OWNER_PASSWORD` to a long password in `.env`. Without it, the server refuses every request that is not from this computer.
2. Put an HTTPS reverse proxy or tunnel in front of port 8000. Browsers also need HTTPS for the microphone.
3. Set `PUBLIC_URL` to that address, such as `https://sales.example.com`, and restart.

Customers reach only the quotation in their own link. Everything else needs the password. Copy `data` somewhere safe regularly, because it holds the whole business.

## Run it

Use Python 3.11–3.12 for the easiest setup with the optional vector stack. Use Node 22.12+ or 24 LTS when developing the frontend. The full package includes a built frontend, so the first launch can use a single Python server.

### Windows PowerShell

```powershell
Copy-Item .env.example .env
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\.venv\Scripts\python.exe -m backend.seed
ollama pull qwen3:4b
.\scripts\start.ps1
```

### Linux and macOS

```bash
cp .env.example .env
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
.venv/bin/python -m backend.seed
ollama pull qwen3:4b
bash scripts/start.sh
```

Open [BizVoice AI](http://localhost:8000) and select **Voice desk**. Install [Ollama](https://ollama.com/download) before pulling the model. If Ollama is not already running, start `ollama serve` in another terminal. The provider indicator checks whether the configured model is available. Microphone permission and browser support determine whether voice recognition can start. Text input uses the same agent API.

### Voice settings

The voice agent keeps listening across short pauses. **Auto-send after a pause** waits about 1.1 seconds for finalized speech and about 2.35 seconds for unfinished phrases. Select **Done speaking** to send immediately. If a reply takes longer than about 800 ms to prepare, the agent plays one brief acknowledgment while the lookup continues. You can interrupt agent playback with **Interrupt speech**.

To use Sarvam for spoken replies, create an API key in the [Sarvam Dashboard](https://indus.sarvam.ai/). Add these settings to `.env` and restart the backend.

```dotenv
VOICE_PROVIDER=sarvam
SARVAM_API_KEY=your-sarvam-key
```

Sarvam uses Bulbul v4 Flash with the `simran_en_customer` voice by default. Set `SARVAM_SPEAKER` to another valid voice or `SARVAM_LANGUAGE_CODE` to override the business language, such as `hi-IN`. The backend streams MP3 over Sarvam's [HTTP streaming API](https://docs.sarvam.ai/api/api-guides-tutorials/text-to-speech/streaming-api/http-stream). Check [Sarvam's pricing and signup credits](https://docs.sarvam.ai/api/getting-started/pricing) before enabling it.

To use Fish Audio, create a developer API key and copy a voice model ID from its voice library. Add these settings to `.env` and restart the backend.

```dotenv
VOICE_PROVIDER=fish
FISH_API_KEY=your-developer-key
FISH_VOICE_ID=your-voice-model-id
```

Fish Audio uses its `s3-pro-free` developer model. See the [Fish Audio text-to-speech API](https://docs.fish.audio/api-reference/endpoint/openapi-v1/text-to-speech) for model and voice details.

The selected cloud provider receives the short assistant reply for synthesis. BizVoice falls back to browser speech if cloud audio takes too long to start. In browsers that support MP3 via MediaSource, audio can start while the rest of the reply is arriving. Expand **Connection and timings** under **Live lookups** to see time spent waiting to send, backend reply time, model time and call count, and time until speech starts. Known catalog prices and quote preparation with confirmed details use the database directly. Check the individual tool entries for lookup and calculation timings.

### Frontend development

Start the Python server as above. In a second terminal, run the following commands and open [the Vite dev server](http://localhost:5173).

```bash
cd frontend
npm install
npm run dev
```

Run `npm run build` from `frontend` to rebuild the version served by FastAPI. Restart FastAPI after the first build so it can mount the new distribution. The Vite server proxies `/api` to port 8000. Set `BIZVOICE_BACKEND_URL` before launching Vite to use a different local port.

### Semantic policy retrieval

Install the optional CPU vector stack and cache its model before the interview. This initial download needs internet access. The inference and index run locally afterward.

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-rag.txt
.\.venv\Scripts\python.exe -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('sentence-transformers/all-MiniLM-L6-v2', device='cpu')"
```

On Linux or macOS, use `.venv/bin/python` for both commands. Set `RAG_MODE=semantic` in `.env` to require FAISS and the embedding model. Restart the backend and select **Policy documents → Re-index**. The default `auto` mode uses FAISS when the local model is available and labels any keyword fallback in retrieval results. The application stores document chunks, source references, and text in SQLite. It stores the FAISS index on disk and refreshes it when the chunk manifest changes.

### Choose the language model

To use Gemini 3.5 Flash-Lite for Maya's replies, create an API key in [Google AI Studio](https://aistudio.google.com/api-keys). Add `GEMINI_API_KEY` to `.env` and restart the backend. With `LLM_PROVIDER=auto` and `LLM_MODEL` blank, BizVoice selects Gemini when its key is configured, Groq when only its key is configured, or local Ollama when neither key is configured. You can set `LLM_PROVIDER=gemini`, `groq`, or `ollama` to choose explicitly. `LLM_MODEL` overrides the chosen provider's default. Check tool support and available quota before overriding the model. `VOICE_PROVIDER` separately controls how Maya's reply is spoken.

## How it works

```mermaid
flowchart TD
    UI["React dashboard and browser voice"] -->|"REST and live SSE"| API["FastAPI"]
    API --> AGENT["Validated agent tool loop"]
    AGENT --> MODEL["Gemini, Groq or Ollama"]
    AGENT --> DB["SQLite catalog, CRM and audit"]
    AGENT --> RAG["Local policy retrieval"]
    API --> DB
    RAG --> DB
    RAG --> FAISS["FAISS index and local embeddings"]
```

The agent sees tool schemas and requests calls through the configured model. The backend validates arguments, checks permissions, executes SQLAlchemy operations, and streams observable events. Stock, pricing, discounts, and GST come from current records. Historical quotations preserve the commercial terms and customer/business snapshots at creation. Quotation approval checks current stock and flags changed terms. An approved price then holds until the quotation expires. Accepting it creates the order and deducts the stock in one transaction, and cancelling the order puts the stock back.

Maya uses the buyer's stated needs to narrow the catalog and explains why a recommendation fits. For a single-item pricing enquiry, Maya can also surface a nearby bulk tier that is reachable with current stock. The requested total and the optional larger order are priced separately. The sales dialogue follows the concise voice turns and verified tool lookups demonstrated in the [LiveKit voice starter](https://github.com/livekit-examples/agent-starter-node/blob/main/src/agent.ts) and [OpenAI customer-service example](https://github.com/openai/openai-agents-python/blob/main/examples/customer_service/main.py).

| Area | Live functionality |
| --- | --- |
| Today | Work waiting on the owner, open sales by stage, money received and due, stock alerts |
| Catalog | Category and product editing, stock adjustments, archive, CSV import/export, and a read-only database explorer |
| Pricing | Scoped quantity rules, stacking and discount cap settings, and a live quote calculator |
| Voice | Browser recognition, speech synthesis, microphone RMS, text input, call states, and a live tool inspector |
| Knowledge | PDF/TXT/Markdown upload, retrieval scores and sources, deletion and re-indexing |
| Sales | Leads that move with the sale, quotation approval, customer links, special discounts and support requests |
| Orders | Packing, dispatch and delivery steps, part payments, refunds, order history and PDF summary |
| Records | Call transcripts and summaries, resuming a live call after a refresh, tool audit history, backup and reset |

- [Interview walkthrough](docs/demo.md)
- [Data model and API](docs/architecture.md)
- [Troubleshooting and verification](docs/verification.md)
- [Swagger UI](http://localhost:8000/api/docs)

## Run the tests

```bash
python -m pytest -q
cd frontend
npm test
npm run build
```

The semantic retrieval test runs when FAISS and a cached embedding model are available. The HTTP integration test uses scripted inference so it can verify the real agent tool loop, SQLite data, and SSE responses without an external provider.
