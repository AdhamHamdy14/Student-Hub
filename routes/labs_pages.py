from datetime import date, datetime, time

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, url_for
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from models import Lab, LabReservation, LabSlot, Profile, db
from services.csrf import csrf_protect
from services.notifications import create_student_notification
from services.roles import (
    ADMIN_ROLE,
    TA_DEPARTMENTS,
    STUDENT_ROLE,
    can_manage_lab,
    ta_department_for_role,
)

labs_pages = Blueprint("labs_pages", __name__)
LAB_STATUSES = frozenset({"available", "maintenance", "closed"})


@labs_pages.before_request
def require_login():
    if not getattr(g, "current_user", None):
        return redirect(url_for("auth_pages.login"))


def _require_lab_manager(lab=None):
    role = g.current_user.role
    if role != ADMIN_ROLE and ta_department_for_role(role) is None:
        abort(403)
    if lab is not None and not can_manage_lab(role, lab.department):
        abort(403)


def _positive_int(value):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _parse_slot_form(lab):
    try:
        slot_date = date.fromisoformat(request.form.get("date", ""))
        start_time = time.fromisoformat(request.form.get("start_time", ""))
        end_time = time.fromisoformat(request.form.get("end_time", ""))
    except ValueError:
        flash("Enter a valid date and time for the lab slot.", "error")
        return None

    capacity = _positive_int(request.form.get("capacity"))
    if capacity is None or capacity > lab.capacity:
        flash("Slot capacity must be positive and no greater than the lab capacity.", "error")
        return None
    if end_time <= start_time:
        flash("The slot end time must be after its start time.", "error")
        return None

    availability = request.form.get("availability", "available")
    if availability not in {"available", "unavailable"}:
        flash("Choose a valid slot availability.", "error")
        return None

    return {
        "date": slot_date,
        "start_time": start_time,
        "end_time": end_time,
        "capacity": capacity,
        "is_active": availability == "available",
    }


def _active_reservation_count(slot):
    if slot is None:
        return 0
    return LabReservation.query.filter(
        LabReservation.slot_id == slot.id,
        LabReservation.status != "cancelled",
    ).count()


def _slot_reservation_for(slot, profile_id):
    return LabReservation.query.filter(
        LabReservation.slot_id == slot.id,
        LabReservation.profile_id == profile_id,
        LabReservation.status != "cancelled",
    ).first()


def _active_lab_reservation(lab_id, profile_id):
    return (
        LabReservation.query.join(LabSlot)
        .filter(
            LabSlot.lab_id == lab_id,
            LabReservation.profile_id == profile_id,
            LabReservation.status != "cancelled",
        )
        .first()
    )


def _reservation_counts_by_slot(slot_ids):
    if not slot_ids:
        return {}
    rows = (
        db.session.query(
            LabReservation.slot_id,
            func.count(LabReservation.id),
        )
        .filter(
            LabReservation.slot_id.in_(slot_ids),
            LabReservation.status != "cancelled",
        )
        .group_by(LabReservation.slot_id)
        .all()
    )
    return {slot_id: count for slot_id, count in rows}


def _upcoming_reservations(reservations):
    now = datetime.now()
    return sorted(
        (
            reservation
            for reservation in reservations
            if datetime.combine(
                reservation.slot.date,
                reservation.slot.end_time,
            )
            >= now
        ),
        key=lambda reservation: (
            reservation.slot.date,
            reservation.slot.start_time,
        ),
    )


def _slot_is_bookable(slot, lab):
    if lab.status != "available" or not slot.is_active:
        return False
    slot_end = datetime.combine(slot.date, slot.end_time)
    return slot.date >= date.today() and slot_end >= datetime.now()


def _slots_overlap(first, second):
    return (
        first.date == second.date
        and first.start_time < second.end_time
        and second.start_time < first.end_time
    )


