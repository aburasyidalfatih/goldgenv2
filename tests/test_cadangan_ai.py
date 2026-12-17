"""
Cadangan AI: bila penyedia yang dipilih menolak akun (kredit habis, kunci ditolak)
semua tugas AI pindah ke penyedia satunya, supaya slot posting tidak hilang.
10-11 Des 2026 kredit OpenAI habis: 16 slot terlewat padahal kunci Gemini terisi,
dan emailnya baru datang 1 jam per slot dengan pesan "gangguan".
"""
from datetime import datetime, timedelta, timezone

import pytest
import requests
from google.genai import errors as genai_errors

import app as app_module
import core.ai_provider as ai_provider
import core.comment_reply as cr
import scheduler as sched
from core import gemini_client, openai_client
from core.ai_provider import (
    FallbackFailed,
    ai_outages,
    call_with_fallback,
    fallback_note,
    is_transient_ai_error,
    merge_fallback_note,
    unusable_reason,
)
from database.models import AppSetting, Post

KREDIT_HABIS = openai_client.OpenAIOutOfCredit(
    "Kredit/kuota OpenAI habis (HTTP 429): You exceeded your current quota")
TIMEOUT = requests.exceptions.ReadTimeout("Read timed out. (read timeout=120)")


class _Respons:
    def __init__(self, status, error=None):
        self.status_code = status
        self._body = {"error": error} if error else {}

    def json(self):
        return self._body


def _atur(db, **values):
    for key, value in values.items():
        row = db.query(AppSetting).filter(AppSetting.key == key).first() or AppSetting(key=key)
        row.value = value
        db.add(row)
    db.commit()


@pytest.fixture
def dua_kunci(db):
    """OpenAI dipilih untuk naskah dan gambar; kunci Gemini juga terisi sebagai cadangan."""
    _atur(db, openai_api_key="sk-test", gemini_api_key="gm-test", text_provider="openai",
          image_provider="openai")
    yield
    _atur(db, openai_api_key="", gemini_api_key="", text_provider="gemini", image_provider="gemini")


@pytest.fixture
def email_ai(monkeypatch):
    """Email dari ai_provider (satu untuk seluruh jaringan)."""
    terkirim = []
    monkeypatch.setattr(ai_provider, "notify",
                        lambda db, key, subject, body, **k: terkirim.append((key, subject, body)) or True)
    return terkirim


def _segar(db):
    db.expire_all()
    return ai_outages(db)


# ------------------------------------------------------------ mengenali kredit habis

@pytest.mark.parametrize("status, error, kelas", [
    (429, {"message": "You exceeded your current quota", "code": "insufficient_quota"}, openai_client.OpenAIOutOfCredit),
    # Tanpa kode yang dikenal: dulu dicoba ulang sejam seolah sibuk.
    (429, {"message": "You exceeded your current quota, please check your plan and billing details."},
     openai_client.OpenAIOutOfCredit),
    (429, {"message": "Your credit balance is too low", "code": "some_new_code"}, openai_client.OpenAIOutOfCredit),
    (400, {"message": "Billing hard limit has been reached", "code": "billing_hard_limit_reached"},
     openai_client.OpenAIOutOfCredit),
    (402, {"message": "Payment required"}, openai_client.OpenAIOutOfCredit),
    (429, {"message": "Rate limit reached for requests per min (RPM)", "code": "rate_limit_exceeded"},
     openai_client.OpenAIUnavailable),
    (503, {"message": "overloaded"}, openai_client.OpenAIUnavailable),
    (401, {"message": "Incorrect API key provided", "code": "invalid_api_key"}, openai_client.OpenAIKeyRejected),
    (403, {"message": "Project does not have access to model"}, openai_client.OpenAIKeyRejected),
])
def test_openai_mengenali_kredit_habis_kunci_ditolak_dan_sibuk(status, error, kelas):
    with pytest.raises(RuntimeError) as info:
        openai_client._raise_for_error(_Respons(status, error))
    assert type(info.value) is kelas


