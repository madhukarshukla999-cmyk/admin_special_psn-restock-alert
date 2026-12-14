"""Push restocks to the browser extension (extension/ folder) through ntfy.sh.

The bot POSTs a small JSON message to a private ntfy topic; the extension on the laptop
listens to that topic and opens the card's page (and clicks BUY NOW on supported stores).
The topic name is a long random secret, created once and saved in the bot's state.
Override with NTFY_TOPIC / NTFY_SERVER env vars. Nothing is ever bought automatically.
"""
from __future__ import annotations

import json
import logging
import os
import secrets
import time

log = logging.getLogger(__name__)


def server() -> str:
    return (os.environ.get("NTFY_SERVER") or "https://ntfy.sh").rstrip("/")


def topic(state) -> str:
    t = os.environ.get("NTFY_TOPIC", "").strip()
    if t:
        return t
    t = state.settings.get("ext_topic")
    if not t:
        t = "psnbot-" + secrets.token_urlsafe(24).replace("_", "x").replace("-", "y")
        state.settings["ext_topic"] = t
        state.save()
    return t


def cart_url(it) -> str | None:
    if it.store == "amazon" and len(it.item_id) == 10:
        return f"https://www.amazon.in/gp/aws/cart/add.html?ASIN.1={it.item_id}&Quantity.1=1"
    return None


async def publish(client, state, store_name: str, items: list, test: bool = False) -> bool:
    payload = {
        "v": 1, "ts": time.time(), "test": test, "store": items[0].store if items else "",
        "store_name": store_name,
        "items": [{"id": it.item_id, "title": it.title, "url": it.url, "cart_url": cart_url(it),
                   "value": it.denomination, "price": it.price} for it in items],
    }
    try:
        r = await client.post(f"{server()}/{topic(state)}", content=json.dumps(payload).encode(),
                              headers={"Title": f"PSN card back on {store_name}", "Tags": "video_game"},
                              timeout=10)
        if r.status_code >= 300:
            log.warning("Extension push failed: HTTP %s %s", r.status_code, r.text[:150])
            return False
        return True
    except Exception as e:  # noqa: BLE001 - never block alerts
        log.warning("Extension push failed: %r", e)
        return False


def paused(state) -> bool:
    return bool(state.settings.get("ext_paused"))


QR_MODES = {"dm": "📷 Send QR in DM", "notify": "🔔 Pay manually (notification only)", "off": "⛔ Off (nothing to Telegram)"}


def qr_mode(state) -> str:
    """'' = never set from Telegram (each browser keeps its own Options choice)."""
    m = state.settings.get("ext_qr_mode", "")
    return m if m in QR_MODES else ""


def setup_code(state, chat_id, token: str) -> str:
    """One code for the extension's setup screen: feed + owner chat + bot token (base64 JSON)."""
    import base64
    raw = json.dumps({"v": 1, "s": server(), "t": topic(state), "c": str(chat_id), "k": token}, separators=(",", ":"))
    return "psnbot1:" + base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


async def publish_control(client, state) -> bool:
    """Tell every connected extension whether it may act (paused = Telegram alerts only)."""
    payload = {"v": 1, "type": "control", "paused": paused(state), "ts": time.time(),
               "revoked": revoked(state)}
    if qr_mode(state):
        payload["qr_mode"] = qr_mode(state)
    try:
        r = await client.post(f"{server()}/{topic(state)}", content=json.dumps(payload).encode(),
                              headers={"Tags": "psnctl", "Title": "extension control"}, timeout=10)
        return r.status_code < 300
    except Exception as e:  # noqa: BLE001
        log.warning("Extension control push failed: %r", e)
        return False


async def publish_action(client, state, action: str, **fields) -> bool:
    """A one-off command for one browser (e.g. reload a payment tab). Its own message type, so it
    can never be mistaken for the pause / QR-mode control message that browsers re-read on connect."""
    payload = {"v": 1, "type": "action", "action": action, "ts": time.time(), **fields}
    try:
        r = await client.post(f"{server()}/{topic(state)}", content=json.dumps(payload).encode(),
                              headers={"Tags": "psnact", "Title": "extension action"}, timeout=10)
        return r.status_code < 300
    except Exception as e:  # noqa: BLE001
        log.warning("Extension action push failed: %r", e)
        return False


# ---- connected browsers (each extension posts a small heartbeat to <topic>-hb) ----
def hb_topic(state) -> str:
    return topic(state) + "-hb"


def revoked(state) -> list[str]:
    return list(state.settings.get("ext_revoked") or [])


async def devices(client, state, since: str = "6h") -> list[dict]:
    """Latest heartbeat per browser, newest first; revoked ones left out.
    `tags=psnhb` lets ntfy do the filtering, so a 50-browser fleet doesn't send back every
    purchase and control message too."""
    try:
        r = await client.get(f"{server()}/{hb_topic(state)}/json",
                             params={"poll": "1", "since": since, "tags": "psnhb"}, timeout=20)
    except Exception as e:  # noqa: BLE001
        log.warning("Extension heartbeat read failed: %r", e)
        return []
    out: dict[str, dict] = {}
    gone = set(revoked(state))
    for line in r.text.splitlines():
        try:
            d = json.loads(json.loads(line).get("message") or "{}")
        except ValueError:
            continue
        if d.get("type") != "hb" or not d.get("id") or d["id"] in gone:
            continue
        if d.get("ts", 0) >= out.get(d["id"], {}).get("ts", 0):
            out[d["id"]] = d
    return sorted(out.values(), key=lambda d: -d.get("ts", 0))