@labs_pages.get("/labs")
def labs():
    role = g.current_user.role
    labs_list = Lab.query.order_by(Lab.department.asc(), Lab.name.asc()).all()
    manager_department = ta_department_for_role(role)
    if role == ADMIN_ROLE or manager_department is not None:
        return render_template(
            "labs/manage.html",
            labs=labs_list,
            manager_department=manager_department,
        )

    active_reservations = (
        LabReservation.query.join(LabSlot)
        .filter(
            LabReservation.profile_id == g.current_user.id,
            LabReservation.status != "cancelled",
        )
        .all()
    )
    reservation_by_lab = {
        reservation.slot.lab_id: reservation for reservation in active_reservations
    }
    now = datetime.now()
    all_slots = (
        LabSlot.query.filter(
            LabSlot.is_active.is_(True),
            LabSlot.date >= date.today(),
        )
        .order_by(LabSlot.date.asc(), LabSlot.start_time.asc())
        .all()
    )
    slots_by_lab = {lab.id: [] for lab in labs_list}
    for slot in all_slots:
        if datetime.combine(slot.date, slot.end_time) >= now:
            slots_by_lab.setdefault(slot.lab_id, []).append(slot)

    slot_counts = _reservation_counts_by_slot([slot.id for slot in all_slots])
    cards = []
    for lab in labs_list:
        lab_slots = slots_by_lab.get(lab.id, [])
        available_slots = [
            slot
            for slot in lab_slots
            if slot_counts.get(slot.id, 0) < slot.capacity
        ]
        reservation = reservation_by_lab.get(lab.id)
        cards.append(
            {
                "lab": lab,
                "reservation": reservation,
                "available_slot_count": len(available_slots),
                "seats_left": sum(
                    max(0, slot.capacity - slot_counts.get(slot.id, 0))
                    for slot in available_slots
                ),
                "is_available": lab.status == "available"
                and bool(available_slots),
            }
        )

    view_filter = request.args.get("view", "all").strip().lower()
    department_filter = request.args.get("department", "").strip()
    search_query = request.args.get("q", "").strip()
    departments = sorted(
        {lab.department for lab in labs_list if lab.department}
    )
    filtered_cards = cards
    if view_filter == "mine":
        filtered_cards = [card for card in filtered_cards if card["reservation"]]
    elif view_filter == "available":
        filtered_cards = [
            card
            for card in filtered_cards
            if card["is_available"] and card["reservation"] is None
        ]
    else:
        view_filter = "all"

    if department_filter:
        filtered_cards = [
            card
            for card in filtered_cards
            if (card["lab"].department or "").lower()
            == department_filter.lower()
        ]

    if search_query:
        needle = search_query.lower()
        filtered_cards = [
            card
            for card in filtered_cards
            if needle
            in (
                f"{card['lab'].name} "
                f"{card['lab'].department or ''} "
                f"{card['lab'].room} "
                f"{card['lab'].supervisor or ''}"
            ).lower()
        ]

    counts = {
        "all": len(cards),
        "mine": sum(1 for card in cards if card["reservation"]),
        "available": sum(
            1
            for card in cards
            if card["is_available"] and card["reservation"] is None
        ),
    }

    return render_template(
        "labs/labs.html",
        cards=filtered_cards,
        departments=departments,
        counts=counts,
        active_view=view_filter,
        active_department=department_filter,
        search_query=search_query,
        sidebar_current="labs",
        sidebar_lab_count=len(labs_list),
        sidebar_booking_count=len(
            _upcoming_reservations(active_reservations)
        ),
    )


def _require_student_reservation_access():
    if g.current_user.role != STUDENT_ROLE:
        abort(403)


@labs_pages.get("/labs/<int:lab_id>/book")
@labs_pages.get("/labs/<int:lab_id>")
def book_lab(lab_id):
    _require_student_reservation_access()
    lab = db.get_or_404(Lab, lab_id)
    now = datetime.now()
    slots = (
        LabSlot.query.filter(
            LabSlot.lab_id == lab.id,
            LabSlot.is_active.is_(True),
            LabSlot.date >= date.today(),
        )
        .order_by(LabSlot.date.asc(), LabSlot.start_time.asc())
        .all()
    )
    slots = [
        slot
        for slot in slots
        if datetime.combine(slot.date, slot.end_time) >= now
    ]
    slot_counts = _reservation_counts_by_slot([slot.id for slot in slots])
    existing_reservation = _active_lab_reservation(lab.id, g.current_user.id)
    return render_template(
        "labs/book.html",
        lab=lab,
        slots=slots,
        slot_counts=slot_counts,
        existing_reservation=existing_reservation,
        student_reservations={
            slot.id: _slot_reservation_for(slot, g.current_user.id)
            for slot in slots
        },
        sidebar_current="labs",
        sidebar_lab_count=Lab.query.count(),
        sidebar_booking_count=len(
            _upcoming_reservations(
                LabReservation.query.filter(
                    LabReservation.profile_id == g.current_user.id,
                    LabReservation.status != "cancelled",
                ).all()
            )
        ),
    )


