from __future__ import annotations

import argparse
import asyncio
import hashlib
import html
import json
import math
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Final

try:
    import aiohttp
except ImportError:
    aiohttp = None  # type: ignore[assignment]

import numpy as np

try:
    from numba import njit
except ImportError:
    def njit(*args: Any, **kwargs: Any):  # type: ignore[misc]
        def wrapper(func: Any) -> Any:
            return func
        return wrapper(args[0]) if (len(args) == 1 and callable(args[0])) else wrapper


EPS: Final[float] = 1e-12

BULLISH_TERMS: Final[tuple[str, ...]] = (
    "inflow", "approved", "approval", "buy", "bought", "accumulate", "accumulation",
    "adoption", "reserve", "bullish", "cut", "easing", "breakout", "record high",
    "institutional", "etf inflow", "treasury", "launch", "surge", "rally", "demand",
    "short liquidation", "upgrade", "listing", "partnership",
)

BEARISH_TERMS: Final[tuple[str, ...]] = (
    "outflow", "hack", "hacked", "exploit", "dump", "sell", "sold", "liquidation",
    "lawsuit", "ban", "reject", "rejected", "seize", "seized", "bankrupt",
    "hawkish", "tariff", "crackdown", "investigation", "outage", "drop", "plunge",
    "long liquidation", "delist", "unlock",
)

BTC_TERMS: Final[tuple[str, ...]] = (
    "btc", "bitcoin", "satoshi", "etf", "blackrock", "ibit", "microstrategy",
    "strategy", "saylor", "sec", "fed", "fomc", "cpi", "powell", "tether",
    "usdt", "coinbase", "binance", "miner", "hashrate", "halving", "whale",
)

ALTCOIN_TERMS: Final[tuple[str, ...]] = (
    "eth", "ethereum", "sol", "solana", "xrp", "ripple", "bnb", "ada", "cardano",
    "avax", "avalanche", "doge", "dogecoin", "link", "chainlink", "sui", "ton",
    "arb", "arbitrum", "op", "optimism", "pepe", "wif", "altcoin", "alts",
    "layer 2", "l2", "defi", "staking", "token unlock", "aave", "uni",
)

SOURCE_PRIORS: Final[dict[str, float]] = {
    "Federal Reserve": 0.96,
    "SEC": 0.96,
    "Bloomberg": 0.94,
    "Reuters": 0.94,
    "CoinDesk": 0.85,
    "Bitcoin Magazine": 0.81,
    "Cointelegraph": 0.79,
    "CryptoCompare": 0.76,
    "Mempool.space": 0.99,
}

IMG_BTC_NEWS: Final[str] = (
    "data:image/svg+xml;utf8,"
    "%3Csvg xmlns='http://www.w3.org/2000/svg' width='400' height='240' viewBox='0 0 400 240'%3E"
    "%3Cdefs%3E%3ClinearGradient id='g1' x1='0' y1='0' x2='1' y2='1'%3E"
    "%3Cstop offset='0%25' stop-color='%23091326'/%3E%3Cstop offset='55%25' stop-color='%23102542'/%3E"
    "%3Cstop offset='100%25' stop-color='%23183654'/%3E"
    "%3C/linearGradient%3E%3C/defs%3E"
    "%3Crect width='400' height='240' fill='url(%23g1)'/%3E"
    "%3Ccircle cx='330' cy='52' r='85' fill='%2306b6d4' fill-opacity='0.14'/%3E"
    "%3Ccircle cx='330' cy='52' r='44' fill='none' stroke='%2306b6d4' stroke-opacity='0.28' stroke-width='2'/%3E"
    "%3Cpath d='M22 184 L96 156 L158 170 L236 112 L305 126 L376 74' fill='none' stroke='%2310b981' stroke-width='3'/%3E"
    "%3Crect x='22' y='22' width='92' height='24' rx='6' fill='%2306b6d4' fill-opacity='0.22'/%3E"
    "%3Ctext x='68' y='38' font-family='monospace' font-size='11' font-weight='bold' fill='%2367e8f9' text-anchor='middle'%3EBTC WIRE%3C/text%3E"
    "%3Ctext x='22' y='92' font-family='sans-serif' font-size='32' font-weight='800' fill='%23f8fafc'%3EBITCOIN%3C/text%3E"
    "%3Ctext x='22' y='124' font-family='sans-serif' font-size='20' font-weight='700' fill='%2310b981'%3ELIVE BRIEF%3C/text%3E"
    "%3C/svg%3E"
)

