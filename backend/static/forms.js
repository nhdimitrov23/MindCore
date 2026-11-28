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

document.querySelector("[data-form-error], [data-confirmation]")?.focus();

const volunteerSignup = document.querySelector("#volunteer-signup");
if (volunteerSignup) {
  const form = volunteerSignup.form;
  const volunteerRole = form.querySelector("#role-volunteer");
  const participantRole = form.querySelector("#role-person");
  const ageConfirmation = form.querySelector("#age-confirmed");
  const syncSignupFields = () => {
    volunteerSignup.disabled = !volunteerRole.checked;
    ageConfirmation.disabled = !participantRole.checked;
  };
  form.addEventListener("change", syncSignupFields);
  syncSignupFields();
}

const startDate = document.querySelector("#starts_at");
const endDate = document.querySelector("#ends_at");
if (startDate && endDate) {
  let previousDay = startDate.value.split("T")[0];
  const syncBookingDates = () => {
    const [day, startTime] = startDate.value.split("T");
    endDate.min = startDate.value;
    if (day && day !== previousDay) {
      const endTime = endDate.value.split("T")[1];
      const [hours, minutes] = startTime.split(":").map(Number);
      const ending = Math.min(hours * 60 + minutes + 50, 23 * 60 + 59);
      const defaultEnd = [Math.floor(ending / 60), ending % 60].map(value => String(value).padStart(2, "0")).join(":");
      endDate.value = `${day}T${endTime && endTime > startTime ? endTime : defaultEnd}`;
    }
    previousDay = day;
  };
  startDate.addEventListener("change", syncBookingDates);
  syncBookingDates();
}

const calendarPicker = document.querySelector("[data-calendar-url]");

if (calendarPicker) {
  const panel = calendarPicker.closest(".workspace-panel");
  const filterMonth = panel.querySelector('.appointment-filters input[name="month"]');
  const clearFilters = panel.querySelector("[data-clear-calendar-filters]");
  const announcement = calendarPicker.querySelector("[data-calendar-announcement]");
  const warning = calendarPicker.querySelector("[data-calendar-error]");
  let monthRequest;

  calendarPicker.addEventListener("click", async (event) => {
    const link = event.target.closest("a[data-calendar-step]");
    if (!link || event.defaultPrevented || event.button !== 0
        || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) {
      return;
    }

    event.preventDefault();
    monthRequest?.abort();
    const pending = new AbortController();
    monthRequest = pending;
    const currentMonth = calendarPicker.querySelector("[data-calendar-month]");
    currentMonth.setAttribute("aria-busy", "true");
    warning.hidden = true;

    const destination = new URL(link.href);
    const endpoint = new URL(calendarPicker.dataset.calendarUrl, window.location.href);
    endpoint.search = destination.search;

    try {
      const response = await fetch(endpoint, { signal: pending.signal });
      if (!response.ok) throw new Error("Calendar month could not be loaded.");

      const documentFragment = new DOMParser().parseFromString(await response.text(), "text/html");
      const newMonth = documentFragment.querySelector("[data-calendar-month]");
      if (!newMonth) throw new Error("Calendar month markup is missing.");
      if (pending.signal.aborted) return;

      const restoreFocus = document.activeElement === link;
      currentMonth.replaceWith(newMonth);
      const month = destination.searchParams.get("month");
      filterMonth.value = month;
      if (clearFilters) {
        const clearUrl = new URL(clearFilters.href);
        clearUrl.searchParams.set("month", month);
        clearFilters.href = clearUrl.href;
      }

      destination.hash = window.location.hash;
      history.replaceState(history.state, "", destination);
      const heading = newMonth.querySelector("#calendar-month");
      announcement.textContent = heading.textContent;
      if (restoreFocus) {
        const nextControl = newMonth.querySelector(`a[data-calendar-step="${link.dataset.calendarStep}"]`);
        (nextControl || heading).focus({ preventScroll: true });
      }
    } catch (error) {
      if (!pending.signal.aborted) warning.hidden = false;
    } finally {
      if (monthRequest === pending) {
        currentMonth.removeAttribute("aria-busy");
        monthRequest = null;
      }
    }
  });
}
