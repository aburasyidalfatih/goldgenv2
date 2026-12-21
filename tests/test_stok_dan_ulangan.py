"""
Stok variasi dan ulangan judul (21 Des 2026).

- Stok variasi tidak lagi menunggu topik dasar baru selesai diukur: rotasi sudah
  memakai pemenang yang terukur, jadi variasinya ikut diisi.
- Pemenang cadangan #4..#6 juga dibuatkan variasi, dengan tiga besar sebagai konteks prompt.
- Rotasi tidak memosting lagi judul yang halaman itu sendiri tayangkan kurang dari
  REPEAT_MIN_HOURS lalu, selama masih ada pilihan lain.
"""
from datetime import datetime, timedelta, timezone

import pytest

import core.feedback_loop as feedback
import scheduler as scheduler_module
from core.feedback_loop import (
    REPEAT_MIN_HOURS,
    focus_winners,
    held_until,
    network_family_load,
    pick_next_topic,
)
from core.topic_evolution import evolve_topics
from database.models import ContentTopic, FacebookPage

JAM = 1 / 24     # days_ago dalam satuan hari


@pytest.fixture
def no_explore(monkeypatch):
    monkeypatch.setattr(feedback.random, "random", lambda: 0.99)


@pytest.fixture
def jaringan(client, make_page, make_post, finish_test_phase, topics):
    """Halaman A dalam tahap fokus dengan pemenang #1..#4 yang jelas; B dan C tetangganya."""
    a, b, c = make_page("111"), make_page("222"), make_page("333")
    for page in (a, b, c):
        finish_test_phase(page["id"], reach=900)
    juara = [topics[5], topics[1], topics[7], topics[9]]
    for topic, reach in zip(juara, (15000, 9000, 6000, 4000)):
        make_post(a["id"], topic, days_ago=5, reach=reach)
    return a, b, c, juara


def _variant(db, parent, page_id, title):
    topic = ContentTopic(
        category=parent.category, topic_key=f"var_{title.lower().replace(' ', '_')}",
        title=title, core_concept="close variant " * 5, visual_blueprint="poster " * 10,
        weight=1.4, source="ai", parent_topic_id=parent.id,
        base_topic_id=parent.base_topic_id or parent.id, origin_page_id=page_id, is_active=True,
    )
    db.add(topic)
    db.commit()
    return topic


@pytest.fixture
def stub_evolution(monkeypatch):
    """evolve_topics sungguhan dengan generator palsu; mencatat daftar pemenang tiap panggilan."""
    calls = []

    def generator(**kwargs):
        calls.append([w["topic_title"] for w in kwargs["winners"]])
        return [{
            "base_topic": "apa saja",
            "category": "Fluvial",
            "title": f"Close variant {len(calls)} of {kwargs['winners'][0]['topic_title'][:30]}",
            "core_concept": "Same mechanism as the winner, one new field angle, explained clearly.",
            "visual_blueprint": "Vintage field guide poster with the same cross-section and a new inset.",
            "why_this_works": "same subject, new angle",
        }]

    monkeypatch.setattr(scheduler_module, "evolve_topics",
                        lambda **kwargs: evolve_topics(generator=generator, **kwargs))
    return calls


# ------------------------------------------------------------------ stok variasi


def test_stok_diisi_saat_topik_dasar_baru_menunggu_metrik(client, make_page, make_post, finish_test_phase,
                                                          topics, db, with_gemini_key, stub_evolution):
    page = make_page("111")
    finish_test_phase(page["id"], reach=900, skip={topics[2].id})
    make_post(page["id"], topics[5], days_ago=5, reach=15000)
    make_post(page["id"], topics[2], days_ago=1, reach=500)          # topik baru, belum 48 jam

    created = scheduler_module.stock_focus_variants(db)

    assert created.get(page["id"]), "stok tidak boleh menunggu topik baru selesai diukur"
    assert stub_evolution[0][0] == topics[5].title                   # pemenang #1 lebih dulu


def test_cadangan_dibuatkan_variasi_dengan_tiga_besar_sebagai_konteks(jaringan, db, with_gemini_key,
                                                                      stub_evolution):
    a, b, c, juara = jaringan
    for page in (b, c):                         # B dan C tidak ikut diisi di tes ini
        db.get(FacebookPage, page["id"]).is_active = False
    db.commit()
    winners = focus_winners(db, a["id"], limit=feedback.FOCUS_FALLBACK_SIZE)
    tiga = [w["leader"].title for w in winners[:3]]
    assert tiga == [t.title for t in juara[:3]]
    _variant(db, winners[3]["leader"], a["id"], "Stock Left For Four")   # #4 masih punya stok

    created = scheduler_module.stock_focus_variants(db)

    targets = [call[0] for call in stub_evolution]
    assert targets == tiga + [winners[4]["leader"].title, winners[5]["leader"].title]
    assert len(created[a["id"]]) == 5
    # Isi prompt tiga besar tetap: dirinya lalu dua pemenang lain.
    assert stub_evolution[1] == [tiga[1], tiga[0], tiga[2]]
    # Cadangan: dirinya lalu tiga besar.
    assert stub_evolution[3] == [winners[4]["leader"].title] + tiga


