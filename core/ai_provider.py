"""
Which AI service writes the copy and which one renders the poster.

Text and image are chosen separately, so e.g. Gemini can write while OpenAI draws.
"""
import json
import logging
from datetime import datetime, timezone

import requests
from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from sqlalchemy.orm import Session

from config import (
    GEMINI_TEXT_TIMEOUT_MS,
    DEFAULT_TEXT_MODEL,
    DEFAULT_IMAGE_MODEL,
    DEFAULT_OPENAI_TEXT_MODEL,
    DEFAULT_OPENAI_IMAGE_MODEL,
)
from core import openai_client
from core.notifier import notify
from core.utils import redact_secrets
from database.db_session import SessionLocal
from database.models import AppSetting

logger = logging.getLogger(__name__)

# httpx is not a dependency of this app (google-genai 3.x no longer pulls it in), so
# its network errors only count when some library happens to have installed it.
try:
    import httpx
    _HTTPX_NETWORK_ERRORS: tuple = (httpx.TransportError,)
except ImportError:
    _HTTPX_NETWORK_ERRORS = ()

# Cost controls (Settings). Thinking tokens are billed as output, and image
# quality decides how many image tokens are spent: both are most of the bill.
REASONING_LEVELS = ("low", "medium", "high")
DEFAULT_REASONING = "low"
IMAGE_QUALITIES = ("low", "medium", "high", "auto")
DEFAULT_IMAGE_QUALITY = "medium"

PROVIDER_LABELS = {"gemini": "Gemini", "openai": "OpenAI"}

# setting key of the API key, and of the model per role
_KEY_SETTING = {"gemini": "gemini_api_key", "openai": "openai_api_key"}
_MODEL_SETTING = {
    ("gemini", "text"): ("gemini_text_model", DEFAULT_TEXT_MODEL),
    ("gemini", "image"): ("gemini_image_model", DEFAULT_IMAGE_MODEL),
    ("openai", "text"): ("openai_text_model", DEFAULT_OPENAI_TEXT_MODEL),
    ("openai", "image"): ("openai_image_model", DEFAULT_OPENAI_IMAGE_MODEL),
}


def _setting(db: Session, key: str, default: str = "") -> str:
    row = db.query(AppSetting).filter(AppSetting.key == key).first()
    return row.value if row and row.value else default


def normalize_provider(value) -> str:
    value = (value or "").strip().lower()
    return value if value in PROVIDER_LABELS else "gemini"


def ai_backend(db: Session, role: str) -> dict:
    """
    Resolves the provider, API key and model used for `role` ('text' or 'image').
    `missing` holds a user-facing message when the key is not set, else None.
    """
    return _backend(db, role, normalize_provider(_setting(db, f"{role}_provider", "gemini")))


def _backend(db: Session, role: str, provider: str) -> dict:
    model_key, model_default = _MODEL_SETTING[(provider, role)]
    label = PROVIDER_LABELS[provider]
    api_key = _setting(db, _KEY_SETTING[provider])
    reasoning = _setting(db, "text_reasoning", DEFAULT_REASONING)
    quality = _setting(db, "openai_image_quality", DEFAULT_IMAGE_QUALITY)
    return {
        "provider": provider,
        "label": label,
        "api_key": api_key,
        "model": _setting(db, model_key, model_default),
        "missing": None if api_key else f"{label} API Key belum diisi. Silakan isi di tab Pengaturan.",
        # text role: how hard the model thinks; image role: OpenAI image quality
        "reasoning": reasoning if reasoning in REASONING_LEVELS else DEFAULT_REASONING,
        "quality": quality if quality in IMAGE_QUALITIES else DEFAULT_IMAGE_QUALITY,
    }


def is_transient_ai_error(exc: BaseException | None) -> bool:
    """
    True when an AI call failed for a passing reason: a timeout, a dropped
    connection, or the service overloaded or failing for a moment. The same request
    may well work a few minutes later. A rejected key, an exhausted balance or a
    refused prompt is not transient: waiting does not fix those.
    Follows explicit chaining (`raise ... from err`), as the poster code wraps errors.
    """
    seen = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        if isinstance(exc, (requests.exceptions.Timeout, requests.exceptions.ConnectionError,
                            openai_client.OpenAIUnavailable, genai_errors.ServerError,
                            *_HTTPX_NETWORK_ERRORS)):
            return True
        if isinstance(exc, genai_errors.ClientError) and exc.code == 429:
            return True
        exc = exc.__cause__
    return False


# ---------------------------------------------------------------------------
# Automatic fallback to the other provider
# ---------------------------------------------------------------------------
# When the configured provider refuses the account (credit used up, key
# rejected), every AI task switches to the other provider until the configured
# one works again, so the posting slots are not lost. 10-11 Dec 2026: the OpenAI
# balance ran out and 16 slots were skipped while a Gemini key sat unused.

