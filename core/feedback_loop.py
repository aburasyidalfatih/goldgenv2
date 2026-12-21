import random
import logging
import statistics
from datetime import datetime, timezone, timedelta
from sqlalchemy import func, or_
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session
from database.models import AppSetting, ContentTopic, FacebookPage, Post, PostMetric, PageTopicWeight
from core.fb_client import fetch_post_earnings, fetch_post_metrics, page_posts_readable, PostNotFound
from core.taxonomy import SEED_TOPICS
from core.post_format import LAYOUTS as POSTER_LAYOUTS
from config import SCHEDULER_TIMEZONE

logger = logging.getLogger(__name__)

# Ceiling for a topic never measured on a page once that page has real results:
# just BELOW the neutral 1.0, so an untried topic never outranks an average one.
STALE_TOPIC_CAP = 0.95

# The seed taxonomy is the base curriculum. Even when a fundamental performs
# poorly it keeps a floor in the rotation, so the basics never stop being taught;
# AI variants carry no such protection and can fade out entirely.
BASE_TOPIC_WEIGHT_FLOOR = 0.8
VARIANT_WEIGHT_FLOOR = 0.4

# Starting weight kept for a fresh AI variant that has not been measured yet
# (mirrors NEW_TOPIC_WEIGHT in core.topic_evolution).
NEW_VARIANT_BASELINE = 1.4

# A post's reach keeps growing for a day or two after it goes live. Learning only
# trusts posts at least this old, otherwise the newest post always looks weakest.
MATURE_AFTER_HOURS = 48

# Focus phase (every base topic already tested on the page): share of picks that
# still explore the least-used topics, so a shift in the audience's taste is
# noticed. The remaining 90% follow the page's own reach winners.
EXPLORE_RATE = 0.10

# Focus phase rotates over this many top reach winners: #1, #2, #3, #1, ...
FOCUS_ROTATION_SIZE = 3

# Winners are ranked as if every topic family also had this many posts at the
# page's median reach, so one viral post cannot carry a family to the top on its
# own. On the live pages (October 2026), topics whose single test post beat the
# median 5-12x kept only about a fifth of that lead when posted again.
REACH_PRIOR_POSTS = 3

# Posts before this moment (naive UTC; 31 Oct 2026 07:00 WIB) used the old long
# captions and infographic posters, which reached about a third of what the
# current style does. Winners are judged on current-style posts only: a subject
# last posted in the old style would otherwise be held down by numbers that say
# nothing about how it does today (metal-detector topics: ~1,200 then, ~39,000 now).
STYLE_EPOCH = datetime(2026, 10, 31, 0, 0)

# Cross-page trial. Each page learns only from its own audience, so a subject that
# wins big on one Fanspage is never tried on the others unless the 10% exploration
# happens upon it (November 2026: metal-detector topics reached 4.9x Strike Gold
# Archive's median, untried on the other three pages). A family proven on another
# page gets TRIAL_POSTS posts here, one slot in every TRIAL_EVERY; after that this
# page's own reach decides, as for any other topic.
TRIAL_EVERY = 4
TRIAL_POSTS = 2
TRIAL_MIN_RATIO = 2.0     # damped family reach on the source page / its median reach
TRIAL_MIN_POSTS = 3       # mature posts behind that result on the source page

# Network cap. The Fanspages share much of their audience: once metal detectors won
# on every page (late November 2026), the third and fourth detector post within 24
# hours across the pages reached about half a page's median, while the first two
# still did 7-17x. A family already posted NETWORK_FAMILY_CAP times on all pages
# together in the last NETWORK_WINDOW_HOURS is held: tests of new base topics,
# rotation, trials and exploration use another subject until it frees up.
NETWORK_FAMILY_CAP = 2
NETWORK_WINDOW_HOURS = 24
# Winners #4..#6 stand in when the page's whole top 3 is held. The nightly stocking
# keeps them supplied with variants too, or a stand-in could only repeat its leader.
FOCUS_FALLBACK_SIZE = 6
# A title the page itself posted less than this long ago is not posted on it again
# while the rotation has anything else: a fresh variant, another winner, or even a
# family held by the network cap. In December 2026 the cap left stand-ins with no
# variant, and one page posted the same poster twice within five hours. Repeats
# reached as much as first posts did, but the same poster again within days looks
# automated to the page's followers. Older repeats stay allowed.
REPEAT_MIN_HOURS = 72

# How far back the nightly metric refresh reaches. Older posts keep the numbers
# already recorded; their reach barely moves after a month anyway.
METRICS_REFRESH_DAYS = 30

# Content Monetization earnings. Reach alone can mislead: the Fanspages' followers
# are mostly in low-CPM countries (US 4-8%, December 2026), so a post can reach far
# and earn little. In a December 2026 sample of 36 earning posts, earnings per
# 1,000 views differed 70x between posts, and a 786k-view post earned less than a
# 129k-view one. A post's earnings come in over its first ~3 days, so they are
# re-read for EARNINGS_REFRESH_DAYS and judged only after EARNINGS_MATURE_HOURS.
EARNINGS_REFRESH_DAYS = 7
EARNINGS_MATURE_HOURS = 72
# Older current-style posts never read get read a batch per nightly sync.
EARNINGS_BACKFILL_PER_RUN = 150
# Earnings reads stop for the night once this share (percent) of the Page Insights
# quota is used, so the reach sync and the posting jobs are never throttled.
EARNINGS_QUOTA_STOP = 60

# Which number judges the winners: 'reach' (default) or 'earnings'. Earnings apply
# only on a page with enough of them: EARNINGS_MIN_POSTS mature posts read, at
# least EARNINGS_MIN_PAYING_SHARE of them earning anything. Any other page, e.g.
# one outside the monetisation programme, keeps being judged on reach.
SCORING_BASIS_KEY = "scoring_basis"
SCORING_BASES = ("reach", "earnings")
EARNINGS_MIN_POSTS = 30
EARNINGS_MIN_PAYING_SHARE = 0.5

# Editorial baseline from the seed taxonomy, keyed by topic_key.
SEED_BASELINE = {t["topic_key"]: t.get("weight", 1.0) for t in SEED_TOPICS}

# Timestamps are stored as naive UTC in SQLite.
def _naive_utc_cutoff(days: int) -> datetime:
    return (datetime.now(timezone.utc) - timedelta(days=days)).replace(tzinfo=None)


