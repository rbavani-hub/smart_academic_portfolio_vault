// builder.js - live PDF preview: serialises the (unsaved) form into the preview URL
document.addEventListener("DOMContentLoaded", () => {
  const form = document.getElementById("builderForm");
  const frame = document.getElementById("pdfPreview");
  if (!form || !frame) return;
  let timer;
  const refresh = () => {
    const params = new URLSearchParams();
    new FormData(form).forEach((v, k) => { if (k !== "csrf_token") params.append(k, v); });
    params.set("preview", "1");
    params.set("inline", "1");
    frame.src = frame.dataset.base + "?" + params.toString() + "&t=" + Date.now();
  };
  form.addEventListener("change", () => { clearTimeout(timer); timer = setTimeout(refresh, 400); });
  document.getElementById("refreshPreview").addEventListener("click", refresh);
  refresh();
});
