"""
Topik dasar Desember 2026: mineral pendamping, kedalaman nugget, bentuk nugget,
meteorit, dan emas di lumut. Masuk ke database yang sudah berjalan, diuji sekali
di setiap Fanspage, dan uji itu ikut batas jaringan 2x/24 jam.
"""
import pytest

import core.feedback_loop as feedback
from core import gemini_client
from core.feedback_loop import NETWORK_FAMILY_CAP, learning_phase, pick_next_topic
from core.taxonomy import SEED_TOPICS, seed_base_curriculum
from database.models import ContentTopic

NEW_KEYS = {"gold_pathfinder_minerals", "nugget_depth_big_finds", "nugget_shapes_source",
            "meteorite_or_meteorwrong", "moss_gold_creek_roots"}
JAM = 1 / 24


def _new_topics(db):
    return {t.topic_key: t for t in db.query(ContentTopic).filter(ContentTopic.topic_key.in_(NEW_KEYS))}


@pytest.fixture
def halaman_menguji_topik_baru(client, make_page, finish_test_phase, db):
    """Halaman yang sudah menguji semua topik lama; tinggal lima topik baru."""
    page = make_page("111")
    finish_test_phase(page["id"], skip={t.id for t in _new_topics(db).values()})
    return page


def test_lima_topik_terpasang_sebagai_topik_dasar(client, db):
    rows = _new_topics(db)
    assert set(rows) == NEW_KEYS
    assert all(r.source == "seed" and r.is_active and r.base_topic_id == r.id for r in rows.values())
    existing = {t["category"] for t in SEED_TOPICS if t["topic_key"] not in NEW_KEYS}
    assert {r.category for r in rows.values()} <= existing, "kategori yang sudah ada, tanpa label baru"


def test_database_berjalan_mendapat_lima_topik_saat_start(client, db):
    db.query(ContentTopic).filter(ContentTopic.topic_key.in_(NEW_KEYS)).delete(synchronize_session=False)
    db.commit()

    added = seed_base_curriculum(db)

    assert set(added) == {t["title"] for t in SEED_TOPICS if t["topic_key"] in NEW_KEYS}
    assert set(_new_topics(db)) == NEW_KEYS
    assert seed_base_curriculum(db) == []


@pytest.mark.parametrize("key, layout", [
    ("gold_pathfinder_minerals", "specimen"),
    ("nugget_shapes_source", "specimen"),
    ("meteorite_or_meteorwrong", "specimen"),
    ("nugget_depth_big_finds", "scene"),
    ("moss_gold_creek_roots", "scene"),
])
def test_jenis_poster_sesuai_rancangan(key, layout):
    topic = next(t for t in SEED_TOPICS if t["topic_key"] == key)
    assert gemini_client.poster_layout(topic) == layout


def test_halaman_fokus_kembali_ke_tahap_uji_untuk_topik_baru(halaman_menguji_topik_baru, db):
    phase = learning_phase(db, halaman_menguji_topik_baru["id"])

    assert phase["phase"] == "test"
    assert {t.topic_key for t in phase["untested"]} == NEW_KEYS


def test_uji_melewati_topik_yang_sudah_penuh_di_jaringan(halaman_menguji_topik_baru, make_page, make_post, db):
    meteorit = _new_topics(db)["meteorite_or_meteorwrong"]
    for i, page_id in enumerate(("222", "333")[:NETWORK_FAMILY_CAP]):
        make_post(make_page(page_id)["id"], meteorit, days_ago=(i + 1) * JAM)

    picks = [pick_next_topic(db, halaman_menguji_topik_baru["id"]) for _ in range(80)]

    assert {why for _, why in picks} == {"test"}
    assert {t.topic_key for t, _ in picks} == NEW_KEYS - {"meteorite_or_meteorwrong"}


def test_uji_tetap_jalan_saat_semua_topik_baru_penuh(halaman_menguji_topik_baru, make_page, make_post, db):
    tetangga = [make_page(pid)["id"] for pid in ("222", "333")]
    for topic in _new_topics(db).values():
        for i, page_id in enumerate(tetangga[:NETWORK_FAMILY_CAP]):
            make_post(page_id, topic, days_ago=(i + 1) * JAM)

    topic, why = pick_next_topic(db, halaman_menguji_topik_baru["id"])

    assert why == "test" and topic.topic_key in NEW_KEYS


def test_satu_posting_di_jaringan_belum_menahan_uji(halaman_menguji_topik_baru, make_page, make_post, db,
                                                    monkeypatch):
    meteorit = _new_topics(db)["meteorite_or_meteorwrong"]
    make_post(make_page("222")["id"], meteorit, days_ago=JAM)
    monkeypatch.setattr(feedback.random, "choice", lambda pool: max(pool, key=lambda t: t.topic_key == meteorit.topic_key))

    topic, why = pick_next_topic(db, halaman_menguji_topik_baru["id"])

    assert (topic.topic_key, why) == ("meteorite_or_meteorwrong", "test")
