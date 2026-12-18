import json

from flask import current_app
from pywebpush import WebPushException, webpush

from models import PushSubscription, db


def _vapid_claim_subject(email):
    if not isinstance(email, str) or not email.strip():
        return None
    email = email.strip()
    return email if email.lower().startswith("mailto:") else f"mailto:{email}"


def send_push_notification(user_id, title, body, url="/"):
    private_key = current_app.config.get("VAPID_PRIVATE_KEY")
    claims_email = current_app.config.get("VAPID_CLAIMS_EMAIL")
    claim_subject = _vapid_claim_subject(claims_email)
    if not private_key or claim_subject is None:
        current_app.logger.warning(
            "Push notification skipped because VAPID configuration is incomplete."
        )
        return 0

    safe_url = (
        url
        if isinstance(url, str) and url.startswith("/") and not url.startswith("//")
        else "/"
    )
    payload = json.dumps(
        {
            "title": str(title),
            "body": str(body),
            "url": safe_url,
        },
        ensure_ascii=False,
    )
    sent = 0

    try:
        subscriptions = PushSubscription.query.filter_by(profile_id=user_id).all()
    except Exception:
        current_app.logger.exception(
            "Unable to load push subscriptions for user %s.",
            user_id,
        )
        return 0
    for subscription in subscriptions:
        subscription_info = {
            "endpoint": subscription.endpoint,
            "keys": {
                "p256dh": subscription.p256dh,
                "auth": subscription.auth,
            },
        }
        try:
            webpush(
                subscription_info=subscription_info,
                data=payload,
                vapid_private_key=private_key,
                vapid_claims={"sub": claim_subject},
                ttl=60,
            )
            sent += 1
        except WebPushException as exc:
            status_code = exc.status_code
            if status_code in {404, 410}:
                db.session.delete(subscription)
                try:
                    db.session.commit()
                except Exception:
                    db.session.rollback()
                    current_app.logger.exception(
                        "Unable to delete an expired push subscription."
                    )
            else:
                current_app.logger.exception(
                    "Unable to send a push notification to subscription %s.",
                    subscription.id,
                )
        except Exception:
            current_app.logger.exception(
                "Unexpected push notification failure for subscription %s.",
                subscription.id,
            )

    return sent
