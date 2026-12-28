class IncidentDecision:

    def __init__(
        self,
        suspicious_threshold=2,
        high_risk_threshold=4
    ):
        self.suspicious_threshold = suspicious_threshold
        self.high_risk_threshold = high_risk_threshold

    def evaluate(self, event):
        threat_level = event["threat_level"]
        score = event.get("score", 0)

        # Normal activity is not a security incident
        if threat_level == "NORMAL":
            return {
                "is_incident": False,
                "incident_type": None,
                "priority": "NONE",
                "reason": "Normal activity"
            }

        # High-risk event
        if (
            threat_level == "HIGH RISK"
            or score >= self.high_risk_threshold
        ):
            return {
                "is_incident": True,
                "incident_type": "SECURITY_INCIDENT",
                "priority": "HIGH",
                "reason": "High-risk activity detected"
            }

        # Suspicious event
        if (
            threat_level == "SUSPICIOUS"
            or score >= self.suspicious_threshold
        ):
            return {
                "is_incident": True,
                "incident_type": "SECURITY_INCIDENT",
                "priority": "MEDIUM",
                "reason": "Suspicious activity detected"
            }

        return {
            "is_incident": False,
            "incident_type": None,
            "priority": "NONE",
            "reason": "Activity does not meet incident criteria"
        }