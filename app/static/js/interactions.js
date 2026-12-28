// The homepage flight animation and sign lettering use the visitor's scroll position.
document.addEventListener("DOMContentLoaded", () => {
  const plane = document.querySelector(".journal-plane");
  const story = document.querySelector(".journal-story");
  const takeoff = document.querySelector("#takeoff");
  const words = document.querySelectorAll(".journal-sign-heading .word");
  if (!plane || !story || !takeoff || !words.length) return;
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)");
  const clamp = n => Math.max(0, Math.min(1, n));
  let pending = false;
  function draw() {
    if (reduced.matches) {
      plane.style.transform = "";
      words.forEach(word => word.classList.add("highlighted"));
      pending = false;
      return;
    }
    const progress = clamp(-takeoff.getBoundingClientRect().top / (takeoff.offsetHeight * .82));
    const width = window.innerWidth;
    plane.style.transform = `translate(${progress * width * (width < 761 ? .63 : .79)}px, ${-progress * 160}px) rotate(${10 - progress * 13}deg)`;
    const reveal = clamp((-story.getBoundingClientRect().top + window.innerHeight * .17) / Math.max(1, story.offsetHeight - window.innerHeight));
    words.forEach((word, i) => word.classList.toggle("highlighted", i < Math.round(reveal * words.length)));
    pending = false;
  }
  function schedule() {
    if (!pending) { pending = true; requestAnimationFrame(draw); }
  }
  window.addEventListener("scroll", schedule, { passive: true });
  window.addEventListener("resize", schedule);
  if (reduced.addEventListener) reduced.addEventListener("change", schedule);
  draw();
});

// The public example is a self-contained interactive demo; it never writes itinerary data.
document.addEventListener("DOMContentLoaded", () => {
  const demo = document.querySelector(".journal-demo");
  if (!demo) return;
  const tabs = Array.from(demo.querySelectorAll('[role="tab"]'));
  function activate(tab, focus = false) {
    tabs.forEach(button => {
      const selected = button === tab;
      button.setAttribute("aria-selected", String(selected));
      button.tabIndex = selected ? 0 : -1;
      const panel = document.getElementById(button.getAttribute("aria-controls"));
      if (panel) panel.hidden = !selected;
    });
    if (focus) tab.focus();
  }
  tabs.forEach((tab, i) => {
    tab.addEventListener("click", () => activate(tab));
    tab.addEventListener("keydown", event => {
      let next;
      if (event.key === "ArrowRight") next = (i + 1) % tabs.length;
      else if (event.key === "ArrowLeft") next = (i - 1 + tabs.length) % tabs.length;
      else if (event.key === "Home") next = 0;
      else if (event.key === "End") next = tabs.length - 1;
      else return;
      event.preventDefault();
      activate(tabs[next], true);
    });
  });
  const checks = Array.from(demo.querySelectorAll('.packing-row input[type="checkbox"]'));
  const meter = demo.querySelector("#demo-meter");
  const count = demo.querySelector("#demo-packing-count");
  function updatePacking() {
    const packed = checks.filter(check => check.checked).length;
    if (meter && checks.length) meter.style.width = (packed / checks.length * 100) + "%";
    if (count) count.textContent = packed + " of " + checks.length + " packed";
  }
  checks.forEach(check => check.addEventListener("change", updatePacking));
  updatePacking();
});

// Personal packing: update progress immediately, then persist changes in order.
// The ordinary POST form remains available without JavaScript or if saving fails.
document.addEventListener("DOMContentLoaded", () => {
  const form = document.querySelector("[data-packing-form]");
  if (!form || !window.fetch || !window.FormData) return;
  const section = form.closest("#packing");
  const checks = Array.from(form.querySelectorAll('input[name="items"]'));
  const progress = section.querySelector(".packing-progress");
  const count = section.querySelector("[data-packing-count]");
  const percent = section.querySelector("[data-packing-percent]");
  const feedback = section.querySelector("[data-packing-status]");
  const saveButton = section.querySelector("[data-packing-save]");
  if (!checks.length || !progress || !count || !percent || !feedback || !saveButton) return;
  let revision = 0, savedRevision = 0, saving = false;
  function renderProgress() {
    const completed = checks.filter(check => check.checked).length;
    progress.value = completed;
    const label = completed + " of " + checks.length + " complete";
    progress.textContent = label;
    count.textContent = label;
    percent.textContent = Math.round(completed / checks.length * 100) + "%";
  }
  function show(message, failed = false) {
    feedback.hidden = false;
    feedback.textContent = message;
    feedback.classList.toggle("is-error", failed);
    saveButton.hidden = !failed;
  }
  async function persist() {
    if (saving || savedRevision === revision) return;
    saving = true;
    show("Saving checklist…");
    try {
      // Queue a second request if another box changes while a save is in flight.
      while (savedRevision !== revision) {
        const current = revision;
        const response = await fetch(form.action, {
          method: "POST", body: new FormData(form),
          credentials: "same-origin", redirect: "error", headers: {Accept: "application/json"}
        });
        if (!response.ok) throw new Error("Unable to save checklist");
        const result = await response.json();
        if (!result.saved || result.total !== checks.length) throw new Error("Checklist changed");
        savedRevision = current;
      }
      show("Checklist saved.");
    } catch (error) {
      show("Changes not saved. Try again, or reload if the itinerary has changed.", true);
    } finally {
      saving = false;
    }
  }
  checks.forEach(check => check.addEventListener("change", () => {
    revision += 1;
    renderProgress();
    persist();
  }));
  form.addEventListener("submit", event => {
    event.preventDefault();
    persist();
  });
  renderProgress();
  show("Changes save automatically.");
});
