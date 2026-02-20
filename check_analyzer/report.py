"""
Combined Report Generator

Generates unified HTML and PDF reports combining analysis and projection data.
Supports per-file configuration via .config.json files.

Usage:
    python -m check_analyzer.report result_data/*.csv --output-dir result_data
"""

import csv
import json
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional

from .config import LOCATION_NAMES, ALL_CHECKLY_LOCATIONS, SA_LOCATIONS, MTTD_MULTIPLIER
from .file_config import load_file_config, FileConfig, AVAILABLE_NA, AVAILABLE_EU, AVAILABLE_ASIA, AVAILABLE_SA, resolve_csv_inputs
from .projection import calculate_projection_for_file, BROWSER_MULTIPLIER


# Required CSV columns (by index)
REQUIRED_COLUMNS = {
    0: 'checkid',
    2: 'checktype',
    4: 'frequency',
    5: 'check_locations',
    6: 'check_runparallel',
    7: 'check_activated',
    10: 'group_locations',
    11: 'group_runparallel',
}

MIN_COLUMNS = 12


class ValidationError(Exception):
    """Raised when input validation fails."""
    pass


def validate_csv_file(csv_path: str) -> list:
    """
    Validate CSV file exists and has required structure.

    Returns list of validation warnings (non-fatal issues).
    Raises ValidationError for fatal issues.
    """
    path = Path(csv_path)
    warnings = []

    # Check file exists
    if not path.exists():
        raise ValidationError(f"CSV file not found: {csv_path}")

    # Check file is readable and has content
    try:
        with open(csv_path, 'r', encoding='utf-8') as f:
            reader = csv.reader(f)

            # Check headers exist
            try:
                headers = next(reader)
            except StopIteration:
                raise ValidationError(f"CSV file is empty: {csv_path}")

            # Check minimum columns
            if len(headers) < MIN_COLUMNS:
                raise ValidationError(
                    f"CSV has {len(headers)} columns, need at least {MIN_COLUMNS}.\n"
                    f"Expected columns: checkid, check_name, checktype, groupid, frequency, "
                    f"locations, runparallel, check_activated, check_tags, group_name, "
                    f"group_locations, group_runparallel, ..."
                )

            # Count rows and check for issues
            row_count = 0
            short_rows = 0
            empty_frequency = 0
            invalid_frequency = 0

            for i, row in enumerate(reader, start=2):  # start=2 because row 1 is headers
                row_count += 1

                if len(row) < MIN_COLUMNS:
                    short_rows += 1
                    continue

                # Check frequency is valid
                freq_val = row[4].strip() if len(row) > 4 else ''
                if not freq_val:
                    empty_frequency += 1
                else:
                    try:
                        float(freq_val)
                    except ValueError:
                        invalid_frequency += 1

            if row_count == 0:
                raise ValidationError(f"CSV file has headers but no data rows: {csv_path}")

            if short_rows > 0:
                warnings.append(f"{short_rows} row(s) skipped - fewer than {MIN_COLUMNS} columns")

            if empty_frequency > 0:
                warnings.append(f"{empty_frequency} check(s) have empty frequency - will default to 0")

            if invalid_frequency > 0:
                warnings.append(f"{invalid_frequency} check(s) have invalid frequency values")

    except UnicodeDecodeError:
        raise ValidationError(f"CSV file has encoding issues (expected UTF-8): {csv_path}")
    except csv.Error as e:
        raise ValidationError(f"CSV parsing error: {e}")

    return warnings


def validate_config(config: FileConfig, csv_path: str) -> list:
    """
    Validate configuration values.

    Returns list of validation warnings.
    """
    warnings = []

    # Check frequency is a valid Checkly value
    valid_frequencies = {0.5, 1, 2, 5, 10, 15, 30, 60, 120, 720, 1440}
    if config.max_frequency not in valid_frequencies:
        warnings.append(
            f"max_frequency={config.max_frequency} is not a standard Checkly frequency. "
            f"Valid values: {sorted(valid_frequencies)}"
        )

    # Check MTTD is reasonable
    if config.mttd_target <= 0:
        warnings.append(f"mttd_target={config.mttd_target} should be positive")

    # Check location requirements make sense
    for region_name, region in [('na', config.na), ('eu', config.eu), ('asia', config.asia), ('sa', config.sa)]:
        if region.mode == 'count' and region.min_count < 0:
            warnings.append(f"{region_name}.min_count={region.min_count} should be >= 0")
        if region.mode == 'specific' and len(region.required) == 0:
            warnings.append(f"{region_name} has mode='specific' but no required locations")

    return warnings


