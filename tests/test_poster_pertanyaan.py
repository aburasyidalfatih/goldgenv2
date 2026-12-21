"""
Format bertanya ke pembaca (riset pesaing 21 Des 2026, aktif 29 Des 2026 WIB):
1 dari 4 postingan tiap Fanspage berupa poster pertanyaan (topik adegan) atau jajak
1-4 (topik spesimen), setiap caption ditutup pertanyaan, dan katalog spesimen diberi
alat skala. Sebelum tanggal itu semuanya tetap seperti dulu, supaya tes frekuensi
posting 22-28 Des tidak tercampur. Format dicatat per postingan dan dinilai dari
penghasilannya di kartu Analitik.
"""
import json
from datetime import datetime, timedelta, timezone

import pytest

import core.gemini_client as gemini_client
import core.post_format as post_format
import scheduler as sched
from core.feedback_loop import earnings_overview
from core.post_format import choose_format, engagement_rules_active, question_format_start
from core.taxonomy import SEED_TOPICS
from database.models import Post, PostMetric

SCENE = next(t for t in SEED_TOPICS if gemini_client.poster_layout(t) == "scene")
SPECIMEN = next(t for t in SEED_TOPICS if t["topic_key"] == "pyrite_vs_gold_test")
START = question_format_start()


@pytest.fixture
def captured(monkeypatch):
    state = {}

    def complete_json(provider, api_key, model, system, user, temperature, reasoning=None):
        state.update(system=system)
        return json.dumps({"visual_title": "SEEN ROCKS LIKE THIS?", "subtitle": "s",
                           "imagen_prompt": "p", "caption": "c?"})

    monkeypatch.setattr(gemini_client, "complete_json", complete_json)
    return state


def _post(db, page_id, topic, created, layout):
    post = Post(page_id=page_id, topic_id=topic.id, topic_title=topic.title, language="en",
                visual_title="v", prompt_used="p", image_filename="x.jpg", image_path="x.jpg",
                caption="c", status="published", created_at=created, published_at=created,
                poster_layout=layout)
    db.add(post)
    db.commit()
    return post


# ------------------------------------------------------------------ tanggal mulai


def test_aturan_baru_mulai_tengah_malam_29_desember_wib():
    assert START == datetime(2026, 12, 28, 17, 0)
    assert not engagement_rules_active(START - timedelta(seconds=1))
    assert engagement_rules_active(START)
    assert engagement_rules_active(datetime(2026, 12, 29, 0, 0, tzinfo=timezone(timedelta(hours=7))))


def test_sebelum_tanggal_mulai_format_tetap_seperti_dulu(client, make_page, topics, db):
    page = make_page("111")
    for i in range(3):
        _post(db, page["id"], topics[0], START - timedelta(days=1, hours=i), "scene")

    for topic, layout in ((SCENE, "scene"), (SPECIMEN, "specimen")):
        assert choose_format(db, page["id"], topic, now=START - timedelta(minutes=1)) == {
            "layout": layout, "engagement": False}


# ------------------------------------------------------------------ giliran 1 dari 4


def test_setiap_postingan_keempat_bertanya_ke_pembaca(client, make_page, topics, db):
    page = make_page("111")
    now = START + timedelta(days=2)
    layouts = []
    for i in range(8):
        chosen = choose_format(db, page["id"], SCENE, now=now)
        assert chosen["engagement"] is True
        layouts.append(chosen["layout"])
        _post(db, page["id"], topics[0], START + timedelta(hours=i + 1), chosen["layout"])

    assert layouts == ["scene", "scene", "scene", "question"] * 2


def test_topik_spesimen_mendapat_jajak_bukan_poster_pertanyaan(client, make_page, topics, db):
    page = make_page("111")
    for i in range(3):
        _post(db, page["id"], topics[0], START + timedelta(hours=i + 1), "specimen")

    assert choose_format(db, page["id"], SPECIMEN, now=START + timedelta(days=1))["layout"] == "poll"


def test_postingan_sebelum_mulai_dan_halaman_lain_tidak_dihitung(client, make_page, topics, db):
    page, lain = make_page("111"), make_page("222")
    for i in range(3):
        _post(db, page["id"], topics[0], START - timedelta(hours=i + 1), "scene")
        _post(db, lain["id"], topics[0], START + timedelta(hours=i + 1), "scene")
    _post(db, page["id"], topics[0], START + timedelta(hours=1), "scene")

    assert choose_format(db, page["id"], SCENE, now=START + timedelta(days=1))["layout"] == "scene"
    assert choose_format(db, lain["id"], SCENE, now=START + timedelta(days=1))["layout"] == "question"


