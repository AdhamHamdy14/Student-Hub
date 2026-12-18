from hmac import compare_digest

from flask import Blueprint, current_app, jsonify, request

from services.reminders import process_reminders

reminders_pages = Blueprint("reminders_pages", __name__)


@reminders_pages.post("/api/cron/send-reminders")
def send_reminders():
    configured_secret = current_app.config.get("CRON_SECRET")
    if not isinstance(configured_secret, str) or not configured_secret:
        return jsonify({"error": "Cron authentication is not configured."}), 503

    authorization = request.headers.get("Authorization", "")
    supplied_secret = authorization.removeprefix("Bearer ").strip()
    if not supplied_secret or not compare_digest(supplied_secret, configured_secret):
        return jsonify({"error": "Unauthorized."}), 401

    result = process_reminders()
    return jsonify({"status": "ok", **result})
