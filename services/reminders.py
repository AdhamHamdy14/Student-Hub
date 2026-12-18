from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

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

CAIRO_TIMEZONE = ZoneInfo("Africa/Cairo")


def _as_utc(now):
    if now is None:
        return datetime.now(UTC)
    if now.tzinfo is None:
        return now.replace(tzinfo=UTC)
    return now.astimezone(UTC)


def lab_slot_start_utc(slot):
    local_start = datetime.combine(slot.date, slot.start_time).replace(
        tzinfo=CAIRO_TIMEZONE
    )
    return local_start.astimezone(UTC)


def _due_reservations(now_utc):
    event_now = now_utc.replace(tzinfo=None)
    event_window_end = event_now + timedelta(hours=24)
    event_reservations = (
        EventReservation.query.join(Profile)
        .join(Event)
        .filter(
            Profile.role == STUDENT_ROLE,
            EventReservation.status != "cancelled",
            EventReservation.reminder.is_(True),
            EventReservation.reminder_sent_at.is_(None),
            Event.date >= event_now.date(),
            Event.date <= event_window_end.date(),
        )
        .with_for_update()
        .all()
    )
    lab_window_end = now_utc + timedelta(hours=24)
    local_window_start = now_utc.astimezone(CAIRO_TIMEZONE).date()
    local_window_end = lab_window_end.astimezone(CAIRO_TIMEZONE).date()
    lab_reservations = (
        LabReservation.query.join(Profile)
        .join(LabSlot)
        .filter(
            Profile.role == STUDENT_ROLE,
            LabReservation.status == "confirmed",
            LabReservation.reminder_enabled.is_(True),
            LabReservation.reminder_sent_at.is_(None),
            LabSlot.date >= local_window_start,
            LabSlot.date <= local_window_end,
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
        if event_now < start_at <= event_window_end:
            due_events.append((reservation, start_at))

    due_labs = []
    for reservation in lab_reservations:
        start_at = lab_slot_start_utc(reservation.slot)
        if now_utc < start_at <= lab_window_end:
            due_labs.append((reservation, start_at))

    return due_events, due_labs


def process_reminders(now=None):
    now_utc = _as_utc(now)
    due_events, due_labs = _due_reservations(now_utc)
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
        reservation.reminder_sent_at = now_utc.replace(tzinfo=None)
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
        cairo_start = start_at.astimezone(CAIRO_TIMEZONE)
        body = (
            f"Your {reservation.slot.lab.name} lab slot starts "
            f"{cairo_start.strftime('%a, %d %b %Y at %H:%M')} Cairo time."
        )
        db.session.add(
            Notification(
                profile_id=reservation.profile_id,
                title=title,
                description=body,
                url=f"/labs/reservations/{reservation.id}",
            )
        )
        reservation.reminder_sent_at = now_utc
        pending_pushes.append(
            (
                reservation.profile_id,
                title,
                body,
                f"/labs/reservations/{reservation.id}",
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
