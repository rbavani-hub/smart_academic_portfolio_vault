// forms.js - dynamic skill tags, modal editing, client-side checks
document.addEventListener("DOMContentLoaded", () => {

  // Dynamic skill tags: type + Enter/comma -> chip; stored in a hidden comma-separated input
  document.querySelectorAll(".tag-input").forEach(box => {
    const hidden = document.querySelector(box.dataset.target);
    const holder = box.querySelector(".tags");
    const input = box.querySelector("input[type=text]");
    let tags = hidden.value ? hidden.value.split(",").map(s => s.trim()).filter(Boolean) : [];

    const render = () => {
      holder.innerHTML = "";
      tags.forEach((tag, i) => {
        const chip = document.createElement("span");
        chip.className = "tag-chip";
        chip.textContent = tag;
        const x = document.createElement("button");
        x.type = "button";
        x.setAttribute("aria-label", "Remove " + tag);
        x.textContent = "\u00d7";
        x.addEventListener("click", () => { tags.splice(i, 1); render(); });
        chip.appendChild(x);
        holder.appendChild(chip);
      });
      hidden.value = tags.join(",");
    };
    const add = () => {
      const v = input.value.replace(",", "").trim();
      if (v && !tags.some(t => t.toLowerCase() === v.toLowerCase())) tags.push(v);
      input.value = "";
      render();
    };
    input.addEventListener("keydown", e => {
      if (e.key === "Enter" || e.key === ",") { e.preventDefault(); add(); }
    });
    input.addEventListener("blur", add);
    render();
  });

  // Edit buttons fill a shared modal form: data-action (URL) + data-values (JSON)
  document.querySelectorAll("[data-edit-modal]").forEach(btn => {
    btn.addEventListener("click", () => {
      const modal = document.querySelector(btn.dataset.editModal);
      const form = modal.querySelector("form");
      const values = JSON.parse(btn.dataset.values);
      form.action = btn.dataset.action;
      modal.querySelector(".modal-title").textContent = btn.dataset.title;
      Object.entries(values).forEach(([name, val]) => {
        const field = form.elements[name];
        if (!field) return;
        if (field.type === "checkbox") field.checked = !!val; else field.value = val;
      });
    });
  });
  document.querySelectorAll("[data-add-modal]").forEach(btn => {
    btn.addEventListener("click", () => {
      const modal = document.querySelector(btn.dataset.addModal);
      const form = modal.querySelector("form");
      form.reset();
      form.action = btn.dataset.action;
      modal.querySelector(".modal-title").textContent = btn.dataset.title;
    });
  });

  // Client-side check: password confirmation
  const confirmForm = document.querySelector("form[data-match-passwords]");
  if (confirmForm) {
    confirmForm.addEventListener("submit", e => {
      const a = confirmForm.elements["password"].value, b = confirmForm.elements["confirm"].value;
      if (a !== b) { e.preventDefault(); alert("Passwords do not match."); }
    });
  }
});
