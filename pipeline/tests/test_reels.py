import json
from datetime import datetime, timedelta, timezone

import pytest

from qtnews.config import Config
from qtnews.db import Database
from qtnews.reels import (REEL, SUBSCRIBE, lexical_text, pick_article, prepare_reel, publish_reel, write_script)

NOW = datetime(2026, 11, 23, 10, 0, tzinfo=timezone.utc)
BODY = "Apple компаниясы сот ісін реттеу үшін екі жүз елу миллион доллар төлейді. " * 2


def art(i, score=5, cover=True, **kw):
    a = {"id": i, "slug": f"news-{i}", "title": f"Жаңалық {i}", "excerpt": "Анонс.", "importanceScore": score,
         "publishedAt": f"2026-11-23T0{i}:00:00.000Z", "category": {"name": "Ірі компаниялар", "slug": "big-tech"},
         "coverImage": {"url": "/api/media/file/p.jpg", "sizes": {"hero": {"url": "/api/media/file/p-hero.jpg"}}} if cover else None,
         "content": {"root": {"children": [{"type": "paragraph", "children": [{"type": "text", "text": "Бірінші абзац."}]},
                                          {"type": "paragraph", "children": [{"type": "text", "text": "Екінші абзац."}]}]}},
         "sources": [{"name": "Reuters"}]}
    a.update(kw)
    return a


class FakeLLM:
    def __init__(self, body=BODY, pick=None):
        self.body, self.pick = body, pick

    def complete(self, **kw):
        if "id=" in kw.get("prompt", ""):
            return json.dumps({"id": self.pick, "why": "қызық"})
        return json.dumps({"hook": "Apple сотқа екі жүз елу миллион доллар төлейді", "lead": "Siri кешіккені үшін",
                           "body": self.body, "question": "Сіз Siri-ді қолданасыз ба", "teaser": "Apple 250 млн доллар төлейді",
                           "subjects": ["Apple"], "broll": ["iphone in hand"]})


class FakeEleven:
    def __init__(self):
        self.calls = []

    def speak(self, text, voice, model, stability=0.5):
        self.calls.append((text, voice, model))
        return {"audio_base64": "QUJD", "alignment": {"characters": list(text), "character_start_times_seconds": [0] * len(text),
                                                     "character_end_times_seconds": [0.1] * len(text)}}


class FakeCMS:
    def __init__(self, settings, articles):
        self.settings, self.articles, self.updates = settings, articles, []

    def reels_settings(self):
        return dict(self.settings)

    def update_reels_settings(self, data):
        self.updates.append(data)
        self.settings.update(data)

    def published_since(self, since_iso, limit=50):
        return list(self.articles)

    def article(self, aid):
        return next(a for a in self.articles if a["id"] == aid)

    def instagram_settings(self):
        return {"accessToken": "tok", "igUserId": "17841"}

    def telegram_settings(self):
        return {"botToken": "1:a", "channel": "techtalq"}

    def tiktok_settings(self):
        return {}


def settings(**kw):
    s = {"enabled": True, "elevenlabsApiKey": "xi", "perDay": 3, "lookbackHours": 12, "presenter": "m",
         "model": "eleven_v3", "publishInstagram": True, "publishTelegram": True, "publishTikTok": False}
    s.update(kw)
    return s


@pytest.fixture
def db():
    d = Database("sqlite:///:memory:")
    d.init_schema()
    return d


def test_lexical_text():
    assert lexical_text(art(1)["content"]) == "Бірінші абзац.\nЕкінші абзац."


def test_script_hook_first_and_question_outro():
    s = write_script(FakeLLM(), "m", art(1))
    assert s["intro"] == "Apple сотқа екі жүз елу миллион доллар төлейді. Siri кешіккені үшін."
    assert s["outro"] == f"Сіз Siri-ді қолданасыз ба? {SUBSCRIBE}" and s["subjects"] == ["Apple"]
    assert s["teaser"] == "Apple сотқа екі жүз елу миллион доллар төлейді."


