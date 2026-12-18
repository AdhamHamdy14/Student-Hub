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

function initializeCustomDropdowns() {
  const dropdowns = [...document.querySelectorAll("select[data-custom-select]")];
  if (!dropdowns.length) return;

  const closeDropdown = (dropdown) => {
    const trigger = dropdown.querySelector(".custom-dropdown-trigger");
    const menu = dropdown.querySelector(".custom-dropdown-menu");
    if (!trigger || !menu) return;
    menu.hidden = true;
    trigger.setAttribute("aria-expanded", "false");
  };

  dropdowns.forEach((select) => {
    if (select.closest(".custom-dropdown")) return;

    const wrapper = document.createElement("div");
    wrapper.className = "custom-dropdown";
    select.parentNode.insertBefore(wrapper, select);
    wrapper.appendChild(select);

    select.classList.add("custom-select-native", "custom-dropdown-native");
    select.tabIndex = -1;

    const trigger = document.createElement("button");
    trigger.type = "button";
    trigger.className = "custom-dropdown-trigger field-input";
    trigger.id = `${select.id || "custom-select"}-trigger`;
    trigger.setAttribute("aria-haspopup", "listbox");
    trigger.setAttribute("aria-expanded", "false");

    const triggerText = document.createElement("span");
    triggerText.className = "custom-dropdown-text";
    const chevron = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    chevron.setAttribute("viewBox", "0 0 24 24");
    chevron.setAttribute("aria-hidden", "true");
    chevron.classList.add("custom-dropdown-chevron");
    chevron.innerHTML = '<path d="m6 9 6 6 6-6"></path>';
    trigger.append(triggerText, chevron);

    const menu = document.createElement("div");
    menu.className = "custom-dropdown-menu";
    menu.setAttribute("role", "listbox");
    menu.id = `${trigger.id}-menu`;
    trigger.setAttribute("aria-controls", menu.id);
    menu.hidden = true;

    wrapper.append(trigger, menu);

    const labels = select.labels ? [...select.labels] : [];
    labels.forEach((label) => label.setAttribute("for", trigger.id));

    let activeIndex = 0;
    const options = [...select.options].map((option) => {
      const item = document.createElement("div");
      item.className = "custom-dropdown-option";
      item.setAttribute("role", "option");
      item.dataset.value = option.value;
      item.textContent = option.textContent.replace(/\s+/g, " ").trim();
      menu.appendChild(item);
      return item;
    });

    const sync = (focusOption = false) => {
      const selectedIndex = select.selectedIndex;
      activeIndex = selectedIndex >= 0 ? selectedIndex : 0;
      triggerText.textContent =
        selectedIndex >= 0
          ? select.options[selectedIndex].textContent.replace(/\s+/g, " ").trim()
          : "";
      options.forEach((option, index) => {
        const selected = index === selectedIndex;
        option.classList.toggle("is-selected", selected);
        option.classList.toggle("is-active", focusOption && index === activeIndex);
        option.setAttribute("aria-selected", String(selected));
        option.tabIndex = -1;
      });
      wrapper.classList.toggle("is-invalid", false);
      trigger.removeAttribute("aria-invalid");
    };

    const open = (focusIndex = select.selectedIndex >= 0 ? select.selectedIndex : 0) => {
      menu.hidden = false;
      trigger.setAttribute("aria-expanded", "true");
      activeIndex = Math.max(0, Math.min(focusIndex, options.length - 1));
      options.forEach((option, index) => {
        option.classList.toggle("is-active", index === activeIndex);
      });
      options[activeIndex]?.scrollIntoView({ block: "nearest" });
    };

    const choose = (index) => {
      if (!options[index]) return;
      select.selectedIndex = index;
      select.dispatchEvent(new Event("change", { bubbles: true }));
      sync();
      closeDropdown(wrapper);
      trigger.focus();
    };

    trigger.addEventListener("click", () => {
      if (menu.hidden) open();
      else closeDropdown(wrapper);
    });

    trigger.addEventListener("keydown", (event) => {
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        open(activeIndex + (event.key === "ArrowDown" ? 1 : -1));
        options[activeIndex]?.focus();
        return;
      }
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        open();
      }
      if (event.key === "Escape") closeDropdown(wrapper);
    });

    options.forEach((option, index) => {
      option.tabIndex = -1;
      option.addEventListener("mousedown", (event) => event.preventDefault());
      option.addEventListener("click", () => choose(index));
      option.addEventListener("keydown", (event) => {
        if (event.key === "ArrowDown" || event.key === "ArrowUp") {
          event.preventDefault();
          activeIndex = (activeIndex + (event.key === "ArrowDown" ? 1 : -1) + options.length) % options.length;
          options.forEach((item, itemIndex) => item.classList.toggle("is-active", itemIndex === activeIndex));
          options[activeIndex]?.focus();
        } else if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          choose(activeIndex);
        } else if (event.key === "Escape") {
          event.preventDefault();
          closeDropdown(wrapper);
          trigger.focus();
        }
      });
    });

    select.addEventListener("change", sync);
    sync();
  });

  document.addEventListener("pointerdown", (event) => {
    document.querySelectorAll(".custom-dropdown").forEach((dropdown) => {
      if (!dropdown.contains(event.target)) closeDropdown(dropdown);
    });
  });

  document.querySelectorAll("form").forEach((form) => {
    form.addEventListener("submit", (event) => {
      const invalidSelect = [...form.querySelectorAll("select[data-custom-select][required]")]
        .find((select) => !select.value);
      if (!invalidSelect) return;
      event.preventDefault();
      const wrapper = invalidSelect.closest(".custom-dropdown");
      wrapper?.classList.add("is-invalid");
      const trigger = wrapper?.querySelector(".custom-dropdown-trigger");
      trigger?.setAttribute("aria-invalid", "true");
      trigger?.focus();
      trigger?.click();
    });
  });
}

document.addEventListener("DOMContentLoaded", initializeCustomDropdowns);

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