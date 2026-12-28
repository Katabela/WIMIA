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

// Session blocks and their nested, time-only coaching activity rows.
document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("[data-schedule-editor]").forEach(editor => {
    const list = editor.querySelector("[data-session-list]");
    const sessionTemplate = editor.querySelector("[data-session-template]");
    const activityTemplate = editor.querySelector("[data-activity-template]");
    if (!list || !sessionTemplate) return;
    let serial = 0;
    const newKey = () => "new-" + Date.now() + "-" + (++serial);
    const sessions = () => Array.from(list.querySelectorAll("[data-session-row]"));
    const activities = session => Array.from(session.querySelectorAll("[data-activity-row]"));
    function sync(session) {
      const start = session.querySelector('[name="event_start_times"]').value;
      const end = session.querySelector('[name="event_end_times"]').value;
      const multi = !!(start && end && start.slice(0,10) !== end.slice(0,10));
      const key = session.querySelector('[name="session_key"]').value;
      activities(session).forEach(row => {
        row.querySelector('[name="activity_session_key"]').value = key;
        const wrapper = row.querySelector("[data-activity-date]");
        const date = row.querySelector('[name="activity_date"]');
        wrapper.hidden = !multi;
        if (multi) {
          date.min = start.slice(0,10);
          date.max = end.slice(0,10);
          if (!date.value) date.value = start.slice(0,10);
        } else {
          date.value = "";
        }
      });
      const count = session.querySelector("[data-activity-count]");
      const n = activities(session).length;
      if (count) count.textContent = n + (n === 1 ? " activity" : " activities");
    }
    function numberSessions() {
      sessions().forEach((session,i)=> {
        session.querySelector("[data-session-number]").textContent = "Session " + (i + 1);
        session.querySelector('[name="schedule_title"]').placeholder = "Session " + (i + 1);
        sync(session);
      });
    }
    function plusMinutes(clock, minutes) {
      const [h,m] = clock.split(":").map(Number);
      const value = (h * 60 + m + minutes) % 1440;
      return String(Math.floor(value / 60)).padStart(2,"0") + ":" + String(value % 60).padStart(2,"0");
    }
    editor.addEventListener("click", event => {
      const button = event.target.closest("button");
      if (!button) return;
      if (button.matches("[data-add-session]")) {
        if (sessions().length >= 200) return;
        const clone = sessionTemplate.content.cloneNode(true);
        const row = clone.querySelector("[data-session-row]");
        row.querySelector('[name="session_key"]').value = newKey();
        list.append(clone);
        numberSessions();
        row.querySelector('[name="event_start_times"]').focus();
      } else if (button.matches("[data-remove-session]")) {
        const session = button.closest("[data-session-row]");
        if (sessions().length <= 1) { window.alert("Keep at least one event session."); return; }
        if (activities(session).length && !window.confirm("Remove this session and all of its detailed activities?")) return;
        session.remove();
        numberSessions();
      } else if (button.matches("[data-add-activity]") && activityTemplate) {
        const session = button.closest("[data-session-row]");
        const target = session.querySelector("[data-activity-list]");
        if (editor.querySelectorAll("[data-activity-row]").length >= 500) return;
        const previous = activities(session).at(-1);
        const clone = activityTemplate.content.cloneNode(true);
        const row = clone.querySelector("[data-activity-row]");
        const start = session.querySelector('[name="event_start_times"]').value;
        const end = session.querySelector('[name="event_end_times"]').value;
        const previousEnd = previous?.querySelector('[name="activity_end"]').value;
        const clock = previousEnd || start.slice(11,16);
        if (clock) {
          row.querySelector('[name="activity_start"]').value = clock;
          let endClock = plusMinutes(clock,30);
          if (start && end && start.slice(0,10) === end.slice(0,10)) {
            if (clock >= end.slice(11,16)) endClock = "";
            else if (endClock < clock || endClock > end.slice(11,16)) endClock = end.slice(11,16);
          }
          row.querySelector('[name="activity_end"]').value = endClock;
        }
        if (previous) row.querySelector('[name="activity_date"]').value = previous.querySelector('[name="activity_date"]').value;
        target.append(clone);
        sync(session);
        row.querySelector('[name="activity_title"]').focus();
      } else if (button.matches("[data-remove-activity]")) {
        const session = button.closest("[data-session-row]");
        button.closest("[data-activity-row]").remove();
        sync(session);
      }
    });
    editor.addEventListener("change", event => {
      if (event.target.matches('[name="event_start_times"],[name="event_end_times"]')) sync(event.target.closest("[data-session-row]"));
    });
    numberSessions();
  });
});
