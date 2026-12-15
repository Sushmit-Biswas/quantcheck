"""Automated 18-strategy empirical benchmark suite and report generator."""

from quantcheck.benchmark.report_builder import (
    build_benchmark_json,
    build_benchmark_markdown,
    write_benchmark_outputs,
)
from quantcheck.benchmark.runner import run_benchmark_suite

__all__ = [
    "build_benchmark_json",
    "build_benchmark_markdown",
    "run_benchmark_suite",
    "write_benchmark_outputs",
]