def test_permintaan_salah_biasa_bukan_masalah_akun():
    with pytest.raises(RuntimeError) as info:
        openai_client._raise_for_error(_Respons(400, {"message": "Invalid value for 'size' quota"}))
    assert unusable_reason(info.value) is None


def _dibungkus(asal):
    try:
        raise RuntimeError(f"Gagal menghasilkan gambar. model: {asal}") from asal
    except RuntimeError as e:
        return e


@pytest.mark.parametrize("galat, alasan", [
    (KREDIT_HABIS, "credit"),
    (_dibungkus(KREDIT_HABIS), "credit"),
    (openai_client.OpenAIKeyRejected("401"), "key"),
    (genai_errors.ClientError(400, {"error": {"message": "API key not valid. Please pass a valid API key."}}), "key"),
    (genai_errors.ClientError(403, {"error": {"message": "Billing is not enabled for this project"}}), "credit"),
    (genai_errors.ClientError(429, {"error": {"message": "Quota exceeded per minute"}}), None),
    (TIMEOUT, None),
    (openai_client.OpenAIUnavailable("HTTP 503"), None),
])
def test_alasan_penyedia_tidak_bisa_dipakai(galat, alasan):
    assert unusable_reason(galat) == alasan


def test_kredit_habis_tidak_dicoba_ulang_sejam():
    assert is_transient_ai_error(KREDIT_HABIS) is False


# ------------------------------------------------------------ pembungkus cadangan

def _ai(gagal_di="openai", galat=KREDIT_HABIS):
    panggilan = []

    def call(backend):
        panggilan.append(backend["provider"])
        if backend["provider"] == gagal_di:
            raise galat
        return f"hasil {backend['provider']}"
    return call, panggilan


def test_kredit_habis_pindah_ke_gemini_dan_tercatat_sekali_email(client, db, dua_kunci, email_ai):
    call, panggilan = _ai()

    hasil, dipakai = call_with_fallback(db, "text", call)

    assert hasil == "hasil gemini" and panggilan == ["openai", "gemini"]
    assert dipakai["provider"] == "gemini" and dipakai["fallback_for"] == "OpenAI"
    catatan = _segar(db)["openai"]
    assert catatan["reason"] == "credit" and catatan["backup"] == "Gemini" and catatan["since"]
    assert len(email_ai) == 1
    kunci, subjek, isi = email_ai[0]
    assert kunci == "ai-unusable:openai" and subjek == "Kredit OpenAI habis — isi ulang"
    assert "dibuat dengan Gemini" in isi and "Billing" in isi


def test_openai_pulih_catatan_hilang_sendiri(client, db, dua_kunci, email_ai):
    call_with_fallback(db, "text", _ai()[0])
    assert "openai" in _segar(db)

    hasil, dipakai = call_with_fallback(db, "text", lambda b: "lancar")

    assert hasil == "lancar" and dipakai["provider"] == "openai"
    assert _segar(db) == {}


def test_waktu_mulai_gangguan_tidak_bergeser(client, db, dua_kunci, email_ai):
    call_with_fallback(db, "text", _ai()[0])
    awal = _segar(db)["openai"]["since"]
    call_with_fallback(db, "image", _ai()[0])
    assert _segar(db)["openai"]["since"] == awal


def test_cadangan_dimatikan_tidak_pindah_tetapi_tetap_email(client, db, dua_kunci, email_ai):
    _atur(db, ai_fallback_enabled="false")
    call, panggilan = _ai()

    with pytest.raises(openai_client.OpenAIOutOfCredit):
        call_with_fallback(db, "text", call)

    assert panggilan == ["openai"]
    assert _segar(db)["openai"]["backup"] is None
    assert "Tidak ada cadangan" in email_ai[0][2]


