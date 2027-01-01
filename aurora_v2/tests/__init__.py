"""Test package: one place that sets the development keys the privacy layer requires.

`aurora/privacy.py` fails closed when `AURORA_PSEUDONYM_KEY` is missing, which is the correct
behaviour in production and an obstacle in a test run: without a key, storing an assessment raises.
Setting a clearly-labelled non-secret key here keeps the suite honest without weakening the
production rule, because the key is generated per process and never leaves it.
"""
import os
import secrets

os.environ.setdefault("AURORA_PSEUDONYM_KEY", f"test-only-{secrets.token_hex(16)}")