# ------------------------------------------------------------------ ulangan judul


def test_judul_yang_baru_tayang_di_halaman_ini_dilewati(jaringan, make_post, db, no_explore):
    a, b, c, juara = jaringan
    make_post(a["id"], juara[0], days_ago=5 * JAM, reach=300)       # #1 tanpa variasi, tayang 5 jam lalu

    urutan = []
    for _ in range(3):
        topic, alasan = pick_next_topic(db, a["id"])
        urutan.append(topic.id)
        assert alasan == "focus"

    assert urutan == [juara[1].id, juara[2].id, juara[1].id]


@pytest.mark.parametrize("jam_lalu, boleh", [(REPEAT_MIN_HOURS - 1, False), (REPEAT_MIN_HOURS + 1, True)])
def test_ulangan_boleh_setelah_batas_jam(jaringan, make_post, db, no_explore, jam_lalu, boleh):
    a, b, c, juara = jaringan
    make_post(a["id"], juara[0], days_ago=jam_lalu * JAM, reach=300)

    topic, _ = pick_next_topic(db, a["id"])

    assert (topic.id == juara[0].id) is boleh


def test_variasi_segar_tetap_dipakai_meski_induknya_baru_tayang(jaringan, make_post, db, no_explore):
    a, b, c, juara = jaringan
    make_post(a["id"], juara[0], days_ago=5 * JAM, reach=300)
    variasi = _variant(db, juara[0], a["id"], "Fresh Angle On One")

    assert pick_next_topic(db, a["id"])[0].id == variasi.id


def test_postingan_halaman_lain_dan_draft_bukan_ulangan(jaringan, make_post, db, no_explore):
    a, b, c, juara = jaringan
    make_post(b["id"], juara[0], days_ago=5 * JAM)                   # halaman lain (1x, belum penuh)
    make_post(a["id"], juara[0], days_ago=1 * JAM, status="ready")   # draft: belum dilihat audiens

    assert pick_next_topic(db, a["id"])[0].id == juara[0].id


def test_semua_terhalang_memakai_variasi_keluarga_yang_ditahan(jaringan, make_post, db, no_explore):
    a, b, c, juara = jaringan
    variasi = {t.id: _variant(db, t, a["id"], f"Fresh For {i}") for i, t in enumerate(juara[:3])}
    for i, topic in enumerate(juara[:3]):                             # tiga besar penuh di jaringan
        make_post(b["id"], topic, days_ago=(10 - i) * JAM)
        make_post(c["id"], topic, days_ago=(20 - 5 * i) * JAM)
    cadangan = focus_winners(db, a["id"], limit=feedback.FOCUS_FALLBACK_SIZE)[3:]
    for w in cadangan:                                                # cadangan baru saja tayang di A
        make_post(a["id"], w["leader"], days_ago=2 * JAM, reach=300)

    beban = network_family_load(db)
    paling_cepat = min(juara[:3], key=lambda t: held_until(beban, t.id))
    topic, alasan = pick_next_topic(db, a["id"])

    # Melewati batas jaringan sekali lebih baik daripada poster yang sama lagi.
    assert (topic.id, alasan) == (variasi[paling_cepat.id].id, "focus")


def test_semua_hanya_bisa_mengulang_memakai_yang_paling_cepat_bebas(jaringan, make_post, db, no_explore,
                                                                    monkeypatch):
    monkeypatch.setattr(feedback, "FOCUS_FALLBACK_SIZE", 3)           # tanpa cadangan #4..#6
    a, b, c, juara = jaringan
    for jam, topic in zip((30, 10, 50), juara[:3]):                   # juara[2] tayang paling awal
        make_post(a["id"], topic, days_ago=jam * JAM, reach=300)

    topic, alasan = pick_next_topic(db, a["id"])

    assert (topic.id, alasan) == (juara[2].id, "focus")


def test_ulangan_dihitung_dari_tayangan_terakhir(jaringan, make_post, db):
    a, b, c, juara = jaringan
    make_post(a["id"], juara[0], days_ago=60 * JAM, reach=300)
    terakhir = make_post(a["id"], juara[0], days_ago=10 * JAM, reach=300)
    winners = focus_winners(db, a["id"], limit=feedback.FOCUS_FALLBACK_SIZE)
    now = datetime.now(timezone.utc).replace(tzinfo=None)

    ulangan = feedback._recent_repeats(db, a["id"], winners, now=now)

    assert set(ulangan) == {juara[0].id}
    assert ulangan[juara[0].id] == terakhir.published_at + timedelta(hours=REPEAT_MIN_HOURS)
