# Checkly Check Analyzer

A reusable tool for analyzing Checkly synthetic monitoring checks against stakeholder-defined criteria.

## Quick Start

```bash
# Point at a directory — all CSVs inside are processed automatically
python -m check_analyzer.report result_data

# Or list individual files
python -m check_analyzer.report result_data/api_locations_results.csv result_data/epf_locations_results.csv --output-dir result_data
```

When a single directory is passed, `--output-dir` defaults to that directory.

## Output Files

Each input CSV generates a combined HTML report:

```
result_data/
├── api_locations_results.csv            # Input
├── api_locations_results_report.html    # Combined report (HTML)
├── api_locations_results_report.pdf     # Combined report (PDF, if xhtml2pdf installed)
├── epf_locations_results.csv            # Input
├── epf_locations_results_report.html    # Combined report (HTML)
└── epf_locations_results_report.pdf     # Combined report (PDF)
```

### Converting to PDF

Open the HTML file in a browser and print to PDF (Ctrl+P / Cmd+P).

On systems with GTK libraries (Linux, macOS with Homebrew), PDF generation is automatic if weasyprint is installed:
```bash
pip install weasyprint
```

## What It Does

This tool evaluates each Checkly check against these criteria:

| Criterion | Requirement | Pass Condition |
|-----------|-------------|----------------|
| **MTTD** | ≤5 minutes | frequency ≤ 2 (since MTTD = frequency × 2.5) |
| **Parallel** | Must run in parallel | runparallel = true |
| **NA Coverage** | All 5 locations | us-east-1, us-east-2, us-west-1, us-west-2, ca-central-1 |
| **EU Coverage** | All 6 locations | eu-west-1, eu-central-1, eu-west-2, eu-west-3, me-south-1, af-south-1 |
| **Asia Coverage** | All 6 locations | ap-southeast-1, ap-northeast-1, ap-southeast-2, ap-south-1, ap-northeast-2, ap-east-1 |

A check **requires review** if it fails ANY criterion.

## Override Logic

The tool respects Checkly's group/check hierarchy:

```
IF group_locations is non-empty:
    effective_locations = group_locations
    effective_parallel = group_runparallel
ELSE:
    effective_locations = check_locations
    effective_parallel = check_runparallel

# Frequency is ALWAYS from check level (no group override)
```

---

## Analysis Module

Analyzes checks against compliance criteria.

### Usage

```bash
# Analyze all CSVs in a directory
python -m check_analyzer.cli result_data --summary

# Analyze single file
python -m check_analyzer.cli data.csv --output-dir results/

# Analyze multiple files
python -m check_analyzer.cli account1.csv account2.csv --output-dir results/

# Show only checks requiring review
python -m check_analyzer.cli data.csv --review-only --output-dir results/
```

### CLI Options

```
python -m check_analyzer.cli --help

Arguments:
  input_files            Input CSV file(s) or directory to analyze

Options:
  --output-dir DIR       Output directory for reports (default: input directory if a
                         single directory is passed, otherwise current directory)
  --review-only          Only include checks that require review in CSV output
  --mttd-target N        Target MTTD in minutes (default: 5)
  --mttd-multiplier N    MTTD calculation multiplier (default: 2.5)
  --summary              Print summary statistics to console
  -v, --verbose          Verbose output
```

### Sample Analysis Report

```
======================================================================
CHECK ANALYSIS: COMPLIANCE REVIEW
======================================================================

ANALYSIS SETTINGS:
  MTTD target:            5 minutes
  Required frequency:     <= 2 minutes

======================================================================

SOURCE: apis_locations_results.csv
----------------------------------------------------------------------
  Total checks:           218
    Active:               218
    Inactive:             0

  Compliance Status:
    Requires review:      218
    Passing:              0
    Pass rate:            0.0%

  Criteria Breakdown:
    Meets MTTD target:    11 / 218
    Parallel enabled:     7 / 218
    NA coverage:          0 / 218
    EU coverage:          0 / 218
    Asia coverage:        0 / 218
    All regions:          0 / 218

======================================================================
```

### CSV Output Columns