@dataclass
class CombinedReportData:
    """Combined analysis and projection data for a single file."""
    source_file: str
    config_file: Optional[str]
    generated_at: str
    config: FileConfig = None

    # Analysis data
    total_checks: int = 0
    active_checks: int = 0
    inactive_checks: int = 0
    requires_review: int = 0
    passing: int = 0
    pass_rate: str = "0.0%"
    meets_mttd: int = 0
    parallel_enabled: int = 0
    na_complete: int = 0
    eu_complete: int = 0
    asia_complete: int = 0
    sa_complete: int = 0
    all_regions_complete: int = 0

    # Projection data
    api_checks: int = 0
    browser_checks: int = 0
    multistep_checks: int = 0
    skipped_checks: int = 0
    current_credits: float = 0
    current_api_credits: float = 0
    current_browser_credits: float = 0
    current_multistep_credits: float = 0
    actual_credits: float = 0
    actual_api_credits: float = 0
    actual_browser_credits: float = 0
    projected_credits: float = 0
    projected_api_credits: float = 0
    projected_browser_credits: float = 0
    projected_multistep_credits: float = 0
    delta_credits: float = 0
    delta_percentage: float = 0
    variance_percentage: float = 0


def format_number(n: float) -> str:
    """Format large numbers with commas."""
    return f"{n:,.0f}"


def parse_locations(locations_str: str) -> list:
    """Parse locations from CSV string format."""
    if not locations_str or locations_str == "[]":
        return []
    try:
        cleaned = locations_str.replace('""', '"')
        return json.loads(cleaned)
    except:
        import re
        return re.findall(r'[a-z]{2}-[a-z]+-\d', locations_str)


def categorize_locations(locations: list) -> dict:
    """Categorize locations by region."""
    locations_set = set(locations)
    return {
        "na": sorted(locations_set & AVAILABLE_NA),
        "eu": sorted(locations_set & AVAILABLE_EU),
        "asia": sorted(locations_set & AVAILABLE_ASIA),
        "sa": sorted(locations_set & AVAILABLE_SA),
    }


def analyze_check_with_config(row: dict, config: FileConfig) -> dict:
    """Analyze a single check row against the file's config requirements."""

    frequency = float(row.get('frequency', 0) or 0)
    check_locations = parse_locations(row.get('check_locations', '[]'))
    group_locations = parse_locations(row.get('group_locations', '[]'))
    check_parallel = row.get('check_runparallel', '').lower() == 'true'
    group_parallel = row.get('group_runparallel', '').lower() == 'true'
    is_active = row.get('check_activated', '').lower() == 'true'
    checktype = row.get('checktype', 'API')

    # Apply override logic
    if group_locations:
        effective_locations = group_locations
        parallel = group_parallel
    else:
        effective_locations = check_locations
        parallel = check_parallel

    # Categorize locations
    categorized = categorize_locations(effective_locations)

    # Check requirements against config
    potential_mttd = frequency * MTTD_MULTIPLIER
    meets_frequency = frequency <= config.max_frequency

    na_complete = config.na.is_satisfied(set(categorized['na']))
    eu_complete = config.eu.is_satisfied(set(categorized['eu']))
    asia_complete = config.asia.is_satisfied(set(categorized['asia']))
    sa_complete = config.sa.is_satisfied(set(categorized['sa']))

    parallel_ok = parallel if config.require_parallel else True

    all_complete = na_complete and eu_complete and asia_complete and sa_complete

    return {
        'is_active': is_active,
        'checktype': checktype,
        'frequency': frequency,
        'potential_mttd': potential_mttd,
        'meets_mttd': meets_frequency,
        'parallel': parallel,
        'parallel_ok': parallel_ok,
        'na_complete': na_complete,
        'eu_complete': eu_complete,
        'asia_complete': asia_complete,
        'sa_complete': sa_complete,
        'all_complete': all_complete,
        'requires_review': not (meets_frequency and parallel_ok and all_complete),
        'locations': categorized,
    }


