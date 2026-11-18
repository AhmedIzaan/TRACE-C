"""Virus scan of an upload (D11): ClamAV through its `clamd` socket, when `CLAMAV_HOST` is set. Off (no host) the scan is skipped and the structural checks of `pipeline/intake.py` are all there is;
SECURITY.md says so. `scan(data)` returns `None` (clean or off), or the name of what was found; `Unavailable` when the scanner is configured but cannot be reached, which the caller turns into a
refusal the applicant can retry (fail closed: a file we could not check is not accepted).

The protocol is clamd's `INSTREAM`: send `zINSTREAM\0`, then chunks of up to 64 KB each as a 4-byte big-endian length and the bytes, then a zero length; the answer is `stream: OK` or
`stream: <name> FOUND`. No ClamAV library is needed.
"""
import socket
import struct

from . import config

CHUNK = 64 * 1024


class Unavailable(Exception):
    pass


def enabled():
    return bool(config.CLAMAV_HOST)


def scan(data):
    if not enabled():
        return None
    try:
        with socket.create_connection((config.CLAMAV_HOST, config.CLAMAV_PORT), timeout=config.CLAMAV_TIMEOUT) as s:
            s.sendall(b"zINSTREAM\0")
            for i in range(0, len(data), CHUNK):
                part = data[i:i + CHUNK]
                s.sendall(struct.pack("!I", len(part)) + part)
            s.sendall(struct.pack("!I", 0))
            answer = b""
            while not answer.endswith(b"\0") and len(answer) < 4096:
                got = s.recv(1024)
                if not got:
                    break
                answer += got
    except OSError as e:
        raise Unavailable(str(e)) from e
    text = answer.rstrip(b"\0\n").decode("utf-8", "replace")
    if text.endswith("FOUND"):
        return text.split(":", 1)[-1].replace("FOUND", "").strip() or "a virus"
    if text.endswith("OK"):
        return None
    raise Unavailable(f"unexpected answer from the scanner: {text[:80]!r}")


def checks(data):
    """The intake checks the scan adds to a file: `[]` when clean or off, else one blocking check (`virus`, or `scan_unavailable` for a scanner we could not reach)."""
    from pipeline.intake import check
    try:
        found = scan(data)
    except Unavailable:
        return [check("blocked", "scan_unavailable", "We could not check this file for viruses just now. Please upload it again in a few minutes.")]
    return [check("blocked", "virus", f"This file was refused: our scanner found {found} in it.")] if found else []