def test_pick_uses_ai_choice(db):
    cms = FakeCMS(settings(), [art(1, score=9), art(2, score=4), art(3, score=7)])
    assert pick_article(cms, db, cms.settings, NOW, FakeLLM(pick=2), "m")["id"] == 2
    assert pick_article(cms, db, cms.settings, NOW, FakeLLM(pick=99), "m")["id"] == 1


def test_pick_prefers_important_with_cover(db):
    cms = FakeCMS(settings(), [art(1, score=9, cover=False), art(2, score=4), art(3, score=7)])
    assert pick_article(cms, db, cms.settings, NOW)["id"] == 3


def test_prepare_returns_job_with_scene_boundaries(db):
    cms, el = FakeCMS(settings(), [art(1)]), FakeEleven()
    job = prepare_reel(Config(), db, cms, FakeLLM(), el, now=NOW)["job"]
    text = job["text"]
    assert text[job["intro_chars"]:].startswith("Эппл компаниясы")
    assert prepare_reel(Config(), db, FakeCMS(settings(enabled=False), [art(5)]), FakeLLM(), el, now=NOW, force=True)["job"]["article_id"] == 5
    assert text[job["outro_char"]:].startswith("Сіз Сири-ді") and text.endswith(SUBSCRIBE)
    assert text[job["headline_char"]:].startswith("Сири кешіккені")
    assert job["photo_url"] == "https://techtalq.kz/api/media/file/p-hero.jpg"
    assert job["date_label"] == "23 ҚАРАША" and el.calls[0][1] == "JBFqnCBsd6RMkjVDRZzb"
    assert db.social_get(1, REEL)["status"] == "rendering"
    # пока ролик собирается, ту же статью повторно не берём
    assert prepare_reel(Config(), db, cms, FakeLLM(), el, now=NOW + timedelta(minutes=5)) == {"skip": "no fresh articles"}


def test_prepare_skips(db):
    assert prepare_reel(Config(), db, FakeCMS(settings(enabled=False), [art(1)]), FakeLLM(), now=NOW)["skip"] == "disabled"
    assert prepare_reel(Config(), db, FakeCMS(settings(elevenlabsApiKey=""), [art(1)]), FakeLLM(), now=NOW)["skip"] == "no elevenlabs key"
    cms = FakeCMS(settings(), [art(1)])
    r = prepare_reel(Config(), db, cms, FakeLLM(body="қысқа"), FakeEleven(), now=NOW)
    assert r["skip"] == "error" and "неполный" in cms.settings["lastError"]


class FakeIG:
    def __init__(self):
        self.calls = []

    def _call(self, method, path, token, **params):
        self.calls.append((path, params))
        return {"id": "c1"}

    def create_reel_upload(self, ig_id, token, video, caption, **extra):
        self.calls.append(("upload", {"media_type": "REELS", "bytes": len(video), "caption": caption, **extra}))
        return "c1"

    def wait_ready(self, *a, **k):
        pass

    def publish(self, ig_id, token, container, tries=3):
        return "m1"

    def permalink(self, media_id, token):
        return "https://instagram.com/reel/x"


class FakeTG:
    def __init__(self):
        self.calls = []

    def _call(self, method, **payload):
        self.calls.append((method, payload))
        return {"message_id": 7}

    def send_video_file(self, chat_id, video_url, **payload):
        return self._call("sendVideo", chat_id=chat_id, video=video_url, **payload)


def test_publish_to_instagram_and_telegram(db, monkeypatch):
    import qtnews.reels as reels_mod
    monkeypatch.setattr(reels_mod.requests, "get", lambda url, timeout=0: type("R", (), {"content": b"mp4"})())
    cms, ig, tg = FakeCMS(settings(), [art(1)]), FakeIG(), FakeTG()
    r = publish_reel(Config(), db, cms, {"article_id": 1, "video_url": "https://github.com/x/r.mp4"}, ig, tg, now=NOW)
    assert r["instagram"] == "https://instagram.com/reel/x" and r["telegram"] == "https://t.me/techtalq/7"
    assert ig.calls[0][1]["media_type"] == "REELS" and ig.calls[0][1]["video_url"].endswith("r.mp4")
    assert tg.calls[0][0] == "sendVideo"
    assert db.social_get(1, REEL)["status"] == "posted" and cms.settings["lastError"] == ""


