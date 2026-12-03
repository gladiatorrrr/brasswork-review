// Small helpers for the review app. This script never inserts data as HTML.

// Remember the staff member's name in this browser, so they don't retype it.
const nameInput = document.getElementById("staff_name");
if (nameInput) {
  if (!nameInput.value) nameInput.value = localStorage.getItem("brasswork_staff_name") || "";
  nameInput.addEventListener("change", () => localStorage.setItem("brasswork_staff_name", nameInput.value.trim()));
}

// When "Decline" is picked, mark the reason as required. The server checks this too.
const form = document.querySelector(".decision-form");
if (form) {
  const reason = form.querySelector("textarea[name=reason]");
  const hint = document.getElementById("reason-hint");
  const update = () => {
    const choice = form.querySelector("input[name=decision]:checked");
    const declining = choice && choice.value === "decline";
    reason.required = declining;
    hint.textContent = declining ? "(required to decline)" : "(required to decline, optional otherwise)";
    hint.classList.toggle("reason-required", declining);
  };
  form.querySelectorAll("input[name=decision]").forEach((radio) => radio.addEventListener("change", update));
  update();
}
