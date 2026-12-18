function initializeMobileNavigation() {
  const navbar = document.querySelector(".navbar");
  const toggle = navbar?.querySelector(".mobile-menu-toggle");
  const menu = navbar?.querySelector("#primary-navigation");
  if (!navbar || !toggle || !menu) return;

  const setOpen = (open, returnFocus = false) => {
    navbar.classList.toggle("menu-open", open);
    toggle.setAttribute("aria-expanded", String(open));
    toggle.setAttribute(
      "aria-label",
      open ? "Close navigation menu" : "Open navigation menu",
    );
    if (returnFocus) toggle.focus();
  };

  toggle.addEventListener("click", () => {
    setOpen(toggle.getAttribute("aria-expanded") !== "true");
  });

  document.addEventListener("click", (event) => {
    if (!navbar.contains(event.target)) setOpen(false);
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && toggle.getAttribute("aria-expanded") === "true") {
      setOpen(false, true);
    }
  });

  menu.querySelectorAll("a[href]").forEach((link) => {
    link.addEventListener("click", () => setOpen(false));
  });

  window.addEventListener("resize", () => {
    if (window.innerWidth > 1100) setOpen(false);
  });
}

document.addEventListener("DOMContentLoaded", initializeMobileNavigation);

function initializeMobileNotifications() {
  const menu = document.querySelector(".mobile-notification-menu");
  const toggle = menu?.querySelector(".mobile-notification-toggle");
  const popover = menu?.querySelector(".mobile-notification-popover");
  if (!menu || !toggle || !popover) return;

  const setOpen = (open, returnFocus = false) => {
    popover.hidden = !open;
    toggle.setAttribute("aria-expanded", String(open));
    if (returnFocus) toggle.focus();
  };

  toggle.addEventListener("click", () => {
    setOpen(toggle.getAttribute("aria-expanded") !== "true");
  });

  document.addEventListener("click", (event) => {
    if (!menu.contains(event.target)) setOpen(false);
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && toggle.getAttribute("aria-expanded") === "true") {
      setOpen(false, true);
    }
  });
}

document.addEventListener("DOMContentLoaded", initializeMobileNotifications);

