// dashboard.js - consumes our own Web API (GET /api/score) and animates the progress bar
document.addEventListener("DOMContentLoaded", async () => {
  const bar = document.getElementById("scoreBar");
  const label = document.getElementById("scoreLabel");
  if (!bar) return;
  try {
    const res = await fetch("/api/score", { headers: { Accept: "application/json" } });
    const json = await res.json();
    if (json.success) {
      const score = json.data.score;
      requestAnimationFrame(() => { bar.style.width = score + "%"; });
      bar.setAttribute("aria-valuenow", score);
      bar.textContent = score + "%";
      label.textContent = score + "%";
    }
  } catch (err) {
    bar.style.width = bar.dataset.score + "%"; // fall back to the server-rendered value
  }
});
