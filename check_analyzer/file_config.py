"""
Per-file configuration loader.

Loads custom requirements from JSON config files that sit alongside CSV data files.
Falls back to global defaults when no config exists.
"""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .config import (
    MTTD_MULTIPLIER,
    REQUIRED_NA_LOCATIONS,
    REQUIRED_EU_LOCATIONS,
    REQUIRED_ASIA_LOCATIONS,
    SA_LOCATIONS,
    LOCATION_NAMES,
)

# Default max frequency (2 min = 5 min MTTD with 2.5 multiplier)
DEFAULT_MAX_FREQUENCY = 2


def resolve_csv_inputs(input_paths: list[str]) -> list[Path]:
    """Expand directories to their contained CSV files.

    For each entry in *input_paths*:
      - If it's a directory, glob for ``*.csv`` inside it (excluding
        generated output files like ``*_analysis.csv`` and ``*_projection.csv``).
      - Otherwise keep as-is.

    Returns a flat list of resolved CSV :class:`~pathlib.Path` objects.
    """
    # Suffixes used by generated output files — skip these when globbing a directory
    _OUTPUT_SUFFIXES = ("_analysis", "_projection")

    resolved: list[Path] = []
    for entry in input_paths:
        p = Path(entry)
        if p.is_dir():
            for csv_file in sorted(p.glob("*.csv")):
                if not csv_file.stem.endswith(_OUTPUT_SUFFIXES):
                    resolved.append(csv_file)
        else:
            resolved.append(p)
    return resolved


# All available locations by region (for validation)
AVAILABLE_NA = {"us-east-1", "us-east-2", "us-west-1", "us-west-2", "ca-central-1"}
AVAILABLE_EU = {"eu-west-1", "eu-central-1", "eu-west-2", "eu-west-3", "eu-north-1", "eu-south-1", "me-south-1", "af-south-1"}
AVAILABLE_ASIA = {"ap-southeast-1", "ap-northeast-1", "ap-northeast-3", "ap-east-1", "ap-southeast-2", "ap-northeast-2", "ap-south-1", "ap-southeast-3"}
AVAILABLE_SA = {"sa-east-1"}


@dataclass
class RegionRequirement:
    """Location requirements for a single region."""
    mode: str  # "specific" or "count"
    required: set = field(default_factory=set)  # For mode="specific"
    min_count: int = 0  # For mode="count"

    def is_satisfied(self, locations: set) -> bool:
        """Check if the given locations satisfy this requirement."""
        if self.mode == "specific":
            return self.required.issubset(locations)
        else:  # mode == "count"
            return len(locations) >= self.min_count

    def get_missing(self, locations: set) -> list:
        """Get missing locations (for specific mode) or shortfall count (for count mode)."""
        if self.mode == "specific":
            return sorted(self.required - locations)
        else:
            shortfall = self.min_count - len(locations)
            return [f"need {shortfall} more"] if shortfall > 0 else []

    def describe(self) -> str:
        """Human-readable description of this requirement."""
        if self.mode == "specific":
            location_names = [f"{LOCATION_NAMES.get(loc, loc)} ({loc})" for loc in sorted(self.required)]
            return f"Specific: {', '.join(location_names)}"
        else:
            return f"Minimum: {self.min_count} location(s)"


@dataclass
class FileConfig:
    """Configuration for analyzing a specific CSV file."""
    source_file: str
    config_file: Optional[str] = None

    # Frequency and MTTD settings (independent)
    max_frequency: float = DEFAULT_MAX_FREQUENCY  # Max frequency in minutes
    mttd_target: float = 5  # Target MTTD for display (independent of frequency)

    # Parallel requirement
    require_parallel: bool = True

    # Regional requirements
    na: RegionRequirement = None
    eu: RegionRequirement = None
    asia: RegionRequirement = None
    sa: RegionRequirement = None

    def __post_init__(self):
        # Set defaults if not provided
        if self.na is None:
            self.na = RegionRequirement(mode="specific", required=REQUIRED_NA_LOCATIONS.copy())
        if self.eu is None:
            self.eu = RegionRequirement(mode="specific", required=REQUIRED_EU_LOCATIONS.copy())
        if self.asia is None:
            self.asia = RegionRequirement(mode="specific", required=REQUIRED_ASIA_LOCATIONS.copy())
        if self.sa is None:
            self.sa = RegionRequirement(mode="count", min_count=0)

    def get_total_required_locations(self) -> int:
        """Get total number of required locations across all regions."""
        total = 0
        for region in [self.na, self.eu, self.asia, self.sa]:
            if region.mode == "specific":
                total += len(region.required)
            else:
                total += region.min_count
        return total


