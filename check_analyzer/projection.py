"""
Projection comparison: Current state vs Full compliance.

Calculates total check runs (a proxy for cost/usage) comparing:
- Current state: actual locations and frequencies
- Projected state: full compliance with all required locations and target frequency

Formula:
  runs_per_day = 1440 / frequency  (frequency is in minutes)
  annual_credits = locations * runs_per_day * 365
  For BROWSER checks: multiply by 23 (browser credit multiplier)

Usage:
    python -m check_analyzer.projection result_data/apis_locations_results.csv
"""

import csv
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .file_config import resolve_csv_inputs

# =============================================================================
# EDITABLE PROJECTION SETTINGS
# Update these based on stakeholder feedback
# =============================================================================

# Target frequency for full compliance (minutes)
TARGET_FREQUENCY = 2  # 2 min frequency = 5 min MTTD

# Required locations for full compliance (17 total)
PROJECTION_REQUIRED_LOCATIONS = {
    # North America (5)
    "us-east-1",
    "us-east-2",
    "us-west-1",
    "us-west-2",
    "ca-central-1",
    # EU/EMEA (6)
    "eu-west-1",
    "eu-central-1",
    "eu-west-2",
    "eu-west-3",
    "me-south-1",
    "af-south-1",
    # Asia Pacific (6)
    "ap-southeast-1",
    "ap-northeast-1",
    "ap-southeast-2",
    "ap-south-1",
    "ap-northeast-2",
    "ap-east-1",
}

# Browser check multiplier
BROWSER_MULTIPLIER = 23

# =============================================================================


# Valid check types we process
VALID_CHECK_TYPES = {"API", "BROWSER", "MULTI_STEP"}


@dataclass
class ProjectionResult:
    """Projection results for a single file or combined."""

    # Source identifier
    source_file: str = ""

    # Check counts
    total_checks: int = 0
    api_checks: int = 0
    browser_checks: int = 0
    multistep_checks: int = 0
    skipped_checks: int = 0  # Unknown check types

    # Current state (calculated from frequency)
    current_annual_runs: float = 0
    current_api_runs: float = 0
    current_browser_runs: float = 0
    current_multistep_runs: float = 0

    # Actual state (from total_results in CSV)
    actual_annual_runs: float = 0
    actual_api_runs: float = 0
    actual_browser_runs: float = 0

    # Projected state (full compliance)
    projected_annual_runs: float = 0
    projected_api_runs: float = 0
    projected_browser_runs: float = 0
    projected_multistep_runs: float = 0

    # Delta
    delta_annual_runs: float = 0
    delta_api_runs: float = 0
    delta_browser_runs: float = 0
    delta_multistep_runs: float = 0
    delta_percentage: float = 0

    # Variance (actual vs calculated)
    variance_percentage: float = 0


def parse_locations(locations_str: str) -> list:
    """Parse locations from CSV string format."""
    if not locations_str or locations_str == "[]":
        return []
    try:
        import json
        cleaned = locations_str.replace('""', '"')
        return json.loads(cleaned)
    except:
        import re
        return re.findall(r'[a-z]{2}-[a-z]+-\d', locations_str)


def parse_frequency(value: str) -> float:
    """Parse frequency, default to 10 if invalid."""
    try:
        freq = float(value)
        return freq if freq > 0 else 10
    except:
        return 10


def calculate_annual_credits(num_locations: int, runs_per_day: float, is_browser: bool) -> float:
    """
    Calculate annual credits from runs per day.

    Formula: locations * runs_per_day * 365 * [23 if browser]

    Credits are counted per execution per location.
    """
    annual = num_locations * runs_per_day * 365

    if is_browser:
        annual *= BROWSER_MULTIPLIER

    return annual


def calculate_projected_credits(num_locations: int, frequency: float, is_browser: bool) -> float:
    """
    Calculate projected annual credits based on target frequency.

    Formula: locations * (1440 / frequency) * 365 * [23 if browser]
    """
    if frequency <= 0:
        frequency = 10  # Default fallback

    runs_per_day = 1440 / frequency
    return calculate_annual_credits(num_locations, runs_per_day, is_browser)


