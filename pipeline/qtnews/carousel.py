"""Карусель для Instagram: новость делится на слайды.

1-й слайд — обложка (фото, рубрика, заголовок; та же картинка, что у обычного поста),
2…N — главные факты по одному на слайд (заголовок + 1–3 предложения),
последний — «Толығырақ — techtalq.kz» и призыв подписаться.
Тексты слайдов пишет ИИ и сохраняет в статье (поле carousel), картинки рисует сайт: /ig/<slug>/<n>.
"""
from __future__ import annotations

import logging
import time
from typing import Any

from .llm import LLM, LLMError, complete_json

log = logging.getLogger(__name__)

SLIDES_SYSTEM = """Сен — қазақ тіліндегі IT-жаңалықтар порталының SMM-редакторысың. Жаңалықты Instagram каруселіне бөлесің.
Тек мақаладағы фактілер, ойдан қоспа. Әр слайд — бір ой. Қарапайым, тартымды, қысқа қазақ тілінде жаз.
Компания әрекетін иесіне таңба; айыптауларды «...айтуынша», «арызға сәйкес» деп бер."""

SLIDES_PROMPT = """Мақала: «{title}»
Анонс: {excerpt}
Мәтін:
{body}

3–5 слайд жаса (мақаланың көлеміне қарай). Әр слайд:
- "title": 2–6 сөз, мәнін ашатын тақырып (мыс.: «Не болды?», «Неге маңызды?», «Сандар», «Әрі қарай не?»);
- "text": 1–3 қысқа сөйлем, барлығы 220 таңбадан аспасын. Сандарды цифрмен жаз.
Соңғы слайд — оқырманға сұрақ немесе қорытынды ой (пікір жазуға шақыратындай).
Сондай-ақ "hook" — мұқабаға (1-бет) арналған ХУК: 5–12 сөз, ленттағы адамды тоқтатып, карусельді парақтатуға
мәжбүр ететін қысқа, тартымды, таңғалдыратын сөйлем немесе сұрақ. Жаңалықтың ең қызық тұсын ұста, оқырманның
өміріне байланыстыр. Тек мақаладағы фактілерді қолдан: мақалада жоқ мерзім, сан, уәде қоспа, өтірік кликбейт
болмасын. Тақырыпты қайталама. Тәсілдер: оқырманға тікелей сұрақ («сіз...?»), күтпеген факт, «неге/қалай» деген
жұмбақ, оқырманға пайдасы немесе қаупі.
JSON: {{"hook": "...", "slides": [{{"title": "...", "text": "..."}}]}}"""

MAX_SLIDES = 5


def _lexical_text(node: Any, limit: int = 3000) -> str:
    from .reels import lexical_text  # общий разбор текста статьи
    return lexical_text(node, limit)


def make_slides(llm: LLM, model: str, article: dict) -> list[dict]:
    data: Any = None
    for attempt in range(3):  # Gemini иногда отвечает 503 — повторяем
        try:
            data = complete_json(llm, model=model, system=SLIDES_SYSTEM, max_tokens=1500, temperature=0.4,
                                 prompt=SLIDES_PROMPT.format(title=article.get("title", ""),
                                                             excerpt=article.get("excerpt", ""),
                                                             body=_lexical_text(article.get("content"))))
            break
        except LLMError as exc:
            log.warning("Карусель: ИИ не ответил (%d): %s", attempt + 1, exc)
            time.sleep(4 * (attempt + 1))
    if isinstance(data, list):
        data = {"slides": data}
    hook = str((data or {}).get("hook") or "").strip()[:110]
    slides = []
    for s in (data or {}).get("slides") or []:
        if not isinstance(s, dict):
            continue
        title, text = str(s.get("title") or "").strip(), str(s.get("text") or "").strip()
        if title and text:
            slides.append({"title": title[:60], "text": text[:260]})
    return {"hook": hook, "slides": slides[:MAX_SLIDES]}


def ensure_slides(cms: Any, llm: LLM, model: str, article: dict) -> list[dict]:
    """Слайды из статьи; если их ещё нет — написать и сохранить в статье."""
    saved = article.get("carousel") if isinstance(article.get("carousel"), dict) else None
    if saved and saved.get("slides") and saved.get("hook"):
        return saved["slides"]
    made = make_slides(llm, model, article)
    if made["slides"]:
        cms.update_article(article["id"], {"carousel": made})
    return made["slides"]


def slide_urls(site_url: str, slug: str, n_content: int, version: str = "") -> list[str]:
    """Обложка + слайды с фактами + финальный слайд. version — сбрасывает кэш картинок после правки текста."""
    v = f"?v={version}" if version else ""
    base = f"{site_url}/ig/{slug}"
    cover = f"{base}?hook=1" + (f"&v={version}" if version else "")  # обложка с хуком вместо заголовка
    return [cover] + [f"{base}/{i}{v}" for i in range(1, n_content + 2)]


def preview_carousel(cfg: Any, cms: Any, llm: LLM, payload: dict, tg: Any = None) -> dict:
    """Собрать карусель для статьи (или свежей опубликованной) и прислать в Telegram на проверку —
    тем же людям, что получают рилсы (настройка «Присылать готовые рилсы в Telegram»)."""
    import re
    from datetime import datetime, timedelta, timezone

    from .social import build_caption
    from .telegram import TelegramClient

    if payload.get("article_id"):
        article = cms.article(payload["article_id"])
    else:
        recent = cms.published_since((datetime.now(timezone.utc) - timedelta(days=3)).isoformat())
        recent = [a for a in recent if a.get("coverImage")] or recent
        if not recent:
            return {"error": "нет опубликованных статей"}
        article = recent[-1]
    if payload.get("regenerate"):
        article["carousel"] = None
    slides = ensure_slides(cms, llm, cfg.writer_model, article)
    if not slides:
        return {"error": "ИИ не написал слайды"}
    article = cms.article(article["id"])  # свежий updatedAt — новые картинки, а не из кэша
    from .social import _version
    urls = slide_urls(cfg.site_url, article["slug"], len(slides), _version(article))
    token = (cms.telegram_settings().get("botToken") or "").strip()
    chats = [str(payload["chat"])] if payload.get("chat") else \
        [c for c in re.split(r"[\s,;]+", cms.reels_settings().get("reviewChatId") or "") if c]
    if payload.get("dry_run"):  # только собрать слайды, без отправки
        return {"article": article["id"], "slides": slides, "urls": urls}
    if not token or not chats:
        return {"error": "нет бота или получателей", "urls": urls}
    tg = tg or TelegramClient(token, cfg.user_agent, timeout=120)
    caption = build_caption(article, cfg.site_url, cms.instagram_settings().get("hashtags") or "")
    sent, errors = [], []
    for chat in chats:
        try:
            media = [{"type": "photo", "media": u} for u in urls]
            media[0]["caption"] = f"🖼 Карусель для Instagram ({len(urls)} слайдов)\n{article.get('title', '')}"[:1000]
            tg._call("sendMediaGroup", chat_id=chat, media=media)
            tg._call("sendMessage", chat_id=chat, text=caption, disable_web_page_preview=True)
            sent.append(chat)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{chat}: {exc}")
    return {"article": article["id"], "slides": slides, "urls": urls, "sent": sent, "errors": errors}
