from datetime import date, datetime, time

from flask import (
    Blueprint,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    url_for,
)

from models import Event, EventReservation, Profile, StarredEvent, db
from services.csrf import csrf_protect
from services.notifications import create_student_notifications
from services.roles import ADMIN_ROLE, EVENT_MANAGER_ROLE, STUDENT_ROLE
from services.event_status import cairo_now, close_ended_open_events, sort_events_open_first

event_management_pages = Blueprint(
    "event_management_pages",
    __name__,
    url_prefix="/events/manage",
)


@event_management_pages.before_request
def require_event_manager():
    if not getattr(g, "current_user", None):
        return redirect(url_for("auth_pages.login"))
    if g.current_user.role not in {ADMIN_ROLE, EVENT_MANAGER_ROLE}:
        abort(403)


def _event_form_data():
    event_name = request.form.get("event_name", "").strip()
    organizer = request.form.get("organizer", "").strip()
    location = request.form.get("location", "").strip()
    category = request.form.get("category", "").strip()
    agenda = request.form.get("agenda", "").strip() or None
    status = request.form.get("registration_status", "open")

    try:
        event_date = date.fromisoformat(request.form.get("date", ""))
        start_time = time.fromisoformat(request.form.get("start_time", ""))
        end_time = time.fromisoformat(request.form.get("end_time", ""))
    except ValueError:
        flash("Enter a valid event date and time.", "error")
        return None

    capacity_text = request.form.get("capacity", "").strip()
    if capacity_text:
        try:
            capacity = int(capacity_text)
        except ValueError:
            capacity = 0
        if capacity <= 0:
            flash("Capacity must be a positive number or left blank.", "error")
            return None
    else:
        capacity = None

    if not event_name or not organizer or not location or not category:
        flash("Event name, organizer, location, and category are required.", "error")
        return None
    if end_time <= start_time:
        flash("Event end time must be after its start time.", "error")
        return None
    if status not in {"open", "closed"}:
        flash("Choose a valid registration status.", "error")
        return None

    return {
        "event_name": event_name,
        "organizer": organizer,
        "location": location,
        "category": category,
        "agenda": agenda,
        "date": event_date,
        "start_time": start_time,
        "end_time": end_time,
        "capacity": capacity,
        "registration_status": status,
    }


def _event_change_summary(event, previous):
    changes = []
    if event.date != previous["date"]:
        changes.append(f"date changed to {event.date.strftime('%a, %d %b %Y')}")
    if event.start_time != previous["start_time"] or event.end_time != previous["end_time"]:
        changes.append(
            f"time changed to {event.start_time.strftime('%H:%M')}–"
            f"{event.end_time.strftime('%H:%M')}"
        )
    if event.location != previous["location"]:
        changes.append(f"location changed to {event.location}")
    if event.capacity != previous["capacity"]:
        changes.append(
            "capacity removed"
            if event.capacity is None
            else f"capacity changed to {event.capacity}"
        )
    if event.registration_status != previous["registration_status"]:
        changes.append(
            f"registration changed to {event.registration_status}"
        )

    if not changes:
        return "Event details have been updated."
    return "Event updated: " + "; ".join(changes) + "."


def _registered_event_profiles(event_id):
    reservations = (
        EventReservation.query.join(Profile)
        .filter(
            EventReservation.event_id == event_id,
            EventReservation.status != "cancelled",
            Profile.role == STUDENT_ROLE,
        )
        .all()
    )
    return [reservation.profile for reservation in reservations]


def _notification_count_message(noun, count):
    if count is None:
        return f"{noun} updated, but notifications could not be sent."
    if count == 0:
        return f"{noun} updated. No registered students to notify."
    student_word = "student" if count == 1 else "students"
    return f"{noun} updated and notification sent to {count} registered {student_word}."


