document.addEventListener("DOMContentLoaded", () => {
  const input = document.getElementById("category");
  const list = document.getElementById("event-category-list");

  if (!input || !list) return;

  const options = [...list.querySelectorAll('[role="option"]')];
  let activeIndex = -1;

  function setActiveOption(index) {
    activeIndex = index;
    options.forEach((option, optionIndex) => {
      const selected = optionIndex === activeIndex;
      option.setAttribute("aria-selected", String(selected));
      if (selected) {
        input.setAttribute("aria-activedescendant", option.id);
      }
    });

    if (activeIndex < 0) {
      input.removeAttribute("aria-activedescendant");
    }
  }

  function visibleOptions() {
    return options.filter((option) => !option.hidden);
  }

  function closeList() {
    list.hidden = true;
    input.setAttribute("aria-expanded", "false");
    setActiveOption(-1);
  }

  function openList() {
    const visible = visibleOptions();
    if (!visible.length) {
      closeList();
      return;
    }

    list.hidden = false;
    input.setAttribute("aria-expanded", "true");
  }

  function filterOptions() {
    const query = input.value.trim().toLowerCase();
    options.forEach((option) => {
      option.hidden = !option.textContent.toLowerCase().includes(query);
      option.setAttribute("aria-selected", "false");
    });
    setActiveOption(-1);
    openList();
  }

  function selectOption(option) {
    input.value = option.dataset.value;
    closeList();
    input.focus();
  }

  options.forEach((option, index) => {
    option.id = `event-category-option-${index}`;
    option.addEventListener("mousedown", (event) => {
      event.preventDefault();
      selectOption(option);
    });
  });

  input.addEventListener("input", filterOptions);
  input.addEventListener("focus", filterOptions);

  input.addEventListener("keydown", (event) => {
    const visible = visibleOptions();

    if (event.key === "Escape") {
      if (!list.hidden) {
        event.preventDefault();
        closeList();
      }
      return;
    }

    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (list.hidden) {
        openList();
      }

      if (!visible.length) return;
      const direction = event.key === "ArrowDown" ? 1 : -1;
      const currentPosition = visible.indexOf(options[activeIndex]);
      const nextPosition =
        currentPosition < 0
          ? direction === 1
            ? 0
            : visible.length - 1
          : (currentPosition + direction + visible.length) % visible.length;
      setActiveOption(options.indexOf(visible[nextPosition]));
      visible[nextPosition].scrollIntoView({ block: "nearest" });
      return;
    }

    if (event.key === "Enter" && activeIndex >= 0) {
      event.preventDefault();
      selectOption(options[activeIndex]);
    }
  });

  document.addEventListener("mousedown", (event) => {
    if (!event.target.closest("#category-combobox")) {
      closeList();
    }
  });
});
