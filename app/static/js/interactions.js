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
