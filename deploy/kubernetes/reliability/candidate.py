"""A distinguishable lab build of the same gateway. No changes to the public API body."""

from app.main import app as gateway


async def app(scope, receive, send):
    async def marked(message):
        if message["type"] == "http.response.start":
            message.setdefault("headers", []).append((b"x-lab-build", b"candidate"))
        await send(message)

    await gateway(scope, receive, marked)
