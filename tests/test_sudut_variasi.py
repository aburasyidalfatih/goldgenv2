"""
Sudut cerita variasi AI (Desember 2026): prompt meminta sudut keputusan, mitos,
atau pertanyaan besar alih-alih langkah lapangan yang sempit, dan memberi contoh
judul variasi terkuat/terlemah dari keluarga pemenang di semua Fanspage.
"""
from datetime import datetime, timedelta, timezone

import pytest

import core.feedback_loop as feedback
from core.feedback_loop import EXAMPLE_MIN_POSTS, family_title_examples
from core.topic_evolution import ANGLES, build_evolution_prompt, evolve_topics, validate_variant
from database.models import ContentTopic

WINNER = {"topic_title": "Nugget Shooting 101", "category": "Equipment", "avg_reach": 25000,
          "measured_posts": 4, "reactions": 10, "comments": 3, "shares": 2, "core_concept": "VLF vs PI."}


def _varian(db, base, title, page_id):
    topic = ContentTopic(category=base.category, topic_key="var_" + "_".join(title.lower().split()),
                         title=title, core_concept="c " * 30, visual_blueprint="v " * 30, source="ai",
                         parent_topic_id=base.id, base_topic_id=base.id, origin_page_id=page_id,
                         is_active=True)
    db.add(topic)
    db.commit()
    return topic


def _proposal(title, angle):
    return {"base_topic": "", "angle": angle, "category": "Equipment", "title": title,
            "core_concept": "Same mechanism as the winner, one new story angle, explained clearly here.",
            "visual_blueprint": "Vintage field guide poster with the same cross-section and a new inset.",
            "why_this_works": "same subject, new angle"}


def _capturing_generator(proposals, capture):
    def generator(**kwargs):
        capture.update(kwargs)
        return proposals
    return generator


@pytest.fixture
def keluarga(client, make_page, make_post, topics, db):
    """
    Keluarga X (topics[5]) dengan 8 variasi tayang di dua halaman. Median halaman A
    1.000 dan halaman B 4.000, jadi rasio tiap variasi: v1 20x, v2 15x, v6 10x,
    v5 1.2x, v8 1.1x, v3 0.6x, v7 0.5x, v4 0.3x.
    """
    a, b = make_page("111"), make_page("222")
    x, lain = topics[5], topics[2]
    for i in range(11):
        make_post(a["id"], topics[1], days_ago=3 + i, reach=1000)
        make_post(b["id"], topics[1], days_ago=3 + i, reach=4000)
    reach_a = {"v1": 20000, "v2": 15000, "v3": 600, "v4": 300, "v5": 1200}
    reach_b = {"v6": 40000, "v7": 2000, "v8": 4400}
    judul = {}
    for i, (name, reach) in enumerate(reach_a.items()):
        judul[name] = _varian(db, x, f"Variant {name} of X", a["id"])
        make_post(a["id"], judul[name], days_ago=3 + i, reach=reach)
    for i, (name, reach) in enumerate(reach_b.items()):
        judul[name] = _varian(db, x, f"Variant {name} of X", b["id"])
        make_post(b["id"], judul[name], days_ago=3 + i, reach=reach)

    # Tidak boleh masuk contoh:
    make_post(a["id"], x, days_ago=4, reach=99999)                                   # topik dasar
    make_post(a["id"], _varian(db, lain, "Other family variant", a["id"]), days_ago=5, reach=50000)
    make_post(a["id"], _varian(db, x, "Too fresh to judge", a["id"]), days_ago=1, reach=80000)
    make_post(a["id"], _varian(db, x, "Older than the window", a["id"]), days_ago=70, reach=70000)
    return a, b, x, {k: v.title for k, v in judul.items()}


def test_contoh_judul_dari_keluarga_sendiri_dibanding_median_halamannya(keluarga, db):
    a, b, x, judul = keluarga

    contoh = family_title_examples(db, x.id)

    assert contoh["posts"] == 8
    assert contoh["best"] == [(judul["v1"], 20.0), (judul["v2"], 15.0), (judul["v6"], 10.0), (judul["v5"], 1.2)]
    assert contoh["worst"] == [(judul["v8"], 1.1), (judul["v3"], 0.6), (judul["v7"], 0.5), (judul["v4"], 0.3)]