IMG_TX_EVENT: Final[str] = (
    "data:image/svg+xml;utf8,"
    "%3Csvg xmlns='http://www.w3.org/2000/svg' width='400' height='240' viewBox='0 0 400 240'%3E"
    "%3Cdefs%3E%3ClinearGradient id='g2' x1='0' y1='0' x2='1' y2='1'%3E"
    "%3Cstop offset='0%25' stop-color='%23091822'/%3E%3Cstop offset='60%25' stop-color='%230e2b36'/%3E"
    "%3Cstop offset='100%25' stop-color='%23133e42'/%3E"
    "%3C/linearGradient%3E%3C/defs%3E"
    "%3Crect width='400' height='240' fill='url(%23g2)'/%3E"
    "%3Crect x='270' y='44' width='96' height='96' rx='18' fill='%2310b981' fill-opacity='0.12' stroke='%2310b981' stroke-opacity='0.35'/%3E"
    "%3Ctext x='318' y='103' font-family='monospace' font-size='34' font-weight='800' fill='%236ee7b7' text-anchor='middle'%3E%E2%82%BF%3C/text%3E"
    "%3Crect x='22' y='22' width='98' height='24' rx='6' fill='%2310b981' fill-opacity='0.22'/%3E"
    "%3Ctext x='71' y='38' font-family='monospace' font-size='11' font-weight='bold' fill='%236ee7b7' text-anchor='middle'%3ETX EVENT%3C/text%3E"
    "%3Ctext x='22' y='92' font-family='sans-serif' font-size='30' font-weight='800' fill='%23f8fafc'%3EON-CHAIN TX%3C/text%3E"
    "%3Ctext x='22' y='124' font-family='sans-serif' font-size='20' font-weight='700' fill='%2338bdf8'%3EWHALE + LIQ%3C/text%3E"
    "%3C/svg%3E"
)

IMG_ALTCOIN: Final[str] = (
    "data:image/svg+xml;utf8,"
    "%3Csvg xmlns='http://www.w3.org/2000/svg' width='400' height='240' viewBox='0 0 400 240'%3E"
    "%3Cdefs%3E%3ClinearGradient id='g3' x1='0' y1='0' x2='1' y2='1'%3E"
    "%3Cstop offset='0%25' stop-color='%23131029'/%3E%3Cstop offset='60%25' stop-color='%231f163d'/%3E"
    "%3Cstop offset='100%25' stop-color='%232e1a54'/%3E"
    "%3C/linearGradient%3E%3C/defs%3E"
    "%3Crect width='400' height='240' fill='url(%23g3)'/%3E"
    "%3Cpolygon points='320,38 368,105 320,172 272,105' fill='%238b5cf6' fill-opacity='0.16' stroke='%23c4b5fd' stroke-opacity='0.35' stroke-width='2'/%3E"
    "%3Crect x='22' y='22' width='92' height='24' rx='6' fill='%238b5cf6' fill-opacity='0.25'/%3E"
    "%3Ctext x='68' y='38' font-family='monospace' font-size='11' font-weight='bold' fill='%23ddd6fe' text-anchor='middle'%3EALT WIRE%3C/text%3E"
    "%3Ctext x='22' y='92' font-family='sans-serif' font-size='30' font-weight='800' fill='%23f8fafc'%3EALTCOINS%3C/text%3E"
    "%3Ctext x='22' y='124' font-family='sans-serif' font-size='20' font-weight='700' fill='%23c4b5fd'%3EL1 / L2 / DEFI%3C/text%3E"
    "%3C/svg%3E"
)


