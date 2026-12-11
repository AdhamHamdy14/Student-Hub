from datetime import date, datetime, time

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, url_for
from sqlalchemy.exc import IntegrityError

from models import Lab, LabReservation, LabSlot, Profile, db
from services.csrf import csrf_protect
from services.roles import (
    ADMIN_ROLE,
    TA_DEPARTMENTS,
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

    active_reservations = LabReservation.query.filter(
        LabReservation.profile_id == g.current_user.id,
        LabReservation.status != "cancelled",
    ).all()
    student_reservations = {
        reservation.slot_id: reservation for reservation in active_reservations
    }
    slot_counts = {}
    for slot in LabSlot.query.filter(LabSlot.is_active.is_(True)).all():
        slot_counts[slot.id] = _active_reservation_count(slot)
    student_slots = {}
    now = datetime.now()
    for lab in labs_list:
        student_slots[lab.id] = [
            slot
            for slot in LabSlot.query.filter_by(lab_id=lab.id, is_active=True).order_by(
                LabSlot.date.asc(),
                LabSlot.start_time.asc(),
            ).all()
            if lab.status == "available"
            and datetime.combine(slot.date, slot.end_time) >= now
        ]
    upcoming_reservations = _upcoming_reservations(active_reservations)

    return render_template(
        "labs/labs.html",
        labs=labs_list,
        student_reservations=student_reservations,
        slot_counts=slot_counts,
        today=date.today(),
        now=datetime.now(),
        student_slots=student_slots,
        sidebar_current="labs",
        sidebar_lab_count=len(labs_list),
        sidebar_booking_count=len(upcoming_reservations),
    )


def _require_student_reservation_access():
    if g.current_user.role == ADMIN_ROLE or ta_department_for_role(g.current_user.role):
        abort(403)


@labs_pages.get("/labs/<int:lab_id>/book")
def book_lab(lab_id):
    _require_student_reservation_access()
    lab = db.get_or_404(Lab, lab_id)
    slots = (
        LabSlot.query.filter_by(lab_id=lab.id, is_active=True)
        .order_by(LabSlot.date.asc(), LabSlot.start_time.asc())
        .all()
    )
    bookable_slots = [slot for slot in slots if _slot_is_bookable(slot, lab)]
    slot_counts = {
        slot.id: _active_reservation_count(slot)
        for slot in bookable_slots
    }
    return render_template(
        "labs/book.html",
        lab=lab,
        slots=bookable_slots,
        slot_counts=slot_counts,
        student_reservations={
            slot.id: _slot_reservation_for(slot, g.current_user.id)
            for slot in bookable_slots
        },
        dates=sorted({slot.date for slot in bookable_slots}),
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

    existing = _slot_reservation_for(slot, g.current_user.id)
    if existing:
        flash("You have already reserved this lab slot.", "success")
        return redirect(
            url_for(
                "labs_pages.lab_reservation_confirmed",
                reservation_id=existing.id,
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
    lab = db.get_or_404(Lab, lab_id)
    slot = LabSlot.query.filter_by(id=slot_id, lab_id=lab.id).first_or_404()
    reservation = _slot_reservation_for(slot, g.current_user.id)

    if not reservation:
        flash("No active reservation was found for this slot.", "error")
        return redirect(url_for("labs_pages.labs"))

    if datetime.combine(slot.date, slot.end_time) < datetime.now():
        flash("A reservation cannot be cancelled after the slot has ended.", "error")
        return redirect(url_for("labs_pages.labs"))

    reservation.status = "cancelled"
    db.session.commit()
    flash("Lab reservation cancelled.", "success")
    return redirect(url_for("labs_pages.labs"))
