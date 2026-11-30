"""
Notion Weekly tracker -> data/training_plan.json.

The "Race build" panel reads planned weekly km and long runs from
data/training_plan.json. This keeps that file in step with the Season 2026–27
Weekly tracker in Notion, so changing the plan in Notion is enough.

Uses life-hub's Notion integration token: NOTION_TOKEN from this repo's .env
if set, otherwise from life-hub's .env (LIFE_HUB_DIR, default ~/Git/life-hub).
The Weekly tracker must be shared with that integration. If the token is missing or the request fails, the sync
reports the error and the existing JSON file is left as it was.

Docs: https://developers.notion.com/reference/query-a-data-source
"""

import json
import os
from datetime import date
from pathlib import Path

import requests
from dotenv import dotenv_values, load_dotenv

load_dotenv()

API_URL = "https://api.notion.com/v1"
NOTION_VERSION = "2025-09-03"
DEFAULT_DATA_SOURCE_ID = "2008a89f-f3fe-4aff-b5fe-18da1c534562"  # Season 2026–27 Weekly tracker
PLAN_PATH = Path(__file__).resolve().parent.parent / "data" / "training_plan.json"
SOURCE_NOTE = (
    "Synced from the Notion 'Season 2026-27' weekly tracker by src/notion_plan_sync.py. "
    "Keys are Monday week starts; km = planned weekly running km, long = planned long run km."
)


def _token() -> str:
    token = os.environ.get("NOTION_TOKEN")
    if token:
        return token
    life_hub_env = Path(os.environ.get("LIFE_HUB_DIR", "~/Git/life-hub")).expanduser() / ".env"
    token = dotenv_values(life_hub_env).get("NOTION_TOKEN") if life_hub_env.exists() else None
    if not token:
        raise RuntimeError(f"NOTION_TOKEN is not set here or in {life_hub_env}")
    return token


def fetch_rows(data_source_id: str) -> list[dict]:
    headers = {
        "Authorization": f"Bearer {_token()}",
        "Notion-Version": NOTION_VERSION,
        "Content-Type": "application/json",
    }
    rows, cursor = [], None
    while True:
        body = {"page_size": 100}
        if cursor:
            body["start_cursor"] = cursor
        resp = requests.post(f"{API_URL}/data_sources/{data_source_id}/query", headers=headers, json=body, timeout=30)
        if resp.status_code == 404:
            raise RuntimeError(
                "Notion can't see the Weekly tracker. Share it with the life-hub integration (••• -> Connections)"
            )
        resp.raise_for_status()
        data = resp.json()
        rows.extend(data["results"])
        if not data.get("has_more"):
            return rows
        cursor = data["next_cursor"]


def _number(props: dict, name: str) -> float | None:
    prop = props.get(name)
    if not prop:
        raise RuntimeError(f"Weekly tracker has no '{name}' property")
    return prop.get("number")


def rows_to_plan(rows: list[dict]) -> dict:
    """One entry per week with a planned km, keyed by its Monday."""
    weeks = {}
    for row in rows:
        props = row["properties"]
        week_start = (props.get("Week start", {}).get("date") or {}).get("start")
        km = _number(props, "Planned km")
        if not week_start or km is None:
            continue
        ws = week_start[:10]
        if date.fromisoformat(ws).weekday() != 0:
            raise RuntimeError(f"Weekly tracker row starting {ws} is not a Monday")
        entry = {"km": km}
        long_run = _number(props, "Planned long run (km)")
        if long_run is not None:
            entry["long"] = long_run
        weeks[ws] = entry
    return {w: _clean(weeks[w]) for w in sorted(weeks)}


def _clean(entry: dict) -> dict:
    """Write 40 rather than 40.0, so the file diffs cleanly."""
    return {k: int(v) if float(v).is_integer() else v for k, v in entry.items()}


def diff_plans(old: dict, new: dict) -> list[str]:
    changes = []
    for w in sorted(old.keys() | new.keys()):
        if w not in old:
            changes.append(f"{w} added {new[w]}")
        elif w not in new:
            changes.append(f"{w} removed")
        elif old[w] != new[w]:
            changes.append(f"{w} {old[w]} -> {new[w]}")
    return changes


def _dump(weeks: dict) -> str:
    """One line per week, like the hand-written file, so diffs stay readable."""
    lines = [f'    "{w}": {json.dumps(e)}' for w, e in weeks.items()]
    return (
        "{\n"
        f'  "_source": {json.dumps(SOURCE_NOTE, ensure_ascii=False)},\n'
        '  "weeks": {\n' + ",\n".join(lines) + "\n  }\n}\n"
    )


def sync(path: Path = PLAN_PATH) -> dict:
    data_source_id = os.environ.get("NOTION_PLAN_DATA_SOURCE_ID", DEFAULT_DATA_SOURCE_ID)
    new = rows_to_plan(fetch_rows(data_source_id))
    if not new:
        raise RuntimeError("Weekly tracker returned no weeks with a planned km; leaving the plan file unchanged")
    old = json.loads(path.read_text())["weeks"] if path.exists() else {}
    changes = diff_plans(old, new)
    if changes:
        path.write_text(_dump(new))
    return {"weeks": len(new), "changes": changes}


if __name__ == "__main__":
    print(sync())