def test_publish_records_render_error(db):
    cms = FakeCMS(settings(), [art(1)])
    publish_reel(Config(), db, cms, {"article_id": 1, "error": "ffmpeg упал"}, now=NOW)
    assert db.social_get(1, REEL)["status"] == "failed" and "ffmpeg" in cms.settings["lastError"]


def test_pexels_picks_vertical_hd(monkeypatch):
    from qtnews import reels

    class Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return {"videos": [
                {"id": 1, "duration": 3, "video_files": [{"file_type": "video/mp4", "width": 1080, "height": 1920, "link": "short"}]},
                {"id": 2, "duration": 12, "url": "https://pexels.com/v/2", "user": {"name": "Ann"}, "video_files": [
                    {"file_type": "video/mp4", "width": 1920, "height": 1080, "link": "landscape"},
                    {"file_type": "video/mp4", "width": 720, "height": 1280, "link": "sd"},
                    {"file_type": "video/mp4", "width": 1080, "height": 1920, "link": "hd"}]}]}

    monkeypatch.setattr(reels.requests, "get", lambda *a, **k: Resp())
    clips = reels.pexels_clips("key", ["data center"], "ua", want=1)
    assert clips == [{"url": "hd", "query": "data center", "duration": 12, "credit": "Ann / Pexels", "page": "https://pexels.com/v/2"}]


def test_commons_transcoded_url():
    from qtnews.reels import _transcoded
    assert _transcoded("https://upload.wikimedia.org/wikipedia/commons/a/ab/Nvidia_GPU.webm", 720) == \
        "https://upload.wikimedia.org/wikipedia/commons/transcoded/a/ab/Nvidia_GPU.webm/Nvidia_GPU.webm.720p.vp9.webm"


def test_preview_is_not_published_or_repicked(db):
    cms = FakeCMS(settings(), [art(1)])
    r = publish_reel(Config(), db, cms, {"article_id": 1, "preview_url": "https://x/r.mp4"}, now=NOW)
    assert r == {"preview": "https://x/r.mp4"} and db.social_get(1, REEL)["status"] == "preview"
    assert pick_article(cms, db, cms.settings, NOW) is None


def test_pixabay_picks_large_and_hides_key(monkeypatch):
    from qtnews import reels

    class Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return {"hits": [
                {"id": 1, "duration": 3, "videos": {"large": {"url": "short", "width": 1920, "height": 1080}}},
                {"id": 3, "duration": 20, "tags": "mountains, nature", "videos": {"large": {"url": "hills", "width": 1920, "height": 1080}}},
                {"id": 2, "duration": 14, "user": "Bob", "pageURL": "https://pixabay.com/v/2", "tags": "server, data",
                 "videos": {"large": {"url": "big", "width": 1920, "height": 1080}, "medium": {"url": "mid", "width": 1280, "height": 720}}}]}

    monkeypatch.setattr(reels.requests, "get", lambda *a, **k: Resp())
    assert reels.pixabay_clips("k", ["server"], "ua", want=1) == [
        {"url": "big", "query": "server", "duration": 14, "page": "https://pixabay.com/v/2", "credit": "Bob / Pixabay"}]


def test_tags_hidden_on_screen():
    class L(FakeLLM):
        def complete(self, **kw):
            return json.dumps({"hook": "[excited] Apple сотқа ақша төлейді", "lead": "Siri үшін", "body": BODY, "question": "Қалай ойлайсыз"})
    s = write_script(L(), "m", art(1), tags=True)
    assert s["teaser"] == "Apple сотқа ақша төлейді." and s["intro"].startswith("[excited]")