@labs_pages.get("/labs/bookings")
def my_lab_bookings():
    _require_student_reservation_access()
    bookings = _upcoming_reservations(
        LabReservation.query.filter(
            LabReservation.profile_id == g.current_user.id,
            LabReservation.status != "cancelled",
        ).all()
    )
    return render_template(
        "labs/bookings.html",
        bookings=bookings,
        sidebar_current="bookings",
        sidebar_lab_count=Lab.query.count(),
        sidebar_booking_count=len(bookings),
    )


@labs_pages.post("/labs/<int:lab_id>/book")
@labs_pages.post("/labs/<int:lab_id>/reserve")
@csrf_protect
def submit_lab_booking(lab_id):
    _require_student_reservation_access()
    slot_id = _positive_int(request.form.get("slot_id"))
    if slot_id is None:
        flash("Choose an available lab time before confirming.", "error")
        return redirect(url_for("labs_pages.book_lab", lab_id=lab_id))
    slot = LabSlot.query.filter_by(lab_id=lab_id, id=slot_id).first_or_404()
    return _reserve_slot(lab_id, slot.id)


@labs_pages.get("/labs/reservations/<int:reservation_id>")
def lab_reservation_confirmed(reservation_id):
    _require_student_reservation_access()
    reservation = LabReservation.query.filter_by(
        id=reservation_id,
        profile_id=g.current_user.id,
        status="confirmed",
    ).first_or_404()
    return render_template(
        "labs/confirmed.html",
        reservation=reservation,
        sidebar_current="labs",
        sidebar_lab_count=Lab.query.count(),
        sidebar_booking_count=len(
            _upcoming_reservations(
                LabReservation.query.filter(
                    LabReservation.profile_id == g.current_user.id,
                    LabReservation.status != "cancelled",
                ).all()
            )
        ),
    )


def _render_lab_editor(lab=None, status_code=200):
    slots = []
    selected_slot = None
    selected_slot_reservations = 0
    if lab is not None:
        slots = (
            LabSlot.query.filter_by(lab_id=lab.id)
            .order_by(LabSlot.date.asc(), LabSlot.start_time.asc())
            .all()
        )
        raw_slot_id = request.args.get("slot_id")
        if raw_slot_id is not None:
            slot_id = _positive_int(raw_slot_id)
            if slot_id is None:
                abort(404)
            selected_slot = LabSlot.query.filter_by(
                id=slot_id,
                lab_id=lab.id,
            ).first_or_404()
            selected_slot_reservations = _active_reservation_count(selected_slot)

    response = render_template(
        "labs/edit.html",
        lab=lab,
        slots=slots,
        selected_slot=selected_slot,
        selected_slot_reservations=selected_slot_reservations,
        departments=TA_DEPARTMENTS,
        manager_department=ta_department_for_role(g.current_user.role),
    )
    return response if status_code == 200 else (response, status_code)


@labs_pages.get("/labs/new")
def new_lab():
    _require_lab_manager()
    return _render_lab_editor()


@labs_pages.get("/labs/<int:lab_id>/edit")
def edit_lab(lab_id):
    lab = db.get_or_404(Lab, lab_id)
    _require_lab_manager(lab)
    return _render_lab_editor(lab)


@labs_pages.get("/labs/<int:lab_id>/saved")
def lab_saved(lab_id):
    lab = db.get_or_404(Lab, lab_id)
    _require_lab_manager(lab)
    slot = None
    slot_id = request.args.get("slot_id", type=int)
    if slot_id is not None:
        slot = LabSlot.query.filter_by(id=slot_id, lab_id=lab.id).first_or_404()

    return render_template(
        "labs/saved.html",
        lab=lab,
        slot=slot,
        slot_reservations=_active_reservation_count(slot),
    )