def calculate_projection_for_file(csv_path: str, config=None) -> ProjectionResult:
    """
    Calculate current vs projected totals for a single CSV file.

    Args:
        csv_path: Path to CSV file
        config: Optional FileConfig with target frequency and locations.
                If not provided, uses global defaults.

    Returns:
        ProjectionResult for this file
    """
    result = ProjectionResult()
    result.source_file = Path(csv_path).name

    # Use config values if provided, otherwise fall back to global defaults
    if config is not None:
        target_frequency = config.max_frequency
        target_location_count = config.get_total_required_locations()
    else:
        target_frequency = TARGET_FREQUENCY
        target_location_count = len(PROJECTION_REQUIRED_LOCATIONS)

    with open(csv_path, "r", encoding="utf-8") as f:
        reader = csv.reader(f)
        headers = next(reader)

        for row in reader:
            if len(row) < 12:
                continue

            checktype = row[2].upper().strip()

            # Skip unknown check types
            if checktype not in VALID_CHECK_TYPES:
                result.skipped_checks += 1
                continue

            frequency = parse_frequency(row[4])
            check_locations = parse_locations(row[5])
            group_locations = parse_locations(row[10])

            # Get total_requests for MULTI_STEP (column 17)
            total_requests = 0
            if len(row) > 17 and row[17]:
                try:
                    total_requests = int(row[17])
                except ValueError:
                    total_requests = 0

            # Get total_results for actual comparison (column 18)
            total_results = 0
            if len(row) > 18 and row[18]:
                try:
                    total_results = int(row[18])
                except ValueError:
                    total_results = 0

            # Apply override logic for locations
            if group_locations:
                effective_locations = group_locations
            else:
                effective_locations = check_locations

            num_locations = len(effective_locations)

            # Calculate based on check type
            if checktype == "MULTI_STEP":
                # MULTI_STEP: total_requests per day × 365
                # (total_requests is already daily, just annualize it)
                current_runs = total_requests * 365
                projected_runs = total_requests * 365  # Same for projected (no location/frequency change)
                actual_runs = current_runs  # No location multiplier for MULTI_STEP

                result.multistep_checks += 1
                result.current_multistep_runs += current_runs
                result.projected_multistep_runs += projected_runs

            elif checktype == "BROWSER":
                current_runs = calculate_projected_credits(num_locations, frequency, is_browser=True)
                projected_runs = calculate_projected_credits(target_location_count, target_frequency, is_browser=True)
                # Actual: total_results × locations × 365 × 23
                actual_runs = total_results * num_locations * 365 * BROWSER_MULTIPLIER

                result.browser_checks += 1
                result.current_browser_runs += current_runs
                result.projected_browser_runs += projected_runs
                result.actual_browser_runs += actual_runs

            else:  # API
                current_runs = calculate_projected_credits(num_locations, frequency, is_browser=False)
                projected_runs = calculate_projected_credits(target_location_count, target_frequency, is_browser=False)
                # Actual: total_results × locations × 365
                actual_runs = total_results * num_locations * 365

                result.api_checks += 1
                result.current_api_runs += current_runs
                result.projected_api_runs += projected_runs
                result.actual_api_runs += actual_runs

            # Aggregate totals
            result.total_checks += 1
            result.current_annual_runs += current_runs
            result.projected_annual_runs += projected_runs
            result.actual_annual_runs += actual_runs

    # Calculate deltas (projected vs calculated current)
    result.delta_annual_runs = result.projected_annual_runs - result.current_annual_runs
    result.delta_api_runs = result.projected_api_runs - result.current_api_runs
    result.delta_browser_runs = result.projected_browser_runs - result.current_browser_runs
    result.delta_multistep_runs = result.projected_multistep_runs - result.current_multistep_runs

    if result.current_annual_runs > 0:
        result.delta_percentage = (result.delta_annual_runs / result.current_annual_runs) * 100

    # Calculate variance (actual vs calculated)
    if result.current_annual_runs > 0:
        result.variance_percentage = ((result.actual_annual_runs - result.current_annual_runs) / result.current_annual_runs) * 100

    return result