def test_tanpa_halaman_tidak_pernah_bertanya(client, db):
    assert choose_format(db, None, SCENE, now=START + timedelta(days=1)) == {"layout": "scene", "engagement": True}


# ------------------------------------------------------------------ prompt


def test_tanpa_aturan_baru_prompt_tidak_berubah(captured):
    content = gemini_client.generate_post_content("k", SCENE, language="en")
    system = captured["system"]

    assert "You may end with one short question" in system
    assert "QUESTION" not in system and "for scale" not in system
    assert content["poster_layout"] == "scene"


def test_caption_adegan_wajib_ditutup_pertanyaan_pilihan(captured):
    gemini_client.generate_post_content("k", SCENE, language="en", layout="scene", engagement=True)
    system = captured["system"]

    assert "End with one short, specific question readers can answer in a word or two" in system
    assert "You may end with one short question" not in system
    assert "ONE dominant hero scene" in system


def test_katalog_spesimen_diberi_alat_skala_dan_tetap_ajakan_foto(captured):
    gemini_client.generate_post_content("k", SPECIMEN, language="en", layout="specimen", engagement=True)
    system = captured["system"]

    assert "SPECIMEN CHART" in system
    assert "rock hammer, a ruler with inch marks or a coin beside the specimens for scale" in system
    assert "inviting readers to post a photo" in system


def test_poster_pertanyaan_judulnya_pertanyaan_dengan_tiga_label(captured):
    content = gemini_client.generate_post_content("k", SCENE, language="en", layout="question", engagement=True)
    system = captured["system"]

    assert 'QUESTION of 3-8 words ending with "?"' in system
    assert "Exactly 3 short labels" in system and "one small magnified circle" in system
    assert "One bottom banner with a second short question" in system
    assert "End with the poster's own question" in system
    assert "no numbered tip lists" in system
    assert content["poster_layout"] == "question"


def test_jajak_empat_spesimen_bernomor_dijawab_dengan_angka(captured):
    content = gemini_client.generate_post_content("k", SPECIMEN, language="id", layout="poll", engagement=True)
    system = captured["system"]

    assert "clean 2x2 grid" in system and "bold number badge 1, 2, 3 or 4" in system
    assert "not a quiz with one hidden right answer" in system
    assert "the 1-4 badges are the only numbers" in system and "no numbered tip lists" not in system
    assert "answer with a number from 1 to 4" in system
    assert "SPECIMEN CHART" not in system and "inviting readers to post a photo" not in system
    assert content["poster_layout"] == "poll"


def test_cadangan_template_dicatat_dengan_tata_letak_dasar(monkeypatch):
    monkeypatch.setattr(gemini_client, "complete_json", lambda *a, **k: "bukan json")

    content = gemini_client.generate_post_content("k", SPECIMEN, language="en", layout="poll", engagement=True)

    assert content["poster_layout"] == "specimen", "poster cadangan bukan jajak, jadi jangan dicatat sebagai jajak"


# ------------------------------------------------------------------ pencatatan


def test_job_autopilot_memakai_format_giliran_dan_mencatatnya(client, make_page, fake_facebook,
                                                             with_gemini_key, monkeypatch, db):
    dipanggil = {}

    def konten(*a, **k):
        dipanggil.update(k)
        return {"visual_title": "WHICH HAVE YOU FOUND?", "subtitle": "s", "imagen_prompt": "p",
                "caption": "1, 2, 3 or 4?"}

    monkeypatch.setattr(sched, "choose_format", lambda db, page_id, topic: {"layout": "poll", "engagement": True})
    monkeypatch.setattr(sched, "generate_post_content", konten)
    monkeypatch.setattr(sched, "generate_poster_image", lambda **k: ("auto.jpg", "auto.jpg"))
    monkeypatch.setattr(sched, "publish_photo_to_page", lambda *a, **k: {
        "success": True, "post_id": "fb_1", "post_url": "https://fb/1", "message": "ok"})
    page = make_page("111", autopilot_enabled=True)

    sched.auto_generate_and_post_job(page["id"])

    assert dipanggil["layout"] == "poll" and dipanggil["engagement"] is True
    assert db.query(Post).filter(Post.page_id == page["id"]).one().poster_layout == "poll"


