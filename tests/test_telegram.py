"""Messages in Telegram: text, photos, errors."""
import html
import io
import json
import re
from dataclasses import replace
from email.parser import BytesParser
from email.policy import default

import httpx
import pytest
from PIL import Image

from carbot.telegram import Telegram, TelegramError, caption


def test_caption_escapes_title_and_shows_old_price(car):
    text = caption(replace(car, title="Ferrari <SF90> & Co"), "price_drop", 1200000)
    assert "<b>Ferrari &lt;SF90&gt; &amp; Co</b>" in text
    assert "<s>1 200 000 AED</s>" in text
    assert "<b>1 000 000 AED</b>" in text
    assert len(text) <= 1024


def test_caption_length_limit(car):
    text = caption(replace(car, title="<&" * 1000, specs="x" * 2000, seller="y" * 2000, location="z" * 2000),
                   "new")
    visible = html.unescape(re.sub(r"<[^>]+>", "", text))
    assert len(visible) <= 1024
    assert text.count("<b>") == text.count("</b>")
    assert text.endswith("</a>")


def image_bytes(format):
    buffer = io.BytesIO()
    Image.new("RGB", (8, 6), "red").save(buffer, format=format)
    return buffer.getvalue()


def multipart_parts(request):
    content_type = request.headers["content-type"]
    assert content_type.startswith("multipart/form-data;")
    message = BytesParser(policy=default).parsebytes(
        f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode() + request.content
    )
    return {part.get_param("name", header="content-disposition"): part for part in message.iter_parts()}


@pytest.mark.asyncio
async def test_send_multiple_photos_as_media_group(car):
    images = {"/1.png": image_bytes("PNG"), "/2.webp": image_bytes("WEBP")}
    requests = []

    async def handler(request):
        requests.append(request)
        if request.method == "GET":
            assert request.url.host == "images.example.test"
            return httpx.Response(200, content=images[request.url.path])
        assert request.url.path.endswith("/sendMediaGroup")
        return httpx.Response(200, json={"ok": True, "result": []})

    tg = Telegram("test-token", photos=4)
    await tg.http.aclose()
    tg.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    try:
        delivered = await tg.send(
            replace(car, photos=["https://images.example.test/1.png", "https://images.example.test/2.webp"]),
            "<b>Test</b>", ["123"])
    finally:
        await tg.close()

    assert delivered == 1
    assert [r.method for r in requests].count("GET") == 2
    posts = [r for r in requests if r.method == "POST"]
    assert len(posts) == 1
    parts = multipart_parts(posts[0])
    assert parts["chat_id"].get_content() == "123"
    media = json.loads(parts["media"].get_content())
    assert media == [
        {"type": "photo", "media": "attach://p0", "caption": "<b>Test</b>", "parse_mode": "HTML"},
        {"type": "photo", "media": "attach://p1"},
    ]
    for name in ("p0", "p1"):
        assert parts[name].get_content_type() == "image/jpeg"
        with Image.open(io.BytesIO(parts[name].get_payload(decode=True))) as image:
            assert image.format == "JPEG"


@pytest.mark.asyncio
async def test_send_falls_back_to_message_when_downloads_fail(car):
    requests = []

    async def handler(request):
        requests.append(request)
        if request.method == "GET":
            assert request.url.host == "images.example.test"
            return httpx.Response(404)
        assert request.url.path.endswith("/sendMessage")
        return httpx.Response(200, json={"ok": True, "result": {}})

    tg = Telegram("test-token")
    await tg.http.aclose()
    tg.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    try:
        delivered = await tg.send(replace(car, photos=["https://images.example.test/missing.png"]),
                                  "<b>Test</b>", ["123"])
    finally:
        await tg.close()
    assert delivered == 1
    assert [r.method for r in requests] == ["GET", "POST"]
    assert json.loads(requests[-1].content) == {"chat_id": "123", "text": "<b>Test</b>", "parse_mode": "HTML"}


@pytest.mark.asyncio
async def test_one_blocked_chat_does_not_stop_the_others(car):
    asked = []

    async def handler(request):
        chat = json.loads(request.content)["chat_id"]
        asked.append(chat)
        if chat == 111:
            return httpx.Response(403, json={"ok": False, "error_code": 403,
                                             "description": "Forbidden: bot was blocked by the user"})
        return httpx.Response(200, json={"ok": True, "result": {}})

    tg = Telegram("test-token")
    await tg.http.aclose()
    tg.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    try:
        assert await tg.send(car, "<b>Test</b>", [111, 222]) == 1
        assert await tg.send(car, "<b>Test</b>", [111]) == 0
    finally:
        await tg.close()
    assert asked == [111, 222, 111]


@pytest.mark.asyncio
async def test_api_error_carries_code_and_token_is_hidden():
    async def handler(request):
        return httpx.Response(401, json={"ok": False, "error_code": 401, "description": "Unauthorized"})

    tg = Telegram("123:secret-token")
    await tg.http.aclose()
    tg.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    try:
        with pytest.raises(TelegramError) as caught:
            await tg.me()
    finally:
        await tg.close()
    assert caught.value.code == 401
    assert "secret-token" not in tg.describe(caught.value)
    leaked = RuntimeError("POST https://api.telegram.org/bot123:secret-token/getMe failed")
    assert "secret-token" not in tg.describe(leaked)
    assert "***" in tg.describe(leaked)
