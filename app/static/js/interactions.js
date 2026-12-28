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
