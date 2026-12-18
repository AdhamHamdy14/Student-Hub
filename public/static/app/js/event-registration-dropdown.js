document.addEventListener("DOMContentLoaded", () => {
  const hiddenInput = document.getElementById("registration_status");
  const trigger = document.getElementById("registration_status_trigger");
  const list = document.getElementById("registration-status-list");

  if (!hiddenInput || !trigger || !list) return;

  const options = [...list.querySelectorAll('[role="option"]')];
  let activeIndex = -1;

  function setActiveOption(index) {
    activeIndex = index;
    options.forEach((option, optionIndex) => {
      const selected = optionIndex === activeIndex;
      option.setAttribute("aria-selected", String(selected));
      if (selected) {
        trigger.setAttribute("aria-activedescendant", option.id);
      }
    });

    if (activeIndex < 0) {
      trigger.removeAttribute("aria-activedescendant");
    }
  }

  function closeList() {
    list.hidden = true;
    trigger.setAttribute("aria-expanded", "false");
    setActiveOption(-1);
  }

  function openList() {
    list.hidden = false;
    trigger.setAttribute("aria-expanded", "true");
  }

  function selectOption(option) {
    hiddenInput.value = option.dataset.value;
    trigger.textContent = option.textContent;
    closeList();
    trigger.focus();
  }

  options.forEach((option, index) => {
    option.id = `registration-status-option-${index}`;
    option.addEventListener("mousedown", (event) => {
      event.preventDefault();
      selectOption(option);
    });
  });

  trigger.addEventListener("click", () => {
    if (list.hidden) {
      openList();
    } else {
      closeList();
    }
  });

  trigger.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      if (!list.hidden) {
        event.preventDefault();
        closeList();
      }
      return;
    }

    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (list.hidden) openList();
      const direction = event.key === "ArrowDown" ? 1 : -1;
      const currentPosition = options.indexOf(options[activeIndex]);
      const nextPosition =
        currentPosition < 0
          ? direction === 1
            ? 0
            : options.length - 1
          : (currentPosition + direction + options.length) % options.length;
      setActiveOption(nextPosition);
      options[nextPosition].scrollIntoView({ block: "nearest" });
      return;
    }

    if (event.key === "Enter") {
      event.preventDefault();
      if (list.hidden) {
        openList();
      } else if (activeIndex >= 0) {
        selectOption(options[activeIndex]);
      }
      return;
    }

    if (event.key === " " && activeIndex >= 0) {
      event.preventDefault();
      selectOption(options[activeIndex]);
    } else if (event.key === " ") {
      event.preventDefault();
      if (list.hidden) openList();
    }
  });

  document.addEventListener("mousedown", (event) => {
    if (!event.target.closest("#registration-status-combobox")) {
      closeList();
    }
  });
});
