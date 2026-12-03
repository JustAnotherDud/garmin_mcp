"""
Challenges and badges functions for Garmin Connect MCP Server
"""

import json
import datetime
from typing import Any, Dict, List, Optional, Union

# The garmin_client will be set by the main file
garmin_client = None

# Personal record type mappings: typeId -> (name, value_type)
# value_type: "time" (seconds), "distance" (meters), "count", "elevation" (meters), "days"
PR_TYPE_MAPPING = {
    1: ("Fastest 1K", "time"),
    2: ("Fastest Mile", "time"),
    3: ("Fastest 5K", "time"),
    4: ("Fastest 10K", "time"),
    5: ("Fastest Half Marathon", "time"),
    6: ("Fastest Marathon", "time"),
    7: ("Longest Run", "distance"),
    8: ("Longest Ride", "distance"),
    9: ("Most Elevation Gain Cycling", "elevation"),
    10: ("Fastest 100K Cycling", "time"),
    11: ("Fastest 40K Cycling", "time"),
    12: ("Most Steps Day", "count"),
    13: ("Most Steps Week", "count"),
    14: ("Most Steps Month", "count"),
    15: ("Longest Daily Goal Streak", "days"),
    16: ("Longest Weekly Goal Streak", "days"),
    17: ("Longest Pool Swim", "distance"),
    18: ("Fastest 100m Pool Swim", "time"),
    19: ("Fastest 400m Pool Swim", "time"),
    20: ("Fastest 500m Pool Swim", "time"),
    21: ("Fastest 800m Pool Swim", "time"),
    22: ("Fastest 1500m Pool Swim", "time"),
    23: ("Fastest 1 Mile Pool Swim", "time"),
}


def _format_time(seconds: float) -> str:
    """Format seconds into human-readable time string"""
    if seconds is None:
        return None
    total_seconds = int(seconds)
    hours = total_seconds // 3600
    minutes = (total_seconds % 3600) // 60
    secs = total_seconds % 60

    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def _format_distance(meters: float) -> str:
    """Format meters into human-readable distance string"""
    if meters is None:
        return None
    if meters >= 1000:
        return f"{meters / 1000:.2f} km"
    return f"{meters:.0f} m"


def _format_timestamp(timestamp_ms: int) -> str:
    """Convert millisecond timestamp to readable date string"""
    if timestamp_ms is None:
        return None
    dt = datetime.datetime.fromtimestamp(timestamp_ms / 1000.0)
    return dt.strftime("%Y-%m-%d")


def _format_pr_value(value: float, value_type: str) -> str:
    """Format a PR value based on its type"""
    if value is None:
        return None
    if value_type == "time":
        return _format_time(value)
    elif value_type == "distance":
        return _format_distance(value)
    elif value_type == "elevation":
        return f"{value:.0f} m"
    elif value_type == "count":
        return f"{int(value):,}"
    elif value_type == "days":
        return f"{int(value)} days"
    return str(value)


def configure(client):
    """Configure the module with the Garmin client instance"""
    global garmin_client
    garmin_client = client


def register_tools(app):
    """Register challenges-related tools with the MCP server app"""

    # get_goals removed: not used in this deployment

    @app.tool()
    async def get_personal_record() -> str:
        """Get personal records for user"""
        try:
            records = garmin_client.get_personal_record()
            if not records:
                return "No personal records found."

            # Curate the output
            curated_records = []
            for record in records:
                type_id = record.get("typeId")
                pr_info = PR_TYPE_MAPPING.get(type_id)

                if pr_info:
                    pr_name, value_type = pr_info
                else:
                    pr_name = f"Unknown Record (typeId={type_id})"
                    value_type = "unknown"

                raw_value = record.get("value")
                formatted_value = _format_pr_value(raw_value, value_type)

                curated_record = {
                    "record_type": pr_name,
                    "type_id": type_id,
                    "value": formatted_value,
                    "raw_value": raw_value,
                    "date": _format_timestamp(record.get("prStartTimeGMT")),
                }

                # Add activity info if available
                activity_id = record.get("activityId")
                if activity_id:
                    curated_record["activity_id"] = activity_id

                curated_records.append(curated_record)

            # Sort by type_id for consistent ordering
            curated_records.sort(key=lambda x: x["type_id"])

            return json.dumps(curated_records, indent=2)
        except Exception as e:
            return f"Error retrieving personal records: {str(e)}"

    # get_earned_badges removed: not used in this deployment
    # get_adhoc_challenges removed: not used in this deployment
    # get_available_badge_challenges removed: not used in this deployment
    # get_badge_challenges removed: not used in this deployment
    # get_non_completed_badge_challenges removed: not used in this deployment

    @app.tool()
    async def get_race_predictions(date: Optional[str] = None) -> str:
        """Get predicted race times based on current fitness level

        Returns Garmin's predictions for 5K, 10K, half marathon, and marathon
        finish times based on the user's recent training data and VO2 max.

        Args:
            date: Date in YYYY-MM-DD format (optional, omit for latest; predictions change daily)
        """
        try:
            if date:
                daily = garmin_client.get_race_predictions(
                    startdate=date, enddate=date, _type="daily"
                )
                predictions = daily[0] if isinstance(daily, list) and daily else None
            else:
                predictions = garmin_client.get_race_predictions()
            if not predictions:
                return "No race predictions found."

            # Format predictions with human-readable times
            curated = {
                "prediction_date": predictions.get("calendarDate"),
                "predictions": {
                    "5K": {
                        "time": _format_time(predictions.get("time5K")),
                        "time_seconds": predictions.get("time5K"),
                    },
                    "10K": {
                        "time": _format_time(predictions.get("time10K")),
                        "time_seconds": predictions.get("time10K"),
                    },
                    "half_marathon": {
                        "time": _format_time(predictions.get("timeHalfMarathon")),
                        "time_seconds": predictions.get("timeHalfMarathon"),
                    },
                    "marathon": {
                        "time": _format_time(predictions.get("timeMarathon")),
                        "time_seconds": predictions.get("timeMarathon"),
                    },
                },
            }

            return json.dumps(curated, indent=2)
        except Exception as e:
            return f"Error retrieving race predictions: {str(e)}"

    # get_inprogress_virtual_challenges removed: not used in this deployment

    return app