| Column | Description |
|--------|-------------|
| `requires_review` | **TRUE/FALSE** - main flag for filtering |
| `review_reasons` | Semicolon-separated list of why review is needed |
| `meets_mttd_target` | TRUE if frequency ≤ 2 |
| `potential_mttd` | Calculated MTTD (frequency × 2.5) |
| `group_override_locations` | TRUE if group locations were used |
| `parallel` | Effective parallel setting after override |
| `na_complete` | TRUE if all NA locations present |
| `na_missing` | List of missing NA locations |
| `eu_complete` | TRUE if all EU locations present |
| `eu_missing` | List of missing EU locations |
| `asia_complete` | TRUE if all Asia locations present |
| `asia_missing` | List of missing Asia locations |

---

## Projection Module

Compares current annual credits against projected full compliance.

### Formula

```
runs_per_day = 1440 / frequency
annual_credits = locations × runs_per_day × 365
For BROWSER checks: annual_credits × 23 (browser credit multiplier)
```

### Usage

```bash
# Run projection on all CSVs in a directory
python -m check_analyzer.projection result_data --summary

# Run projection on single file
python -m check_analyzer.projection data.csv --output-dir results/

# Run projection on multiple files
python -m check_analyzer.projection account1.csv account2.csv --output-dir results/
```

### CLI Options

```
python -m check_analyzer.projection --help

Arguments:
  input_files            Input CSV file(s) or directory to analyze

Options:
  --output-dir DIR       Output directory for reports (default: input directory if a
                         single directory is passed, otherwise current directory)
  --summary              Print summary to console
  -v, --verbose          Verbose output
```

### Sample Projection Report

```
======================================================================
PROJECTION COMPARISON: CURRENT STATE vs FULL COMPLIANCE
======================================================================

PROJECTION SETTINGS:
  Target frequency:     2 minutes
  Target locations:     17 locations
  Browser multiplier:   23x

======================================================================

SOURCE: apis_locations_results.csv
----------------------------------------------------------------------
  Checks:       218 total (209 API, 9 Browser)

  Current:               186,237,600 annual credits
    API:                  72,602,880
    Browser:             113,634,720

  Projected:           1,858,521,600 annual credits
    API:                 933,728,400
    Browser:             924,793,200

  Delta:        +       1,672,284,000 (+897.9%)

======================================================================
```

### Customizing Projection Settings

Edit `projection.py` (lines 20-50) to adjust targets based on stakeholder feedback:

```python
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
```

---

## Per-File Configuration

Instead of using global defaults, you can customize requirements for each CSV file by placing a configuration file alongside it.

### Config File Naming

For a CSV named `myaccount.csv`, create `myaccount.config.json` in the same directory:

```
result_data/
├── apis_locations_results.csv
├── apis_locations_results.config.json    # Custom config for APIs
├── dev_locations_results.csv
└── dev_locations_results.config.json     # Custom config for dev portals
```

### Configuration Options

```json
{
  "max_frequency": 2,
  "mttd_target": 5,
  "require_parallel": true,
  "locations": {
    "na": { "mode": "specific", "required": ["us-east-1", "us-east-2", "us-west-1", "us-west-2", "ca-central-1"] },
    "eu": { "mode": "specific", "required": ["eu-west-1", "eu-central-1", "eu-west-2", "eu-west-3", "me-south-1", "af-south-1"] },
    "asia": { "mode": "specific", "required": ["ap-southeast-1", "ap-northeast-1", "ap-southeast-2", "ap-south-1", "ap-northeast-2", "ap-east-1"] },
    "sa": { "mode": "count", "min_count": 0 }
  }
}
```

| Setting | Description |
|---------|-------------|
| `max_frequency` | Maximum check frequency in minutes (must be a Checkly-supported value) |
| `mttd_target` | Target MTTD in minutes (for display/context, independent of frequency) |
| `require_parallel` | Whether checks must run in parallel across locations |
| `locations` | Regional location requirements (see modes below) |

### Location Requirement Modes

Each region supports two modes:

| Mode | Description | Example |
|------|-------------|---------|
| `specific` | Require exact locations | `{"mode": "specific", "required": ["us-east-1", "us-east-2"]}` |
| `count` | Require minimum number | `{"mode": "count", "min_count": 2}` |

### Example Configurations

**Strict (default)** - Require all specific locations:
```json
{
  "max_frequency": 2,
  "mttd_target": 5,
  "require_parallel": true,
  "locations": {
    "na": { "mode": "specific", "required": ["us-east-1", "us-east-2", "us-west-1", "us-west-2", "ca-central-1"] },
    "eu": { "mode": "specific", "required": ["eu-west-1", "eu-central-1", "eu-west-2", "eu-west-3", "me-south-1", "af-south-1"] },
    "asia": { "mode": "specific", "required": ["ap-southeast-1", "ap-northeast-1", "ap-southeast-2", "ap-south-1", "ap-northeast-2", "ap-east-1"] },
    "sa": { "mode": "count", "min_count": 0 }
  }
}
```