@njit(cache=True)
def run_kalman_filter_1d(
    timestamps: np.ndarray,
    prices: np.ndarray,
    kappa: float = 0.08,
    q_pos: float = 1e-7,
    q_vel: float = 5e-8,
    obs_var: float = 4e-6,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Strictly causal 2-state Local Linear Trend Kalman Filter with Joseph covariance update."""
    n = prices.shape[0]
    mu_out = np.zeros(n, dtype=np.float64)
    vel_out = np.zeros(n, dtype=np.float64)
    z_out = np.zeros(n, dtype=np.float64)
    if n == 0:
        return mu_out, vel_out, z_out

    first_valid = 0.0
    for idx in range(n):
        if np.isfinite(prices[idx]) and prices[idx] > 0.0:
            first_valid = math.log(max(prices[idx], 1e-8))
            break

    mu = first_valid
    vel = 0.0
    p00, p01, p10, p11 = 1e-4, 0.0, 0.0, 1e-4
    prev_t = timestamps[0] if np.isfinite(timestamps[0]) else 0.0

    for k in range(n):
        t_raw = timestamps[k]
        t_k = t_raw if np.isfinite(t_raw) else prev_t + 1.0
        dt = min(max(t_k - prev_t, 1e-3), 300.0)
        prev_t = t_k

        decay = math.exp(-kappa * dt)
        mu_pred = mu + dt * vel
        vel_pred = decay * vel

        fp00 = p00 + dt * p10
        fp01 = p01 + dt * p11
        fp10 = decay * p10
        fp11 = decay * p11

        p00_pred = fp00 + dt * fp01 + q_pos * dt
        p01_pred = fp01 * decay
        p10_pred = fp10 + dt * fp11
        p11_pred = fp11 * decay + q_vel * dt

        raw_p = prices[k]
        if not np.isfinite(raw_p) or raw_p <= 0.0:
            mu, vel = mu_pred, vel_pred
            p00, p01, p10, p11 = p00_pred, p01_pred, p10_pred, p11_pred
            mu_out[k] = mu
            vel_out[k] = vel
            z_out[k] = 0.0
            continue

        y_k = math.log(max(raw_p, 1e-8))
        nu = y_k - mu_pred
        s_var = p00_pred + obs_var + 1e-12
        inv_s = 1.0 / s_var

        k0 = p00_pred * inv_s
        k1 = p10_pred * inv_s

        mu = mu_pred + k0 * nu
        vel = vel_pred + k1 * nu

        a0 = 1.0 - k0
        b00 = a0 * p00_pred
        b01 = a0 * p01_pred
        b10 = -k1 * p00_pred + p10_pred
        b11 = -k1 * p01_pred + p11_pred

        p00 = b00 * a0 + (k0 * k0) * obs_var + 1e-15
        p01 = -b00 * k1 + b01 + (k0 * k1) * obs_var
        p10 = p01
        p11 = -b10 * k1 + b11 + (k1 * k1) * obs_var + 1e-15

        mu_out[k] = mu
        vel_out[k] = vel
        z_out[k] = max(-15.0, min(15.0, nu / math.sqrt(s_var)))

    return mu_out, vel_out, z_out


@njit(cache=True)
def run_hawkes_intensity(
    timestamps: np.ndarray,
    notional_usd: np.ndarray,
    lambda0: float = 0.15,
    alpha: float = 0.35,
    beta: float = 0.08,
    v_ref: float = 50_000.0,
    lambda_crit: float = 4.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Strictly causal O(1) Marked Exponential Hawkes intensity and cascade risk."""
    n = timestamps.shape[0]
    lam_out = np.zeros(n, dtype=np.float64)
    prob_out = np.zeros(n, dtype=np.float64)
    if n == 0:
        return lam_out, prob_out

    acc = 0.0
    prev_t = timestamps[0] if np.isfinite(timestamps[0]) else 0.0
    denom = max(v_ref, 1.0)
    crit = max(lambda_crit, 1e-6)

    for k in range(n):
        t_k = timestamps[k] if np.isfinite(timestamps[k]) else prev_t
        dt = max(t_k - prev_t, 0.0)
        prev_t = t_k
        vol = notional_usd[k] if (np.isfinite(notional_usd[k]) and notional_usd[k] > 0.0) else 0.0
        mark = math.log(1.0 + vol / denom)
        acc = math.exp(-beta * dt) * acc + alpha * mark
        lam = lambda0 + acc
        lam_out[k] = lam
        prob_out[k] = 1.0 - math.exp(-max(lam - lambda0, 0.0) / crit)

    return lam_out, prob_out


@njit(cache=True)
def compute_causal_vpin(
    signed_notional_usd: np.ndarray,
    bucket_usd: float = 250_000.0,
    n_buckets: int = 20,
) -> np.ndarray:
    """Strictly causal Volume-Synchronized Probability of Informed Trading (VPIN)."""
    n = signed_notional_usd.shape[0]
    vpin_out = np.zeros(n, dtype=np.float64)
    if n == 0:
        return vpin_out

    b_size = max(bucket_usd, 1.0)
    ring_imbalance = np.zeros(n_buckets, dtype=np.float64)
    ring_idx = 0
    completed = 0
    cur_buy = 0.0
    cur_sell = 0.0
    current_vpin = 0.25

    for k in range(n):
        val = signed_notional_usd[k]
        if not np.isfinite(val) or val == 0.0:
            vpin_out[k] = current_vpin
            continue

        remaining = abs(val)
        is_buy = val > 0.0
        while remaining > 1e-9:
            space = b_size - (cur_buy + cur_sell)
            take = remaining if remaining < space else space
            if is_buy:
                cur_buy += take
            else:
                cur_sell += take
            remaining -= take

            if (cur_buy + cur_sell) >= b_size - 1e-6:
                ring_imbalance[ring_idx] = abs(cur_buy - cur_sell) / b_size
                ring_idx = (ring_idx + 1) % n_buckets
                if completed < n_buckets:
                    completed += 1
                total_imb = 0.0
                for j in range(completed):
                    total_imb += ring_imbalance[j]
                current_vpin = total_imb / float(completed)
                cur_buy = 0.0
                cur_sell = 0.0

        vpin_out[k] = current_vpin

    return vpin_out


def compute_basis_carry_metrics(
    spot_price: float,
    perp_mark_price: float,
    funding_rate_8h_pct: float,
    open_interest_usd: float,
    days_to_expiry: float = 30.0,
) -> dict[str, float]:
    safe_spot = max(float(spot_price), 1.0)
    safe_mark = max(float(perp_mark_price), 1.0)
    basis_bps = ((safe_mark - safe_spot) / safe_spot) * 1e4
    annualized_basis_pct = ((safe_mark - safe_spot) / safe_spot) * (365.0 / max(days_to_expiry, 1.0)) * 100.0
    funding_apr_pct = float(funding_rate_8h_pct) * 3.0 * 365.0
    return {
        "basis_bps": round(basis_bps, 2),
        "annualized_basis_pct": round(annualized_basis_pct, 2),
        "funding_apr_pct": round(funding_apr_pct, 2),
        "open_interest_usd": round(max(float(open_interest_usd), 0.0), 0),
    }


@dataclass(frozen=True)
class DeskEvent:
    id: str
    category: str
    source: str
    title: str
    summary: str
    image_url: str
    url: str
    timestamp: int
    verified_prob: float
    verification_badge: str
    bias_label: str
    desk_brief: str


class BayesianDeskVerifier:
    """Strictly causal Bayesian Log-Odds verifier for BTC news, TX events, and altcoin headlines."""

    def __init__(self, corroboration_window_sec: int = 1800) -> None:
        self.window_sec = corroboration_window_sec
        self._history: list[tuple[int, str, frozenset[str]]] = []

    @staticmethod
    def _tokenize(text: str) -> frozenset[str]:
        words = re.findall(r"[a-z0-9]{4,}", text.lower())
        stop = {"bitcoin", "crypto", "market", "price", "after", "with", "from", "that", "this"}
        return frozenset(w for w in words if w not in stop)

    @staticmethod
    def _polarity(text: str) -> float:
        low = text.lower()
        pos = sum(1 for w in BULLISH_TERMS if w in low)
        neg = sum(1 for w in BEARISH_TERMS if w in low)
        return 0.0 if (pos + neg) == 0 else float(np.clip((pos - neg) / float(pos + neg), -1.0, 1.0))

    def evaluate(
        self,
        *,
        category: str,
        source: str,
        title: str,
        summary: str,
        image_url: str,
        url: str,
        timestamp: int,
        has_onchain_tx: bool,
        kalman_z: float,
        vpin: float,
        funding_rate_pct: float,
        basis_bps: float,
    ) -> DeskEvent:
        prior = SOURCE_PRIORS.get(source, 0.62)
        for k, v in SOURCE_PRIORS.items():
            if k.lower() in source.lower():
                prior = max(prior, v)
        prior = float(np.clip(prior, 0.05, 0.98))
        log_odds = math.log(prior / (1.0 - prior))

        tokens = self._tokenize(f"{title} {summary}")
        self._history = [h for h in self._history if h[0] <= timestamp and (timestamp - h[0]) <= self.window_sec]

        corrob: set[str] = set()
        if tokens:
            for past_ts, past_src, past_tok in self._history:
                if past_src.lower() == source.lower() or past_ts > timestamp:
                    continue
                jaccard = len(tokens & past_tok) / (len(tokens | past_tok) + EPS)
                if jaccard >= 0.28:
                    corrob.add(past_src.lower())
        self._history.append((timestamp, source, tokens))

        log_odds += 0.85 * len(corrob)
        if has_onchain_tx:
            log_odds += 2.60
        log_odds += 0.45 * math.tanh(0.5 * abs(kalman_z) * (1.0 + vpin))
        prob = 1.0 / (1.0 + math.exp(-float(np.clip(log_odds, -8.0, 8.0))))

        if has_onchain_tx:
            badge = "TX VERIFIED"
        elif len(corrob) >= 1 and prob >= 0.82:
            badge = "MULTI-SOURCE VERIFIED"
        elif prob >= 0.80:
            badge = "TIER-1 VERIFIED"
        else:
            badge = "WIRE RUMOUR"

        pol = self._polarity(f"{title} {summary}")
        raw_score = 0.55 * pol + 0.30 * math.tanh(kalman_z) - 0.15 * math.tanh(funding_rate_pct / 0.03)
        if category == "ALTCOIN":
            raw_score -= 0.08 * math.tanh(basis_bps / 25.0)
        conv = float(np.clip(math.tanh(raw_score), -1.0, 1.0))
        bias = "BULLISH" if conv >= 0.18 else ("BEARISH" if conv <= -0.18 else "NEUTRAL")

        conf_pct = int(round(prob * 100))
        stance = (
            "Constructive momentum; check perp funding before adding leverage."
            if bias == "BULLISH"
            else ("Downside / liquidation pressure active; manage risk tightly." if bias == "BEARISH" else "Mixed flow; wait for directional impulse confirmation.")
        )
        brief = (
            f"{badge} ({conf_pct}%) via {source}. "
            f"BTC Perp Funding {funding_rate_pct:+.4f}%, Basis {basis_bps:+.1f} bps, VPIN {vpin * 100:.0f}%. {stance}"
        )

        default_img = IMG_TX_EVENT if category == "TX_EVENT" else (IMG_ALTCOIN if category == "ALTCOIN" else IMG_BTC_NEWS)
        safe_img = image_url if image_url.startswith("https://") else default_img
        evt_id = hashlib.sha1(f"{category}:{source}:{title[:80]}".encode("utf-8")).hexdigest()[:12]

        return DeskEvent(
            id=evt_id,
            category=category,
            source=source,
            title=title,
            summary=summary,
            image_url=safe_img,
            url=url,
            timestamp=timestamp,
            verified_prob=round(prob, 4),
            verification_badge=badge,
            bias_label=bias,
            desk_brief=brief,
        )


async def fetch_json(session: aiohttp.ClientSession, url: str, timeout: float = 8.0) -> Any:
    async with session.get(url, headers={"User-Agent": "BTC-Derivatives-Alt-Desk/1.0"}, timeout=aiohttp.ClientTimeout(total=timeout)) as r:
        r.raise_for_status()
        return await r.json()


async def fetch_text(session: aiohttp.ClientSession, url: str, timeout: float = 8.0) -> str:
    async with session.get(url, headers={"User-Agent": "BTC-Derivatives-Alt-Desk/1.0"}, timeout=aiohttp.ClientTimeout(total=timeout)) as r:
        r.raise_for_status()
        return await r.text()


def _extract_media_url(node: ET.Element) -> str:
    for tag in ("enclosure", "{http://search.yahoo.com/mrss/}content", "{http://search.yahoo.com/mrss/}thumbnail"):
        el = node.find(tag)
        if el is not None:
            candidate = (el.attrib.get("url") or "").strip()
            if candidate.startswith("https://"):
                return candidate
    return ""


async def collect_derivatives_and_tx(session: aiohttp.ClientSession) -> dict[str, Any]:
    ts_list: list[float] = []
    px_list: list[float] = []
    signed_usd: list[float] = []
    abs_usd: list[float] = []

    try:
        trades = await fetch_json(session, "https://api.exchange.coinbase.com/products/BTC-USD/trades?limit=250")
        for tr in reversed(trades):
            px = float(tr["price"])
            sz = float(tr["size"])
            ts = datetime.fromisoformat(tr["time"].replace("Z", "+00:00")).timestamp()
            usd = px * sz
            sign = 1.0 if tr.get("side") == "sell" else -1.0
            ts_list.append(ts)
            px_list.append(px)
            signed_usd.append(sign * usd)
            abs_usd.append(usd)
    except Exception:
        trades = await fetch_json(session, "https://data-api.binance.vision/api/v3/aggTrades?symbol=BTCUSDT&limit=250")
        for tr in trades:
            px = float(tr["p"])
            sz = float(tr["q"])
            ts = float(tr["T"]) / 1000.0
            usd = px * sz
            sign = -1.0 if tr["m"] else 1.0
            ts_list.append(ts)
            px_list.append(px)
            signed_usd.append(sign * usd)
            abs_usd.append(usd)

    spot_px = float(px_list[-1]) if px_list else 0.0
    mark_px = spot_px
    funding_pct = 0.005
    oi_usd = 0.0
    mark_iv_pct = 0.0

    try:
        kf = await fetch_json(session, "https://futures.kraken.com/derivatives/api/v3/tickers")
        for tk in kf.get("tickers", []):
            if tk.get("symbol") == "PF_XBTUSD":
                mark_px = float(tk.get("markPrice", mark_px))
                funding_pct = float(tk.get("fundingRate", 0.0)) * 100.0
                oi_usd = float(tk.get("openInterest", 0.0)) * mark_px
                break
    except Exception:
        pass

    try:
        idx = await fetch_json(session, "https://www.deribit.com/api/v2/public/get_index_price?index_name=btc_usd")
        idx_px = float((idx.get("result") or {}).get("index_price", 0.0))
        if idx_px > 0 and spot_px == 0:
            spot_px = idx_px
        vol_idx = await fetch_json(session, "https://www.deribit.com/api/v2/public/get_volatility_index_data?currency=BTC&resolution=1D")
        candles = (vol_idx.get("result") or {}).get("data") or []
        if candles:
            mark_iv_pct = float(candles[-1][4])
    except Exception:
        pass

    tx_events: list[dict[str, Any]] = []
    try:
        recent_txs = await fetch_json(session, "https://mempool.space/api/mempool/recent")
        for tx in recent_txs:
            btc_v = float(tx.get("value", 0.0)) / 1e8
            if btc_v >= 15.0:
                txid = str(tx.get("txid", ""))
                tx_events.append({
                    "txid": txid,
                    "btc": round(btc_v, 3),
                    "usd": round(btc_v * max(mark_px, spot_px), 0),
                })
    except Exception:
        pass

    ts_arr = np.asarray(ts_list, dtype=np.float64)
    px_arr = np.asarray(px_list, dtype=np.float64)
    su_arr = np.asarray(signed_usd, dtype=np.float64)
    au_arr = np.asarray(abs_usd, dtype=np.float64)

    mu_arr, _, z_arr = run_kalman_filter_1d(ts_arr, px_arr)
    _, casc_arr = run_hawkes_intensity(ts_arr, au_arr)
    vpin_arr = compute_causal_vpin(su_arr, bucket_usd=100_000.0, n_buckets=15)
    deriv = compute_basis_carry_metrics(
        spot_price=spot_px,
        perp_mark_price=mark_px,
        funding_rate_8h_pct=funding_pct,
        open_interest_usd=oi_usd,
    )

    return {
        "spot_price": round(spot_px, 2),
        "mark_price": round(mark_px, 2),
        "kalman_fair_price": round(math.exp(float(mu_arr[-1])), 2) if len(mu_arr) else round(spot_px, 2),
        "kalman_z": round(float(z_arr[-1]), 3) if len(z_arr) else 0.0,
        "cascade_prob": round(float(casc_arr[-1]), 4) if len(casc_arr) else 0.0,
        "vpin": round(float(vpin_arr[-1]), 4) if len(vpin_arr) else 0.25,
        "funding_rate_pct": round(funding_pct, 5),
        "mark_iv_pct": round(mark_iv_pct, 2),
        "basis_bps": deriv["basis_bps"],
        "annualized_basis_pct": deriv["annualized_basis_pct"],
        "funding_apr_pct": deriv["funding_apr_pct"],
        "open_interest_usd": deriv["open_interest_usd"],
        "tx_events": tx_events,
    }


async def collect_btc_and_alt_news(session: aiohttp.ClientSession) -> list[dict[str, Any]]:
    rss_feeds = {
        "CoinDesk": "https://www.coindesk.com/arc/outboundfeeds/rss/",
        "Cointelegraph": "https://cointelegraph.com/rss/tag/bitcoin",
        "Bitcoin Magazine": "https://bitcoinmagazine.com/.rss/full/",
    }
    raw_items: list[dict[str, Any]] = []

    for src, url in rss_feeds.items():
        try:
            xml_txt = await fetch_text(session, url)
            root = ET.fromstring(xml_txt)
            for node in root.findall(".//item")[:10]:
                title = html.unescape((node.findtext("title") or "").strip())
                desc_raw = html.unescape(re.sub(r"<[^>]+>", " ", node.findtext("description") or "")).strip()
                summary = re.sub(r"\s+", " ", desc_raw)[:210]
                img_url = _extract_media_url(node)
                link = (node.findtext("link") or "").strip()
                pub = (node.findtext("pubDate") or "").strip()
                if not title:
                    continue
                low = f"{title} {summary}".lower()
                is_btc = any(k in low for k in BTC_TERMS)
                is_alt = any(k in low for k in ALTCOIN_TERMS)
                if not (is_btc or is_alt):
                    continue
                cat = "ALTCOIN" if (is_alt and not is_btc) else "BTC_NEWS"
                try:
                    ts = int(parsedate_to_datetime(pub).timestamp())
                except Exception:
                    ts = int(time.time())
                raw_items.append({
                    "category": cat,
                    "source": src,
                    "title": title,
                    "summary": summary or title,
                    "image_url": img_url,
                    "url": link,
                    "timestamp": ts,
                })
        except Exception:
            continue

    for feed_cat, mapped_cat in (("BTC", "BTC_NEWS"), ("Altcoin", "ALTCOIN")):
        try:
            cc = await fetch_json(session, f"https://min-api.cryptocompare.com/data/v2/news/?lang=EN&categories={feed_cat}")
            for row in cc.get("Data", [])[:15]:
                title = html.unescape(str(row.get("title", "")).strip())
                body_clean = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", str(row.get("body", ""))))).strip()[:210]
                img = str(row.get("imageurl", "")).strip()
                if title:
                    raw_items.append({
                        "category": mapped_cat,
                        "source": str(row.get("source_info", {}).get("name") or "CryptoCompare"),
                        "title": title,
                        "summary": body_clean or title,
                        "image_url": img,
                        "url": str(row.get("url", "")),
                        "timestamp": int(row.get("published_on", int(time.time()))),
                    })
        except Exception:
            continue

    raw_items.sort(key=lambda x: x["timestamp"])
    return raw_items


async def build_snapshot(output_path: Path) -> dict[str, Any]:
    async with aiohttp.ClientSession() as session:
        deriv_data, raw_news = await asyncio.gather(
            collect_derivatives_and_tx(session),
            collect_btc_and_alt_news(session),
        )

    verifier = BayesianDeskVerifier()
    events: list[DeskEvent] = []
    seen: set[str] = set()

    for item in raw_news:
        evt = verifier.evaluate(
            category=item["category"],
            source=item["source"],
            title=item["title"],
            summary=item["summary"],
            image_url=item["image_url"],
            url=item["url"],
            timestamp=item["timestamp"],
            has_onchain_tx=False,
            kalman_z=deriv_data["kalman_z"],
            vpin=deriv_data["vpin"],
            funding_rate_pct=deriv_data["funding_rate_pct"],
            basis_bps=deriv_data["basis_bps"],
        )
        key = re.sub(r"\W+", "", item["title"].lower())[:65]
        if key not in seen:
            seen.add(key)
            events.append(evt)

    now_ts = int(time.time())
    for tx in deriv_data.get("tx_events", [])[:8]:
        events.append(
            verifier.evaluate(
                category="TX_EVENT",
                source="Mempool.space",
                title=f"BTC On-Chain Transfer: {tx['btc']} BTC (${tx['usd']:,.0f}) broadcast",
                summary=f"Transaction {tx['txid'][:18]}... detected on Bitcoin network.",
                image_url=IMG_TX_EVENT,
                url=f"https://mempool.space/tx/{tx['txid']}",
                timestamp=now_ts,
                has_onchain_tx=True,
                kalman_z=deriv_data["kalman_z"],
                vpin=deriv_data["vpin"],
                funding_rate_pct=deriv_data["funding_rate_pct"],
                basis_bps=deriv_data["basis_bps"],
            )
        )

    events.sort(key=lambda x: x.timestamp, reverse=True)
    clean_metrics = {k: v for k, v in deriv_data.items() if k != "tx_events"}
    payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "metrics": clean_metrics,
        "events": [asdict(e) for e in events[:45]],
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path("docs/desk_snapshot.json"))
    args = parser.parse_args()
    snap = asyncio.run(build_snapshot(args.output))
    print(f"Synced {len(snap['events'])} desk events | BTC=${snap['metrics']['spot_price']:,.2f}")