def test_tanpa_kunci_gemini_tidak_ada_cadangan(client, db, dua_kunci, email_ai):
    _atur(db, gemini_api_key="")
    call, panggilan = _ai()
    with pytest.raises(openai_client.OpenAIOutOfCredit):
        call_with_fallback(db, "text", call)
    assert panggilan == ["openai"]


def test_gangguan_sesaat_tidak_pindah_kecuali_percobaan_terakhir(client, db, dua_kunci, email_ai):
    call, panggilan = _ai(galat=TIMEOUT)
    with pytest.raises(requests.exceptions.ReadTimeout):
        call_with_fallback(db, "text", call)
    assert panggilan == ["openai"]

    hasil, dipakai = call_with_fallback(db, "text", call, final_attempt=True)

    assert hasil == "hasil gemini" and dipakai["fallback_for"] == "OpenAI"
    assert _segar(db) == {} and email_ai == []      # bukan masalah akun: tidak ada banner/email


def test_cadangan_ikut_gagal_pesan_keduanya(client, db, dua_kunci, email_ai):
    def call(backend):
        if backend["provider"] == "openai":
            raise KREDIT_HABIS
        raise genai_errors.ServerError(503, {"error": {"message": "overloaded"}})

    with pytest.raises(FallbackFailed) as info:
        call_with_fallback(db, "text", call)

    assert "quota" in str(info.value) and "overloaded" in str(info.value)
    assert is_transient_ai_error(info.value)          # Gemini sibuk sesaat: slot boleh dicoba ulang
    assert _segar(db)["openai"]["backup"] is None
    assert "juga gagal" in email_ai[0][2]


def test_catatan_cadangan_per_postingan():
    gemini = {"provider": "gemini", "fallback_for": "OpenAI"}
    openai = {"provider": "openai"}
    assert fallback_note(gemini, gemini) == "gemini:text+image"
    assert fallback_note(openai, gemini) == "gemini:image"
    assert fallback_note(openai, openai) is None
    assert merge_fallback_note("gemini:text", "image", gemini) == "gemini:text+image"
    assert merge_fallback_note("gemini:text+image", "image", openai) == "gemini:text"
    assert merge_fallback_note("gemini:image", "image", openai) is None
    assert merge_fallback_note(None, "text", openai) is None


# ------------------------------------------------------------ autopilot

@pytest.fixture
def autopilot(monkeypatch):
    """Konten dan poster palsu yang gagal di penyedia mana pun yang ada di `gagal`."""
    state = {"gagal": {}, "teks": [], "gambar": [], "upload": 0, "email": []}

    def konten(api_key, topic_dict, provider="gemini", **k):
        state["teks"].append(provider)
        if provider in state["gagal"]:
            raise state["gagal"][provider]
        return {"visual_title": "Judul", "subtitle": "s", "imagen_prompt": "prompt", "caption": "caption"}

    def gambar(provider="gemini", **k):
        state["gambar"].append(provider)
        if provider in state["gagal"]:
            raise _dibungkus(state["gagal"][provider])
        return "auto.jpg", "auto.jpg"

    def publish(**k):
        state["upload"] += 1
        return {"success": True, "post_id": "fb_1", "post_url": "https://fb/1", "message": "ok"}

    monkeypatch.setattr(sched, "generate_post_content", konten)
    monkeypatch.setattr(sched, "generate_poster_image", gambar)
    monkeypatch.setattr(sched, "publish_photo_to_page", publish)
    monkeypatch.setattr(sched, "notify", lambda db, key, subject, body, **k: state["email"].append(subject) or True)
    return state


def _job_ulang(page_id):
    return sched.scheduler.get_job(f"{sched.CONTENT_RETRY_JOB_PREFIX}{page_id}")


