const API_URL = window.AEGIS_API_URL || "http://127.0.0.1:8000";
const POLL_INTERVAL = 1200;
let selectedFile = null;
let pollTimer = null;

const $ = (id) => document.getElementById(id);

function setText(id, value) { $(id).textContent = value; }
function formatSize(bytes) {
  if (bytes < 1024 * 1024) return `${Math.ceil(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}
function duration(frames, fps) {
  return frames && fps ? `${Math.floor(frames / fps / 60)}m ${Math.round(frames / fps % 60)}s recording` : "";
}
function makeCell(text, className = "") {
  const cell = document.createElement("td");
  cell.textContent = text ?? "—";
  if (className) cell.className = className;
  return cell;
}

async function request(path, options) {
  const response = await fetch(`${API_URL}${path}`, options);
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.detail || `Request failed (${response.status})`);
  return body;
}

async function checkApi() {
  try {
    await request("/");
    $("status-dot").className = "status-indicator online";
    setText("system-status", "System online");
    $("api-status").className = "api-status online";
    setText("api-status", "API online");
  } catch (_) {
    $("status-dot").className = "status-indicator offline";
    setText("system-status", "API offline");
    $("api-status").className = "api-status offline";
    setText("api-status", "API unavailable");
  }
}

async function loadOverview() {
  try {
    const stats = await request("/api/stats");
    setText("total-incidents", stats.total_incidents ?? 0);
    setText("high-risk", stats.high_risk ?? 0);
    setText("suspicious", stats.suspicious ?? 0);
    setText("pending", stats.pending ?? 0);
  } catch (_) {
    ["total-incidents", "high-risk", "suspicious", "pending"].forEach((id) => setText(id, "—"));
  }
}

async function loadIncidents() {
  const body = $("incident-list");
  try {
    const data = await request("/api/incidents");
    const incidents = Array.isArray(data.incidents) ? data.incidents : [];
    setText("incident-count", `${incidents.length} recorded`);
    body.replaceChildren();
    if (!incidents.length) {
      const row = document.createElement("tr");
      const cell = makeCell("No incidents recorded", "empty-state");
      cell.colSpan = 5;
      row.append(cell); body.append(row); return;
    }
    incidents.slice().reverse().forEach((incident) => {
      const row = document.createElement("tr");
      const level = incident.threat_level || "NORMAL";
      row.append(makeCell(incident.alert_id || "Video event"));
      row.append(makeCell(incident.activity));
      row.append(makeCell(level, level === "HIGH RISK" ? "risk-high" : level === "SUSPICIOUS" ? "risk-suspicious" : ""));
      row.append(makeCell(incident.camera_id));
      row.append(makeCell(incident.status));
      body.append(row);
    });
  } catch (error) {
    body.replaceChildren();
    const row = document.createElement("tr");
    const cell = makeCell(`Could not load incidents: ${error.message}`, "empty-state");
    cell.colSpan = 5; row.append(cell); body.append(row);
  }
}

function selectFile(file) {
  if (!file) return;
  const allowed = [".mp4", ".mov", ".avi"];
  if (!allowed.some((extension) => file.name.toLowerCase().endsWith(extension))) {
    showMessage("Choose an MP4, MOV, or AVI video.", true); return;
  }
  selectedFile = file;
  setText("file-label", file.name);
  const details = $("file-details"); details.hidden = false;
  details.textContent = `${formatSize(file.size)} · ready to upload`;
  $("analyse-button").disabled = false;
  showMessage("");
}

function showMessage(message, isError = false) {
  const messageElement = $("upload-message");
  messageElement.textContent = message;
  messageElement.className = `form-message${isError ? " error" : message ? " success" : ""}`;
}

function setJob(status, title, description, progress = null) {
  setText("job-title", title); setText("job-description", description);
  const badge = $("job-status"); badge.textContent = status; badge.className = `badge ${status.toLowerCase()}`;
  const progressWrap = $("progress-wrap");
  progressWrap.hidden = progress === null;
  if (progress !== null) { setText("progress-value", `${progress}%`); $("progress-bar").style.width = `${progress}%`; }
}

async function startAnalysis() {
  if (!selectedFile) return;
  $("analyse-button").disabled = true;
  showMessage("Uploading video…");
  setJob("QUEUED", "Uploading recording", "Securing your video for analysis.", 0);
  try {
    const form = new FormData(); form.append("file", selectedFile);
    const upload = await request("/api/video/upload", { method: "POST", body: form });
    showMessage("Video uploaded. Analysis is queued.");
    const analysis = await request(`/api/video/analyze/${encodeURIComponent(upload.video_id)}`, { method: "POST" });
    setJob("QUEUED", "Analysis queued", "Waiting for the analysis worker.", 0);
    pollJob(analysis.job_id);
  } catch (error) {
    setJob("FAILED", "Analysis could not start", error.message);
    showMessage(error.message, true); $("analyse-button").disabled = false;
  }
}

function pollJob(jobId) {
  clearInterval(pollTimer);
  const refresh = async () => {
    try {
      const job = await request(`/api/video/jobs/${encodeURIComponent(jobId)}`);
      const progress = job.status === "COMPLETED" ? 100 : job.progress || 0;
      const title = job.status === "PROCESSING" ? "Analysing recording" : job.status === "COMPLETED" ? "Analysis complete" : job.status === "FAILED" ? "Analysis failed" : "Analysis queued";
      const description = job.status === "FAILED" ? job.error || "The job could not be completed." : job.status === "COMPLETED" ? "Results are ready below." : "Tracking people and detecting activity in each frame.";
      setJob(job.status, title, description, progress);
      if (job.status === "COMPLETED") { clearInterval(pollTimer); renderResults(job.result); showMessage("Analysis complete."); }
      if (job.status === "FAILED") { clearInterval(pollTimer); showMessage(job.error || "Analysis failed.", true); $("analyse-button").disabled = false; }
    } catch (error) { clearInterval(pollTimer); setJob("FAILED", "Status unavailable", error.message); showMessage(error.message, true); }
  };
  refresh(); pollTimer = setInterval(refresh, POLL_INTERVAL);
}

function renderResults(result) {
  if (!result) return;
  $("analysis-results").hidden = false;
  setText("video-duration", duration(result.frames_processed, result.fps));
  setText("people-tracked", result.unique_people ?? 0); setText("walking-events", result.walking_events ?? 0);
  setText("running-events", result.running_events ?? 0); setText("crowd-events", result.crowd_events ?? 0);
  setText("analysis-high-risk", result.high_risk_events ?? 0);
  const timeline = $("event-timeline"); timeline.replaceChildren();
  const events = (result.events || []).filter((event) => event.activity !== "NORMAL");
  if (!events.length) { const empty = document.createElement("p"); empty.className = "empty-state"; empty.textContent = "No suspicious or high-risk events were found."; timeline.append(empty); return; }
  events.sort((a, b) => a.start_time - b.start_time).forEach((event) => {
    const item = document.createElement("article");
    const level = event.threat_level || "NORMAL";
    item.className = `timeline-event ${level === "HIGH RISK" ? "high" : level === "SUSPICIOUS" ? "suspicious" : ""}`;
    const time = document.createElement("span"); time.className = "timecode"; time.textContent = `${event.start_timecode || "00:00:00.00"} – ${event.end_timecode || ""}`;
    const copy = document.createElement("div"); const name = document.createElement("div"); name.className = "event-name"; name.textContent = event.activity;
    const detail = document.createElement("div"); detail.className = "event-detail"; detail.textContent = event.track_id === "CROWD" ? "Aggregate crowd event" : `Track ${event.track_id}`; copy.append(name, detail);
    const risk = document.createElement("span"); risk.className = "risk-pill"; risk.textContent = level;
    item.append(time, copy, risk); timeline.append(item);
  });
  $("analysis-results").scrollIntoView({ behavior: "smooth", block: "start" });
}

function setupUpload() {
  const input = $("video-file"), zone = $("dropzone");
  input.addEventListener("change", () => selectFile(input.files[0]));
  ["dragenter", "dragover"].forEach((event) => zone.addEventListener(event, (e) => { e.preventDefault(); zone.classList.add("dragging"); }));
  ["dragleave", "drop"].forEach((event) => zone.addEventListener(event, (e) => { e.preventDefault(); zone.classList.remove("dragging"); }));
  zone.addEventListener("drop", (event) => selectFile(event.dataTransfer.files[0]));
  $("analyse-button").addEventListener("click", startAnalysis);
  $("refresh-button").addEventListener("click", () => { checkApi(); loadOverview(); loadIncidents(); });
}

setupUpload(); checkApi(); loadOverview(); loadIncidents();
