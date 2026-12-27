import asyncio
import json

import httpx

from backend import agent, main, voice
from backend.commerce import BusinessError
from backend.db import Base, database, session_dependency
from backend.provider import ProviderError
from backend.routes import calls
from backend.seed import seed


def test_http_catalog_calculator_and_sse_against_real_sqlite(tmp_path, monkeypatch):
    engine, sessions = database(tmp_path / "api.sqlite3")
    Base.metadata.create_all(engine)
    with sessions() as db:
        seed(db)

    def test_session():
        with sessions() as db:
            yield db

    # Stand in for inference only. The API, SSE, authorization, calculations and SQLite are real.
    async def scripted_inference(history, tools):
        question = next(msg["content"] for msg in reversed(history) if msg["role"] == "user")
        if "slow model" in question:
            await asyncio.sleep(60)
        if "buyer@example.com" in question and history[-1]["role"] == "user":
            return {"role": "assistant", "content": "", "tool_calls": [{"function": {
                "name": "create_customer", "arguments": {"name": "Demo buyer", "email": "buyer@example.com"},
            }}]}
        if "turn outage" in question or ("reply outage" in question and history[-1]["role"] == "tool"):
            raise ProviderError("The model service is temporarily unavailable (HTTP 503)")
        if "catalog reply outage" in question:
            return {"role": "assistant", "content": "", "tool_calls": [{"function": {
                "name": "search_products", "arguments": {"query": "Wireless Keyboard", "category": "Keyboards"},
            }}]}
        if history[-1]["role"] == "tool":
            quote = json.loads(history[-1]["content"])
            answer = f"Your order comes to {quote['formatted_before_tax']} before tax." if "formatted_before_tax" in quote else "I checked the current stock."
            return {"role": "assistant", "content": answer}
        text = history[-1]["content"]
        quantity = 25 if "25" in text else 23
        return {"role": "assistant", "content": "", "tool_calls": [
            {"function": {"name": "check_inventory", "arguments": {"product_id": 101, "required_quantity": quantity}}},
            {"function": {"name": "calculate_quotation", "arguments": {"items": [{"product_id": 101, "quantity": quantity}]}}},
        ]}

    monkeypatch.setitem(main.app.dependency_overrides, session_dependency, test_session)
    monkeypatch.setattr(calls, "Sessions", sessions)
    monkeypatch.setattr(main.provider, "name", "groq")
    monkeypatch.setattr(main.provider, "chat", scripted_inference)

    def events(response):
        return [(frame.splitlines()[0][7:], json.loads(frame.splitlines()[1][6:]))
                for frame in response.text.split("\n\n") if frame.startswith("event: ")]

    async def exercise():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://localhost") as http:
            assert (await http.get("/api/dashboard")).json()["metrics"]["products"] == 128
            catalog = await http.get("/api/products", params={"q": "Wireless Keyboard"})
            product = catalog.json()["items"][0]
            assert product["id"] == 101 and product["price_paise"] == 85000
            started = (await http.post("/api/sessions")).json()
            assert "I'm Maya" in started["greeting"]
            session = started["id"]
            turn = f"/api/sessions/{session}/turn"
            first_request = {"text": "Quote 23 wireless keyboards", "request_id": "test-turn-23"}
            response = await http.post(turn, json=first_request)
            assert response.headers["content-type"].startswith("text/event-stream")
            timeline = events(response)
            assert [name for name, _ in timeline] == ["transcript", "state", "tool_start", "tool", "tool_start", "tool", "state", "final"]
            first_result = [event for name, event in timeline if name == "tool"][-1]["result"]
            assert first_result["before_tax_paise"] == 1_857_250
            assert timeline[-1][1]["speech_text"] == (
                "Your order comes to 18,572 rupees and 50 paise before tax. "
                "If you can use 2 more of the Wireless Keyboard, 25 get 10 percent off and come to 19,125 rupees before tax."
            )
            assert len(events(await http.post(turn, json=first_request))) == 1

            quote_session = (await http.post("/api/sessions")).json()["id"]
            quote_turn = f"/api/sessions/{quote_session}/turn"

            async def quote_step(text, request_id):
                timeline = events(await http.post(quote_turn, json={"text": text, "request_id": request_id}))
                assert timeline[-1][0] == "final"
                return timeline[-1][1], [event["tool"] for kind, event in timeline if kind == "tool"]

            price, tools_used = await quote_step("How much for 20 Wireless Keyboards?", "fast-price")
            assert tools_used == ["calculate_quotation"] and price["model_calls"] == 0
            contact, tools_used = await quote_step("Prepare a quote for Demo buyer, buyer@example.com", "quote-contact")
            assert contact["pending"]["kind"] == "create_customer" and contact["model_calls"] == 1
            assert tools_used == ["create_customer"]
            saved_contact, _ = await quote_step("Yes, confirm.", "quote-confirm-contact")
            assert saved_contact["context"]["customer_id"] and saved_contact["pending"] is None
            preview, tools_used = await quote_step("Yeah, sure. Prepare a quote.", "quote-preview")
            assert tools_used == ["create_quotation"] and preview["model_calls"] == 0
            assert preview["pending"]["kind"] == "create_quotation"
            assert preview["pending"]["preview"]["items"][0]["quantity"] == 20
            assert not preview["context"].get("quotation_id")
            repeat, tools_used = await quote_step("Prepare a quote", "quote-preview-repeat")
            assert repeat["pending"]["token"] == preview["pending"]["token"] and not tools_used
            saved_quote, tools_used = await quote_step("Confirm quotation", "quote-confirm")
            assert saved_quote["context"]["quotation_id"] and tools_used == ["create_quotation"]

            async def sales_reply(text, request_id, call=None):
                call = call or (await http.post("/api/sessions")).json()["id"]
                response = await http.post(f"/api/sessions/{call}/turn", json={"text": text, "request_id": request_id})
                return events(response)[-1][1]["speech_text"]

            assert "percent off" not in await sales_reply("What was the price for 23?", "repeat-price", session)
            assert "percent off" not in await sales_reply("I need exactly 23 wireless keyboards", "fixed-quantity")

            monkeypatch.setenv("VOICE_PROVIDER", "sarvam")
            browse_session = (await http.post("/api/sessions")).json()
            assert browse_session["voice_provider"] == "sarvam"
            browse_call = browse_session["id"]
            browse_turn = f"/api/sessions/{browse_call}/turn"
            browse = events(await http.post(browse_turn, json={
                "text": "What are the keyboard varieties do you have?", "request_id": "browse-keyboards",
            }))
            assert [name for name, _ in browse] == ["transcript", "tool_start", "tool", "final"]
            catalog = browse[-2][1]["result"]["products"]
            assert catalog and all(item["category"] == "Keyboards" for item in catalog)
            reply = browse[-1][1]
            for item in catalog[:3]:
                assert item["name"] in reply["speech_text"]
            assert "INR" in reply["message"] and "rupees" in reply["speech_text"]
            assert catalog[0]["specs"] not in reply["speech_text"]
            assert reply["context"]["catalog_options"][0]["product_id"] == catalog[0]["id"]
            purchase = events(await http.post(browse_turn, json={
                "text": "I want to buy keyboards.", "request_id": "buy-keyboards",
            }))
            assert [name for name, _ in purchase] == ["transcript", "tool_start", "tool", "final"]
            assert purchase[-1][1]["model_calls"] == 0
            assert catalog[0]["name"] in purchase[-1][1]["speech_text"]
            names = events(await http.post(browse_turn, json={
                "text": "Just model names, what keyboards do you have?", "request_id": "browse-keyboard-names",
            }))[-1][1]["speech_text"]
            assert catalog[0]["name"] in names and "rupees" not in names

            async def outage_turn(text, request_id):
                response = await http.post(browse_turn, json={"text": text, "request_id": request_id})
                timeline = events(response)
                assert timeline[-1][0] == "final"
                return timeline

            opening = await outage_turn("Hi, what are the best thing which I can buy from you?", "store-overview")
            assert [name for name, _ in opening] == ["transcript", "final"]
            assert "smartphones" not in opening[-1][1]["message"].lower()
            assert "What are you shopping for?" in opening[-1][1]["message"]
            unavailable = await outage_turn("What is the warranty? turn outage", "turn-outage")
            assert "trouble looking that up" in unavailable[-1][1]["speech_text"]
            assert "HTTP 503" in unavailable[-1][1]["model_issue"]
            with monkeypatch.context() as patch:
                patch.setattr(agent, "CLOUD_TURN_BUDGET", 0.03)
                slow_model = await asyncio.wait_for(outage_turn("What is the warranty? slow model", "slow-model"), 2)
                assert "trouble looking that up" in slow_model[-1][1]["speech_text"]
                assert "too long" in slow_model[-1][1]["model_issue"]
            recovered_catalog = await outage_turn("What wireless keyboards do you have? catalog reply outage", "catalog-reply-outage")
            assert "Wireless Keyboard" in recovered_catalog[-1][1]["speech_text"]
            assert "HTTP 503" in recovered_catalog[-1][1]["model_issue"]
            displays = await outage_turn("Do you have some displays?", "browse-displays")
            assert [name for name, _ in displays] == ["transcript", "tool_start", "tool", "final"]
            assert all(item["category"] == "Monitors" for item in displays[-2][1]["result"]["products"])
            recovered_price = await outage_turn("What is the price for 23 wireless keyboards? reply outage", "reply-outage")
            assert "18,572 rupees and 50 paise before tax" in recovered_price[-1][1]["speech_text"]
            assert "10 percent off" in recovered_price[-1][1]["speech_text"]

            allow_tail = asyncio.Event()

            async def speech_chunks(text, client=None, *, language):
                assert language == "en-IN"
                if text == "Denied":
                    raise BusinessError("Sarvam rejected the API key or denied access (403)", 503)
                if text == "Slow":
                    await allow_tail.wait()
                yield b"first"
                await allow_tail.wait()
                yield b"rest"

            async def observe_speech(scope, receive, send):
                async def forward(message):
                    await send(message)
                    if message["type"] == "http.response.body" and message.get("body") == b"first":
                        assert message["more_body"]
                        allow_tail.set()

                await main.app(scope, receive, forward)

            monkeypatch.setattr(voice, "audio_chunks", speech_chunks)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=observe_speech), base_url="http://localhost") as speech:
                url = f"/api/sessions/{browse_call}/speech"
                denied = await speech.post(url, json={"text": "Denied"})
                assert denied.status_code == 503
                assert denied.json()["detail"] == "Sarvam rejected the API key or denied access (403)"
                with monkeypatch.context() as patch:
                    patch.setattr(voice, "FIRST_AUDIO_TIMEOUT", 0.03)
                    slow = await speech.post(url, json={"text": "Slow"})
                    assert slow.status_code == 503
                    assert "too long to start" in slow.json()["detail"]
                audio = await asyncio.wait_for(speech.post(url, json={"text": "Hello"}), timeout=2)
                assert audio.headers["content-type"] == "audio/mpeg"
                assert audio.content == b"firstrest"

            fields = ["sku", "name", "category_id", "brand", "description", "specs", "price_paise", "quantity", "moq", "low_stock", "gst_bps", "active"]
            short_stock = {key: product[key] for key in fields} | {"quantity": 24}
            assert (await http.put("/api/products/101", json=short_stock)).status_code == 200
            assert "percent off" not in await sales_reply("What would 23 wireless keyboards cost?", "tier-unreachable")
            update = {key: product[key] for key in fields} | {"price_paise": 90000, "quantity": 18}
            assert (await http.put("/api/products/101", json=update)).status_code == 200
            timeline = events(await http.post(turn, json={"text": "Can I get 25 now?", "request_id": "test-turn-25"}))
            lookups = [event for name, event in timeline if name == "tool"]
            assert lookups[0]["result"]["available_quantity"] == 18
            assert lookups[0]["result"]["unit_price_paise"] == 90000
            assert lookups[1]["success"] is False
            assert "percent off" not in timeline[-1][1]["speech_text"]
            result = await http.post("/api/quotations/calculate", json={"items": [{"product_id": 101, "quantity": 15}]})
            assert result.json()["before_tax_paise"] == 1_282_500

            ended = await http.post(f"/api/sessions/{session}/end")
            assert ended.json()["summary"]["customer_turns"] == 3
            history = (await http.get(f"/api/sessions/{session}")).json()
            assert len(history["events"]) == 6
            assert history["ended_at"]

    try:
        asyncio.run(exercise())
    finally:
        engine.dispose()
