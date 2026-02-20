"""
Command-line interface for Checkly check analysis.

Usage:
    python -m check_analyzer.cli input.csv -o report.csv
    python -m check_analyzer.cli input1.csv input2.csv -o combined_report.csv
    python -m check_analyzer.cli input.csv --review-only
"""

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

from .analyzer import CheckAnalyzer, CheckAnalysisResult
from .config import MTTD_TARGET, MTTD_MULTIPLIER
from .file_config import resolve_csv_inputs


@dataclass
class FileAnalysisSummary:
    """Summary statistics for a single file."""
    source_file: str
    total_checks: int = 0
    active_checks: int = 0
    inactive_checks: int = 0
    requires_review: int = 0
    passing: int = 0
    pass_rate: str = "N/A"
    meets_mttd_target: int = 0
    parallel_enabled: int = 0
    na_complete: int = 0
    eu_complete: int = 0
    asia_complete: int = 0
    all_regions_complete: int = 0
    results: list = None

    def __post_init__(self):
        if self.results is None:
            self.results = []


def get_file_summary(results: list[CheckAnalysisResult], source_file: str) -> FileAnalysisSummary:
    """Generate summary for a single file's results."""
    summary = FileAnalysisSummary(source_file=source_file, results=results)

    summary.total_checks = len(results)
    summary.active_checks = sum(1 for r in results if r.is_active)
    summary.inactive_checks = summary.total_checks - summary.active_checks
    summary.requires_review = sum(1 for r in results if r.requires_review)
    summary.passing = summary.total_checks - summary.requires_review
    summary.pass_rate = f"{(summary.passing / summary.total_checks * 100):.1f}%" if summary.total_checks > 0 else "N/A"
    summary.meets_mttd_target = sum(1 for r in results if r.meets_mttd_target)
    summary.parallel_enabled = sum(1 for r in results if r.parallel)
    summary.na_complete = sum(1 for r in results if r.na_complete)
    summary.eu_complete = sum(1 for r in results if r.eu_complete)
    summary.asia_complete = sum(1 for r in results if r.asia_complete)
    summary.all_regions_complete = sum(1 for r in results if r.na_complete and r.eu_complete and r.asia_complete)

    return summary


def combine_summaries(summaries: list[FileAnalysisSummary]) -> FileAnalysisSummary:
    """Combine multiple file summaries into a total."""
    combined = FileAnalysisSummary(source_file="COMBINED TOTAL")

    for s in summaries:
        combined.total_checks += s.total_checks
        combined.active_checks += s.active_checks
        combined.inactive_checks += s.inactive_checks
        combined.requires_review += s.requires_review
        combined.passing += s.passing
        combined.meets_mttd_target += s.meets_mttd_target
        combined.parallel_enabled += s.parallel_enabled
        combined.na_complete += s.na_complete
        combined.eu_complete += s.eu_complete
        combined.asia_complete += s.asia_complete
        combined.all_regions_complete += s.all_regions_complete
        combined.results.extend(s.results)

    combined.pass_rate = f"{(combined.passing / combined.total_checks * 100):.1f}%" if combined.total_checks > 0 else "N/A"

    return combined


def generate_file_section(summary: FileAnalysisSummary) -> list[str]:
    """Generate report section for a single file summary."""
    return [
        f"SOURCE: {summary.source_file}",
        "-" * 70,
        f"  Total checks:           {summary.total_checks}",
        f"    Active:               {summary.active_checks}",
        f"    Inactive:             {summary.inactive_checks}",
        "",
        f"  Compliance Status:",
        f"    Requires review:      {summary.requires_review}",
        f"    Passing:              {summary.passing}",
        f"    Pass rate:            {summary.pass_rate}",
        "",
        f"  Criteria Breakdown:",
        f"    Meets MTTD target:    {summary.meets_mttd_target} / {summary.total_checks}",
        f"    Parallel enabled:     {summary.parallel_enabled} / {summary.total_checks}",
        f"    NA coverage:          {summary.na_complete} / {summary.total_checks}",
        f"    EU coverage:          {summary.eu_complete} / {summary.total_checks}",
        f"    Asia coverage:        {summary.asia_complete} / {summary.total_checks}",
        f"    All regions:          {summary.all_regions_complete} / {summary.total_checks}",
        "",
    ]


