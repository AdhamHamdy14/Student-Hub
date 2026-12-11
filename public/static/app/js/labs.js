document.addEventListener("DOMContentLoaded", () => {
  const slotInputs = Array.from(
    document.querySelectorAll('input[name="slot_id"]:not(:disabled)')
  );
  const summaryDate = document.getElementById("summary-date");
  const summaryTime = document.getElementById("summary-time");
  const reserveButton = document.getElementById("reserveSlotButton");

  const updateReservationSummary = () => {
    const selectedSlot = slotInputs.find((input) => input.checked);
    if (summaryDate) {
      summaryDate.textContent = selectedSlot ? selectedSlot.dataset.date : "—";
    }
    if (summaryTime) {
      summaryTime.textContent = selectedSlot ? selectedSlot.dataset.time : "Choose a slot";
    }
    if (reserveButton) {
      reserveButton.disabled = !selectedSlot;
    }
  };

  slotInputs.forEach((input) => {
    input.addEventListener("change", updateReservationSummary);
  });
  updateReservationSummary();

  document.querySelectorAll(".js-confirm-form").forEach((form) => {
    form.addEventListener("submit", (event) => {
      const message =
        form.dataset.confirm ||
        "Are you sure you want to cancel this reservation?";
      if (!window.confirm(message)) {
        event.preventDefault();
      }
    });
  });

  const reservationForm = document.getElementById("labReservationForm");
  if (reservationForm) {
    reservationForm.addEventListener("submit", () => {
      if (reserveButton && !reserveButton.disabled) {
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
