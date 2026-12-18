from datetime import datetime, timedelta

from flask import current_app

from models import (
    Event,
    EventReservation,
    LabReservation,
    LabSlot,
    Notification,
    Profile,
    db,
)
from services.push_notifications import send_push_notification
from services.roles import STUDENT_ROLE


def _due_reservations(now):
    window_end = now + timedelta(hours=24)
    event_reservations = (
        EventReservation.query.join(Profile)
        .join(Event)
        .filter(
            Profile.role == STUDENT_ROLE,
            EventReservation.status != "cancelled",
            EventReservation.reminder.is_(True),
            EventReservation.reminder_sent_at.is_(None),
            Event.date >= now.date(),
            Event.date <= window_end.date(),
        )
        .with_for_update()
        .all()
    )
    lab_reservations = (
        LabReservation.query.join(Profile)
        .join(LabSlot)
        .filter(
            Profile.role == STUDENT_ROLE,
            LabReservation.status != "cancelled",
            LabReservation.reminder_sent_at.is_(None),
            LabSlot.date >= now.date(),
            LabSlot.date <= window_end.date(),
        )
        .with_for_update()
        .all()
    )

    due_events = []
    for reservation in event_reservations:
        start_at = datetime.combine(
            reservation.event.date,
            reservation.event.start_time,
        )
        if now < start_at <= window_end:
            due_events.append((reservation, start_at))

    due_labs = []
    for reservation in lab_reservations:
        start_at = datetime.combine(
            reservation.slot.date,
            reservation.slot.start_time,
        )
        if now < start_at <= window_end:
            due_labs.append((reservation, start_at))

    return due_events, due_labs


def process_reminders(now=None):
    now = now or datetime.now()
    due_events, due_labs = _due_reservations(now)
    pending_pushes = []

    for reservation, start_at in due_events:
        title = "Event reminder"
        body = f"{reservation.event.event_name} starts at {start_at.strftime('%H:%M')}."
        db.session.add(
            Notification(
                profile_id=reservation.profile_id,
                title=title,
                description=body,
            )
        )
        reservation.reminder_sent_at = now
        pending_pushes.append(
            (
                reservation.profile_id,
                title,
                body,
                f"/events/{reservation.event_id}",
            )
        )

    for reservation, start_at in due_labs:
        title = "Lab reservation reminder"
        body = f"Your lab slot starts at {start_at.strftime('%H:%M')}."
        db.session.add(
            Notification(
                profile_id=reservation.profile_id,
                title=title,
                description=body,
            )
        )
        reservation.reminder_sent_at = now
        pending_pushes.append(
            (
                reservation.profile_id,
                title,
                body,
                "/labs/bookings",
            )
        )

    if not pending_pushes:
        return {"events": 0, "labs": 0}

    db.session.commit()
    for push in pending_pushes:
        try:
            send_push_notification(*push)
        except Exception:
            current_app.logger.exception(
                "Unable to send a reminder push notification."
            )

    return {
        "events": len(due_events),
        "labs": len(due_labs),
    }
