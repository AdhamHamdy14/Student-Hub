from datetime import datetime, timezone

from flask import current_app
from sqlalchemy.exc import SQLAlchemyError

from models import Notification, db
from services.push_notifications import send_push_notification
from services.roles import STUDENT_ROLE


def notification_view_data(profile_id, limit=10):
    notifications = (
        Notification.query.filter_by(profile_id=profile_id)
        .order_by(Notification.created_at.desc())
        .limit(limit)
        .all()
    )
    unread_count = Notification.query.filter_by(
        profile_id=profile_id,
        is_read=False,
    ).count()
    accents = ["notif-blue", "notif-green", "notif-amber", "notif-purple"]
    items = []
    now = datetime.now(timezone.utc).replace(tzinfo=None)

    for index, notification in enumerate(notifications):
        created_at = notification.created_at
        seconds = max(int((now - created_at).total_seconds()), 0)
        if seconds < 60:
            time_ago = "Just now"
        elif seconds < 3600:
            time_ago = f"{seconds // 60}m ago"
        elif seconds < 86400:
            time_ago = f"{seconds // 3600}h ago"
        elif seconds < 172800:
            time_ago = "Yesterday"
        else:
            time_ago = f"{seconds // 86400}d ago"

        items.append(
            {
                "id": notification.id,
                "title": notification.title,
                "description": notification.description,
                "url": notification.url,
                "is_read": notification.is_read,
                "time_ago": time_ago,
                "accent_class": (
                    "is-read"
                    if notification.is_read
                    else accents[index % len(accents)]
                ),
            }
        )

    return items, unread_count


def create_student_notifications(profiles, title, body, url="/"):
    students = {
        profile.id: profile
        for profile in profiles
        if profile.role == STUDENT_ROLE
    }
    if not students:
        return 0

    db.session.add_all(
        [
            Notification(
                profile_id=profile.id,
                title=title,
                description=body,
                url=url,
            )
            for profile in students.values()
        ]
    )
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception(
            "Unable to create an in-app notification for student %s.",
            ", ".join(str(profile_id) for profile_id in students),
        )
        return None

    for profile in students.values():
        try:
            send_push_notification(profile.id, title, body, url)
        except Exception:
            current_app.logger.exception(
                "Unable to send a push notification to student %s.",
                profile.id,
            )
    return len(students)


def create_student_notification(profile, title, body, url="/"):
    return create_student_notifications([profile], title, body, url) == 1