def generate_report_data(csv_path: str, verbose: bool = False) -> CombinedReportData:
    """
    Generate combined report data from a CSV file using per-file config.

    Args:
        csv_path: Path to the CSV file
        verbose: If True, print validation warnings

    Raises:
        ValidationError: If CSV file is missing or malformed
    """
    # Validate CSV file
    csv_warnings = validate_csv_file(csv_path)
    if verbose and csv_warnings:
        for warning in csv_warnings:
            print(f"  Warning: {warning}")

    # Load per-file config
    config = load_file_config(csv_path)

    # Validate config
    config_warnings = validate_config(config, csv_path)
    if verbose and config_warnings:
        for warning in config_warnings:
            print(f"  Config warning: {warning}")

    # Get projection data using config settings
    projection = calculate_projection_for_file(csv_path, config=config)

    data = CombinedReportData(
        source_file=Path(csv_path).name,
        config_file=config.config_file,
        generated_at=datetime.now().strftime("%Y-%m-%d %H:%M"),
        config=config,

        # Projection
        api_checks=projection.api_checks,
        browser_checks=projection.browser_checks,
        multistep_checks=projection.multistep_checks,
        skipped_checks=projection.skipped_checks,
        current_credits=projection.current_annual_runs,
        current_api_credits=projection.current_api_runs,
        current_browser_credits=projection.current_browser_runs,
        current_multistep_credits=projection.current_multistep_runs,
        actual_credits=projection.actual_annual_runs,
        actual_api_credits=projection.actual_api_runs,
        actual_browser_credits=projection.actual_browser_runs,
        projected_credits=projection.projected_annual_runs,
        projected_api_credits=projection.projected_api_runs,
        projected_browser_credits=projection.projected_browser_runs,
        projected_multistep_credits=projection.projected_multistep_runs,
        delta_credits=projection.delta_annual_runs,
        delta_percentage=projection.delta_percentage,
        variance_percentage=projection.variance_percentage,
    )

    # Analyze checks with config
    with open(csv_path, 'r', encoding='utf-8') as f:
        reader = csv.reader(f)
        headers = next(reader)

        for row in reader:
            if len(row) < 12:
                continue

            row_data = {
                'checktype': row[2],
                'frequency': row[4],
                'check_locations': row[5],
                'check_runparallel': row[6],
                'check_activated': row[7],
                'group_locations': row[10],
                'group_runparallel': row[11],
            }

            result = analyze_check_with_config(row_data, config)

            data.total_checks += 1
            if result['is_active']:
                data.active_checks += 1
            else:
                data.inactive_checks += 1

            if result['requires_review']:
                data.requires_review += 1
            else:
                data.passing += 1

            if result['meets_mttd']:
                data.meets_mttd += 1
            if result['parallel']:
                data.parallel_enabled += 1
            if result['na_complete']:
                data.na_complete += 1
            if result['eu_complete']:
                data.eu_complete += 1
            if result['asia_complete']:
                data.asia_complete += 1
            if result['sa_complete']:
                data.sa_complete += 1
            if result['all_complete']:
                data.all_regions_complete += 1

    data.pass_rate = f"{(data.passing / data.total_checks * 100):.1f}%" if data.total_checks > 0 else "0.0%"

    return data


