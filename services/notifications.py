from flask import current_app
from sqlalchemy.exc import SQLAlchemyError

from models import Notification, db
from services.push_notifications import send_push_notification
from services.roles import STUDENT_ROLE


def create_student_notification(profile, title, body, url="/"):
    if profile.role != STUDENT_ROLE:
        return False

    db.session.add(
        Notification(
            profile_id=profile.id,
            title=title,
            description=body,
        )
    )
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception(
            "Unable to create an in-app notification for student %s.",
            profile.id,
        )
        return False

    send_push_notification(profile.id, title, body, url)
    return True
