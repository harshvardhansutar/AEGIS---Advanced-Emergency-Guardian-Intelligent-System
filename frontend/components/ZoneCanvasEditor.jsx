import { useState, useEffect, useRef, useCallback } from "react";
import Icon from "./Icon";
import {
  getZones,
  saveZone,
  deleteZone,
  getTripwires,
  saveTripwire,
  deleteTripwire,
  resetZonesToDefault,
  clearAllZones,
} from "../src/api";

const ZONE_COLORS = {
  RESTRICTED: {
    stroke: "#ef4444",
    fill: "rgba(239, 68, 68, 0.28)",
    label: "Restricted",
    badge: "badge-danger",
    desc: "Intrusion alerted when dwell time exceeds limit",
  },
  DANGER: {
    stroke: "#a855f7",
    fill: "rgba(168, 85, 247, 0.32)",
    label: "Danger / Breach",
    badge: "badge-purple",
    desc: "Immediate perimeter breach alert upon contact",
  },
  ENTRY_EXIT: {
    stroke: "#eab308",
    fill: "rgba(234, 179, 8, 0.26)",
    label: "Entry / Exit",
    badge: "badge-warning",
    desc: "Monitors transit direction and gateway access",
  },
  PUBLIC: {
    stroke: "#22c55e",
    fill: "rgba(34, 197, 94, 0.16)",
    label: "Public / Safe",
    badge: "badge-success",
    desc: "Standard zone, normal activities ignored",
  },
};

const TRIPWIRE_COLOR = "#06b6d4";

