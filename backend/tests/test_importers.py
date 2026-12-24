"""Tests for offline Yahoo, Stooq, and Binance archive CSV importers."""

from __future__ import annotations

from pathlib import Path

import pytest

from quantcheck.data.importers import ArchiveInput, convert_archives_to_quantcheck
from quantcheck.data.importers import main as importer_cli_main
from quantcheck.data.loader import DataValidationError


def test_yahoo_archive_import_with_adj_close_and_delisting(tmp_path: Path) -> None:
    y1 = tmp_path / "aapl.csv"
    y1.write_text(
        "Date,Open,High,Low,Close,Adj Close,Volume\n"
        "2024-01-02,100.0,104.0,99.0,102.0,51.0,1000\n"
        "2024-01-03,102.0,105.0,101.0,104.0,52.0,1200\n"
        "2024-01-04,104.0,106.0,103.0,105.0,52.5,900\n",
        encoding="utf-8",
    )
    y2 = tmp_path / "oldco.csv"
    y2.write_text(
        "Date,Open,High,Low,Close,Adj Close,Volume\n"
        "2024-01-02,20.0,21.0,19.0,20.5,20.5,500\n"
        "2024-01-03,20.5,21.0,18.0,18.5,18.5,800\n",
        encoding="utf-8",
    )

    out_dir = tmp_path / "qc_yahoo"
    bundle = convert_archives_to_quantcheck(
        [
            ArchiveInput(symbol="AAPL", path=y1),
            ArchiveInput(
                symbol="OLDCO",
                path=y2,
                is_delisted=True,
                delisting_return=-0.40,
                delisting_reason="bankruptcy",
            ),
        ],
        fmt="yahoo",
        asset_class="equities",
        output_dir=out_dir,
        dataset_name="yahoo_test",
    )
    assert bundle.n_assets == 2
    assert bundle.n_bars == 3
    assert bundle.delisted_count == 1
    assert bundle.annualization_factor == 252
    assert (out_dir / "ohlcv.csv").exists()
    assert (out_dir / "universe.csv").exists()

    # Causal ADV on bar 0 equals bar 0 dollar volume (51.0 * 1000 = 51,000)
    aapl = bundle.ohlcv[bundle.ohlcv["symbol"] == "AAPL"].sort_values("timestamp")
    assert aapl["close"].iloc[0] == pytest.approx(51.0)
    assert aapl["adv"].iloc[0] == pytest.approx(51_000.0)


def test_binance_headerless_and_stooq_cli_import(tmp_path: Path) -> None:
    b_csv = tmp_path / "btcusdt.csv"
    b_csv.write_text(
        "1704067200000,42000.0,42500.0,41800.0,42300.0,100.5,1704153599999,4240000,500,50,2100000,0\n"
        "1704153600000,42300.0,43100.0,42100.0,42900.0,120.0,1704239999999,5100000,600,60,2550000,0\n",
        encoding="utf-8",
    )
    b_bundle = convert_archives_to_quantcheck(
        [ArchiveInput(symbol="BTCUSDT", path=b_csv)],
        fmt="binance",
        asset_class="crypto",
        dataset_name="binance_test",
    )
    assert b_bundle.annualization_factor == 365
    assert b_bundle.n_bars == 2
    assert b_bundle.ohlcv["spread_bps"].iloc[0] == pytest.approx(5.0)

    s_csv = tmp_path / "spy.csv"
    s_csv.write_text(
        "Date,Open,High,Low,Close,Volume\n"
        "2024-01-02,470,475,468,472,10000\n"
        "2024-01-03,472,476,470,475,11000\n",
        encoding="utf-8",
    )
    out_stooq = tmp_path / "stooq_out"
    rc = importer_cli_main(
        [
            "--format",
            "stooq",
            "--asset-class",
            "equities",
            "--input",
            f"SPY={s_csv}",
            "--output-dir",
            str(out_stooq),
            "--name",
            "stooq_spy",
        ]
    )
    assert rc == 0
    assert (out_stooq / "ohlcv.csv").exists()


def test_importer_rejects_empty_input(tmp_path: Path) -> None:
    empty = tmp_path / "empty.csv"
    empty.write_text("Date,Open,High,Low,Close,Volume\n", encoding="utf-8")
    with pytest.raises(DataValidationError, match="empty"):
        convert_archives_to_quantcheck(
            [ArchiveInput(symbol="BAD", path=empty)],
            fmt="stooq",
            asset_class="equities",
        )
