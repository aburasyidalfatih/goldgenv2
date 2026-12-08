"""
Batas jaringan: satu keluarga topik paling banyak NETWORK_FAMILY_CAP kali dalam
NETWORK_WINDOW_HOURS di semua Fanspage bersama. Subjek yang penuh ditahan; rotasi,
uji silang dan eksplorasi memakai subjek lain sampai kuotanya terbuka lagi.
"""
from datetime import datetime, timedelta, timezone

import pytest

import core.feedback_loop as feedback
from core.feedback_loop import (
    EXPLORE_RATE,
    NETWORK_FAMILY_CAP,
    cross_page_trials,
    held_until,
    network_family_load,
    pick_next_topic,
)
from database.models import ContentTopic, Post

JAM = 1 / 24     # days_ago dalam satuan hari


@pytest.fixture
def no_explore(monkeypatch):
    monkeypatch.setattr(feedback.random, "random", lambda: 0.99)


def _sekarang():
    return datetime.now(timezone.utc).replace(tzinfo=None)


@pytest.fixture
def jaringan(client, make_page, make_post, finish_test_phase, topics):
    """
    Halaman A dalam tahap fokus dengan pemenang #1..#4 yang jelas; halaman B dan C
    sebagai tetangga yang ikut memosting subjek yang sama.
    """
    a, b, c = make_page("111"), make_page("222"), make_page("333")
    for page in (a, b, c):
        finish_test_phase(page["id"], reach=900)
    juara = [topics[5], topics[1], topics[7], topics[9]]
    for topic, reach in zip(juara, (15000, 9000, 6000, 4000)):
        make_post(a["id"], topic, days_ago=5, reach=reach)
    return a, b, c, juara


def test_hitungan_kuota_dan_waktu_bebas():
    t0 = datetime(2026, 12, 1, 0, 0)
    assert held_until({}, 1) is None
    assert held_until({1: [t0]}, 1) is None
    assert held_until({1: [t0, t0 + timedelta(hours=3)]}, 1) == t0 + timedelta(hours=24)
    # tiga kali: bebas setelah dua yang tertua keluar dari jendela 24 jam
    assert held_until({1: [t0, t0 + timedelta(hours=3), t0 + timedelta(hours=5)]}, 1) == t0 + timedelta(hours=27)


def test_beban_jaringan_hanya_postingan_yang_tayang_dalam_24_jam(jaringan, make_post, db):
    a, b, c, juara = jaringan
    x = juara[0]
    make_post(b["id"], x, days_ago=2 * JAM)
    make_post(c["id"], x, days_ago=30 * JAM)                 # di luar jendela
    make_post(c["id"], x, days_ago=1 * JAM, status="ready")  # draft: tidak dilihat audiens
    make_post(c["id"], x, days_ago=1 * JAM, status="failed")

    beban = network_family_load(db)

    assert len(beban[x.id]) == 1


def test_varian_dihitung_sebagai_keluarga_induknya(jaringan, make_post, db):
    a, b, c, juara = jaringan
    x = juara[0]
    varian = ContentTopic(category=x.category, topic_key="var_x", title="Varian X", core_concept="c " * 5,
                          visual_blueprint="v " * 10, source="ai", parent_topic_id=x.id, base_topic_id=x.id,
                          origin_page_id=b["id"], is_active=True)
    db.add(varian)
    db.commit()
    make_post(b["id"], x, days_ago=2 * JAM)
    make_post(c["id"], varian, days_ago=1 * JAM)

    assert held_until(network_family_load(db), x.id) is not None


def test_rotasi_melewati_pemenang_yang_ditahan_lalu_kembali(jaringan, make_post, db, no_explore):
    a, b, c, juara = jaringan
    for page in (b, c):                                       # #1 A sudah 2x tayang di jaringan
        make_post(page["id"], juara[0], days_ago=3 * JAM)

    urutan = []
    for _ in range(3):
        topic, alasan = pick_next_topic(db, a["id"])
        urutan.append(topic.base_topic_id or topic.id)
        assert alasan == "focus"

    assert urutan == [juara[1].id, juara[2].id, juara[1].id]  # #1 ditahan: #2, #3, lalu #2 lagi

    for post in db.query(Post).filter(Post.topic_id == juara[0].id, Post.page_id != a["id"]).all():
        post.published_at -= timedelta(hours=24)              # kuota #1 terbuka lagi
    db.commit()
    lanjut = [pick_next_topic(db, a["id"])[0].id for _ in range(2)]
    assert lanjut == [juara[2].id, juara[0].id]                # rotasi berlanjut, #1 kembali di gilirannya


