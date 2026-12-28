import { useState, useEffect, useRef, useCallback } from "react";
import { Link } from "react-router-dom";
import Icon from "../components/Icon";
import ZoneCanvasEditor from "../components/ZoneCanvasEditor";
import {
  getStats,
  getIncidents,
  getSystemStatus,
  getWebSocketUrl,
  getEvidenceUrl,
  listEvidence,
  getLiveCameras,
  startLiveTracking,
  stopLiveTracking,
  getLiveFeedUrl,
  getLivePreviewFrameUrl,
  clearAllIncidents,
  getZones,
  getTripwires,
} from "../src/api";
import { formatActivityLabel, getActivityCategory } from "../src/classificationMeta";

function formatTime(ts) {
  if (!ts) return "—";
  const d = new Date(ts.replace(" ", "T"));
  if (isNaN(d)) return ts;
  return d.toLocaleTimeString("en-GB", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

function getThreatBadge(level) {
  if (!level) return "low";
  const l = level.toLowerCase();
  if (l.includes("high")) return "high";
  if (l.includes("suspicious")) return "medium";
  return "low";
}

const DEFAULT_CAMERAS = [
  { camera_id: "CAM_01", name: "Perimeter Gate", is_running: false, fps: 0, current_tracks_count: 0, active_threat_level: "NORMAL", active_threat_activity: "", source: "0" },
  { camera_id: "CAM_02", name: "Main Lobby", is_running: false, fps: 0, current_tracks_count: 0, active_threat_level: "NORMAL", active_threat_activity: "", source: "test_video.mp4" },
  { camera_id: "CAM_03", name: "Restricted Vault", is_running: false, fps: 0, current_tracks_count: 0, active_threat_level: "NORMAL", active_threat_activity: "", source: "test_video.mp4" },
  { camera_id: "CAM_04", name: "Emergency Exit", is_running: false, fps: 0, current_tracks_count: 0, active_threat_level: "NORMAL", active_threat_activity: "", source: "test_video.mp4" },
];

const AVAILABLE_SOURCES = [
  { id: "0", name: "Webcam 0 (Primary / Integrated)" },
  { id: "1", name: "Webcam 1 (Secondary / External)" },
  { id: "test_video.mp4", name: "Surveillance Stream (test_video.mp4)" },
  { id: "rtsp://127.0.0.1:8554/live", name: "RTSP Network Stream" },
];

export default function LiveDetection() {
  const [stats, setStats] = useState(null);
  const [events, setEvents] = useState([]);
  const [system, setSystem] = useState(null);
  const [loading, setLoading] = useState(true);
  const [wsConnected, setWsConnected] = useState(false);
  const [liveEvents, setLiveEvents] = useState([]);
  const [evidenceList, setEvidenceList] = useState([]);

  // Multi-Camera State
  const [viewMode, setViewMode] = useState("focus"); // "focus" (1x1) | "matrix" (2x2)
  const [selectedCameraId, setSelectedCameraId] = useState("CAM_01");
  const [cameras, setCameras] = useState(DEFAULT_CAMERAS);
  const [cameraSources, setCameraSources] = useState({
    CAM_01: "0",
    CAM_02: "test_video.mp4",
    CAM_03: "test_video.mp4",
    CAM_04: "test_video.mp4",
  });
  const [actionLoading, setActionLoading] = useState({});
  const [cameraErrors, setCameraErrors] = useState({});

  const [feedKey, setFeedKey] = useState(Date.now());
  const [currentTimeStr, setCurrentTimeStr] = useState("");
  const [showZoneEditor, setShowZoneEditor] = useState(false);
  const [zoneEditorCamId, setZoneEditorCamId] = useState("CAM_01");
  const [zoneCounts, setZoneCounts] = useState({ zones: 0, tripwires: 0 });
  const [eventRiskFilter, setEventRiskFilter] = useState("ALL");
  const wsRef = useRef(null);

  // Clock
  useEffect(() => {
    const updateTime = () => {
      const now = new Date();
      const d = String(now.getDate()).padStart(2, "0");
      const m = String(now.getMonth() + 1).padStart(2, "0");
      const y = now.getFullYear();
      const t = now.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
      setCurrentTimeStr(`${d}-${m}-${y} ${t}`);
    };
    updateTime();
    const id = setInterval(updateTime, 1000);
    return () => clearInterval(id);
  }, []);

  // Fetch zone counts for active camera
  const fetchZoneCounts = useCallback(async (camId = selectedCameraId) => {
    try {
      const [z, t] = await Promise.all([
        getZones(camId).catch(() => ({ zones: [] })),
        getTripwires(camId).catch(() => ({ tripwires: [] })),
      ]);
      setZoneCounts({ zones: (z.zones || []).length, tripwires: (t.tripwires || []).length });
    } catch {
      /* ignore */
    }
  }, [selectedCameraId]);

  useEffect(() => {
    fetchZoneCounts(selectedCameraId);
  }, [fetchZoneCounts, selectedCameraId]);

  // Poll Multi-Camera status
  const pollCamerasStatus = useCallback(async () => {
    try {
      const res = await getLiveCameras();
      if (res?.cameras && Array.isArray(res.cameras)) {
        setCameras(res.cameras);
        // Sync any reported errors
        const errMap = {};
        res.cameras.forEach((c) => {
          if (c.error) errMap[c.camera_id] = c.error;
        });
        setCameraErrors((prev) => ({ ...prev, ...errMap }));
      }
    } catch {
      /* ignore */
    }
  }, []);

  useEffect(() => {
    pollCamerasStatus();
    const id = setInterval(pollCamerasStatus, 2500);
    return () => clearInterval(id);
  }, [pollCamerasStatus]);

  // Fetch initial stats and incidents
  useEffect(() => {
    async function load() {
      try {
        const [statsData, incidentsData, statusData, evData] = await Promise.all([
          getStats().catch(() => null),
          getIncidents().catch(() => ({ incidents: [] })),
          getSystemStatus().catch(() => null),
          listEvidence().catch(() => ({ files: [] })),
        ]);
        if (statsData) setStats(statsData);
        if (incidentsData?.incidents) {
          setEvents(incidentsData.incidents.slice(-20).reverse());
        }
        if (statusData) setSystem(statusData);
        if (evData?.files) setEvidenceList(evData.files);
      } catch (err) {
        console.error("Failed to load live data:", err);
      } finally {
        setLoading(false);
      }
    }
    load();
    const id = setInterval(load, 8000);
    return () => clearInterval(id);
  }, []);

  // WebSocket for real-time alerts
  useEffect(() => {
    let ws;
    let reconnectTimer;

    function connect() {
      try {
        ws = new WebSocket(getWebSocketUrl());
        ws.onopen = () => setWsConnected(true);
        ws.onmessage = (msg) => {
          try {
            const alert = JSON.parse(msg.data);
            setLiveEvents((prev) => [alert, ...prev].slice(0, 20));
            getStats().then(setStats).catch(() => {});
            pollCamerasStatus();
          } catch {
            /* ignore */
          }
        };
        ws.onclose = () => {
          setWsConnected(false);
          reconnectTimer = setTimeout(connect, 4000);
        };
        ws.onerror = () => ws.close();
        wsRef.current = ws;
      } catch {
        /* ignore */
      }
    }

    connect();
    return () => {
      clearTimeout(reconnectTimer);
      if (wsRef.current) wsRef.current.close();
    };
  }, [pollCamerasStatus]);

  // Toggle tracking for a specific camera
  const handleToggleCamera = async (camId) => {
    setActionLoading((prev) => ({ ...prev, [camId]: true }));
    setCameraErrors((prev) => ({ ...prev, [camId]: "" }));
    try {
      const currentCam = cameras.find((c) => c.camera_id === camId);
      if (currentCam?.is_running) {
        await stopLiveTracking(camId);
      } else {
        const sourceToUse = cameraSources[camId] || "test_video.mp4";
        const res = await startLiveTracking(sourceToUse, camId);
        if (res?.error) {
          setCameraErrors((prev) => ({ ...prev, [camId]: res.error }));
        }
        setFeedKey(Date.now());
      }
      await pollCamerasStatus();
    } catch (err) {
      console.error(`Toggle error on ${camId}:`, err);
      setCameraErrors((prev) => ({ ...prev, [camId]: err.message || "Operation failed" }));
    } finally {
      setActionLoading((prev) => ({ ...prev, [camId]: false }));
    }
  };

  const handleOpenZones = (camId) => {
    setZoneEditorCamId(camId);
    setShowZoneEditor(true);
  };

  const handleClearIncidents = async () => {
    if (!window.confirm("Are you sure you want to clear all previous recorded incidents to clean the dashboard?")) {
      return;
    }
    try {
      await clearAllIncidents();
      setEvents([]);
      setLiveEvents([]);
      const statsData = await getStats().catch(() => null);
      if (statsData) setStats(statsData);
    } catch (err) {
      console.error("Failed to clear incidents:", err);
      alert("Failed to clear incidents: " + (err.message || "Unknown error"));
    }
  };

  const allEvents = [...liveEvents, ...events]
    .filter((e, i, arr) => arr.findIndex((x) => x.alert_id === e.alert_id && x.timestamp === e.timestamp && x.track_id === e.track_id && x.activity === e.activity) === i)
    .filter((e) => {
      if (eventRiskFilter === "HIGH") return e.threat_level?.includes("HIGH");
      if (eventRiskFilter === "SUSPICIOUS") return e.threat_level?.includes("SUSPICIOUS");
      return true;
    })
    .slice(0, 15);

  const statusDot = (val) => {
    if (!val) return "err";
    const v = val.toLowerCase();
    if (v.includes("running") || v.includes("connected") || v.includes("loaded") || v.includes("available") || v.includes("active") || v.includes("client")) {
      return "ok";
    }
    return "err";
  };

  const activeSnapshot = evidenceList.length > 0 ? getEvidenceUrl(evidenceList[0]) : null;
  const currentFocusedCam = cameras.find((c) => c.camera_id === selectedCameraId) || cameras[0] || DEFAULT_CAMERAS[0];

  if (loading) {
    return (
      <div className="loading">
        <div className="spinner" />
        Loading surveillance engine...
      </div>
    );
  }

  return (
    <div className="dashboard-page">
      {/* Metric Cards Row */}
      <div className="metric-grid">
        <div className="metric-card">
          <div className="metric-icon-wrap blue">
            <Icon name="people" className="icon-lg" />
          </div>
          <div className="metric-info">
            <small>Total People Tracked</small>
            <strong>{stats?.total_people ?? 0}</strong>
          </div>
        </div>

        <div className="metric-card">
          <div className="metric-icon-wrap red">
            <Icon name="warning" className="icon-lg" />
          </div>
          <div className="metric-info">
            <small>Total Incidents</small>
            <strong>{stats?.total_incidents ?? 0}</strong>
          </div>
        </div>

        <div className="metric-card">
          <div className="metric-icon-wrap red">
            <Icon name="alert" className="icon-lg" />
          </div>
          <div className="metric-info">
            <small>High Risk Events</small>
            <strong>{stats?.high_risk ?? 0}</strong>
          </div>
        </div>

        <div className="metric-card">
          <div className="metric-icon-wrap amber">
            <Icon name="running" className="icon-lg" />
          </div>
          <div className="metric-info">
            <small>Suspicious Activity</small>
            <strong>{stats?.suspicious ?? 0}</strong>
          </div>
        </div>
      </div>

      {/* Main Grid */}
      <div className="live-layout">
        <div className="live-main">
          {/* Live Camera View Card */}
          <div className="card">
            <div className="card-header" style={{ flexWrap: "wrap", gap: 10 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                <h2>
                  <Icon name="camera" />
                  {viewMode === "focus"
                    ? `${currentFocusedCam.camera_id} • ${currentFocusedCam.name}`
                    : "Multi-Camera Surveillance Matrix"}
                </h2>
                {currentFocusedCam.is_running && viewMode === "focus" && (
                  <span className="live-badge">LIVE • {currentFocusedCam.fps} FPS</span>
                )}
              </div>

              {/* View Mode Controls and Camera Selectors */}
              <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                {/* 1x1 Focus Camera Switcher Tabs */}
                {viewMode === "focus" && (
                  <div className="cam-switch-tabs">
                    {cameras.map((c) => (
                      <button
                        key={c.camera_id}
                        className={`cam-tab-btn ${c.camera_id === selectedCameraId ? "active" : ""}`}
                        onClick={() => setSelectedCameraId(c.camera_id)}
                        title={`Focus ${c.camera_id}`}
                      >
                        <span
                          style={{
                            width: 6,
                            height: 6,
                            borderRadius: "50%",
                            background: c.is_running ? "#22c55e" : "#64748b",
                          }}
                        />
                        {c.camera_id}
                      </button>
                    ))}
                  </div>
                )}

                {/* View Mode Segmented Switcher */}
                <div className="view-mode-toggle">
                  <button
                    className={`view-mode-btn ${viewMode === "focus" ? "active" : ""}`}
                    onClick={() => setViewMode("focus")}
                    title="1x1 Single Focus View"
                  >
                    <span>🔲</span> Focus (1x1)
                  </button>
                  <button
                    className={`view-mode-btn ${viewMode === "matrix" ? "active" : ""}`}
                    onClick={() => setViewMode("matrix")}
                    title="2x2 Multi-Camera Matrix View"
                  >
                    <span>▦</span> Matrix (2x2)
                  </button>
                </div>
              </div>
            </div>

            {/* ═══════════════════════════════════════════════════════════
                MODE A: 2x2 MULTI-CAMERA SURVEILLANCE MATRIX
                ═══════════════════════════════════════════════════════════ */}
            {viewMode === "matrix" ? (
              <div className="camera-matrix-grid">
                {cameras.map((cam) => {
                  const isHigh = cam.active_threat_level === "HIGH RISK";
                  const isSuspicious = cam.active_threat_level === "SUSPICIOUS";
                  const tileClass = isHigh
                    ? "camera-tile threat-high"
                    : isSuspicious
                    ? "camera-tile threat-suspicious"
                    : cam.is_running
                    ? "camera-tile active-live"
                    : "camera-tile";

                  return (
                    <div key={cam.camera_id} className={tileClass}>
                      {/* Tile Header */}
                      <div className="camera-tile-header">
                        <div className="camera-tile-title">
                          <span style={{ color: "#38bdf8", fontWeight: 700 }}>{cam.camera_id}</span>
                          <span style={{ color: "var(--text-secondary)" }}>{cam.name}</span>
                        </div>
                        <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                          {isHigh ? (
                            <span className="camera-tile-badge high">⚠️ HIGH RISK</span>
                          ) : isSuspicious ? (
                            <span className="camera-tile-badge suspicious">⚠️ SUSPICIOUS</span>
                          ) : cam.is_running ? (
                            <span className="camera-tile-badge live">● LIVE ({cam.fps} FPS)</span>
                          ) : (
                            <span className="camera-tile-badge idle">STANDBY</span>
                          )}
                        </div>
                      </div>

                      {/* Tile Viewport */}
                      <div className="camera-tile-viewport">
                        {cameraErrors[cam.camera_id] && (
                          <div
                            style={{
                              position: "absolute",
                              top: 6,
                              left: 6,
                              right: 6,
                              zIndex: 10,
                              background: "rgba(239, 68, 68, 0.95)",
                              color: "#fff",
                              padding: "4px 8px",
                              borderRadius: 4,
                              fontSize: 10,
                            }}
                          >
                            ⚠️ {cameraErrors[cam.camera_id]}
                          </div>
                        )}

                        {cam.is_running ? (
                          <>
                            <img
                              key={`${cam.camera_id}-${feedKey}`}
                              src={`${getLiveFeedUrl(cam.camera_id)}?t=${feedKey}`}
                              alt={`Feed ${cam.camera_id}`}
                            />
                            <div className="feed-overlay">
                              <span>
                                {cam.camera_id} • {cam.current_tracks_count} detected
                              </span>
                              <span>{currentTimeStr}</span>
                            </div>
                          </>
                        ) : (
                          <div style={{ textAlign: "center", padding: "30px 10px", color: "var(--text-muted)" }}>
                            <Icon name="video" className="icon-lg" style={{ opacity: 0.35, margin: "0 auto 8px" }} />
                            <div style={{ fontSize: 11, color: "var(--text-secondary)", marginBottom: 10 }}>
                              {cam.name} is in standby
                            </div>
                            <button
                              className="btn-primary"
                              style={{ padding: "4px 12px", fontSize: 11 }}
                              disabled={actionLoading[cam.camera_id]}
                              onClick={() => handleToggleCamera(cam.camera_id)}
                            >
                              ▶ Start Feed
                            </button>
                          </div>
                        )}
                      </div>

                      {/* Tile Footer Controls */}
                      <div className="camera-tile-footer">
                        <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                          <select
                            className="camera-select"
                            style={{ padding: "3px 6px", fontSize: 10 }}
                            value={cameraSources[cam.camera_id] || cam.source || "0"}
                            disabled={cam.is_running}
                            onChange={(e) =>
                              setCameraSources((prev) => ({ ...prev, [cam.camera_id]: e.target.value }))
                            }
                          >
                            {AVAILABLE_SOURCES.map((s) => (
                              <option key={s.id} value={s.id}>
                                {s.name}
                              </option>
                            ))}
                          </select>

                          <button
                            className={cam.is_running ? "btn-secondary" : "btn-primary"}
                            style={{ padding: "3px 8px", fontSize: 10 }}
                            disabled={actionLoading[cam.camera_id]}
                            onClick={() => handleToggleCamera(cam.camera_id)}
                          >
                            {actionLoading[cam.camera_id]
                              ? "..."
                              : cam.is_running
                              ? "⏹ Stop"
                              : "▶ Start"}
                          </button>
                        </div>

                        <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                          <button
                            className="btn-subtle"
                            style={{ padding: "3px 8px", fontSize: 10 }}
                            onClick={() => handleOpenZones(cam.camera_id)}
                            title="Configure spatial zones for this camera"
                          >
                            📐 Zones
                          </button>

                          <button
                            className="btn-subtle"
                            style={{ padding: "3px 8px", fontSize: 10, color: "#38bdf8" }}
                            onClick={() => {
                              setSelectedCameraId(cam.camera_id);
                              setViewMode("focus");
                            }}
                            title="Open in full Focus View"
                          >
                            🔍 Focus
                          </button>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            ) : (
              /* ═══════════════════════════════════════════════════════════
                 MODE B: 1x1 SINGLE CAMERA FOCUS VIEW
                 ═══════════════════════════════════════════════════════════ */
              <div>
                <div
                  style={{
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    padding: "8px 14px",
                    background: "rgba(15, 23, 42, 0.4)",
                    borderBottom: "1px solid rgba(255, 255, 255, 0.05)",
                  }}
                >
                  <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                    <span style={{ fontSize: 12, color: "var(--text-muted)" }}>Stream Source:</span>
                    <select
                      className="camera-select"
                      value={cameraSources[selectedCameraId] || currentFocusedCam.source || "0"}
                      disabled={currentFocusedCam.is_running}
                      onChange={(e) =>
                        setCameraSources((prev) => ({ ...prev, [selectedCameraId]: e.target.value }))
                      }
                    >
                      {AVAILABLE_SOURCES.map((s) => (
                        <option key={s.id} value={s.id}>
                          {s.name}
                        </option>
                      ))}
                    </select>

                    <button
                      className={currentFocusedCam.is_running ? "btn-secondary" : "btn-primary"}
                      style={{ padding: "5px 12px", fontSize: 12 }}
                      disabled={actionLoading[selectedCameraId]}
                      onClick={() => handleToggleCamera(selectedCameraId)}
                    >
                      {actionLoading[selectedCameraId]
                        ? "Processing..."
                        : currentFocusedCam.is_running
                        ? "⏹ Stop Stream"
                        : "▶ Start Tracking"}
                    </button>
                  </div>

                  <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    <button
                      className="btn-subtle"
                      style={{
                        padding: "5px 12px",
                        fontSize: 12,
                        display: "flex",
                        alignItems: "center",
                        gap: 6,
                        borderColor: showZoneEditor ? "#06b6d4" : "var(--border)",
                        color: showZoneEditor ? "#06b6d4" : "var(--text-secondary)",
                        backgroundColor: showZoneEditor ? "rgba(6, 182, 212, 0.12)" : "transparent",
                      }}
                      onClick={() => handleOpenZones(selectedCameraId)}
                      title="Configure spatial polygon zones & virtual tripwires"
                    >
                      <span style={{ fontSize: 13 }}>📐</span>
                      <span>Zones ({zoneCounts.zones + zoneCounts.tripwires})</span>
                    </button>
                  </div>
                </div>

                <div className="camera-feed-area" style={{ position: "relative" }}>
                  {cameraErrors[selectedCameraId] && (
                    <div
                      style={{
                        position: "absolute",
                        top: 10,
                        left: 10,
                        right: 10,
                        zIndex: 20,
                        padding: "8px 12px",
                        background: "rgba(229, 53, 73, 0.95)",
                        color: "#fff",
                        borderRadius: 6,
                        fontSize: 12,
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "space-between",
                        boxShadow: "0 2px 10px rgba(0,0,0,0.5)",
                      }}
                    >
                      <span>⚠️ {cameraErrors[selectedCameraId]}</span>
                      <button
                        onClick={() => setCameraErrors((prev) => ({ ...prev, [selectedCameraId]: "" }))}
                        style={{
                          background: "none",
                          border: "none",
                          color: "#fff",
                          cursor: "pointer",
                          fontWeight: "bold",
                          fontSize: 14,
                          marginLeft: 8,
                        }}
                      >
                        ✕
                      </button>
                    </div>
                  )}

                  {currentFocusedCam.is_running ? (
                    <img
                      key={`${selectedCameraId}-${feedKey}`}
                      src={`${getLiveFeedUrl(selectedCameraId)}?t=${feedKey}`}
                      alt="Live YOLO Surveillance Feed"
                      style={{ width: "100%", height: "100%", objectFit: "contain" }}
                      onError={() => {
                        setCameraErrors((prev) => ({
                          ...prev,
                          [selectedCameraId]: "Camera stream connection lost. Click Stop and Start to re-establish feed.",
                        }));
                      }}
                    />
                  ) : (
                    <div style={{ textAlign: "center", padding: "50px 20px", color: "var(--text-muted)" }}>
                      <Icon name="video" className="icon-xl" style={{ opacity: 0.35, margin: "0 auto 10px" }} />
                      <div style={{ fontSize: 13, fontWeight: 500, color: "var(--text-secondary)", marginBottom: 4 }}>
                        {selectedCameraId} ({currentFocusedCam.name}) Standby
                      </div>
                      <div style={{ fontSize: 12, color: "var(--text-muted)", marginBottom: 16 }}>
                        Select camera source above and click Start Tracking
                      </div>
                      <button
                        className="btn-primary"
                        onClick={() => handleToggleCamera(selectedCameraId)}
                        disabled={actionLoading[selectedCameraId]}
                      >
                        ▶ Start Stream
                      </button>
                    </div>
                  )}

                  <div className="feed-overlay">
                    <span>
                      {selectedCameraId} [{currentFocusedCam.name}]{" "}
                      {currentFocusedCam.is_running
                        ? `• ${currentFocusedCam.current_tracks_count} detected • ${currentFocusedCam.fps} FPS`
                        : "• Idle"}
                    </span>
                    <span>{currentTimeStr}</span>
                  </div>
                </div>
              </div>
            )}
          </div>

          {/* Recent Security Events Table */}
          <div className="card">
            <div className="card-header">
              <h2>
                <Icon name="warning" className="icon-sm" />
                Recent Security Events
              </h2>
              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <div className="segmented-control" style={{ marginRight: 4 }}>
                  {[
                    { id: "ALL", label: "All" },
                    { id: "HIGH", label: "High Risk" },
                    { id: "SUSPICIOUS", label: "Suspicious" },
                  ].map((f) => (
                    <button
                      key={f.id}
                      className={`segmented-btn ${eventRiskFilter === f.id ? "active" : ""}`}
                      onClick={() => setEventRiskFilter(f.id)}
                      style={{ padding: "3px 8px", fontSize: 11 }}
                    >
                      {f.label}
                    </button>
                  ))}
                </div>
                {(stats?.total_incidents > 0 || allEvents.length > 0) && (
                  <button
                    className="btn-subtle"
                    onClick={handleClearIncidents}
                    title="Clear recorded incidents"
                  >
                    <Icon name="trash" className="icon-sm" /> Clear
                  </button>
                )}
                <Link to="/incidents" className="link">
                  View All <Icon name="chevron-right" className="icon-sm" />
                </Link>
              </div>
            </div>
            <div style={{ overflowX: "auto" }}>
              <table className="events-table">
                <thead>
                  <tr>
                    <th>Time</th>
                    <th>Camera</th>
                    <th>Activity</th>
                    <th>Sector / Zone</th>
                    <th>Threat Level</th>
                    <th>Track ID</th>
                    <th>Confidence</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {allEvents.length === 0 ? (
                    <tr>
                      <td colSpan="8" style={{ textAlign: "center", padding: "30px 0", color: "var(--text-muted)" }}>
                        No security incidents detected yet. Tracking active.
                      </td>
                    </tr>
                  ) : (
                    allEvents.map((ev, i) => {
                      const badgeType = getThreatBadge(ev.threat_level);
                      const cat = getActivityCategory(ev.activity);
                      return (
                        <tr key={`ev-${ev.timestamp}-${ev.track_id}-${i}`}>
                          <td style={{ whiteSpace: "nowrap" }}>{formatTime(ev.timestamp)}</td>
                          <td>
                            <span className="badge badge-subtle">{ev.camera_id || "CAM_01"}</span>
                          </td>
                          <td>
                            <div style={{ fontWeight: 600 }}>{formatActivityLabel(ev.activity)}</div>
                            <small style={{ fontSize: 10, color: "var(--text-muted)" }}>{cat}</small>
                          </td>
                          <td>
                            <span className="badge badge-subtle">{ev.zone || "PUBLIC AREA"}</span>
                          </td>
                          <td>
                            <span
                              className={`badge ${
                                badgeType === "high"
                                  ? "badge-danger"
                                  : badgeType === "medium"
                                  ? "badge-warning"
                                  : "badge-success"
                              }`}
                            >
                              {ev.threat_level || "Normal"}
                            </span>
                          </td>
                          <td>#{ev.track_id ?? "—"}</td>
                          <td>{ev.confidence ? `${Math.round(ev.confidence * 100)}%` : "—"}</td>
                          <td>
                            <Link to="/incidents" className="link-sm">
                              Inspect
                            </Link>
                          </td>
                        </tr>
                      );
                    })
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>

        {/* Sidebar */}
        <div className="live-sidebar">
          {/* Active Camera Grid Status Card */}
          <div className="card">
            <div className="card-header">
              <h2>
                <Icon name="camera" className="icon-sm" />
                Camera Matrix Telemetry
              </h2>
            </div>
            <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              {cameras.map((c) => {
                const isH = c.active_threat_level === "HIGH RISK";
                const isS = c.active_threat_level === "SUSPICIOUS";
                return (
                  <div
                    key={c.camera_id}
                    style={{
                      background: "var(--bg-elevated)",
                      border: "1px solid var(--border)",
                      borderRadius: 6,
                      padding: "8px 12px",
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                    }}
                  >
                    <div>
                      <div style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 12, fontWeight: 600 }}>
                        <span
                          style={{
                            width: 8,
                            height: 8,
                            borderRadius: "50%",
                            background: isH ? "#ef4444" : isS ? "#f59e0b" : c.is_running ? "#22c55e" : "#64748b",
                          }}
                        />
                        <span>{c.camera_id}</span>
                        <small style={{ color: "var(--text-muted)", fontWeight: 400 }}>({c.name})</small>
                      </div>
                      <div style={{ fontSize: 10, color: "var(--text-muted)", marginTop: 2 }}>
                        {c.is_running ? `${c.fps} FPS • ${c.current_tracks_count} Targets` : "Idle"}
                      </div>
                    </div>

                    <button
                      className="btn-subtle"
                      style={{ padding: "3px 8px", fontSize: 10 }}
                      onClick={() => {
                        setSelectedCameraId(c.camera_id);
                        setViewMode("focus");
                      }}
                    >
                      View
                    </button>
                  </div>
                );
              })}
            </div>
          </div>

          {/* System Health */}
          <div className="card">
            <div className="card-header">
              <h2>
                <Icon name="settings" className="icon-sm" />
                Surveillance Engine
              </h2>
            </div>
            <div className="system-health">
              <div className="health-row">
                <span>AI Perception (YOLOv8 Pose)</span>
                <span className={`status-dot ${statusDot(system?.model_status ?? "Active")}`}>
                  {system?.model_status ?? "Active"}
                </span>
              </div>
              <div className="health-row">
                <span>Live Camera Streams</span>
                <span className={`status-dot ${cameras.some((c) => c.is_running) ? "ok" : "err"}`}>
                  {cameras.filter((c) => c.is_running).length} / {cameras.length} Active
                </span>
              </div>
              <div className="health-row">
                <span>Real-Time Alert Dispatch</span>
                <span className={`status-dot ${wsConnected ? "ok" : "err"}`}>
                  {wsConnected ? "WebSocket Connected" : "Connecting..."}
                </span>
              </div>
              <div className="health-row">
                <span>Spatial Intelligence Zones</span>
                <span className="status-dot ok">{zoneCounts.zones + zoneCounts.tripwires} Rules</span>
              </div>
              <div className="health-row">
                <span>Forensic Storage</span>
                <span className="status-dot ok">{evidenceList.length} Archived</span>
              </div>
            </div>
          </div>

          {/* Latest Evidence Snapshot */}
          {activeSnapshot && (
            <div className="card">
              <div className="card-header">
                <h2>
                  <Icon name="alert" className="icon-sm" />
                  Latest Keyframe Snapshot
                </h2>
                <Link to="/evidence" className="link-sm">
                  Evidence Vault →
                </Link>
              </div>
              <div className="snapshot-preview">
                <img
                  src={activeSnapshot}
                  alt="Latest Evidence Snapshot"
                  style={{ width: "100%", borderRadius: 6, display: "block" }}
                />
              </div>
            </div>
          )}

          {/* Live Incident Timeline */}
          <div className="card">
            <div className="card-header">
              <h2>
                <Icon name="chart" className="icon-sm" />
                Live Feed Timeline
              </h2>
            </div>
            {allEvents.length === 0 ? (
              <p style={{ fontSize: 12, color: "var(--text-muted)", padding: "10px 0" }}>
                No events recorded. System monitoring active.
              </p>
            ) : (
              <div className="live-timeline">
                {allEvents.slice(0, 6).map((ev, i) => {
                  const badgeType = getThreatBadge(ev.threat_level);
                  const dotColor = badgeType === "high" ? "var(--accent)" : badgeType === "medium" ? "var(--amber)" : "var(--blue)";
                  return (
                    <div className="timeline-entry" key={`tl-${ev.timestamp}-${ev.track_id}-${i}`}>
                      <span className="time">{formatTime(ev.timestamp)}</span>
                      <span className="timeline-dot" style={{ background: dotColor }} />
                      <div className="desc">
                        <span style={{ fontWeight: 500 }}>
                          {ev.activity || "Anomaly"}
                        </span>
                        <small>{ev.camera_id || "CAM_01"}</small>
                      </div>
                      {ev.evidence_path ? (
                        <img
                          className="mini-thumb"
                          src={getEvidenceUrl(ev.evidence_path.split(/[\\/]/).pop())}
                          alt=""
                          onError={(e) => {
                            e.target.style.display = "none";
                          }}
                        />
                      ) : null}
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Spatial Intelligence Zone & Tripwire Canvas Modal */}
      {showZoneEditor && (
        <ZoneCanvasEditor
          cameraId={zoneEditorCamId}
          backgroundFeedUrl={(() => {
            const baseUrl = getLivePreviewFrameUrl(zoneEditorCamId, cameraSources[zoneEditorCamId]);
            return `${baseUrl}${baseUrl.includes("?") ? "&" : "?"}t=${feedKey}`;
          })()}
          onClose={() => setShowZoneEditor(false)}
          onSaved={() => {
            fetchZoneCounts(zoneEditorCamId);
            setFeedKey(Date.now());
          }}
        />
      )}
    </div>
  );
}
