"""
Behavioral Bias Detection from AURORA-CAPITAL
Identifies FOMO, Over-trading, and Loss Aversion.
"""

class BehavioralBiasDetector:
    def detect_fomo(self, recent_trades_count: int, time_window_minutes: int) -> bool:
        threshold = 5 trades per 10 minutes
        return (recent_trades_count / time_window_minutes) > (threshold / 10)

    def detect_overtrading(self, win_rate: float, total_trades: int) -> str:
        if total_trades > 20 and win_rate < 0.4:
            return "High Stress / Over-trading Detected"
        return "Normal Behavior"