def load_file_config(csv_path: str) -> FileConfig:
    """
    Load configuration for a CSV file.

    Looks for a .config.json file alongside the CSV.
    Falls back to defaults if no config exists.

    Args:
        csv_path: Path to the CSV file

    Returns:
        FileConfig with settings for this file
    """
    csv_path = Path(csv_path)
    config_path = csv_path.with_suffix('.config.json')

    # Also try with .csv.config.json pattern
    if not config_path.exists():
        config_path = Path(str(csv_path) + '.config.json')

    config = FileConfig(source_file=csv_path.name)

    if not config_path.exists():
        return config

    config.config_file = config_path.name

    try:
        with open(config_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except (json.JSONDecodeError, IOError) as e:
        print(f"Warning: Could not load config {config_path}: {e}")
        return config

    # Load frequency and MTTD settings
    if 'max_frequency' in data:
        config.max_frequency = float(data['max_frequency'])

    if 'mttd_target' in data:
        config.mttd_target = float(data['mttd_target'])

    # Load parallel requirement
    if 'require_parallel' in data:
        config.require_parallel = bool(data['require_parallel'])

    # Load location requirements
    if 'locations' in data:
        locations = data['locations']

        if 'na' in locations:
            config.na = _parse_region_config(locations['na'], AVAILABLE_NA, REQUIRED_NA_LOCATIONS)

        if 'eu' in locations:
            config.eu = _parse_region_config(locations['eu'], AVAILABLE_EU, REQUIRED_EU_LOCATIONS)

        if 'asia' in locations:
            config.asia = _parse_region_config(locations['asia'], AVAILABLE_ASIA, REQUIRED_ASIA_LOCATIONS)

        if 'sa' in locations:
            config.sa = _parse_region_config(locations['sa'], AVAILABLE_SA, SA_LOCATIONS)

    return config


def _parse_region_config(region_data: dict, available: set, default_required: set) -> RegionRequirement:
    """Parse a region configuration from JSON data."""
    mode = region_data.get('mode', 'specific')

    if mode == 'specific':
        required = region_data.get('required', list(default_required))
        # Validate locations
        required_set = set(required)
        invalid = required_set - available
        if invalid:
            print(f"Warning: Invalid locations ignored: {invalid}")
            required_set -= invalid
        return RegionRequirement(mode='specific', required=required_set)

    elif mode == 'count':
        min_count = region_data.get('min_count', 0)
        return RegionRequirement(mode='count', min_count=min_count)

    else:
        print(f"Warning: Unknown mode '{mode}', defaulting to 'specific'")
        return RegionRequirement(mode='specific', required=default_required.copy())


def generate_starter_config(csv_path: str, relaxed: bool = False) -> str:
    """
    Generate a starter config file for a CSV.

    Args:
        csv_path: Path to the CSV file
        relaxed: If True, generate a relaxed config with count-based requirements

    Returns:
        Path to the generated config file
    """
    csv_path = Path(csv_path)
    config_path = csv_path.with_suffix('.config.json')

    if relaxed:
        config = {
            "max_frequency": 4,
            "mttd_target": 10,
            "require_parallel": False,
            "locations": {
                "na": {"mode": "count", "min_count": 2},
                "eu": {"mode": "count", "min_count": 2},
                "asia": {"mode": "count", "min_count": 1},
                "sa": {"mode": "count", "min_count": 0}
            }
        }
    else:
        config = {
            "max_frequency": DEFAULT_MAX_FREQUENCY,
            "mttd_target": 5,
            "require_parallel": True,
            "locations": {
                "na": {"mode": "specific", "required": sorted(REQUIRED_NA_LOCATIONS)},
                "eu": {"mode": "specific", "required": sorted(REQUIRED_EU_LOCATIONS)},
                "asia": {"mode": "specific", "required": sorted(REQUIRED_ASIA_LOCATIONS)},
                "sa": {"mode": "count", "min_count": 0}
            }
        }

    with open(config_path, 'w', encoding='utf-8') as f:
        json.dump(config, f, indent=2)

    return str(config_path)