def test_slot_tetap_tayang_dengan_gemini_saat_kredit_openai_habis(client, make_page, topics, dua_kunci,
                                                                   autopilot, email_ai, db):
    autopilot["gagal"] = {"openai": KREDIT_HABIS}
    page = make_page("111", autopilot_enabled=True)

    sched.auto_generate_and_post_job(page["id"])

    post = db.query(Post).one()
    assert post.status == "published" and post.ai_fallback == "gemini:text+image"
    assert autopilot["teks"] == ["openai", "gemini"] and autopilot["gambar"] == ["openai", "gemini"]
    assert autopilot["email"] == []                  # tidak ada "gagal posting" per halaman
    assert [k for k, _, _ in email_ai] == ["ai-unusable:openai", "ai-unusable:openai"]   # dibatasi cooldown notify
    assert _job_ulang(page["id"]) is None


def test_tanpa_cadangan_slot_dilewati_dengan_satu_email_jaringan(client, make_page, topics, dua_kunci,
                                                                  autopilot, email_ai, db):
    _atur(db, gemini_api_key="")
    autopilot["gagal"] = {"openai": KREDIT_HABIS}
    page = make_page("111", autopilot_enabled=True)

    sched.auto_generate_and_post_job(page["id"])

    assert db.query(Post).count() == 0
    assert _job_ulang(page["id"]) is None            # menunggu tidak memperbaiki kredit habis
    assert autopilot["email"] == []
    assert len(email_ai) == 1 and "Tidak ada cadangan" in email_ai[0][2]


def test_percobaan_terakhir_slot_memakai_gemini_bukan_melewatkan(client, make_page, topics, dua_kunci,
                                                                   autopilot, email_ai, db):
    autopilot["gagal"] = {"openai": TIMEOUT}
    page = make_page("111", autopilot_enabled=True)

    sched.auto_generate_and_post_job(page["id"])                       # percobaan pertama: dijadwalkan ulang
    assert db.query(Post).count() == 0 and _job_ulang(page["id"]) is not None

    hampir_habis = datetime.now(timezone.utc) + timedelta(minutes=2)
    sched.auto_generate_and_post_job(page["id"], hampir_habis)

    post = db.query(Post).one()
    assert post.status == "published" and post.ai_fallback == "gemini:text+image"
    assert autopilot["email"] == [] and email_ai == []


def test_gemini_juga_gagal_tetap_email_per_halaman(client, make_page, topics, dua_kunci, autopilot,
                                                  email_ai, db):
    autopilot["gagal"] = {"openai": KREDIT_HABIS,
                          "gemini": genai_errors.ClientError(400, {"error": {"message": "API key not valid"}})}
    page = make_page("111", autopilot_enabled=True)

    sched.auto_generate_and_post_job(page["id"])

    assert db.query(Post).count() == 0
    assert len(autopilot["email"]) == 1 and "gagal membuat konten" in autopilot["email"][0]


def test_balas_komentar_tidak_email_per_halaman_saat_gangguan_tercatat(client, make_page, db, dua_kunci,
                                                                       email_ai, monkeypatch):
    page = make_page("111")
    client.patch(f"/api/pages/{page['id']}", json={"auto_reply_enabled": True, "auto_reply_mode": "auto"})
    call_with_fallback(db, "text", _ai()[0])            # gangguan OpenAI sudah tercatat
    _atur(db, gemini_api_key="")                       # ...dan tidak ada cadangan
    terkirim = []
    monkeypatch.setattr(sched, "notify", lambda db, key, *a, **k: terkirim.append(key) or True)
    monkeypatch.setattr(sched, "process_page_comments",
                        lambda db, page, gap=True: {"success": False, "message": "Gagal menyusun balasan"})
    monkeypatch.setattr(sched, "_reply_failure_minutes", lambda key: 45)

    sched.comment_reply_job()

    assert terkirim == []


# ------------------------------------------------------------ Studio, balasan, dasbor