def generate_analysis_report(
    per_file_summaries: list[FileAnalysisSummary],
    combined: FileAnalysisSummary,
    mttd_target: float,
    output_path: str = None
) -> str:
    """Generate a formatted analysis report with per-file breakdown."""

    lines = [
        "=" * 70,
        "CHECK ANALYSIS: COMPLIANCE REVIEW",
        "=" * 70,
        "",
        "ANALYSIS SETTINGS:",
        f"  MTTD target:            {mttd_target} minutes",
        f"  Required frequency:     <= {mttd_target / MTTD_MULTIPLIER:.0f} minutes",
        "",
        "=" * 70,
        "PER-ACCOUNT BREAKDOWN",
        "=" * 70,
        "",
    ]

    # Add per-file sections
    for file_summary in per_file_summaries:
        lines.extend(generate_file_section(file_summary))

    # Add combined totals if multiple files
    if len(per_file_summaries) > 1:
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


def generate_single_file_report(summary: FileAnalysisSummary, mttd_target: float) -> str:
    """Generate a formatted analysis report for a single file."""
    lines = [
        "=" * 70,
        "CHECK ANALYSIS: COMPLIANCE REVIEW",
        "=" * 70,
        "",
        "ANALYSIS SETTINGS:",
        f"  MTTD target:            {mttd_target} minutes",
        f"  Required frequency:     <= {mttd_target / MTTD_MULTIPLIER:.0f} minutes",
        "",
        "=" * 70,
        "",
    ]
    lines.extend(generate_file_section(summary))
    lines.append("=" * 70)
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(
        description="Analyze Checkly checks against stakeholder monitoring criteria.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
    # Analyze single file
    python -m check_analyzer.cli result_data/apis_locations_results.csv

    # Analyze multiple files (generates separate reports per file)
    python -m check_analyzer.cli result_data/*.csv

    # Show only checks requiring review
    python -m check_analyzer.cli input.csv --review-only

    # Custom MTTD target
    python -m check_analyzer.cli input.csv --mttd-target 10

    # Specify output directory
    python -m check_analyzer.cli input.csv --output-dir results/
        """,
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
        "--review-only",
        action="store_true",
        help="Only include checks that require review in output",
    )

    parser.add_argument(
        "--mttd-target",
        type=float,
        default=MTTD_TARGET,
        help=f"Target MTTD in minutes (default: {MTTD_TARGET})",
    )

    parser.add_argument(
        "--mttd-multiplier",
        type=float,
        default=MTTD_MULTIPLIER,
        help=f"MTTD calculation multiplier (default: {MTTD_MULTIPLIER})",
    )

    parser.add_argument(
        "--summary",
        action="store_true",
        help="Print summary statistics to console",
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

    # Initialize analyzer with custom settings
    analyzer = CheckAnalyzer(
        max_frequency=args.mttd_target / args.mttd_multiplier,
        mttd_multiplier=args.mttd_multiplier,
    )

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
            print(f"Analyzing: {input_path}")

        try:
            results = analyzer.analyze_csv(input_path)
            file_summary = get_file_summary(results, input_path.name)

            # Generate output filenames based on input filename
            base_name = input_path.stem
            csv_output = output_dir / f"{base_name}_analysis.csv"
            txt_output = output_dir / f"{base_name}_analysis_report.txt"

            # Generate CSV report
            analyzer.generate_report(
                results,
                str(csv_output),
                include_passing=not args.review_only,
            )

            # Generate text report
            report = generate_single_file_report(file_summary, args.mttd_target)
            with open(txt_output, "w", encoding="utf-8") as f:
                f.write(report)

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
