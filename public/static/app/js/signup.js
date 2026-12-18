document.addEventListener("DOMContentLoaded", () => {
  const form = document.getElementById("signupForm");
  const passwordInput = document.getElementById("signup-password");
  const passwordError = document.getElementById("signup-password-error");
  if (!form || !passwordInput || !passwordError) {
    return;
  }

  let validationAttempted = false;

  const updatePasswordValidation = () => {
    const password = passwordInput.value;
    const missingRequirements = [];
    if (Array.from(password).length < 8) {
      missingRequirements.push("Use at least 8 characters.");
    }
    if (!/[0-9]|[^\p{L}\p{N}]/u.test(password)) {
      missingRequirements.push("Include at least one number or symbol.");
    }

    if (missingRequirements.length === 0) {
      passwordError.hidden = true;
      passwordError.textContent = "";
      passwordInput.removeAttribute("aria-invalid");
      return true;
    }

    passwordError.textContent = missingRequirements.join(" ");
    passwordError.hidden = false;
    passwordInput.setAttribute("aria-invalid", "true");
    return false;
  };

  passwordInput.addEventListener("input", () => {
    if (validationAttempted) {
      updatePasswordValidation();
    }
  });

  form.addEventListener(
    "invalid",
    (event) => {
      if (event.target === passwordInput) {
        validationAttempted = true;
        event.preventDefault();
        updatePasswordValidation();
      }
    },
    true,
  );

  form.addEventListener("submit", (event) => {
    validationAttempted = true;
    if (!updatePasswordValidation()) {
      event.preventDefault();
    }
  });
});