def _as_naive_utc(dt: datetime | None) -> datetime:
    """
    Normalises a timestamp for comparison. A value just written in this session is
    timezone-aware, while the same value reloaded from SQLite is naive — comparing
    the two raises TypeError, which used to crash topic selection.
    """
    if dt is None:
        return datetime.min
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def window_performance(db: Session, days: int = 7, page_id: int | None = None,
                       mature_only: bool = False) -> dict:
    """
    Ranks topics by how they performed on posts PUBLISHED within the last `days`.
    Scoped to one Fanspage when `page_id` is given — each page has its own audience.

    Note: PostMetric stores the latest snapshot per post (not a daily history), so
    this measures "posts published in the window, using their current numbers" —
    not "views that happened during the window".

    `mature_only` skips posts younger than MATURE_AFTER_HOURS, whose reach is still
    climbing; the learning loop uses it, the analytics view does not.
    """
    cutoff = _naive_utc_cutoff(days)

    query = db.query(Post).filter(
        Post.status == "published", Post.published_at.isnot(None), Post.published_at >= cutoff
    )
    if mature_only:
        query = query.filter(Post.published_at <= _mature_cutoff())
    if page_id is not None:
        query = query.filter(Post.page_id == page_id)
    posts = query.all()

    per_topic = {}
    for post in posts:
        metric = post.metrics[0] if post.metrics else None
        entry = per_topic.setdefault(post.topic_id, {
            "topic_id": post.topic_id,
            "topic_title": post.topic_title,
            "posts": 0,
            "measured_posts": 0,
            "reach": 0,
            "impressions": 0,
            "reactions": 0,
            "comments": 0,
            "shares": 0,
            "score": 0.0,
            "best_post_title": None,
            "best_post_reach": -1,
        })
        entry["posts"] += 1
        if metric:
            entry["measured_posts"] += 1
            entry["reach"] += metric.reach
            entry["impressions"] += metric.impressions
            entry["reactions"] += metric.reactions
            entry["comments"] += metric.comments
            entry["shares"] += metric.shares
            entry["score"] += metric.calculated_score
            if metric.reach > entry["best_post_reach"]:
                entry["best_post_reach"] = metric.reach
                entry["best_post_title"] = post.visual_title

    ranking = []
    for entry in per_topic.values():
        measured = entry["measured_posts"] or 1
        entry["avg_reach"] = round(entry["reach"] / measured, 1)
        entry["avg_score"] = round(entry["score"] / measured, 1)
        entry["best_post_reach"] = max(0, entry["best_post_reach"])

        topic = db.query(ContentTopic).filter(ContentTopic.id == entry["topic_id"]).first()
        entry["category"] = topic.category if topic else "-"
        entry["core_concept"] = topic.core_concept if topic else ""
        entry["source"] = topic.source if topic else "seed"
        ranking.append(entry)

    # Reach is the headline metric; score breaks ties when Insights is unavailable.
    ranking.sort(key=lambda e: (e["reach"], e["score"]), reverse=True)

    return {
        "window_days": days,
        "page_id": page_id,
        "posts_in_window": len(posts),
        "topics_in_window": len(ranking),
        "total_reach": sum(e["reach"] for e in ranking),
        "ranking": ranking,
    }


def _mature_cutoff() -> datetime:
    return (datetime.now(timezone.utc) - timedelta(hours=MATURE_AFTER_HOURS)).replace(tzinfo=None)


def topics_for_page(db: Session, page_id: int | None) -> list:
    """
    Active topics a page may produce: the whole base curriculum plus variants that
    are shared or were grown from this page's own winners. A variant born from
    another page's audience is not forced onto this one.
    """
    query = db.query(ContentTopic).filter(ContentTopic.is_active.isnot(False))
    if page_id is not None:
        query = query.filter(or_(ContentTopic.origin_page_id.is_(None),
                                 ContentTopic.origin_page_id == page_id))
    return query.all()


# Posts that count as "this topic was produced for the page". A failed post never
# reached the audience, so its topic goes back into the queue and is tried again.
PRODUCED_STATUSES = ("ready", "draft", "publishing", "published")

# A published post still without metrics after this long (e.g. Insights not
# available for it) stops holding the page back from growing variants.
METRICS_WAIT_DAYS = 7


def _produced_topic_ids(db: Session, page_id: int) -> set:
    return {tid for (tid,) in db.query(Post.topic_id)
            .filter(Post.page_id == page_id, Post.status.in_(PRODUCED_STATUSES)).distinct()}


def learning_phase(db: Session, page_id: int) -> dict:
    """
    Where a page stands in its curriculum. 'test' while some active base topic has
    not been produced for the page (failed posts do not count); 'focus' once every
    one has been.

    `measured`: base topics with a published post old enough to judge, with metrics.
    `pending`: base topics published but still waiting for judgeable metrics (and
    not yet given up on). `ready_for_variants`: focus phase and at least one topic
    measured. The rotation already serves the winners known so far while the last
    tests mature, so their variants are stocked meanwhile. Waiting for every pending
    topic (as until December 2026) left the rotation without variants for two nights
    after each batch of new base topics, and it reposted its leaders instead.
    """
    bases = (db.query(ContentTopic)
               .filter(ContentTopic.source == "seed", ContentTopic.is_active.isnot(False))
               .all())
    produced = _produced_topic_ids(db, page_id)
    measured = {
        tid for (tid,) in db.query(Post.topic_id)
        .join(PostMetric, PostMetric.post_id == Post.id)
        .filter(Post.page_id == page_id, Post.status == "published",
                Post.published_at.isnot(None), Post.published_at <= _mature_cutoff())
        .distinct()
    }
    give_up = _naive_utc_cutoff(METRICS_WAIT_DAYS)
    awaiting = {
        tid for (tid,) in db.query(Post.topic_id)
        .filter(Post.page_id == page_id, Post.status == "published",
                Post.published_at.isnot(None), Post.published_at > give_up,
                Post.fb_removed_at.is_(None))   # deleted on Facebook: nothing more will come
        .distinct()
    }
    untested = [t for t in bases if t.id not in produced]
    measured_count = sum(1 for t in bases if t.id in measured)
    pending_count = sum(1 for t in bases if t.id in awaiting and t.id not in measured)
    phase = "test" if untested else "focus"
    return {
        "phase": phase,
        "total": len(bases),
        "tested": len(bases) - len(untested),
        "measured": measured_count,
        "pending": pending_count,
        "ready_for_variants": phase == "focus" and measured_count > 0,
        "untested": untested,
    }


def baseline_weight_for(topic: ContentTopic) -> float:
    """
    The neutral starting weight for a topic on a page that has no data yet.

    Deliberately NOT the global catalog weight: a brand new Fanspage must start
    from the base curriculum's editorial baseline and learn its OWN audience,
    instead of inheriting what another page's audience happened to like.
    """
    if (topic.source or "seed") == "seed":
        return SEED_BASELINE.get(topic.topic_key, 1.0)
    return NEW_VARIANT_BASELINE


def get_page_weight(db: Session, page_id: int, topic: ContentTopic) -> PageTopicWeight:
    """Per-page learning row, created on first use with the neutral baseline."""
    query = db.query(PageTopicWeight).filter(
        PageTopicWeight.page_id == page_id, PageTopicWeight.topic_id == topic.id
    )
    row = query.first()
    if not row:
        # INSERT OR IGNORE: a manual generate and the autopilot picking the same
        # topic at once used to both insert and fail on the UNIQUE constraint.
        db.execute(
            sqlite_insert(PageTopicWeight)
            .values(page_id=page_id, topic_id=topic.id, weight=baseline_weight_for(topic))
            .on_conflict_do_nothing()
        )
        row = query.first()
    return row

def calculate_metric_score(reactions: int, comments: int, shares: int, reach: int) -> float:
    """
    Weighted engagement score: Shares and Comments are given highest priority,
    as they signify high educational/viral value on Facebook.
    """
    return (shares * 4.0) + (comments * 3.0) + (reactions * 1.5) + (reach * 0.05)

