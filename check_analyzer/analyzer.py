"""
Core analysis logic for evaluating Checkly checks against stakeholder criteria.
"""

import csv
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .config import (
    MTTD_MULTIPLIER,
    MTTD_TARGET,
    MAX_FREQUENCY_FOR_TARGET,
    REQUIRED_NA_LOCATIONS,
    REQUIRED_EU_LOCATIONS,
    REQUIRED_ASIA_LOCATIONS,
    SA_LOCATIONS,
)


@dataclass
class CheckAnalysisResult:
    """Result of analyzing a single check against criteria."""

    # Identity
    checkid: str
    check_name: str
    checktype: str
    group_name: str
    groupid: str

    # Status
    is_active: bool
    requires_review: bool

    # MTTD analysis
    frequency: float
    potential_mttd: float
    meets_mttd_target: bool

    # Configuration
    group_override_locations: bool
    group_override_parallel: bool
    parallel: bool

    # Location analysis
    effective_locations: list = field(default_factory=list)
    total_locations: int = 0

    # NA
    na_locations: list = field(default_factory=list)
    na_count: int = 0
    na_complete: bool = False
    na_missing: list = field(default_factory=list)

    # SA (tracked, not required)
    sa_locations: list = field(default_factory=list)
    sa_count: int = 0

    # EU
    eu_locations: list = field(default_factory=list)
    eu_count: int = 0
    eu_complete: bool = False
    eu_missing: list = field(default_factory=list)

    # Asia
    asia_locations: list = field(default_factory=list)
    asia_count: int = 0
    asia_complete: bool = False
    asia_missing: list = field(default_factory=list)

    # Review reasons
    review_reasons: list = field(default_factory=list)


