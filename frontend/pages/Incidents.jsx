import { useState, useEffect, useCallback } from "react";
import { useSearchParams } from "react-router-dom";
import Icon from "../components/Icon";
import {
  getIncidents,
  getStats,
  updateIncidentStatus,
  getEvidenceUrl,
  getDossierUrl,
  clearAllIncidents,
} from "../src/api";
import {
  CATEGORY_OPTIONS,
  formatActivityLabel,
  getActivityCategory,
  getRiskWeight,
} from "../src/classificationMeta";

function formatTime(ts) {
  if (!ts) return "—";
  const d = new Date(ts.replace(" ", "T"));
  if (isNaN(d)) return ts;
  return d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

function formatDate(ts) {
  if (!ts) return "";
  const d = new Date(ts.replace(" ", "T"));
  if (isNaN(d)) return "";
  return d.toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric" });
}

function getThreatClass(level) {
  if (!level) return "low";
  const l = level.toLowerCase();
  if (l.includes("high")) return "high";
  if (l.includes("suspicious")) return "medium";
  return "low";
}

export default function Incidents() {
  const [incidents, setIncidents] = useState([]);
  const [stats, setStats] = useState(null);
  const [selected, setSelected] = useState(null);
  const [loading, setLoading] = useState(true);

  // Filters & Sorting
  const [searchParams] = useSearchParams();
  const [filterCategory, setFilterCategory] = useState("");
  const [filterType, setFilterType] = useState("");
  const [filterRisk, setFilterRisk] = useState("");
  const [filterCamera, setFilterCamera] = useState("");
  const [sortBy, setSortBy] = useState("newest");
  const urlQuery = searchParams.get("q") || "";
  const [lastUrlQuery, setLastUrlQuery] = useState(urlQuery);
  const [searchQuery, setSearchQuery] = useState(urlQuery);

  if (urlQuery !== lastUrlQuery) {
    setLastUrlQuery(urlQuery);
    setSearchQuery(urlQuery);
  }

  const load = useCallback(async () => {
    try {
      const [incData, statsData] = await Promise.all([
        getIncidents().catch(() => ({ incidents: [] })),
        getStats().catch(() => null),
      ]);
      if (incData?.incidents) {
        const list = incData.incidents
          .map((item, origIdx) => ({ ...item, _origIndex: origIdx }))
          .reverse();
        setIncidents(list);
        if (list.length > 0 && selected === null) {
          setSelected(0);
        }
      }
      if (statsData) setStats(statsData);
    } catch (err) {
      console.error("Failed to load incidents:", err);
    } finally {
      setLoading(false);
    }
  }, [selected]);

  useEffect(() => {
    let active = true;
    const runFetch = () => {
      Promise.all([
        getIncidents().catch(() => ({ incidents: [] })),
        getStats().catch(() => null),
      ])
        .then(([incData, statsData]) => {
          if (!active) return;
          if (incData?.incidents) {
            const list = incData.incidents
              .map((item, origIdx) => ({ ...item, _origIndex: origIdx }))
              .reverse();
            setIncidents(list);
            setSelected((prev) => (list.length > 0 && prev === null ? 0 : prev));
          }
          if (statsData) setStats(statsData);
        })
        .catch((err) => console.error("Failed to load incidents:", err))
        .finally(() => {
          if (active) setLoading(false);
        });
    };
    runFetch();
    const id = setInterval(runFetch, 10000);
    return () => {
      active = false;
      clearInterval(id);
    };
  }, []);

  const handleStatusChange = async (index, newStatus) => {
    try {
      const target = filtered[index];
      const realIndex = target?._origIndex ?? (incidents.length - 1 - index);
      await updateIncidentStatus(realIndex, newStatus);
      load();
    } catch (err) {
      console.error("Failed to update status:", err);
    }
  };

  // Derive unique filter options purely from real incidents
  const uniqueActivities = [...new Set(incidents.map((i) => i.activity).filter(Boolean))].sort();
  const uniqueCameras = [...new Set(incidents.map((i) => i.camera_id).filter(Boolean))].sort();

  const filtered = incidents
    .filter((inc) => {
      if (filterCategory && getActivityCategory(inc.activity) !== filterCategory) return false;
      if (filterType && inc.activity !== filterType) return false;
      if (filterRisk) {
        const risk = filterRisk.toUpperCase();
        if (risk === "HIGH" && !inc.threat_level?.includes("HIGH")) return false;
        if (risk === "SUSPICIOUS" && !inc.threat_level?.includes("SUSPICIOUS")) return false;
      }
      if (filterCamera && inc.camera_id !== filterCamera) return false;
      if (searchQuery) {
        const q = searchQuery.toLowerCase();
        const match =
          (inc.activity || "").toLowerCase().includes(q) ||
          formatActivityLabel(inc.activity).toLowerCase().includes(q) ||
          (inc.zone || "").toLowerCase().includes(q) ||
          (inc.alert_id || "").toLowerCase().includes(q) ||
          (inc.camera_id || "").toLowerCase().includes(q);
        if (!match) return false;
      }
      return true;
    })
    .slice()
    .sort((a, b) => {
      if (sortBy === "oldest") return (a._origIndex ?? 0) - (b._origIndex ?? 0);
      if (sortBy === "risk") return getRiskWeight(b.threat_level) - getRiskWeight(a.threat_level) || (b.score || 0) - (a.score || 0);
      if (sortBy === "confidence") return (b.confidence || 0) - (a.confidence || 0);
      return (b._origIndex ?? 0) - (a._origIndex ?? 0);
    });

  const resetFilters = () => {
    setFilterCategory("");
    setFilterType("");
    setFilterRisk("");
    setFilterCamera("");
    setSortBy("newest");
    setSearchQuery("");
  };

  const selectedInc = filtered.length > 0 && selected !== null && selected < filtered.length
    ? filtered[selected]
    : null;

  const totalIncidents = stats?.total_incidents ?? incidents.length;
  const highRiskCount = stats?.high_risk ?? incidents.filter((i) => i.threat_level?.includes("HIGH")).length;
  const suspiciousCount = stats?.suspicious ?? incidents.filter((i) => i.threat_level?.includes("SUSPICIOUS")).length;
  const resolvedCount = stats?.resolved ?? incidents.filter((i) => i.status === "RESOLVED").length;

  if (loading) {
    return (
      <div className="loading">
        <div className="spinner" />
        Loading incident records...
      </div>
    );
  }

  const handleClearAll = async () => {
    if (!window.confirm("Are you sure you want to clear all incidents? This cannot be undone.")) return;
    try {
      await clearAllIncidents();
      setIncidents([]);
      setSelected(null);
      const statsData = await getStats().catch(() => null);
      if (statsData) setStats(statsData);
    } catch (err) {
      console.error("Failed to clear incidents:", err);
      alert("Failed to clear incidents: " + (err.message || "Unknown error"));
    }
  };

  return (
    <div className="incidents-page">
      {/* Header */}
      <div className="page-heading">
        <div>
          <h1>Incidents</h1>
          <p>View and manage all detected security incidents with video evidence.</p>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          {incidents.length > 0 && (
            <button
              className="btn-subtle"
              onClick={handleClearAll}
              title="Clear all recorded incidents"
            >
              <Icon name="trash" className="icon-sm" />
              Clear All
            </button>
          )}
          <button
            className="btn-primary"
            onClick={() => {
              const blob = new Blob([JSON.stringify(incidents, null, 2)], { type: "application/json" });
              const url = URL.createObjectURL(blob);
              const a = document.createElement("a");
              a.href = url;
              a.download = `AEGIS_Incidents_${new Date().toISOString().slice(0, 10)}.json`;
              a.click();
            }}
          >
            <Icon name="download" className="icon-sm" />
            Export Reports
          </button>
        </div>
      </div>

      {/* Top 4 Metrics Row */}
      <div className="metric-grid">
        <div className="metric-card">
          <div className="metric-icon-wrap red">
            <Icon name="warning" className="icon-lg" />
          </div>
          <div className="metric-info">
            <small>Total Incidents</small>
            <strong>{totalIncidents}</strong>
          </div>
        </div>

        <div className="metric-card">
          <div className="metric-icon-wrap red">
            <Icon name="target" className="icon-lg" />
          </div>
          <div className="metric-info">
            <small>High Risk</small>
            <strong>{highRiskCount}</strong>
          </div>
        </div>

        <div className="metric-card">
          <div className="metric-icon-wrap amber">
            <Icon name="running" className="icon-lg" />
          </div>
          <div className="metric-info">
            <small>Suspicious</small>
            <strong>{suspiciousCount}</strong>
          </div>
        </div>

        <div className="metric-card">
          <div className="metric-icon-wrap green">
            <Icon name="check" className="icon-lg" />
          </div>
          <div className="metric-info">
            <small>Resolved</small>
            <strong>{resolvedCount}</strong>
          </div>
        </div>
      </div>

      <div className="incident-layout">
        {/* Left Column: Filters + Table */}
        <div className="incident-list">
          {/* Filters Bar Card */}
          <div className="card">
            <div className="filter-bar">
              <div className="form-group">
                <label>Category</label>
                <select value={filterCategory} onChange={(e) => setFilterCategory(e.target.value)}>
                  {CATEGORY_OPTIONS.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.label}
                    </option>
                  ))}
                </select>
              </div>

              <div className="form-group">
                <label>Event Type</label>
                <select value={filterType} onChange={(e) => setFilterType(e.target.value)}>
                  <option value="">All Types</option>
                  {uniqueActivities.map((a) => (
                    <option key={a} value={a}>
                      {formatActivityLabel(a)}
                    </option>
                  ))}
                </select>
              </div>

              <div className="form-group">
                <label>Risk Level</label>
                <select value={filterRisk} onChange={(e) => setFilterRisk(e.target.value)}>
                  <option value="">All Levels</option>
                  <option value="HIGH">High Risk</option>
                  <option value="SUSPICIOUS">Suspicious</option>
                </select>
              </div>

              <div className="form-group">
                <label>Camera</label>
                <select value={filterCamera} onChange={(e) => setFilterCamera(e.target.value)}>
                  <option value="">All Cameras</option>
                  {uniqueCameras.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </select>
              </div>

              <div className="form-group">
                <label>Sort By</label>
                <select value={sortBy} onChange={(e) => setSortBy(e.target.value)}>
                  <option value="newest">Newest First</option>
                  <option value="risk">Highest Risk</option>
                  <option value="confidence">Confidence</option>
                  <option value="oldest">Oldest First</option>
                </select>
              </div>

              <div className="form-group" style={{ flex: 1.4 }}>
                <label>Search</label>
                <div style={{ display: "flex", alignItems: "center", gap: 6, background: "var(--bg-input)", border: "1px solid var(--border)", borderRadius: 5, padding: "0 10px", height: 34 }}>
                  <Icon name="search" className="icon-sm" style={{ color: "var(--text-muted)" }} />
                  <input
                    type="text"
                    placeholder="Activity, zone, camera..."
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    style={{ border: 0, background: "transparent", width: "100%", outline: "none", color: "var(--text-primary)", fontSize: 12 }}
                  />
                </div>
              </div>

              <button className="btn-sm" onClick={resetFilters} style={{ alignSelf: "flex-end", height: 34 }}>
                Reset
              </button>
            </div>
          </div>

          {/* Incidents Table Card */}
          <div className="card">
            <div style={{ overflowX: "auto" }}>
              <table className="incident-table">
                <thead>
                  <tr>
                    <th>ID / Alert</th>
                    <th>Timestamp</th>
                    <th>Event Type</th>
                    <th>Risk Level</th>
                    <th>Camera</th>
                    <th>Confidence</th>
                    <th>Snapshot</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {filtered.length === 0 ? (
                    <tr>
                      <td colSpan="8" style={{ textAlign: "center", color: "var(--text-muted)", padding: 40 }}>
                        No incidents match the active filters.
                      </td>
                    </tr>
                  ) : (
                    filtered.map((inc, i) => {
                      const isRowSelected = selected === i;
                      const incId = inc.alert_id || (inc.track_id ? `TRK-${inc.track_id}` : `INC-#${incidents.length - i}`);
                      const threat = getThreatClass(inc.threat_level);

                      return (
                        <tr
                          key={`${inc.timestamp}-${inc.track_id}-${i}`}
                          className={isRowSelected ? "selected" : ""}
                          onClick={() => setSelected(i)}
                        >
                          <td style={{ fontWeight: 600, color: "var(--text-primary)" }}>{incId}</td>
                          <td className="timestamp">
                            <div>{formatTime(inc.timestamp)}</div>
                            <small>{formatDate(inc.timestamp)}</small>
                          </td>
                          <td>
                            <div className="event-type" style={{ fontWeight: 600 }}>
                              {formatActivityLabel(inc.activity)}
                            </div>
                            <small style={{ fontSize: 10, color: "var(--text-muted)" }}>
                              {getActivityCategory(inc.activity)} • {inc.zone || "PUBLIC AREA"}
                            </small>
                          </td>
                          <td>
                            <span className={`risk-badge ${threat}`}>
                              {threat === "high" ? "▲ High Risk" : threat === "medium" ? "▲ Suspicious" : "▲ Low"}
                            </span>
                          </td>
                          <td>{inc.camera_id || "—"}</td>
                          <td>
                            {inc.confidence != null ? `${(inc.confidence * 100).toFixed(0)}%` : "—"}
                          </td>
                          <td>
                            {inc.evidence_path ? (
                              <img
                                className="snapshot-thumb"
                                src={getEvidenceUrl(inc.evidence_path.split(/[\\/]/).pop())}
                                alt="Evidence"
                                onError={(e) => {
                                  e.target.style.display = "none";
                                }}
                              />
                            ) : (
                              <span style={{ color: "var(--text-muted)", fontSize: 11 }}>—</span>
                            )}
                          </td>
                          <td>
                            <span className={`risk-badge ${inc.status === "RESOLVED" ? "low" : inc.status === "CRITICAL" ? "high" : "medium"}`}>
                              {inc.status || "PENDING"}
                            </span>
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

        {/* Right Column: Incident Details Panel */}
        <div className="incident-detail-panel">
          {selectedInc ? (
            <div className="card">
              <div className="detail-header">
                <h2>
                  <Icon name="alert" style={{ color: "var(--accent)" }} />
                  {selectedInc.alert_id || `TRK-${selectedInc.track_id}`}
                  <span className={`risk-badge ${getThreatClass(selectedInc.threat_level)}`}>
                    {selectedInc.threat_level || "INCIDENT"}
                  </span>
                </h2>
                <div className="nav-buttons">
                  <button
                    className="icon-btn"
                    onClick={() => setSelected(Math.max(0, selected - 1))}
                    disabled={selected === 0}
                  >
                    <Icon name="chevron-left" />
                  </button>
                  <button
                    className="icon-btn"
                    onClick={() => setSelected(Math.min(filtered.length - 1, selected + 1))}
                    disabled={selected === filtered.length - 1}
                  >
                    <Icon name="chevron-right" />
                  </button>
                  <button className="icon-btn" onClick={() => setSelected(null)}>
                    <Icon name="close" />
                  </button>
                </div>
              </div>

              {/* Real Snapshot Preview if Captured */}
              {selectedInc.evidence_path && (
                <div className="detail-video-area">
                  <img
                    src={getEvidenceUrl(selectedInc.evidence_path.split(/[\\/]/).pop())}
                    alt="Evidence Snapshot"
                    style={{ width: "100%", height: "100%", objectFit: "cover" }}
                    onError={(e) => {
                      e.target.style.display = "none";
                    }}
                  />
                  <span className="overlay-tag">
                    {selectedInc.camera_id} • {formatDate(selectedInc.timestamp)} {formatTime(selectedInc.timestamp)}
                  </span>
                </div>
              )}

              {/* Real Incident Metadata */}
              <div className="detail-section">
                <h3>
                  <Icon name="alert" className="icon-sm" />
                  Incident Details
                </h3>

                <div className="detail-row">
                  <span className="label">Alert ID</span>
                  <span className="value">{selectedInc.alert_id || "None (Track Level Event)"}</span>
                </div>

                <div className="detail-row">
                  <span className="label">Timestamp</span>
                  <span className="value">{selectedInc.timestamp}</span>
                </div>

                <div className="detail-row">
                  <span className="label">Activity</span>
                  <span className="value">{formatActivityLabel(selectedInc.activity)}</span>
                </div>

                <div className="detail-row">
                  <span className="label">Threat Level</span>
                  <span className={`value ${getThreatClass(selectedInc.threat_level) === "high" ? "red" : "amber"}`}>
                    {selectedInc.threat_level || "—"}
                  </span>
                </div>

                <div className="detail-row">
                  <span className="label">Threat Score</span>
                  <span className="value">{selectedInc.score ?? "—"}</span>
                </div>

                <div className="detail-row">
                  <span className="label">Track ID</span>
                  <span className="value">{selectedInc.track_id != null ? selectedInc.track_id : "—"}</span>
                </div>

                <div className="detail-row">
                  <span className="label">Camera ID</span>
                  <span className="value">{selectedInc.camera_id || "—"}</span>
                </div>

                <div className="detail-row">
                  <span className="label">Confidence</span>
                  <span className="value">
                    {selectedInc.confidence != null ? `${(selectedInc.confidence * 100).toFixed(1)}%` : "—"}
                  </span>
                </div>

                <div className="detail-row">
                  <span className="label">Zone</span>
                  <span className="value">{selectedInc.zone || "PUBLIC AREA"}</span>
                </div>

                <div className="detail-row">
                  <span className="label">Status</span>
                  <span className={`value ${selectedInc.status === "RESOLVED" ? "green" : selectedInc.status === "CRITICAL" ? "red" : "amber"}`}>
                    {selectedInc.status || "PENDING"}
                  </span>
                </div>
              </div>

              {/* Explainable Evidence (XAI) */}
              {selectedInc.reasons && selectedInc.reasons.length > 0 && (
                <div className="detail-section">
                  <h3>
                    <Icon name="check" className="icon-sm" />
                    Explainable Evidence (XAI)
                  </h3>
                  <ul className="evidence-bullet-list">
                    {selectedInc.reasons.map((r, idx) => (
                      <li key={idx} className="evidence-bullet-item">
                        • {r}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {/* Security Narrative Sequencer (V2 USP #4) */}
              {selectedInc.narrative && (
                <div className="detail-section narrative-section">
                  <h3>
                    <span style={{ fontSize: 13, marginRight: 4 }}>🛡️</span>
                    Security Narrative Sequencer
                  </h3>
                  <div className="narrative-banner">
                    <div className="narrative-badge">
                      <span>{selectedInc.narrative.title}</span>
                      <span className="narrative-conf">
                        {Math.round((selectedInc.narrative.confidence || 0.9) * 100)}% Conf
                      </span>
                    </div>
                    <p className="narrative-summary">{selectedInc.narrative.executive_summary}</p>
                  </div>

                  {selectedInc.narrative.timeline && selectedInc.narrative.timeline.length > 0 && (
                    <div className="narrative-timeline-stepper">
                      {selectedInc.narrative.timeline.map((stage, idx) => (
                        <div key={idx} className="timeline-step-item">
                          <div className="step-circle">{idx + 1}</div>
                          <div className="step-content">
                            <div className="step-top">
                              <span className="step-act">{stage.activity}</span>
                              <span className="step-time">
                                t={stage.start_time}s - {stage.end_time}s
                              </span>
                            </div>
                            <span className="step-zone">
                              {stage.zone} ({stage.duration}s)
                            </span>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}

              {/* Real Status Action Buttons */}
              <div className="detail-actions">
                {selectedInc.status !== "CRITICAL" && (
                  <button
                    className="btn-primary"
                    style={{ flex: 1, justifyContent: "center" }}
                    onClick={() => handleStatusChange(selected, "CRITICAL")}
                  >
                    Mark as Critical
                  </button>
                )}
                {selectedInc.status !== "RESOLVED" && (
                  <button
                    className="btn-secondary"
                    style={{ flex: 1, justifyContent: "center" }}
                    onClick={() => handleStatusChange(selected, "RESOLVED")}
                  >
                    Mark as Resolved
                  </button>
                )}
                {selectedInc.evidence_path && (
                  <a
                    className="btn-secondary"
                    href={getEvidenceUrl(selectedInc.evidence_path.split(/[\\/]/).pop())}
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    <Icon name="download" className="icon-sm" />
                    Download
                  </a>
                )}
                <a
                  className="btn-secondary"
                  href={getDossierUrl(selectedInc.alert_id || selectedInc.track_id)}
                  target="_blank"
                  rel="noopener noreferrer"
                  title="Open Forensic Cyber-Defense Dossier for Incident Audit & Export"
                  style={{ textDecoration: "none" }}
                >
                  <Icon name="shield" className="icon-sm" />
                  Forensic Dossier
                </a>
              </div>
            </div>
          ) : (
            <div className="card">
              <div className="empty-state" style={{ padding: "60px 20px" }}>
                <Icon name="alert" className="icon-xl" style={{ opacity: 0.3, marginBottom: 12 }} />
                <p>Select an incident from the table to view details</p>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