def _parse_lab_form():
    role = g.current_user.role
    name = request.form.get("name", "").strip()
    room = request.form.get("room", "").strip()
    capacity = _positive_int(request.form.get("capacity"))
    department = (
        request.form.get("department", "").strip().upper()
        if role == ADMIN_ROLE
        else ta_department_for_role(role)
    )
    status = request.form.get("status", "available")
    supervisor = request.form.get("supervisor", "").strip() or None
    notes = request.form.get("notes", "").strip() or None

    if not name or not room or capacity is None:
        flash("Enter a lab name, room, and positive capacity.", "error")
        return None
    if department not in TA_DEPARTMENTS:
        flash("Choose a valid department for this lab.", "error")
        return None
    if status not in LAB_STATUSES:
        flash("Choose a valid lab status.", "error")
        return None

    return {
        "name": name,
        "room": room,
        "capacity": capacity,
        "department": department,
        "status": status,
        "supervisor": supervisor,
        "notes": notes,
    }


@labs_pages.post("/labs")
@csrf_protect
def create_lab():
    _require_lab_manager()
    lab_data = _parse_lab_form()
    if lab_data is None:
        return _render_lab_editor(status_code=400)

    lab = Lab(**lab_data)
    db.session.add(lab)
    db.session.commit()
    flash("Lab created.", "success")
    return redirect(url_for("labs_pages.lab_saved", lab_id=lab.id))


@labs_pages.post("/labs/<int:lab_id>/update")
@csrf_protect
def update_lab(lab_id):
    lab = db.get_or_404(Lab, lab_id)
    _require_lab_manager(lab)
    lab_data = _parse_lab_form()
    if lab_data is None:
        return _render_lab_editor(lab, status_code=400)

    for field, value in lab_data.items():
        setattr(lab, field, value)
    db.session.commit()
    flash("Lab updated.", "success")
    return redirect(url_for("labs_pages.lab_saved", lab_id=lab.id))


@labs_pages.post("/labs/<int:lab_id>/delete")
@csrf_protect
def delete_lab(lab_id):
    lab = db.get_or_404(Lab, lab_id)
    _require_lab_manager(lab)

    has_reservations = (
        LabReservation.query.join(LabSlot)
        .filter(LabSlot.lab_id == lab.id)
        .first()
        is not None
    )
    if has_reservations:
        flash("A lab with reservations cannot be deleted. Close it instead.", "error")
        return redirect(url_for("labs_pages.labs"))

    LabSlot.query.filter_by(lab_id=lab.id).delete(synchronize_session=False)
    db.session.delete(lab)
    db.session.commit()
    flash("Lab deleted.", "success")
    return redirect(url_for("labs_pages.labs"))


@labs_pages.post("/labs/<int:lab_id>/slots")
@csrf_protect
def create_slot(lab_id):
    lab = db.get_or_404(Lab, lab_id)
    _require_lab_manager(lab)
    slot_data = _parse_slot_form(lab)
    if slot_data is None:
        return redirect(url_for("labs_pages.edit_lab", lab_id=lab.id))

    slot = LabSlot(lab_id=lab.id, **slot_data)
    db.session.add(slot)
    db.session.commit()
    flash("Lab slot created.", "success")
    return redirect(
        url_for("labs_pages.lab_saved", lab_id=lab.id, slot_id=slot.id)
    )


@labs_pages.post("/labs/<int:lab_id>/slots/<int:slot_id>/update")
@csrf_protect
def update_slot(lab_id, slot_id):
    lab = db.get_or_404(Lab, lab_id)
    _require_lab_manager(lab)
    slot = LabSlot.query.filter_by(id=slot_id, lab_id=lab.id).first_or_404()

    if _active_reservation_count(slot):
        flash("A slot with active reservations cannot be edited.", "error")
        return redirect(
            url_for("labs_pages.edit_lab", lab_id=lab.id, slot_id=slot.id)
        )

    slot_data = _parse_slot_form(lab)
    if slot_data is None:
        return redirect(
            url_for("labs_pages.edit_lab", lab_id=lab.id, slot_id=slot.id)
        )

    for field, value in slot_data.items():
        setattr(slot, field, value)
    db.session.commit()
    flash("Lab slot updated.", "success")
    return redirect(
        url_for("labs_pages.lab_saved", lab_id=lab.id, slot_id=slot.id)
    )


