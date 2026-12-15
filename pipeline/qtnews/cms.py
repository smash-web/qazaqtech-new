"""Клиент REST API Payload CMS: настройки редакции, источники, глоссарий, публикация статей."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

import requests

log = logging.getLogger(__name__)


class CMSError(RuntimeError):
    pass


@dataclass
class EditorialSettings:
    auto_publish: bool = False
    daily_quota: int = 18
    review_quota: int = 0  # сколько статей в день дополнительно готовить на модерацию редактору
    min_score: float = 5.5
    publish_from_hour: int = 7
    publish_to_hour: int = 23
    style_guide: str = ""
    selection_guidance: str = ""
    pipeline_enabled: bool = True


class CMSClient:
    def __init__(self, base_url: str, api_key: str, user_collection: str = "users", timeout: int = 30):
        if not api_key:
            raise CMSError("CMS_API_KEY не задан")
        self.base = base_url.rstrip("/") + "/api"
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update({
            "Authorization": f"{user_collection} API-Key {api_key}",
            "Content-Type": "application/json",
        })

    def _req(self, method: str, path: str, **kw: Any) -> Any:
        resp = self.session.request(method, self.base + path, timeout=self.timeout, **kw)
        if resp.status_code >= 400:
            raise CMSError(f"CMS {method} {path} → {resp.status_code}: {resp.text[:400]}")
        return resp.json()

    def _all(self, collection: str, where: dict[str, str] | None = None) -> list[dict]:
        docs: list[dict] = []
        page = 1
        while True:
            params = {"limit": 200, "page": page, "depth": 0, **(where or {})}
            data = self._req("GET", f"/{collection}", params=params)
            docs.extend(data.get("docs", []))
            if not data.get("hasNextPage"):
                return docs
            page += 1

    # --- справочники ------------------------------------------------------------
    def settings(self) -> EditorialSettings:
        g = self._req("GET", "/globals/pipeline-settings", params={"depth": 0})
        return EditorialSettings(
            auto_publish=bool(g.get("autoPublish", False)),
            daily_quota=int(g.get("dailyQuota") or 18),
            review_quota=int(g.get("reviewQuota") or 0),
            min_score=float(g.get("minScore") or 5.5),
            publish_from_hour=int(g.get("publishFromHour") if g.get("publishFromHour") is not None else 7),
            publish_to_hour=int(g.get("publishToHour") or 23),
            style_guide=g.get("styleGuide") or "",
            selection_guidance=g.get("selectionGuidance") or "",
            pipeline_enabled=bool(g.get("pipelineEnabled", True)),
        )

    def sources(self) -> list[dict]:
        return self._all("sources", {"where[active][equals]": "true"})

    def glossary(self) -> list[dict]:
        return self._all("glossary")

    def categories(self) -> list[dict]:
        return self._all("categories")

    # --- статьи -------------------------------------------------------------------
    def find_article_by_story(self, story_id: int) -> dict | None:
        data = self._req("GET", "/articles", params={
            "where[pipelineStoryId][equals]": str(story_id), "limit": 1, "depth": 0})
        docs = data.get("docs", [])
        return docs[0] if docs else None

    def slug_exists(self, slug: str) -> bool:
        data = self._req("GET", "/articles", params={"where[slug][equals]": slug, "limit": 1, "depth": 0})
        return bool(data.get("docs"))

    def create_article(self, payload: dict) -> dict:
        data = self._req("POST", "/articles", json=payload)
        return data.get("doc", data)

    def update_article(self, article_id: int | str, payload: dict) -> dict:
        data = self._req("PATCH", f"/articles/{article_id}", json=payload)
        return data.get("doc", data)

    def articles_without_cover(self, limit: int = 10) -> list[dict]:
        """Опубликованные статьи и статьи, отложенные из-за отсутствия фото."""
        data = self._req("GET", "/articles", params={
            "where[coverImage][exists]": "false", "where[status][in]": "published,review",
            "sort": "-createdAt", "limit": limit, "depth": 1})
        return data.get("docs", [])

    # --- медиа --------------------------------------------------------------------
    def used_image_pages(self) -> set[str]:
        """Страницы Commons, чьи фото уже есть в медиатеке (из подписи), — чтобы не повторяться."""
        pages: set[str] = set()
        for m in self._all("media"):
            credit = m.get("credit") or ""
            if "commons.wikimedia.org" in credit:
                pages.add(credit.rsplit(" — ", 1)[-1].strip())
        return pages

    def upload_media(self, content: bytes, filename: str, mime: str, alt: str, credit: str) -> dict:
        import json as _json

        resp = requests.post(
            self.base + "/media",
            headers={"Authorization": self.session.headers["Authorization"]},
            files={"file": (filename, content, mime)},
            data={"_payload": _json.dumps({"alt": alt[:200], "credit": credit[:500]}, ensure_ascii=False)},
            timeout=max(self.timeout, 60),
        )
        if resp.status_code >= 400:
            raise CMSError(f"CMS POST /media → {resp.status_code}: {resp.text[:400]}")
        data = resp.json()
        return data.get("doc", data)

    def create_external_media(self, url: str, width: int, height: int, mime: str, alt: str, credit: str) -> dict:
        """Медиа без файла: фото показывается по внешней ссылке (временный режим без Vercel Blob)."""
        data = self._req("POST", "/media", json={
            "alt": alt[:200], "credit": credit[:500], "externalUrl": url,
            "width": width or None, "height": height or None, "mimeType": mime or None,
            "filename": url.rsplit("/", 1)[-1][:200]})
        return data.get("doc", data)

    def media_without_external(self, limit: int = 100) -> list[dict]:
        data = self._req("GET", "/media", params={
            "where[externalUrl][exists]": "false", "limit": limit, "depth": 0, "sort": "-createdAt"})
        return data.get("docs", [])

    def set_media_external(self, media_id: Any, url: str, width: int, height: int) -> None:
        self._req("PATCH", f"/media/{media_id}", json={"externalUrl": url, "width": width or None,
                                                         "height": height or None})

    # --- обучение на правках редакции ----------------------------------------------
    def unanalyzed_edits(self, before: str, limit: int = 5) -> list[dict]:
        data = self._req("GET", "/article-edits", params={
            "where[analyzedAt][exists]": "false", "where[updatedAt][less_than]": before,
            "sort": "updatedAt", "limit": limit, "depth": 0})
        return data.get("docs", [])

    def update_edit(self, edit_id: Any, data: dict) -> None:
        self._req("PATCH", f"/article-edits/{edit_id}", json=data)

    def ai_style(self) -> dict:
        return self._req("GET", "/globals/ai-style", params={"depth": 0})

    def update_ai_style(self, data: dict) -> None:
        self._req("POST", "/globals/ai-style", json=data)

    def recent_analyzed_edits(self, limit: int = 8) -> list[dict]:
        data = self._req("GET", "/article-edits", params={
            "where[analyzedAt][exists]": "true", "sort": "-updatedAt", "limit": limit, "depth": 0})
        return data.get("docs", [])

    def ai_rules(self) -> list[dict]:
        return self._all("ai-rules")

    def create_ai_rule(self, data: dict) -> dict:
        res = self._req("POST", "/ai-rules", json=data)
        return res.get("doc", res)

    def update_ai_rule(self, rule_id: Any, data: dict) -> None:
        self._req("PATCH", f"/ai-rules/{rule_id}", json=data)

    # --- Instagram ----------------------------------------------------------------
    def instagram_settings(self) -> dict:
        return self._req("GET", "/globals/instagram-settings", params={"depth": 0})

    def update_instagram_settings(self, data: dict) -> None:
        self._req("POST", "/globals/instagram-settings", json=data)

    def published_since(self, since_iso: str, limit: int = 50) -> list[dict]:
        """Опубликованные статьи новее since_iso, от старых к новым (с рубрикой)."""
        data = self._req("GET", "/articles", params={
            "where[status][equals]": "published", "where[publishedAt][greater_than]": since_iso,
            "sort": "publishedAt", "limit": limit, "depth": 1})
        return data.get("docs", [])

    # --- TikTok -------------------------------------------------------------------
    def tiktok_settings(self) -> dict:
        return self._req("GET", "/globals/tiktok-settings", params={"depth": 0})

    def update_tiktok_settings(self, data: dict) -> None:
        self._req("POST", "/globals/tiktok-settings", json=data)

    def telegram_settings(self) -> dict:
        return self._req("GET", "/globals/telegram-settings", params={"depth": 0})

    def update_telegram_settings(self, data: dict) -> None:
        self._req("POST", "/globals/telegram-settings", json=data)

    # --- Рилсы ----------------------------------------------------------------------
    def reels_settings(self) -> dict:
        return self._req("GET", "/globals/reels-settings", params={"depth": 0})

    def update_reels_settings(self, data: dict) -> None:
        self._req("POST", "/globals/reels-settings", json=data)

    def share_requests(self, field: str, limit: int = 100) -> list[dict]:
        """Опубликованные статьи, которые редактор отправил в соцсеть кнопкой (поле *RequestedAt), свежие заявки первыми.

        Отметка заявки после отправки остаётся, поэтому берём последние заявки: раньше (20 самых старых)
        уже отправленные статьи занимали всю выборку и новые заявки не уходили."""
        data = self._req("GET", "/articles", params={
            "where[status][equals]": "published", f"where[{field}][exists]": "true",
            "sort": f"-{field}", "limit": limit, "depth": 1})
        return [a for a in data.get("docs", []) if a.get(field)]

    def article(self, article_id: int | str) -> dict:
        return self._req("GET", f"/articles/{article_id}", params={"depth": 1})
