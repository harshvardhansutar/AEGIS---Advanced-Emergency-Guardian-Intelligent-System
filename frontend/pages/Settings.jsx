import { useState, useEffect } from "react";
import Icon from "../components/Icon";
import { getApiHealth, getSystemStatus, getCameras, getSettings, saveSettings } from "../src/api";

export default function Settings() {
  const [activeTab, setActiveTab] = useState("general");
  const [apiOnline, setApiOnline] = useState(false);
  const [systemStatus, setSystemStatus] = useState(null);
  const [savedNotice, setSavedNotice] = useState(false);
  const [cameras, setCameras] = useState([]);

  // Settings state stored in localStorage
  const [settings, setSettings] = useState(() => {
    const saved = localStorage.getItem("aegis_settings");
    if (saved) {
      try {
        return JSON.parse(saved);
      } catch {
        /* fallback */
      }
    }
    return {
      modelWeights: "yolov8n-pose.pt",
      objectModelWeights: "yolov8n.pt",
      customModelWeights: "models/aegis_custom.pt",
      confidenceThreshold: 0.28,
      objectConfidenceThreshold: 0.16,
      nmsThreshold: 0.5,
      loiteringTime: 10,
      unattendedBagTime: 5,
      frameSkip: 0,
      apiUrl: "http://127.0.0.1:8000",
      redisHost: "localhost",
      redisPort: 6379,
      soundAlerts: false,
      retentionDays: 30,
      webhookUrl: "",
    };
  });

  useEffect(() => {
    async function check() {
      const ok = await getApiHealth();
      setApiOnline(ok);
      const [st, cams, srvCfg] = await Promise.all([
        getSystemStatus().catch(() => null),
        getCameras().catch(() => []),
        getSettings().catch(() => null),
      ]);
      if (st) setSystemStatus(st);
      if (Array.isArray(cams)) setCameras(cams);
      if (srvCfg) {
        setSettings((prev) => ({
          ...prev,
          modelWeights: srvCfg.model_weights ?? prev.modelWeights,
          objectModelWeights: srvCfg.object_model_weights ?? prev.objectModelWeights,
          customModelWeights: srvCfg.custom_model_weights ?? prev.customModelWeights,
          confidenceThreshold: srvCfg.person_confidence ?? prev.confidenceThreshold,
          objectConfidenceThreshold: srvCfg.object_confidence ?? prev.objectConfidenceThreshold,
          nmsThreshold: srvCfg.nms_threshold ?? prev.nmsThreshold,
          loiteringTime: srvCfg.loitering_time ?? prev.loiteringTime,
          unattendedBagTime: srvCfg.unattended_bag_time ?? prev.unattendedBagTime,
          frameSkip: srvCfg.frame_skip ?? prev.frameSkip,
          soundAlerts: srvCfg.sound_alerts ?? prev.soundAlerts,
          retentionDays: srvCfg.retention_days ?? prev.retentionDays,
          webhookUrl: srvCfg.webhook_url ?? prev.webhookUrl,
        }));
      }
    }
    check();
  }, []);

  const handleSave = async () => {
    localStorage.setItem("aegis_settings", JSON.stringify(settings));
    try {
      await saveSettings({
        model_weights: settings.modelWeights,
        object_model_weights: settings.objectModelWeights,
        custom_model_weights: settings.customModelWeights || "models/aegis_custom.pt",
        person_confidence: Number(settings.confidenceThreshold),
        object_confidence: Number(settings.objectConfidenceThreshold ?? 0.16),
        nms_threshold: Number(settings.nmsThreshold),
        loitering_time: Number(settings.loiteringTime ?? 10),
        unattended_bag_time: Number(settings.unattendedBagTime ?? 5),
        frame_skip: Number(settings.frameSkip ?? 0),
        sound_alerts: Boolean(settings.soundAlerts),
        retention_days: Number(settings.retentionDays ?? 30),
        webhook_url: settings.webhookUrl || "",
      });
    } catch {
      /* saved locally if backend offline */
    }
    setSavedNotice(true);
    setTimeout(() => setSavedNotice(false), 3000);
  };

  const updateSetting = (key, val) => {
    setSettings((prev) => ({ ...prev, [key]: val }));
  };

  return (
    <div className="dashboard-page" style={{ maxWidth: 1000 }}>
      <div className="page-heading">
        <div>
          <h1>System Settings</h1>
          <p>Configure detection model parameters, camera channels, and event bus integrations.</p>
        </div>
        <div style={{ display: "flex", gap: 10, alignItems: "center" }}>
          {savedNotice && (
            <span style={{ fontSize: 12, color: "var(--green)", fontWeight: 600 }}>
              ✓ Settings saved
            </span>
          )}
          <button className="btn-primary" onClick={handleSave}>
            Save Changes
          </button>
        </div>
      </div>

      {/* Tabs */}
      <div
        style={{
          display: "flex",
          gap: 6,
          borderBottom: "1px solid var(--border)",
          marginBottom: 20,
        }}
      >
        {[
          { id: "general", label: "Model & Inference", icon: "cpu" },
          { id: "cameras", label: "Cameras", icon: "video" },
          { id: "backend", label: "Event Bus & Backend", icon: "database" },
          { id: "alerts", label: "Alerts & Retention", icon: "alert" },
        ].map((tab) => (
          <button
            key={tab.id}
            onClick={() => setActiveTab(tab.id)}
            style={{
              padding: "10px 16px",
              background: "transparent",
              border: 0,
              borderBottom: activeTab === tab.id ? "2px solid var(--accent)" : "2px solid transparent",
              color: activeTab === tab.id ? "var(--text-primary)" : "var(--text-secondary)",
              fontWeight: 600,
              fontSize: 13,
              cursor: "pointer",
              display: "flex",
              alignItems: "center",
              gap: 8,
            }}
          >
            <Icon name={tab.icon} className="icon-sm" />
            {tab.label}
          </button>
        ))}
      </div>

      {/* Tab 1: General & Model */}
      {activeTab === "general" && (
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16 }}>
          <div className="card">
            <div className="card-header">
              <h2>
                <Icon name="cpu" />
                Detection Model Configuration
              </h2>
            </div>
            <div className="card-body">
              <div className="form-group">
                <label>Pose Model Weights</label>
                <input
                  type="text"
                  value={settings.modelWeights}
                  onChange={(e) => updateSetting("modelWeights", e.target.value)}
                />
              </div>

              <div className="form-group">
                <label>Object / Bag / Weapon Model</label>
                <input
                  type="text"
                  value={settings.objectModelWeights || "yolov8n.pt"}
                  onChange={(e) => updateSetting("objectModelWeights", e.target.value)}
                />
              </div>

              <div className="form-group">
                <label>Custom Security Weights (Colab Path A)</label>
                <input
                  type="text"
                  value={settings.customModelWeights || "models/aegis_custom.pt"}
                  onChange={(e) => updateSetting("customModelWeights", e.target.value)}
                />
              </div>

              <div className="form-group">
                <div style={{ display: "flex", justifyContent: "space-between" }}>
                  <label>Person Confidence Threshold</label>
                  <span style={{ fontSize: 11, color: "var(--text-muted)" }}>{settings.confidenceThreshold}</span>
                </div>
                <input
                  type="range"
                  min="0.15"
                  max="0.90"
                  step="0.05"
                  value={settings.confidenceThreshold}
                  onChange={(e) => updateSetting("confidenceThreshold", Number(e.target.value))}
                />
              </div>

              <div className="form-group">
                <div style={{ display: "flex", justifyContent: "space-between" }}>
                  <label>Bag / Object Confidence Threshold</label>
                  <span style={{ fontSize: 11, color: "var(--text-muted)" }}>{settings.objectConfidenceThreshold ?? 0.16}</span>
                </div>
                <input
                  type="range"
                  min="0.10"
                  max="0.70"
                  step="0.02"
                  value={settings.objectConfidenceThreshold ?? 0.16}
                  onChange={(e) => updateSetting("objectConfidenceThreshold", Number(e.target.value))}
                />
              </div>

              <div className="form-group">
                <div style={{ display: "flex", justifyContent: "space-between" }}>
                  <label>Abandoned Bag Timer (sec)</label>
                  <span style={{ fontSize: 11, color: "var(--text-muted)" }}>{settings.unattendedBagTime ?? 5}s</span>
                </div>
                <input
                  type="range"
                  min="2"
                  max="30"
                  step="1"
                  value={settings.unattendedBagTime ?? 5}
                  onChange={(e) => updateSetting("unattendedBagTime", Number(e.target.value))}
                />
              </div>

              <div className="form-group">
                <div style={{ display: "flex", justifyContent: "space-between" }}>
                  <label>NMS IoU Threshold</label>
                  <span style={{ fontSize: 11, color: "var(--text-muted)" }}>{settings.nmsThreshold}</span>
                </div>
                <input
                  type="range"
                  min="0.2"
                  max="0.8"
                  step="0.05"
                  value={settings.nmsThreshold}
                  onChange={(e) => updateSetting("nmsThreshold", Number(e.target.value))}
                />
              </div>
            </div>
          </div>

          <div className="card">
            <div className="card-header">
              <h2>
                <Icon name="chart" />
                Backend Status
              </h2>
              <span className={`risk-badge ${apiOnline ? "low" : "high"}`}>
                {apiOnline ? "CONNECTED" : "OFFLINE"}
              </span>
            </div>
            <div className="card-body">
              <div style={{ display: "grid", gap: 12 }}>
                <div className="status-row" style={{ padding: "8px 0" }}>
                  <span className="name">FastAPI Service</span>
                  <span className="value">{apiOnline ? "Active" : "Disconnected"}</span>
                </div>
                <div className="status-row" style={{ padding: "8px 0" }}>
                  <span className="name">Weights File</span>
                  <span className="value">{settings.modelWeights}</span>
                </div>
                <div className="status-row" style={{ padding: "8px 0" }}>
                  <span className="name">Evidence Directory</span>
                  <span className="value">evidence/</span>
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Tab 2: Cameras */}
      {activeTab === "cameras" && (
        <div className="card">
          <div className="card-header">
            <h2>
              <Icon name="video" />
              Active Cameras
            </h2>
          </div>
          <div className="card-body">
            {cameras.length === 0 ? (
              <div className="empty-state">No cameras currently detected</div>
            ) : (
              <table className="events-table">
                <thead>
                  <tr>
                    <th>Camera ID</th>
                    <th>Name</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {cameras.map((c) => (
                    <tr key={c.id}>
                      <td style={{ fontWeight: 600 }}>{c.id}</td>
                      <td>{c.name}</td>
                      <td>
                        <span className="risk-badge low">Active</span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </div>
      )}

      {/* Tab 3: Backend & Redis */}
      {activeTab === "backend" && (
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16 }}>
          <div className="card">
            <div className="card-header">
              <h2>
                <Icon name="database" />
                Event Bus Configuration
              </h2>
            </div>
            <div className="card-body">
              <div className="form-group">
                <label>Redis Host</label>
                <input
                  type="text"
                  value={settings.redisHost}
                  onChange={(e) => updateSetting("redisHost", e.target.value)}
                />
              </div>

              <div className="form-group">
                <label>Redis Port</label>
                <input
                  type="number"
                  value={settings.redisPort}
                  onChange={(e) => updateSetting("redisPort", Number(e.target.value))}
                />
              </div>

              <div className="form-group">
                <label>FastAPI Backend URL</label>
                <input
                  type="text"
                  value={settings.apiUrl}
                  onChange={(e) => updateSetting("apiUrl", e.target.value)}
                />
              </div>
            </div>
          </div>

          <div className="card">
            <div className="card-header">
              <h2>
                <Icon name="cpu" />
                Subsystem Connectivity
              </h2>
            </div>
            <div className="card-body">
              {systemStatus ? (
                Object.entries(systemStatus).map(([name, val]) => (
                  <div className="status-row" key={name} style={{ padding: "8px 0" }}>
                    <span className="name">{name}</span>
                    <span className="value">{val}</span>
                  </div>
                ))
              ) : (
                <div style={{ color: "var(--text-muted)", fontSize: 12 }}>Loading status...</div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Tab 4: Alerts & Retention */}
      {activeTab === "alerts" && (
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16 }}>
          <div className="card">
            <div className="card-header">
              <h2>
                <Icon name="alert" />
                Alert Notifications
              </h2>
            </div>
            <div className="card-body">
              <label style={{ display: "flex", alignItems: "center", gap: 10, cursor: "pointer", marginBottom: 16 }}>
                <input
                  type="checkbox"
                  checked={settings.soundAlerts}
                  onChange={(e) => updateSetting("soundAlerts", e.target.checked)}
                  style={{ accentColor: "var(--accent)" }}
                />
                <div>
                  <div style={{ fontWeight: 600, fontSize: 13 }}>Sound Alert on High Risk Events</div>
                  <div style={{ fontSize: 11, color: "var(--text-muted)" }}>
                    Play audible chime when a new high-risk incident is pushed over WebSocket
                  </div>
                </div>
              </label>

              <div className="form-group">
                <label>Alert Webhook URL (Optional)</label>
                <input
                  type="text"
                  placeholder="https://..."
                  value={settings.webhookUrl}
                  onChange={(e) => updateSetting("webhookUrl", e.target.value)}
                />
              </div>
            </div>
          </div>

          <div className="card">
            <div className="card-header">
              <h2>
                <Icon name="clock" />
                Storage Retention
              </h2>
            </div>
            <div className="card-body">
              <div className="form-group">
                <label>Evidence Retention Period (Days)</label>
                <select
                  value={settings.retentionDays}
                  onChange={(e) => updateSetting("retentionDays", Number(e.target.value))}
                >
                  <option value={7}>7 Days</option>
                  <option value={14}>14 Days</option>
                  <option value={30}>30 Days</option>
                  <option value={90}>90 Days</option>
                </select>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