def generate_html_report(data: CombinedReportData) -> str:
    """Generate HTML report content."""

    config = data.config

    # Build requirements tables
    def region_requirement_row(name: str, req, available: set) -> str:
        if req.mode == "specific":
            locations = ', '.join(f"{LOCATION_NAMES.get(loc, loc)} ({loc})" for loc in sorted(req.required))
            mode_desc = f"Specific locations"
        else:
            locations = f"Any {req.min_count} from: " + ', '.join(f"{LOCATION_NAMES.get(loc, loc)}" for loc in sorted(available))
            mode_desc = f"Minimum {req.min_count}"
        return f"""<tr>
            <td><strong>{name}</strong></td>
            <td>{mode_desc}</td>
            <td style="font-size: 12px;">{locations}</td>
        </tr>"""

    location_rows = "\n".join([
        region_requirement_row("North America", config.na, AVAILABLE_NA),
        region_requirement_row("Europe / EMEA", config.eu, AVAILABLE_EU),
        region_requirement_row("Asia Pacific", config.asia, AVAILABLE_ASIA),
        region_requirement_row("South America", config.sa, AVAILABLE_SA),
    ])

    config_source = f"<em>Config: {data.config_file}</em>" if data.config_file else "<em>Using default settings</em>"

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Checkly Compliance Report - {data.source_file}</title>
    <style>
        * {{
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }}
        body {{
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, sans-serif;
            line-height: 1.6;
            color: #333;
            max-width: 900px;
            margin: 0 auto;
            padding: 40px 20px;
            background: #f5f5f5;
        }}
        .report {{
            background: white;
            padding: 40px;
            border-radius: 8px;
            box-shadow: 0 2px 10px rgba(0,0,0,0.1);
        }}
        .header {{
            border-bottom: 3px solid #2563eb;
            padding-bottom: 20px;
            margin-bottom: 30px;
        }}
        .header h1 {{
            color: #1e40af;
            font-size: 28px;
            margin-bottom: 8px;
        }}
        .header .subtitle {{
            color: #64748b;
            font-size: 14px;
        }}
        .header .source {{
            color: #334155;
            font-size: 16px;
            margin-top: 10px;
            font-weight: 500;
        }}
        .section {{
            margin-bottom: 35px;
        }}
        .section h2 {{
            color: #1e40af;
            font-size: 18px;
            border-bottom: 2px solid #e2e8f0;
            padding-bottom: 8px;
            margin-bottom: 20px;
        }}
        .settings {{
            background: #f8fafc;
            padding: 15px 20px;
            border-radius: 6px;
            margin-bottom: 15px;
            border-left: 4px solid #2563eb;
        }}
        .settings-grid {{
            display: grid;
            grid-template-columns: repeat(3, 1fr);
            gap: 10px;
        }}
        .settings-item {{
            font-size: 14px;
        }}
        .settings-item .label {{
            color: #64748b;
        }}
        .settings-item .value {{
            font-weight: 600;
            color: #334155;
        }}
        .metrics-grid {{
            display: grid;
            grid-template-columns: repeat(3, 1fr);
            gap: 15px;
            margin-bottom: 20px;
        }}
        .metric-card {{
            background: #f8fafc;
            padding: 20px;
            border-radius: 6px;
            text-align: center;
        }}
        .metric-card.highlight {{
            background: #fef3c7;
            border: 1px solid #f59e0b;
        }}
        .metric-card.success {{
            background: #d1fae5;
            border: 1px solid #10b981;
        }}
        .metric-card.danger {{
            background: #fee2e2;
            border: 1px solid #ef4444;
        }}
        .metric-value {{
            font-size: 32px;
            font-weight: 700;
            color: #1e293b;
        }}
        .metric-label {{
            font-size: 13px;
            color: #64748b;
            margin-top: 5px;
        }}
        table {{
            width: 100%;
            border-collapse: collapse;
            margin-top: 15px;
        }}
        th, td {{
            padding: 12px 15px;
            text-align: left;
            border-bottom: 1px solid #e2e8f0;
        }}
        th {{
            background: #f8fafc;
            font-weight: 600;
            color: #475569;
            font-size: 13px;
            text-transform: uppercase;
        }}
        td {{
            font-size: 14px;
        }}
        .progress-bar {{
            background: #e2e8f0;
            border-radius: 4px;
            height: 8px;
            overflow: hidden;
        }}
        .progress-fill {{
            height: 100%;
            background: #2563eb;
            border-radius: 4px;
        }}
        .progress-fill.low {{
            background: #ef4444;
        }}
        .progress-fill.medium {{
            background: #f59e0b;
        }}
        .progress-fill.high {{
            background: #10b981;
        }}
        .credits-comparison {{
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 20px;
            margin-top: 20px;
        }}
        .credits-box {{
            padding: 20px;
            border-radius: 6px;
        }}
        .credits-box.current {{
            background: #f1f5f9;
        }}
        .credits-box.projected {{
            background: #dbeafe;
        }}
        .credits-box h3 {{
            font-size: 14px;
            color: #64748b;
            margin-bottom: 10px;
        }}
        .credits-total {{
            font-size: 28px;
            font-weight: 700;
            color: #1e293b;
        }}
        .credits-breakdown {{
            margin-top: 15px;
            font-size: 13px;
            color: #64748b;
        }}
        .credits-breakdown div {{
            margin-top: 5px;
        }}
        .delta-box {{
            background: #fef3c7;
            padding: 20px;
            border-radius: 6px;
            text-align: center;
            margin-top: 20px;
        }}
        .delta-value {{
            font-size: 24px;
            font-weight: 700;
            color: #b45309;
        }}
        .delta-label {{
            font-size: 13px;
            color: #92400e;
            margin-top: 5px;
        }}
        .footer {{
            margin-top: 40px;
            padding-top: 20px;
            border-top: 1px solid #e2e8f0;
            font-size: 12px;
            color: #94a3b8;
            text-align: center;
        }}
        @media print {{
            body {{
                background: white;
                padding: 0;
            }}
            .report {{
                box-shadow: none;
                padding: 20px;
            }}
            .section {{
                page-break-after: always;
            }}
            .section:last-of-type {{
                page-break-after: avoid;
            }}
        }}
        .page-break {{
            page-break-after: always;
        }}
    </style>
