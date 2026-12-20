"""
AURORA Decision Engine v3.0
Integrates Risk, Governance, and Psychology layers.
"""
import logging
from aurora_v2.core.engine.risk_adapter import IntegratedRiskManager
from aurora_v2.governance.paper_first import PaperFirstExecutor
from aurora_v2.psychology.bias_detector import BehavioralBiasDetector

logger = logging.getLogger(__name__)

class AuroraDecisionEngine:
    def __init__(self, initial_capital: float):
        self.risk_manager = IntegratedRiskManager(initial_capital)
        self.paper_executor = PaperFirstExecutor(decision_logger=self)
        self.bias_detector = BehavioralBiasDetector()
        
    def analyze_and_decide(self, market_data: dict, user_profile: dict) -> dict:
        """
        Main loop: Data -> Risk -> Bias -> Execution
        """
        # 1. Risk Calculation
        exposure = self.risk_manager.calculate_exposure(
            asset_price=market_data.get('price', 0),
            volume=market_data.get('volume', 0),
            volatility=market_data.get('volatility', 0)
        )
        
        # 2. Psychological Check
        bias_status = self.bias_detector.detect_overtrading(
            win_rate=user_profile.get('win_rate', 0.5),
            total_trades=user_profile.get('total_trades', 0)
        )
        
        if "High Stress" in bias_status:
            logger.warning(f"Bias detected: {bias_status}. Holding signal.")
            return {"action": "HOLD", "reason": bias_status}

        # 3. Paper-First Execution
        signal = {
            "id": "SIG-2026-001",
            "asset": market_data.get('asset'),
            "risk_score": exposure['risk_score'],
            "status": "PENDING_APPROVAL"
        }
        
        execution_result = self.paper_executor.execute_with_oversight(signal)
        return {
            "signal": signal,
            "execution_status": execution_result,
            "exposure": exposure
        }
