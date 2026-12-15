"""Deterministic dataset generator for QuantCheck sample fixtures."""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from quantcheck.data.synthetic import (  # noqa: E402
    generate_crypto_24x7_sample,
    generate_equities_pit_sample,
)


def main() -> None:
    datasets_dir = Path(__file__).resolve().parent
    eq_dir = datasets_dir / "equities_pit_sample"
    cr_dir = datasets_dir / "crypto_24x7_sample"

    eq_bundle = generate_equities_pit_sample(seed=42, output_dir=eq_dir)
    cr_bundle = generate_crypto_24x7_sample(seed=1337, output_dir=cr_dir)

    print(
        f"Generated equities_pit_sample: assets={eq_bundle.n_assets}, "
        f"bars={eq_bundle.n_bars}, delisted={eq_bundle.delisted_count}, "
        f"checksum={eq_bundle.checksum[:12]}"
    )
    print(
        f"Generated crypto_24x7_sample: assets={cr_bundle.n_assets}, "
        f"bars={cr_bundle.n_bars}, delisted={cr_bundle.delisted_count}, "
        f"checksum={cr_bundle.checksum[:12]}"
    )


if __name__ == "__main__":
    main()
