"""
Penghasilan Monetisasi Konten per postingan (Desember 2026): dibaca tiap malam
selama seminggu pertama, postingan lama diisi bertahap, berhenti sebelum kuota Page
Insights habis, dan bisa dipilih sebagai dasar penilaian pemenang. Halaman yang
datanya belum cukup (atau tidak termonetisasi) tetap dinilai dari reach.
"""
import json
from datetime import datetime, timedelta, timezone

import pytest

import core.feedback_loop as feedback
from core import fb_client
from core.feedback_loop import (
    EARNINGS_MIN_POSTS,
    earnings_overview,
    earnings_readiness,
    focus_winners,
    scoring_basis,
    sync_post_earnings,
)
from database.models import AppSetting, FacebookPage, PostMetric


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _earn(db, post, value, checked_days_ago=0.0):
    metric = db.query(PostMetric).filter(PostMetric.post_id == post.id).one()
    metric.earnings = value
    metric.earnings_checked_at = _now() - timedelta(days=checked_days_ago)
    db.commit()
    return metric


def _choose(db, basis):
    row = db.query(AppSetting).filter(AppSetting.key == "scoring_basis").first()
    if row:
        row.value = basis
    else:
        db.add(AppSetting(key="scoring_basis", value=basis))
    db.commit()


def _page_row(db, page):
    return db.query(FacebookPage).filter(FacebookPage.id == page["id"]).one()


# ------------------------------------------------------------------ Graph API


class Resp:
    def __init__(self, data, usage=None):
        self._data = data
        self.headers = {"x-business-use-case-usage": json.dumps(usage)} if usage else {}

    def json(self):
        return self._data


def _graph(monkeypatch, data, usage=None):
    calls = []

    def get(url, params, timeout):
        calls.append(params["metric"])
        return Resp(data, usage)

    monkeypatch.setattr(fb_client.requests, "get", get)
    return calls


def test_penghasilan_dibaca_dari_metrik_dolar_dengan_permintaan_sendiri(monkeypatch):
    calls = _graph(monkeypatch, {"data": [
        {"name": "monetization_approximate_earnings", "period": "lifetime", "values": [{"value": 1.72}]},
        {"name": "monetization_approximate_earnings", "period": "day", "values": [{"value": 0.3}]},
    ]}, usage={"123": [{"type": "pages", "call_count": 12, "total_cputime": 3, "total_time": 41}]})

    value, quota = fb_client.fetch_post_earnings("p_1", "t")

    assert value == 1.72, "dolar langsung; microAmount content_monetization_earnings berskala 1e-8"
    assert quota == 41
    assert calls == ["monetization_approximate_earnings"], "tidak digabung dengan metrik views (Meta menolak)"


def test_halaman_tanpa_monetisasi_terbaca_nol(monkeypatch):
    _graph(monkeypatch, {"data": []})
    assert fb_client.fetch_post_earnings("p_1", "t") == (0.0, 0)


def test_galat_biasa_tidak_menghasilkan_angka(monkeypatch):
    _graph(monkeypatch, {"error": {"code": 1, "message": "An unexpected error has occurred."}})
    assert fb_client.fetch_post_earnings("p_1", "t") == (None, 0)


@pytest.mark.parametrize("error", [
    {"code": 80001, "message": "There have been too many calls to this Page account."},
    {"code": 1, "message": "Page Insights is temporarily rate limited. Please try again later."},
])
def test_pembatasan_meta_dianggap_kuota_penuh(monkeypatch, error):
    _graph(monkeypatch, {"error": error})
    assert fb_client.fetch_post_earnings("p_1", "t") == (None, 100)


# ------------------------------------------------------------------ nightly sync


@pytest.fixture
def halaman(client, make_page, db):
    page = make_page("111")
    return page, _page_row(db, page)


def test_sinkron_membaca_seminggu_terakhir_lalu_mengisi_yang_lama_bertahap(halaman, make_post, topics, db,
                                                                           fake_earnings, monkeypatch):
    page, row = halaman
    monkeypatch.setattr(feedback, "EARNINGS_BACKFILL_PER_RUN", 2)
    baru = [make_post(page["id"], topics[0], days_ago=d) for d in (2, 6)]
    lama = [make_post(page["id"], topics[1], days_ago=d) for d in (20, 15, 10)]
    sudah = make_post(page["id"], topics[2], days_ago=12)
    _earn(db, sudah, 0.4, checked_days_ago=5)
    for i, post in enumerate(baru + lama + [sudah]):
        fake_earnings["values"][post.fb_post_id] = 0.1 * (i + 1)

    summary = sync_post_earnings(db, row)

    assert summary == {"refreshed": 2, "backfilled": 2, "stopped": False}
    assert fake_earnings["calls"] == [baru[0].fb_post_id, baru[1].fb_post_id, lama[0].fb_post_id, lama[1].fb_post_id]
    read = {m.post_id: m.earnings for m in db.query(PostMetric).filter(PostMetric.earnings_checked_at.isnot(None))}
    assert set(read) == {baru[0].id, baru[1].id, lama[0].id, lama[1].id, sudah.id}
    assert read[sudah.id] == 0.4, "sudah final, tidak dibaca ulang"

    sync_post_earnings(db, row)
    assert lama[2].fb_post_id in fake_earnings["calls"], "sisanya pada sinkron berikutnya"


