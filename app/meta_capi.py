"""Task 7: send each website enquiry to Meta as a "Lead" through the Conversions API.

Settings (cPanel -> Setup Python App -> Environment variables; never put them in code):
    META_DATASET_ID       the Dataset / Pixel ID (digits only)
    META_CAPI_TOKEN       the Conversions API access token (secret, starts with "EAA")
    META_API_VERSION      Graph API version, e.g. "v26.0" (check Meta's docs for the current one)
    META_TEST_EVENT_CODE  optional, only while testing (e.g. "TEST12345"); delete it afterwards

If META_DATASET_ID or META_CAPI_TOKEN is missing, nothing is sent and the form still works.
"""
import hashlib
import json
import logging
import os
import threading
import time
import urllib.error
import urllib.request

log = logging.getLogger("meta_capi")


def _say(msg):
    """Write to passenger.log (stdout shows there as "App ... output:")."""
    print(f"[Meta CAPI] {msg}", flush=True)


def _hash(value):
    """Meta wants personal data lowercased, trimmed and SHA-256 hashed."""
    value = (value or "").strip().lower()
    return hashlib.sha256(value.encode("utf-8")).hexdigest() if value else None


def _phone_e164_digits(raw):
    """Digits only, with India's 91 country code and no leading 0 or +."""
    digits = "".join(ch for ch in (raw or "") if ch.isdigit())
    if len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) == 10:
        digits = "91" + digits
    return digits


def _build_event(data, client):
    """Build one Lead event. `client` holds what was read from the request (ip, user agent, cookies)."""
    fbc = client.get("fbc")
    if not fbc and data.get("fbclid"):
        fbc = f"fb.1.{int(time.time() * 1000)}.{data['fbclid']}"

    user_data = {
        "em": [_hash(data.get("email"))],
        "ph": [_hash(_phone_e164_digits(data.get("phone")))],
        "fn": [_hash(data.get("fname") or data.get("first_name"))],
        "ln": [_hash(data.get("lname") or data.get("last_name"))],
        "country": [_hash("in")],
        "client_ip_address": client.get("ip"),
        "client_user_agent": client.get("user_agent"),
        "fbp": client.get("fbp"),
        "fbc": fbc,
    }
    # drop anything empty so Meta does not reject the event
    user_data = {k: v for k, v in user_data.items() if v and v != [None]}

    event = {
        "event_name": "Lead",
        "event_time": int(time.time()),
        "action_source": "website",
        "event_source_url": data.get("page_url") or "https://storyworks.agency/contact.html",
        "user_data": user_data,
        "custom_data": {
            "lead_budget": data.get("budget") or "",
            "lead_services": data.get("services") or "",
        },
    }
    if data.get("event_id"):
        event["event_id"] = str(data["event_id"])[:100]  # same id as the browser event, so Meta counts it once
    return event


def _post(event):
    dataset_id = os.getenv("META_DATASET_ID", "").strip()
    token = os.getenv("META_CAPI_TOKEN", "").strip()
    version = os.getenv("META_API_VERSION", "").strip() or "v26.0"
    if not dataset_id or not token:
        _say("skipped: META_DATASET_ID or META_CAPI_TOKEN is not set")
        return

    body = {"data": [event], "access_token": token}
    test_code = os.getenv("META_TEST_EVENT_CODE", "").strip()
    if test_code:
        body["test_event_code"] = test_code

    req = urllib.request.Request(
        f"https://graph.facebook.com/{version}/{dataset_id}/events",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            _say(f"Lead sent: HTTP {resp.status} {resp.read(300).decode('utf-8', 'replace')}")
    except urllib.error.HTTPError as e:
        # Meta explains the problem in the response body (bad token, wrong dataset id, ...)
        _say(f"Lead REJECTED by Meta: HTTP {e.code} {e.read(1000).decode('utf-8', 'replace')}")
    except Exception as e:
        _say(f"send FAILED: {type(e).__name__}: {e}")


def send_meta_lead_async(data, request):
    """Read what we need from the Flask request now, then send in a background thread."""
    forwarded = request.headers.get("X-Forwarded-For", "")
    client = {
        "ip": (forwarded.split(",")[0].strip() if forwarded else request.remote_addr) or None,
        "user_agent": request.headers.get("User-Agent"),
        "fbp": request.cookies.get("_fbp"),
        "fbc": request.cookies.get("_fbc"),
    }
    try:
        event = _build_event(dict(data), client)
        threading.Thread(target=_post, args=(event,), daemon=True).start()
    except Exception as e:
        _say(f"could not be queued: {type(e).__name__}: {e}")  # never block the visitor's submit