"""Рубрика «IT сөздік» в Instagram: один IT-термин в день, автоматически.

Термины — из глоссария (тот же, по которому ИИ переводит статьи). ИИ пишет простое объяснение
на казахском (3 слайда), сайт рисует карусель (/ig/sozdik/<id>/<n>), пост уходит в Instagram.
Когда термины закончатся, ИИ добавит в глоссарий новые — популярные и полезные читателю.
Новости при этом публикуются только по кнопке редактора — эта рубрика от них не зависит.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from .llm import LLM, LLMError, complete_json

log = logging.getLogger(__name__)

NETWORK = "ig_sozdik"

EXPLAIN_SYSTEM = """Сен — қазақ тіліндегі IT-порталдың редакторысың. Күн сайын Instagram-да «IT сөздік» айдарында бір терминді
қарапайым тілмен түсіндіресің: техникадан алыс адам да түсінетіндей, бірақ дәл. Ойдан факт қоспа, асыра айтпа
(«миллион есе», «секундта» сияқты дәлелсіз сөздер жазба) — тексерілген, жалпыға белгілі нәрселерді ғана айт."""

EXPLAIN_PROMPT = """Термин: {kk} (ағылшынша: {en}).
{note}
Instagram үшін 2 беттік карусель жаз.
1-бет — ХУК: оқырманды тоқтатып, келесі бетке парақтатуға мәжбүр ететін қысқа, креативті, таңғалдыратын сөйлем
немесе сұрақ (5–12 сөз). Терминнің өзін хукта атама — ол 2-бетте ашылады. Күнделікті өмірге байланыстыр
(смартфон, банк, TikTok, такси, сабақ...). Мысалдар: «Телефоныңыз сіздің бетіңізді неге бірден таниды?»,
«Сіз күн сайын онымен сөйлесесіз, бірақ атын білмейсіз».
2-бет — түсіндірме:
- "what": 1–2 сөйлем, қарапайым анықтама (180 таңбадан аспасын);
- "example": 1 сөйлем, күнделікті өмірден нақты мысал (140 таңбадан аспасын);
- "fact": 1 қысқа қызық дерек немесе есте сақтауға кеңес (110 таңбадан аспасын).
"caption": Instagram жазбасына 2–3 сөйлем, соңында оқырманға сұрақ.
JSON: {{"hook": "...", "what": "...", "example": "...", "fact": "...", "caption": "..."}}"""

NEW_TERMS_PROMPT = """Қазақ тіліндегі IT-порталдың «IT сөздік» айдарына 10 жаңа термин ұсын: кең оқырманға пайдалы, қазір жиі айтылатын
(ЖИ, киберқауіпсіздік, бағдарламалау, гаджеттер, интернет). Мына терминдер бұрыннан бар, қайталама: {existing}.
JSON: {{"terms": [{{"term": "ағылшынша атауы", "kk": "қазақша баламасы"}}]}}"""

HASHTAGS = "#ITсөздік #TechTalQ #технология #IT #қазақша #жасандыинтеллект"


def _llm_json(llm: LLM, model: str, **kw: Any) -> Any:
    for attempt in range(3):  # Gemini иногда отвечает 503 — повторяем
        try:
            return complete_json(llm, model=model, **kw)
        except LLMError as exc:
            log.warning("IT сөздік: ИИ не ответил (%d): %s", attempt + 1, exc)
            time.sleep(4 * (attempt + 1))
    return None


def explain(llm: LLM, model: str, term: dict) -> dict | None:
    data = _llm_json(llm, model, system=EXPLAIN_SYSTEM, max_tokens=1200, temperature=0.8,
                     prompt=EXPLAIN_PROMPT.format(kk=term.get("kk") or term["term"], en=term["term"],
                                                  note=f"Ескертпе: {term['note']}" if term.get("note") else ""))
    if not isinstance(data, dict):
        return None
    out = {k: str(data.get(k) or "").strip() for k in ("hook", "what", "example", "fact", "caption")}
    if not out["hook"] or not out["what"]:
        return None
    for k, n in (("hook", 110), ("what", 220), ("example", 170), ("fact", 140), ("caption", 900)):
        out[k] = out[k][:n]
    out["v"] = 2  # формат: 2 слайда на белом фоне
    return out


def _fresh(content: Any) -> bool:
    return isinstance(content, dict) and content.get("v") == 2 and bool(content.get("hook"))


def add_new_terms(cms: Any, llm: LLM, model: str, existing: list[dict]) -> int:
    names = ", ".join(t["term"] for t in existing)[:3000]
    data = _llm_json(llm, model, system=EXPLAIN_SYSTEM, max_tokens=1000, temperature=0.6,
                     prompt=NEW_TERMS_PROMPT.format(existing=names))
    have = {t["term"].strip().lower() for t in existing}
    added = 0
    for t in (data or {}).get("terms") or []:
        term, kk = str(t.get("term") or "").strip(), str(t.get("kk") or "").strip()
        if term and kk and term.lower() not in have:
            try:
                cms._req("POST", "/glossary", json={"term": term, "kk": kk})
                have.add(term.lower())
                added += 1
            except Exception as exc:  # noqa: BLE001
                log.warning("IT сөздік: термин %s не добавлен: %s", term, exc)
    return added


def caption_for(term: dict, content: dict, site_url: str) -> str:
    kk = (term.get("kk") or term["term"]).strip()
    head = f"IT сөздік 📘 {kk} ({term['term']})"
    body = content.get("caption") or content.get("what", "")
    return (f"{head}\n\n{body}\n\nКүн сайын — бір жаңа IT термин. Сақтап қойыңыз да, достарыңызбен бөлісіңіз!\n"
            f"Жаңалықтар: {site_url.replace('https://', '')}\n\n{HASHTAGS}")


def slide_urls(site_url: str, term_id: Any, n_content: int = 0, version: str = "") -> list[str]:
    """2 слайда: 0 — хук, 1 — объяснение."""
    return [f"{site_url}/ig/sozdik/{term_id}/{i}?v={version}" for i in (0, 1)]


def post_sozdik(cfg: Any, db: Any, cms: Any, llm: LLM, client: Any = None, now: datetime | None = None,
                force: bool = False, term_id: Any = None) -> dict:
    from .social import InstagramClient, InstagramError

    now = now or datetime.now(timezone.utc)
    s = cms.instagram_settings()
    if not force and (not s.get("enabled") or not s.get("dailySozdik", True)):
        return {"skip": "disabled"}
    token, ig_id = s.get("accessToken") or "", s.get("igUserId") or ""
    if not token or not ig_id:
        return {"skip": "not connected"}
    if not force and db.social_count_since(NETWORK, (now - timedelta(hours=20)).isoformat()) >= 1:
        return {"skip": "already today"}

    terms = [t for t in cms.glossary() if not t.get("doNotTranslate") and t.get("kk")]
    if term_id is not None:
        todo = [t for t in terms if str(t["id"]) == str(term_id)]
    else:
        todo = [t for t in terms if not t.get("sozdikPostedAt")
                and not (db.social_get(f"g{t['id']}", NETWORK) or {}).get("status") == "posted"]
        if not todo:
            added = add_new_terms(cms, llm, cfg.writer_model, cms.glossary())
            log.info("IT сөздік: термины закончились, добавлено новых: %d", added)
            todo = [t for t in cms.glossary() if not t.get("doNotTranslate") and t.get("kk") and not t.get("sozdikPostedAt")]
    if not todo:
        return {"skip": "no terms"}
    todo.sort(key=lambda t: int(t["id"]))  # по порядку добавления в глоссарий
    term = todo[0]
    content = term.get("sozdik") if _fresh(term.get("sozdik")) else None
    if not content:
        content = explain(llm, cfg.writer_model, term)
        if not content:
            return {"error": "ИИ не написал объяснение", "term": term["term"]}
        cms._req("PATCH", f"/glossary/{term['id']}", json={"sozdik": content})
    version = now.strftime("%Y%m%d%H%M")
    urls = slide_urls(cfg.site_url, term["id"], version=version)
    caption = caption_for(term, content, cfg.site_url)
    key = f"g{term['id']}"
    client = client or InstagramClient(cfg.user_agent)
    try:
        container = client.create_carousel(ig_id, token, urls, caption)
        client.wait_ready(container, token)
        db.social_save(key, NETWORK, "posting", attempt=True)
        media_id = client.publish(ig_id, token, container)
        link = client.permalink(media_id, token)
        db.social_save(key, NETWORK, "posted", media_id=media_id, permalink=link)
        cms._req("PATCH", f"/glossary/{term['id']}", json={"sozdikPostedAt": now.isoformat()})
        result = {"posted": term["term"], "permalink": link}
    except InstagramError as exc:
        db.social_save(key, NETWORK, "failed", error=str(exc)[:300], attempt=True)
        result = {"failed": term["term"], "error": str(exc)[:300]}
    db.log_run("sozdik", result)
    return result


def preview_sozdik(cfg: Any, db: Any, cms: Any, llm: LLM, payload: dict) -> dict:
    """Следующий термин рубрики → карусель в Telegram на проверку (без публикации в Instagram)."""
    import re

    from .telegram import TelegramClient

    terms = [t for t in cms.glossary() if not t.get("doNotTranslate") and t.get("kk") and not t.get("sozdikPostedAt")]
    if payload.get("term_id"):
        terms = [t for t in cms.glossary() if str(t["id"]) == str(payload["term_id"])]
    if not terms:
        return {"error": "нет терминов"}
    terms.sort(key=lambda t: int(t["id"]))
    term = terms[0]
    content = None if payload.get("regenerate") else (term.get("sozdik") if _fresh(term.get("sozdik")) else None)
    if not content:
        content = explain(llm, cfg.writer_model, term)
        if not content:
            return {"error": "ИИ не написал объяснение"}
        cms._req("PATCH", f"/glossary/{term['id']}", json={"sozdik": content})
    urls = slide_urls(cfg.site_url, term["id"], version=datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S"))
    caption = caption_for(term, content, cfg.site_url)
    if payload.get("dry_run"):
        return {"term": term["term"], "content": content, "urls": urls}
    token = (cms.telegram_settings().get("botToken") or "").strip()
    chats = [str(payload["chat"])] if payload.get("chat") else \
        [c for c in re.split(r"[\s,;]+", cms.reels_settings().get("reviewChatId") or "") if c]
    tg = TelegramClient(token, cfg.user_agent, timeout=120)
    media = [{"type": "photo", "media": u} for u in urls]
    media[0]["caption"] = f"📘 IT сөздік — үлгі: {term.get('kk')} ({term['term']})"
    sent = []
    for chat in chats:
        tg._call("sendMediaGroup", chat_id=chat, media=media)
        tg._call("sendMessage", chat_id=chat, text=caption, disable_web_page_preview=True)
        sent.append(chat)
    return {"term": term["term"], "urls": urls, "sent": sent}
