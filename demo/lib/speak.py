"""speak.py <ca.pem> <voice> <rate> <text> <out.mp3> <out.words.json>: clip plus the time of every word."""
import asyncio
import json
import sys

import certifi

ca, voice, rate, text, mp3, words_file = sys.argv[1:]
certifi.where = lambda: ca  # edge-tts builds its TLS context from this path

import edge_tts  # noqa: E402


async def main():
    words = []
    with open(mp3, "wb") as out:
        async for part in edge_tts.Communicate(text, voice, rate=rate, boundary="WordBoundary").stream():
            if part["type"] == "audio":
                out.write(part["data"])
            elif part["type"] == "WordBoundary":
                words.append({"t": round(part["offset"] / 1e7, 3), "word": part["text"]})
    with open(words_file, "w", encoding="utf-8") as f:
        json.dump(words, f)


asyncio.run(main())
