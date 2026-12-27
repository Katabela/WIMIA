document.addEventListener("DOMContentLoaded", () => {
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const plane = document.querySelector(".plane");
  const story = document.querySelector(".scroll-story");
  const takeoff = document.querySelector("#takeoff");
  const words = document.querySelectorAll(".word");
  if (!plane || !story || !takeoff) return;
  const clamp = n => Math.max(0, Math.min(1, n));
  let pending = false;
  function draw() {
    const progress = clamp(-takeoff.getBoundingClientRect().top / (takeoff.offsetHeight * .72));
    plane.style.transform = `translate(${progress * (window.innerWidth + plane.offsetWidth * .6)}px, ${-progress * 160}px) rotate(-9deg)`;
    const reveal = clamp((-story.getBoundingClientRect().top + window.innerHeight * .16) / Math.max(1, story.offsetHeight - window.innerHeight));
    words.forEach((word, i) => word.classList.toggle("highlighted", i < Math.round(reveal * words.length)));
    pending = false;
  }
  function schedule() { if (!pending) { pending = true; requestAnimationFrame(draw); } }
  window.addEventListener("scroll", schedule, {passive:true});
  window.addEventListener("resize", schedule);
  draw();
});
