const byId = (id) => document.getElementById(id);
const input = byId("image");
const slider = byId("confidence");
const button = byId("detect");
const sampleButton = byId("sample");
const canvas = byId("canvas");
const context = canvas.getContext("2d");
const colors = ["#68e8ae", "#ffd479", "#84d5ff", "#ffaccc"];
let selection;
let preview;

function draw(detections = [], width = preview.naturalWidth, height = preview.naturalHeight) {
  const scale = Math.min(1, 1600 / Math.max(width, height));
  canvas.width = Math.max(1, Math.round(width * scale));
  canvas.height = Math.max(1, Math.round(height * scale));
  context.drawImage(preview, 0, 0, canvas.width, canvas.height);
  const fontSize = Math.max(12, canvas.width / 55);
  context.font = `600 ${fontSize}px system-ui`;
  context.lineWidth = Math.max(2, fontSize / 7);
  detections.forEach(({label, confidence, bbox_xyxy}, index) => {
    const [left, top, right, bottom] = bbox_xyxy.map((value) => value * scale);
    context.strokeStyle = context.fillStyle = colors[index % colors.length];
    context.strokeRect(left, top, right - left, bottom - top);
    const text = `${label} ${Math.round(confidence * 100)}%`;
    const textY = Math.max(0, top - fontSize * 1.4);
    context.fillRect(left, textY, context.measureText(text).width + 10, fontSize * 1.4);
    context.fillStyle = "#132c2e";
    context.fillText(text, left + 5, textY + fontSize);
  });
}

function showResult(data) {
  draw(data.detections, data.width, data.height);
  const list = byId("detections");
  list.replaceChildren();
  for (const item of data.detections) {
    const row = document.createElement("li");
    const label = document.createElement("span");
    const confidence = document.createElement("span");
    label.textContent = item.label;
    confidence.textContent = `${Math.round(item.confidence * 100)}%`;
    row.append(label, confidence);
    list.append(row);
  }
  const count = data.detections.length;
  byId("results").hidden = !count;
  byId("status").textContent = count ? `Found ${count} ${count === 1 ? "object" : "objects"}.` : "No objects met this confidence threshold.";
}

async function choose(file) {
  selection = undefined;
  preview = undefined;
  canvas.hidden = true;
  byId("placeholder").hidden = false;
  byId("results").hidden = true;
  button.disabled = input.disabled = sampleButton.disabled = true;
  const url = file ? URL.createObjectURL(file) : "static/bus.jpg";
  try {
    if (file?.size > 10 * 1024 * 1024) throw new Error("Choose an image under 10 MB.");
    preview = new Image();
    preview.src = url;
    await preview.decode();
    selection = file || "bus";
    draw();
    canvas.hidden = false;
    byId("placeholder").hidden = true;
    byId("status").textContent = "";
  } catch (error) {
    byId("status").textContent = file?.size > 10 * 1024 * 1024 ? error.message : "Could not open this image.";
  } finally {
    if (file) URL.revokeObjectURL(url);
    input.disabled = sampleButton.disabled = false;
    button.disabled = !selection;
  }
}

slider.addEventListener("input", () => { byId("value").textContent = `${slider.value}%`; });
input.addEventListener("change", () => { if (input.files.length) choose(input.files[0]); });
sampleButton.addEventListener("click", () => { input.value = ""; choose(); });
byId("form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!selection) return;
  button.disabled = input.disabled = sampleButton.disabled = slider.disabled = true;
  byId("status").textContent = "Detecting objects…";
  byId("results").hidden = true;
  draw();
  try {
    const form = new FormData();
    form.append("confidence", Number(slider.value) / 100);
    form.append(typeof selection === "string" ? "sample" : "image", selection);
    const response = await fetch("detect", {method: "POST", headers: {"X-Space-Request": "detect"}, body: form});
    if (response.status === 401 || response.status === 403) throw new Error("Sign in to CSGHub to continue.");
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Object detection failed.");
    showResult(data);
  } catch (error) {
    byId("status").textContent = error instanceof SyntaxError ? "Object detection is temporarily unavailable." : error.message;
  } finally {
    button.disabled = input.disabled = sampleButton.disabled = slider.disabled = false;
  }
});