def store_post_metrics(db: Session, post: Post, m_data: dict) -> PostMetric:
    """Saves one fetched metrics snapshot for a post (one row per post, overwritten)."""
    metric = db.query(PostMetric).filter(PostMetric.post_id == post.id).first()
    if not metric:
        metric = PostMetric(post_id=post.id, fb_post_id=post.fb_post_id)
        db.add(metric)
    # Insights unavailable this time (None): keep the last known reach and views
    # instead of resetting them to zero.
    reach = m_data["reach"] if m_data["reach"] is not None else (metric.reach or 0)
    impressions = (m_data["impressions"] if m_data["impressions"] is not None
                   else (metric.impressions or 0))
    metric.reactions = m_data["reactions"]
    metric.comments = m_data["comments"]
    metric.shares = m_data["shares"]
    metric.reach = reach
    metric.impressions = impressions
    metric.calculated_score = calculate_metric_score(
        m_data["reactions"], m_data["comments"], m_data["shares"], reach)
    metric.last_checked_at = datetime.now(timezone.utc)
    return metric


def update_all_post_metrics(
    db: Session,
    page_id: str,
    access_token: str,
    page_row_id: int | None = None,
    max_age_days: int | None = METRICS_REFRESH_DAYS,
) -> list:
    """
    Fetches latest Facebook metrics for published posts and stores them.
    `page_id`/`access_token` are the Facebook credentials; `page_row_id` limits the
    refresh to posts belonging to that managed page (each token only works for its
    own page's posts).

    By default only posts from the last `max_age_days` — plus any post that has
    never been measured — are refreshed. Without that bound the nightly job would
    re-fetch every post ever published, growing forever and risking rate limits.
    Pass `max_age_days=None` to force a full refresh.

    A post Facebook no longer has (deleted there) is marked `fb_removed_at` and
    skipped from then on; its last metrics stay as history.
    """
    if not page_id or not access_token:
        return []

    query = db.query(Post).filter(
        Post.status == "published",
        Post.fb_post_id.isnot(None),
        Post.fb_removed_at.is_(None),
    )
    if page_row_id is not None:
        query = query.filter(Post.page_id == page_row_id)
    if max_age_days is not None:
        cutoff = _naive_utc_cutoff(max_age_days)
        query = query.filter(
            or_(
                Post.published_at >= cutoff,
                Post.published_at.is_(None),
                ~Post.metrics.any(),          # never measured yet
            )
        )
    published_posts = query.all()

    updated = []
    removed = 0
    page_readable = None   # asked once, at the first "does not exist"
    for post in published_posts:
        try:
            metric = store_post_metrics(db, post, fetch_post_metrics(page_id, access_token, post.fb_post_id))
            updated.append({
                "post_id": post.id,
                "title": post.visual_title,
                "score": metric.calculated_score,
                "reach": metric.reach,
            })
        except PostNotFound as e:
            if page_readable is None:
                page_readable = page_posts_readable(page_id, access_token)
            if page_readable:
                post.fb_removed_at = datetime.now(timezone.utc)
                removed += 1
            else:
                # Same answer as a missing permission: keep trying on later syncs.
                logger.error(f"Error updating metrics for post {post.id}: {e}")
        except Exception as e:
            logger.error(f"Error updating metrics for post {post.id}: {e}")

    if removed:
        logger.info(f"[Metrics] {removed} post(s) of page {page_id} were deleted on Facebook; "
                    f"they are no longer synced.")
    db.commit()
    return updated

def sync_post_earnings(db: Session, page: FacebookPage, backfill: bool = True,
                       now: datetime | None = None) -> dict:
    """
    Reads the Content Monetization earnings of a page's measured current-style posts:
    every post younger than EARNINGS_REFRESH_DAYS, then (with `backfill`) up to
    EARNINGS_BACKFILL_PER_RUN older posts never read, oldest first. Stops once
    EARNINGS_QUOTA_STOP percent of the Page Insights quota is used. A figure that
    could not be read keeps the last one, and a never-read post is tried again on
    the next sync.
    """
    summary = {"refreshed": 0, "backfilled": 0, "stopped": False}
    if not page.page_id or not page.access_token:
        return summary
    now = now or datetime.now(timezone.utc).replace(tzinfo=None)
    fresh_since = now - timedelta(days=EARNINGS_REFRESH_DAYS)
    base = (db.query(Post, PostMetric)
              .join(PostMetric, PostMetric.post_id == Post.id)
              .filter(Post.page_id == page.id, Post.status == "published",
                      Post.fb_post_id.isnot(None), Post.fb_removed_at.is_(None),
                      Post.published_at.isnot(None), Post.published_at >= STYLE_EPOCH))
    batches = [("refreshed", base.filter(Post.published_at >= fresh_since)
                                 .order_by(Post.published_at.desc()).all())]
    if backfill:
        batches.append(("backfilled", base.filter(Post.published_at < fresh_since,
                                                  PostMetric.earnings_checked_at.is_(None))
                                          .order_by(Post.published_at).limit(EARNINGS_BACKFILL_PER_RUN).all()))
    for label, rows in batches:
        for post, metric in rows:
            value, quota = fetch_post_earnings(post.fb_post_id, page.access_token)
            if value is not None:
                metric.earnings = value
                metric.earnings_checked_at = now
                summary[label] += 1
            if quota >= EARNINGS_QUOTA_STOP:
                summary["stopped"] = True
                logger.warning(f"[Earnings] '{page.name}': Page Insights quota at {quota}%, "
                               f"the remaining earnings wait for the next sync.")
                db.commit()
                return summary
    db.commit()
    return summary


def mark_topic_used(db: Session, topic: ContentTopic, page_id: int | None = None) -> None:
    """Records that a topic was just produced, globally and for the page."""
    topic.posts_count = (topic.posts_count or 0) + 1
    topic.last_used_at = datetime.now(timezone.utc)
    if page_id is not None:
        row = get_page_weight(db, page_id, topic)
        row.posts_count = (row.posts_count or 0) + 1
        row.last_used_at = datetime.now(timezone.utc)