function initializeConfirmationModal() {
  const modal = document.getElementById("confirmation-modal");
  const title = document.getElementById("confirmation-title");
  const message = document.getElementById("confirmation-message");
  const cancelButton = document.getElementById("confirmation-cancel");
  const confirmButton = document.getElementById("confirmation-action");
  if (!modal || !title || !message || !cancelButton || !confirmButton) return;

  let pendingAction = null;
  let previousFocus = null;

  const closeModal = (restoreFocus = true) => {
    modal.hidden = true;
    document.body.classList.remove("confirm-modal-open");
    pendingAction = null;
    if (restoreFocus) previousFocus?.focus();
    previousFocus = null;
  };

  const openModal = (trigger) => {
    previousFocus = trigger;
    pendingAction = trigger;
    title.textContent = trigger.dataset.confirmTitle || "Confirm action";
    message.textContent = trigger.dataset.confirm || "Are you sure?";
    confirmButton.textContent = trigger.dataset.confirmOk || "Confirm";
    confirmButton.classList.toggle(
      "confirm-modal-action--danger",
      trigger.dataset.confirmVariant === "danger",
    );
    confirmButton.classList.toggle(
      "confirm-modal-action--primary",
      trigger.dataset.confirmVariant !== "danger",
    );
    modal.hidden = false;
    document.body.classList.add("confirm-modal-open");
    cancelButton.focus();
  };

  const proceed = () => {
    const action = pendingAction;
    closeModal(false);
    if (!action) return;

    action.dataset.confirmProceeding = "true";
    if (action instanceof HTMLFormElement) {
      action.requestSubmit();
    } else {
      action.click();
    }
    delete action.dataset.confirmProceeding;
  };

  document.querySelectorAll("[data-confirm]").forEach((trigger) => {
    if (trigger instanceof HTMLFormElement) {
      trigger.addEventListener("submit", (event) => {
        if (trigger.dataset.confirmProceeding === "true") return;
        event.preventDefault();
        openModal(trigger);
      });
      return;
    }

    trigger.addEventListener("click", (event) => {
      if (trigger.dataset.confirmProceeding === "true") return;
      event.preventDefault();
      openModal(trigger);
    });
  });

  cancelButton.addEventListener("click", () => closeModal());
  confirmButton.addEventListener("click", proceed);

  modal.addEventListener("click", (event) => {
    if (event.target === modal) closeModal();
  });

  document.addEventListener("keydown", (event) => {
    if (modal.hidden) return;

    if (event.key === "Escape") {
      event.preventDefault();
      closeModal();
      return;
    }

    if (event.key !== "Tab") return;
    const focusable = [...modal.querySelectorAll(
      'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
    )].filter((element) => !element.hidden);
    if (!focusable.length) return;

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
}

document.addEventListener("DOMContentLoaded", initializeConfirmationModal);

function initializeSidebarDrawers() {
  const toggles = [...document.querySelectorAll("[data-sidebar-toggle]")];
  if (!toggles.length) return;

  const mobileQuery = window.matchMedia("(max-width: 900px)");
  const backdrop = document.createElement("div");
  backdrop.className = "sidebar-drawer-backdrop";
  backdrop.hidden = true;
  document.body.appendChild(backdrop);

  let activePanel = null;
  let activeToggle = null;

  const syncAccessibility = () => {
    toggles.forEach((toggle) => {
      const panel = document.getElementById(toggle.dataset.sidebarToggle);
      if (!panel) return;
      if (mobileQuery.matches) {
        panel.setAttribute(
          "aria-hidden",
          String(!panel.classList.contains("is-open")),
        );
      } else {
        panel.removeAttribute("aria-hidden");
      }
    });
  };

  const closeDrawer = (restoreFocus = true) => {
    if (!activePanel || !activeToggle) return;
    activePanel.classList.remove("is-open");
    activeToggle.setAttribute("aria-expanded", "false");
    backdrop.classList.remove("is-open");
    document.body.classList.remove("sidebar-drawer-open");
    const panelToClose = activePanel;
    const toggleToRestore = activeToggle;
    activePanel = null;
    activeToggle = null;
    window.setTimeout(() => {
      if (!activePanel) backdrop.hidden = true;
    }, 220);
    panelToClose.setAttribute("aria-hidden", "true");
    if (restoreFocus) toggleToRestore.focus();
  };

  const openDrawer = (toggle) => {
    const panel = document.getElementById(toggle.dataset.sidebarToggle);
    if (!panel || !mobileQuery.matches) return;
    activePanel = panel;
    activeToggle = toggle;
    backdrop.hidden = false;
    panel.classList.add("is-open");
    toggle.setAttribute("aria-expanded", "true");
    panel.setAttribute("aria-hidden", "false");
    document.body.classList.add("sidebar-drawer-open");
    requestAnimationFrame(() => backdrop.classList.add("is-open"));
    panel.querySelector("a")?.focus();
  };

  toggles.forEach((toggle) => {
    const panel = document.getElementById(toggle.dataset.sidebarToggle);
    if (!panel) return;

    toggle.addEventListener("click", () => {
      if (toggle.getAttribute("aria-expanded") === "true") {
        closeDrawer();
      } else {
        openDrawer(toggle);
      }
    });

    panel.querySelectorAll("a").forEach((link) => {
      link.addEventListener("click", () => closeDrawer(false));
    });
  });

  backdrop.addEventListener("click", () => closeDrawer());
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && activePanel) {
      event.preventDefault();
      closeDrawer();
    }
  });

  mobileQuery.addEventListener("change", () => {
    closeDrawer(false);
    syncAccessibility();
  });
  syncAccessibility();
}

document.addEventListener("DOMContentLoaded", initializeSidebarDrawers);

function initializeDateTimePickers() {
  if (!window.flatpickr) return;

  document.querySelectorAll(
    'input[type="date"], input[type="time"], input[type="datetime-local"]',
  ).forEach((input) => {
    const isTime = input.type === "time";
    const isDateTime = input.type === "datetime-local";
    const options = {
      disableMobile: true,
      allowInput: true,
      dateFormat: isTime ? "H:i" : isDateTime ? "Y-m-dTH:i" : "Y-m-d",
      time_24hr: true,
    };

    if (isTime || isDateTime) {
      options.enableTime = true;
      options.noCalendar = isTime;
    }
    if (isTime) {
      if (input.min) options.minTime = input.min;
      if (input.max) options.maxTime = input.max;
    } else {
      if (input.min) options.minDate = input.min;
      if (input.max) options.maxDate = input.max;
    }

    window.flatpickr(input, options);
  });
}

document.addEventListener("DOMContentLoaded", initializeDateTimePickers);

window.addEventListener("pageshow", (event) => {
  if (event.persisted) window.location.reload();
});