def test_angka_gagal_dibaca_mempertahankan_yang_lama(halaman, make_post, topics, db, fake_earnings):
    page, row = halaman
    post = make_post(page["id"], topics[0], days_ago=2)
    metric = _earn(db, post, 0.55, checked_days_ago=1)
    checked = metric.earnings_checked_at

    sync_post_earnings(db, row)   # fake_earnings: tidak terbaca (None)

    db.refresh(metric)
    assert (metric.earnings, metric.earnings_checked_at) == (0.55, checked)


def test_berhenti_saat_kuota_page_insights_menipis(halaman, make_post, topics, db, fake_earnings):
    page, row = halaman
    posts = [make_post(page["id"], topics[0], days_ago=d) for d in (1, 2, 3)]
    for post in posts:
        fake_earnings["values"][post.fb_post_id] = 0.2
    fake_earnings["quota"] = feedback.EARNINGS_QUOTA_STOP

    summary = sync_post_earnings(db, row)

    assert summary["stopped"] and len(fake_earnings["calls"]) == 1
    assert summary["refreshed"] == 1, "yang sudah terbaca tetap disimpan"


def test_tombol_perbarui_metrik_tidak_mengisi_postingan_lama(client, halaman, make_post, topics, db,
                                                             fake_metrics, fake_earnings):
    page, _ = halaman
    baru = make_post(page["id"], topics[0], days_ago=2)
    lama = make_post(page["id"], topics[1], days_ago=20)
    fake_earnings["values"].update({baru.fb_post_id: 0.3, lama.fb_post_id: 0.9})

    assert client.post(f"/api/analytics/sync?page={page['id']}").json()["success"]

    assert fake_earnings["calls"] == [baru.fb_post_id]
    post = client.get(f"/api/posts/{baru.id}").json()
    assert (post.get("post") or post)["metrics"]["earnings"] == 0.3


def test_sinkron_malam_ikut_membaca_penghasilan(client, halaman, make_post, topics, db, fake_facebook,
                                                fake_metrics, fake_earnings):
    import scheduler as scheduler_module
    page, _ = halaman
    post = make_post(page["id"], topics[0], days_ago=3)
    fake_earnings["values"][post.fb_post_id] = 0.77

    scheduler_module.metrics_sync_job()

    db.expire_all()
    assert db.query(PostMetric).filter(PostMetric.post_id == post.id).one().earnings == 0.77


def test_postingan_sebelum_gaya_baru_tidak_dibaca(halaman, make_post, topics, db, fake_earnings, monkeypatch):
    page, row = halaman
    lama = make_post(page["id"], topics[0], days_ago=40)
    monkeypatch.setattr(feedback, "STYLE_EPOCH", _now() - timedelta(days=30))

    sync_post_earnings(db, row)

    assert lama.fb_post_id not in fake_earnings["calls"]


# ------------------------------------------------------------------ scoring


@pytest.fixture
def halaman_fokus(client, make_page, make_post, finish_test_phase, topics, db):
    """Halaman di tahap fokus: semua topik dasar terukur dan menghasilkan sedikit.
    A menang reach tapi berpenghasilan kecil, B sebaliknya."""
    page = make_page("111")
    a, b = topics[5], topics[1]
    finish_test_phase(page["id"], reach=900, skip={a.id, b.id})
    for post in db.query(PostMetric).all():
        post.earnings, post.earnings_checked_at = 0.05, _now()
    db.commit()
    for days in (5, 6):
        _earn(db, make_post(page["id"], a, days_ago=days, reach=15000), 0.02)
        _earn(db, make_post(page["id"], b, days_ago=days, reach=3000), 1.5)
    return page, a, b


def test_dasar_bawaan_tetap_reach(halaman_fokus, db):
    page, a, _ = halaman_fokus
    assert scoring_basis(db, page["id"]) == "reach"
    assert focus_winners(db, page["id"])[0]["leader"].id == a.id


def test_penghasilan_memilih_pemenang_bila_dipilih_dan_datanya_cukup(halaman_fokus, db):
    page, a, b = halaman_fokus
    _choose(db, "earnings")

    assert earnings_readiness(db, page["id"])["ready"]
    winners = focus_winners(db, page["id"])

    assert winners[0]["leader"].id == b.id and winners[0]["basis"] == "earnings"
    assert winners[0]["avg_value"] == pytest.approx(1.5)
    assert winners[0]["avg_reach"] == 3000 and winners[0]["posts"] == 2, "angka reach tetap reach"
    assert a.id not in [w["leader"].id for w in winners[:1]]


