// main.js - DOM manipulation shared by every page
document.addEventListener("DOMContentLoaded", () => {

  // 1. Alert auto-dismiss (classList + setTimeout)
  document.querySelectorAll(".alert[data-autodismiss]").forEach(alertBox => {
    setTimeout(() => {
      alertBox.classList.remove("show");
      setTimeout(() => alertBox.remove(), 300);
    }, 7000);
  });

  // 2. Password visibility toggle
  document.querySelectorAll("[data-toggle-password]").forEach(btn => {
    btn.addEventListener("click", () => {
      const input = document.querySelector(btn.dataset.togglePassword);
      const show = input.type === "password";
      input.type = show ? "text" : "password";
      btn.textContent = show ? "Hide" : "Show";
    });
  });

  // 3. Delete / destructive confirmation
  document.querySelectorAll("form[data-confirm]").forEach(form => {
    form.addEventListener("submit", e => {
      if (!window.confirm(form.dataset.confirm)) e.preventDefault();
    });
  });

  // 4. File-name preview
  document.querySelectorAll("input[type=file]").forEach(input => {
    input.addEventListener("change", () => {
      const label = input.parentElement.querySelector(".file-name");
      if (!label) return;
      const f = input.files[0];
      label.textContent = f ? `${f.name} (${(f.size / 1024).toFixed(1)} KB)` : "No file chosen";
      label.classList.toggle("text-danger", !!f && f.size > 5 * 1024 * 1024);
    });
  });

  // 5. Character counter for textareas with maxlength
  document.querySelectorAll("textarea[maxlength]").forEach(area => {
    const counter = document.createElement("div");
    counter.className = "form-text text-end";
    area.insertAdjacentElement("afterend", counter);
    const update = () => { counter.textContent = `${area.value.length} / ${area.maxLength}`; };
    area.addEventListener("input", update);
    update();
  });

  // 6. Quick frontend filter: <input data-live-filter=".selector">
  document.querySelectorAll("[data-live-filter]").forEach(input => {
    input.addEventListener("input", () => {
      const q = input.value.toLowerCase();
      document.querySelectorAll(input.dataset.liveFilter).forEach(el => {
        el.classList.toggle("d-none", !el.textContent.toLowerCase().includes(q));
      });
    });
  });

  // 7. Show / hide sections: <button data-toggle-section="#id">
  document.querySelectorAll("[data-toggle-section]").forEach(btn => {
    btn.addEventListener("click", () => {
      const target = document.querySelector(btn.dataset.toggleSection);
      target.classList.toggle("hidden-section");
      btn.setAttribute("aria-expanded", !target.classList.contains("hidden-section"));
    });
  });

  // 8. QR modal: set image + text when a "QR" button is clicked
  document.querySelectorAll("[data-qr-src]").forEach(btn => {
    btn.addEventListener("click", () => {
      document.getElementById("qrImage").src = btn.dataset.qrSrc;
      document.getElementById("qrCode").textContent = btn.dataset.code;
      const link = document.getElementById("qrLink");
      link.href = btn.dataset.url;
      link.textContent = btn.dataset.url;
    });
  });
});