FALLBACK_SETTING = "ai_fallback_enabled"   # "true" (default) / "false"
OUTAGE_SETTING = "ai_outage"               # {provider: {reason, since, message, backup}}
_OTHER_PROVIDER = {"gemini": "openai", "openai": "gemini"}
UNUSABLE_REASONS = {"credit": "kredit/kuota habis", "key": "kunci API ditolak"}
_TOP_UP_HINT = {
    "openai": "Isi ulang kredit di platform.openai.com > Settings > Billing, atau periksa kuncinya "
              "di tab Pengaturan.",
    "gemini": "Periksa billing proyek Google Cloud untuk kunci ini di aistudio.google.com, atau "
              "periksa kuncinya di tab Pengaturan.",
}


class FallbackFailed(RuntimeError):
    """The configured provider and its fallback both failed; chained to the fallback's error."""


def unusable_reason(exc: BaseException | None) -> str | None:
    """
    'credit' or 'key' when the provider refuses the account itself (waiting does
    not help, the user has to act), else None. Follows explicit chaining.
    """
    seen = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        if isinstance(exc, openai_client.OpenAIUnusable):
            return exc.reason
        if isinstance(exc, genai_errors.ClientError) and exc.code != 429:
            text = str(exc).lower()
            if any(word in text for word in ("billing", "prepay", "credit")):
                return "credit"
            if exc.code in (401, 403) or "api key" in text:
                return "key"
        exc = exc.__cause__
    return None


def fallback_enabled(db: Session) -> bool:
    return _setting(db, FALLBACK_SETTING, "true").strip().lower() != "false"


def fallback_backend(db: Session, role: str, primary: dict | None = None) -> dict | None:
    """The other provider for `role`, or None when the fallback is off or its key is empty."""
    if not fallback_enabled(db):
        return None
    primary = primary or ai_backend(db, role)
    backup = _backend(db, role, _OTHER_PROVIDER[primary["provider"]])
    return None if backup["missing"] else {**backup, "fallback_for": primary["label"]}


def call_with_fallback(db: Session, role: str, call, *, primary: dict | None = None,
                       final_attempt: bool = False):
    """
    Runs `call(backend)` with the provider configured for `role` and returns
    (result, backend used). When that provider refuses the account (out of
    credit, key rejected) and the fallback is on with the other provider's key
    set, runs `call` again with the other provider. On a slot's `final_attempt`
    a passing failure (timeout, overload) falls back too, instead of skipping the
    slot. A refused account is recorded for the dashboard and mailed once; the
    first success with the configured provider clears it.
    """
    primary = primary or ai_backend(db, role)
    try:
        result = call(primary)
    except Exception as err:
        reason = unusable_reason(err)
        if reason is None and not (final_attempt and is_transient_ai_error(err)):
            raise
        backup = fallback_backend(db, role, primary)
        if backup is None:
            if reason:
                report_unusable(primary, reason, err, None)
            raise
        logger.warning(f"[AI] {primary['label']} failed for {role} "
                       f"({UNUSABLE_REASONS.get(reason, 'gangguan sesaat')}): {err}. "
                       f"Using {backup['label']} instead.")
        try:
            result = call(backup)
        except Exception as backup_err:
            if reason:
                report_unusable(primary, reason, err, backup, backup_err)
            raise FallbackFailed(f"{primary['label']}: {err} | Cadangan {backup['label']}: {backup_err}") \
                from backup_err
        if reason:
            report_unusable(primary, reason, err, backup)
        return result, backup
    clear_unusable(db, primary["provider"])
    return result, primary


def complete_json_with_fallback(db: Session, text_ai: dict, system: str, user: str, temperature: float,
                                images: list | None = None) -> str:
    """complete_json with the configured text backend, falling back as call_with_fallback does."""
    return call_with_fallback(
        db, "text",
        lambda ai: complete_json(ai["provider"], ai["api_key"], ai["model"], system, user, temperature,
                                 reasoning=ai.get("reasoning"), images=images),
        primary=text_ai)[0]


def fallback_note(text_used: dict | None = None, image_used: dict | None = None) -> str | None:
    """posts.ai_fallback for a post made with these backends, e.g. 'gemini:text+image'; None if none fell back."""
    used = [(role, b) for role, b in (("text", text_used), ("image", image_used)) if b and b.get("fallback_for")]
    if not used:
        return None
    return f"{used[0][1]['provider']}:{'+'.join(role for role, _ in used)}"


def merge_fallback_note(note: str | None, role: str, used: dict) -> str | None:
    """`note` after `role` was made again with `used` (e.g. the poster rendered anew)."""
    provider, _, roles = (note or "").partition(":")
    kept = [r for r in ("text", "image") if r in roles.split("+") and r != role]
    if used.get("fallback_for"):
        kept = [r for r in ("text", "image") if r in kept or r == role]
        provider = used["provider"]
    return f"{provider}:{'+'.join(kept)}" if kept else None