def test_studio_memakai_cadangan_dan_menandai_draft(client, make_page, topics, dua_kunci, fake_gemini,
                                                   email_ai, monkeypatch, db):
    asli = app_module.generate_post_content

    def konten(api_key, topic_dict, provider="gemini", **k):
        if provider == "openai":
            raise KREDIT_HABIS
        return asli(api_key, topic_dict, provider=provider, **k)

    monkeypatch.setattr(app_module, "generate_post_content", konten)
    page = make_page("111")

    res = client.post("/api/generate", json={"page_id": page["id"]}).json()

    assert res["success"], res
    assert res["post"]["ai_fallback"] == "gemini:text"
    assert db.get(Post, res["post"]["id"]).ai_fallback == "gemini:text"
    assert fake_gemini["calls"][0]["provider"] == "gemini"


def test_balasan_komentar_ditulis_gemini_saat_openai_menolak(client, make_page, db, dua_kunci, email_ai,
                                                             monkeypatch):
    dipanggil = []

    def complete(provider, api_key, model, system, user, temperature, reasoning=None, images=None):
        dipanggil.append(provider)
        if provider == "openai":
            raise KREDIT_HABIS
        return '{"skip": false, "reason": "", "reply": "Betul, emas mengendap di situ."}'

    monkeypatch.setattr(cr, "complete_json", complete)
    monkeypatch.setattr(cr, "fetch_recent_comments", lambda *a, **k: {"success": True, "posts": [{
        "id": "p1", "message": "Tikungan dalam", "permalink_url": "https://fb/p1",
        "created_time": (datetime.now(timezone.utc) - timedelta(hours=30)).strftime("%Y-%m-%dT%H:%M:%S+0000"),
        "comments": {"data": [{
            "id": "c1", "message": "Kenapa di tikungan dalam?", "from": {"id": "u1", "name": "Budi"},
            "created_time": (datetime.now(timezone.utc) - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%S+0000"),
            "comments": {"data": []}}]}}]})
    monkeypatch.setattr(cr, "reply_to_comment", lambda *a, **k: {"success": True, "reply_id": "r1"})
    monkeypatch.setattr(cr, "REPLY_GAP_SECONDS", (0, 0))
    page = make_page("111")
    client.patch(f"/api/pages/{page['id']}", json={"auto_reply_enabled": True, "auto_reply_mode": "auto"})

    res = client.post(f"/api/replies/scan?page={page['id']}").json()

    assert res["success"] and res["replied"] == 1, res
    assert dipanggil == ["openai", "gemini"]


def test_dasbor_menampilkan_gangguan_dan_simpan_pengaturan_tidak_menimpanya(client, db, dua_kunci, email_ai):
    call_with_fallback(db, "text", _ai()[0])

    status = client.get("/api/scheduler/status").json()["ai_outage"]
    assert status[0]["label"] == "OpenAI" and status[0]["backup"] == "Gemini"
    assert status[0]["reason"] == "kredit/kuota habis"

    pengaturan = client.get("/api/settings").json()
    pengaturan["ai_outage"] = "{}"                     # salinan basi dari formulir
    pengaturan["notify_state"] = "{}"
    assert client.post("/api/settings", json=pengaturan).json()["success"]

    assert "openai" in _segar(db)


def test_uji_koneksi_gemini_juga_memeriksa_model_gambar(monkeypatch):
    class Model:
        def generate_content(self, model, contents):
            return type("R", (), {"text": "OK"})()

        def get(self, model):
            raise genai_errors.ClientError(404, {"error": {"message": f"models/{model} is not found"}})

    monkeypatch.setattr(gemini_client, "get_gemini_client", lambda key: type("C", (), {"models": Model()})())

    res = gemini_client.test_gemini_key("gm", "gemini-3.8-flash", "gemini-3.1-flash-image")

    assert res["success"] is True and res["image_ok"] is False
    assert "model gambar 'gemini-3.1-flash-image' tidak tersedia" in res["message"]