@labs_pages.post("/labs/<int:lab_id>/slots/<int:slot_id>/toggle")
@csrf_protect
def toggle_slot(lab_id, slot_id):
    lab = db.get_or_404(Lab, lab_id)
    _require_lab_manager(lab)
    slot = LabSlot.query.filter_by(id=slot_id, lab_id=lab.id).first_or_404()
    slot.is_active = not slot.is_active
    db.session.commit()
    flash("Lab slot updated.", "success")
    return redirect(
        url_for("labs_pages.lab_saved", lab_id=lab.id, slot_id=slot.id)
    )


def _reserve_slot(lab_id, slot_id):
    _require_student_reservation_access()
    lab = db.get_or_404(Lab, lab_id)
    slot = (
        LabSlot.query.filter_by(id=slot_id, lab_id=lab.id)
        .with_for_update()
        .first_or_404()
    )
    db.session.query(Profile).filter_by(id=g.current_user.id).with_for_update().first()

    if not _slot_is_bookable(slot, lab):
        flash("This lab slot is unavailable or has already ended.", "error")
        return redirect(url_for("labs_pages.book_lab", lab_id=lab.id))

    existing_in_lab = _active_lab_reservation(lab.id, g.current_user.id)
    if existing_in_lab:
        if existing_in_lab.slot_id == slot.id:
            flash("You have already reserved this lab slot.", "success")
        else:
            flash("You already have a reservation in this lab.", "error")
        return redirect(
            url_for(
                "labs_pages.lab_reservation_confirmed",
                reservation_id=existing_in_lab.id,
            )
        )

    active_count = _active_reservation_count(slot)
    if active_count >= slot.capacity:
        flash("This lab slot is full.", "error")
        return redirect(url_for("labs_pages.book_lab", lab_id=lab.id))

    active_reservations = (
        LabReservation.query.filter(
            LabReservation.profile_id == g.current_user.id,
            LabReservation.status != "cancelled",
        )
        .all()
    )
    active_slot_ids = [reservation.slot_id for reservation in active_reservations]
    if active_slot_ids:
        other_slots = LabSlot.query.filter(LabSlot.id.in_(active_slot_ids)).all()
        if any(_slots_overlap(slot, other_slot) for other_slot in other_slots):
            flash("You already have a reservation that overlaps this time.", "error")
            return redirect(url_for("labs_pages.book_lab", lab_id=lab.id))

    reservation = LabReservation(
        profile_id=g.current_user.id,
        slot_id=slot.id,
        status="confirmed",
    )
    try:
        db.session.add(reservation)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        current_app.logger.exception("Unable to reserve lab slot.")
        flash("Unable to reserve this slot. Please try again.", "error")
        return redirect(url_for("labs_pages.book_lab", lab_id=lab.id))

    create_student_notification(
        g.current_user,
        "Lab reservation confirmed",
        f"Your reservation for {lab.name} on {slot.date} at {slot.start_time.strftime('%H:%M')} is confirmed.",
        url_for("labs_pages.my_lab_bookings"),
    )

    return redirect(
        url_for("labs_pages.lab_reservation_confirmed", reservation_id=reservation.id)
    )


@labs_pages.post("/labs/<int:lab_id>/slots/<int:slot_id>/reserve")
@csrf_protect
def reserve_slot(lab_id, slot_id):
    return _reserve_slot(lab_id, slot_id)


@labs_pages.post("/labs/<int:lab_id>/slots/<int:slot_id>/cancel")
@csrf_protect
def cancel_slot_reservation(lab_id, slot_id):
    _require_student_reservation_access()
    lab = db.get_or_404(Lab, lab_id)
    slot = LabSlot.query.filter_by(id=slot_id, lab_id=lab.id).first_or_404()
    reservation = _slot_reservation_for(slot, g.current_user.id)

    if not reservation:
        flash("No active reservation was found for this slot.", "error")
        return redirect(url_for("labs_pages.labs"))

    if datetime.combine(slot.date, slot.end_time) < datetime.now():
        flash("A reservation cannot be cancelled after the slot has ended.", "error")
        return redirect(url_for("labs_pages.book_lab", lab_id=lab.id))

    reservation.status = "cancelled"
    db.session.commit()
    create_student_notification(
        g.current_user,
        "Lab reservation cancelled",
        f"Your reservation for {lab.name} on {slot.date} at {slot.start_time.strftime('%H:%M')} was cancelled.",
        url_for("labs_pages.my_lab_bookings"),
    )
    flash("Lab reservation cancelled.", "success")
    return redirect(url_for("labs_pages.book_lab", lab_id=lab.id))
