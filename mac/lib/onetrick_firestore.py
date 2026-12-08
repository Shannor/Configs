"""Prepare the local Firestore database for a OneTrick preview."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.request import Request, urlopen

import harness_core as hc

EMULATOR_IMAGE = "gcr.io/google.com/cloudsdktool/google-cloud-cli:emulators"
EMULATOR_BINARY = "/google-cloud-sdk/platform/cloud-firestore-emulator/cloud_firestore_emulator"
FIXTURE_PROJECT = "demo-onetrick-ot42"
CLONE_PROJECT = "gruntt-destiny"
DATABASE = "(default)"
SESSION_ROUTE = "/profile/user-owner/c/owner/sessions/ot42-preview"


def request_json(url: str, payload: dict[str, Any] | None = None, *, timeout: int = 5) -> dict[str, Any]:
    data = json.dumps(payload).encode() if payload is not None else None
    request = Request(url, data=data, headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=timeout) as response:
        body = response.read()
    return json.loads(body) if body else {}


def firestore_value(value: Any) -> dict[str, Any]:
    if isinstance(value, str):
        return {"stringValue": value}
    if isinstance(value, datetime):
        return {"timestampValue": value.isoformat()}
    if isinstance(value, bool):
        return {"booleanValue": value}
    if isinstance(value, int):
        return {"integerValue": str(value)}
    if isinstance(value, float):
        return {"doubleValue": value}
    if isinstance(value, list):
        return {"arrayValue": {"values": [firestore_value(item) for item in value]}}
    return {"mapValue": {"fields": firestore_fields(value)}}


def firestore_fields(document: dict[str, Any]) -> dict[str, Any]:
    return {key: firestore_value(value) for key, value in document.items()}


def fixture_documents() -> dict[str, dict[str, Any]]:
    start = datetime(2026, 12, 7, 18, tzinfo=timezone.utc)
    now = datetime.now(timezone.utc)
    session_id = "ot42-preview"
    match_ids = [f"preview-match-{index}" for index in range(1, 5)]
    documents = {
        f"sessions/{session_id}": {
            "id": session_id, "userId": "user-owner", "characterId": "owner",
            "name": "Trials Fireteam", "status": "complete", "startedAt": start,
            "completedAt": start.replace(minute=35), "aggregateIds": match_ids,
        },
    }
    characters = {
        "owner": ("Session Owner", "Hunter"),
        "teammate": ("Fireteam Companion", "Warlock"),
    }
    for character_id, (display_name, character_class) in characters.items():
        user_id = f"user-{character_id}"
        snapshot_id = f"preview-{character_id}"
        documents[f"users/{user_id}"] = {
            "id": user_id, "displayName": display_name, "uniqueName": display_name,
            "characterIds": [character_id], "lastUpdatedCharacters": now,
            "characters": [{
                "id": character_id, "class": character_class, "race": "Human", "light": 200,
                "emblemURL": "/favicon.ico", "emblemBackgroundURL": "/favicon.ico",
            }],
        }
        documents[f"snapshots/{snapshot_id}"] = {
            "id": snapshot_id, "characterId": character_id, "userId": user_id,
            "name": "Solar Pulse", "createdAt": start, "updatedAt": start,
            "loadout": {
                "1498876634": {"itemHash": 1001, "name": "Pulse Rifle", "itemProperties": {
                    "baseItemInfo": {
                        "itemHash": 1001, "name": "Pulse Rifle", "itemTypeDisplayName": "Pulse Rifle",
                        "bucketHash": 1498876634, "icon": "/favicon.ico",
                    },
                }},
                "3284755031": {"itemHash": 1002, "name": "Solar", "itemProperties": {
                    "baseItemInfo": {"itemHash": 1002, "name": "Solar", "icon": "/favicon.ico"},
                }},
            },
        }

    for index, match in enumerate(match_ids):
        period = start.replace(minute=index * 8)
        links = {
            character_id: {
                "characterId": character_id, "userId": f"user-{character_id}", "displayName": display_name,
                "snapshotId": f"preview-{character_id}", "confidenceLevel": "high",
                "characterClass": character_class, "emblemUrl": "/favicon.ico",
                "sessionId": session_id if character_id == "owner" else "companion-session",
            }
            for character_id, (display_name, character_class) in characters.items()
        }
        performance = {
            character_id: {"playerStats": {
                key: {"value": float(value)}
                for key, value in {
                    "kills": 12 + index - player, "deaths": 7, "assists": 3,
                    "standing": 0, "team": 1, "fireTeamId": 99,
                }.items()
            }}
            for player, character_id in enumerate(characters)
        }
        documents[f"aggregates/{match}"] = {
            "id": match, "activityId": f"activity-{index}", "createdAt": period,
            "snapshotLinks": links, "performance": performance,
            "activityHistory": {
                "period": period, "location": "Endless Vale", "activity": "Trials of Osiris",
                "estimatedGameMode": "trials", "imageUrl": "/favicon.ico", "activityIcon": "/favicon.ico",
            },
        }
    return documents


def seed_fixture(host: str) -> None:
    database_path = f"projects/{FIXTURE_PROJECT}/databases/{DATABASE}"
    writes = [
        {"update": {"name": f"{database_path}/documents/{path}", "fields": firestore_fields(doc)}}
        for path, doc in fixture_documents().items()
    ]
    request_json(f"http://{host}/v1/{database_path}/documents:commit", {"writes": writes})


def read_users(host: str, project: str) -> dict[str, Any] | None:
    url = (
        f"http://{host}/v1/projects/{project}/databases/{DATABASE}/documents/users"
        "?pageSize=1&mask.fieldPaths=id"
    )
    try:
        return request_json(url)
    except (URLError, ValueError, OSError):
        return None


def stop_emulator(container: str | None) -> bool:
    return bool(container and hc.run_cmd(["docker", "stop", container], timeout=30).returncode == 0)


def prepare(source: str, port: int, export_path: Path | None, previous: dict[str, Any] | None) -> dict[str, Any]:
    if not 1 <= port <= 65535:
        raise RuntimeError("Firestore emulator port must be between 1 and 65535.")
    if export_path and (source != "clone" or not export_path.is_file() or
                        not export_path.name.endswith(".overall_export_metadata")):
        raise RuntimeError("--firestore-export requires clone mode and a Firestore .overall_export_metadata file.")

    host = f"127.0.0.1:{port}"
    project = FIXTURE_PROJECT if source == "fixture" else CLONE_PROJECT
    config = {
        "source": source, "host": host, "project": project, "database": DATABASE,
        "export": str(export_path) if export_path else None,
    }
    if previous:
        if any(previous.get(key) != value for key, value in config.items()):
            raise RuntimeError("Stop this harness preview before changing its Firestore configuration.")
    users = read_users(host, project)
    if previous and users is not None:
        if source == "fixture":
            seed_fixture(host)
        elif not users.get("documents"):
            raise RuntimeError(f"The emulator at {host} has no users in {project}/{DATABASE}.")
        return previous

    container = None
    if users is None:
        if source == "clone" and not export_path:
            raise RuntimeError("Start the production-clone emulator or pass --firestore-export to import a local copy.")
        command = ["docker", "run", "--detach", "--rm", "-p", f"{host}:8080"]
        if export_path:
            command.extend(["--mount", f"type=bind,source={export_path.parent},target=/seed,readonly"])
        command.extend([EMULATOR_IMAGE, EMULATOR_BINARY, "--host=0.0.0.0", "--port=8080"])
        result = hc.run_cmd(command, timeout=120)
        if result.returncode:
            raise RuntimeError(f"Could not start Firestore emulator: {result.stderr.strip()}")
        container = result.stdout.strip()
    elif export_path:
        raise RuntimeError("Choose a free --emulator-port when importing a Firestore export.")

    try:
        deadline = time.monotonic() + 30
        while users is None and time.monotonic() < deadline:
            time.sleep(0.5)
            users = read_users(host, project)
        if users is None:
            raise RuntimeError(f"Firestore emulator did not become ready at {host}.")
        if export_path:
            request_json(
                f"http://{host}/emulator/v1/projects/{project}:import",
                {"database": f"projects/{project}/databases/{DATABASE}",
                 "export_directory": f"/seed/{export_path.name}"},
                timeout=120,
            )
            users = read_users(host, project)
        if source == "fixture":
            seed_fixture(host)
        elif not users or not users.get("documents"):
            raise RuntimeError(f"The emulator at {host} has no users in {project}/{DATABASE}.")
    except Exception:
        stop_emulator(container)
        raise

    return {**config, "container": container}


def backend_env(config: dict[str, Any]) -> dict[str, str]:
    return {
        "FIRESTORE_EMULATOR_HOST": config["host"],
        "GCP_PROJECT_ID": config["project"],
        "FIRESTORE_DATABASE_ID": config["database"],
        "MANIFEST_DATABASE_ID": config["database"],
    }
