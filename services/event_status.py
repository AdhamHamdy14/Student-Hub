from datetime import datetime
from zoneinfo import ZoneInfo

from models import Event, db


CAIRO_TIMEZONE = ZoneInfo("Africa/Cairo")


def cairo_now():
    return datetime.now(CAIRO_TIMEZONE).replace(tzinfo=None)


def is_event_ended(event, now=None):
    if not event.date or not event.end_time:
        return False
    return (now or cairo_now()) > datetime.combine(event.date, event.end_time)


def close_ended_open_events(events=None, now=None):
    current_time = now or cairo_now()
    events = list(events if events is not None else Event.query.all())
    changed = False
    for event in events:
        if (
            is_event_ended(event, current_time)
            and str(event.registration_status or "").strip().lower() == "open"
        ):
            event.registration_status = "closed"
            changed = True
    if changed:
        db.session.commit()
    return events


def sort_events_open_first(events):
    def newest_first(event):
        return event.created_at or datetime.combine(event.date, event.start_time)

    open_events = [
        event
        for event in events
        if str(event.registration_status or "").strip().lower() == "open"
    ]
    closed_events = [
        event
        for event in events
        if str(event.registration_status or "").strip().lower() != "open"
    ]
    open_events.sort(key=newest_first, reverse=True)
    closed_events.sort(key=newest_first, reverse=True)
    return open_events + closed_events
