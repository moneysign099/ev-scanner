"""Send push alerts for new edges through Expo's push service."""
from __future__ import annotations

import logging

import requests

from .models import Edge

log = logging.getLogger(__name__)

EXPO_PUSH_URL = "https://exp.host/--/api/v2/push/send"


def _american(decimal: float) -> str:
    a = round((decimal - 1) * 100) if decimal >= 2 else round(-100 / (decimal - 1))
    return f"+{a}" if a > 0 else str(a)


def message_for(e: Edge) -> tuple[str, str]:
    q = e.quote
    if q.market == "h2h":
        pick = f"{q.outcome} ML"
    elif q.market == "spreads":
        pick = f"{q.outcome} {q.point:+g}"
    else:
        pick = f"{q.outcome} {q.point:g}"
    title = f"+{e.ev * 100:.1f}% EV: {pick} {_american(q.decimal)}"
    body = f"{q.book} · {q.away_team} @ {q.home_team} · stake ${e.stake:,.2f}"
    return title, body


def send_alerts(edges: list[Edge], tokens: list[tuple[str, float]],
                session: requests.Session | None = None) -> tuple[int, list[str]]:
    """Push each new edge to every token whose min_ev it meets.
    Returns (messages sent, tokens Expo says are no longer registered)."""
    session = session or requests.Session()
    messages = []
    for e in edges:
        title, body = message_for(e)
        for token, min_ev in tokens:
            if e.ev >= min_ev:
                messages.append({"to": token, "title": title, "body": body, "sound": "default",
                                 "data": {"event_id": e.quote.event_id, "book": e.quote.book}})
    dead, sent = [], 0
    for i in range(0, len(messages), 100):        # Expo accepts up to 100 per request
        batch = messages[i:i + 100]
        try:
            resp = session.post(EXPO_PUSH_URL, json=batch, timeout=20)
            resp.raise_for_status()
        except Exception as exc:
            log.warning("push send failed: %s", exc)
            continue
        for msg, ticket in zip(batch, resp.json().get("data", [])):
            if ticket.get("status") == "ok":
                sent += 1
            elif ticket.get("details", {}).get("error") == "DeviceNotRegistered":
                dead.append(msg["to"])
    return sent, sorted(set(dead))