def test_review_caption_puts_hook_first():
    from qtnews.reels import review_caption
    art = {"title": "Заголовок", "excerpt": "Анонс", "sources": [{"name": "The Verge"}], "category": None}
    cap = review_caption(art, "https://techtalq.kz", "Хук сөйлем", "#TechTalQ")
    assert cap.startswith("Хук сөйлем\n\nЗаголовок")
    assert "#TechTalQ" in cap


def test_add_voice_returns_id(monkeypatch):
    from qtnews.reels import ElevenLabsClient

    class R:
        status_code = 200
        def json(self):
            return {"voice_id": "v123"}
    c = ElevenLabsClient("k", "ua")
    seen = {}
    def fake_post(url, **kw):
        seen.update(url=url, **kw)
        return R()
    monkeypatch.setattr(c.session, "post", fake_post)
    assert c.add_voice("Диктор", b"abc") == "v123"
    assert seen["url"].endswith("/voices/add") and seen["files"][0][0] == "files"


def test_speech_numbers_and_brands():
    from qtnews.speech import for_speech, kk_number
    assert kk_number(94) == "тоқсан төрт" and kk_number(1919) == "мың тоғыз жүз он тоғыз"
    spoken, shown = for_speech("ChatGPT деңгейі 77–80%-дан 91–94%-ға өсті, GPT-6.2")
    assert "сексен пайыздан" in spoken and "тоқсан төрт пайызға" in spoken
    assert "Чат\u00a0Джи-Пи-Ти" in spoken and "алты нүкте екі" in spoken and shown["Чат\u00a0Джи-Пи-Ти"] == "ChatGPT"
    assert for_speech("GTA VI ойыны")[1] == {"Джи\u00a0Ти\u00a0Эй\u00a0алты": "GTA VI"}
    assert "токсан" not in for_speech("токсан")[0]


def test_choose_clips_skips_unrelated():
    from qtnews.reels import choose_clips

    class L:
        def complete(self, **kw):
            assert "pb2: cigarette" in kw["prompt"]
            return '{"picks": ["pb1", null, "pb1"]}'
    cands = [{"key": "pb1", "desc": "gamer controller", "url": "u1", "vertical": True},
             {"key": "pb2", "desc": "cigarette smoke", "url": "u2"}]
    got = choose_clips(L(), "m", "GTA VI", ["a", "b", "c"], cands)
    assert [c["key"] for c in got] == ["pb1"]


def test_source_videos_finds_og_video(monkeypatch):
    import qtnews.reels as R

    class Resp:
        def __init__(self, text="", headers=None, status=200):
            self.text, self.headers, self.status_code = text, headers or {}, status
    page = ('<meta property="og:video" content="https://cdn.example.com/launch.mp4">'
            '<video src="/media/thumb-preview.mp4"></video><iframe src="https://youtube.com/embed/x"></iframe>')
    monkeypatch.setattr(R.requests, "get", lambda url, **k: Resp(page, {"Content-Type": "text/html"}))
    monkeypatch.setattr(R.requests, "head", lambda url, **k: Resp("", {"Content-Length": "5000000"}))
    got = R.source_videos({"sources": [{"name": "CNBC", "url": "https://www.cnbc.com/x"},
                                       {"name": "Apple Newsroom", "url": "https://www.apple.com/newsroom/x"}]}, "ua")
    assert [c["url"] for c in got] == ["https://cdn.example.com/launch.mp4"]
    assert got[0]["source"] and got[0]["credit"] == "Apple Newsroom"