async def revoke(client, state, device_id: str) -> None:
    lst = [x for x in revoked(state) if x != device_id] + [device_id]
    state.settings["ext_revoked"] = lst[-100:]
    state.save()
    await publish_control(client, state)


async def revoke_all(client, state) -> str | None:
    """Cut off every browser: tell them, then switch to a new random feed. Returns the new topic
    (None if the topic is fixed by NTFY_TOPIC)."""
    if os.environ.get("NTFY_TOPIC", "").strip():
        return None
    old = topic(state)
    try:
        await client.post(f"{server()}/{old}", timeout=10, headers={"Tags": "psnctl"},
                          content=json.dumps({"v": 1, "type": "control", "revoke_all": True, "ts": time.time(),
                                              "paused": paused(state)}).encode())
    except Exception as e:  # noqa: BLE001
        log.warning("Revoke-all push failed: %r", e)
    state.settings["ext_topic"] = None
    state.settings["ext_revoked"] = []
    state.save()
    new = topic(state)
    await publish_control(client, state)
    return new


PURCHASE_KEEP_DAYS = 730
PURCHASE_MAX = 5000
_MERGE_WINDOW = 20 * 60


def _ids(p: dict) -> set[str]:
    return {str(x) for x in (p.get("order"), p.get("ref")) if x}


def add_purchase(state, rec: dict) -> bool:
    """Add one successful purchase to state.settings['purchases'] (no save). The same payment can be
    seen twice: by the bot (GamesTheShop shows the order paid) and by the browser extension.
    It's one purchase if they share an order id, or if a bot record and a browser record have the same
    amount within 20 minutes (each record is merged at most once, so two cards bought together stay two)."""
    lst = state.settings.setdefault("purchases", [])
    ids = _ids(rec)
    for p in lst:
        if (p.get("dev") and p.get("dev") == rec.get("dev") and round(p.get("ts", 0)) == round(rec.get("ts", 0))) \
                or (ids and ids & _ids(p)):
            for k, v in rec.items():
                if v and not p.get(k):
                    p[k] = v
            return False
    amt = float(rec.get("amount") or 0)
    for p in lst:
        if {p.get("source"), rec.get("source")} == {"bot", "browser"} and not p.get("merged") and amt and \
                float(p.get("amount") or 0) == amt and abs(p.get("ts", 0) - rec.get("ts", 0)) <= _MERGE_WINDOW:
            for k, v in rec.items():
                if v and not p.get(k):
                    p[k] = v
            p["merged"] = True
            return False
    lst.append(rec)
    return True


def record_purchase(state, **fields) -> bool:
    """Save a purchase the bot itself confirmed (and persist it)."""
    rec = {"ts": time.time(), "source": "bot", **fields}
    added = add_purchase(state, rec)
    _trim_purchases(state)
    state.save()
    return added


def _trim_purchases(state) -> None:
    cutoff = time.time() - PURCHASE_KEEP_DAYS * 86400
    lst = [p for p in state.settings.get("purchases", []) if p.get("ts", 0) >= cutoff]
    state.settings["purchases"] = sorted(lst, key=lambda p: p.get("ts", 0))[-PURCHASE_MAX:]


async def online(client, state, minutes: int = 20) -> int:
    """How many browsers sent a heartbeat in the last `minutes` (they send one every connect + ~15 min)."""
    cutoff = time.time() - minutes * 60
    return sum(1 for d in await devices(client, state, "1h") if d.get("ts", 0) >= cutoff)


async def refresh_purchases(client, state) -> int:
    """Merge 'buy' events (posted by each browser after a successful payment) into
    state.settings['purchases']. ntfy keeps events ~12 h, so this runs often."""
    if not state.settings.get("ext_topic") and not os.environ.get("NTFY_TOPIC"):
        return 0
    try:
        r = await client.get(f"{server()}/{hb_topic(state)}/json",
                             params={"poll": "1", "since": "24h", "tags": "psnbuy"}, timeout=20)
    except Exception as e:  # noqa: BLE001
        log.warning("Purchases read failed: %r", e)
        return 0
    added = 0
    for line in r.text.splitlines():
        try:
            d = json.loads(json.loads(line).get("message") or "{}")
        except ValueError:
            continue
        if d.get("type") != "buy" or d.get("test"):
            continue
        rec = {x: d.get(x) for x in ("dev", "ts", "store", "title", "amount", "order", "account", "profile", "browser")}
        rec["source"] = "browser"
        if add_purchase(state, rec):
            added += 1
    if added:
        _trim_purchases(state)
        state.save()
    return added