def test_seluruh_tiga_besar_ditahan_memakai_pemenang_keempat(jaringan, make_post, db, no_explore):
    a, b, c, juara = jaringan
    for topic in juara[:3]:
        make_post(b["id"], topic, days_ago=2 * JAM)
        make_post(c["id"], topic, days_ago=1 * JAM)

    topic, alasan = pick_next_topic(db, a["id"])

    assert (topic.id, alasan) == (juara[3].id, "focus")


def test_semua_ditahan_memakai_yang_paling_cepat_bebas(jaringan, make_post, db, no_explore, monkeypatch):
    monkeypatch.setattr(feedback, "FOCUS_FALLBACK_SIZE", 3)  # tanpa cadangan #4..#6
    a, b, c, juara = jaringan
    for i, topic in enumerate(juara[:3]):
        make_post(b["id"], topic, days_ago=(10 - i) * JAM)    # juara[2] tayang paling awal...
        make_post(c["id"], topic, days_ago=(20 - 5 * i) * JAM)

    beban = network_family_load(db)
    paling_cepat = min(juara[:3], key=lambda t: held_until(beban, t.id))

    assert pick_next_topic(db, a["id"])[0].id == paling_cepat.id


def test_halaman_sendiri_ikut_dihitung(jaringan, make_post, db, no_explore):
    a, b, c, juara = jaringan
    make_post(a["id"], juara[0], days_ago=5 * JAM)
    make_post(b["id"], juara[0], days_ago=3 * JAM)

    assert pick_next_topic(db, a["id"])[0].id != juara[0].id


def test_uji_silang_ditunda_saat_subjeknya_penuh(client, make_page, make_post, finish_test_phase, topics,
                                                db, no_explore, monkeypatch):
    monkeypatch.setattr(feedback, "STYLE_EPOCH", _sekarang() - timedelta(days=10))
    a, b, c = make_page("111"), make_page("222"), make_page("333")
    for page in (a, b, c):
        finish_test_phase(page["id"], days_ago=30)
    x = topics[5]
    for hari in (3, 4, 5):
        make_post(a["id"], x, days_ago=hari, reach=15000)
    for t in topics[10:16]:
        make_post(a["id"], t, days_ago=4, reach=900)
    for t in topics[20:24]:
        make_post(b["id"], t, days_ago=4, reach=1000)
    assert [t["key"] for t in cross_page_trials(db, b["id"])] == [x.id]

    make_post(a["id"], x, days_ago=2 * JAM)                   # A dan C sudah memostingnya hari ini
    make_post(c["id"], x, days_ago=1 * JAM)

    assert pick_next_topic(db, b["id"])[1] == "focus"         # uji menunggu, slot tetap terisi
    for post in db.query(Post).filter(Post.topic_id == x.id, Post.published_at >= _sekarang() - timedelta(hours=3)):
        post.published_at -= timedelta(hours=24)
    db.commit()
    assert pick_next_topic(db, b["id"]) == (x, "trial")       # kuota terbuka: uji jalan


def test_eksplorasi_tidak_memilih_subjek_yang_penuh(jaringan, make_post, db, monkeypatch):
    monkeypatch.setattr(feedback.random, "random", lambda: EXPLORE_RATE / 2)   # selalu eksplorasi
    a, b, c, juara = jaringan
    for page in (b, c):
        make_post(page["id"], juara[0], days_ago=3 * JAM)
    keluarga = {t.id for t in db.query(ContentTopic).all() if (t.base_topic_id or t.id) == juara[0].id}

    dipilih = {pick_next_topic(db, a["id"])[0].id for _ in range(40)}

    assert not dipilih & keluarga


def test_dasbor_menandai_pemenang_yang_ditahan(jaringan, make_post, client):
    a, b, c, juara = jaringan
    for page in (b, c):
        make_post(page["id"], juara[0], days_ago=3 * JAM)

    rotasi = client.get(f"/api/analytics/summary?page={a['id']}").json()["learning"]["rotation"]

    assert rotasi[0]["title"] == juara[0].title and rotasi[0]["held_until"]
    assert all(not r["held_until"] for r in rotasi[1:])
    assert NETWORK_FAMILY_CAP == 2
