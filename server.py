"""
TradingView → Telegram Bias Bot
--------------------------------
Receives webhook POSTs from TradingView, tracks bias state for every
forex pair, and sends two Telegram messages on any state change:
  1. Which pair changed and what the transition was
  2. The full list of all tracked pairs and their current states
"""

from flask import Flask, request, jsonify
import requests
import json
import os
from datetime import datetime, timezone

app = Flask(__name__)

# ── Config (set these as environment variables) ────────────────────────────────
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID   = os.environ.get("TELEGRAM_CHAT_ID",   "")
WEBHOOK_SECRET     = os.environ.get("WEBHOOK_SECRET",     "")   # optional security token

# ── State store (in-memory; survives restarts if you add a JSON file backend) ──
pair_states: dict[str, str] = {}   # { "EURUSD": "long", "EURGBP": "neutral", ... }

# ── Display helpers ────────────────────────────────────────────────────────────
EMOJI  = {"long": "🟢", "short": "🔴", "neutral": "⚪", "unknown": "❓"}
LABEL  = {"long": "Long", "short": "Short", "neutral": "Neutral", "unknown": "Unknown"}

def fmt_state(state: str) -> str:
    return f"{EMOJI.get(state, '❓')} {LABEL.get(state, state.capitalize())}"

def build_list_message() -> str:
    if not pair_states:
        return "📊 <b>Bias States</b>\nNo pairs tracked yet."
    ts = datetime.now(timezone.utc).strftime("%d %b %Y %H:%M UTC")
    lines = [f"📊 <b>Bias States</b>  <i>({ts})</i>"]
    for pair in sorted(pair_states):
        lines.append(f"  {fmt_state(pair_states[pair])}  <b>{pair}</b>")
    return "\n".join(lines)

# ── Telegram sender ────────────────────────────────────────────────────────────
def send_telegram(text: str) -> None:
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        print("[WARN] Telegram credentials not set — skipping send.")
        return
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    resp = requests.post(url, json={
        "chat_id":    TELEGRAM_CHAT_ID,
        "text":       text,
        "parse_mode": "HTML"
    }, timeout=10)
    if not resp.ok:
        print(f"[ERROR] Telegram send failed: {resp.text}")

# ── Webhook endpoint ───────────────────────────────────────────────────────────
@app.route("/webhook", methods=["POST"])
def webhook():
    # Optional: verify secret token passed as query param ?secret=xxx
    if WEBHOOK_SECRET:
        token = request.args.get("secret", "")
        if token != WEBHOOK_SECRET:
            return jsonify({"error": "Unauthorized"}), 401

    # Parse body
    try:
        data = request.get_json(force=True)
    except Exception:
        return jsonify({"error": "Invalid JSON"}), 400

    symbol    = data.get("symbol", "").upper().strip()
    new_state = data.get("state",  "").lower().strip()
    prev_hint = data.get("prev",   "").lower().strip()   # prev state sent by Pine

    if not symbol or new_state not in ("long", "short", "neutral"):
        return jsonify({"error": "Missing or invalid fields"}), 400

    old_state = pair_states.get(symbol, "unknown")

    # Deduplicate — ignore if state hasn't actually changed
    if old_state == new_state:
        print(f"[SKIP] {symbol} already {new_state}")
        return jsonify({"status": "no_change"}), 200

    # Update store
    pair_states[symbol] = new_state
    print(f"[CHANGE] {symbol}: {old_state} → {new_state}")

    # ── Message 1: the specific change ────────────────────────────────────────
    display_old = prev_hint if prev_hint in LABEL else old_state
    change_msg = (
        f"🔔 <b>State Change</b>\n"
        f"<b>{symbol}</b>: {fmt_state(display_old)} → {fmt_state(new_state)}"
    )
    send_telegram(change_msg)

    # ── Message 2: full pair list ──────────────────────────────────────────────
    send_telegram(build_list_message())

    return jsonify({"status": "ok", "pair": symbol, "state": new_state}), 200

# ── Status endpoint (useful to check what's stored) ───────────────────────────
@app.route("/status", methods=["GET"])
def status():
    return jsonify(pair_states), 200

# ── Health check ───────────────────────────────────────────────────────────────
@app.route("/", methods=["GET"])
def health():
    return "OK", 200

# ── Entry point ────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