**Relaxed** - Just require minimum counts per region:
```json
{
  "max_frequency": 4,
  "mttd_target": 10,
  "require_parallel": false,
  "locations": {
    "na": { "mode": "count", "min_count": 2 },
    "eu": { "mode": "count", "min_count": 2 },
    "asia": { "mode": "count", "min_count": 1 },
    "sa": { "mode": "count", "min_count": 0 }
  }
}
```

**Portal tier** - Minimal coverage:
```json
{
  "max_frequency": 4,
  "mttd_target": 10,
  "require_parallel": false,
  "locations": {
    "na": { "mode": "specific", "required": ["us-east-1"] },
    "eu": { "mode": "specific", "required": ["eu-west-1"] },
    "asia": { "mode": "count", "min_count": 0 },
    "sa": { "mode": "count", "min_count": 0 }
  }
}
```

**Minimal** - Only override what you need:
```json
{
  "max_frequency": 5,
  "mttd_target": 10
}
```

### Available Locations

| Region | Locations |
|--------|-----------|
| **North America** | us-east-1 (N. Virginia), us-east-2 (Ohio), us-west-1 (N. California), us-west-2 (Oregon), ca-central-1 (Montreal) |
| **Europe/EMEA** | eu-west-1 (Ireland), eu-central-1 (Frankfurt), eu-west-2 (London), eu-west-3 (Paris), eu-north-1 (Stockholm), eu-south-1 (Milan), me-south-1 (Bahrain), af-south-1 (Cape Town) |
| **Asia Pacific** | ap-southeast-1 (Singapore), ap-northeast-1 (Tokyo), ap-northeast-3 (Osaka), ap-east-1 (Hong Kong), ap-southeast-2 (Sydney), ap-northeast-2 (Seoul), ap-south-1 (Mumbai), ap-southeast-3 (Jakarta) |
| **South America** | sa-east-1 (São Paulo) |

### Generating a Starter Config

```python
from check_analyzer.file_config import generate_starter_config

# Generate strict config (all specific locations)
generate_starter_config("data.csv")

# Generate relaxed config (count-based)
generate_starter_config("data.csv", relaxed=True)
```

See `example.config.json` for a fully documented template.

---

## Global Defaults (config.py)

If no per-file config exists, these defaults are used:

```python
# MTTD settings
MTTD_TARGET = 5          # Target in minutes
MTTD_MULTIPLIER = 2.5    # Formula: MTTD = frequency × multiplier

# Required locations (all must be present to pass)
REQUIRED_NA_LOCATIONS = {
    "us-east-1",
    "us-east-2",
    # ... add/remove as needed
}
```

---

## Programmatic Usage

### Analysis

```python
from check_analyzer import CheckAnalyzer

# Initialize with default settings
analyzer = CheckAnalyzer()

# Or customize thresholds
analyzer = CheckAnalyzer(
    max_frequency=4,       # 4-minute max frequency (= 10-minute MTTD)
    mttd_multiplier=2.5,   # MTTD = frequency × 2.5
)

# Analyze CSV file
results = analyzer.analyze_csv("path/to/checks.csv")

# Generate report
analyzer.generate_report(results, "output.csv")

# Get summary statistics
summary = analyzer.get_summary(results)
print(f"Pass rate: {summary['pass_rate']}")
print(f"Checks requiring review: {summary['requires_review']}")
```

### Projection

```python
from check_analyzer.projection import calculate_projection_for_file

# Single file projection
result = calculate_projection_for_file("data.csv")

print(f"Source: {result.source_file}")
print(f"Current annual credits: {result.current_annual_runs:,}")
print(f"Projected annual credits: {result.projected_annual_runs:,}")
print(f"Delta: {result.delta_percentage:+.1f}%")
```

---

## Input CSV Format

Expected columns (in order):
1. checkid
2. check_name
3. checktype
4. groupid
5. frequency
6. locations (check level)
7. runparallel (check level)
8. check_activated
9. check_tags
10. group_name
11. locations (group level)
12. runparallel (group level)
13. group_activated
14. group_tags
15+ (additional columns ignored)
