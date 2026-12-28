document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("[data-add]").forEach(button => {
    button.addEventListener("click", () => {
      const kind = button.dataset.add;
      const template = document.getElementById(kind + "-template");
      const container = document.getElementById(kind === "day" ? "event-days-container" : "flight-info-container");
      if (template && container) {
        container.append(template.content.cloneNode(true));
        container.lastElementChild.querySelector("input")?.focus();
      }
    });
  });
  document.addEventListener("click", event => {
    if (event.target.matches(".remove-day")) {
      if (document.querySelectorAll("#event-days-container .day-entry").length > 1) event.target.closest(".day-entry").remove();
      else window.alert("Keep at least one schedule activity.");
    }
    if (event.target.matches(".remove-flight-entry")) event.target.closest(".flight-entry").remove();
  });
  document.querySelectorAll("form[data-confirm]").forEach(form => form.addEventListener("submit", event => {
    if (!window.confirm(form.dataset.confirm)) event.preventDefault();
  }));
  document.querySelector("[data-print-schedule]")?.addEventListener("click", () => window.print());
  const status = document.getElementById("status");
  if (status) {
    const formatRequired = () => {
      for (const name of ["coach_name", "coach_email"]) {
        const field = document.querySelector(`[name="${name}"]`);
        if (field) field.required = status.value === "published";
      }
    };
    status.addEventListener("change", formatRequired);
    formatRequired();
  }
  document.querySelector("[data-open-contact]")?.addEventListener("click", () => {
    const details = document.getElementById("contact-options");
    if (details) details.open = true;
  });
  const search = document.getElementById("event-search");
  search?.addEventListener("input", () => {
    const cards = [...document.querySelectorAll("[data-search]")];
    const query = search.value.trim().toLowerCase();
    let visible = 0;
    cards.forEach(card => { card.hidden = !card.dataset.search.includes(query); if (!card.hidden) visible++; });
    document.getElementById("no-matches").hidden = visible > 0 || !query;
  });
});
