"""Offline auction lifecycle classification; never infer sale from elapsed time."""
import datetime as dt

def lifecycle(row, now):
    if row.get("status") in ("sold_confirmed", "unsold_confirmed"):
        return row["status"]
    try:
        end = dt.datetime.fromisoformat(row["ends_at"].replace("Z", "+00:00"))
        if end.tzinfo is None or now.tzinfo is None:
            return "deadline_unknown"
        remaining = (end - now).total_seconds()
    except (KeyError, ValueError, TypeError, AttributeError):
        return "deadline_unknown"
    if remaining <= 0:
        return "result_unknown"
    if remaining <= 86400:
        return "closing_within_24h"
    return "scheduled_active_unverified"

def self_test():
    now = dt.datetime.fromisoformat("2026-12-16T11:45:00+02:00")
    assert lifecycle({"ends_at":"2026-12-16T21:09:00+02:00"}, now) == "closing_within_24h"
    assert lifecycle({"ends_at":"2026-12-21T22:22:00+02:00"}, now) == "scheduled_active_unverified"
    assert lifecycle({"ends_at":"2026-12-16T21:41:00+02:00"}, now) == "closing_within_24h"
    assert lifecycle({"ends_at":"2026-12-15T21:41:00+02:00","price":"1100","reserve_met":False}, now) == "result_unknown"
    assert lifecycle({"status":"sold_confirmed"}, now) == "sold_confirmed"
    assert lifecycle({"ends_at":"2026-12-16T21:09:00"}, now) == "deadline_unknown"

if __name__ == "__main__":
    self_test()
    print("Auction lifecycle self-test passed")