def ai_outages(db: Session) -> dict:
    """Providers that currently refuse the account: {provider: {reason, since, message, backup}}."""
    try:
        data = json.loads(_setting(db, OUTAGE_SETTING, "{}"))
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _store_outages(db: Session, state: dict) -> None:
    row = db.query(AppSetting).filter(AppSetting.key == OUTAGE_SETTING).first() or AppSetting(key=OUTAGE_SETTING)
    row.value = json.dumps(state)
    db.add(row)
    db.commit()


def report_unusable(primary: dict, reason: str, err: BaseException, backup: dict | None,
                    backup_err: BaseException | None = None) -> None:
    """
    Records that `primary`'s provider refuses the account (dashboard banner) and
    mails the user once per cooldown. Uses its own session so the caller's
    unfinished work is not committed with it. Never raises.
    """
    provider, label = primary["provider"], primary["label"]
    session = SessionLocal()
    try:
        state = ai_outages(session)
        entry = state.get(provider) or {"since": datetime.now(timezone.utc).isoformat()}
        if provider not in state:
            logger.error(f"[AI] {label} refuses the account ({UNUSABLE_REASONS[reason]}): {err}")
        entry.update(reason=reason, message=redact_secrets(str(err))[:300],
                     backup=backup["label"] if backup and backup_err is None else None)
        state[provider] = entry
        _store_outages(session, state)

        if backup and backup_err is None:
            now_what = (f"Sementara itu caption, poster, dan balasan komentar dibuat dengan {backup['label']} "
                        f"(cadangan otomatis), jadi jadwal posting tetap berjalan. Postingan cadangan "
                        f"ditandai \"Cadangan {backup['label']}\" di Riwayat.")
        elif backup:
            now_what = (f"Cadangan {backup['label']} juga gagal: {backup_err}\n"
                        "Jadwal posting dilewati sampai salah satunya bisa dipakai lagi.")
        else:
            other = PROVIDER_LABELS[_OTHER_PROVIDER[provider]]
            now_what = ("Tidak ada cadangan: aktifkan \"Cadangan otomatis ke penyedia lain\" dan isi kunci "
                        f"{other} di tab Pengaturan. Sampai itu, jadwal posting dilewati.")
        subject = (f"Kredit {label} habis — isi ulang" if reason == "credit"
                   else f"Kunci API {label} ditolak")
        notify(session, f"ai-unusable:{provider}", subject,
               f"{label} menolak permintaan karena {UNUSABLE_REASONS[reason]}.\n"
               f"Pesan dari {label}: {err}\n\n{now_what}\n\n{_TOP_UP_HINT[provider]} "
               f"Setelah itu aplikasi otomatis kembali memakai {label}; pengaturan tidak perlu diubah.")
    except Exception:
        logger.exception("[AI] Could not record the provider problem")
    finally:
        session.close()


def clear_unusable(db: Session, provider: str) -> None:
    """Forgets a recorded refusal once `provider` worked again. Never raises."""
    if provider not in ai_outages(db):
        return
    session = SessionLocal()
    try:
        state = ai_outages(session)
        if state.pop(provider, None) is not None:
            _store_outages(session, state)
            logger.info(f"[AI] {PROVIDER_LABELS.get(provider, provider)} works again; fallback no longer needed.")
    except Exception:
        logger.exception("[AI] Could not clear the provider problem")
    finally:
        session.close()


def complete_json(provider: str, api_key: str, model: str, system: str, user: str,
                  temperature: float, reasoning: str | None = None,
                  images: list | None = None) -> str:
    """
    Asks the chosen text model for a JSON answer and returns the raw text.
    `reasoning` ('low'/'medium'/'high') limits the model's thinking tokens.
    `images` is an optional list of (bytes, mime type) the model looks at too.
    """
    if provider == "openai":
        return openai_client.complete_json(api_key, model, system, user, temperature, reasoning,
                                           images=images)

    if not api_key:
        raise ValueError("Gemini API Key belum diisi. Silakan isi di tab Pengaturan UI.")
    # Keep the Client referenced for the whole call: google-genai closes its HTTP
    # session in Client.__del__, so an inline genai.Client(...).models... would be
    # garbage-collected mid-call ("Cannot send a request, as the client has been closed").
    client = genai.Client(api_key=api_key,
                          http_options=types.HttpOptions(timeout=GEMINI_TEXT_TIMEOUT_MS))

    contents = ([user] + [types.Part.from_bytes(data=data, mime_type=mime) for data, mime in images]
                if images else user)

    def ask(thinking):
        return client.models.generate_content(
            model=model,
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=system,
                response_mime_type="application/json",
                temperature=temperature,
                thinking_config=thinking,
            ),
        )

    thinking = types.ThinkingConfig(thinking_level=reasoning.upper()) if reasoning else None
    try:
        response = ask(thinking)
    except Exception as e:
        # Older models (2.5 and earlier) use a token budget instead of levels.
        if thinking is None or "think" not in str(e).lower():
            raise
        logger.info(f"Gemini model '{model}' rejected thinking_level; retrying without it.")
        response = ask(None)
    return (response.text or "").strip()
