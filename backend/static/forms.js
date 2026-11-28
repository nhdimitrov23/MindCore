const forms = document.querySelectorAll("form[data-pending-message]");

for (const form of forms) {
  form.addEventListener("submit", (event) => {
    if (event.defaultPrevented) return;
    if (form.dataset.submitting === "true") {
      event.preventDefault();
      return;
    }
    form.dataset.submitting = "true";
    form.querySelector(".form-status").textContent = form.dataset.pendingMessage;
    if (event.submitter) {
      event.submitter.setAttribute("aria-disabled", "true");
    }
  });
}

window.addEventListener("pageshow", () => {
  for (const form of forms) {
    if (form.dataset.submitting === "true") {
      delete form.dataset.submitting;
      form.querySelector(".form-status").textContent = "";
      form.querySelector('[aria-disabled="true"]')?.removeAttribute("aria-disabled");
    }
  }
});

document.querySelector("[data-confirmation]")?.focus();
