from flask import Blueprint, abort, g, jsonify, request

from models import PushSubscription, db
from services.csrf import csrf_protect

notifications_pages = Blueprint(
    "notifications_pages",
    __name__,
    url_prefix="/notifications/push",
)


@notifications_pages.before_request
def require_login():
    if not getattr(g, "current_user", None):
        abort(401)


def _subscription_payload():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return None

    endpoint = payload.get("endpoint")
    keys = payload.get("keys")
    if not isinstance(endpoint, str) or not endpoint.startswith("https://"):
        return None
    if not isinstance(keys, dict):
        return None

    p256dh = keys.get("p256dh")
    auth = keys.get("auth")
    if (
        not isinstance(p256dh, str)
        or not p256dh
        or len(p256dh) > 255
        or not isinstance(auth, str)
        or not auth
        or len(auth) > 255
    ):
        return None

    return endpoint, p256dh, auth


@notifications_pages.post("/subscribe")
@csrf_protect
def subscribe():
    subscription_data = _subscription_payload()
    if subscription_data is None:
        return jsonify({"error": "Invalid push subscription."}), 400

    endpoint, p256dh, auth = subscription_data
    subscription = PushSubscription.query.filter_by(
        profile_id=g.current_user.id,
        endpoint=endpoint,
    ).one_or_none()
    created = subscription is None
    if subscription is None:
        subscription = PushSubscription(
            profile_id=g.current_user.id,
            endpoint=endpoint,
        )
        db.session.add(subscription)

    subscription.p256dh = p256dh
    subscription.auth = auth
    db.session.commit()
    return jsonify({"status": "subscribed"}), 201 if created else 200


@notifications_pages.post("/unsubscribe")
@csrf_protect
def unsubscribe():
    payload = request.get_json(silent=True)
    endpoint = payload.get("endpoint") if isinstance(payload, dict) else None
    if not isinstance(endpoint, str) or not endpoint:
        return jsonify({"error": "An endpoint is required."}), 400

    PushSubscription.query.filter_by(
        profile_id=g.current_user.id,
        endpoint=endpoint,
    ).delete(synchronize_session=False)
    db.session.commit()
    return jsonify({"status": "unsubscribed"})
