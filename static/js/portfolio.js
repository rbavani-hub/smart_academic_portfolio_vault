// portfolio.js - copy link + certificate category filter (public portfolio page)
document.addEventListener("DOMContentLoaded", () => {
  const copy = document.getElementById("copyLink");
  if (copy) {
    copy.addEventListener("click", async () => {
      try { await navigator.clipboard.writeText(copy.dataset.link); copy.textContent = "Copied!"; }
      catch (e) { window.prompt("Copy this link:", copy.dataset.link); }
      setTimeout(() => (copy.textContent = "Copy link"), 1800);
    });
  }
  const filter = document.getElementById("certFilter");
  if (filter) {
    filter.addEventListener("change", () => {
      document.querySelectorAll(".cert-item").forEach(el =>
        el.classList.toggle("d-none", !!filter.value && el.dataset.category !== filter.value));
    });
  }
});
