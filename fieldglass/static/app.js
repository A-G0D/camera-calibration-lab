"use strict";
const $ = (s) => document.querySelector(s);
const all = (s) => [...document.querySelectorAll(s)];
const paths = {
  book: "M12 6Q7 3 2 5V19Q7 17 12 20Q17 17 22 19V5Q17 3 12 6V20",
  time: "M3 11A9 9 0 1 1 5 18M3 5V11H9M12 7V12L16 14",
  plus: "M12 4V20M4 12H20",
  bookmark: "M6 3H18V21L12 17L6 21Z",
  download: "M12 3V15M7 10L12 15L17 10M4 16V21H20V16",
  expand: "M9 4H4V9M15 4H20V9M4 15V20H9M20 15V20H15",
  left: "M15 5L8 12L15 19",
  right: "M9 5L16 12L9 19",
  info: "M22 12A10 10 0 1 1 2 12A10 10 0 1 1 22 12M12 11V16M12 7.5V7.6",
  arrow: "M4 12H20M14 6L20 12L14 18",
  close: "M5 5L19 19M19 5L5 19",
  print: "M6 8V3H18V8M6 17H3V8H21V17H18M6 13H18V21H6ZM17 10.5H18",
};
function icon(name) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg"),
    path = document.createElementNS(ns, "path");
  const attrs = {
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    "stroke-width": "1.85",
    "stroke-linejoin": "round",
    "stroke-linecap": "round",
    "aria-hidden": "true",
  };
  for (const [k, v] of Object.entries(attrs)) svg.setAttribute(k, v);
  path.setAttribute("d", paths[name]);
  svg.append(path);
  return svg;
}
function el(tag, text, cls) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}
function control(label, action, symbol) {
  const node = el("button");
  node.setAttribute("aria-label", label);
  node.title = label;
  node.onclick = action;
  if (symbol) node.append(icon(symbol));
  return node;
}
all("[data-icon]").forEach((i) => i.replaceWith(icon(i.dataset.icon)));
all("dialog").forEach((d) => d.prepend(control("Close", () => d.close(), "close")));
all("dialog>button:first-child").forEach((b) => (b.className = "close"));
all("[data-open]").forEach(
  (b) =>
    (b.onclick = () => {
      if (b.dataset.open === "history") showHistory();
      if (b.dataset.open === "create") $(".error").hidden = true;
      $("#" + b.dataset.open).showModal();
    }),
);
function active(selector, button) {
  all(selector).forEach((b) => b.setAttribute("aria-pressed", b === button));
}
all("[data-source]").forEach(
  (b) =>
    (b.onclick = () => {
      active("[data-source]", b);
      all("form").forEach((f) => (f.hidden = f.id !== b.dataset.source));
      $(".error").hidden = true;
    }),
);
let report,
  frames,
  index = 0,
  mode = "corners",
  running = false;
