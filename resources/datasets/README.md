# Datasets (`resources/datasets/`)

Synthetic, anonymized, and deterministic sample OHLCV & point-in-time universe fixtures for QuantCheck testing and demos.

- **No proprietary vendor dumps or secrets** belong in git.
- Large historical datasets should be stored outside the repo or ignored locally and referenced by schema/checksum.
- Planned fixture families (Stage 2+):
  - `equities_pit_sample/` — daily OHLCV with explicit delisting events (`terminal_return = -1.0` and merger cases)
  - `crypto_24x7_sample/` — 24/7 spot/perp bars with weekend liquidity regimes and delisted token pairs
