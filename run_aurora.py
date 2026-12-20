import sys
import os

# اضافه کردن پوشه پروژه به مسیر پایتون
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

from aurora_v2.core.engine.decision_engine import AuroraDecisionEngine

if __name__ == "__main__":
    print("Starting AURORA Engine...")
    engine = AuroraDecisionEngine()
    # اگر متدی برای شروع دارد، اینجا فراخوانی کنید
    # engine.start() 