@event_management_pages.get("/")
def index():
    category_filter = request.args.get("category", "").strip()
    view_filter = request.args.get("view", "open").strip().lower()
    if view_filter not in {"all", "registered", "starred", "open", "ended"}:
        view_filter = "open"
    now = cairo_now()
    all_events = close_ended_open_events()
    all_events = sort_events_open_first(all_events)
    categories = sorted({event.category for event in all_events})
    registered_event_ids = {
        reservation.event_id
        for reservation in EventReservation.query.filter(
            EventReservation.profile_id == g.current_user.id,
            EventReservation.status != "cancelled",
        ).all()
    }
    starred_event_ids = {
        starred.event_id
        for starred in StarredEvent.query.filter_by(
            profile_id=g.current_user.id
        ).all()
    }
    reserved_counts = {}
    for reservation in EventReservation.query.filter(
        EventReservation.status != "cancelled"
    ).all():
        reserved_counts[reservation.event_id] = (
            reserved_counts.get(reservation.event_id, 0) + 1
        )

    def is_ended(event):
        return now > datetime.combine(event.date, event.end_time)

    def is_open(event):
        if (
            is_ended(event)
            or str(event.registration_status or "").strip().lower() != "open"
        ):
            return False
        return (
            event.capacity is None
            or reserved_counts.get(event.id, 0) < event.capacity
        )

    counts = {
        "all": len(all_events),
        "registered": sum(
            event.id in registered_event_ids for event in all_events
        ),
        "starred": sum(event.id in starred_event_ids for event in all_events),
        "open": sum(is_open(event) for event in all_events),
        "ended": sum(is_ended(event) for event in all_events),
    }
    events = all_events
    if view_filter == "registered":
        events = [event for event in events if event.id in registered_event_ids]
    elif view_filter == "starred":
        events = [event for event in events if event.id in starred_event_ids]
    elif view_filter == "open":
        events = [event for event in events if is_open(event)]
    elif view_filter == "ended":
        events = [event for event in events if is_ended(event)]
    else:
        view_filter = "all"

    if category_filter:
        events = [
            event
            for event in events
            if event.category.lower() == category_filter.lower()
        ]
    return render_template(
        "events/manage.html",
        events=events,
        categories=categories,
        active_category=category_filter,
        active_view=view_filter,
        counts=counts,
        all_event_count=len(all_events),
    )


@event_management_pages.get("/new")
def new_event():
    return render_template("events/edit.html", event=None)


@event_management_pages.get("/<int:event_id>/edit")
def edit_event(event_id):
    event = db.get_or_404(Event, event_id)
    return render_template("events/edit.html", event=event)


@event_management_pages.get("/<int:event_id>/saved")
def event_saved(event_id):
    event = db.get_or_404(Event, event_id)
    return render_template("events/saved.html", event=event)


@event_management_pages.post("/")
@csrf_protect
def create_event():
    event_data = _event_form_data()
    if event_data is None:
        return render_template("events/edit.html", event=None), 400

    event = Event(**event_data)
    db.session.add(event)
    db.session.commit()
    flash("Event created.", "success")
    return redirect(url_for("event_management_pages.event_saved", event_id=event.id))


@event_management_pages.post("/<int:event_id>")
@csrf_protect
def update_event(event_id):
    event = db.get_or_404(Event, event_id)
    event_data = _event_form_data()
    if event_data is None:
        return render_template("events/edit.html", event=event), 400

    previous = {
        field: getattr(event, field)
        for field in (
            "date",
            "start_time",
            "end_time",
            "location",
            "capacity",
            "registration_status",
        )
    }
    for field, value in event_data.items():
        setattr(event, field, value)
    db.session.commit()

    if request.form.get("notify_students"):
        profiles = _registered_event_profiles(event.id)
        sent = create_student_notifications(
            profiles,
            "Event updated",
            _event_change_summary(event, previous),
            url_for("events_pages.event_details", event_id=event.id),
        )
        flash(_notification_count_message("Event", sent), "success")
    else:
        flash("Event updated.", "success")
    return redirect(url_for("event_management_pages.event_saved", event_id=event.id))
