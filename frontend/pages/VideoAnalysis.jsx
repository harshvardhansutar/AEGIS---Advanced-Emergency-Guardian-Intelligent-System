import { useRef, useState, useEffect, useCallback } from "react";
import { Link } from "react-router-dom";
import Icon from "../components/Icon";
import ZoneCanvasEditor from "../components/ZoneCanvasEditor";
import {
  uploadVideo,
  startAnalysis,
  analyzeSampleVideo,
  getJobStatus,
  getVideoStreamUrl,
  getAnnotatedVideoStreamUrl,
  getVideoPreviewFrameUrl,
  getLivePreviewFrameUrl,
  getZones,
  getTripwires,
} from "../src/api";
import { formatActivityLabel, getActivityCategory, getRiskWeight } from "../src/classificationMeta";

export default function VideoAnalysis() {
  const [file, setFile] = useState(null);
  const [videoUrl, setVideoUrl] = useState("");
  const [activeVideoId, setActiveVideoId] = useState("");
  const [job, setJob] = useState(null);
  const [error, setError] = useState("");
  const [uploading, setUploading] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const [confidenceThreshold, setConfidenceThreshold] = useState(28);
  const [frameSkip, setFrameSkip] = useState(0);
  const [viewMode, setViewMode] = useState("annotated"); // "annotated" | "original"
  const [showZoneEditor, setShowZoneEditor] = useState(false);
  const [zoneCount, setZoneCount] = useState(0);
  const [eventFilter, setEventFilter] = useState("ALL"); // "ALL" | "THREATS" | "HIGH" | "SUSPICIOUS"
  const [eventSort, setEventSort] = useState("time"); // "time" | "risk" | "confidence"

  const inputRef = useRef(null);
  const pollRef = useRef(null);
  const videoRef = useRef(null);

  const handleFileSelect = (e) => {
    const selected = e.target.files[0];
    if (selected) {
      setFile(selected);
      setVideoUrl(URL.createObjectURL(selected));
      setActiveVideoId("");
      setJob(null);
      setError("");
    }
  };

  const handleDrop = (e) => {
    e.preventDefault();
    const dropped = e.dataTransfer.files[0];
    if (dropped && dropped.type.startsWith("video/")) {
      setFile(dropped);
      setVideoUrl(URL.createObjectURL(dropped));
      setActiveVideoId("");
      setJob(null);
      setError("");
    }
  };

  // 1-Click analyze existing test_video.mp4
  const handleAnalyzeSample = async () => {
    setError("");
    setUploading(false);
    setAnalyzing(true);
    setJob(null);

    try {
      const sampleResult = await analyzeSampleVideo();
      setActiveVideoId(sampleResult.video_id);
      setVideoUrl(getVideoStreamUrl(sampleResult.video_id));
      setFile({ name: "test_video.mp4", size: 2808306, type: "video/mp4" });
      setJob({ status: "QUEUED", progress: 0 });

      pollRef.current = setInterval(async () => {
        try {
          const status = await getJobStatus(sampleResult.job_id);
          setJob(status);
          if (["COMPLETED", "FAILED"].includes(status.status)) {
            clearInterval(pollRef.current);
            pollRef.current = null;
            setAnalyzing(false);
            if (status.status === "COMPLETED") {
              setViewMode("annotated");
            }
          }
        } catch {
          // Keep polling
        }
      }, 1500);
    } catch (err) {
      setError(err.message || "Failed to analyze sample video");
      setAnalyzing(false);
    }
  };

  const handleStartUploadAndAnalysis = useCallback(async () => {
    if (!file) return;
    setError("");
    setUploading(true);
    setJob(null);

    try {
      const uploadResult = await uploadVideo(file);
      setActiveVideoId(uploadResult.video_id);
      setUploading(false);
      setAnalyzing(true);

      const analysisResult = await startAnalysis(uploadResult.video_id, {
        confidence: confidenceThreshold / 100,
        frame_skip: frameSkip,
      });
      setJob({ status: "QUEUED", progress: 0 });

      pollRef.current = setInterval(async () => {
        try {
          const status = await getJobStatus(analysisResult.job_id);
          setJob(status);
          if (["COMPLETED", "FAILED"].includes(status.status)) {
            clearInterval(pollRef.current);
            pollRef.current = null;
            setAnalyzing(false);
            if (status.status === "COMPLETED") {
              setViewMode("annotated");
            }
          }
        } catch {
          // Keep polling
        }
      }, 1500);
    } catch (err) {
      setError(err.message || "Failed to process video");
      setUploading(false);
      setAnalyzing(false);
    }
  }, [file, confidenceThreshold, frameSkip]);

  useEffect(() => {
    return () => {
      if (pollRef.current) clearInterval(pollRef.current);
    };
  }, []);

  const refreshZoneCount = useCallback(async () => {
    try {
      const [z, t] = await Promise.all([
        getZones("CAM_01").catch(() => ({ zones: [] })),
        getTripwires("CAM_01").catch(() => ({ tripwires: [] })),
      ]);
      setZoneCount((z.zones || []).length + (t.tripwires || []).length);
    } catch {
      /* ignore */
    }
  }, []);

  useEffect(() => {
    let active = true;
    Promise.all([
      getZones("CAM_01").catch(() => ({ zones: [] })),
      getTripwires("CAM_01").catch(() => ({ tripwires: [] })),
    ]).then(([z, t]) => {
      if (active) {
        setZoneCount((z.zones || []).length + (t.tripwires || []).length);
      }
    });
    return () => {
      active = false;
    };
  }, []);

  const formatSize = (bytes) => {
    if (!bytes) return "—";
    if (bytes > 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
    return `${(bytes / 1024).toFixed(0)} KB`;
  };

  const seekToTime = (seconds) => {
    if (videoRef.current && typeof seconds === "number") {
      videoRef.current.currentTime = seconds;
      videoRef.current.play().catch(() => {});
    }
  };

  // Real events from the analysis model (filtered & sorted)
  const rawEvents = job?.status === "COMPLETED" && job.result?.events ? job.result.events : [];
  const detectedEvents = rawEvents
    .filter((ev) => {
      if (eventFilter === "HIGH") return ev.threat_level === "HIGH RISK";
      if (eventFilter === "SUSPICIOUS") return ev.threat_level === "SUSPICIOUS";
      if (eventFilter === "THREATS") return ev.threat_level !== "NORMAL";
      return true;
    })
    .slice()
    .sort((a, b) => {
      if (eventSort === "risk") return getRiskWeight(b.threat_level) - getRiskWeight(a.threat_level) || a.start_time - b.start_time;
      if (eventSort === "confidence") return (b.confidence || 0) - (a.confidence || 0);
      return (a.start_time || 0) - (b.start_time || 0);
    });
  const totalDuration = job?.result ? job.result.total_frames / (job.result.fps || 30) : 0;

  return (
    <div className="dashboard-page">
      {/* Header */}
      <div className="page-heading">
        <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
          <Link to="/" className="icon-btn" title="Back">
            <Icon name="chevron-left" />
          </Link>
          <div>
            <h1>Video Analysis Model</h1>
            <p>Automated surveillance processing via YOLOv8, ByteTrack, and temporal activity analytics.</p>
          </div>
        </div>
        <div style={{ display: "flex", gap: 10, alignItems: "center" }}>
          <button
            className="btn-subtle"
            onClick={() => setShowZoneEditor(true)}
            title="Draw restricted zones & tripwires before running analysis"
          >
            📐 Configure Zones ({zoneCount})
          </button>
          <button
            className="btn-secondary"
            onClick={handleAnalyzeSample}
            disabled={analyzing || uploading}
            title="Analyze test_video.mp4 directly"
          >
            <Icon name="play" className="icon-sm" />
            Analyze test_video.mp4
          </button>
        </div>
      </div>

      <div className="analysis-layout">
        {/* Left Column: Player & Analysis Output */}
        <div className="analysis-main">
          {/* Video Player Card */}
          <div className="video-player">
            <div className="video-toolbar">
              <span className="filename">
                <Icon name="video" />
                {file ? file.name : "No video selected"}
              </span>

              {job?.status === "COMPLETED" && (
                <div className="segmented-control">
                  <button
                    className={`segmented-btn ${viewMode === "annotated" ? "active" : ""}`}
                    onClick={() => setViewMode("annotated")}
                  >
                    AI Tracked
                  </button>
                  <button
                    className={`segmented-btn ${viewMode === "original" ? "active" : ""}`}
                    onClick={() => setViewMode("original")}
                  >
                    Original
                  </button>
                </div>
              )}

              {file && (
                <div className="meta">
                  <span>{file.type ? file.type.split("/")[1]?.toUpperCase() : "MP4"}</span>
                  <span>{formatSize(file.size)}</span>
                  {job?.result && <span>{job.result.total_frames} Frames</span>}
                  {job?.result && <span>{job.result.fps?.toFixed(0)} FPS</span>}
                </div>
              )}
            </div>

            <div className="video-area" style={{ position: "relative" }}>
              {(() => {
                const streamSrc =
                  job?.status === "COMPLETED" && viewMode === "annotated" && activeVideoId
                    ? getAnnotatedVideoStreamUrl(activeVideoId)
                    : videoUrl;

                return streamSrc ? (
                  <>
                    <video
                      ref={videoRef}
                      key={streamSrc}
                      controls
                      autoPlay={job?.status === "COMPLETED"}
                      src={streamSrc}
                      style={{ width: "100%", height: "100%", objectFit: "contain" }}
                    />
                    {job?.status === "COMPLETED" && viewMode === "annotated" && (
                      <div className="video-badge-overlay">
                        <span className="live-dot" />
                        AI Tracked Feed
                      </div>
                    )}
                  </>
                ) : (
                  <div style={{ textAlign: "center", padding: 60, color: "var(--text-muted)" }}>
                    <Icon name="cloud-upload" className="icon-xl" style={{ opacity: 0.3, marginBottom: 12 }} />
                    <div>Upload a video file or click "Analyze test_video.mp4" above</div>
                  </div>
                );
              })()}
            </div>
          </div>

          {/* Real Timeline Tracks when Job Completes */}
          {job?.status === "COMPLETED" && job.result && totalDuration > 0 && (
            <div className="card">
              <div className="card-header">
                <h2>
                  <Icon name="chart" />
                  Temporal Threat Timeline
                </h2>
                <span style={{ fontSize: 11, color: "var(--text-muted)" }}>
                  Duration: {totalDuration.toFixed(1)}s
                </span>
              </div>
              <div className="card-body">
                <div style={{ display: "grid", gridTemplateColumns: "80px 1fr", gap: 12, alignItems: "center" }}>
                  <span style={{ fontSize: 11, color: "var(--text-muted)", fontWeight: 500 }}>High Risk</span>
                  <div style={{ height: 18, background: "rgba(255,255,255,0.03)", borderRadius: 3, position: "relative" }}>
                    {detectedEvents
                      .filter((e) => e.threat_level === "HIGH RISK")
                      .map((ev, i) => {
                        const leftPct = (ev.start_time / totalDuration) * 100;
                        const widthPct = Math.max(2, ((ev.end_time - ev.start_time) / totalDuration) * 100);
                        return (
                          <div
                            key={`hr-${i}`}
                            title={`${ev.activity} (${ev.start_timecode} - ${ev.end_timecode})`}
                            onClick={() => seekToTime(ev.start_time)}
                            style={{
                              position: "absolute",
                              left: `${leftPct}%`,
                              width: `${widthPct}%`,
                              height: "100%",
                              background: "var(--accent)",
                              borderRadius: 2,
                              cursor: "pointer",
                            }}
                          />
                        );
                      })}
                  </div>

                  <span style={{ fontSize: 11, color: "var(--text-muted)", fontWeight: 500 }}>Suspicious</span>
                  <div style={{ height: 18, background: "rgba(255,255,255,0.03)", borderRadius: 3, position: "relative" }}>
                    {detectedEvents
                      .filter((e) => e.threat_level === "SUSPICIOUS")
                      .map((ev, i) => {
                        const leftPct = (ev.start_time / totalDuration) * 100;
                        const widthPct = Math.max(2, ((ev.end_time - ev.start_time) / totalDuration) * 100);
                        return (
                          <div
                            key={`sus-${i}`}
                            title={`${ev.activity} (${ev.start_timecode} - ${ev.end_timecode})`}
                            onClick={() => seekToTime(ev.start_time)}
                            style={{
                              position: "absolute",
                              left: `${leftPct}%`,
                              width: `${widthPct}%`,
                              height: "100%",
                              background: "var(--amber)",
                              borderRadius: 2,
                              cursor: "pointer",
                            }}
                          />
                        );
                      })}
                  </div>
                </div>
                <div style={{ marginTop: 10, fontSize: 10, color: "var(--text-muted)", textAlign: "center" }}>
                  Click any timeline block to jump the video directly to that incident's timestamp
                </div>
              </div>
            </div>
          )}

          {/* Job Processing State */}
          {job && job.status !== "COMPLETED" && (
            <div className="card">
              <div className="card-header">
                <h2>
                  <Icon name="cpu" />
                  YOLOv8 Analysis Engine Running
                </h2>
                <span style={{ fontSize: 12, color: job.status === "FAILED" ? "var(--accent)" : "var(--amber)", fontWeight: 600 }}>
                  {job.status}
                </span>
              </div>
              <div className="card-body">
                <div className="job-status">
                  <span>Processing: {job.progress || 0}%</span>
                  <div className="progress-bar">
                    <div className="progress-fill" style={{ width: `${job.progress || 0}%` }} />
                  </div>
                  <span>{job.status}</span>
                </div>
                {job.status === "FAILED" && job.error && (
                  <p className="error-text" style={{ marginTop: 8 }}>{job.error}</p>
                )}
              </div>
            </div>
          )}

          {/* Real Detected Events List */}
          {job?.status === "COMPLETED" && job.result && (
            <div className="card">
              <div className="card-header" style={{ flexWrap: "wrap", gap: 10 }}>
                <h2>
                  <Icon name="warning" style={{ color: "var(--accent)" }} />
                  Detected Events ({detectedEvents.length} / {rawEvents.length})
                </h2>
                <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                  <div className="segmented-control">
                    {[
                      { id: "ALL", label: "All" },
                      { id: "THREATS", label: "Threats Only" },
                      { id: "HIGH", label: "High Risk" },
                      { id: "SUSPICIOUS", label: "Suspicious" },
                    ].map((f) => (
                      <button
                        key={f.id}
                        className={`segmented-btn ${eventFilter === f.id ? "active" : ""}`}
                        onClick={() => setEventFilter(f.id)}
                      >
                        {f.label}
                      </button>
                    ))}
                  </div>
                  <select
                    className="camera-select"
                    value={eventSort}
                    onChange={(e) => setEventSort(e.target.value)}
                    style={{ padding: "4px 8px", fontSize: 11 }}
                  >
                    <option value="time">Sort: Timecode</option>
                    <option value="risk">Sort: Highest Risk</option>
                    <option value="confidence">Sort: Confidence</option>
                  </select>
                </div>
              </div>
              <div style={{ overflowX: "auto" }}>
                <table className="events-table">
                  <thead>
                    <tr>
                      <th>Timecode</th>
                      <th>Activity / Crime</th>
                      <th>Zone</th>
                      <th>Threat Level</th>
                      <th>Track ID</th>
                      <th>Confidence</th>
                      <th style={{ textAlign: "right" }}>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {detectedEvents.length === 0 ? (
                      <tr>
                        <td colSpan="7" style={{ textAlign: "center", color: "var(--text-muted)", padding: 30 }}>
                          No matching events in this footage.
                        </td>
                      </tr>
                    ) : (
                      detectedEvents.map((ev, i) => (
                        <tr key={i}>
                          <td style={{ fontFamily: "monospace", fontSize: 11 }}>
                            {ev.start_timecode || `${ev.start_time?.toFixed(1)}s`} - {ev.end_timecode || `${ev.end_time?.toFixed(1)}s`}
                          </td>
                          <td>
                            <div style={{ fontWeight: 600 }}>{formatActivityLabel(ev.activity)}</div>
                            <small style={{ fontSize: 10, color: "var(--text-muted)" }}>
                              {ev.category || getActivityCategory(ev.activity)}
                            </small>
                          </td>
                          <td>
                            <span className="badge badge-subtle">{ev.zone || "PUBLIC AREA"}</span>
                          </td>
                          <td>
                            <span className={`risk-badge ${ev.threat_level === "HIGH RISK" ? "high" : ev.threat_level === "SUSPICIOUS" ? "medium" : "low"}`}>
                              {ev.threat_level}
                            </span>
                          </td>
                          <td>TRK-{ev.track_id}</td>
                          <td>{ev.confidence ? `${(ev.confidence * 100).toFixed(0)}%` : "—"}</td>
                          <td style={{ textAlign: "right" }}>
                            <button
                              className="btn-sm"
                              onClick={() => seekToTime(ev.start_time)}
                            >
                              ▶ Seek
                            </button>
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>

        {/* Right Column: Upload & Controls */}
        <div className="analysis-side">
          {/* Upload Card */}
          <div className="card">
            <div className="card-header">
              <h2>
                <Icon name="cloud-upload" />
                Upload Video
              </h2>
            </div>
            <div className="card-body">
              <div
                className="upload-zone"
                onClick={() => inputRef.current.click()}
                onDragOver={(e) => e.preventDefault()}
                onDrop={handleDrop}
              >
                <Icon name="cloud-upload" className="icon-xl" style={{ color: "var(--text-muted)" }} />
                <b>Drag & drop surveillance footage</b>
                <span>or click to browse</span>
              </div>
              <input
                ref={inputRef}
                hidden
                type="file"
                accept="video/mp4,video/avi,video/quicktime,video/x-matroska"
                onChange={handleFileSelect}
              />
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginTop: 12 }}>
                <span style={{ fontSize: 11, color: "var(--text-muted)" }}>Supports MP4, AVI, MOV</span>
                <button className="btn-primary" style={{ padding: "6px 14px" }} onClick={() => inputRef.current.click()}>
                  Choose File
                </button>
              </div>
              {file && (
                <div style={{ fontSize: 12, marginTop: 10, color: "var(--text-primary)", fontWeight: 500 }}>
                  Selected: {file.name} ({formatSize(file.size)})
                </div>
              )}
            </div>
          </div>

          {/* Analysis Settings */}
          <div className="card">
            <div className="card-header">
              <h2>
                <Icon name="settings" />
                Model Parameters
              </h2>
            </div>
            <div className="card-body">
              <div className="form-group">
                <label>Tracking Architecture</label>
                <select>
                  <option>YOLOv8n + ByteTrack (Active)</option>
                </select>
              </div>

              <div className="form-group">
                <div style={{ display: "flex", justifyContent: "space-between" }}>
                  <label>Confidence Threshold</label>
                  <span style={{ fontSize: 11, color: "var(--text-muted)" }}>{confidenceThreshold / 100}</span>
                </div>
                <input
                  type="range"
                  min="10"
                  max="100"
                  value={confidenceThreshold}
                  onChange={(e) => setConfidenceThreshold(Number(e.target.value))}
                />
              </div>

              <div className="form-group">
                <label>Frame Skip</label>
                <select value={frameSkip} onChange={(e) => setFrameSkip(Number(e.target.value))}>
                  <option value={0}>0 (Process all frames)</option>
                  <option value={2}>2 (Every 3rd frame)</option>
                  <option value={5}>5 (Every 6th frame)</option>
                </select>
              </div>

              <button
                className="btn-primary wide"
                disabled={!file || uploading || analyzing}
                onClick={handleStartUploadAndAnalysis}
              >
                {uploading ? "Uploading..." : analyzing ? "Processing Video..." : "▶ Start Video Analysis"}
              </button>
              {error && <p className="error-text">{error}</p>}
            </div>
          </div>

          {/* Results Summary Card when Finished */}
          {job?.status === "COMPLETED" && job.result && (
            <div className="card">
              <div className="card-header">
                <h2>
                  <Icon name="chart" />
                  Model Summary
                </h2>
              </div>
              <div className="card-body">
                <div className="result-grid">
                  <div className="result-item">
                    <Icon name="people" />
                    <span className="label">Unique People</span>
                    <span className="value">{job.result.unique_people ?? 0}</span>
                  </div>
                  <div className="result-item">
                    <Icon name="warning" />
                    <span className="label">Suspicious</span>
                    <span className="value">{job.result.suspicious_events ?? 0}</span>
                  </div>
                  <div className="result-item">
                    <Icon name="target" />
                    <span className="label">High Risk</span>
                    <span className="value">{job.result.high_risk_events ?? 0}</span>
                  </div>
                  <div className="result-item">
                    <Icon name="running" />
                    <span className="label">Running</span>
                    <span className="value">{job.result.running_events ?? 0}</span>
                  </div>
                </div>

                <div style={{ marginTop: 14 }}>
                  <div className="status-row" style={{ padding: "6px 0" }}>
                    <span className="name">Total Frames Processed</span>
                    <span className="value">{job.result.total_frames}</span>
                  </div>
                  <div className="status-row" style={{ padding: "6px 0" }}>
                    <span className="name">Violence / Fighting</span>
                    <span className="value">{job.result.violence_events ?? 0}</span>
                  </div>
                  <div className="status-row" style={{ padding: "6px 0" }}>
                    <span className="name">Theft / Robbery / Bags</span>
                    <span className="value">{(job.result.theft_events ?? 0) + (job.result.unattended_object_events ?? 0)}</span>
                  </div>
                  <div className="status-row" style={{ padding: "6px 0" }}>
                    <span className="name">Fire / Smoke / Accidents</span>
                    <span className="value">{(job.result.hazard_events ?? 0) + (job.result.accident_events ?? 0)}</span>
                  </div>
                  <div className="status-row" style={{ padding: "6px 0" }}>
                    <span className="name">Falls & Unconscious</span>
                    <span className="value">{job.result.fall_events ?? 0}</span>
                  </div>
                  <div className="status-row" style={{ padding: "6px 0" }}>
                    <span className="name">Zone / Loitering / Crowd</span>
                    <span className="value">{(job.result.intrusion_events ?? 0) + (job.result.loitering_events ?? 0) + (job.result.crowd_events ?? 0)}</span>
                  </div>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>

      {showZoneEditor && (
        <ZoneCanvasEditor
          cameraId="CAM_01"
          backgroundFeedUrl={
            activeVideoId
              ? getVideoPreviewFrameUrl(activeVideoId)
              : getLivePreviewFrameUrl("CAM_01", "test_video.mp4")
          }
          onClose={() => setShowZoneEditor(false)}
          onSaved={refreshZoneCount}
        />
      )}
    </div>
  );
}