def calculate_projection(csv_paths: list[str]) -> tuple[list[ProjectionResult], ProjectionResult]:
    """
    Calculate current vs projected totals from CSV files.

    Args:
        csv_paths: List of paths to CSV files

    Returns:
        Tuple of (per-file results list, combined totals)
    """
    per_file_results = []
    combined = ProjectionResult(source_file="COMBINED TOTAL")

    for csv_path in csv_paths:
        file_result = calculate_projection_for_file(csv_path)
        per_file_results.append(file_result)

        # Aggregate into combined
        combined.total_checks += file_result.total_checks
        combined.api_checks += file_result.api_checks
        combined.browser_checks += file_result.browser_checks
        combined.current_annual_runs += file_result.current_annual_runs
        combined.current_api_runs += file_result.current_api_runs
        combined.current_browser_runs += file_result.current_browser_runs
        combined.projected_annual_runs += file_result.projected_annual_runs
        combined.projected_api_runs += file_result.projected_api_runs
        combined.projected_browser_runs += file_result.projected_browser_runs

    # Calculate combined deltas
    combined.delta_annual_runs = combined.projected_annual_runs - combined.current_annual_runs
    combined.delta_api_runs = combined.projected_api_runs - combined.current_api_runs
    combined.delta_browser_runs = combined.projected_browser_runs - combined.current_browser_runs

    if combined.current_annual_runs > 0:
        combined.delta_percentage = (combined.delta_annual_runs / combined.current_annual_runs) * 100

    return per_file_results, combined


def format_number(n: float) -> str:
    """Format large numbers with commas."""
    return f"{n:,.0f}"


def generate_file_section(result: ProjectionResult) -> list[str]:
    """Generate report section for a single file/result."""
    return [
        f"SOURCE: {result.source_file}",
        "-" * 70,
        f"  Checks:       {result.total_checks} total ({result.api_checks} API, {result.browser_checks} Browser)",
        "",
        f"  Current:      {format_number(result.current_annual_runs):>20} annual credits",
        f"    API:        {format_number(result.current_api_runs):>20}",
        f"    Browser:    {format_number(result.current_browser_runs):>20}",
        "",
        f"  Projected:    {format_number(result.projected_annual_runs):>20} annual credits",
        f"    API:        {format_number(result.projected_api_runs):>20}",
        f"    Browser:    {format_number(result.projected_browser_runs):>20}",
        "",
        f"  Delta:        {'+' if result.delta_annual_runs >= 0 else ''}{format_number(result.delta_annual_runs):>20} ({result.delta_percentage:+.1f}%)",
        "",
    ]


def generate_projection_report(
    per_file_results: list[ProjectionResult],
    combined: ProjectionResult,
    output_path: str = None
) -> str:
    """Generate a formatted projection report with per-file breakdown."""

    lines = [
        "=" * 70,
        "PROJECTION COMPARISON: CURRENT STATE vs FULL COMPLIANCE",
        "=" * 70,
        "",
        "PROJECTION SETTINGS:",
        f"  Target frequency:     {TARGET_FREQUENCY} minutes",
        f"  Target locations:     {len(PROJECTION_REQUIRED_LOCATIONS)} locations",
        f"  Browser multiplier:   {BROWSER_MULTIPLIER}x",
        "",
        "=" * 70,
        "PER-ACCOUNT BREAKDOWN",
        "=" * 70,
        "",
    ]

    # Add per-file sections
    for file_result in per_file_results:
        lines.extend(generate_file_section(file_result))

    # Add combined totals if multiple files
    if len(per_file_results) > 1:
        lines.extend([
            "=" * 70,
            "COMBINED TOTALS",
            "=" * 70,
            "",
        ])
        lines.extend(generate_file_section(combined))

    lines.append("=" * 70)

    report = "\n".join(lines)

    if output_path:
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(report)

    return report


def save_projection_csv(
    per_file_results: list[ProjectionResult],
    combined: ProjectionResult,
    output_path: str
):
    """Save projection results to CSV for further analysis."""

    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            "source_file",
            "total_checks",
            "api_checks",
            "browser_checks",
            "current_annual_credits",
            "current_api_credits",
            "current_browser_credits",
            "projected_annual_credits",
            "projected_api_credits",
            "projected_browser_credits",
            "delta_annual_credits",
            "delta_pct"
        ])

        # Write per-file rows
        for result in per_file_results:
            writer.writerow([
                result.source_file,
                result.total_checks,
                result.api_checks,
                result.browser_checks,
                result.current_annual_runs,
                result.current_api_runs,
                result.current_browser_runs,
                result.projected_annual_runs,
                result.projected_api_runs,
                result.projected_browser_runs,
                result.delta_annual_runs,
                f"{result.delta_percentage:.1f}%"
            ])

        # Write combined row if multiple files
        if len(per_file_results) > 1:
            writer.writerow([
                "COMBINED_TOTAL",
                combined.total_checks,
                combined.api_checks,
                combined.browser_checks,
                combined.current_annual_runs,
                combined.current_api_runs,
                combined.current_browser_runs,
                combined.projected_annual_runs,
                combined.projected_api_runs,
                combined.projected_browser_runs,
                combined.delta_annual_runs,
                f"{combined.delta_percentage:.1f}%"
            ])


