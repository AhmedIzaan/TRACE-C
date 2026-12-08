"""The SMTP mailer (app/mailer.py `SmtpMailer`). No network beyond localhost: a tiny SMTP listener on a free port catches the mail. No Gemini calls.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" api python /code/validation/test84_smtp_mailer.py

1. `MAILER=smtp` without a host is refused; an unknown mailer is refused; `log` still works.
2. A mail reaches the server with the right sender, recipient, subject, text and HTML parts, and the key as header and Message-ID.
3. A server that is down raises, so the outbox keeps the mail and retries.
"""
import asyncio
import smtplib
import sys
import threading
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))

from app import config, mailer  # noqa: E402

checks = []
got = []


def check(condition, what):
    assert condition, what
    checks.append(what)
    print("  ok:", what)


class Tiny(threading.Thread):
    """Enough of SMTP for smtplib's send_message, without a third-party package."""

    def __init__(self):
        super().__init__(daemon=True)
        self.ready = threading.Event()
        self.port = 0

    def run(self):
        asyncio.run(self.main())

    async def main(self):
        async def client(reader, writer):
            writer.write(b"220 test ESMTP\r\n")
            await writer.drain()
            env = {"from": None, "to": [], "data": b""}
            while True:
                line = (await reader.readline()).decode(errors="replace").strip()
                if not line:
                    break
                cmd = line.upper()
                if cmd.startswith("MAIL FROM"):
                    env["from"] = line[10:].strip(" <>")
                    writer.write(b"250 OK\r\n")
                elif cmd.startswith("RCPT TO"):
                    env["to"].append(line[8:].strip(" <>"))
                    writer.write(b"250 OK\r\n")
                elif cmd == "DATA":
                    writer.write(b"354 go\r\n")
                    await writer.drain()
                    buf = b""
                    while not buf.endswith(b"\r\n.\r\n"):
                        buf += await reader.read(4096)
                    env["data"] = buf
                    got.append(env)
                    writer.write(b"250 OK\r\n")
                elif cmd == "QUIT":
                    writer.write(b"221 bye\r\n")
                    await writer.drain()
                    break
                else:
                    writer.write(b"250 OK\r\n")
                await writer.drain()
            writer.close()
        server = await asyncio.start_server(client, "127.0.0.1", 0)
        self.port = server.sockets[0].getsockname()[1]
        self.ready.set()
        async with server:
            await server.serve_forever()


def use(**kw):
    for k, v in kw.items():
        setattr(config, k, v)


print("choice of mailer")
for kw, what in ((dict(MAILER="smtp", SMTP_HOST=""), "smtp without a host is refused"), (dict(MAILER="nonsense"), "an unknown mailer is refused")):
    use(**kw)
    try:
        mailer.get_mailer()
        check(False, what)
    except RuntimeError:
        check(True, what)
use(MAILER="log")
check(isinstance(mailer.get_mailer(), mailer.LogMailer), "log still works")

print("sending")
srv = Tiny()
srv.start()
srv.ready.wait(5)
real_starttls = smtplib.SMTP.starttls
smtplib.SMTP.starttls = lambda self, *a, **k: (220, b"skipped")      # the listener has no TLS; the call itself is part of the real path
use(MAILER="smtp", SMTP_HOST="127.0.0.1", SMTP_PORT=srv.port, SMTP_USER="", MAIL_FROM="county@example.test")
mailer.get_mailer().send("alice@example.test", "Your application", "Plain text body", "<p>Html body</p>", "key-1")
smtplib.SMTP.starttls = real_starttls
check(len(got) == 1, "the server received one mail")
data = got[0]["data"].decode()
check(got[0]["from"] == "county@example.test" and got[0]["to"] == ["alice@example.test"], "sender and recipient")
check("Subject: Your application" in data and "Plain text body" in data and "Html body" in data, "subject, text and html parts")
check("X-Idempotency-Key: key-1" in data and "Message-ID: <key-1@example.test>" in data, "the key travels as header and Message-ID")

print("a server that is down")
use(SMTP_HOST="127.0.0.1", SMTP_PORT=1)
try:
    mailer.get_mailer().send("alice@example.test", "x", "y", None, "key-2")
    check(False, "a down server raises")
except OSError:
    check(True, "a down server raises, so the outbox retries")
print(len(checks), "checks passed")
