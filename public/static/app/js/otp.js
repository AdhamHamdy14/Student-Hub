document.addEventListener("DOMContentLoaded", () => {
  const form = document.getElementById("otpForm");
  const boxes = Array.from(form?.querySelectorAll(".otp input") || []);
  if (!form || boxes.length === 0) {
    return;
  }

  const errorMessage = document.getElementById("otpValidationError");
  const verifyButton = form.querySelector(".btn-primary[type='submit']");
  const resendButton = document.getElementById("resend-btn");

  const clearValidationError = () => {
    if (errorMessage) {
      errorMessage.hidden = true;
    }
    boxes.forEach((box) => box.removeAttribute("aria-invalid"));
  };

  const showValidationError = () => {
    if (errorMessage) {
      errorMessage.hidden = false;
    }
    const firstInvalidBox = boxes.find((box) => !box.value || !box.validity.valid);
    if (firstInvalidBox) {
      firstInvalidBox.setAttribute("aria-invalid", "true");
      firstInvalidBox.focus();
    }
  };

  const distributeDigits = (digits, startIndex) => {
    const availableBoxes = boxes.length - startIndex;
    const code = digits.replace(/\D/g, "").slice(0, availableBoxes);
    boxes.slice(startIndex).forEach((box, offset) => {
      box.value = code[offset] || "";
    });
    clearValidationError();

    if (boxes.every((box) => box.value)) {
      verifyButton?.focus();
    } else if (code.length > 0) {
      boxes[startIndex + code.length - 1].focus();
    }
  };

  boxes.forEach((box, index) => {
    box.addEventListener("input", () => {
      const digits = box.value.replace(/\D/g, "");
      if (digits.length > 1) {
        distributeDigits(digits, index);
        return;
      }

      box.value = digits;
      clearValidationError();
      if (box.value && boxes[index + 1]) {
        boxes[index + 1].focus();
      }
    });

    box.addEventListener("keydown", (event) => {
      if (event.key === "Enter") {
        event.preventDefault();
        if (verifyButton) {
          form.requestSubmit(verifyButton);
        }
      } else if (
        event.key === "Backspace" &&
        !box.value &&
        boxes[index - 1]
      ) {
        boxes[index - 1].focus();
      }
    });

    box.addEventListener("paste", (event) => {
      event.preventDefault();
      const pastedText = event.clipboardData?.getData("text") || "";
      const digits = pastedText.replace(/\D/g, "");
      if (digits) {
        distributeDigits(digits, index);
      }
    });
  });

  form.addEventListener(
    "invalid",
    (event) => {
      if (boxes.includes(event.target)) {
        event.preventDefault();
        showValidationError();
      }
    },
    true,
  );

  form.addEventListener("submit", (event) => {
    if (event.submitter === resendButton) {
      return;
    }

    const code = boxes
      .map((box) => box.value.replace(/\D/g, ""))
      .join("")
      .slice(0, boxes.length);
    boxes.forEach((box, index) => {
      box.value = code[index] || "";
    });

    if (code.length !== boxes.length) {
      event.preventDefault();
      showValidationError();
      return;
    }

    clearValidationError();
  });
});