def optimize_topic_weights(db: Session, window_days: int = 7, page_id: int | None = None) -> dict:
    """
    Reinforcement learning cycle:
    Evaluates each topic's average REACH per post and adjusts the selection
    weights. Only posts at least MATURE_AFTER_HOURS old count, since a newer
    post's reach is still climbing.

    Recent performance dominates: a topic that won last week outranks one that
    won months ago, so the autopilot follows what the audience wants *now*.

    With `page_id` the calculation uses only that Fanspage's posts and writes to
    that page's own weight table — every page learns its own audience. Without it,
    the global catalog weights are refreshed from all pages combined.
    """
    topics = topics_for_page(db, page_id)
    if not topics:
        return {"message": "Tidak ada topik di database."}

    recent = {e["topic_id"]: e for e in
              window_performance(db, window_days, page_id, mature_only=True)["ranking"]}
    mature_cutoff = _mature_cutoff()

    # Baseline weights come from the seed taxonomy; topics that have never been
    # published must keep their editorial priority instead of being reset to 1.0.
    baseline_weights = {t["topic_key"]: t.get("weight", 1.0) for t in SEED_TOPICS}

    # Pass 1: collect per-topic performance (scoped to the page when given).
    stats = []
    for topic in topics:
        post_query = db.query(Post).filter(Post.topic_id == topic.id, Post.status == "published")
        if page_id is not None:
            post_query = post_query.filter(Post.page_id == page_id)
        posts = post_query.all()

        total_sc = 0.0
        total_r = 0
        measured_posts = 0
        for p in posts:
            if p.metrics:
                total_sc += p.metrics[0].calculated_score
            if p.metrics and p.published_at and _as_naive_utc(p.published_at) <= mature_cutoff:
                total_r += p.metrics[0].reach
                measured_posts += 1

        avg_reach = float(total_r / measured_posts) if measured_posts else 0.0
        target = get_page_weight(db, page_id, topic) if page_id is not None else topic
        target.posts_count = len(posts)
        target.total_score = total_sc
        target.avg_reach = avg_reach

        recent_entry = recent.get(topic.id)
        lifetime_avg = avg_reach
        recent_avg = recent_entry["avg_reach"] if (recent_entry and recent_entry["measured_posts"]) else 0.0

        in_window = recent_avg > 0
        if in_window and lifetime_avg > 0:
            # 70% recent, 30% lifetime: follow the audience's current taste.
            blended = (0.7 * recent_avg) + (0.3 * lifetime_avg)
        elif in_window:
            blended = recent_avg
        elif lifetime_avg > 0:
            blended = lifetime_avg
        else:
            blended = None  # never measured

        stats.append({
            "topic": topic,
            "target": target,   # ContentTopic (global) or PageTopicWeight (per page)
            "blended": blended,
            "in_window": in_window,
            "recent": recent_entry,
        })

    # Pass 2: weights are RELATIVE to the page's average measured topic, so the
    # scale works whether a page reaches 100 or 100,000 people per post, and "1.0"
    # means "an average topic for this audience". Every measured topic counts, not
    # only this week's: the test phase spreads the curriculum over weeks, and a
    # winner tested early must not lose to an average topic tested late. Topics
    # in focus are re-posted often, so their recent numbers keep them honest.
    measured_scores = [s["blended"] for s in stats if s["blended"] is not None]
    reference = sum(measured_scores) / len(measured_scores) if measured_scores else 0.0

    summary = []
    for s in stats:
        topic, target, blended = s["topic"], s["target"], s["blended"]

        is_base = (topic.source or "seed") == "seed"
        floor = BASE_TOPIC_WEIGHT_FLOOR if is_base else VARIANT_WEIGHT_FLOOR

        if blended is not None and reference > 0:
            weight = max(floor, min(3.0, blended / reference))
        else:
            # Never measured on this page -> the seeded editorial baseline.
            weight = baseline_weights.get(topic.topic_key, 1.0 if is_base else NEW_VARIANT_BASELINE)
            if measured_scores:
                # Once real results exist, an untried topic must not outrank an
                # average one; it gets its turn through the test phase or exploration.
                weight = max(floor, min(weight, STALE_TOPIC_CAP))
        target.weight = round(weight, 2)
        s["weight"] = target.weight

    # Pass 3: a variant grown from a winner and not yet measured here is "more of
    # what works", so it starts at its parent's weight on this page instead of
    # being parked below every topic that already performed.
    by_topic = {s["topic"].id: s for s in stats}
    for s in stats:
        topic = s["topic"]
        parent = by_topic.get(topic.parent_topic_id)
        if (topic.source == "ai" and s["blended"] is None and parent
                and parent["blended"] is not None):
            s["target"].weight = round(max(s["target"].weight, parent["weight"]), 2)

    for s in stats:
        topic, target, recent_entry = s["topic"], s["target"], s["recent"]
        summary.append({
            "id": topic.id,
            "title": topic.title,
            "category": topic.category,
            "posts_count": target.posts_count or 0,
            "weight": target.weight,
            "avg_reach": target.avg_reach or 0.0,
            "source": topic.source or "seed",
            "recent_reach": recent_entry["reach"] if recent_entry else 0
        })

    db.commit()
    # Sort by weight descending
    summary.sort(key=lambda x: x["weight"], reverse=True)
    return {
        "status": "success",
        "window_days": window_days,
        "page_id": page_id,
        "optimized_topics": summary,
        "winning_topic": summary[0]["title"] if summary else "None"
    }


def optimize_all_pages(db: Session, window_days: int = 7) -> dict:
    """Runs the learning cycle for every managed page, then the global catalog."""

    results = []
    for page in db.query(FacebookPage).filter(FacebookPage.is_active.isnot(False)).all():
        res = optimize_topic_weights(db, window_days, page.id)
        results.append({
            "page_id": page.id,
            "page_name": page.name,
            "winning_topic": res.get("winning_topic"),
        })

    global_res = optimize_topic_weights(db, window_days, None)
    return {
        "status": "success",
        "window_days": window_days,
        "pages": results,
        "global": global_res,
    }


def page_topic_weights(db: Session, page_id: int, topics: list) -> dict:
    """
    Weight per topic for one page. Topics this page has no learning row for fall
    back to the neutral curriculum baseline — never to another page's results.
    """
    rows = {
        r.topic_id: r for r in
        db.query(PageTopicWeight).filter(PageTopicWeight.page_id == page_id).all()
    }
    return {
        t.id: (rows[t.id].weight if t.id in rows and rows[t.id].weight else baseline_weight_for(t))
        for t in topics
    }


def _family_key(topic: ContentTopic) -> int:
    """A base topic and every variant grown from it form one family (one subject)."""
    return topic.base_topic_id or topic.id


def _mature_reach(db: Session, page_id: int) -> tuple[dict, dict, float]:
    """
    Reach of the page's mature, measured current-style posts (since STYLE_EPOCH)
    as (posts, total reach) per topic and per family, plus the page's median reach.
    Families include posts of variants switched off since: their results still say
    how the subject did.
    """
    rows = (db.query(Post.topic_id, ContentTopic.base_topic_id, PostMetric.reach)
              .join(PostMetric, PostMetric.post_id == Post.id)
              .join(ContentTopic, ContentTopic.id == Post.topic_id)
              .filter(Post.page_id == page_id, Post.status == "published",
                      Post.published_at.isnot(None), Post.published_at >= STYLE_EPOCH,
                      Post.published_at <= _mature_cutoff())
              .all())
    per_topic, per_family = {}, {}
    for topic_id, base_id, reach in rows:
        for stats, key in ((per_topic, topic_id), (per_family, base_id or topic_id)):
            posts, total = stats.get(key, (0, 0))
            stats[key] = (posts + 1, total + (reach or 0))
    median = float(statistics.median(r or 0 for _, _, r in rows)) if rows else 0.0
    return per_topic, per_family, median


def _mature_earnings_rows(db: Session, page_id: int) -> list:
    """(topic_id, base_topic_id, earnings, views) of the page's current-style posts
    whose earnings were read and are final (older than EARNINGS_MATURE_HOURS)."""
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=EARNINGS_MATURE_HOURS)).replace(tzinfo=None)
    return (db.query(Post.topic_id, ContentTopic.base_topic_id, PostMetric.earnings, PostMetric.impressions)
              .join(PostMetric, PostMetric.post_id == Post.id)
              .join(ContentTopic, ContentTopic.id == Post.topic_id)
              .filter(Post.page_id == page_id, Post.status == "published",
                      Post.published_at.isnot(None), Post.published_at >= STYLE_EPOCH,
                      Post.published_at <= cutoff,
                      PostMetric.earnings_checked_at.isnot(None), PostMetric.earnings.isnot(None))
              .all())


