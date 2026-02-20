"""
Configuration for Checkly check analysis.

Update these definitions as Checkly adds/removes regions or stakeholder requirements change.
"""

# MTTD Configuration
MTTD_MULTIPLIER = 2.5  # MTTD = frequency × this value
MTTD_TARGET = 5  # Target MTTD in minutes (checks must meet this)
MAX_FREQUENCY_FOR_TARGET = MTTD_TARGET / MTTD_MULTIPLIER  # frequency ≤ 2 for 5-min MTTD

# Required locations by region
# A check must have ALL locations in each region to pass

REQUIRED_NA_LOCATIONS = {
    "us-east-1",    # North Virginia
    "us-east-2",    # Ohio
    "us-west-1",    # North California
    "us-west-2",    # Oregon
    "ca-central-1", # Montreal
}

REQUIRED_EU_LOCATIONS = {
    "eu-west-1",    # Ireland
    "eu-central-1", # Frankfurt
    "eu-west-2",    # London
    "eu-west-3",    # Paris
    "me-south-1",   # Bahrain
    "af-south-1",   # Cape Town
}

REQUIRED_ASIA_LOCATIONS = {
    "ap-southeast-1", # Singapore
    "ap-northeast-1", # Tokyo
    "ap-southeast-2", # Sydney
    "ap-south-1",     # Mumbai
    "ap-northeast-2", # Seoul
    "ap-east-1",      # Hong Kong
}

# South America - tracked but not required for pass
SA_LOCATIONS = {
    "sa-east-1",  # São Paulo
}

# All available Checkly locations (for reference)
ALL_CHECKLY_LOCATIONS = {
    # Americas
    "us-east-1", "us-east-2", "us-west-1", "us-west-2", "ca-central-1", "sa-east-1",
    # EMEA
    "eu-west-1", "eu-central-1", "eu-west-2", "eu-west-3", "eu-north-1", "eu-south-1",
    "me-south-1", "af-south-1",
    # Asia Pacific
    "ap-southeast-1", "ap-northeast-1", "ap-northeast-3", "ap-east-1",
    "ap-southeast-2", "ap-northeast-2", "ap-south-1", "ap-southeast-3",
}

# Location display names (for reporting)
LOCATION_NAMES = {
    "us-east-1": "North Virginia",
    "us-east-2": "Ohio",
    "us-west-1": "North California",
    "us-west-2": "Oregon",
    "ca-central-1": "Montreal",
    "sa-east-1": "São Paulo",
    "eu-west-1": "Ireland",
    "eu-central-1": "Frankfurt",
    "eu-west-2": "London",
    "eu-west-3": "Paris",
    "eu-north-1": "Stockholm",
    "eu-south-1": "Milan",
    "me-south-1": "Bahrain",
    "af-south-1": "Cape Town",
    "ap-southeast-1": "Singapore",
    "ap-northeast-1": "Tokyo",
    "ap-northeast-3": "Osaka",
    "ap-east-1": "Hong Kong",
    "ap-southeast-2": "Sydney",
    "ap-northeast-2": "Seoul",
    "ap-south-1": "Mumbai",
    "ap-southeast-3": "Jakarta",
}