const pad = (n) => String(n).padStart(2, "0");
const px = (x) => x.toFixed(3);
const uri = (s) => "data:image/jpeg;base64," + s;
const label = (r) => (r.source === "synthetic" ? "Synthetic camera" : "Board photos");
const message = (selector, text) => {
  const node = $(selector);
  node.hidden = !text;
  node.textContent = text;
};
async function run(endpoint, body) {
  if (running) return;
  running = true;
  $("#create").close();
  $("#result").hidden = true;
  $("#busy").hidden = false;
  $("#progress").textContent = body
    ? "Detecting corners and fitting your camera…"
    : "Calibrating the synthetic camera…";
  message("#failure", "");
  try {
    const resp = await fetch("/api/" + endpoint, {
      method: "POST",
      headers: { "X-Fieldglass": "1" },
      body,
    });
    const data = await resp.json();
    if (!resp.ok) throw Error(data.error || "Calibration failed.");
    report = data.report;
    frames = data.frames;
    $("#result").hidden = false;
    render();
    $("#upload").reset();
  } catch (e) {
    $("#result").hidden = !report;
    const text =
      e.message +
      (report ? " The previous result is still shown." : " Try New calibration to run again.");
    message("#failure", text);
    if (body) {
      message(".error", text);
      $("#create").showModal();
    }
  } finally {
    running = false;
    $("#busy").hidden = true;
  }
}
$("#demo").onsubmit = (e) => {
  e.preventDefault();
  run("demo?seed=" + Number(e.target.elements.seed.value));
};
$("#upload").onsubmit = (e) => {
  e.preventDefault();
  const files = [...e.target.elements.images.files];
  if (files.length < 9 || files.length > 24) return message(".error", "Choose 9 to 24 photos.");
  if (files.reduce((n, f) => n + f.size, 0) > 64 * 1024 ** 2)
    return message(".error", "Choose a set under 64 MiB.");
  run("fit", new FormData(e.target));
};
const terms = ["fₓ", "fᵧ", "cₓ", "cᵧ", "k₁", "k₂", "p₁", "p₂"];
const values = ({ K, D }) => [K[0][0], K[1][1], K[0][2], K[1][2], ...D.slice(0, 4)];
function render() {
  const r = report,
    views = r.views,
    n = views.length,
    held = views.filter((v) => v.split === "held").length;
  $("#title").textContent = label(r);
  $("#status").textContent = "Calibrated";
  const meta = [
    n + " views",
    r.image_size.join(" × ") + " px",
    r.inner_corners.join(" × ") + " corners",
    r.square_mm + " mm squares",
  ];
  $("#meta").replaceChildren(...meta.map((t) => el("span", t)));
  $("#save span").textContent = "Save run";
  $("#save").disabled = false;
  const warnings = r.skipped.map((s) => "View " + s.id + " skipped · " + s.reason);
  if (r.held_mean > 1 || r.fit_rms > 1)
    warnings.push("High error. Review the largest residuals before using this model.");
  message("#warnings", warnings.join("  /  "));
  $("#count").textContent = n;
  $("#rms").textContent = px(r.fit_rms);
  $("#mean").textContent = px(r.held_mean);
  $("#sd").textContent = px(r.held_sd);
  $("#fitLegend").textContent = "Fit (" + (n - held) + ")";
  $("#heldLegend").textContent = "Held out (" + held + ")";
  const max = Math.ceil(Math.max(...views.map((v) => v.rms)) * 10) / 10 || 0.1;
  $("#axis").replaceChildren(...[max, max / 2, 0].map((v) => el("span", v.toFixed(2))));
  $("#bars").replaceChildren();
  $("#film").replaceChildren();
  views.forEach((v, i) => {
    const title =
      "View " +
      pad(v.id) +
      " · " +
      (v.split === "fit" ? "Fit" : "Held out") +
      " · " +
      px(v.rms) +
      " px";
    const bar = control(title, () => select(i)),
      thumb = control(title, () => select(i));
    bar.className = thumb.className = v.split;
    bar.style.setProperty("--value", (v.rms / max) * 100 + "%");
    const img = el("img");
    img.alt = "";
    img.src = uri(frames[i].raw);
    thumb.append(img, el("b", pad(v.id)));
    $("#bars").append(bar);
    $("#film").append(thumb);
  });
  $("#verify").hidden = !r.truth;
  if (r.truth)
    $("#truthNote").textContent =
      "Seed " + r.seed + " · Known values were withheld from the solver.";
  ["#intrinsics", "#distortion", "tbody"].forEach((id) => $(id).replaceChildren());
  values(r).forEach((v, i) => {
    const cell = el("div"),
      digits = i < 4 ? 2 : 5;
    cell.append(el("span", terms[i]), v.toFixed(digits));
    $(i < 4 ? "#intrinsics" : "#distortion").append(cell);
    if (r.truth) {
      const known = values(r.truth)[i],
        tr = el("tr");
      tr.append(
        el("td", terms[i]),
        ...[known, v, v - known].map((x) => el("td", x.toFixed(digits))),
      );
      $("tbody").append(tr);
    }
  });
  mode = "corners";
  active("[data-mode]", $('[data-mode="corners"]'));
  select(0);
}
function select(i) {
  index = (i + frames.length) % frames.length;
  const frame = frames[index],
    v = report.views[index];
  $("#number").textContent = "View " + pad(v.id);
  $("#split").className = v.split;
  $("#split").textContent = v.split === "fit" ? "Fit" : "Held out";
  $("#viewError").textContent = px(v.rms) + " px RMS";
  $("#raw").src = uri(frame.raw);
  $("#fixed").src = uri(frame.corrected);
  const thumb = $("#film").children[index];
  active("#film button", thumb);
  active("#bars button", $("#bars").children[index]);
  const x = thumb.offsetLeft - $("#film").offsetLeft - $("#film").scrollLeft;
  if (x < 0 || x + thumb.offsetWidth > $("#film").clientWidth)
    $("#film").scrollLeft += x + thumb.offsetWidth / 2 - $("#film").clientWidth / 2;
  draw();
}
function draw() {
  if (!report) return;
  const stage = $(".stage"),
    frame = $("#frame"),
    canvas = $("#overlay");
  const [w, h] = report.image_size,
    scale = Math.min(stage.clientWidth / w, stage.clientHeight / h);
  if (!scale) return;
  frame.style.width = w * scale + "px";
  frame.style.height = h * scale + "px";
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.round(frame.clientWidth * dpr);
  canvas.height = Math.round(frame.clientHeight * dpr);
  const c = canvas.getContext("2d");
  c.scale(dpr, dpr);
  const { points, residuals } = frames[index];
  $("#fixed").hidden = $("#comparison").hidden = mode !== "compare";
  $("#annotation").textContent = {
    corners: points.length + " corners",
    raw: "Original",
    residual: "Vectors ×100",
    compare: "Same K",
  }[mode];
  if (mode === "compare" || mode === "raw") return;
  const xy = ([x, y]) => [(x + 0.5) * scale, (y + 0.5) * scale];
  const line = (a, b, color, width) => {
    c.beginPath();
    c.moveTo(...a);
    c.lineTo(...b);
    c.strokeStyle = color;
    c.lineWidth = width;
    c.stroke();
  };
  const dot = (point, color, radius) => {
    c.beginPath();
    c.arc(...point, radius, 0, Math.PI * 2);
    c.fillStyle = color;
    c.fill();
    c.lineWidth = 1.1;
    c.strokeStyle = "#102622";
    c.stroke();
  };
  if (mode === "corners") {
    const cols = report.inner_corners[0];
    points.forEach((p, i) => {
      if (i % cols) line(xy(points[i - 1]), xy(p), "#04bf91b0", 1.25);
      if (i >= cols) line(xy(points[i - cols]), xy(p), "#04bf91b0", 1.25);
    });
    points.forEach((p) =>
      dot(xy(p), "#44ffbf", Math.max(2.3, Math.min(4, frame.clientWidth / 190))),
    );
  } else {
    points.forEach(([x, y], i) => {
      const [dx, dy] = residuals[i],
        a = xy([x - dx, y - dy]),
        b = xy([x + 99 * dx, y + 99 * dy]);
      line(a, b, "#532c17", 4);
      line(a, b, "#ffb25c", 2);
      dot(a, "white", 2.5);
      dot(b, "#ff923c", 2);
    });
  }
}
all("[data-mode]").forEach(
  (b) =>
    (b.onclick = () => {
      active("[data-mode]", b);
      mode = b.dataset.mode;
      draw();
    }),
);
const slider = $("#comparison input");
slider.oninput = () => {
  $("#fixed").style.clipPath = "inset(0 0 0 " + slider.value + "%)";
  $("#divider").style.left = slider.value + "%";
};
slider.oninput();
new ResizeObserver(draw).observe($(".stage"));
$("#prev").onclick = () => select(index - 1);
$("#next").onclick = () => select(index + 1);
document.addEventListener("keydown", (e) => {
  if (!report || running || $("dialog[open]") || e.target.matches("input")) return;
  if (e.key === "ArrowRight") select(index + 1);
  if (e.key === "ArrowLeft") select(index - 1);
});
$("#expand").hidden = !document.fullscreenEnabled;
$("#expand").onclick = () =>
  document.fullscreenElement ? document.exitFullscreen() : $("#viewer").requestFullscreen();
