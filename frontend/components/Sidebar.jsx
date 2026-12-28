import { NavLink } from "react-router-dom";
import { useState, useEffect } from "react";
import Icon from "./Icon";
import { getApiHealth } from "../src/api";

const links = [
  { icon: "home", label: "Live Detection", to: "/" },
  { icon: "video", label: "Video Analysis", to: "/video-analysis" },
  { icon: "alert", label: "Incidents", to: "/incidents" },
  { icon: "chart", label: "Analytics", to: "/analytics" },
  { icon: "settings", label: "Settings", to: "/settings" },
];

export default function Sidebar() {
  const [online, setOnline] = useState(false);

  useEffect(() => {
    const check = async () => {
      const ok = await getApiHealth();
      setOnline(ok);
    };
    check();
    const id = setInterval(check, 10000);
    return () => clearInterval(id);
  }, []);

  return (
    <aside className="sidebar">
      <div className="brand">
        <div className="brand-logo">
          <Icon name="shield" />
        </div>
        <div className="brand-text">
          <strong>AEGIS</strong>
          <small>
            Advanced Emergency
            <br />
            Guardian Intelligence System
          </small>
        </div>
      </div>

      <nav>
        {links.map(({ icon, label, to }) => (
          <NavLink key={to} to={to} end={to === "/"}>
            <Icon name={icon} />
            {label}
          </NavLink>
        ))}
      </nav>

      <div className="engine-status">
        <span className={`status-dot ${online ? "" : "offline"}`} />
        <div className="engine-status-text">
          <b>AI Engine</b>
          <span className={online ? "" : "offline"}>
            {online ? "Running" : "Offline"}
          </span>
        </div>
        <Icon name="chevron-right" />
      </div>
    </aside>
  );
}
