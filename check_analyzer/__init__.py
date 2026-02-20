"""
Checkly Check Analyzer

A reusable tool for analyzing Checkly synthetic monitoring checks
against stakeholder-defined criteria.

Usage:
    from check_analyzer import CheckAnalyzer

    analyzer = CheckAnalyzer()
    results = analyzer.analyze_csv("path/to/checks.csv")
    analyzer.generate_report(results, "output_report.csv")

    # Get summary statistics
    summary = analyzer.get_summary(results)
    print(f"Pass rate: {summary['pass_rate']}")
"""

from .analyzer import CheckAnalyzer, CheckAnalysisResult
from .config import (
    MTTD_TARGET,
    MTTD_MULTIPLIER,
    REQUIRED_NA_LOCATIONS,
    REQUIRED_EU_LOCATIONS,
    REQUIRED_ASIA_LOCATIONS,
)
from .projection import calculate_projection, ProjectionResult

__all__ = [
    "CheckAnalyzer",
    "CheckAnalysisResult",
    "MTTD_TARGET",
    "MTTD_MULTIPLIER",
    "REQUIRED_NA_LOCATIONS",
    "REQUIRED_EU_LOCATIONS",
    "REQUIRED_ASIA_LOCATIONS",
    "calculate_projection",
    "ProjectionResult",
]

__version__ = "1.0.0"
