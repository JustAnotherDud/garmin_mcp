"""
download_fit: download the original FIT (zip) of Garmin activities.

Uses the official Garmin Connect Personal API (separate from the garminconnect
login used by the other tools). Mirrors D:\\backups\\garmin-fit\\backup_garmin_fit.py:
same key source, same file name (activity-<id>.zip), same retries, same index.csv.

The API key is read from GARMIN_PERSONAL_API_KEY in the .env file and is never
logged or returned.
"""
import csv
import json
import os
import re
import time
from datetime import date as _date
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from dotenv import load_dotenv

ENV_PATH = Path(os.environ.get("GARMIN_FIT_ENV", r"D:\sync_hub\config\.env"))
BASE_DIR = Path(os.environ.get("GARMIN_FIT_DIR", r"D:\backups\garmin-fit"))
FIT_DIR = BASE_DIR / "fit"
INDEX_CSV = BASE_DIR / "index.csv"
INDEX_HEADER = ["activityId", "startTimeLocal", "type", "name", "distance_m"]

PAGE_SIZE = 100
MAX_RETRIES = 4
RETRY_STATUS = (429, 500, 502, 503, 504)


class FitError(Exception):
    """Clean, user-facing error (no stack trace)."""


def _short(exc: Exception) -> str:
    return f"{type(exc).__name__}: {str(exc)[:200]}"


def _open_client():
    """Return (context stack, client). Imports lazily so the server starts without the package."""
    try:
        from garmin_personal_api import GarminPersonalApiClient, PersonalApiAuthenticator
    except ImportError as exc:
        raise FitError("pacote garmin-connect-personal-api-python em falta") from exc

    load_dotenv(ENV_PATH)
    api_key = os.environ.get("GARMIN_PERSONAL_API_KEY", "").strip()
    if not api_key:
        raise FitError(f"GARMIN_PERSONAL_API_KEY vazia ou ausente em {ENV_PATH}")
    try:
        with PersonalApiAuthenticator() as auth:
            token = auth.obtain_token(api_key)
    except Exception as exc:  # noqa: BLE001
        raise FitError(f"autenticacao falhou ({_short(exc)})") from exc
    return GarminPersonalApiClient(token.access_token)


def _download_with_retry(client, activity_id: int) -> bytes:
    from garmin_personal_api import HttpError

    delay = 5.0
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            return client.download_activity(activity_id)
        except HttpError as exc:
            if exc.status_code in RETRY_STATUS and attempt < MAX_RETRIES:
                time.sleep(delay)
                delay *= 2
                continue
            raise


def _as_list(payload) -> List[dict]:
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for value in payload.values():
            if isinstance(value, list):
                return value
    return []


def _activities_for_date(client, day: str) -> List[dict]:
    found: List[dict] = []
    start = 0
    while True:
        page = _as_list(client.search_activities(
            start=start, limit=PAGE_SIZE, start_date=day, end_date=day))
        found.extend(page)
        if len(page) < PAGE_SIZE:
            break
        start += PAGE_SIZE
    # filtro local: nao confiar em como a API trata o limite do intervalo
    return [a for a in found if str(a.get("startTimeLocal") or "")[:10] == day]


def _update_index(rows: List[dict]) -> None:
    """Append rows whose activityId is not yet in index.csv."""
    if not rows:
        return
    known = set()
    if INDEX_CSV.exists():
        with INDEX_CSV.open(newline="", encoding="utf-8") as fh:
            known = {r.get("activityId") for r in csv.DictReader(fh)}
    new = [a for a in rows if str(a.get("activityId")) not in known]
    if not new:
        return
    write_header = not INDEX_CSV.exists() or INDEX_CSV.stat().st_size == 0
    with INDEX_CSV.open("a", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        if write_header:
            writer.writerow(INDEX_HEADER)
        for a in new:
            writer.writerow([
                a.get("activityId"),
                a.get("startTimeLocal"),
                (a.get("activityType") or {}).get("typeKey"),
                a.get("activityName"),
                a.get("distance"),
            ])


def _fetch_one(client, activity_id: int) -> Dict[str, Any]:
    target = FIT_DIR / f"activity-{activity_id}.zip"
    if target.exists() and target.stat().st_size > 0:
        return {"activity_id": activity_id, "path": str(target),
                "size_bytes": target.stat().st_size, "downloaded": False}
    try:
        content = _download_with_retry(client, activity_id)
    except Exception as exc:  # noqa: BLE001
        return {"activity_id": activity_id, "downloaded": False, "error": _short(exc)}
    tmp = target.with_suffix(".zip.part")
    tmp.write_bytes(content)
    tmp.replace(target)
    return {"activity_id": activity_id, "path": str(target),
            "size_bytes": len(content), "downloaded": True}


def download_fit_impl(activity_id: Optional[Union[int, str]] = None,
                      date: Optional[str] = None) -> Dict[str, Any]:
    if (activity_id is None) == (date is None):
        raise FitError("indica activity_id ou date (so um dos dois)")
    FIT_DIR.mkdir(parents=True, exist_ok=True)

    if activity_id is not None:
        if not re.fullmatch(r"\d+", str(activity_id).strip()):
            raise FitError(f"activity_id invalido: {activity_id!r}")
        aid = int(str(activity_id).strip())
        # ja existe: nao precisa de autenticar
        target = FIT_DIR / f"activity-{aid}.zip"
        if target.exists() and target.stat().st_size > 0:
            return {"activities": [_fetch_one(None, aid)]}
        with _open_client() as client:
            return {"activities": [_fetch_one(client, aid)]}

    try:
        day = _date.fromisoformat(str(date)).isoformat()
    except ValueError:
        raise FitError(f"date invalida (esperado YYYY-MM-DD): {date!r}")
    with _open_client() as client:
        try:
            acts = _activities_for_date(client, day)
        except Exception as exc:  # noqa: BLE001
            raise FitError(f"listagem falhou ({_short(exc)})") from exc
        results = []
        for a in acts:
            if not a.get("activityId"):
                continue
            r = _fetch_one(client, int(a["activityId"]))
            r["name"] = a.get("activityName")
            results.append(r)
            if r["downloaded"]:
                time.sleep(0.5)  # gentil com a API, como o script
        _update_index([a for a, r in zip(acts, results) if "error" not in r])
    return {"date": day, "activities": results}


def register_tools(app):
    @app.tool()
    def download_fit(activity_id: Optional[Union[int, str]] = None,
                     date: Optional[str] = None) -> str:
        """Download the original FIT file (zip) of a Garmin activity.

        Give activity_id, or date (YYYY-MM-DD) to fetch every activity of that day.
        Saves to D:\\backups\\garmin-fit\\fit\\activity-<id>.zip (same as the backup
        script) and updates index.csv. Files already present are not downloaded
        again. Returns JSON: per activity, path, size_bytes and downloaded (bool).
        """
        try:
            return json.dumps(download_fit_impl(activity_id, date), ensure_ascii=False)
        except FitError as exc:
            return json.dumps({"error": str(exc)}, ensure_ascii=False)
        except Exception as exc:  # noqa: BLE001
            return json.dumps({"error": _short(exc)}, ensure_ascii=False)

    return app
