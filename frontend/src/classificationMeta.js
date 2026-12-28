export const CATEGORY_OPTIONS = [
  { id: "", label: "All Categories" },
  { id: "HAZARD", label: "Fire & Smoke" },
  { id: "ACCIDENT", label: "Accidents & Collisions" },
  { id: "MEDICAL", label: "Falls & Unconscious" },
  { id: "VIOLENCE", label: "Fighting & Assault" },
  { id: "THEFT", label: "Theft, Snatching & Robbery" },
  { id: "WEAPON", label: "Weapons & Armed Threats" },
  { id: "SUSPICIOUS_OBJECT", label: "Abandoned Bags" },
  { id: "TRESPASS", label: "Zones, Trespass & Loitering" },
  { id: "CROWD", label: "Crowd & Panic" },
];

export function getActivityCategory(activity = "") {
  const a = activity.toUpperCase();
  if (a.includes("FIRE") || a.includes("SMOKE")) return "HAZARD";
  if (a.includes("ACCIDENT") || a.includes("COLLISION") || a.includes("STRUCK")) return "ACCIDENT";
  if (a.includes("FALL") || a.includes("LYING") || a.includes("UNCONSCIOUS")) return "MEDICAL";
  if (a.includes("WEAPON") || a.includes("ARMED")) return "WEAPON";
  if (a.includes("THEFT") || a.includes("PICKPOCKET") || a.includes("SNATCH") || a.includes("ROBBERY")) return "THEFT";
  if (a.includes("FIGHT") || a.includes("ASSAULT") || a.includes("AGGRESSIVE") || a.includes("CHASE")) return "VIOLENCE";
  if (a.includes("UNATTENDED") || a.includes("ABANDONED")) return "SUSPICIOUS_OBJECT";
  if (a.includes("CROWD")) return "CROWD";
  if (
    a.includes("LOITER") ||
    a.includes("INTRUSION") ||
    a.includes("BREACH") ||
    a.includes("TRESPASS") ||
    a.includes("TAMPER") ||
    a.includes("PORTAL") ||
    a.includes("ESCAPE") ||
    a.includes("VEHICLE_INTRUSION")
  ) {
    return "TRESPASS";
  }
  if (a.includes("HANDS") || a.includes("ERRATIC") || a.includes("CROUCH") || a.includes("RUN")) return "BEHAVIORAL";
  return "NORMAL";
}

export function formatActivityLabel(activity = "") {
  if (!activity) return "—";
  if (activity === "UNATTENDED_OBJECT") return "ABANDONED BAG";
  return activity.replace(/_/g, " ");
}

export function getCategoryLabel(category) {
  const match = CATEGORY_OPTIONS.find((c) => c.id === category);
  return match ? match.label : category || "General";
}

export function getRiskWeight(threatLevel = "") {
  const l = threatLevel.toUpperCase();
  if (l.includes("HIGH")) return 3;
  if (l.includes("SUSPICIOUS")) return 2;
  return 1;
}
