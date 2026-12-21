"""
Poster format of each new post (research of 21 Dec 2026, active from 29 Dec 2026).

Besides the two base layouts (hero scene, specimen chart), one post in four per
page asks the readers something: a question poster for scene topics, a numbered
four-specimen poll for rock and mineral topics. On a verified gold-geology profile
with an audience like ours (16-18 Dec 2026), the question posters drew 33 and 12
comments against 1-9 for dense information boards. From the same date every
caption closes with a question that can be answered in a word, and specimen charts
show a hammer, ruler or coin for scale (`engagement`).

The start waits for the posting-frequency test (TVR and MF at six posts a day from
21 Dec, compared over 22-28 Dec) to finish, so the new formats do not muddy its
reading. Each post records its format (`Post.poster_layout`) and the Analytics tab
shows earnings per format: comments alone can come from low-CPM countries.
"""
from datetime import date, datetime, time, timezone

from sqlalchemy.orm import Session

from config import SCHEDULER_TIMEZONE
from core.gemini_client import poster_layout
from database.models import Post

QUESTION_FORMAT_START = date(2026, 12, 29)   # local date (scheduler timezone)
QUESTION_EVERY = 4                           # one question post after three ordinary ones
QUESTION_LAYOUTS = {"scene": "question", "specimen": "poll"}
LAYOUTS = ("scene", "specimen", "question", "poll")


def _local_tz():
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(SCHEDULER_TIMEZONE)
    except Exception:
        return timezone.utc


def _naive_utc(moment: datetime | None) -> datetime:
    if moment is None:
        return datetime.now(timezone.utc).replace(tzinfo=None)
    if moment.tzinfo is not None:
        return moment.astimezone(timezone.utc).replace(tzinfo=None)
    return moment


def question_format_start() -> datetime:
    """Local midnight of the start date, as naive UTC like the database's timestamps."""
    start = datetime.combine(QUESTION_FORMAT_START, time(0), tzinfo=_local_tz())
    return start.astimezone(timezone.utc).replace(tzinfo=None)


def engagement_rules_active(at: datetime | None = None) -> bool:
    """True from the start date on; `at` is naive UTC (now when omitted)."""
    return _naive_utc(at) >= question_format_start()


def choose_format(db: Session, page_id: int | None, topic_dict: dict, now: datetime | None = None) -> dict:
    """
    The format for this page's next post: {"layout": ..., "engagement": bool}.
    Before the start date it is the topic's base layout, as before. From then on a
    page gets a question format when its last three posts since the start were all
    ordinary ones, so failed or skipped slots never bunch question posts together.
    """
    base = poster_layout(topic_dict)
    if not engagement_rules_active(now):
        return {"layout": base, "engagement": False}
    if page_id is not None:
        recent = (db.query(Post.poster_layout)
                    .filter(Post.page_id == page_id, Post.created_at >= question_format_start())
                    .order_by(Post.created_at.desc(), Post.id.desc())
                    .limit(QUESTION_EVERY - 1).all())
        asked = set(QUESTION_LAYOUTS.values())
        if len(recent) == QUESTION_EVERY - 1 and not any(layout in asked for (layout,) in recent):
            return {"layout": QUESTION_LAYOUTS[base], "engagement": True}
    return {"layout": base, "engagement": True}
