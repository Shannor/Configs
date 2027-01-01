"""Factory triage snapshot readers shared by its local displays."""


def blocked_work(snapshot):
    """Use configured stages when present and handle snapshots from older triage runs."""
    stages = snapshot.get("blocked_stages", ("Ready", "In Progress", "In Review"))
    return [row for row in snapshot.get("blocked", []) if row.get("stage") in stages]


def focus_epic_ids(snapshot):
    return {
        str(row["id"]) for row in (snapshot.get("focus_epics") or [])
        if isinstance(row, dict) and row.get("id")
    }


def active_cap_items(snapshot):
    epics = focus_epic_ids(snapshot)
    return [
        row for row in (snapshot.get("active") or [])
        if isinstance(row, dict) and row.get("id") and str(row["id"]) not in epics
    ]
