/* ScriptReel frontend — vanilla JS, no build step */
"use strict";

const $ = (id) => document.getElementById(id);

const form = $("generate-form");
const scriptEl = $("script");
const generateBtn = $("generate-btn");

const STAGE_ORDER = ["planning", "images", "narration", "rendering_clips", "assembling"];

// ---------- bootstrap ----------

async function loadOptions() {
  const res = await fetch("/api/options");
  const opts = await res.json();

  if (!opts.ffmpeg_ok) $("ffmpeg-warning").classList.remove("hidden");
  if (!opts.image_provider_ok) $("provider-warning").classList.remove("hidden");
  if (!opts.animation_ok) {
    const animOpt = $("motion").querySelector('option[value="animate"]');
    animOpt.disabled = true;
    animOpt.textContent = "Real animation (needs HF_TOKEN in .env)";
  }

  fillSelect($("style"), opts.styles.map((s) => [s.id, s.label]));
  fillSelect($("voice"), opts.voices.map((v) => [v.id, v.label]));
  fillSelect($("aspect"), opts.aspect_ratios.map((a) => [a.id, a.label]));
  for (const f of opts.bgm) {
    const o = document.createElement("option");
    o.value = f;
    o.textContent = f.replace(/\.[^.]+$/, "");
    $("bgm").appendChild(o);
  }
}

function fillSelect(select, pairs) {
  select.innerHTML = "";
  for (const [value, label] of pairs) {
    const o = document.createElement("option");
    o.value = value;
    o.textContent = label;
    select.appendChild(o);
  }
}

// ---------- validation ----------

scriptEl.addEventListener("input", () => {
  $("char-count").textContent = `${scriptEl.value.length} / 5000`;
  scriptEl.classList.remove("invalid");
  $("script-error").textContent = "";
});

function validate() {
  const text = scriptEl.value.trim();
  if (text.length < 10) {
    $("script-error").textContent = "Please enter a script of at least 10 characters.";
    scriptEl.classList.add("invalid");
    scriptEl.focus();
    return false;
  }
  return true;
}

// ---------- generate flow ----------

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  $("form-error").textContent = "";
  if (!validate()) return;

  generateBtn.disabled = true;
  try {
    const res = await fetch("/api/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        script: scriptEl.value.trim(),
        style: $("style").value,
        voice: $("voice").value,
        aspect: $("aspect").value,
        bgm: $("bgm").value,
        title: $("title").value.trim(),
        animate: $("motion").value === "animate",
      }),
    });
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      throw new Error(body.detail || `Server error (${res.status})`);
    }
    const { job_id } = await res.json();
    showProgressPanel();
    watchJob(job_id);
  } catch (err) {
    $("form-error").textContent = err.message;
    generateBtn.disabled = false;
  }
});

function showProgressPanel() {
  $("progress-panel").classList.remove("hidden");
  $("result-panel").classList.add("hidden");
  $("job-error").textContent = "";
  $("progress-fill").style.width = "0%";
  $("progress-message").textContent = "Starting…";
  $("progress-percent").textContent = "0%";
  document.querySelectorAll(".stage").forEach((s) => s.classList.remove("active", "done"));
  $("progress-panel").scrollIntoView({ behavior: "smooth", block: "center" });
}

function watchJob(jobId) {
  const es = new EventSource(`/api/jobs/${jobId}/stream`);
  es.onmessage = (e) => {
    const snap = JSON.parse(e.data);
    renderProgress(snap);
    if (snap.status === "done") {
      es.close();
      showResult(snap);
    } else if (snap.status === "failed") {
      es.close();
      $("job-error").textContent = snap.error || "Generation failed.";
      generateBtn.disabled = false;
    }
  };
  es.onerror = () => {
    es.close();
    pollJob(jobId); // SSE dropped — fall back to polling
  };
}

async function pollJob(jobId) {
  try {
    const res = await fetch(`/api/jobs/${jobId}`);
    if (!res.ok) throw new Error("Job lost");
    const snap = await res.json();
    renderProgress(snap);
    if (snap.status === "done") return showResult(snap);
    if (snap.status === "failed") {
      $("job-error").textContent = snap.error || "Generation failed.";
      generateBtn.disabled = false;
      return;
    }
    setTimeout(() => pollJob(jobId), 2500);
  } catch (err) {
    $("job-error").textContent = err.message;
    generateBtn.disabled = false;
  }
}

function renderProgress(snap) {
  $("progress-fill").style.width = `${snap.percent}%`;
  $("progress-percent").textContent = `${snap.percent}%`;
  $("progress-message").textContent = snap.message;

  const idx = STAGE_ORDER.indexOf(snap.status);
  document.querySelectorAll(".stage").forEach((el) => {
    const i = STAGE_ORDER.indexOf(el.dataset.stage);
    el.classList.toggle("active", i === idx);
    el.classList.toggle("done", idx > i || snap.status === "done");
  });
}

function showResult(snap) {
  generateBtn.disabled = false;
  $("progress-panel").classList.add("hidden");
  const panel = $("result-panel");
  panel.classList.remove("hidden");

  const warnings = $("result-warnings");
  if (snap.warnings && snap.warnings.length) {
    warnings.classList.remove("hidden");
    warnings.textContent = "⚠ " + snap.warnings.join(" ");
  } else {
    warnings.classList.add("hidden");
  }

  $("player").src = snap.video_url;
  $("download-link").href = `/api/download/${snap.job_id}`;
  panel.scrollIntoView({ behavior: "smooth", block: "center" });
  loadHistory();
}

$("new-video-btn").addEventListener("click", () => {
  $("result-panel").classList.add("hidden");
  $("create-panel").scrollIntoView({ behavior: "smooth" });
  scriptEl.focus();
});

// ---------- history ----------

async function loadHistory() {
  const res = await fetch("/api/history");
  const videos = await res.json();
  const grid = $("history-grid");
  grid.innerHTML = "";
  $("history-empty").classList.toggle("hidden", videos.length > 0);
  if (!videos.length) grid.appendChild($("history-empty"));

  for (const v of videos) {
    const card = document.createElement("div");
    card.className = "history-card";
    card.innerHTML = `
      <img src="${v.thumb_url}" alt="" loading="lazy">
      <div class="card-body">
        <div class="card-title"></div>
        <div class="card-meta">
          <span>${v.style} · ${Math.round(v.duration)}s</span>
          <button class="card-delete" title="Delete">✕</button>
        </div>
      </div>`;
    card.querySelector(".card-title").textContent = v.title;
    card.addEventListener("click", () => {
      $("result-panel").classList.remove("hidden");
      $("result-warnings").classList.add("hidden");
      $("player").src = v.video_url;
      $("download-link").href = `/api/download/${v.job_id}`;
      $("result-panel").scrollIntoView({ behavior: "smooth", block: "center" });
    });
    card.querySelector(".card-delete").addEventListener("click", async (e) => {
      e.stopPropagation();
      if (!confirm(`Delete "${v.title}"?`)) return;
      await fetch(`/api/history/${v.job_id}`, { method: "DELETE" });
      loadHistory();
    });
    grid.appendChild(card);
  }
}

// ---------- init ----------

loadOptions().catch(() => {
  $("form-error").textContent = "Could not load options — is the server running?";
});
loadHistory().catch(() => {});