def generate_single_file_report(result: ProjectionResult) -> str:
    """Generate a formatted projection report for a single file."""
    lines = [
        "=" * 70,
        "PROJECTION COMPARISON: CURRENT STATE vs FULL COMPLIANCE",
        "=" * 70,
        "",
        "PROJECTION SETTINGS:",
        f"  Target frequency:     {TARGET_FREQUENCY} minutes",
        f"  Target locations:     {len(PROJECTION_REQUIRED_LOCATIONS)} locations",
        f"  Browser multiplier:   {BROWSER_MULTIPLIER}x",
        "",
        "=" * 70,
        "",
    ]
    lines.extend(generate_file_section(result))
    lines.append("=" * 70)
    return "\n".join(lines)


def save_single_projection_csv(result: ProjectionResult, output_path: str):
    """Save a single file's projection results to CSV."""
    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            "source_file",
            "total_checks",
            "api_checks",
            "browser_checks",
            "current_annual_credits",
            "current_api_credits",
            "current_browser_credits",
            "projected_annual_credits",
            "projected_api_credits",
            "projected_browser_credits",
            "delta_annual_credits",
            "delta_pct"
        ])
        writer.writerow([
            result.source_file,
            result.total_checks,
            result.api_checks,
            result.browser_checks,
            result.current_annual_runs,
            result.current_api_runs,
            result.current_browser_runs,
            result.projected_annual_runs,
            result.projected_api_runs,
            result.projected_browser_runs,
            result.delta_annual_runs,
            f"{result.delta_percentage:.1f}%"
        ])


def main():
    """CLI entry point."""
    import argparse

    parser = argparse.ArgumentParser(
        description="Compare current annual credits vs projected full compliance."
    )
    parser.add_argument(
        "input_files",
        nargs="+",
        help="Input CSV file(s) to analyze",
    )
    parser.add_argument(
        "--output-dir",
        default=".",
        help="Output directory for reports (default: current directory)",
    )
    parser.add_argument(
        "--summary",
        action="store_true",
        help="Print summary to console",
    )
    parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="Verbose output",
    )

    args = parser.parse_args()

    # Resolve directories to CSV files
    resolved_inputs = resolve_csv_inputs(args.input_files)
    if not resolved_inputs:
        print("Error: No CSV files found in the provided paths.", file=sys.stderr)
        sys.exit(1)

    # Default --output-dir to the directory when a single directory is passed
    if args.output_dir == "." and len(args.input_files) == 1 and Path(args.input_files[0]).is_dir():
        output_dir = Path(args.input_files[0])
    else:
        output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    # Process each file separately
    for input_path in resolved_inputs:

        if not input_path.exists():
            print(f"Error: File not found: {input_path}", file=sys.stderr)
            continue

        if args.verbose:
            print(f"Processing: {input_path}")

        try:
            result = calculate_projection_for_file(str(input_path))

            # Generate output filenames based on input filename
            base_name = input_path.stem
            csv_output = output_dir / f"{base_name}_projection.csv"
            txt_output = output_dir / f"{base_name}_projection_report.txt"

            # Generate text report
            report = generate_single_file_report(result)
            with open(txt_output, "w", encoding="utf-8") as f:
                f.write(report)

            # Generate CSV
            save_single_projection_csv(result, str(csv_output))

            print(f"Generated: {csv_output}")
            print(f"Generated: {txt_output}")

            # Print summary if requested
            if args.summary or args.verbose:
                print(report)

        except Exception as e:
            print(f"Error processing {input_path}: {e}", file=sys.stderr)
            continue


if __name__ == "__main__":
    main()
