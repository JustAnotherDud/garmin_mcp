"""
Activity Management functions for Garmin Connect MCP Server
"""
import json
import datetime
from typing import Any, Dict, List, Optional, Union

# The garmin_client will be set by the main file
garmin_client = None


def configure(client):
    """Configure the module with the Garmin client instance"""
    global garmin_client
    garmin_client = client


def register_tools(app):
    """Register activity management tools with the MCP server app"""

    # get_activities_by_date removed: not used in this deployment

    @app.tool()
    async def get_activities_fordate(date: str) -> str:
        """Get activities for a specific date

        Args:
            date: Date in YYYY-MM-DD format
        """
        try:
            data = garmin_client.get_activities_fordate(date)
            if not data:
                return f"No activities found for {date}"

            # Extract just the activities, not the embedded HR data
            activities_data = data.get('ActivitiesForDay', {})
            payload = activities_data.get('payload', [])

            if not payload:
                return f"No activities found for {date}"

            curated = {
                "date": date,
                "count": len(payload),
                "activities": []
            }

            for a in payload:
                activity = {
                    "id": a.get('activityId'),
                    "name": a.get('activityName'),
                    "type": a.get('activityType', {}).get('typeKey'),
                    "event_type": (a.get('eventType') or {}).get('typeKey'),
                    "start_time": a.get('startTimeLocal'),
                    "distance_meters": a.get('distance'),
                    "duration_seconds": a.get('duration'),
                    "calories": a.get('calories'),
                    "avg_hr_bpm": a.get('averageHR'),
                    "steps": a.get('steps'),
                    "lap_count": a.get('lapCount'),
                    "moderate_intensity_minutes": a.get('moderateIntensityMinutes'),
                    "vigorous_intensity_minutes": a.get('vigorousIntensityMinutes'),
                }
                # Remove None values
                activity = {k: v for k, v in activity.items() if v is not None}
                curated["activities"].append(activity)

            return json.dumps(curated, indent=2)
        except Exception as e:
            return f"Error retrieving activities for date: {str(e)}"

    # get_activity removed: not used in this deployment
    # set_activity_name removed: not used in this deployment

    @app.tool()
    async def get_activity_splits(activity_id: Union[int, str]) -> str:
        """Get splits for an activity

        Args:
            activity_id: ID of the activity to retrieve splits for
        """
        try:
            activity_id = int(activity_id)
            splits = garmin_client.get_activity_splits(activity_id)
            if not splits:
                return f"No splits found for activity with ID {activity_id}"

            # Curate the splits data
            laps = splits.get('lapDTOs', [])

            curated = {
                "activity_id": splits.get('activityId'),
                "lap_count": len(laps),
                "laps": []
            }

            for lap in laps:
                lap_data = {
                    "lap_number": lap.get('lapIndex'),
                    "start_time": lap.get('startTimeGMT'),
                    "distance_meters": lap.get('distance'),
                    "duration_seconds": lap.get('duration'),
                    "moving_duration_seconds": lap.get('movingDuration'),
                    "elapsed_duration_seconds": lap.get('elapsedDuration'),
                    "avg_speed_mps": lap.get('averageSpeed'),
                    "avg_moving_speed_mps": lap.get('averageMovingSpeed'),
                    "max_speed_mps": lap.get('maxSpeed'),
                    "avg_hr_bpm": lap.get('averageHR'),
                    "max_hr_bpm": lap.get('maxHR'),
                    "calories": lap.get('calories'),
                    "bmr_calories": lap.get('bmrCalories'),
                    "avg_cadence": lap.get('averageRunCadence'),
                    "avg_power_watts": lap.get('averagePower'),
                    "avg_swim_cadence": lap.get('averageSwimCadence'),
                    "active_length_count": lap.get('numberOfActiveLengths'),
                    "total_strokes": lap.get('totalNumberOfStrokes'),
                    "avg_strokes": lap.get('averageStrokes'),
                    "avg_swolf": lap.get('averageSWOLF'),
                    "avg_stroke_distance": lap.get('averageStrokeDistance'),
                    "intensity_type": lap.get('intensityType'),
                    "elevation_gain_meters": lap.get('elevationGain'),
                    "elevation_loss_meters": lap.get('elevationLoss'),
                    "workout_step_index": lap.get('wktStepIndex'),
                }

                length_dtos = lap.get('lengthDTOs', [])
                if length_dtos:
                    lap_data["lengths"] = []
                    for length in length_dtos:
                        length_data = {
                            "length_number": length.get('lengthIndex'),
                            "start_time": length.get('startTimeGMT'),
                            "distance_meters": length.get('distance'),
                            "duration_seconds": length.get('duration'),
                            "avg_speed_mps": length.get('averageSpeed'),
                            "max_speed_mps": length.get('maxSpeed'),
                            "calories": length.get('calories'),
                            "avg_hr_bpm": length.get('averageHR'),
                            "max_hr_bpm": length.get('maxHR'),
                            "total_strokes": length.get('totalNumberOfStrokes'),
                            "avg_swolf": length.get('averageSWOLF'),
                            "stroke": length.get('swimStroke'),
                        }
                        length_data = {
                            k: v for k, v in length_data.items() if v is not None
                        }
                        lap_data["lengths"].append(length_data)

                # Remove None values
                lap_data = {k: v for k, v in lap_data.items() if v is not None}
                curated["laps"].append(lap_data)

            return json.dumps(curated, indent=2)
        except Exception as e:
            return f"Error retrieving activity splits: {str(e)}"

    # get_activity_typed_splits removed: not used in this deployment
    # get_activity_split_summaries removed: not used in this deployment

    @app.tool()
    async def get_activity_weather(activity_id: Union[int, str]) -> str:
        """Get weather data for an activity

        Args:
            activity_id: ID of the activity to retrieve weather data for
        """
        try:
            activity_id = int(activity_id)
            weather = garmin_client.get_activity_weather(activity_id)
            if not weather:
                return f"No weather data found for activity with ID {activity_id}"

            # Curate weather data
            curated = {
                "activity_id": activity_id,
                "temperature_celsius": weather.get('temp'),
                "apparent_temperature_celsius": weather.get('apparentTemp'),
                "humidity_percent": weather.get('relativeHumidity'),
                "wind_speed_mps": weather.get('windSpeed'),
                "wind_direction_degrees": weather.get('windDirection'),
                "weather_type": weather.get('weatherTypeDTO', {}).get('weatherTypeName'),
                "weather_description": weather.get('weatherTypeDTO', {}).get('weatherTypeDesc'),
                "location": weather.get('issueLocation'),
                "issue_time": weather.get('issueDate'),
            }

            # Remove None values
            curated = {k: v for k, v in curated.items() if v is not None}

            return json.dumps(curated, indent=2)
        except Exception as e:
            return f"Error retrieving activity weather data: {str(e)}"

    # HR zones, power zones, gear, exercise sets, count_activities, get_activities, activity_types
    # removed: not used in this deployment

    return app