def earnings_readiness(db: Session, page_id: int) -> dict:
    """How many of the page's mature posts have their earnings read, how many earned
    anything, and whether that is enough to judge the page on earnings."""
    rows = _mature_earnings_rows(db, page_id)
    paying = sum(1 for _, _, earnings, _ in rows if (earnings or 0) > 0)
    ready = len(rows) >= EARNINGS_MIN_POSTS and paying >= EARNINGS_MIN_PAYING_SHARE * len(rows)
    return {"posts": len(rows), "paying": paying, "ready": ready}


def chosen_scoring_basis(db: Session) -> str:
    """The basis picked in Settings ('reach' unless set to 'earnings')."""
    row = db.query(AppSetting).filter(AppSetting.key == SCORING_BASIS_KEY).first()
    value = (row.value if row else "") or "reach"
    return value if value in SCORING_BASES else "reach"


def scoring_basis(db: Session, page_id: int) -> str:
    """'earnings' when chosen in Settings and the page has enough earnings to judge
    by (earnings_readiness); 'reach' otherwise."""
    if chosen_scoring_basis(db) == "earnings" and earnings_readiness(db, page_id)["ready"]:
        return "earnings"
    return "reach"


def _mature_value(db: Session, page_id: int, basis: str) -> tuple[dict, dict, float]:
    """
    Like _mature_reach, in the number `basis` names: (posts, total) per topic and
    per family, plus the page's median. With 'earnings' the median falls back to the
    mean when half the posts earned nothing.
    """
    if basis != "earnings":
        return _mature_reach(db, page_id)
    rows = _mature_earnings_rows(db, page_id)
    per_topic, per_family = {}, {}
    for topic_id, base_id, earnings, _ in rows:
        for stats, key in ((per_topic, topic_id), (per_family, base_id or topic_id)):
            posts, total = stats.get(key, (0, 0.0))
            stats[key] = (posts + 1, total + (earnings or 0.0))
    values = [earnings or 0.0 for _, _, earnings, _ in rows]
    prior = float(statistics.median(values)) if values else 0.0
    if prior <= 0 and values:
        prior = sum(values) / len(values)
    return per_topic, per_family, prior


def _local_tz():
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(SCHEDULER_TIMEZONE)
    except Exception:
        return timezone.utc


def _rpm(earnings: float, views: int) -> float:
    """Earnings per 1,000 views."""
    return round(1000 * earnings / views, 4) if views else 0.0


def earnings_overview(db: Session, page_id: int | None = None, now: datetime | None = None) -> dict:
    """
    Content Monetization earnings for the Analytics tab, for one page or all of them:
    - `totals`: posts published in the last 7 and 30 days whose earnings were read
      (earnings, views of those posts, earnings per 1,000 views);
    - `by_hour`: the last 30 days' posts with final earnings, by local publish hour,
      so each posting slot shows what it earns, not only what it reaches;
    - `by_family`: current-style subjects by earnings per post (final earnings);
    - `by_layout`: earnings and comments per poster format (core.post_format), for
      posts whose format was recorded, so the question formats are judged by money
      and not only by the comments they draw;
    - per page: `readiness`, the basis chosen in Settings and the one in use, and
      the top three winners ranked by reach and by earnings side by side.
    """
    now = now or datetime.now(timezone.utc).replace(tzinfo=None)
    final_before = now - timedelta(hours=EARNINGS_MATURE_HOURS)
    query = (db.query(Post.published_at, Post.topic_id, ContentTopic.base_topic_id,
                      PostMetric.earnings, PostMetric.impressions, PostMetric.reach,
                      Post.poster_layout, PostMetric.comments)
               .join(PostMetric, PostMetric.post_id == Post.id)
               .join(ContentTopic, ContentTopic.id == Post.topic_id)
               .filter(Post.status == "published", Post.published_at.isnot(None),
                       Post.published_at >= STYLE_EPOCH,
                       PostMetric.earnings_checked_at.isnot(None), PostMetric.earnings.isnot(None)))
    if page_id is not None:
        query = query.filter(Post.page_id == page_id)
    raw = query.all()
    rows = [(_as_naive_utc(published), topic_id, base_id, earnings or 0.0, views or 0, reach or 0)
            for published, topic_id, base_id, earnings, views, reach, _, _ in raw]

    totals = {}
    for days in (7, 30):
        since = now - timedelta(days=days)
        picked = [r for r in rows if r[0] >= since]
        earned = sum(r[3] for r in picked)
        views = sum(r[4] for r in picked)
        totals[f"d{days}"] = {"posts": len(picked), "earnings": round(earned, 2), "views": views,
                              "rpm": _rpm(earned, views)}

    tz = _local_tz()
    hours = {}
    for published, _, _, earned, views, _ in rows:
        if published < now - timedelta(days=30) or published > final_before:
            continue
        hour = published.replace(tzinfo=timezone.utc).astimezone(tz).hour
        entry = hours.setdefault(hour, [0, 0.0, 0])
        entry[0] += 1
        entry[1] += earned
        entry[2] += views
    by_hour = [{"hour": hour, "posts": n, "earnings": round(earned, 2), "per_post": round(earned / n, 3),
                "rpm": _rpm(earned, views)} for hour, (n, earned, views) in sorted(hours.items())]

    families = {}
    for published, topic_id, base_id, earned, views, reach in rows:
        if published > final_before:
            continue
        entry = families.setdefault(base_id or topic_id, [0, 0.0, 0, 0])
        entry[0] += 1
        entry[1] += earned
        entry[2] += views
        entry[3] += reach
    titles = {t.id: t.title for t in db.query(ContentTopic).filter(ContentTopic.id.in_(list(families))).all()} if families else {}
    by_family = sorted(
        ({"title": titles.get(key, "?"), "posts": n, "per_post": round(earned / n, 3),
          "rpm": _rpm(earned, views), "avg_reach": round(reach / n)}
         for key, (n, earned, views, reach) in families.items() if n >= 2),
        key=lambda f: f["per_post"], reverse=True)[:8]

    formats = {}
    for published, _, _, earned, views, reach, layout, comments in raw:
        if not layout or _as_naive_utc(published) > final_before:
            continue
        entry = formats.setdefault(layout, [0, 0.0, 0, 0, 0])
        entry[0] += 1
        entry[1] += earned or 0.0
        entry[2] += views or 0
        entry[3] += reach or 0
        entry[4] += comments or 0
    order = {layout: i for i, layout in enumerate(POSTER_LAYOUTS)}
    by_layout = [{"layout": layout, "posts": n, "per_post": round(earned / n, 3), "rpm": _rpm(earned, views),
                  "avg_reach": round(reach / n), "avg_comments": round(comments / n, 1)}
                 for layout, (n, earned, views, reach, comments)
                 in sorted(formats.items(), key=lambda item: order.get(item[0], len(order)))]

    result = {"page_id": page_id, "totals": totals, "by_hour": by_hour, "by_family": by_family,
              "by_layout": by_layout, "chosen_basis": chosen_scoring_basis(db)}
    if page_id is not None:
        readiness = earnings_readiness(db, page_id)
        result["readiness"] = {**readiness, "min_posts": EARNINGS_MIN_POSTS}
        result["basis"] = scoring_basis(db, page_id)
        result["shadow"] = None
        if readiness["posts"]:
            result["shadow"] = {
                basis: [{"title": w["leader"].title, "avg_value": round(w["avg_value"], 3 if basis == "earnings" else 0)}
                        for w in focus_winners(db, page_id, basis=basis)]
                for basis in SCORING_BASES
            }
    return result


