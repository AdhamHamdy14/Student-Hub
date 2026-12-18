from flask import current_app
from sqlalchemy.exc import SQLAlchemyError

from models import Notification, db
from services.push_notifications import send_push_notification
from services.roles import STUDENT_ROLE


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
