document.addEventListener("DOMContentLoaded", () => {
  const slotInputs = Array.from(
    document.querySelectorAll('input[name="slot_id"]:not(:disabled)')
  );
  const slotCards = Array.from(document.querySelectorAll(".slot-card[data-slot-day]"));
  const dayButtons = Array.from(document.querySelectorAll(".slot-day-button[data-day]"));
  const summaryDate = document.getElementById("summary-date");
  const summaryTime = document.getElementById("summary-time");
  const reserveButton = document.getElementById("reserveSlotButton");
  const reservationForm = document.getElementById("labReservationForm");
  const slotSelectionError = document.getElementById("slotSelectionError");

  const clearSlotSelectionError = () => {
    if (slotSelectionError) {
      slotSelectionError.hidden = true;
    }
    reservationForm?.classList.remove("has-validation-error");
    document.querySelector('[role="radiogroup"][aria-label="Lab time slots"]')
      ?.removeAttribute("aria-invalid");
  };

  const updateReservationSummary = () => {
    if (slotInputs.length === 0) {
      return;
    }

    const selectedSlot = slotInputs.find((input) => input.checked);
    if (summaryDate) {
      summaryDate.textContent = selectedSlot ? selectedSlot.dataset.date : "—";
    }
    if (summaryTime) {
      summaryTime.textContent = selectedSlot ? selectedSlot.dataset.time : "Choose a slot";
    }
    if (selectedSlot) {
      clearSlotSelectionError();
    }
  };

  const selectDay = (day) => {
    dayButtons.forEach((button) => {
      const isSelected = button.dataset.day === day;
      button.classList.toggle("is-active", isSelected);
      button.setAttribute("aria-pressed", String(isSelected));
    });

    slotCards.forEach((card) => {
      const isHidden = card.dataset.slotDay !== day;
      card.hidden = isHidden;
      if (isHidden) {
        const input = card.querySelector('input[name="slot_id"]');
        if (input && !input.disabled) {
          input.checked = false;
        }
      }
    });

    updateReservationSummary();
  };

  dayButtons.forEach((button) => {
    button.addEventListener("click", () => selectDay(button.dataset.day));
  });

  slotInputs.forEach((input) => {
    input.addEventListener("change", updateReservationSummary);
  });

  const initialDay = dayButtons.find(
    (button) => button.getAttribute("aria-pressed") === "true"
  );
  if (initialDay) {
    selectDay(initialDay.dataset.day);
  } else {
    updateReservationSummary();
  }

  if (reservationForm) {
    reservationForm.addEventListener("submit", (event) => {
      const selectedSlot = slotInputs.find((input) => input.checked);
      if (!selectedSlot) {
        event.preventDefault();
        if (slotSelectionError) {
          slotSelectionError.hidden = false;
        }
        reservationForm?.classList.add("has-validation-error");
        document.querySelector('[role="radiogroup"][aria-label="Lab time slots"]')
          ?.setAttribute("aria-invalid", "true");
        slotSelectionError?.scrollIntoView({ behavior: "smooth", block: "center" });
        return;
      }

      if (reserveButton) {
        reserveButton.disabled = true;
        reserveButton.textContent = "Reserving slot...";
      }
    });
  }

  const searchInput = document.getElementById("labSearchInput");
  if (searchInput) {
    let searchTimer;
    searchInput.addEventListener("input", () => {
      window.clearTimeout(searchTimer);
      searchTimer = window.setTimeout(() => {
        searchInput.form.requestSubmit();
      }, 500);
    });
  }
});
