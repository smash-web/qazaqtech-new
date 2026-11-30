from datetime import datetime, timedelta, timezone

import pytest

from qtnews.config import Config
from qtnews.db import Database
from qtnews.social import AI_NOTE, CAPTION_LIMIT, InstagramError, build_caption, image_url, post_to_instagram

NOW = datetime(2026, 11, 18, 10, 0, tzinfo=timezone.utc)
SITE = "https://techtalq.kz"


def art(i, **kw):
    a = {"id": i, "slug": f"news-{i}", "title": f"Жаңалық {i}", "excerpt": "Қысқа анонс.",
         "updatedAt": "2026-11-18T09:00:00.000Z", "category": {"slug": "ai", "name": "ЖИ"},
         "sources": [{"name": "Reuters"}, {"name": "Reuters"}, {"name": "The Verge"}]}
    a.update(kw)
    return a


class FakeCMS:
    def __init__(self, settings, articles):
        self.settings, self.articles, self.updates = settings, articles, []

    def instagram_settings(self):
        return dict(self.settings)

    def update_instagram_settings(self, data):
        self.updates.append(data)
        self.settings.update(data)

    def published_since(self, since_iso, limit=50):
        return list(self.articles)


class FakeIG:
    def __init__(self, fail_on=None):
        self.posts, self.fail_on = [], fail_on

    def create_image(self, ig_id, token, url, caption):
        if self.fail_on == "create":
            raise InstagramError("bad image")
        self.posts.append((url, caption))
        return "c1"

    def wait_ready(self, container, token, timeout=60):
        return None

    def publish(self, ig_id, token, container):
        return f"m{len(self.posts)}"

    def permalink(self, media_id, token):
        return f"https://instagram.com/p/{media_id}"


def settings(**kw):
    s = {"enabled": True, "accessToken": "tok", "igUserId": "17841", "dailyLimit": 20, "lookbackHours": 6,
         "hashtags": "#TechTalQ #технология", "tokenUpdatedAt": (NOW - timedelta(days=1)).isoformat()}
    s.update(kw)
    return s


@pytest.fixture
def db():
    d = Database("sqlite:///:memory:")
    d.init_schema()
    return d


def test_caption_has_title_link_sources_ai_note_and_tags():
    c = build_caption(art(1), SITE, "#TechTalQ #ai")
    assert c.startswith("Жаңалық 1\n\nҚысқа анонс.")
    assert "techtalq.kz сайтында" in c
    assert "Дереккөз: Reuters, The Verge" in c
    assert AI_NOTE in c
    assert "#TechTalQ" in c and "#ЖасандыИнтеллект" in c
    assert c.lower().count("#ai") == 1  # дубль хештега убран


def test_caption_fits_instagram_limit():
    c = build_caption(art(1, excerpt="сөз " * 2000), SITE)
    assert len(c) <= CAPTION_LIMIT and AI_NOTE in c


def test_image_url_is_versioned():
    assert image_url(art(7), SITE).startswith("https://techtalq.kz/ig/news-7?v=")


def test_posts_one_per_run_and_skips_already_posted(db):
    cms, ig = FakeCMS(settings(), [art(1), art(2)]), FakeIG()
    s1 = post_to_instagram(Config(), db, cms, ig, now=NOW)
    s2 = post_to_instagram(Config(), db, cms, ig, now=NOW + timedelta(minutes=30))
    s3 = post_to_instagram(Config(), db, cms, ig, now=NOW + timedelta(minutes=60))
    assert (s1["article"], s2["article"]) == (1, 2)
    assert s3["posted"] == 0
    assert [u for u, _ in ig.posts] == [image_url(art(1), "https://techtalq.kz"), image_url(art(2), "https://techtalq.kz")]
    assert db.social_get(1, "instagram")["permalink"] == "https://instagram.com/p/m1"


def test_disabled_or_not_connected(db):
    assert post_to_instagram(Config(), db, FakeCMS(settings(enabled=False), [art(1)]), FakeIG(), now=NOW)["skipped"] == "disabled"
    assert post_to_instagram(Config(), db, FakeCMS(settings(accessToken=""), [art(1)]), FakeIG(), now=NOW)["skipped"] == "not connected"


def test_daily_limit(db):
    cms, ig = FakeCMS(settings(dailyLimit=1), [art(1), art(2)]), FakeIG()
    post_to_instagram(Config(), db, cms, ig, now=NOW)
    assert post_to_instagram(Config(), db, cms, ig, now=NOW + timedelta(minutes=30))["skipped"] == "daily limit"


