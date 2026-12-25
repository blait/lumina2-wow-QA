"""Runs on the GPU server next to Lumine 2. Takes the game window as live H.264 video over one WebSocket.

binary message = one H.264 access unit
text message   = {"system": prompt, "pos": [x, y] in 0..1 or null} -> the newest video frame goes to the model; its reply comes back
Loopback only: the Mac reaches it through the SSM tunnel, which needs AWS credentials.
"""
import asyncio
import base64
import io
import json
import time
import urllib.request

import av
import websockets
from PIL import ImageDraw

MODEL = "http://127.0.0.1:8000"


def call(path: str, body: dict) -> dict:
    r = urllib.request.Request(MODEL + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(r, timeout=30))


def picture(frame, pos) -> str:
    im = frame.to_image()
    if pos:
        x, y = pos[0] * im.width, pos[1] * im.height
        ImageDraw.Draw(im).polygon([(x, y), (x, y + 17), (x + 4, y + 13), (x + 7, y + 19), (x + 10, y + 18), (x + 7, y + 12), (x + 12, y + 12)], fill="white", outline="black")
    o = io.BytesIO(); im.save(o, "JPEG", quality=90)
    return base64.b64encode(o.getvalue()).decode()


async def serve(ws):
    dec = av.CodecContext.create("h264", "r"); dec.thread_count = 1; dec.flags |= av.codec.context.Flags.low_delay
    newest, count, at, job = None, 0, 0.0, None

    async def answer(m):
        t = time.monotonic()
        try:
            if m.get("reset"):
                await asyncio.to_thread(call, "/reset", {})
                return await ws.send(json.dumps({"ok": True}))
            if newest is None:
                return await ws.send(json.dumps({"error": "no video yet"}))
            age, n = round((t - at) * 1000), count
            b = await asyncio.to_thread(picture, newest, m.get("pos"))
            r = await asyncio.to_thread(call, "/v1/chat/completions", {"max_tokens": 512, "messages": [{"role": "system", "content": m["system"]}, {"role": "user", "content": [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b}}]}]})
            await ws.send(json.dumps({"text": r["choices"][0]["message"]["content"], "model_ms": round((time.monotonic() - t) * 1000), "frame_age_ms": age, "frames": n}))
        except websockets.ConnectionClosed:
            pass
        except Exception as e:
            await ws.send(json.dumps({"error": f"{type(e).__name__}: {e}"[:300]}))

    async for m in ws:
        if isinstance(m, str):
            job = asyncio.create_task(answer(json.loads(m)))
            continue
        try:
            for f in dec.decode(av.Packet(m)):
                newest, count, at = f, count + 1, time.monotonic()
        except av.error.InvalidDataError:
            pass  # joined in the middle: the next key frame is at most a second away


async def main():
    async with websockets.serve(serve, "127.0.0.1", 8100, max_size=2**23, compression=None):
        await asyncio.Future()

if __name__ == "__main__":
    asyncio.run(main())