class CheckAnalyzer:
    """
    Analyzes Checkly checks against stakeholder monitoring criteria.

    Usage:
        analyzer = CheckAnalyzer()
        results = analyzer.analyze_csv("path/to/checks.csv")
        analyzer.generate_report(results, "output_report.csv")
    """

    def __init__(
        self,
        max_frequency: float = None,
        mttd_multiplier: float = MTTD_MULTIPLIER,
        required_na: set = None,
        required_eu: set = None,
        required_asia: set = None,
    ):
        """
        Initialize analyzer with configurable thresholds.

        Args:
            max_frequency: Maximum check frequency in minutes (default: 2)
            mttd_multiplier: Multiplier for frequency → MTTD (default: 2.5)
            required_na: Set of required NA locations (default: config values)
            required_eu: Set of required EU locations (default: config values)
            required_asia: Set of required Asia locations (default: config values)
        """
        self.max_frequency = max_frequency if max_frequency is not None else MTTD_TARGET / mttd_multiplier
        self.mttd_multiplier = mttd_multiplier
        self.mttd = self.max_frequency * mttd_multiplier

        self.required_na = required_na or REQUIRED_NA_LOCATIONS
        self.required_eu = required_eu or REQUIRED_EU_LOCATIONS
        self.required_asia = required_asia or REQUIRED_ASIA_LOCATIONS

    def _parse_locations(self, locations_str: str) -> list:
        """Parse locations from CSV string format to list."""
        if not locations_str or locations_str == "[]":
            return []

        try:
            # Handle the CSV format: ["us-east-1", "eu-west-2"]
            # which appears as [""us-east-1"", ""eu-west-2""] in the raw CSV
            cleaned = locations_str.replace('""', '"')
            return json.loads(cleaned)
        except json.JSONDecodeError:
            # Fallback: try to extract location codes directly
            import re
            return re.findall(r'[a-z]{2}-[a-z]+-\d', locations_str)

    def _parse_bool(self, value: str) -> bool:
        """Parse boolean from CSV string."""
        return value.lower() == "true" if isinstance(value, str) else bool(value)

    def _parse_frequency(self, value: str) -> float:
        """Parse frequency from CSV string."""
        try:
            return float(value)
        except (ValueError, TypeError):
            return 0.0

    def _categorize_locations(self, locations: list) -> dict:
        """Categorize locations by region."""
        locations_set = set(locations)

        na = locations_set & (self.required_na | {"us-east-1", "us-east-2", "us-west-1", "us-west-2", "ca-central-1"})
        eu = locations_set & (self.required_eu | {"eu-west-1", "eu-central-1", "eu-west-2", "eu-west-3", "eu-north-1", "eu-south-1", "me-south-1", "af-south-1"})
        asia = locations_set & (self.required_asia | {"ap-southeast-1", "ap-northeast-1", "ap-northeast-3", "ap-east-1", "ap-southeast-2", "ap-northeast-2", "ap-south-1", "ap-southeast-3"})
        sa = locations_set & SA_LOCATIONS

        return {
            "na": sorted(na),
            "eu": sorted(eu),
            "asia": sorted(asia),
            "sa": sorted(sa),
        }

    def analyze_check(self, row: dict) -> CheckAnalysisResult:
        """
        Analyze a single check row against criteria.

        Args:
            row: Dictionary containing check data from CSV

        Returns:
            CheckAnalysisResult with full analysis
        """
        # Parse basic fields
        checkid = row.get("checkid", "")
        check_name = row.get("check_name", "")
        checktype = row.get("checktype", "")
        group_name = row.get("group_name", "")
        groupid = row.get("groupid", "")

        # Parse activation status
        is_active = self._parse_bool(row.get("check_activated", "false"))

        # Parse frequency (always from check level)
        frequency = self._parse_frequency(row.get("frequency", "0"))

        # Parse locations - need to handle duplicate column names
        # CSV columns: index 5 = check locations, index 10 = group locations
        # When read as dict, we need to handle this carefully
        check_locations_raw = row.get("locations", "[]")

        # The CSV has duplicate "locations" columns - we need both
        # Row format: checkid, check_name, checktype, groupid, frequency, locations(check),
        #             runparallel(check), check_activated, check_tags, group_name,
        #             locations(group), runparallel(group), ...

        # If row is from DictReader with duplicate handling, access by position
        if hasattr(row, '_fields') or isinstance(row, (list, tuple)):
            check_locations = self._parse_locations(row[5] if len(row) > 5 else "[]")
            group_locations = self._parse_locations(row[10] if len(row) > 10 else "[]")
            check_parallel = self._parse_bool(row[6] if len(row) > 6 else "false")
            group_parallel = self._parse_bool(row[11] if len(row) > 11 else "false")
        else:
            # Handle as regular dict - need special processing for duplicate columns
            check_locations = self._parse_locations(check_locations_raw)
            group_locations = []  # Will be set via special handling
            check_parallel = self._parse_bool(row.get("runparallel", "false"))
            group_parallel = False

        # Determine effective values based on override logic
        # Group overrides check when group value is non-empty
        if group_locations:
            effective_locations = group_locations
            group_override_locations = True
        else:
            effective_locations = check_locations
            group_override_locations = False

        # For parallel, group always overrides (per instructions)
        # But we need to check if group has a meaningful value
        group_override_parallel = group_override_locations  # Same logic for now
        parallel = group_parallel if group_override_parallel else check_parallel

        # Calculate MTTD
        potential_mttd = frequency * self.mttd_multiplier
        meets_mttd_target = frequency <= self.max_frequency

        # Categorize locations
        categorized = self._categorize_locations(effective_locations)

        # Check completeness
        na_set = set(categorized["na"])
        eu_set = set(categorized["eu"])
        asia_set = set(categorized["asia"])

        na_complete = self.required_na.issubset(na_set)
        eu_complete = self.required_eu.issubset(eu_set)
        asia_complete = self.required_asia.issubset(asia_set)

        na_missing = sorted(self.required_na - na_set)
        eu_missing = sorted(self.required_eu - eu_set)
        asia_missing = sorted(self.required_asia - asia_set)

        # Determine if review is required (ordered by priority)
        review_reasons = []
        total_locations = len(effective_locations)

        # 1. Parallel check first
        if not parallel:
            review_reasons.append("Not running in parallel")

        # 2. Frequency/MTTD check
        if not meets_mttd_target:
            review_reasons.append(f"Frequency {frequency:.0f}min (MTTD {potential_mttd:.1f}min exceeds {self.mttd}min target)")

        # 3. Total locations if less than 4
        if total_locations < 4:
            review_reasons.append(f"Only {total_locations} location(s) configured")

        # 4. Missing regional locations
        if not na_complete:
            review_reasons.append(f"Missing NA locations: {', '.join(na_missing)}")

        if not eu_complete:
            review_reasons.append(f"Missing EU locations: {', '.join(eu_missing)}")

        if not asia_complete:
            review_reasons.append(f"Missing Asia locations: {', '.join(asia_missing)}")

        requires_review = len(review_reasons) > 0

        return CheckAnalysisResult(
            checkid=checkid,
            check_name=check_name,
            checktype=checktype,
            group_name=group_name,
            groupid=groupid,
            is_active=is_active,
            requires_review=requires_review,
            frequency=frequency,
            potential_mttd=potential_mttd,
            meets_mttd_target=meets_mttd_target,
            group_override_locations=group_override_locations,
            group_override_parallel=group_override_parallel,
            parallel=parallel,
            effective_locations=effective_locations,
            total_locations=len(effective_locations),
            na_locations=categorized["na"],
            na_count=len(categorized["na"]),
            na_complete=na_complete,
            na_missing=na_missing,
            sa_locations=categorized["sa"],
            sa_count=len(categorized["sa"]),
            eu_locations=categorized["eu"],
            eu_count=len(categorized["eu"]),
            eu_complete=eu_complete,
            eu_missing=eu_missing,
            asia_locations=categorized["asia"],
            asia_count=len(categorized["asia"]),
            asia_complete=asia_complete,
            asia_missing=asia_missing,
            review_reasons=review_reasons,
        )

    def analyze_csv(self, filepath: str) -> list[CheckAnalysisResult]:
        """
        Analyze all checks in a CSV file.

        Args:
            filepath: Path to the CSV file

        Returns:
            List of CheckAnalysisResult objects
        """
        results = []
        filepath = Path(filepath)

        with open(filepath, "r", encoding="utf-8") as f:
            # Read as list of lists to handle duplicate column names
            reader = csv.reader(f)
            headers = next(reader)

            for row in reader:
                if len(row) < 12:
                    continue

                # Create a dict-like object that preserves position access
                row_data = {
                    "checkid": row[0],
                    "check_name": row[1],
                    "checktype": row[2],
                    "groupid": row[3],
                    "frequency": row[4],
                    "check_locations": row[5],
                    "check_runparallel": row[6],
                    "check_activated": row[7],
                    "check_tags": row[8],
                    "group_name": row[9],
                    "group_locations": row[10],
                    "group_runparallel": row[11],
                    "group_activated": row[12] if len(row) > 12 else "",
                    "group_tags": row[13] if len(row) > 13 else "",
                }

                result = self._analyze_row(row_data)
                results.append(result)

        return results

    def _analyze_row(self, row: dict) -> CheckAnalysisResult:
        """Analyze a row with explicit column mapping."""
        checkid = row["checkid"]
        check_name = row["check_name"]
        checktype = row["checktype"]
        group_name = row["group_name"]
        groupid = row["groupid"]

        is_active = self._parse_bool(row["check_activated"])
        frequency = self._parse_frequency(row["frequency"])

        check_locations = self._parse_locations(row["check_locations"])
        group_locations = self._parse_locations(row["group_locations"])
        check_parallel = self._parse_bool(row["check_runparallel"])
        group_parallel = self._parse_bool(row["group_runparallel"])

        # Override logic: group overrides check when group is non-empty
        if group_locations:
            effective_locations = group_locations
            group_override_locations = True
        else:
            effective_locations = check_locations
            group_override_locations = False

        # Parallel: group overrides when group locations override
        if group_override_locations:
            parallel = group_parallel
            group_override_parallel = True
        else:
            parallel = check_parallel
            group_override_parallel = False

        # Calculate MTTD
        potential_mttd = frequency * self.mttd_multiplier
        meets_mttd_target = frequency <= self.max_frequency

        # Categorize locations
        categorized = self._categorize_locations(effective_locations)

        # Check completeness
        na_set = set(categorized["na"])
        eu_set = set(categorized["eu"])
        asia_set = set(categorized["asia"])

        na_complete = self.required_na.issubset(na_set)
        eu_complete = self.required_eu.issubset(eu_set)
        asia_complete = self.required_asia.issubset(asia_set)

        na_missing = sorted(self.required_na - na_set)
        eu_missing = sorted(self.required_eu - eu_set)
        asia_missing = sorted(self.required_asia - asia_set)

        # Determine review reasons (ordered by priority)
        review_reasons = []
        total_locations = len(effective_locations)

        # 1. Parallel check first
        if not parallel:
            review_reasons.append("Not running in parallel")

        # 2. Frequency/MTTD check
        if not meets_mttd_target:
            review_reasons.append(f"Frequency {frequency:.0f}min (MTTD {potential_mttd:.1f}min exceeds {self.mttd}min target)")

        # 3. Total locations if less than 4
        if total_locations < 4:
            review_reasons.append(f"Only {total_locations} location(s) configured")

        # 4. Missing regional locations
        if not na_complete:
            review_reasons.append(f"Missing NA locations: {', '.join(na_missing)}")

        if not eu_complete:
            review_reasons.append(f"Missing EU locations: {', '.join(eu_missing)}")

        if not asia_complete:
            review_reasons.append(f"Missing Asia locations: {', '.join(asia_missing)}")

        requires_review = len(review_reasons) > 0

        return CheckAnalysisResult(
            checkid=checkid,
            check_name=check_name,
            checktype=checktype,
            group_name=group_name,
            groupid=groupid,
            is_active=is_active,
            requires_review=requires_review,
            frequency=frequency,
            potential_mttd=potential_mttd,
            meets_mttd_target=meets_mttd_target,
            group_override_locations=group_override_locations,
            group_override_parallel=group_override_parallel,
            parallel=parallel,
            effective_locations=effective_locations,
            total_locations=len(effective_locations),
            na_locations=categorized["na"],
            na_count=len(categorized["na"]),
            na_complete=na_complete,
            na_missing=na_missing,
            sa_locations=categorized["sa"],
            sa_count=len(categorized["sa"]),
            eu_locations=categorized["eu"],
            eu_count=len(categorized["eu"]),
            eu_complete=eu_complete,
            eu_missing=eu_missing,
            asia_locations=categorized["asia"],
            asia_count=len(categorized["asia"]),
            asia_complete=asia_complete,
            asia_missing=asia_missing,
            review_reasons=review_reasons,
        )

    def generate_report(
        self,
        results: list[CheckAnalysisResult],
        output_path: str,
        include_passing: bool = True,
    ) -> Path:
        """
        Generate CSV report from analysis results.

        Args:
            results: List of CheckAnalysisResult objects
            output_path: Path for output CSV file
            include_passing: Whether to include checks that don't require review

        Returns:
            Path to generated report file
        """
        output_path = Path(output_path)

        # Filter if needed
        if not include_passing:
            results = [r for r in results if r.requires_review]

        fieldnames = [
            "checkid",
            "check_name",
            "checktype",
            "group_name",
            "groupid",
            "is_active",
            "requires_review",
            "review_reasons",
            "meets_mttd_target",
            "potential_mttd",
            "frequency",
            "group_override_locations",
            "group_override_parallel",
            "parallel",
            "total_locations",
            "na_locations",
            "na_count",
            "na_complete",
            "na_missing",
            "sa_locations",
            "sa_count",
            "eu_locations",
            "eu_count",
            "eu_complete",
            "eu_missing",
            "asia_locations",
            "asia_count",
            "asia_complete",
            "asia_missing",
        ]

        with open(output_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()

            for result in results:
                writer.writerow({
                    "checkid": result.checkid,
                    "check_name": result.check_name,
                    "checktype": result.checktype,
                    "group_name": result.group_name,
                    "groupid": result.groupid,
                    "is_active": result.is_active,
                    "requires_review": result.requires_review,
                    "review_reasons": "; ".join(result.review_reasons),
                    "meets_mttd_target": result.meets_mttd_target,
                    "potential_mttd": result.potential_mttd,
                    "frequency": result.frequency,
                    "group_override_locations": result.group_override_locations,
                    "group_override_parallel": result.group_override_parallel,
                    "parallel": result.parallel,
                    "total_locations": result.total_locations,
                    "na_locations": ", ".join(result.na_locations),
                    "na_count": result.na_count,
                    "na_complete": result.na_complete,
                    "na_missing": ", ".join(result.na_missing),
                    "sa_locations": ", ".join(result.sa_locations),
                    "sa_count": result.sa_count,
                    "eu_locations": ", ".join(result.eu_locations),
                    "eu_count": result.eu_count,
                    "eu_complete": result.eu_complete,
                    "eu_missing": ", ".join(result.eu_missing),
                    "asia_locations": ", ".join(result.asia_locations),
                    "asia_count": result.asia_count,
                    "asia_complete": result.asia_complete,
                    "asia_missing": ", ".join(result.asia_missing),
                })

        return output_path

    def get_summary(self, results: list[CheckAnalysisResult]) -> dict:
        """
        Generate summary statistics from analysis results.

        Args:
            results: List of CheckAnalysisResult objects

        Returns:
            Dictionary with summary statistics
        """
        total = len(results)
        active = sum(1 for r in results if r.is_active)
        requires_review = sum(1 for r in results if r.requires_review)
        meets_mttd = sum(1 for r in results if r.meets_mttd_target)
        parallel_true = sum(1 for r in results if r.parallel)
        na_complete = sum(1 for r in results if r.na_complete)
        eu_complete = sum(1 for r in results if r.eu_complete)
        asia_complete = sum(1 for r in results if r.asia_complete)
        all_regions_complete = sum(
            1 for r in results
            if r.na_complete and r.eu_complete and r.asia_complete
        )

        return {
            "total_checks": total,
            "active_checks": active,
            "inactive_checks": total - active,
            "requires_review": requires_review,
            "passing": total - requires_review,
            "pass_rate": f"{((total - requires_review) / total * 100):.1f}%" if total > 0 else "N/A",
            "meets_mttd_target": meets_mttd,
            "parallel_enabled": parallel_true,
            "na_complete": na_complete,
            "eu_complete": eu_complete,
            "asia_complete": asia_complete,
            "all_regions_complete": all_regions_complete,
        }