document.onfullscreenchange = () => {
  const label = document.fullscreenElement ? "Exit fullscreen" : "Expand viewer";
  $("#expand").title = label;
  $("#expand").setAttribute("aria-label", label);
};
function download(r) {
  const blob = new Blob([JSON.stringify(r, null, 2) + "\n"], { type: "application/json" });
  const a = el("a");
  a.href = URL.createObjectURL(blob);
  a.download =
    "fieldglass-" +
    (r.truth ? "seed-" + r.seed : "camera") +
    "-" +
    r.image_size.join("x") +
    ".json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 30000);
}
$("#export").onclick = () => download(report);
const key = "fieldglass.v1";
function saved() {
  return JSON.parse(localStorage.getItem(key) || "[]");
}
$("#save").onclick = () => {
  try {
    const records = saved();
    if (records.length >= 10) {
      showHistory("Remove a report to make space.");
      $("#history").showModal();
      return;
    }
    records.unshift({ when: new Date().toISOString(), report });
    localStorage.setItem(key, JSON.stringify(records));
    $("#save span").textContent = "Saved";
    $("#save").disabled = true;
  } catch {
    message("#failure", "Browser storage unavailable. Export JSON to keep a copy.");
  }
};
function showHistory(note) {
  const list = $("#records");
  list.replaceChildren();
  if (note) list.append(el("p", note));
  try {
    const entries = saved();
    if (!entries.length) list.append(el("p", "No saved reports yet."));
    entries.forEach(({ when, report: r }) => {
      const row = el("div", undefined, "record");
      const name = el("div", label(r) + (r.truth ? " · " + r.seed : ""), "spacer");
      name.append(
        el("small", new Date(when).toLocaleString()),
        el("small", r.views.length + " views · " + px(r.fit_rms) + " px RMS"),
      );
      const remove = control(
        "Remove saved run",
        () => {
          if (!confirm("Remove this report from this browser?")) return;
          try {
            localStorage.setItem(key, JSON.stringify(saved().filter((e) => e.when !== when)));
            $("#save span").textContent = "Save run";
            $("#save").disabled = false;
            showHistory();
          } catch {
            showHistory("Could not remove report.");
          }
        },
        "close",
      );
      row.append(
        name,
        control("Download report", () => download(r), "download"),
        remove,
      );
      list.append(row);
    });
  } catch {
    list.append(el("p", "Browser storage unavailable."));
  }
}
run("demo?seed=42");