def test_failure_is_retried_then_given_up(db):
    cms, ig = FakeCMS(settings(), [art(1)]), FakeIG(fail_on="create")
    for k in range(4):
        post_to_instagram(Config(), db, cms, ig, now=NOW + timedelta(minutes=30 * k))
    assert db.social_get(1, "instagram")["attempts"] == 3
    assert "bad image" in cms.settings["lastError"]


def test_warns_before_token_expiry_and_keeps_posting(db):
    cms = FakeCMS(settings(tokenExpiresAt=(NOW + timedelta(days=3)).isoformat()), [art(1)])
    stats = post_to_instagram(Config(), db, cms, FakeIG(), now=NOW)
    assert "token_expires" in stats and stats["posted"] == 1
    assert cms.updates[0]["lastError"].startswith("Доступ к Instagram истекает")


def test_never_expiring_token_has_no_warning(db):
    cms = FakeCMS(settings(tokenExpiresAt=None), [art(1)])
    stats = post_to_instagram(Config(), db, cms, FakeIG(), now=NOW)
    assert "token_expires" not in stats


def test_manual_mode_posts_only_editor_requests():
    from datetime import datetime, timezone
    from qtnews.social import share_candidates

    class CMS:
        def share_requests(self, field):
            return [{"id": 7, field: "2026-11-28T10:00:00Z"}, {"id": 8, field: "2026-11-28T10:05:00Z"}]
        def published_since(self, since):
            raise AssertionError("в ручном режиме автоочередь не используется")

    class DB:
        def social_get(self, aid, net):
            return {"status": "posted", "attempts": 1, "updated_at": "2026-11-28T10:10:00Z"} if aid == 7 else None
    got = share_candidates(CMS(), DB(), {"mode": "manual"}, "instagram", "instagramRequestedAt",
                           datetime(2026, 11, 28, 11, tzinfo=timezone.utc), 2)
    assert [a["id"] for a in got] == [8]


def test_carousel_urls_and_slides():
    from qtnews.carousel import make_slides, slide_urls

    class L:
        def complete(self, **kw):
            return '{"hook": "Mac-ыңыз өзгереді", "slides": [{"title": "Не болды?", "text": "Факт."}, {"title": "", "text": "x"}, {"title": "Сұрақ", "text": "Сіз қалай ойлайсыз?"}]}'
    made = make_slides(L(), "m", {"title": "T", "excerpt": "", "content": None})
    assert [s["title"] for s in made["slides"]] == ["Не болды?", "Сұрақ"] and made["hook"] == "Mac-ыңыз өзгереді"
    assert slide_urls("https://x.kz", "abc", 2, "v1") == [
        "https://x.kz/ig/abc?hook=1&v=v1", "https://x.kz/ig/abc/1?v=v1", "https://x.kz/ig/abc/2?v=v1", "https://x.kz/ig/abc/3?v=v1"]


def test_sozdik_explain_and_urls():
    from qtnews.sozdik import caption_for, explain, slide_urls

    class L:
        def complete(self, **kw):
            assert "нейрондық желі" in kw["prompt"]
            return ('{"hook": "Телефоныңыз сізді неге бірден таниды?", "what": "Ми сияқты үйренетін бағдарлама.",'
                    '"example": "Бет тану.", "fact": "Мысалдардан үйренеді.", "caption": "Нейрондық желі деген не?"}')
    c = explain(L(), "m", {"term": "neural network", "kk": "нейрондық желі"})
    assert c["hook"] and c["v"] == 2
    assert slide_urls("https://x.kz", 7, version="v") == ["https://x.kz/ig/sozdik/7/0?v=v", "https://x.kz/ig/sozdik/7/1?v=v"]
    assert caption_for({"term": "neural network", "kk": "нейрондық желі"}, c, "https://x.kz").startswith("IT сөздік")


def test_held_article_freshness():
    from datetime import datetime, timezone
    from qtnews.main import _fresh_enough
    now = datetime(2026, 11, 29, 12, tzinfo=timezone.utc)
    assert _fresh_enough("2026-11-29T01:00:00.000Z", now)
    assert not _fresh_enough("2026-11-27T10:00:00.000Z", now)
    assert not _fresh_enough(None, now)


def test_instagram_publish_recovers_when_meta_errors_but_posts():
    from qtnews.social import InstagramClient, InstagramError
    calls = []

    class C(InstagramClient):
        def _call(self, method, path, token, **params):
            calls.append((method, path))
            if path.endswith("media_publish"):
                raise InstagramError("Произошла внутренняя ошибка сервера")
            if path == "c1":
                return {"status_code": "PUBLISHED"}
            if path.endswith("/media"):
                return {"data": [{"id": "m42"}]}
            return {}

    c = C("ua")
    assert c.publish("ig", "t", "c1", pause=0) == "m42"
    assert sum(1 for m, p in calls if p.endswith("media_publish")) == 1  # второй раз не публикуем