def test_postingan_sebelum_gaya_baru_tidak_dihitung(keluarga, make_post, db, monkeypatch):
    a, b, x, judul = keluarga
    make_post(a["id"], _varian(db, x, "Before the style change", a["id"]), days_ago=30, reach=90000)
    assert family_title_examples(db, x.id)["best"][0][0] == "Before the style change"

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    monkeypatch.setattr(feedback, "STYLE_EPOCH", now - timedelta(days=20))

    assert family_title_examples(db, x.id)["best"][0] == (judul["v1"], 20.0)


def test_contoh_tidak_dibuat_bila_data_keluarga_kurang(client, make_page, make_post, topics, db):
    page = make_page("111")
    for i in range(10):
        make_post(page["id"], topics[1], days_ago=3 + i, reach=1000)
    for i in range(EXAMPLE_MIN_POSTS - 1):
        make_post(page["id"], _varian(db, topics[5], f"Variant {i} of X", page["id"]), days_ago=3 + i,
                  reach=1000 * (i + 1))

    assert family_title_examples(db, topics[5].id) is None


def test_prompt_meminta_sudut_cerita_bukan_langkah_sempit():
    prompt = build_evolution_prompt([WINNER], ["A title"], 2, "en", [], 7)

    assert "SUDUT CERITANYA" in prompt
    for angle in ANGLES:
        assert f'"{angle}"' in prompt
    assert "setiap topik memakai sudut yang berbeda" in prompt
    assert "Hindari judul berupa satu langkah sempit" in prompt
    assert '"angle":' in prompt
    assert "situasi spesifik" not in prompt


def test_prompt_tanpa_contoh_bila_belum_ada_data():
    assert "JUDUL VARIASI KELUARGA" not in build_evolution_prompt([WINNER], [], 2, "en", [], 7)


def test_prompt_memuat_contoh_terkuat_dan_terlemah():
    contoh = {"best": [("Choose Your Detector by Nugget Size", 14.2)],
              "worst": [("Test the Wake Along the Boulder's Flank", 0.19)], "posts": 12}

    prompt = build_evolution_prompt([WINNER], [], 2, "en", [], 7, contoh)

    assert "12 postingan terukur" in prompt
    assert '"Choose Your Detector by Nugget Size": 14.2x median' in prompt
    assert '"Test the Wake Along the Boulder\'s Flank": 0.19x median' in prompt
    assert prompt.index("Paling kuat") < prompt.index("Choose Your") < prompt.index("Paling lemah")


def test_evolusi_mengirim_judul_keluarga_saja_dan_contohnya(keluarga, db):
    a, b, x, judul = keluarga
    capture = {}

    res = evolve_topics(db, api_key="k", page_id=a["id"],
                        generator=_capturing_generator([_proposal("Which Detector for Deep Nuggets?", "keputusan")],
                                                       capture))

    assert res["success"] is True
    assert capture["winners"][0]["topic_id"] == x.id
    assert set(capture["existing_titles"]) == {x.title, *judul.values(), "Too fresh to judge", "Older than the window"}
    assert capture["title_examples"]["best"][0] == (judul["v1"], 20.0)


@pytest.mark.parametrize("angle, note", [("mitos", " Sudut: mitos."), ("clickbait", None), ("", None)])
def test_sudut_dicatat_di_catatan_asal(client, make_page, make_post, topics, db, angle, note):
    page = make_page("111")
    make_post(page["id"], topics[3], days_ago=3, reach=15000)
    capture = {}

    evolve_topics(db, api_key="k", page_id=page["id"],
                  generator=_capturing_generator([_proposal("The Biggest Myth About Black Sand", angle)], capture))

    topic = db.query(ContentTopic).filter(ContentTopic.title == "The Biggest Myth About Black Sand").one()
    if note:
        assert topic.origin_note.endswith(note)
    else:
        assert "Sudut:" not in topic.origin_note
    assert capture["title_examples"] is None          # satu postingan: belum cukup untuk contoh


def test_validasi_sudut():
    assert validate_variant(_proposal("Which Detector for Deep Nuggets?", "Mitos"))["angle"] == "mitos"
    assert validate_variant(_proposal("Which Detector for Deep Nuggets?", "listicle"))["angle"] == ""
    assert validate_variant({**_proposal("Which Detector for Deep Nuggets?", ""), "angle": 7})["angle"] == ""