def test_halaman_tanpa_penghasilan_tetap_dinilai_reach(halaman_fokus, db):
    page, a, _ = halaman_fokus
    for metric in db.query(PostMetric).all():
        metric.earnings = 0.0
    db.commit()
    _choose(db, "earnings")

    readiness = earnings_readiness(db, page["id"])
    assert readiness["posts"] >= EARNINGS_MIN_POSTS and readiness["paying"] == 0 and not readiness["ready"]
    assert scoring_basis(db, page["id"]) == "reach"
    assert focus_winners(db, page["id"])[0]["leader"].id == a.id


def test_data_terlalu_sedikit_tetap_reach(client, make_page, make_post, topics, db):
    page = make_page("111")
    for i in range(EARNINGS_MIN_POSTS - 1):
        _earn(db, make_post(page["id"], topics[i % 5], days_ago=5 + i * 0.01), 0.3)
    _choose(db, "earnings")

    assert not earnings_readiness(db, page["id"])["ready"]
    assert scoring_basis(db, page["id"]) == "reach"


def test_penghasilan_belum_final_tidak_dihitung(halaman_fokus, make_post, topics, db):
    page, a, b = halaman_fokus
    _choose(db, "earnings")
    before = earnings_readiness(db, page["id"])["posts"]
    _earn(db, make_post(page["id"], a, days_ago=2, reach=15000), 50.0)   # < 72 jam

    assert earnings_readiness(db, page["id"])["posts"] == before
    assert focus_winners(db, page["id"])[0]["leader"].id == b.id


# ------------------------------------------------------------------ dashboard


def test_ringkasan_penghasilan_untuk_kartu_analitik(halaman_fokus, make_post, topics, db, client):
    page, a, b = halaman_fokus
    baru = make_post(page["id"], topics[2], days_ago=1, reach=2000)
    _earn(db, baru, 0.4)

    data = client.get(f"/api/analytics/earnings?page={page['id']}").json()

    d7 = data["totals"]["d7"]
    assert d7["posts"] == 5 and d7["earnings"] == pytest.approx(0.02 * 2 + 1.5 * 2 + 0.4)
    assert d7["rpm"] == pytest.approx(round(1000 * d7["earnings"] / d7["views"], 4))
    assert data["by_family"][0]["title"] == b.title and data["by_family"][0]["per_post"] == pytest.approx(1.5)
    read = db.query(PostMetric).filter(PostMetric.earnings_checked_at.isnot(None)).count()
    assert sum(h["posts"] for h in data["by_hour"]) == read - 1, "postingan < 72 jam belum dihitung per jam"
    assert data["readiness"]["ready"] and data["basis"] == "reach" and data["chosen_basis"] == "reach"
    assert data["shadow"]["reach"][0]["title"] == a.title
    assert data["shadow"]["earnings"][0]["title"] == b.title


def test_jam_tayang_memakai_zona_waktu_jadwal(halaman_fokus, db):
    page, _, _ = halaman_fokus
    expected = {}
    for post_id, published in [(m.post_id, m.post.published_at) for m in db.query(PostMetric).all()]:
        if published >= _now() - timedelta(days=30) and published <= _now() - timedelta(hours=72):
            hour = published.replace(tzinfo=timezone.utc).astimezone(feedback._local_tz()).hour
            expected[hour] = expected.get(hour, 0) + 1

    by_hour = earnings_overview(db, page["id"])["by_hour"]

    assert {h["hour"]: h["posts"] for h in by_hour} == expected


def test_pengaturan_menolak_dasar_penilaian_asing(client):
    assert client.post("/api/settings", json={"scoring_basis": "likes"}).status_code == 422
    assert client.post("/api/settings", json={"scoring_basis": "earnings"}).json()["success"]


def test_rotasi_menampilkan_penghasilan_saat_dinilai_dari_uang(halaman_fokus, db, client):
    page, _, b = halaman_fokus
    _choose(db, "earnings")

    learning = client.get(f"/api/analytics/summary?page={page['id']}").json()["learning"]

    assert learning["basis"] == "earnings"
    assert learning["rotation"][0]["title"] == b.title and learning["rotation"][0]["avg_earnings"] == 1.5


def test_database_berjalan_mendapat_kolom_penghasilan(tmp_dir):
    from sqlalchemy import create_engine, inspect, text
    from database.migrations import run_migrations
    engine = create_engine(f"sqlite:///{(tmp_dir / 'metrik_lama.db').as_posix()}")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE post_metrics (id INTEGER PRIMARY KEY, post_id INTEGER, "
                          "fb_post_id VARCHAR(100) NOT NULL, reach INTEGER DEFAULT 0)"))
        conn.execute(text("INSERT INTO post_metrics (post_id, fb_post_id, reach) VALUES (1, 'fb_1', 4200)"))

    applied = run_migrations(engine)

    assert {"post_metrics.earnings", "post_metrics.earnings_checked_at"} <= set(applied)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT reach, earnings, earnings_checked_at FROM post_metrics")).one() == (4200, None, None)
    engine.dispose()
