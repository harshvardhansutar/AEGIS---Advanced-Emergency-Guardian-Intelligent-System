const envUrl = import.meta.env.VITE_API_URL;
const BASE = envUrl !== undefined ? envUrl : "http://127.0.0.1:8000";

export const API_URL = BASE;

export async function apiRequest(path, options = {}) {
  const response = await fetch(`${BASE}${path}`, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.detail || `Request failed (${response.status})`);
  return data;
}

export async function getApiHealth() {
  try {
    await apiRequest("/api/health");
    return true;
  } catch {
    return false;
  }
}

export function getSettings() {
  return apiRequest("/api/settings");
}

export function saveSettings(settings) {
  return apiRequest("/api/settings", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(settings),
  });
}

export function getStats() {
  return apiRequest("/api/stats");
}

export function getIncidents() {
  return apiRequest("/api/incidents");
}

export function getIncident(alertId) {
  return apiRequest(`/api/incidents/${alertId}`);
}

export function getSystemStatus() {
  return apiRequest("/api/system/status");
}

export function updateIncidentStatus(index, status) {
  return apiRequest(`/api/incidents/${index}/status`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ status }),
  });
}

export function getEvidenceUrl(filename) {
  return `${BASE}/api/evidence/${filename}`;
}

export function listEvidence() {
  return apiRequest("/api/evidence");
}

export function getCameras() {
  return apiRequest("/api/cameras");
}

export function uploadVideo(file) {
  const form = new FormData();
  form.append("file", file);
  return apiRequest("/api/video/upload", { method: "POST", body: form });
}

export function startAnalysis(videoId, options = null) {
  const init = options
    ? {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(options),
      }
    : { method: "POST" };
  return apiRequest(`/api/video/analyze/${videoId}`, init);
}

export function getJobStatus(jobId) {
  return apiRequest(`/api/video/jobs/${jobId}`);
}

export function getWebSocketUrl() {
  if (!BASE) {
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    return `${proto}//${window.location.host}/ws/alerts`;
  }
  const wsBase = BASE.replace(/^http/, "ws");
  return `${wsBase}/ws/alerts`;
}

// ─── Live Tracking Engine Helpers ─────────────────────────────

export function getLiveCameras() {
  return apiRequest("/api/live/cameras");
}

export function startLiveTracking(source = 0, cameraId = "CAM_01") {
  return apiRequest("/api/live/start", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ source, camera_id: cameraId }),
  });
}

export function stopLiveTracking(cameraId = null) {
  return apiRequest("/api/live/stop", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ camera_id: cameraId }),
  });
}

export function getLiveStatus(cameraId = "all") {
  return apiRequest(`/api/live/status?camera_id=${encodeURIComponent(cameraId)}`);
}

export function getLiveFeedUrl(cameraId = "CAM_01") {
  return `${BASE}/api/live/feed/${encodeURIComponent(cameraId)}`;
}

export function getLiveSnapshotUrl(cameraId = "CAM_01") {
  return `${BASE}/api/live/snapshot/${encodeURIComponent(cameraId)}`;
}

export function getLivePreviewFrameUrl(cameraId = "CAM_01", source = null) {
  const q = source ? `?source=${encodeURIComponent(source)}` : "";
  return `${BASE}/api/live/preview-frame/${encodeURIComponent(cameraId)}${q}`;
}

export function getVideoPreviewFrameUrl(videoId) {
  return `${BASE}/api/video/preview-frame/${encodeURIComponent(videoId)}`;
}

export function clearAllIncidents() {
  return apiRequest("/api/incidents", { method: "DELETE" });
}

// ─── Video Streaming Helpers ──────────────────────────────────

export function getVideoStreamUrl(videoId) {
  return `${BASE}/api/video/stream/${videoId}`;
}

export function getAnnotatedVideoStreamUrl(videoId) {
  return `${BASE}/api/video/stream-annotated/${videoId}`;
}

export function analyzeSampleVideo() {
  return apiRequest("/api/video/analyze-sample", { method: "POST" });
}

// ─── Spatial Intelligence & Zone Editor Helpers ──────────────

export function getZones(cameraId) {
  const q = cameraId ? `?camera_id=${encodeURIComponent(cameraId)}` : "";
  return apiRequest(`/api/zones${q}`);
}

export function saveZone(zone) {
  return apiRequest("/api/zones", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(zone),
  });
}

export function deleteZone(zoneId) {
  return apiRequest(`/api/zones/${zoneId}`, { method: "DELETE" });
}

export function getTripwires(cameraId) {
  const q = cameraId ? `?camera_id=${encodeURIComponent(cameraId)}` : "";
  return apiRequest(`/api/zones/tripwires${q}`);
}

export function saveTripwire(wire) {
  return apiRequest("/api/zones/tripwires", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(wire),
  });
}

export function deleteTripwire(wireId) {
  return apiRequest(`/api/zones/tripwires/${wireId}`, { method: "DELETE" });
}

export function resetZonesToDefault(cameraId = "CAM_01") {
  return apiRequest(`/api/zones/reset-defaults?camera_id=${encodeURIComponent(cameraId)}`, {
    method: "POST",
  });
}

export function clearAllZones() {
  return apiRequest("/api/zones/clear/all", { method: "DELETE" });
}

export function getDossierUrl(alertId) {
  return `${BASE}/api/incidents/${alertId}/dossier/html`;
}

export function getDossierJson(alertId) {
  return apiRequest(`/api/incidents/${alertId}/dossier`);
}