# Title examples shown to the model that writes new variants. Across the four
# Fanspages (December 2026), what worked depended on the subject: decision and
# myth titles reached 4-6x the page median in the detector and boulder families
# where field-step titles stayed near 1x, yet field steps did better in How to
# Pan. So the examples come from the winner's own family, every post judged
# against its own page's median reach.
EXAMPLE_WINDOW_DAYS = 60
EXAMPLE_COUNT = 4
EXAMPLE_MIN_POSTS = 8


def family_title_examples(db: Session, family_key: int) -> dict | None:
    """
    The strongest and weakest AI-variant titles of one topic family on all pages,
    as {"best": [(title, ratio)], "worst": [...], "posts": n}, where ratio is the
    post's reach over its page's median (mature current-style posts of the last
    EXAMPLE_WINDOW_DAYS; a title posted more than once gets its average). On a page
    judged on earnings (scoring_basis) the post's earnings over the page's median
    earnings count instead, once final. None when the family has fewer than
    EXAMPLE_MIN_POSTS such posts.
    """
    since = max(STYLE_EPOCH, _naive_utc_cutoff(EXAMPLE_WINDOW_DAYS))
    earnings_final = (datetime.now(timezone.utc) - timedelta(hours=EARNINGS_MATURE_HOURS)).replace(tzinfo=None)
    rows = (db.query(Post.page_id, Post.topic_id, ContentTopic.base_topic_id, ContentTopic.source,
                     ContentTopic.title, PostMetric.reach, PostMetric.earnings,
                     PostMetric.earnings_checked_at, Post.published_at)
              .join(PostMetric, PostMetric.post_id == Post.id)
              .join(ContentTopic, ContentTopic.id == Post.topic_id)
              .filter(Post.status == "published", Post.published_at.isnot(None),
                      Post.published_at >= since, Post.published_at <= _mature_cutoff())
              .all())
    bases = {page_id: scoring_basis(db, page_id) for page_id in {row[0] for row in rows}}
    valued = []
    for page_id, topic_id, base_id, source, title, reach, earnings, checked, published in rows:
        if bases[page_id] == "earnings":
            if checked is None or earnings is None or _as_naive_utc(published) > earnings_final:
                continue
            valued.append((page_id, topic_id, base_id, source, title, earnings))
        else:
            valued.append((page_id, topic_id, base_id, source, title, reach or 0))
    by_page = {}
    for page_id, _, _, _, _, value in valued:
        by_page.setdefault(page_id, []).append(value)
    medians = {page_id: statistics.median(values) for page_id, values in by_page.items()}

    ratios = {}
    for page_id, topic_id, base_id, source, title, value in valued:
        if source != "ai" or (base_id or topic_id) != family_key or not medians[page_id]:
            continue
        ratios.setdefault(title, []).append(value / medians[page_id])
    posts = sum(len(values) for values in ratios.values())
    if posts < EXAMPLE_MIN_POSTS:
        return None
    ranked = sorted(((sum(v) / len(v), title) for title, v in ratios.items()), reverse=True)
    count = min(EXAMPLE_COUNT, len(ranked) // 2)
    if not count:
        return None
    return {
        "best": [(title, round(ratio, 1)) for ratio, title in ranked[:count]],
        "worst": [(title, round(ratio, 2)) for ratio, title in ranked[-count:]],
        "posts": posts,
    }


def _damped_reach(stats: tuple, prior: float) -> float:
    """Average (reach or earnings) pulled toward `prior` by REACH_PRIOR_POSTS; 0 when nothing is measured."""
    posts, total = stats
    return (total + REACH_PRIOR_POSTS * prior) / (posts + REACH_PRIOR_POSTS) if posts else 0.0


def focus_winners(db: Session, page_id: int, topics: list | None = None,
                  weights: dict | None = None, limit: int = FOCUS_ROTATION_SIZE,
                  basis: str | None = None) -> list:
    """
    The page's top `limit` (default FOCUS_ROTATION_SIZE) winner families, best first.

    A family is ranked by the reach of all its mature current-style posts on this
    page together (the base topic and every variant), damped toward the page's median reach
    (REACH_PRIOR_POSTS). Variants that flop pull their family down, so a family
    cannot stay on top on one viral test post while its variants underperform.
    Raw reach, not the selection weight: weights are capped, so two strong winners
    could tie and come out in the wrong order.

    The leader (posted again once the variants run out, and the seed of new
    variants) is the member with the best damped reach of its own. `fresh_variants`
    are the family's AI variants this page has never produced, oldest first: they
    are used before the leader itself is repeated.

    `basis` ('reach' or 'earnings', default: scoring_basis for the page) names the
    number that ranks; with 'earnings' each post counts its Content Monetization
    earnings instead of its reach, damped the same way. `avg_reach` and `posts`
    always describe reach; `avg_value` and `value_posts` the ranking number.
    """
    topics = topics if topics is not None else topics_for_page(db, page_id)
    weights = weights if weights is not None else page_topic_weights(db, page_id, topics)
    produced = _produced_topic_ids(db, page_id)
    basis = basis or scoring_basis(db, page_id)
    reach_topic, reach_family, reach_prior = _mature_reach(db, page_id)
    if basis == "earnings":
        per_topic, per_family, prior = _mature_value(db, page_id, basis)
    else:
        per_topic, per_family, prior = reach_topic, reach_family, reach_prior

    def strength(t):
        return (_damped_reach(per_topic.get(t.id, (0, 0)), prior), weights.get(t.id, 0), t.id in produced)

    families = {}
    for topic in topics:
        families.setdefault(_family_key(topic), []).append(topic)

    ranked = []
    for key, members in families.items():
        leader = max(members, key=strength)
        posts, total = per_family.get(key, (0, 0))
        reach_posts, reach_total = reach_family.get(key, (0, 0))
        fresh = sorted(
            (t for t in members if t.source == "ai" and t.id not in produced),
            key=lambda t: (_as_naive_utc(t.created_at), t.id),
        )
        ranked.append(((_damped_reach((posts, total), prior),) + strength(leader)[1:], {
            "key": key,
            "leader": leader,
            "avg_reach": reach_total / reach_posts if reach_posts else 0.0,   # plain family average, as shown
            "posts": reach_posts,
            "basis": basis,
            "avg_value": total / posts if posts else 0.0,
            "value_posts": posts,
            "weight": weights.get(leader.id, 0),
            "fresh_variants": fresh,
        }))
    ranked.sort(key=lambda pair: pair[0], reverse=True)
    return [family for _, family in ranked[:limit]]


def network_family_load(db: Session, now: datetime | None = None) -> dict:
    """
    Family -> times (naive UTC, oldest first) it went out on ANY Fanspage within the
    last NETWORK_WINDOW_HOURS. Only posts that reached (or are reaching) Facebook
    count; a draft or a failed upload was never seen by the audience.
    """
    now = now or datetime.now(timezone.utc).replace(tzinfo=None)
    when = func.coalesce(Post.published_at, Post.created_at)
    rows = (db.query(Post.topic_id, ContentTopic.base_topic_id, when)
              .join(ContentTopic, ContentTopic.id == Post.topic_id)
              .filter(Post.status.in_(("publishing", "published")),
                      when >= now - timedelta(hours=NETWORK_WINDOW_HOURS))
              .all())
    load = {}
    for topic_id, base_id, at in rows:
        load.setdefault(base_id or topic_id, []).append(_as_naive_utc(at))
    for times in load.values():
        times.sort()
    return load


def held_until(load: dict, key: int) -> datetime | None:
    """When a family held by the network cap frees up (naive UTC); None if it may go out now."""
    times = load.get(key, [])
    if len(times) < NETWORK_FAMILY_CAP:
        return None
    return times[len(times) - NETWORK_FAMILY_CAP] + timedelta(hours=NETWORK_WINDOW_HOURS)


def _recent_repeats(db: Session, page_id: int, winners: list, now: datetime | None = None) -> dict:
    """
    Winner family -> until when (naive UTC) its only option on this page would repeat
    a title the page posted less than REPEAT_MIN_HOURS ago: no fresh variant left,
    and its leader went out on this page within that time.
    """
    stale = {w["leader"].id: w["key"] for w in winners if not w["fresh_variants"]}
    if not stale:
        return {}
    now = now or datetime.now(timezone.utc).replace(tzinfo=None)
    when = func.coalesce(Post.published_at, Post.created_at)
    rows = (db.query(Post.topic_id, when)
              .filter(Post.page_id == page_id, Post.topic_id.in_(list(stale)),
                      Post.status.in_(("publishing", "published")),
                      when >= now - timedelta(hours=REPEAT_MIN_HOURS))
              .all())
    last = {}
    for topic_id, at in rows:
        at = _as_naive_utc(at)
        last[topic_id] = max(last.get(topic_id, at), at)
    return {stale[tid]: at + timedelta(hours=REPEAT_MIN_HOURS) for tid, at in last.items()}


def _rotate_focus(db: Session, page_id: int, winners: list, held: dict | None = None,
                  repeats: dict | None = None) -> dict:
    """
    Next winner family in the rotation #1 -> #2 -> #3 -> #1. When the #1 family
    changes (a new winner emerged), the rotation restarts at the new #1. The
    position is stored on the page and committed with the post that uses it.

    `winners` may run past the top 3 (fallbacks). A winner is skipped when it is in
    `held` (family -> held by the network cap until) or in `repeats` (family -> its
    only option would repeat a title this page posted less than REPEAT_MIN_HOURS
    ago, until then). The next one in rotation order is used and the rotation
    continues from it, so a skipped winner comes back on its next turn. When the
    whole top 3 is skipped, the best free fallback stands in. When every winner is
    skipped, a held one that repeats no recent title goes out anyway (the one that
    frees up first, top 3 before fallbacks): exceeding the cap once beats the same
    poster again. Only when every winner would repeat a recent title is the one
    that frees up first repeated.
    """
    held = held or {}
    repeats = repeats or {}
    blocked = held.keys() | repeats.keys()
    rotation = winners[:FOCUS_ROTATION_SIZE]
    page = db.query(FacebookPage).filter(FacebookPage.id == page_id).first()
    leader_key = rotation[0]["key"]
    if page.focus_leader_key != leader_key:
        page.focus_leader_key = leader_key
        page.focus_cursor = 0
    slot = (page.focus_cursor or 0) % len(rotation)
    order = [(slot + i) % len(rotation) for i in range(len(rotation))]
    free = next((i for i in order if rotation[i]["key"] not in blocked), None)
    if free is not None:
        page.focus_cursor = free + 1
        return {"slot": free, "skipped": [rotation[i] for i in order[:order.index(free)]], **rotation[free]}
    page.focus_cursor = slot + 1
    fallback = next((w for w in winners[FOCUS_ROTATION_SIZE:] if w["key"] not in blocked), None)
    if fallback is not None:
        return {"slot": winners.index(fallback), "skipped": rotation, **fallback}
    for group in (rotation, winners[FOCUS_ROTATION_SIZE:]):
        no_repeat = [w for w in group if w["key"] not in repeats]
        if no_repeat:
            chosen = min(no_repeat, key=lambda w: held[w["key"]])
            return {"slot": winners.index(chosen), "skipped": [], **chosen}
    chosen = min(rotation, key=lambda w: max(t for t in (held.get(w["key"]), repeats[w["key"]]) if t))
    return {"slot": winners.index(chosen), "skipped": [], **chosen}


def _current_style_usage(db: Session, page_id: int) -> tuple[dict, set]:
    """Posts per family the page produced since STYLE_EPOCH, and the topic ids used."""
    rows = (db.query(Post.topic_id, ContentTopic.base_topic_id)
              .join(ContentTopic, ContentTopic.id == Post.topic_id)
              .filter(Post.page_id == page_id, Post.status.in_(PRODUCED_STATUSES),
                      Post.created_at >= STYLE_EPOCH)
              .all())
    per_family = {}
    for topic_id, base_id in rows:
        per_family[base_id or topic_id] = per_family.get(base_id or topic_id, 0) + 1
    return per_family, {topic_id for topic_id, _ in rows}


def cross_page_trials(db: Session, page_id: int) -> list:
    """
    Families proven on another Fanspage (current style, at least TRIAL_MIN_POSTS
    mature posts, damped reach - or earnings, when that page is judged on earnings -
    at least TRIAL_MIN_RATIO x that page's median) that
    this page has not yet posted TRIAL_POSTS times since STYLE_EPOCH, strongest
    first. Families already in this page's own focus rotation need no trial.
    """
    done, _ = _current_style_usage(db, page_id)
    own_rotation = {w["key"] for w in focus_winners(db, page_id)}
    active = db.query(ContentTopic).filter(ContentTopic.is_active.isnot(False)).all()
    members_of = {}
    for topic in active:
        members_of.setdefault(_family_key(topic), []).append(topic)

    best = {}
    for (source_id,) in db.query(FacebookPage.id).filter(FacebookPage.id != page_id).all():
        per_topic, per_family, median = _mature_value(db, source_id, scoring_basis(db, source_id))
        if median <= 0:
            continue
        for key, stats in per_family.items():
            if stats[0] < TRIAL_MIN_POSTS or key in own_rotation or done.get(key, 0) >= TRIAL_POSTS:
                continue
            members = members_of.get(key)
            ratio = _damped_reach(stats, median) / median
            if not members or ratio < TRIAL_MIN_RATIO or ratio <= best.get(key, {}).get("ratio", 0):
                continue
            best[key] = {
                "key": key,
                "ratio": ratio,
                "source_page_id": source_id,
                # the member that did best there; a different angle for the second trial
                "source_leader": max(members, key=lambda t: _damped_reach(per_topic.get(t.id, (0, 0)), median)),
                "members": members,
                "done": done.get(key, 0),
            }
    return sorted(best.values(), key=lambda c: c["ratio"], reverse=True)


def _trial_topic(trial: dict, used: set) -> ContentTopic:
    """
    The base topic first (the subject itself, written in the current style), then
    the member that did best on the source page; one this page already used since
    STYLE_EPOCH is skipped while another is left.
    """
    base = next((t for t in trial["members"] if t.id == trial["key"]), None)
    order = [t for t in [base, trial["source_leader"]] + sorted(trial["members"], key=lambda t: t.id) if t]
    return next((t for t in order if t.id not in used), trial["source_leader"])


def _trial_due(db: Session, page_id: int) -> bool:
    """True when none of the page's last TRIAL_EVERY - 1 posts was a cross-page trial."""
    recent = (db.query(Post.pick_reason)
                .filter(Post.page_id == page_id, Post.status.in_(PRODUCED_STATUSES))
                .order_by(Post.created_at.desc(), Post.id.desc())
                .limit(TRIAL_EVERY - 1).all())
    return all(reason != "trial" for (reason,) in recent)


def get_next_recommended_topic(db: Session, page_id: int | None = None) -> ContentTopic:
    """The next topic for a page; see pick_next_topic."""
    return pick_next_topic(db, page_id)[0]


def pick_next_topic(db: Session, page_id: int | None = None) -> tuple[ContentTopic, str]:
    """
    Picks the next topic for a page, and why: 'test', 'trial', 'explore', 'focus'
    (or 'weighted' without a page). Stored on the post, so the results of each kind
    of pick can be compared.

    TEST: while the page has base topics it has never produced, it always takes
    one of them at random, so every base topic is tried exactly once on every page
    before anything repeats.

    FOCUS phase:
    - TRIAL: one slot in every TRIAL_EVERY goes to a subject proven on another
      Fanspage that this page has not tried in the current style (cross_page_trials).
    - EXPLORE: EXPLORE_RATE of picks go to the least-used topics (to notice a change
      in taste).
    - The rest rotate over the page's top reach winners, #1 -> #2 -> #3 -> #1, each
      time using a fresh AI variant of that winner (about 90% the same subject) and
      repeating the winner itself only when its variants run out. A winner whose
      repeat this page posted less than REPEAT_MIN_HOURS ago is skipped like a held
      one (see _rotate_focus).

    When `page_id` is given everything uses that page's own weights and history,
    so two Fanspages do not converge on identical content; a trial only borrows
    another page's result as a reason to try, and then this page's reach decides.

    Network cap: a family that already went out NETWORK_FAMILY_CAP times on all
    pages together in the last NETWORK_WINDOW_HOURS is held, and tests, trials,
    exploration and the rotation use another subject until it frees up (a test
    takes a held topic only when every untested one is held).
    """
    topics = topics_for_page(db, page_id)
    if not topics:
        raise ValueError("Database topik kosong.")

    if page_id is not None:
        load = network_family_load(db)
        held = {key: until for key in load if (until := held_until(load, key))}

        untested = learning_phase(db, page_id)["untested"]
        if untested:
            # New base topics reach every page at once; one already sent out
            # NETWORK_FAMILY_CAP times waits while the others are tested, unless
            # every untested topic is held.
            free = [t for t in untested if _family_key(t) not in held]
            selected = random.choice(free or untested)
            logger.info(f"[Feedback Loop] TEST mode ({len(untested)} base topic(s) left, "
                        f"{len(untested) - len(free)} held) selected topic: {selected.title}")
            return selected, "test"

        if _trial_due(db, page_id):
            trials = [t for t in cross_page_trials(db, page_id) if t["key"] not in held]
            if trials:
                trial = trials[0]
                selected = _trial_topic(trial, _current_style_usage(db, page_id)[1])
                subject = next((t for t in trial["members"] if t.id == trial["key"]), selected)
                logger.info(f"[Feedback Loop] TRIAL {trial['done'] + 1}/{TRIAL_POSTS} of '{subject.title}' "
                            f"(x{trial['ratio']:.1f} the median on page {trial['source_page_id']}): {selected.title}")
                return selected, "trial"

    weights_by_topic = (
        page_topic_weights(db, page_id, topics) if page_id is not None
        else {t.id: (t.weight or 1.0) for t in topics}
    )

    if page_id is not None:
        rows = {
            r.topic_id: r for r in
            db.query(PageTopicWeight).filter(PageTopicWeight.page_id == page_id).all()
        }
        usage = {
            t.id: (
                rows[t.id].posts_count or 0 if t.id in rows else 0,
                _as_naive_utc(rows[t.id].last_used_at if t.id in rows else None),
            )
            for t in topics
        }
    else:
        usage = {t.id: (t.posts_count or 0, _as_naive_utc(t.last_used_at)) for t in topics}

    # Exploration: pick from topics this page used least. Ties are broken randomly
    # across ALL equally-unused topics, otherwise the lowest id would always win.
    if random.random() < EXPLORE_RATE:
        candidates = topics
        if page_id is not None:
            candidates = [t for t in topics if _family_key(t) not in held] or topics
        least_used_topics = sorted(candidates, key=lambda t: usage[t.id])
        fewest = usage[least_used_topics[0].id][0]
        tied = [t for t in least_used_topics if usage[t.id][0] == fewest]
        pool = tied if len(tied) >= 3 else least_used_topics[:3]
        selected = random.choice(pool)
        logger.info(f"[Feedback Loop] EXPLORE mode selected topic: {selected.title}")
        return selected, "explore"

    if page_id is not None:
        winners = focus_winners(db, page_id, topics, weights_by_topic, limit=FOCUS_FALLBACK_SIZE)
        repeats = _recent_repeats(db, page_id, winners)
        winner = _rotate_focus(db, page_id, winners, held, repeats)
        selected = winner["fresh_variants"][0] if winner["fresh_variants"] else winner["leader"]
        for skipped in winner["skipped"]:
            if skipped["key"] in held:
                logger.info(f"[Feedback Loop] '{skipped['leader'].title}' held: posted {NETWORK_FAMILY_CAP}x "
                            f"across the pages in {NETWORK_WINDOW_HOURS}h, free at {held[skipped['key']]:%H:%M} UTC.")
            else:
                logger.info(f"[Feedback Loop] '{skipped['leader'].title}' skipped: no fresh variant left and this "
                            f"page posted it less than {REPEAT_MIN_HOURS}h ago "
                            f"(may repeat from {repeats[skipped['key']]:%d %b %H:%M} UTC).")
        if winner["key"] in held or winner["key"] in repeats:
            logger.info(f"[Feedback Loop] Every winner is held or would repeat a recent title: "
                        f"'{winner['leader'].title}' goes out anyway.")
        logger.info(
            f"[Feedback Loop] FOCUS mode winner #{winner['slot'] + 1} "
            f"'{winner['leader'].title}' -> {selected.title}"
        )
        return selected, "focus"

    # No page (global catalog): weighted lottery, squared so winners dominate.
    weights = [max(0.1, weights_by_topic[t.id]) ** 2 for t in topics]
    selected = random.choices(topics, weights=weights, k=1)[0]
    logger.info(f"[Feedback Loop] Weighted pick: {selected.title} (weight: {weights_by_topic[selected.id]})")
    return selected, "weighted"


def topic_reach_summary(db: Session, page_id: int, topic: ContentTopic) -> dict:
    """A topic's lifetime results on one page (mature posts only), shaped like a window_performance entry."""
    posts = (db.query(Post)
               .filter(Post.page_id == page_id, Post.topic_id == topic.id, Post.status == "published",
                       Post.published_at.isnot(None), Post.published_at <= _mature_cutoff())
               .all())
    metrics = [p.metrics[0] for p in posts if p.metrics]
    reach = sum(m.reach for m in metrics)
    return {
        "topic_id": topic.id,
        "topic_title": topic.title,
        "category": topic.category,
        "core_concept": topic.core_concept,
        "posts": len(posts),
        "measured_posts": len(metrics),
        "reach": reach,
        "avg_reach": round(reach / len(metrics), 1) if metrics else 0.0,
        "reactions": sum(m.reactions for m in metrics),
        "comments": sum(m.comments for m in metrics),
        "shares": sum(m.shares for m in metrics),
    }