def test_kazakh_ordinals_cases_and_abbreviations():
    from qtnews.speech import for_speech, kk_ordinal
    assert [kk_ordinal(n) for n in (1, 20, 30, 40, 41, 50, 59, 2030)] == [
        "бірінші", "жиырмасыншы", "отызыншы", "қырқыншы", "қырық бірінші", "елуінші", "елу тоғызыншы", "екі мың отызыншы"]
    assert for_speech("2030 жылға дейін")[0] == "екі мың отызыншы жылға дейін"
    assert for_speech("5 жыл бұрын, 24 қарашада")[0] == "бес жыл бұрын, жиырма төртінші қарашада"
    assert for_speech("2030-ыншы жылы, 1-орын")[0] == "екі мың отызыншы жылы, бірінші орын"
    assert for_speech("БҰҰ-ның саммиті")[0] == "Біріккен Ұлттар Ұйымының саммиті"
    assert for_speech("АҚШ-қа, ЕО-ның")[0] == "Америка Құрама Штаттарына, Еуропалық Одақтың"


def test_big_number_with_case_suffix():
    from qtnews.speech import for_speech
    assert for_speech("3 500 000 000-нан астам")[0] == "үш миллиард бес жүз миллионнан астам"
    assert for_speech("1 500 000-нан")[0] == "бір миллион бес жүз мыңнан"
    assert for_speech("2 миллиардқа")[0] == "екі миллиардқа"


def test_choose_clips_fallback_when_ai_down(monkeypatch):
    import qtnews.reels as R
    monkeypatch.setattr(R.time, "sleep", lambda s: None)

    class L:
        def complete(self, **kw):
            raise R.LLMError("503")
    cands = [{"key": "a", "desc": "cigarette smoke", "query": "q1", "url": "1"},
             {"key": "b", "desc": "server room", "query": "q1", "url": "2"},
             {"key": "c", "desc": "laptop", "query": "q2", "url": "3"}]
    assert [c["key"] for c in R.choose_clips(L(), "m", "t", ["x"], cands)] == ["b", "c"]


def test_review_reel_sends_to_every_chat():
    from qtnews.reels import _review_reel

    class TG:
        def __init__(self):
            self.to = []
        def send_video_file(self, chat, url, **kw):
            self.to.append(chat)
            return {"message_id": 5}
        def _call(self, method, **kw):
            return {}

    class Cfg:
        site_url, user_agent = "https://techtalq.kz", "ua"
    tg = TG()
    out = _review_reel(Cfg(), {"_botToken": "t", "reviewChatId": "111, 222"}, {"title": "T", "slug": "s"}, "v.mp4", "", tg)
    assert tg.to == ["111", "222"] and out == "111:5,222:5"


def test_instagram_reel_failure_does_not_post_carousel():
    import pytest
    from types import SimpleNamespace
    from qtnews.reels import _ig_reel
    from qtnews.social import InstagramError

    class IG(FakeIG):
        def publish(self, ig_id, token, container, tries=3):
            raise InstagramError("Generic internal error [code=-1, error_subcode=2207085]")

    ig = IG()
    cfg = SimpleNamespace(site_url="https://techtalq.kz", user_agent="ua")
    with pytest.raises(InstagramError):
        _ig_reel(cfg, {"accessToken": "t", "igUserId": "1"}, {"slug": "abc", "title": "T"}, "https://x/v.mp4", ig)
    assert all(p.get("media_type") not in ("VIDEO", "CAROUSEL") for _, p in ig.calls)


def test_instagram_refusal_sends_reel_to_all_review_chats(db):
    from qtnews.reels import IG_MANUAL_NOTE
    from qtnews.social import InstagramError

    class IG(FakeIG):
        def publish(self, ig_id, token, container, tries=3):
            raise InstagramError("Generic internal error [code=-1, error_subcode=2207085]")

    cms, tg = FakeCMS(settings(reviewChatId="111, 222, 333"), [art(1)]), FakeTG()
    r = publish_reel(Config(), db, cms, {"article_id": 1, "video_url": "https://x/r.mp4"}, IG(), tg, now=NOW)
    assert "instagram" not in r
    videos = [p for m, p in tg.calls if m == "sendVideo" and p["chat_id"] in ("111", "222", "333")]
    assert {p["chat_id"] for p in videos} == {"111", "222", "333"}
    assert all(p["caption"].startswith(IG_MANUAL_NOTE) for p in videos)
