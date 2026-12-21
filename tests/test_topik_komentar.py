"""
Topik dasar dari komentar audiens sendiri (Desember 2026): kit identifikasi batu,
memastikan meteorit, mitos gold scanner, dan cara mengayun coil. Masuk ke database
yang sudah berjalan, diuji sekali di setiap Fanspage, dan kedua topik detektor
berdiri sebagai keluarga sendiri sehingga batas jaringan topik detektor tidak
menahannya.
"""
import pytest

from core import gemini_client
from core.feedback_loop import NETWORK_FAMILY_CAP, learning_phase, pick_next_topic
from core.taxonomy import SEED_TOPICS, seed_base_curriculum
from database.models import ContentTopic

NEW_KEYS = {"rock_id_home_kit", "meteorite_confirm_ownership", "gold_scanner_myths", "coil_control_low_slow"}
JAM = 1 / 24


def _new_topics(db):
    return {t.topic_key: t for t in db.query(ContentTopic).filter(ContentTopic.topic_key.in_(NEW_KEYS))}


def _seed(key):
    return next(t for t in SEED_TOPICS if t["topic_key"] == key)


@pytest.fixture
def halaman_menguji_topik_baru(client, make_page, finish_test_phase, db):
    """Halaman yang sudah menguji semua topik lama; tinggal empat topik baru."""
    page = make_page("111")
    finish_test_phase(page["id"], skip={t.id for t in _new_topics(db).values()})
    return page


def test_empat_topik_terpasang_sebagai_topik_dasar(client, db):
    rows = _new_topics(db)
    assert set(rows) == NEW_KEYS
    assert all(r.source == "seed" and r.is_active and r.base_topic_id == r.id for r in rows.values())
    existing = {t["category"] for t in SEED_TOPICS if t["topic_key"] not in NEW_KEYS}
    assert {r.category for r in rows.values()} <= existing, "kategori yang sudah ada, tanpa label baru"


def test_database_berjalan_mendapat_empat_topik_saat_start(client, db):
    db.query(ContentTopic).filter(ContentTopic.topic_key.in_(NEW_KEYS)).delete(synchronize_session=False)
    db.commit()

    added = seed_base_curriculum(db)

    assert set(added) == {t["title"] for t in SEED_TOPICS if t["topic_key"] in NEW_KEYS}
    assert set(_new_topics(db)) == NEW_KEYS
    assert seed_base_curriculum(db) == []


@pytest.mark.parametrize("key, layout", [
    ("rock_id_home_kit", "specimen"),
    ("meteorite_confirm_ownership", "specimen"),
    ("gold_scanner_myths", "scene"),
    ("coil_control_low_slow", "scene"),
])
def test_jenis_poster_sesuai_rancangan(key, layout):
    assert gemini_client.poster_layout(_seed(key)) == layout


@pytest.mark.parametrize("key, facts", [
    # Pertanyaan yang paling sering muncul di komentar foto batu
    ("rock_id_home_kit", ("magnet", "streak", "nail", "loupe")),
    # "Lab berapa?", "siapa yang beli?", "di negara saya milik pemerintah"
    ("meteorite_confirm_ownership", ("nickel", "lab", "owns the land", "national parks", "state property")),
    # "Mesin ini berapa?", "mesin untuk diamond", "99% gold scanner"
    ("gold_scanner_myths", ("long-range", "99% gold", "diamonds", "few hundred to several thousand dollars")),
    # Koreksi audiens: coil tidak boleh terayun tinggi dari tanah
    ("coil_control_low_slow", ("level", "skimming just above the ground", "pendulum", "overlaps")),
])
def test_isi_topik_menjawab_komentar_audiens(key, facts):
    concept = _seed(key)["core_concept"].lower()
    assert all(fact in concept for fact in facts), [f for f in facts if f not in concept]


@pytest.mark.parametrize("key", ["gold_scanner_myths", "coil_control_low_slow"])
def test_gambar_detektor_menunjukkan_coil_rendah(key):
    blueprint = _seed(key)["visual_blueprint"].lower()
    assert "coil" in blueprint and ("skimming just above" in blueprint or "low and level" in blueprint)


def test_halaman_fokus_kembali_ke_tahap_uji_untuk_topik_baru(halaman_menguji_topik_baru, db):
    phase = learning_phase(db, halaman_menguji_topik_baru["id"])

    assert phase["phase"] == "test"
    assert {t.topic_key for t in phase["untested"]} == NEW_KEYS


def test_batas_jaringan_detektor_tidak_menahan_topik_detektor_baru(halaman_menguji_topik_baru, make_page,
                                                                  make_post, db):
    detektor = db.query(ContentTopic).filter_by(topic_key="nugget_detectors_vlf_pi").one()
    for i, page_id in enumerate(("222", "333")[:NETWORK_FAMILY_CAP]):
        make_post(make_page(page_id)["id"], detektor, days_ago=(i + 1) * JAM)

    picks = [pick_next_topic(db, halaman_menguji_topik_baru["id"]) for _ in range(60)]

    assert {why for _, why in picks} == {"test"}
    assert {t.topic_key for t, _ in picks} == NEW_KEYS
