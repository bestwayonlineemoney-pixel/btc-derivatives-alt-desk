from __future__ import annotations

import numpy as np

from quant_news_engine import (
    BayesianDeskVerifier,
    compute_basis_carry_metrics,
    compute_causal_vpin,
    run_hawkes_intensity,
    run_kalman_filter_1d,
)


def test_strict_prefix_invariance() -> None:
    rng = np.random.default_rng(7)
    n = 300
    cutoff = 160

    ts = np.cumsum(rng.exponential(1.0, size=n))
    px_base = 88_000.0 * np.exp(np.cumsum(rng.normal(0.0, 5e-4, size=n)))
    flow_base = rng.normal(0.0, 80_000.0, size=n)

    px_shock = px_base.copy()
    px_shock[cutoff:] *= 1.35
    flow_shock = flow_base.copy()
    flow_shock[cutoff:] = -5_000_000.0

    mu_a, _, z_a = run_kalman_filter_1d(ts, px_base)
    mu_b, _, z_b = run_kalman_filter_1d(ts, px_shock)
    _, casc_a = run_hawkes_intensity(ts, np.abs(flow_base))
    _, casc_b = run_hawkes_intensity(ts, np.abs(flow_shock))
    vp_a = compute_causal_vpin(flow_base, bucket_usd=100_000.0, n_buckets=12)
    vp_b = compute_causal_vpin(flow_shock, bucket_usd=100_000.0, n_buckets=12)

    np.testing.assert_allclose(mu_a[:cutoff], mu_b[:cutoff], rtol=0.0, atol=0.0)
    np.testing.assert_allclose(z_a[:cutoff], z_b[:cutoff], rtol=0.0, atol=0.0)
    np.testing.assert_allclose(casc_a[:cutoff], casc_b[:cutoff], rtol=0.0, atol=0.0)
    np.testing.assert_allclose(vp_a[:cutoff], vp_b[:cutoff], rtol=0.0, atol=0.0)

    deriv = compute_basis_carry_metrics(88000.0, 88088.0, 0.01, 2_500_000_000.0)
    assert deriv["basis_bps"] == 10.0

    ver = BayesianDeskVerifier()
    ev = ver.evaluate(
        category="ALTCOIN",
        source="CoinDesk",
        title="Solana DeFi volume surges alongside ETH staking inflows",
        summary="Altcoin liquidity picks up.",
        image_url="",
        url="",
        timestamp=1_700_000_000,
        has_onchain_tx=False,
        kalman_z=1.1,
        vpin=0.35,
        funding_rate_pct=0.01,
        basis_bps=10.0,
    )
    assert ev.category == "ALTCOIN"
    print("PASS: Zero-lookahead prefix invariance & derivatives/altcoin logic verified.")


if __name__ == "__main__":
    test_strict_prefix_invariance()