export default function ZoneCanvasEditor({
  cameraId = "CAM_01",
  onClose,
  onSaved,
  backgroundFeedUrl,
}) {
  const [zones, setZones] = useState([]);
  const [tripwires, setTripwires] = useState([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState("");

  // Editor modes: "VIEW" | "DRAW_POLYGON" | "DRAW_TRIPWIRE"
  const [mode, setMode] = useState("VIEW");
  const [activeZoneType, setActiveZoneType] = useState("RESTRICTED");
  const [tripwireDirection, setTripwireDirection] = useState("FORWARD");
  const [dwellThreshold, setDwellThreshold] = useState(2.0);
  const [newZoneName, setNewZoneName] = useState("");

  // Active in-progress drawing points
  const [polyPoints, setPolyPoints] = useState([]);
  const [wireStart, setWireStart] = useState(null);
  const [mouseCoord, setMouseCoord] = useState(null);
  const [selectedItem, setSelectedItem] = useState(null);

  const svgRef = useRef(null);
  const imgRef = useRef(null);
  const [viewBoxDim, setViewBoxDim] = useState({ w: 640, h: 480 });

  // Load existing zones & tripwires
  const loadData = useCallback(async () => {
    setLoading(true);
    try {
      const [zRes, tRes] = await Promise.all([
        getZones(cameraId).catch(() => ({ zones: [] })),
        getTripwires(cameraId).catch(() => ({ tripwires: [] })),
      ]);
      setZones(zRes.zones || []);
      setTripwires(tRes.tripwires || []);
    } catch {
      setFeedback("Failed to load zones");
    } finally {
      setLoading(false);
    }
  }, [cameraId]);

  useEffect(() => {
    let active = true;
    Promise.all([
      getZones(cameraId).catch(() => ({ zones: [] })),
      getTripwires(cameraId).catch(() => ({ tripwires: [] })),
    ])
      .then(([zRes, tRes]) => {
        if (!active) return;
        setZones(zRes.zones || []);
        setTripwires(tRes.tripwires || []);
      })
      .catch(() => {
        if (active) setFeedback("Failed to load zones");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [cameraId]);

  // Adjust SVG viewBox when background image loads
  const handleImageLoad = (e) => {
    const nw = e.target.naturalWidth || 640;
    const nh = e.target.naturalHeight || 480;
    if (nw > 0 && nh > 0) {
      setViewBoxDim({ w: nw, h: nh });
    }
  };

  // Convert mouse event to SVG coordinate space
  const getSvgCoordinates = (e) => {
    const svg = svgRef.current;
    if (!svg) return null;
    const pt = svg.createSVGPoint();
    pt.x = e.clientX;
    pt.y = e.clientY;
    const ctm = svg.getScreenCTM();
    if (!ctm) return null;
    const svgP = pt.matrixTransform(ctm.inverse());
    return {
      x: Math.round(Math.max(0, Math.min(viewBoxDim.w, svgP.x))),
      y: Math.round(Math.max(0, Math.min(viewBoxDim.h, svgP.y))),
    };
  };

  // Mouse move inside canvas for rubberband line preview
  const handleMouseMove = (e) => {
    const p = getSvgCoordinates(e);
    if (p) setMouseCoord([p.x, p.y]);
  };

  // Canvas click handler
  const handleCanvasClick = (e) => {
    const p = getSvgCoordinates(e);
    if (!p) return;

    if (mode === "DRAW_POLYGON") {
      // Check if clicking near starting point to close polygon
      if (polyPoints.length >= 3) {
        const [x0, y0] = polyPoints[0];
        const dist = Math.hypot(p.x - x0, p.y - y0);
        if (dist < 22) {
          finishPolygon();
          return;
        }
      }
      setPolyPoints((prev) => [...prev, [p.x, p.y]]);
    } else if (mode === "DRAW_TRIPWIRE") {
      if (!wireStart) {
        setWireStart([p.x, p.y]);
      } else {
        finishTripwire(wireStart, [p.x, p.y]);
      }
    }
  };

  // Finish polygon creation
  const finishPolygon = async () => {
    if (polyPoints.length < 3) return;
    setSaving(true);
    const zId = `zone_${Date.now().toString(36)}`;
    const zName = newZoneName.trim() || `${activeZoneType} Zone ${zones.length + 1}`;

    const newZone = {
      zone_id: zId,
      name: zName,
      zone_type: activeZoneType,
      polygon: polyPoints,
      camera_id: cameraId,
      dwell_threshold: Number(dwellThreshold) || 2.0,
    };

    try {
      await saveZone(newZone);
      setFeedback(`Zone "${zName}" created successfully!`);
      setPolyPoints([]);
      setNewZoneName("");
      setMode("VIEW");
      await loadData();
      if (onSaved) onSaved();
    } catch (err) {
      setFeedback(`Failed to save zone: ${err.message}`);
    } finally {
      setSaving(false);
    }
  };

  // Finish tripwire creation
  const finishTripwire = async (startPt, endPt) => {
    setSaving(true);
    const wireId = `wire_${Date.now().toString(36)}`;
    const wireName = newZoneName.trim() || `Tripwire ${tripwires.length + 1}`;

    const newWire = {
      tripwire_id: wireId,
      name: wireName,
      start_point: startPt,
      end_point: endPt,
      camera_id: cameraId,
      direction: tripwireDirection,
      threat_level: "HIGH RISK",
    };

    try {
      await saveTripwire(newWire);
      setFeedback(`Tripwire "${wireName}" created successfully!`);
      setWireStart(null);
      setNewZoneName("");
      setMode("VIEW");
      await loadData();
      if (onSaved) onSaved();
    } catch (err) {
      setFeedback(`Failed to save tripwire: ${err.message}`);
    } finally {
      setSaving(false);
    }
  };

  // Undo last point
  const handleUndoPoint = () => {
    if (polyPoints.length > 0) {
      setPolyPoints((prev) => prev.slice(0, -1));
    } else if (wireStart) {
      setWireStart(null);
    }
  };

  // Cancel in-progress drawing
  const handleCancelDrawing = () => {
    setPolyPoints([]);
    setWireStart(null);
    setMode("VIEW");
  };

  // Delete an existing zone
  const handleDeleteZone = async (zId) => {
    try {
      await deleteZone(zId);
      setFeedback("Zone removed");
      setSelectedItem(null);
      await loadData();
      if (onSaved) onSaved();
    } catch (err) {
      setFeedback(`Error: ${err.message}`);
    }
  };

  // Delete an existing tripwire
  const handleDeleteTripwire = async (wireId) => {
    try {
      await deleteTripwire(wireId);
      setFeedback("Tripwire removed");
      setSelectedItem(null);
      await loadData();
      if (onSaved) onSaved();
    } catch (err) {
      setFeedback(`Error: ${err.message}`);
    }
  };

  // Reset to factory defaults
  const handleResetDefaults = async () => {
    if (!window.confirm("Reset all zones to demo security defaults?")) return;
    setSaving(true);
    try {
      await resetZonesToDefault(cameraId);
      setFeedback("Loaded default security zones!");
      await loadData();
      if (onSaved) onSaved();
    } catch (err) {
      setFeedback(`Error: ${err.message}`);
    } finally {
      setSaving(false);
    }
  };

  // Clear all zones & tripwires
  const handleClearAllZones = async () => {
    if (!window.confirm("Remove all polygon zones and tripwires?")) return;
    setSaving(true);
    try {
      await clearAllZones();
      setSelectedItem(null);
      setFeedback("All zones cleared");
      await loadData();
      if (onSaved) onSaved();
    } catch (err) {
      setFeedback(`Error: ${err.message}`);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="zone-editor-overlay">
      <div className="zone-editor-modal">
        {/* Header */}
        <div className="zone-editor-header">
          <div className="zone-editor-title">
            <span className="title-icon">📐</span>
            <div>
              <h3>Spatial Intelligence Zone & Tripwire Editor</h3>
              <p>
                Define operator boundary polygons and directional tripwires for{" "}
                <span className="tag-accent">{cameraId}</span>.
              </p>
            </div>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            {feedback && <span className="zone-feedback-chip">{feedback}</span>}
            <button className="btn-close" onClick={onClose} title="Close Editor">
              ✕
            </button>
          </div>
        </div>

        {/* Toolbar */}
        <div className="zone-editor-toolbar">
          <div className="toolbar-group">
            <span className="toolbar-label">DRAW MODE:</span>
            <button
              className={`tool-btn ${mode === "VIEW" ? "active" : ""}`}
              onClick={handleCancelDrawing}
            >
              <Icon name="check" className="icon-sm" /> View / Select
            </button>
            <button
              className={`tool-btn ${mode === "DRAW_POLYGON" ? "active" : ""}`}
              onClick={() => {
                setWireStart(null);
                setPolyPoints([]);
                setMode("DRAW_POLYGON");
              }}
            >
              ⬡ Draw Polygon
            </button>
            <button
              className={`tool-btn ${mode === "DRAW_TRIPWIRE" ? "active" : ""}`}
              onClick={() => {
                setPolyPoints([]);
                setWireStart(null);
                setMode("DRAW_TRIPWIRE");
              }}
            >
              ⚡ Virtual Tripwire
            </button>
          </div>

          {mode === "DRAW_POLYGON" && (
            <div className="toolbar-group">
              <span className="toolbar-label">ZONE TYPE:</span>
              {Object.entries(ZONE_COLORS).map(([type, cfg]) => (
                <button
                  key={type}
                  className={`type-pill-btn ${activeZoneType === type ? "selected" : ""}`}
                  style={{
                    borderColor: activeZoneType === type ? cfg.stroke : "transparent",
                    color: activeZoneType === type ? "#fff" : "var(--text-secondary)",
                    backgroundColor: activeZoneType === type ? cfg.stroke + "33" : "transparent",
                  }}
                  onClick={() => setActiveZoneType(type)}
                >
                  <span
                    className="dot-indicator"
                    style={{ backgroundColor: cfg.stroke }}
                  />
                  {cfg.label}
                </button>
              ))}

              <div className="dwell-input-wrapper">
                <span className="toolbar-label">Dwell limit:</span>
                <input
                  type="number"
                  min="0.5"
                  max="30"
                  step="0.5"
                  value={dwellThreshold}
                  onChange={(e) => setDwellThreshold(e.target.value)}
                  className="dwell-input"
                />
                <span style={{ fontSize: 11, color: "var(--text-muted)" }}>sec</span>
              </div>
            </div>
          )}

          {mode === "DRAW_TRIPWIRE" && (
            <div className="toolbar-group">
              <span className="toolbar-label">DIRECTION:</span>
              {["FORWARD", "REVERSE", "ANY"].map((dir) => (
                <button
                  key={dir}
                  className={`type-pill-btn ${tripwireDirection === dir ? "selected" : ""}`}
                  onClick={() => setTripwireDirection(dir)}
                >
                  {dir === "FORWARD" && "➔ Forward (A→B)"}
                  {dir === "REVERSE" && "⬅ Reverse (B→A)"}
                  {dir === "ANY" && "⇄ Bidirectional"}
                </button>
              ))}
            </div>
          )}

          <div style={{ marginLeft: "auto", display: "flex", gap: 8 }}>
            <button className="btn-subtle" onClick={handleResetDefaults} disabled={saving}>
              ↺ Demo Defaults
            </button>
            {(zones.length > 0 || tripwires.length > 0) && (
              <button className="btn-subtle" onClick={handleClearAllZones} disabled={saving}>
                🗑 Clear All
              </button>
            )}
          </div>
        </div>

        {/* In-Drawing Action Bar */}
        {(mode === "DRAW_POLYGON" || mode === "DRAW_TRIPWIRE") && (
          <div className="zone-drawing-hint-bar">
            <span>
              {mode === "DRAW_POLYGON" ? (
                polyPoints.length === 0 ? (
                  "Click anywhere on the camera frame to place the first polygon vertex."
                ) : (
                  `Placed ${polyPoints.length} vertices. Click near starting point (yellow circle) or click "Finish" to seal zone.`
                )
              ) : !wireStart ? (
                "Click on the camera frame to place Tripwire Start point (Point A)."
              ) : (
                "Move mouse to aim direction and click to set Tripwire End point (Point B)."
              )}
            </span>

            <div style={{ display: "flex", alignItems: "center", gap: 8, marginLeft: "auto" }}>
              <input
                type="text"
                placeholder={
                  mode === "DRAW_POLYGON"
                    ? `Zone Name (e.g. ${activeZoneType} Area)`
                    : "Tripwire Name (e.g. Perimeter Gate)"
                }
                value={newZoneName}
                onChange={(e) => setNewZoneName(e.target.value)}
                className="zone-name-input"
              />

              {(polyPoints.length > 0 || wireStart) && (
                <button className="btn-subtle" onClick={handleUndoPoint}>
                  ↶ Undo Point
                </button>
              )}

              {mode === "DRAW_POLYGON" && polyPoints.length >= 3 && (
                <button className="btn-primary" onClick={finishPolygon} disabled={saving}>
                  ✓ Seal & Save Zone
                </button>
              )}

              <button className="btn-subtle" onClick={handleCancelDrawing}>
                Cancel
              </button>
            </div>
          </div>
        )}

        {/* Main Body: Canvas + Side Panel */}
        <div className="zone-editor-body">
          {/* Interactive SVG Canvas Area (aspect-locked stage ensures 1:1 pixel mapping) */}
          <div className="zone-canvas-container">
            <div className="zone-canvas-stage">
              {/* Background Feed Frame */}
              {backgroundFeedUrl ? (
                <img
                  ref={imgRef}
                  src={backgroundFeedUrl}
                  alt="Camera Scene"
                  className="zone-background-image"
                  onLoad={handleImageLoad}
                />
              ) : (
                <div className="zone-canvas-placeholder">
                  <div className="radar-grid" />
                  <span style={{ position: "relative", zIndex: 2 }}>
                    Surveillance Grid Preview ({viewBoxDim.w} × {viewBoxDim.h})
                  </span>
                </div>
              )}

              {/* Vector SVG Overlay */}
              <svg
                ref={svgRef}
                viewBox={`0 0 ${viewBoxDim.w} ${viewBoxDim.h}`}
                className={`zone-svg-layer ${mode !== "VIEW" ? "drawing-cursor" : ""}`}
                onClick={handleCanvasClick}
                onDoubleClick={() => {
                  if (mode === "DRAW_POLYGON" && polyPoints.length >= 3) {
                    finishPolygon();
                  }
                }}
                onMouseMove={handleMouseMove}
              >
              <defs>
                <filter id="zone-glow" x="-20%" y="-20%" width="140%" height="140%">
                  <feGaussianBlur stdDeviation="3" result="blur" />
                  <feComposite in="SourceGraphic" in2="blur" operator="over" />
                </filter>
                <marker
                  id="arrow-forward"
                  viewBox="0 0 10 10"
                  refX="6"
                  refY="5"
                  markerWidth="6"
                  markerHeight="6"
                  orient="auto-start-reverse"
                >
                  <path d="M 0 1 L 10 5 L 0 9 z" fill="#06b6d4" />
                </marker>
              </defs>

              {/* 1. Render Existing Polygons */}
              {zones.map((z) => {
                const cfg = ZONE_COLORS[z.zone_type] || ZONE_COLORS.RESTRICTED;
                const ptsStr = z.polygon.map(([x, y]) => `${x},${y}`).join(" ");
                const isSelected = selectedItem?.zone_id === z.zone_id;
                const topPt = z.polygon.reduce(
                  (min, p) => (p[1] < min[1] ? p : min),
                  z.polygon[0]
                );

                return (
                  <g
                    key={z.zone_id}
                    className="zone-group"
                    onClick={(e) => {
                      if (mode === "VIEW") {
                        e.stopPropagation();
                        setSelectedItem({ type: "zone", ...z });
                      }
                    }}
                  >
                    <polygon
                      points={ptsStr}
                      fill={cfg.fill}
                      stroke={cfg.stroke}
                      strokeWidth={isSelected ? 3 : 2}
                      strokeDasharray={isSelected ? "6 3" : "none"}
                      filter={isSelected ? "url(#zone-glow)" : undefined}
                    />

                    {/* Vertices */}
                    {z.polygon.map(([x, y], idx) => (
                      <circle
                        key={idx}
                        cx={x}
                        cy={y}
                        r={isSelected ? 4 : 3}
                        fill={cfg.stroke}
                      />
                    ))}

                    {/* Zone Badge */}
                    <g transform={`translate(${topPt[0] + 5}, ${topPt[1] - 8})`}>
                      <rect
                        x="-4"
                        y="-12"
                        width={z.name.length * 7.5 + 40}
                        height="18"
                        rx="4"
                        fill="rgba(15, 20, 25, 0.85)"
                        stroke={cfg.stroke}
                        strokeWidth="1"
                      />
                      <text
                        x="0"
                        y="0"
                        fill={cfg.stroke}
                        fontSize="11"
                        fontWeight="600"
                        fontFamily="monospace"
                      >
                        [{z.zone_type}] {z.name}
                      </text>
                    </g>
                  </g>
                );
              })}

              {/* 2. Render Existing Tripwires */}
              {tripwires.map((w) => {
                const [x1, y1] = w.start_point;
                const [x2, y2] = w.end_point;
                const mx = (x1 + x2) / 2;
                const my = (y1 + y2) / 2;
                const isSelected = selectedItem?.tripwire_id === w.tripwire_id;

                return (
                  <g
                    key={w.tripwire_id}
                    className="tripwire-group"
                    onClick={(e) => {
                      if (mode === "VIEW") {
                        e.stopPropagation();
                        setSelectedItem({ type: "tripwire", ...w });
                      }
                    }}
                  >
                    <line
                      x1={x1}
                      y1={y1}
                      x2={x2}
                      y2={y2}
                      stroke={TRIPWIRE_COLOR}
                      strokeWidth={isSelected ? 3 : 2}
                      markerEnd="url(#arrow-forward)"
                      strokeDasharray="5 3"
                    />
                    <circle cx={x1} cy={y1} r={4} fill="#eab308" />
                    <circle cx={x2} cy={y2} r={4} fill="#ef4444" />

                    <g transform={`translate(${mx + 6}, ${my - 6})`}>
                      <rect
                        x="-4"
                        y="-11"
                        width={w.name.length * 7 + 30}
                        height="16"
                        rx="3"
                        fill="rgba(15, 20, 25, 0.85)"
                        stroke={TRIPWIRE_COLOR}
                        strokeWidth="1"
                      />
                      <text
                        x="0"
                        y="0"
                        fill={TRIPWIRE_COLOR}
                        fontSize="10"
                        fontWeight="600"
                        fontFamily="monospace"
                      >
                        ⚡ {w.name} ({w.direction})
                      </text>
                    </g>
                  </g>
                );
              })}

              {/* 3. In-Progress Polygon Preview */}
              {mode === "DRAW_POLYGON" && polyPoints.length > 0 && (
                <g className="in-progress-polygon">
                  {/* Lines between existing points */}
                  {polyPoints.map((p, idx) => {
                    if (idx === 0) return null;
                    const prev = polyPoints[idx - 1];
                    return (
                      <line
                        key={idx}
                        x1={prev[0]}
                        y1={prev[1]}
                        x2={p[0]}
                        y2={p[1]}
                        stroke={ZONE_COLORS[activeZoneType].stroke}
                        strokeWidth="2"
                      />
                    );
                  })}

                  {/* Rubberband line to mouse cursor */}
                  {mouseCoord && polyPoints.length > 0 && (
                    <line
                      x1={polyPoints[polyPoints.length - 1][0]}
                      y1={polyPoints[polyPoints.length - 1][1]}
                      x2={mouseCoord[0]}
                      y2={mouseCoord[1]}
                      stroke={ZONE_COLORS[activeZoneType].stroke}
                      strokeWidth="2"
                      strokeDasharray="4 4"
                    />
                  )}

                  {/* Points */}
                  {polyPoints.map(([x, y], idx) => (
                    <circle
                      key={idx}
                      cx={x}
                      cy={y}
                      r={idx === 0 ? 6 : 4}
                      fill={idx === 0 ? "#eab308" : ZONE_COLORS[activeZoneType].stroke}
                      stroke="#ffffff"
                      strokeWidth={idx === 0 ? 2 : 1}
                    />
                  ))}
                </g>
              )}

              {/* 4. In-Progress Tripwire Preview */}
              {mode === "DRAW_TRIPWIRE" && wireStart && (
                <g className="in-progress-tripwire">
                  <circle cx={wireStart[0]} cy={wireStart[1]} r={5} fill="#eab308" />
                  {mouseCoord && (
                    <line
                      x1={wireStart[0]}
                      y1={wireStart[1]}
                      x2={mouseCoord[0]}
                      y2={mouseCoord[1]}
                      stroke={TRIPWIRE_COLOR}
                      strokeWidth="2"
                      strokeDasharray="4 4"
                      markerEnd="url(#arrow-forward)"
                    />
                  )}
                </g>
              )}
            </svg>
            </div>
          </div>

          {/* Side Panel: Zone List & Inspector */}
          <div className="zone-side-panel">
            <div className="side-panel-header">
              <h4>Configured Boundaries ({zones.length + tripwires.length})</h4>
              <span className="camera-tag">{cameraId}</span>
            </div>

            {loading ? (
              <div className="panel-loading">Loading zones...</div>
            ) : zones.length === 0 && tripwires.length === 0 ? (
              <div className="panel-empty">
                <p>No zones defined yet.</p>
                <p style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 6 }}>
                  Click <b>⬡ Draw Polygon</b> or <b>⚡ Demo Defaults</b> above to begin.
                </p>
              </div>
            ) : (
              <div className="zone-items-list">
                {/* Polygons */}
                {zones.map((z) => {
                  const cfg = ZONE_COLORS[z.zone_type] || ZONE_COLORS.RESTRICTED;
                  const isSel = selectedItem?.zone_id === z.zone_id;
                  return (
                    <div
                      key={z.zone_id}
                      className={`zone-item-card ${isSel ? "selected" : ""}`}
                      onClick={() => setSelectedItem({ type: "zone", ...z })}
                    >
                      <div className="zone-item-top">
                        <span
                          className="type-dot"
                          style={{ backgroundColor: cfg.stroke }}
                        />
                        <span className="zone-item-name">{z.name}</span>
                        <button
                          className="btn-trash"
                          onClick={(e) => {
                            e.stopPropagation();
                            handleDeleteZone(z.zone_id);
                          }}
                          title="Delete Zone"
                        >
                          ✕
                        </button>
                      </div>
                      <div className="zone-item-meta">
                        <span
                          className="zone-type-tag"
                          style={{ color: cfg.stroke, borderColor: cfg.stroke }}
                        >
                          {z.zone_type}
                        </span>
                        <span>Dwell: {z.dwell_threshold}s</span>
                        <span>{z.polygon?.length || 0} pts</span>
                      </div>
                    </div>
                  );
                })}

                {/* Tripwires */}
                {tripwires.map((w) => {
                  const isSel = selectedItem?.tripwire_id === w.tripwire_id;
                  return (
                    <div
                      key={w.tripwire_id}
                      className={`zone-item-card tripwire-card ${isSel ? "selected" : ""}`}
                      onClick={() => setSelectedItem({ type: "tripwire", ...w })}
                    >
                      <div className="zone-item-top">
                        <span
                          className="type-dot"
                          style={{ backgroundColor: TRIPWIRE_COLOR }}
                        />
                        <span className="zone-item-name">{w.name}</span>
                        <button
                          className="btn-trash"
                          onClick={(e) => {
                            e.stopPropagation();
                            handleDeleteTripwire(w.tripwire_id);
                          }}
                          title="Delete Tripwire"
                        >
                          ✕
                        </button>
                      </div>
                      <div className="zone-item-meta">
                        <span
                          className="zone-type-tag"
                          style={{ color: TRIPWIRE_COLOR, borderColor: TRIPWIRE_COLOR }}
                        >
                          TRIPWIRE
                        </span>
                        <span>{w.direction}</span>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}

            {/* Selected Zone Inspector Details */}
            {selectedItem && (
              <div className="zone-inspector-box">
                <h5>Selected Inspector</h5>
                <p style={{ fontWeight: 600, color: "var(--text-primary)", marginBottom: 4 }}>
                  {selectedItem.name}
                </p>
                <div style={{ fontSize: 11, color: "var(--text-muted)", lineHeight: 1.4 }}>
                  {selectedItem.type === "zone" ? (
                    <>
                      Type: <b>{selectedItem.zone_type}</b>
                      <br />
                      Dwell threshold: <b>{selectedItem.dwell_threshold}s</b>
                      <br />
                      Vertices: <b>{selectedItem.polygon?.length} points</b>
                    </>
                  ) : (
                    <>
                      Direction: <b>{selectedItem.direction}</b>
                      <br />
                      Severity: <b>{selectedItem.threat_level || "HIGH RISK"}</b>
                    </>
                  )}
                </div>
              </div>
            )}

            {/* Footer sync indicator */}
            <div className="side-panel-footer">
              <span className="sync-status">
                <span className="pulse-dot" /> Auto-synced to OpenCV Engine
              </span>
              <button className="btn-primary" style={{ width: "100%" }} onClick={onClose}>
                Done & Apply Zones
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
