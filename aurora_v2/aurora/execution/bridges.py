"""Universal broker execution bridges (Paper-first: Manual, MT5, Crypto, TSETMC)."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Dict, Protocol


@dataclass(frozen=True)
class OrderRequest:
    symbol: str
    side: str  # "BUY" | "SELL"
    qty: float
    order_type: str = "MARKET"
    limit_price: float | None = None


@dataclass(frozen=True)
class OrderReceipt:
    order_id: str
    venue: str
    symbol: str
    side: str
    qty: float
    status: str  # "PAPER_ACCEPTED" | "MANUAL_TICKET" | "REJECTED"
    note: str = ""


class ExecutionBridge(Protocol):
    venue: str

    def submit(self, order: OrderRequest) -> OrderReceipt: ...


class BasePaperBridge:
    def __init__(self, venue: str, live_enabled: bool = False) -> None:
        self.venue = venue
        self.live_enabled = live_enabled

    def submit(self, order: OrderRequest) -> OrderReceipt:
        if order.qty <= 0 or order.side not in ("BUY", "SELL"):
            return OrderReceipt(
                order_id="",
                venue=self.venue,
                symbol=order.symbol,
                side=order.side,
                qty=order.qty,
                status="REJECTED",
                note="invalid_order_parameters",
            )
        status = "MANUAL_TICKET" if self.venue == "MANUAL" else "PAPER_ACCEPTED"
        return OrderReceipt(
            order_id=f"{self.venue.lower()}-{uuid.uuid4().hex[:10]}",
            venue=self.venue,
            symbol=order.symbol,
            side=order.side,
            qty=order.qty,
            status=status,
            note="paper_mode_default" if not self.live_enabled else "live_disabled_safety_guard",
        )


def get_bridge(venue: str) -> ExecutionBridge:
    supported: Dict[str, str] = {
        "MANUAL": "MANUAL",
        "MT5": "MT5",
        "CRYPTO": "CRYPTO",
        "TSETMC": "TSETMC",
    }
    key = venue.strip().upper()
    if key not in supported:
        raise ValueError(f"unsupported venue: {venue}")
    return BasePaperBridge(supported[key])
