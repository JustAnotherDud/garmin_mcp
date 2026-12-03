"""
Training and performance functions for Garmin Connect MCP Server
"""

import json
import datetime
from typing import Any, Dict, List, Optional, Union

# The garmin_client will be set by the main file
garmin_client = None

# Cache for activity type mapping
_activity_type_cache: Optional[Dict[int, str]] = None


def configure(client):
    """Configure the module with the Garmin client instance"""
    global garmin_client, _activity_type_cache
    garmin_client = client
    _activity_type_cache = None  # Reset cache when client changes


def register_tools(app):
    """Register training-related tools with the MCP server app"""

    # get_progress_summary_between_dates removed: not used in this deployment
    # get_hill_score removed: not used in this deployment
    # get_endurance_score removed: not used in this deployment
    # get_training_effect removed: not used in this deployment
    # get_hrv_data removed: not used in this deployment
    # get_fitnessage_data removed: not used in this deployment

    @app.tool()
    async def get_training_status(date: str) -> str:
        """Get training status with curated metrics

        Returns comprehensive training status including load, VO2 max, recovery,
        and training readiness indicators.

        Args:
            date: Date in YYYY-MM-DD format
        """
        try:
            status = garmin_client.get_training_status(date)
            if not status:
                return f"No training status data found for {date}."

            # Extract from nested structure
            recent_status = status.get("mostRecentTrainingStatus", {})
            latest_data = recent_status.get("latestTrainingStatusData", {})

            # Get first device data (usually the primary device)
            device_data = {}
            for device_id, data in latest_data.items():
                device_data = data
                break

            acwr_data = device_data.get("acuteTrainingLoadDTO", {})

            # VO2 Max data
            vo2_data = status.get("mostRecentVO2Max", {}).get("generic", {})

            # Training load balance
            load_balance = status.get("mostRecentTrainingLoadBalance", {})
            load_map = load_balance.get("metricsTrainingLoadBalanceDTOMap", {})
            load_data = {}
            for device_id, data in load_map.items():
                load_data = data
                break

            # Curate to essential fields only - remove userIds
            curated = {
                "date": device_data.get("calendarDate", date),
                # Training status
                "training_status": device_data.get("trainingStatus"),
                "training_status_feedback": device_data.get(
                    "trainingStatusFeedbackPhrase"
                ),
                "sport": device_data.get("sport"),
                "fitness_trend": device_data.get("fitnessTrend"),
                # Acute Chronic Workload Ratio
                "acute_load": acwr_data.get("dailyTrainingLoadAcute"),
                "chronic_load": acwr_data.get("dailyTrainingLoadChronic"),
                "load_ratio": acwr_data.get("dailyAcuteChronicWorkloadRatio"),
                "acwr_status": acwr_data.get("acwrStatus"),
                "acwr_percent": acwr_data.get("acwrPercent"),
                "optimal_chronic_load_min": acwr_data.get("minTrainingLoadChronic"),
                "optimal_chronic_load_max": acwr_data.get("maxTrainingLoadChronic"),
                # VO2 Max
                "vo2_max": vo2_data.get("vo2MaxValue"),
                "vo2_max_precise": vo2_data.get("vo2MaxPreciseValue"),
                # Monthly training load
                "monthly_load_aerobic_low": load_data.get("monthlyLoadAerobicLow"),
                "monthly_load_aerobic_high": load_data.get("monthlyLoadAerobicHigh"),
                "monthly_load_anaerobic": load_data.get("monthlyLoadAnaerobic"),
                "training_balance_feedback": load_data.get(
                    "trainingBalanceFeedbackPhrase"
                ),
            }

            # Remove None values
            curated = {k: v for k, v in curated.items() if v is not None}

            return json.dumps(curated, indent=2)
        except Exception as e:
            return f"Error retrieving training status data: {str(e)}"

    @app.tool()
    async def get_training_readiness(date: str) -> str:
        """Get current training readiness score (live value, not the morning snapshot)

        Garmin refreshes this reading through the day as sleep/HRV/recovery data
        comes in. This returns the most recent reading, with its score and the
        timestamp it was taken.

        Args:
            date: Date in YYYY-MM-DD format
        """
        try:
            readiness = garmin_client.get_training_readiness(date)
            if not readiness:
                return f"No training readiness data found for {date}."

            # API returns a list of readings for the day; last one is most recent
            entries = readiness if isinstance(readiness, list) else [readiness]
            latest = entries[-1]

            curated = {
                "date": latest.get("calendarDate", date),
                "timestamp": latest.get("timestampLocal") or latest.get("timestampGMT"),
                "score": latest.get("score"),
                "level": latest.get("level"),
                "feedback": latest.get("feedbackShort"),
                "input_context": latest.get("inputContext"),
            }

            # Remove None values
            curated = {k: v for k, v in curated.items() if v is not None}

            return json.dumps(curated, indent=2)
        except Exception as e:
            return f"Error retrieving training readiness data: {str(e)}"

    @app.tool()
    async def get_body_battery(date: str) -> str:
        """Get intraday Body Battery curve (timestamp + value per reading)

        Returns the full day's Body Battery curve, not just the daily min/max
        (those already come from get_stats).

        Args:
            date: Date in YYYY-MM-DD format
        """
        try:
            battery_data = garmin_client.get_body_battery(date)
            if not battery_data:
                return f"No body battery data found for {date}."

            day = battery_data[0] if isinstance(battery_data, list) else battery_data

            raw_points = day.get("bodyBatteryValuesArray") or day.get(
                "bodyBatteryValuesList", []
            )
            curve = []
            for point in raw_points:
                if isinstance(point, dict):
                    ts_ms = point.get("timestampGMT") or point.get("timestamp")
                    value = (
                        point.get("value")
                        if point.get("value") is not None
                        else point.get("level")
                    )
                elif isinstance(point, (list, tuple)) and len(point) >= 2:
                    # Wire format: [timestampGMT_ms, bodyBatteryLevel]
                    ts_ms, value = point[0], point[-1]
                else:
                    continue
                curve.append(
                    {
                        "timestamp": datetime.datetime.utcfromtimestamp(
                            ts_ms / 1000
                        ).isoformat()
                        + "Z",
                        "value": value,
                    }
                )

            curated = {
                "date": day.get("date") or day.get("calendarDate", date),
                "charged": day.get("charged") or day.get("chargedValue"),
                "drained": day.get("drained") or day.get("drainedValue"),
                "current_value": curve[-1]["value"] if curve else None,
                "current_timestamp": curve[-1]["timestamp"] if curve else None,
                "curve": curve,
            }

            # Remove None values (keep empty curve list if that's genuinely all we got)
            curated = {
                k: v for k, v in curated.items() if v is not None and v != []
            }

            return json.dumps(curated, indent=2)
        except Exception as e:
            return f"Error retrieving body battery data: {str(e)}"

    # get_cycling_ftp removed: not used in this deployment

    @app.tool()
    async def get_lactate_threshold(
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> str:
        """Get lactate threshold data

        Returns lactate threshold information, which is the exercise intensity at
        which lactate starts to accumulate in the blood. This is a key metric for
        endurance training.

        Args:
            start_date: Start date in YYYY-MM-DD format (optional, omit for latest)
            end_date: End date in YYYY-MM-DD format (optional, omit for latest)
        """
        try:
            # Call API with appropriate parameters
            if start_date and end_date:
                threshold = garmin_client.get_lactate_threshold(
                    latest=False,
                    start_date=start_date,
                    end_date=end_date,
                )
            else:
                threshold = garmin_client.get_lactate_threshold(latest=True)

            if not threshold:
                if start_date and end_date:
                    return f"No lactate threshold data found between {start_date} and {end_date}"
                return "No lactate threshold data found"

            # Handle different response formats based on query type
            if start_date and end_date:
                # Historical range format: {speed: [...], heartRate: [...], power: [...]}
                curated = {
                    "start_date": start_date,
                    "end_date": end_date,
                }

                # Process speed history
                speed_history = threshold.get("speed", [])
                if speed_history:
                    curated["speed_history"] = [
                        {
                            "date": entry.get("from"),
                            "speed_mps": entry.get("value"),
                            "series": entry.get("series"),
                        }
                        for entry in speed_history
                    ]

                # Process heart rate history
                hr_history = threshold.get("heartRate", [])
                if hr_history:
                    curated["heart_rate_history"] = [
                        {
                            "date": entry.get("from"),
                            "heart_rate_bpm": entry.get("value"),
                            "series": entry.get("series"),
                        }
                        for entry in hr_history
                    ]

                # Process power history
                power_history = threshold.get("power", [])
                if power_history:
                    curated["power_history"] = [
                        {
                            "date": entry.get("from"),
                            "power_watts": entry.get("value"),
                            "series": entry.get("series"),
                        }
                        for entry in power_history
                    ]
            else:
                # Latest format: {speed_and_heart_rate: {...}, power: {...}}
                speed_hr = threshold.get("speed_and_heart_rate", {})
                power = threshold.get("power", {})

                curated = {
                    # Speed and heart rate data
                    "lactate_threshold_speed_mps": speed_hr.get("speed"),
                    "lactate_threshold_heart_rate_bpm": speed_hr.get("heartRate"),
                    "heart_rate_cycling_bpm": speed_hr.get("heartRateCycling"),
                    "speed_hr_date": speed_hr.get("calendarDate"),
                    # Power data
                    "functional_threshold_power_watts": power.get(
                        "functionalThresholdPower"
                    ),
                    "weight_kg": power.get("weight"),
                    "power_to_weight": power.get("powerToWeight"),
                    "sport": power.get("sport"),
                    "power_date": power.get("calendarDate"),
                    "is_stale": power.get("isStale"),
                }

            # Remove None values
            curated = {k: v for k, v in curated.items() if v is not None}

            return json.dumps(curated, indent=2)
        except Exception as e:
            return f"Error retrieving lactate threshold data: {str(e)}"

    @app.tool()
    async def get_max_metrics(date: str) -> str:
        """Get VO2 max for a date (read-only)

        Args:
            date: Date in YYYY-MM-DD format
        """
        try:
            data = garmin_client.get_max_metrics(date)
            if not data:
                return f"No max metrics found for {date}"
            return json.dumps(data, indent=2)
        except Exception as e:
            return f"Error retrieving max metrics: {str(e)}"

    @app.tool()
    async def get_heart_rate_zones() -> str:
        """Get heart rate settings and zones (read-only)

        Returns max HR, resting HR, lactate threshold HR and zone floors per sport.
        """
        try:
            # ponytail: no wrapper in garminconnect 0.3.x, raw GET of the biometric endpoint
            data = garmin_client.connectapi("/biometric-service/heartRateZones")
            if not data:
                return "No heart rate zones found"
            return json.dumps(data, indent=2)
        except Exception as e:
            return f"Error retrieving heart rate zones: {str(e)}"

    # request_reload removed: not used in this deployment
    # get_training_load_trend removed: not used in this deployment
    # get_hrv_trend removed: not used in this deployment
    # get_vo2max_trend removed: not used in this deployment
    # get_respiration_trend removed: not used in this deployment

    return app
