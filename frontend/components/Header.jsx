import { useState, useEffect } from "react";
import { useNavigate } from "react-router-dom";
import Icon from "./Icon";
import { getApiHealth, getStats } from "../src/api";

export default function Header() {
  const navigate = useNavigate();
  const [online, setOnline] = useState(false);
  const [now, setNow] = useState(new Date());
  const [pendingCount, setPendingCount] = useState(0);
  const [searchText, setSearchText] = useState("");

  useEffect(() => {
    const checkHealth = async () => {
      const ok = await getApiHealth();
      setOnline(ok);
    };
    checkHealth();
    const id = setInterval(checkHealth, 10000);
    return () => clearInterval(id);
  }, []);

  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(id);
  }, []);

  useEffect(() => {
    const load = async () => {
      try {
        const data = await getStats();
        setPendingCount(data.pending || 0);
      } catch {
        /* ignore */
      }
    };
    load();
    const id = setInterval(load, 15000);
    return () => clearInterval(id);
  }, []);

  const dateStr = now.toLocaleDateString("en-GB", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });

  const timeStr = now.toLocaleTimeString("en-GB", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });

  return (
    <header className="topbar">
      <form
        className="global-search"
        onSubmit={(e) => {
          e.preventDefault();
          const q = searchText.trim();
          navigate(q ? `/incidents?q=${encodeURIComponent(q)}` : "/incidents");
        }}
      >
        <Icon name="search" />
        <input
          type="text"
          placeholder="Search incidents, crimes, cameras (Press Enter)..."
          value={searchText}
          onChange={(e) => setSearchText(e.target.value)}
        />
      </form>

      <div className="topbar-right">
        <div className="live-indicator">
          <span className={`status-dot ${online ? "" : "offline"}`} />
          <span className={`label ${online ? "" : "offline"}`}>
            {online ? "System Active" : "Offline"}
          </span>
        </div>

        <div className="topbar-time">
          <b>{timeStr}</b>
          {dateStr}
        </div>

        <button className="icon-btn" title="View Pending Incidents" onClick={() => navigate("/incidents")}>
          <Icon name="bell" />
          {pendingCount > 0 && (
            <span className="badge">
              {pendingCount > 99 ? "99+" : pendingCount}
            </span>
          )}
        </button>

        <div className="user-info">
          <div className="avatar">HS</div>
          <div className="user-info-text">
            <b>Harshvardhan</b>
            <span>Administrator</span>
          </div>
        </div>
      </div>
    </header>
  );
}
