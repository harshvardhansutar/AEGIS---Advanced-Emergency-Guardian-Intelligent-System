import { useState, useEffect } from "react";
import Icon from "../components/Icon";
import { getStats, getIncidents, getSystemStatus } from "../src/api";
import {
  formatActivityLabel,
  getActivityCategory,
  getCategoryLabel,
} from "../src/classificationMeta";

export default function Analytics() {
  const [stats, setStats] = useState(null);
  const [incidents, setIncidents] = useState([]);
  const [system, setSystem] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    async function load() {
      try {
        const [statsData, incData, sysData] = await Promise.all([
          getStats().catch(() => null),
          getIncidents().catch(() => ({ incidents: [] })),
          getSystemStatus().catch(() => null),
        ]);
        if (statsData) setStats(statsData);
        if (incData?.incidents) setIncidents(incData.incidents);
        if (sysData) setSystem(sysData);
      } catch (err) {
        console.error("Failed to load analytics:", err);
      } finally {
        setLoading(false);
      }
    }
    load();
  }, []);

  const total = stats?.total_incidents ?? incidents.length;
  const highRisk = stats?.high_risk ?? incidents.filter((i) => i.threat_level?.includes("HIGH")).length;
  const suspicious = stats?.suspicious ?? incidents.filter((i) => i.threat_level?.includes("SUSPICIOUS")).length;
  const resolved = stats?.resolved ?? incidents.filter((i) => i.status === "RESOLVED").length;
  const people = stats?.total_people ?? 0;

  // Real activities breakdown from API (sorted descending)
  const activities = stats?.activities || {};
  const sortedActivities = Object.entries(activities).sort((a, b) => b[1] - a[1]);
  const maxActivityCount = Math.max(...Object.values(activities), 1);

  // Category breakdown (sorted descending)
  const categoryCounts = {};
  for (const [act, count] of sortedActivities) {
    const cat = getActivityCategory(act);
    categoryCounts[cat] = (categoryCounts[cat] || 0) + count;
  }
  const sortedCategories = Object.entries(categoryCounts).sort((a, b) => b[1] - a[1]);

  // Group real incidents by camera
  const cameraCounts = {};
  for (const inc of incidents) {
    const cam = inc.camera_id || "Unspecified";
    cameraCounts[cam] = (cameraCounts[cam] || 0) + 1;
  }

  // Calculate real average confidence
  const confidences = incidents.map((i) => i.confidence).filter((c) => typeof c === "number");
  const avgConfidence = confidences.length > 0
    ? (confidences.reduce((a, b) => a + b, 0) / confidences.length * 100).toFixed(1)
    : "—";

  if (loading) {
    return (
      <div className="loading">
        <div className="spinner" />
        Loading surveillance analytics...
      </div>
    );
  }

  return (
    <div className="analytics-page">
      <div className="page-heading">
        <div>
          <h1>Surveillance Analytics & Intelligence</h1>
          <p>Real-time statistical breakdown of recorded threats, track events, and subsystem activity.</p>
        </div>
      </div>

      {/* Real Metric Cards */}
      <div className="metric-grid">
        <div className="metric-card">
          <div className="metric-icon-wrap red">
            <Icon name="warning" className="icon-lg" />
          </div>
          <div className="metric-info">
            <small>Total Incidents</small>
            <strong>{total}</strong>
          </div>
        </div>

        <div className="metric-card">
          <div className="metric-icon-wrap red">
            <Icon name="target" className="icon-lg" />
          </div>
          <div className="metric-info">
            <small>High Risk Events</small>
            <strong>{highRisk}</strong>
          </div>
        </div>

        <div className="metric-card">
          <div className="metric-icon-wrap amber">
            <Icon name="running" className="icon-lg" />
          </div>
          <div className="metric-info">
            <small>Suspicious Activity</small>
            <strong>{suspicious}</strong>
          </div>
        </div>

        <div className="metric-card">
          <div className="metric-icon-wrap blue">
            <Icon name="people" className="icon-lg" />
          </div>
          <div className="metric-info">
            <small>Unique People Tracked</small>
            <strong>{people}</strong>
          </div>
        </div>
      </div>

      {/* Analytics Grid */}
      <div className="analytics-grid" style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16 }}>
        {/* Real Activity Distribution Chart */}
        <div className="card">
          <div className="card-header">
            <h2>
              <Icon name="chart" />
              Activity Classification Distribution
            </h2>
          </div>
          <div className="card-body">
            {sortedActivities.length === 0 ? (
              <div className="empty-state">No activities recorded yet</div>
            ) : (
              <div className="bar-chart" style={{ height: 160, alignItems: "flex-end", display: "flex", gap: 14, overflowX: "auto" }}>
                {sortedActivities.slice(0, 8).map(([act, count]) => {
                  const pct = Math.round((count / maxActivityCount) * 100);
                  const cat = getActivityCategory(act);
                  const colorClass = ["HAZARD", "ACCIDENT", "VIOLENCE", "WEAPON", "THEFT", "MEDICAL"].includes(cat)
                    ? "red"
                    : cat === "TRESPASS"
                    ? "blue"
                    : "amber";
                  return (
                    <div className="bar-group" key={act} style={{ flex: 1, minWidth: 56, display: "flex", flexDirection: "column", alignItems: "center", gap: 6 }}>
                      <span style={{ fontSize: 11, fontWeight: 600 }}>{count}</span>
                      <div
                        className={`bar ${colorClass}`}
                        style={{
                          height: `${pct}%`,
                          width: "100%",
                          maxWidth: 48,
                          borderRadius: "4px 4px 0 0",
                          transition: "height 0.4s ease",
                        }}
                      />
                      <span className="bar-label" style={{ fontSize: 10, color: "var(--text-muted)", textAlign: "center" }}>
                        {formatActivityLabel(act)}
                      </span>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>

        {/* Real Threat Level Breakdown */}
        <div className="card">
          <div className="card-header">
            <h2>
              <Icon name="alert" />
              Threat Severity Distribution
            </h2>
          </div>
          <div className="card-body">
            <div style={{ display: "grid", gap: 14, paddingTop: 10 }}>
              <div>
                <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12, marginBottom: 5 }}>
                  <span style={{ color: "var(--accent)", fontWeight: 600 }}>High Risk Threats</span>
                  <span>{highRisk} ({total > 0 ? Math.round((highRisk / total) * 100) : 0}%)</span>
                </div>
                <div style={{ height: 8, background: "rgba(255,255,255,0.05)", borderRadius: 4, overflow: "hidden" }}>
                  <div style={{ width: `${total > 0 ? (highRisk / total) * 100 : 0}%`, height: "100%", background: "var(--accent)", borderRadius: 4 }} />
                </div>
              </div>

              <div>
                <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12, marginBottom: 5 }}>
                  <span style={{ color: "var(--amber)", fontWeight: 600 }}>Suspicious Behavior</span>
                  <span>{suspicious} ({total > 0 ? Math.round((suspicious / total) * 100) : 0}%)</span>
                </div>
                <div style={{ height: 8, background: "rgba(255,255,255,0.05)", borderRadius: 4, overflow: "hidden" }}>
                  <div style={{ width: `${total > 0 ? (suspicious / total) * 100 : 0}%`, height: "100%", background: "var(--amber)", borderRadius: 4 }} />
                </div>
              </div>

              <div>
                <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12, marginBottom: 5 }}>
                  <span style={{ color: "var(--green)", fontWeight: 600 }}>Resolved Incidents</span>
                  <span>{resolved} ({total > 0 ? Math.round((resolved / total) * 100) : 0}%)</span>
                </div>
                <div style={{ height: 8, background: "rgba(255,255,255,0.05)", borderRadius: 4, overflow: "hidden" }}>
                  <div style={{ width: `${total > 0 ? (resolved / total) * 100 : 0}%`, height: "100%", background: "var(--green)", borderRadius: 4 }} />
                </div>
              </div>
            </div>
          </div>
        </div>

        {/* Real Camera Feed Index */}
        <div className="card">
          <div className="card-header">
            <h2>
              <Icon name="video" />
              Incidents Per Camera
            </h2>
          </div>
          <div className="card-body">
            <div style={{ display: "grid", gap: 10 }}>
              {Object.keys(cameraCounts).length === 0 ? (
                <div className="empty-state">No camera data recorded</div>
              ) : (
                Object.entries(cameraCounts).sort((a, b) => b[1] - a[1]).map(([cam, cnt]) => (
                  <div key={cam} style={{ display: "flex", alignItems: "center", gap: 12, padding: "8px 0", borderBottom: "1px solid var(--border)" }}>
                    <span style={{ fontWeight: 600, fontSize: 12, width: 80 }}>{cam}</span>
                    <div style={{ flex: 1, height: 6, background: "rgba(255,255,255,0.05)", borderRadius: 3, overflow: "hidden" }}>
                      <div style={{ width: `${total > 0 ? (cnt / total) * 100 : 0}%`, height: "100%", background: "var(--accent)" }} />
                    </div>
                    <span style={{ fontSize: 12, fontWeight: 600, width: 50, textAlign: "right" }}>{cnt}</span>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>

        {/* Real System Diagnostics from API */}
        <div className="card">
          <div className="card-header">
            <h2>
              <Icon name="cpu" />
              Real Subsystem Health
            </h2>
          </div>
          <div className="card-body">
            <div style={{ display: "grid", gap: 12 }}>
              <div className="status-row" style={{ padding: "8px 0" }}>
                <span className="name">Mean Detection Confidence</span>
                <span className="value">{avgConfidence !== "—" ? `${avgConfidence}%` : "—"}</span>
              </div>
              {system &&
                Object.entries(system).map(([k, v]) => (
                  <div className="status-row" key={k} style={{ padding: "8px 0" }}>
                    <span className="name">{k}</span>
                    <span className="value">{v}</span>
                  </div>
                ))}
              {sortedCategories.length > 0 && (
                <div style={{ marginTop: 10, paddingTop: 10, borderTop: "1px solid var(--border)" }}>
                  <div style={{ fontSize: 11, fontWeight: 600, color: "var(--text-muted)", marginBottom: 8 }}>
                    SORTED THREAT CATEGORIES
                  </div>
                  <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                    {sortedCategories.map(([cat, cnt]) => (
                      <span key={cat} className="badge badge-subtle">
                        {getCategoryLabel(cat)}: <b>{cnt}</b>
                      </span>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
