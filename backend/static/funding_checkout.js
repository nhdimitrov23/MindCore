const checkoutForm = document.querySelector("[data-funding-checkout]");

if (checkoutForm) {
  const firstName = checkoutForm.querySelector("#demo-card-first");
  const lastName = checkoutForm.querySelector("#demo-card-last");
  const cardNumber = checkoutForm.querySelector("#demo-card-number");
  const expiry = checkoutForm.querySelector("#demo-card-expiry");
  const cvv = checkoutForm.querySelector("#demo-card-cvv");
  const outcome = checkoutForm.elements.namedItem("outcome");
  const error = checkoutForm.querySelector(".form-error");
  const status = checkoutForm.querySelector(".form-status");
  const inputFields = [firstName, lastName, cardNumber, expiry, cvv];
  const demoCards = {
    credited: checkoutForm.dataset.approvedCard,
    declined: checkoutForm.dataset.declinedCard,
  };
  const digitsOnly = (value) => value.replace(/[^0-9]/g, "");
  const demoExpiry = "12/" + String(new Date().getFullYear() + 1).slice(-2);
  const namePattern = /^\p{L}[\p{L}\p{M}]*$/u;
  const numberFields = new Map([
    [cardNumber, { limit: 16, format: (digits) => digits.match(/.{1,4}/g)?.join(" ") ?? "" }],
    [expiry, {
      limit: 4,
      format: (digits) => digits.length > 2 ? digits.slice(0, 2) + "/" + digits.slice(2) : digits,
    }],
    [cvv, { limit: 3, format: (digits) => digits }],
  ]);

  function clearError() {
    for (const field of inputFields) {
      field.removeAttribute("aria-invalid");
    }
    error.hidden = true;
  }

  function rejectPayment(event, message, focusTarget) {
    event.preventDefault();
    outcome.value = "";
    status.textContent = "";
    error.textContent = message;
    error.hidden = false;
    focusTarget.focus();
  }

  document.querySelector("[data-demo-expiry]").textContent = demoExpiry;
  for (const button of document.querySelectorAll("[data-fill-demo-card]")) {
    button.addEventListener("click", () => {
      firstName.value = checkoutForm.dataset.firstName;
      lastName.value = checkoutForm.dataset.lastName;
      cardNumber.value = demoCards[button.dataset.fillDemoCard];
      expiry.value = demoExpiry;
      cvv.value = checkoutForm.dataset.demoCvv;
      clearError();
      status.textContent = checkoutForm.dataset.filledMessage;
    });
    button.disabled = false;
  }

  checkoutForm.addEventListener("input", (event) => {
    const field = event.target;
    const rule = numberFields.get(field);
    if (rule) {
      const digits = digitsOnly(field.value).slice(0, rule.limit);
      const formatted = rule.format(digits);
      if (field.value !== formatted) {
        const digitsBeforeCaret = digitsOnly(field.value.slice(0, field.selectionStart)).length;
        let caret = rule.format(digits.slice(0, digitsBeforeCaret)).length;
        if (event.inputType === "deleteContentForward" && (formatted[caret] === " " || formatted[caret] === "/")) {
          caret += 1;
        }
        field.value = formatted;
        field.setSelectionRange(caret, caret);
      }
    }
    if (!error.hidden) {
      clearError();
    }
  });

  checkoutForm.addEventListener("submit", (event) => {
    const date = /^(0[1-9]|1[0-2])\/([0-9]{2})$/.exec(expiry.value);
    const now = new Date();
    const expiryValid = date && (2000 + Number(date[2])) * 12 + Number(date[1])
      >= now.getFullYear() * 12 + now.getMonth() + 1;
    const checks = [
      [firstName, namePattern.test(firstName.value)],
      [lastName, namePattern.test(lastName.value)],
      [cardNumber, /^[0-9]{4}( [0-9]{4}){3}$/.test(cardNumber.value)],
      [expiry, expiryValid],
      [cvv, /^[0-9]{3}$/.test(cvv.value)],
    ];
    const invalid = checks.find(([, valid]) => !valid);
    clearError();
    if (invalid) {
      const [field] = invalid;
      field.setAttribute("aria-invalid", "true");
      rejectPayment(event, field.dataset.error, field);
      return;
    }

    const matchingCard = Object.keys(demoCards).find((result) => demoCards[result] === cardNumber.value);
    if (!matchingCard
        || firstName.value.toLowerCase() !== checkoutForm.dataset.firstName.toLowerCase()
        || lastName.value.toLowerCase() !== checkoutForm.dataset.lastName.toLowerCase()
        || expiry.value !== demoExpiry
        || cvv.value !== checkoutForm.dataset.demoCvv) {
      rejectPayment(event, checkoutForm.dataset.mismatchError, error);
      return;
    }

    // Only the simulation result and CSRF token are named form controls.
    outcome.value = matchingCard;
  });

  checkoutForm.querySelector("[data-start-demo-payment]").disabled = false;
}
