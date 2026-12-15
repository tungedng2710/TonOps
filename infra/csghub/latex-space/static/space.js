const byId = (id) => document.getElementById(id);
const image = byId("image");
const sample = byId("sample");
const preview = byId("preview");
const status = byId("status");
const results = byId("results");
const submit = byId("submit");
let previewUrl;
function updatePreview() {
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = image.files[0] ? URL.createObjectURL(image.files[0]) : undefined;
  preview.hidden = true;
  byId("placeholder").hidden = false;
  preview.src = previewUrl || `static/samples/${sample.value}.png`;
  results.hidden = true;
  status.textContent = "";
}
preview.addEventListener("load", () => {
  preview.hidden = false;
  byId("placeholder").hidden = true;
});
preview.addEventListener("error", () => { status.textContent = "Could not preview this image."; });
image.addEventListener("change", updatePreview);
sample.addEventListener("change", () => { image.value = ""; updatePreview(); });
updatePreview();

byId("form").addEventListener("submit", async (event) => {
  event.preventDefault();
  results.hidden = true;
  const upload = image.files[0];
  if (upload?.size > 10 * 1024 * 1024) {
    status.textContent = "Choose an image under 10 MB.";
    return;
  }
  submit.disabled = image.disabled = sample.disabled = true;
  status.textContent = "Recognizing formula…";
  try {
    const form = new FormData();
    form.append(upload ? "image" : "sample", upload || sample.value);
    const response = await fetch("recognize", {method: "POST", headers: {"X-Space-Request": "recognize"}, body: form});
    if (response.status === 401 || response.status === 403) throw new Error("Sign in to CSGHub to use this Space.");
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Could not recognize this formula.");
    byId("latex").value = data.latex;
    byId("reference").textContent = data.reference ? `Reference: ${data.reference}` : "";
    byId("reference").hidden = !data.reference;
    results.hidden = false;
    status.textContent = "";
  } catch (error) {
    status.textContent = error instanceof SyntaxError ? "Recognition is temporarily unavailable." : error.message;
  } finally {
    submit.disabled = image.disabled = sample.disabled = false;
  }
});
byId("copy").addEventListener("click", async () => {
  const latex = byId("latex");
  latex.select();
  try {
    if (navigator.clipboard) await navigator.clipboard.writeText(latex.value);
    else if (!document.execCommand("copy")) throw new Error("Copy unavailable");
    status.textContent = "Copied.";
  } catch {
    status.textContent = "LaTeX selected. Press Ctrl+C or Command+C to copy.";
  }
});
