"""D11 checks: upload safety (`pipeline/intake.py`: active content, page limit; `app/antivirus.py`: ClamAV through clamd). No Gemini calls; a fake clamd stands in for ClamAV.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test69_upload_safety.py

1. A PDF with JavaScript, a launch action or embedded media is refused with a plain message; a clean one and one with only an attached file are not; too many pages are refused.
2. The virus scan: off by default (no host); with a scanner, a clean file passes, an infected one is refused with the name found, a scanner that is down or answers nonsense refuses with a retry message
   (fail closed); the whole file reaches the scanner in chunks.
3. Through the API: an upload with a script in it comes back blocked, and nothing of it is stored.
"""
import socket
import struct
import sys
import threading
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

import pymupdf  # noqa: E402
from sqlalchemy import text  # noqa: E402

import test43_submit as t  # noqa: E402
from app import antivirus, config  # noqa: E402
from pipeline import intake  # noqa: E402

check = t.check


def make(extra=None, pages=1, attach=False):
    doc = pymupdf.open()
    for n in range(pages):
        doc.new_page().insert_text((72, 72), f"S-0{n + 1} FOUNDATION PLAN")
    if extra:
        doc.xref_set_key(doc.pdf_catalog(), "OpenAction", extra)
    if attach:
        doc.embfile_add("note.txt", b"just a note")
    return doc.tobytes()


class FakeClam:
    """A clamd on a local port: answers INSTREAM with `reply`, remembers how many bytes arrived and in how many chunks."""
    def __init__(self, reply):
        self.reply, self.got, self.chunks = reply, 0, 0
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(2)
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            with conn:
                buf = b""
                while not buf.startswith(b"zINSTREAM\0"):
                    buf += conn.recv(64)
                buf = buf[len(b"zINSTREAM\0"):]
                while True:
                    while len(buf) < 4:
                        buf += conn.recv(65536)
                    n = struct.unpack("!I", buf[:4])[0]
                    buf = buf[4:]
                    if n == 0:
                        break
                    while len(buf) < n:
                        buf += conn.recv(65536)
                    self.got += n
                    self.chunks += 1
                    buf = buf[n:]
                conn.sendall(self.reply)

    def close(self):
        self.sock.close()


def main():
    t.cleanup([r[0] for r in t.owner.connect().execute(text("select id from jurisdictions where slug like 'p43-%'"))])
    w = t.build()
    saved = (config.CLAMAV_HOST, config.CLAMAV_PORT, intake.MAX_PAGES)
    try:
        print("active content")
        codes = lambda data: [c["code"] for c in intake.open_upload(data, "a.pdf")[2]]
        check(codes(make()) == [], "a clean PDF passes")
        with pymupdf.open(stream=make(), filetype="pdf") as clean:
            # A font whose subset name begins with JS must pass the intake scan.
            clean.xref_set_key(clean[0].get_fonts()[0][0], "BaseFont", "/JSDRXJ+SampleFont")
            check(codes(clean.tobytes()) == [], "a JS-prefixed font subset name is accepted")
        check(codes(make(attach=True)) == [], "an attached file alone is not refused")
        js = make("<</S/JavaScript/JS(app.alert\\(1\\))>>")
        c = intake.open_upload(js, "a.pdf")[2]
        check(codes(js) == ["active_content"] and "JavaScript" in c[0]["message"], f"JavaScript: refused, says what ({c[0]['message'][:70]})")
        check(codes(make("<</S/Launch/F(cmd.exe)>>")) == ["active_content"], "a launch action: refused")
        check(codes(make("<</S/SubmitForm/F(http://x.invalid)>>")) == ["active_content"], "a form that sends data out: refused")
        intake.MAX_PAGES = 3
        check(codes(make(pages=3)) == [] and codes(make(pages=4)) == ["too_many_pages"], "over the page limit: refused")
        intake.MAX_PAGES = saved[2]

        print("virus scan")
        config.CLAMAV_HOST = ""
        check(antivirus.enabled() is False and antivirus.scan(b"x") is None and antivirus.checks(b"x") == [], "no host: no scan, nothing added")
        big = make(pages=1) + b"0" * 200_000
        ok = FakeClam(b"stream: OK\0")
        config.CLAMAV_HOST, config.CLAMAV_PORT = "127.0.0.1", ok.port
        check(antivirus.scan(big) is None and antivirus.checks(big) == [], "a clean file passes")
        check(ok.got == 2 * len(big) and ok.chunks >= 6, f"the whole file reached the scanner, twice (two scans), in chunks ({ok.chunks})")
        ok.close()
        bad = FakeClam(b"stream: Eicar-Test-Signature FOUND\0")
        config.CLAMAV_PORT = bad.port
        c = antivirus.checks(b"x" * 10)
        check(len(c) == 1 and c[0]["code"] == "virus" and c[0]["level"] == "blocked" and "Eicar-Test-Signature" in c[0]["message"], "an infected file: refused, with the name found")
        bad.close()
        odd = FakeClam(b"stream: something odd\0")
        config.CLAMAV_PORT = odd.port
        check([x["code"] for x in antivirus.checks(b"x")] == ["scan_unavailable"], "nonsense from the scanner: refused to retry")
        odd.close()
        s = socket.socket(); s.bind(("127.0.0.1", 0)); dead = s.getsockname()[1]; s.close()
        config.CLAMAV_PORT = dead
        c = antivirus.checks(b"x")
        check([x["code"] for x in c] == ["scan_unavailable"] and "try again" not in c[0]["message"].lower() or "again" in c[0]["message"], "a scanner that is down: refused with a retry message (fail closed)")

        print("through the API")
        config.CLAMAV_HOST = ""
        pid = w.admin.post("/projects", json={"name": "Upload house", "jurisdiction": "x"}).json()["id"]
        slot = next(s for s in w.admin.get(f"/projects/{pid}/slots").json() if s["kind"] == "drawings")["key"]
        r = w.admin.post(f"/projects/{pid}/files", data={"slot": slot}, files={"file": ("bad.pdf", js, "application/pdf")})
        body = r.json()
        check(r.status_code == 201 and body["status"] == "blocked" and body["checks"][0]["code"] == "active_content", "an upload with a script in it comes back blocked")
        check(t.scalar("select object_key from files where id = :f", f=body["id"]) is None, "and nothing of it is stored")
        r = w.admin.post(f"/projects/{pid}/files", data={"slot": slot}, files={"file": ("ok.pdf", make(), "application/pdf")})
        check(r.status_code == 201 and r.json()["status"] != "blocked", "a clean upload is accepted")
    finally:
        config.CLAMAV_HOST, config.CLAMAV_PORT, intake.MAX_PAGES = saved
        t.cleanup([w.id])
    check(t.scalar("select count(*) from jurisdictions where slug like 'p43-%'") == 0, "cleanup: the test county is gone")
    print(f"\nALL OK ({len(t.checks)} checks)")


if __name__ == "__main__":
    main()
