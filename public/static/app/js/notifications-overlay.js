function initializeNotificationOverlay() {
  const bell = document.getElementById("notification-bell");
  const overlay = document.getElementById("notification-overlay");
  const panel = document.getElementById("notification-popover");
  const closeButton = document.getElementById("notification-overlay-close");
  if (
    !(bell instanceof HTMLButtonElement) ||
    !(overlay instanceof HTMLElement) ||
    !(panel instanceof HTMLElement) ||
    !(closeButton instanceof HTMLButtonElement)
  ) {
    return;
  }

  const openOverlay = () => {
    overlay.hidden = false;
    bell.setAttribute("aria-expanded", "true");
    document.body.classList.add("notification-overlay-open");
    closeButton.focus();
  };

  const closeOverlay = (restoreFocus = true) => {
    overlay.hidden = true;
    bell.setAttribute("aria-expanded", "false");
    document.body.classList.remove("notification-overlay-open");
    if (restoreFocus) bell.focus();
  };

  bell.addEventListener("click", () => {
    if (overlay.hidden) openOverlay();
    else closeOverlay(false);
  });
  closeButton.addEventListener("click", () => closeOverlay());
  overlay.addEventListener("click", (event) => {
    if (event.target === overlay) closeOverlay();
  });

  document.addEventListener("keydown", (event) => {
    if (overlay.hidden) return;

    if (event.key === "Escape") {
      event.preventDefault();
      closeOverlay();
      return;
    }

    if (event.key !== "Tab") return;
    const focusable = [
      ...panel.querySelectorAll(
        'a[href], button:not([disabled]), [tabindex]:not([tabindex="-1"])',
      ),
    ].filter((element) => !element.hidden && element.getClientRects().length);

    if (!focusable.length) {
      event.preventDefault();
      panel.focus();
      return;
    }

    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  });

  const markReadButtons = [
    ...document.querySelectorAll("[data-mark-all-notifications-read]"),
  ];
  if (!markReadButtons.length) return;

  const statuses = [
    ...document.querySelectorAll(".notification-action-status"),
  ];
  const setStatus = (message) => {
    statuses.forEach((status) => {
      status.textContent = message;
      status.hidden = !message;
    });
  };

  markReadButtons.forEach((button) => {
    button.addEventListener("click", async () => {
      if (button.disabled) return;
      const endpoint = button.dataset.url;
      const csrfToken = button.dataset.csrf || "";
      if (!endpoint) {
        setStatus("Unable to mark notifications as read. Please try again.");
        return;
      }

      markReadButtons.forEach((markReadButton) => {
        markReadButton.disabled = true;
      });
      setStatus("");

      try {
        const response = await fetch(endpoint, {
          method: "POST",
          credentials: "same-origin",
          headers: {
            "X-Requested-With": "XMLHttpRequest",
            "X-CSRF-Token": csrfToken,
          },
        });
        if (!response.ok) {
          throw new Error(`Mark-all-as-read request failed (${response.status}).`);
        }

        document.querySelectorAll(".notification-unread-badge").forEach((badge) => {
          badge.hidden = true;
        });
        document.querySelectorAll(".notification-item").forEach((item) => {
          item.classList.remove(
            "notif-blue",
            "notif-green",
            "notif-amber",
            "notif-purple",
          );
          item.classList.add("is-read");
        });
        markReadButtons.forEach((markReadButton) => {
          markReadButton.disabled = true;
        });
        bell.setAttribute("aria-label", "Notifications");
        setStatus("");
      } catch (error) {
        console.error("Unable to mark notifications as read.", error);
        markReadButtons.forEach((markReadButton) => {
          markReadButton.disabled = false;
        });
        setStatus("Unable to mark notifications as read. Please try again.");
      }
    });
  });
}

document.addEventListener("DOMContentLoaded", initializeNotificationOverlay);
