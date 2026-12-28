"""Single-creator, null-aware statistics for permitted observations."""

from datetime import datetime
from statistics import mean, median


def summarize(rows, observed):
    """Describe a single creator's permitted snapshot. Keep zero counts and omit unknowns."""
    if len(rows) > 30 or len({row["video_id"] for row in rows}) != len(rows):
        raise ValueError("invalid candidate set")
    if len({row["channel_id"] for row in rows}) > 1:
        raise ValueError("mixed creators")
    rates, velocities, views, lengths = [], [], [], []
    for row in rows:
        count = row.get("views")
        likes, comments = row.get("likes"), row.get("comments")
        for value in (count, likes, comments, row.get("duration_seconds")):
            if value is not None and (type(value) is not int or value < 0):
                raise ValueError("invalid measurement")
        if count is not None:
            views.append(count)
            if count and likes is not None and comments is not None:
                rates.append(100 * (likes + comments) / count)
            if row.get("published_at"):
                age = (observed - datetime.fromisoformat(row["published_at"])).total_seconds()
                if age > 0:
                    velocities.append(count * 3600 / age)
        if row.get("duration_seconds") is not None:
            lengths.append(row["duration_seconds"])

    def distribution(values):
        return (
            {
                "n": len(values),
                "missing": len(rows) - len(values),
                "min": min(values),
                "median": median(values),
                "mean": mean(values),
                "max": max(values),
            }
            if values
            else {"n": 0, "missing": len(rows)}
        )

    return {
        k: distribution(v)
        for k, v in (
            ("views", views),
            ("duration_seconds", lengths),
            ("engagement_percent", rates),
            ("views_per_hour", velocities),
        )
    }