</head>
<body>
    <div class="report">
        <div class="header">
            <h1>Checkly Compliance Report</h1>
            <div class="source">Source: {data.source_file}</div>
            <div class="subtitle">Generated: {data.generated_at} | {config_source}</div>
        </div>

        <div class="section">
            <h2>Requirements</h2>
            <div class="settings">
                <div class="settings-grid">
                    <div class="settings-item">
                        <span class="label">Max Frequency:</span>
                        <span class="value">&le; {config.max_frequency:.0f} minutes</span>
                    </div>
                    <div class="settings-item">
                        <span class="label">MTTD Target:</span>
                        <span class="value">{config.mttd_target:.0f} minutes</span>
                    </div>
                    <div class="settings-item">
                        <span class="label">Parallel Required:</span>
                        <span class="value">{'Yes' if config.require_parallel else 'No'}</span>
                    </div>
                </div>
            </div>

            <table>
                <thead>
                    <tr>
                        <th>Region</th>
                        <th>Requirement</th>
                        <th>Locations</th>
                    </tr>
                </thead>
                <tbody>
                    {location_rows}
                </tbody>
            </table>
        </div>

        <div class="section">
            <h2>Compliance Summary</h2>
            <div class="metrics-grid">
                <div class="metric-card">
                    <div class="metric-value">{data.total_checks}</div>
                    <div class="metric-label">Total Checks</div>
                </div>
                <div class="metric-card {'danger' if data.requires_review > 0 else ''}">
                    <div class="metric-value">{data.requires_review}</div>
                    <div class="metric-label">Requires Review</div>
                </div>
                <div class="metric-card {'success' if data.passing > 0 else ''}">
                    <div class="metric-value">{data.passing}</div>
                    <div class="metric-label">Passing ({data.pass_rate})</div>
                </div>
            </div>

            <table>
                <thead>
                    <tr>
                        <th>Criteria</th>
                        <th>Compliant</th>
                        <th>Total</th>
                    </tr>
                </thead>
                <tbody>
                    <tr>
                        <td>Frequency (&le;{config.max_frequency:.0f}min)</td>
                        <td>{data.meets_mttd}</td>
                        <td>{data.total_checks}</td>
                    </tr>
                    <tr>
                        <td>Parallel Enabled{' (required)' if config.require_parallel else ' (optional)'}</td>
                        <td>{data.parallel_enabled}</td>
                        <td>{data.total_checks}</td>
                    </tr>
                    <tr>
                        <td>NA Coverage</td>
                        <td>{data.na_complete}</td>
                        <td>{data.total_checks}</td>
                    </tr>
                    <tr>
                        <td>EU Coverage</td>
                        <td>{data.eu_complete}</td>
                        <td>{data.total_checks}</td>
                    </tr>
                    <tr>
                        <td>Asia Coverage</td>
                        <td>{data.asia_complete}</td>
                        <td>{data.total_checks}</td>
                    </tr>
                    <tr>
                        <td>SA Coverage</td>
                        <td>{data.sa_complete}</td>
                        <td>{data.total_checks}</td>
                    </tr>
                    <tr>
                        <td><strong>All Regions Complete</strong></td>
                        <td><strong>{data.all_regions_complete}</strong></td>
                        <td><strong>{data.total_checks}</strong></td>
                    </tr>
                </tbody>
            </table>
        </div>

        <div class="section">
            <h2>Annual Credit Projection</h2>
            <p style="font-size: 13px; color: #64748b; margin-bottom: 15px;">
                Projection based on: <strong>{config.max_frequency:.0f} min frequency</strong> and <strong>{config.get_total_required_locations()} locations</strong>
                {f'<br><span style="color: #f59e0b;">({data.skipped_checks} checks skipped - unknown type)</span>' if data.skipped_checks > 0 else ''}
            </p>
            <div class="metrics-grid">
                <div class="metric-card">
                    <div class="metric-value">{data.api_checks}</div>
                    <div class="metric-label">API Checks</div>
                </div>
                <div class="metric-card">
                    <div class="metric-value">{data.browser_checks}</div>
                    <div class="metric-label">Browser Checks</div>
                </div>
                <div class="metric-card">
                    <div class="metric-value">{data.multistep_checks}</div>
                    <div class="metric-label">Multi-Step Checks</div>
                </div>
                <div class="metric-card highlight">
                    <div class="metric-value">+{data.delta_percentage:.0f}%</div>
                    <div class="metric-label">Projected Increase</div>
                </div>
            </div>

            <div class="credits-comparison">
                <div class="credits-box current">
                    <h3>Current Annual Credits</h3>
                    <div class="credits-total">{format_number(data.current_credits)}</div>
                    <div class="credits-breakdown">
                        <div>API: {format_number(data.current_api_credits)}</div>
                        <div>Browser: {format_number(data.current_browser_credits)}</div>
                        {f'<div>Multi-Step: {format_number(data.current_multistep_credits)}</div>' if data.multistep_checks > 0 else ''}
                    </div>
                </div>
                <div class="credits-box projected">
                    <h3>Projected Annual Credits</h3>
                    <div class="credits-total">{format_number(data.projected_credits)}</div>
                    <div class="credits-breakdown">
                        <div>API: {format_number(data.projected_api_credits)}</div>
                        <div>Browser: {format_number(data.projected_browser_credits)}</div>
                        {f'<div>Multi-Step: {format_number(data.projected_multistep_credits)}</div>' if data.multistep_checks > 0 else ''}
                    </div>
                </div>
            </div>

            <div class="delta-box">
                <div class="delta-value">+{format_number(data.delta_credits)} credits</div>
                <div class="delta-label">Additional credits needed for full compliance</div>
            </div>
        </div>

        <div class="footer">
            Checkly Compliance Report | Generated by Check Analyzer
        </div>
    </div>