def test_draf_manual_memakai_format_giliran_dan_menampilkannya(client, make_page, fake_gemini,
                                                              with_gemini_key, monkeypatch, db):
    import app as app_module
    monkeypatch.setattr(app_module, "choose_format",
                        lambda db, page_id, topic: {"layout": "question", "engagement": True})
    page = make_page("111", content_language="en")

    post = client.post("/api/generate", json={"page_id": page["id"]}).json()["post"]

    assert fake_gemini["calls"][-1]["layout"] == "question" and fake_gemini["calls"][-1]["engagement"] is True
    assert post["poster_layout"] == "question"
    assert db.query(Post).filter(Post.id == post["id"]).one().poster_layout == "question"


@pytest.mark.parametrize("created, engagement", [(START + timedelta(hours=5), True),
                                                 (START - timedelta(hours=5), False)])
def test_caption_ulang_mengikuti_poster_yang_sudah_ada(client, make_page, fake_gemini, with_gemini_key,
                                                      db, created, engagement):
    page = make_page("111", content_language="en")
    post_id = client.post("/api/generate", json={"page_id": page["id"]}).json()["post"]["id"]
    row = db.query(Post).filter(Post.id == post_id).one()
    row.poster_layout, row.created_at = "poll", created
    db.commit()

    assert client.post(f"/api/posts/{post_id}/regenerate-caption").json()["success"]

    assert fake_gemini["calls"][-1]["layout"] == "poll"
    assert fake_gemini["calls"][-1]["engagement"] is engagement


def test_database_berjalan_mendapat_kolom_format_poster(tmp_dir):
    from sqlalchemy import create_engine, text
    from database.migrations import run_migrations
    engine = create_engine(f"sqlite:///{(tmp_dir / 'posts_lama.db').as_posix()}")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE posts (id INTEGER PRIMARY KEY, topic_title VARCHAR(200) NOT NULL)"))
        conn.execute(text("INSERT INTO posts (topic_title) VALUES ('lama')"))

    assert "posts.poster_layout" in run_migrations(engine)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT topic_title, poster_layout FROM posts")).one() == ("lama", None)
    engine.dispose()


# ------------------------------------------------------------------ penilaian


def test_penghasilan_dan_komentar_per_format(client, make_page, make_post, topics, db):
    page = make_page("111")
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    data = [("scene", 0.2, 2, 5), ("scene", 0.4, 4, 5), ("question", 0.1, 30, 5),
            ("poll", 0.5, 12, 5), ("question", 9.0, 99, 1), (None, 3.0, 50, 5)]
    for i, (layout, earned, comments, days_ago) in enumerate(data):
        post = make_post(page["id"], topics[i % 5], days_ago=days_ago + i * 0.01, reach=1000)
        post.poster_layout = layout
        metric = db.query(PostMetric).filter(PostMetric.post_id == post.id).one()
        metric.earnings, metric.earnings_checked_at, metric.comments = earned, now, comments
    db.commit()

    by_layout = earnings_overview(db, page["id"])["by_layout"]

    assert [f["layout"] for f in by_layout] == ["scene", "question", "poll"], "urutan tetap, tanpa format kosong"
    scene, question, poll = by_layout
    assert scene["posts"] == 2 and scene["per_post"] == pytest.approx(0.3) and scene["avg_comments"] == 3
    assert question["posts"] == 1 and question["avg_comments"] == 30, "postingan < 72 jam belum dihitung"
    assert poll["per_post"] == pytest.approx(0.5)
    assert client.get(f"/api/analytics/earnings?page={page['id']}").json()["by_layout"] == by_layout


def test_riwayat_menampilkan_format_poster(client, make_page, make_post, topics, db):
    page = make_page("111")
    post = make_post(page["id"], topics[0])
    post.poster_layout = "poll"
    db.commit()

    items = client.get(f"/api/posts?page={page['id']}").json()["items"]
    assert next(p for p in items if p["id"] == post.id)["poster_layout"] == "poll"


def test_mulai_setelah_tes_frekuensi_selesai():
    assert post_format.QUESTION_FORMAT_START.isoformat() == "2026-12-29"
    assert post_format.QUESTION_EVERY == 4
