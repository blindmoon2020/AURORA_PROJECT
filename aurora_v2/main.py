"""
AURORA PROJECT - Main Entry Point
Version: 3.0 (Integrated Quant & Psych)
"""
import logging
from aurora_v2.core.engine.decision_engine import AuroraDecisionEngine

# Configure Logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

def main():
    # Initialize with $10,000 simulated capital
    engine = AuroraDecisionEngine(initial_capital=10000.0)
    
    # Mock Market Data for Demo
    demo_market_data = {
        'price': 45000.0,
        'volume': 1.5,
        'volatility': 0.85,
        'asset': 'BTC/USD'
    }
    
    # Mock User Profile
    demo_user_profile = {
        'win_rate': 0.35,
        'total_trades': 25
    }
    
    # Run Analysis
    result = engine.analyze_and_decide(demo_market_data, demo_user_profile)
    print("=== AURORA FINAL DECISION ===")
    print(result)

if __name__ == "__main__":
    main()