</body>
</html>"""

    return html


def generate_pdf_report(html_content: str, output_path: str) -> bool:
    """Generate PDF from HTML content using xhtml2pdf."""
    try:
        from xhtml2pdf import pisa
        with open(output_path, "wb") as pdf_file:
            pisa_status = pisa.CreatePDF(html_content, dest=pdf_file)
            return not pisa_status.err
    except ImportError:
        return False
    except Exception as e:
        print(f"  PDF generation error: {e}")
        return False


def main():
    """CLI entry point."""
    import argparse

    parser = argparse.ArgumentParser(
        description="Generate combined HTML/PDF compliance reports."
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
        "--generate-config",
        action="store_true",
        help="Generate starter config files for CSVs that don't have one",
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

    pdf_available = False
    try:
        from xhtml2pdf import pisa
        pdf_available = True
    except ImportError:
        print("Note: PDF generation disabled (xhtml2pdf not installed).")
        print("      Install with: pip install xhtml2pdf\n")

    for input_path in resolved_inputs:

        if not input_path.exists():
            print(f"Error: File not found: {input_path}", file=sys.stderr)
            continue

        # Check for config file
        config_path = input_path.with_suffix('.config.json')
        if args.generate_config and not config_path.exists():
            from .file_config import generate_starter_config
            generate_starter_config(str(input_path))
            print(f"Generated: {config_path}")

        if args.verbose:
            print(f"Processing: {input_path}")
            if config_path.exists():
                print(f"  Using config: {config_path}")

        try:
            # Generate report data (includes validation)
            data = generate_report_data(str(input_path), verbose=args.verbose)

            # Generate HTML
            html_content = generate_html_report(data)

            # Output filenames
            base_name = input_path.stem
            html_output = output_dir / f"{base_name}_report.html"
            pdf_output = output_dir / f"{base_name}_report.pdf"

            # Save HTML
            with open(html_output, "w", encoding="utf-8") as f:
                f.write(html_content)
            print(f"Generated: {html_output}")

            # Generate PDF if available
            if pdf_available:
                if generate_pdf_report(html_content, str(pdf_output)):
                    print(f"Generated: {pdf_output}")

        except ValidationError as e:
            print(f"\nValidation Error: {input_path}", file=sys.stderr)
            print(f"  {e}", file=sys.stderr)
            print(f"  Skipping this file.\n", file=sys.stderr)
            continue

        except FileNotFoundError as e:
            print(f"\nFile Not Found: {e}", file=sys.stderr)
            continue

        except Exception as e:
            print(f"\nUnexpected Error processing {input_path}:", file=sys.stderr)
            print(f"  {type(e).__name__}: {e}", file=sys.stderr)
            if args.verbose:
                import traceback
                traceback.print_exc()
            continue


if __name__ == "__main__":
    main()
