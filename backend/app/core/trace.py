from datetime import datetime, timezone


def trace_event(stage: str, **details) -> dict:
    return {"at": datetime.now(timezone.utc).isoformat(), "stage": stage, **details}