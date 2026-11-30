"""Один рилс: подготовка у конвейера → рендер → релиз GitHub → публикация.

Запускается в GitHub Actions (.github/workflows/reels.yml). Секреты не нужны: конвейеру
предъявляется OIDC-токен GitHub (audience techtalq-reels), видео кладётся в Supabase Storage (бакет reels; запасной вариант — релиз `reels`)
этого же репозитория через встроенный GITHUB_TOKEN.
"""
from __future__ import annotations

import base64
import re
import time
import json
import os
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent))
import render  # noqa: E402

PIPELINE = os.environ.get("PIPELINE_URL", "https://qazaqtech-pipeline.vercel.app").rstrip("/")
REPO = os.environ.get("GITHUB_REPOSITORY", "smash-web/qazaqtech-new")
RELEASE = "reels"


def oidc_token() -> str:
    url, tok = os.environ.get("ACTIONS_ID_TOKEN_REQUEST_URL"), os.environ.get("ACTIONS_ID_TOKEN_REQUEST_TOKEN")
    if not url or not tok:
        manual = os.environ.get("PIPELINE_TOKEN")  # локальный запуск: CRON_SECRET
        if manual:
            return manual
        raise SystemExit("Нет OIDC: в workflow нужно permissions: id-token: write")
    r = requests.get(f"{url}&audience=techtalq-reels", headers={"Authorization": f"Bearer {tok}"}, timeout=30)
    r.raise_for_status()
    return r.json()["value"]


def call(step: str, body: dict | None = None, timeout: int = 320) -> dict:
    r = requests.post(f"{PIPELINE}/api/run", params={"step": step}, json=body or {}, timeout=timeout,
                      headers={"Authorization": f"Bearer {oidc_token()}"})
    if r.status_code >= 400:
        raise RuntimeError(f"{step}: HTTP {r.status_code} {r.text[:300]}")
    return r.json()


STORAGE_FN = "https://yfshgsalmhnqckwexrkk.supabase.co/functions/v1/reel-upload"


def upload_storage(path: Path) -> str:
    """Видео → Supabase Storage (бакет reels): функция проверяет OIDC-токен и даёт одноразовую ссылку загрузки.
    Прямая ссылка на файл работает и при закрытом репозитории, и её принимает Instagram."""
    r = requests.post(STORAGE_FN, json={"name": path.name}, timeout=60,
                      headers={"Authorization": f"Bearer {oidc_token()}"})
    if r.status_code >= 400:
        raise RuntimeError(f"reel-upload: HTTP {r.status_code} {r.text[:200]}")
    info = r.json()
    with path.open("rb") as f:
        put = requests.put(info["uploadUrl"], data=f, timeout=600,
                           headers={"Content-Type": "video/mp4", "x-upsert": "true"})
    if put.status_code >= 400:
        raise RuntimeError(f"storage upload: HTTP {put.status_code} {put.text[:200]}")
    return info["publicUrl"]


def upload(path: Path) -> str:
    """Видео → Supabase Storage; если не вышло — в релиз `reels` репозитория (работает, пока репозиторий открыт)."""
    try:
        return upload_storage(path)
    except Exception as exc:  # noqa: BLE001
        print(f"⚠️ Supabase Storage: {exc} — кладу в релиз GitHub", flush=True)
    return upload_github(path)


def selftest_upload() -> None:
    """Проверка хранилища без рендера и публикации: секундный ролик → Supabase → скачать обратно."""
    out = Path("selftest-upload.mp4")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=0x0B1430:s=320x568:d=1",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out)], check=True)
    url = upload_storage(out)
    back = requests.get(url, timeout=60)
    print(f"selftest: {url} → HTTP {back.status_code}, {len(back.content)} байт, {back.headers.get('content-type')}", flush=True)
    if back.status_code != 200 or back.content != out.read_bytes():
        raise SystemExit("selftest: файл не совпал")


# Wikimedia требует осмысленный User-Agent с контактом; с общих IP GitHub Actions часто отвечает 429
UA = "TechTalQReels/1.0 (https://techtalq.kz; news reels renderer)"


def photo_candidates(url: str) -> list[str]:
    """Миниатюра Commons → та же в другом стандартном размере → оригинал; прочие ссылки как есть"""
    m = re.match(r"^(https://upload\.wikimedia\.org/wikipedia/commons)/thumb/(\w/\w\w)/([^/]+)/(\d+)px-[^/]+$", url)
    if not m:
        return [url]
    base, d, name, _w = m.groups()
    thumb = lambda w: f"{base}/thumb/{d}/{name}/{w}px-{name}" + (".png" if name.lower().endswith(".svg") else "")
    return list(dict.fromkeys([url, thumb(960), thumb(1920), f"{base}/{d}/{name}"]))


def fetch_photo(url: str, tries: int = 3) -> requests.Response:
    """Фото статьи: при 429/5xx ждём (Retry-After, до 60 с) и пробуем другие размеры"""
    last = None
    for cand in photo_candidates(url):
        for attempt in range(tries):
            try:
                r = requests.get(cand, timeout=60, headers={"User-Agent": UA})
            except requests.RequestException as exc:
                last = exc
                time.sleep(5 * (attempt + 1))
                continue
            if r.status_code == 200 and r.content:
                if cand != url:
                    print(f"Фото взято по запасной ссылке: {cand}", flush=True)
                return r
            last = RuntimeError(f"HTTP {r.status_code} для {cand}")
            if r.status_code not in (429, 500, 502, 503, 504):
                break  # 404 и т. п. — сразу к следующему варианту
            try:
                wait = min(60, int(r.headers.get("Retry-After", "")))
            except ValueError:
                wait = 10 * (attempt + 1)
            print(f"Фото: {r.status_code}, жду {wait} с", flush=True)
            time.sleep(wait)
    raise RuntimeError(f"фото не скачалось: {last}")


def upload_github(path: Path) -> str:
    """Видео → релиз `reels` репозитория; возвращает публичную ссылку на файл."""
    env = {**os.environ}
    if subprocess.run(["gh", "release", "view", RELEASE, "-R", REPO], env=env, capture_output=True).returncode != 0:
        subprocess.run(["gh", "release", "create", RELEASE, "-R", REPO, "--title", "Рилсы TechTalQ",
                        "--notes", "Готовые рилсы с диктором. Файлы публикуются автоматически.", "--latest=false"],
                       env=env, check=True)
    subprocess.run(["gh", "release", "upload", RELEASE, str(path), "-R", REPO, "--clobber"], env=env, check=True)
    return f"https://github.com/{REPO}/releases/download/{RELEASE}/{path.name}"


def scene_times(job: dict) -> tuple[float, float, float, float | None]:
    al = job["alignment"]
    st, en = al["character_start_times_seconds"], al["character_end_times_seconds"]
    n = len(st)
    intro_end = st[min(job["intro_chars"], n - 1)]
    outro_start = st[min(job["outro_char"], n - 1)]
    hc = job.get("headline_char")
    headline = st[min(hc, n - 1)] if hc else None
    return intro_end, outro_start, en[-1] + 0.9, headline


PREVIEW = os.environ.get("PREVIEW", "").lower() in ("1", "true", "yes")
# Ручной рилс по статье: собрать и прислать только в CHAT (без публикации в соцсети)
ARTICLE_ID = os.environ.get("ARTICLE_ID", "").strip()
NOTES = os.environ.get("NOTES", "").strip()
CHAT = os.environ.get("CHAT", "").strip()


def probe_videos(urls: list[str]) -> None:
    """Диагностика Instagram: параметры видео → аннотации запуска (видны через API без входа)"""
    import struct
    for url in urls:
        name = url.rsplit("/", 1)[-1][:40]
        data = requests.get(url, timeout=120).content
        Path("probe.mp4").write_bytes(data)
        info = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                               "format=duration,bit_rate:stream=codec_name,profile,level,width,height,avg_frame_rate,"
                               "pix_fmt,sample_rate,channels,bit_rate,color_space,field_order,has_b_frames,refs",
                               "-of", "compact", "probe.mp4"], capture_output=True, text=True).stdout.replace("\n", " ; ")
        boxes, i = [], 0
        while i + 8 <= len(data) and len(boxes) < 8:
            size, typ = struct.unpack(">I4s", data[i:i + 8])
            if size == 1:
                size = struct.unpack(">Q", data[i + 8:i + 16])[0]
            boxes.append(typ.decode("latin1"))
            if size <= 0:
                break
            i += size
        gop = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-skip_frame", "nokey", "-show_entries",
                              "frame=pts_time", "-of", "csv=p=0", "probe.mp4"], capture_output=True, text=True).stdout.split()
        print(f"::notice title={name}::{len(data)} bytes; boxes={'/'.join(boxes)}; keyframes={len(gop)} first={gop[:4]}; {info}", flush=True)


def main() -> int:
    if os.environ.get("PROBE", "").strip():
        urls = os.environ["PROBE"].split()
        if urls[0] == "mirror":  # диагностика: скопировать видео из хранилища в релиз GitHub
            for url in urls[1:]:
                p = Path(url.rsplit("/", 1)[-1])
                p.write_bytes(requests.get(url, timeout=120).content)
                print(f"::notice title=mirror::{upload_github(p)}", flush=True)
            return 0
        probe_videos(urls)
        return 0
    if os.environ.get("SELFTEST", "").lower() in ("1", "true", "yes"):
        selftest_upload()
        return 0
    if ARTICLE_ID:
        prep = call("reel_prepare", {"force": True, "article_id": ARTICLE_ID, "notes": NOTES})
    else:
        prep = call("reel_prepare", {"force": True} if PREVIEW else {"event": os.environ.get("GITHUB_EVENT_NAME", "")})
    job = prep.get("job")
    if not job:
        print("Рилс не нужен:", {k: v for k, v in prep.items() if k != "seconds"})
        return 0
    aid = job["article_id"]
    print(f"Статья {aid}: {job['title']}")
    print("Хук на экране:", job.get("teaser"))
    print("Текст диктора:", job.get("text"))
    print("Запросы видео:", job.get("queries"))
    try:
        work = Path(tempfile.mkdtemp(prefix="reel-"))
        audio = work / "voice.mp3"
        audio.write_bytes(base64.b64decode(job["audio_base64"]))
        photo = work / "photo.jpg"
        resp = fetch_photo(job["photo_url"])
        photo.write_bytes(resp.content)
        if resp.headers.get("content-type", "").endswith("webp"):
            photo = photo.rename(work / "photo.webp")
        clips, credits, own = [], [], []
        for i, c in enumerate(job.get("broll") or []):
            try:
                v = requests.get(c["url"], timeout=120, headers={"User-Agent": UA})
                v.raise_for_status()
                path = work / f"broll{i}.mp4"
                path.write_bytes(v.content)
                clips.append(path)
                credits.append(c.get("credit", ""))
                own.append(bool(c.get("source")))
                print(f"Видео {i + 1}: «{c.get('query')}» — {c.get('credit')}, {c.get('page')}")
            except requests.RequestException as exc:
                print("Видео не скачалось:", exc)
        broll = render.broll_frames(clips, work / "broll") if clips else []
        intro_end, outro_start, duration, headline = scene_times(job)
        reel = render.build_reel(title=job["title"], category=job["category"], teaser=job["teaser"],
                                 date_label=job["date_label"], photo=photo, alignment=job["alignment"],
                                 duration=duration, intro_end=intro_end, outro_start=outro_start,
                                 headline_start=headline, ticker=job.get("ticker") or [],
                                 broll=[dict(b, credit=credits[b["src"]], own=own[b["src"]]) for b in broll],
                                 photo_credit=job.get("photo_credit") or "", display_map=job.get("display_map"),
                                 presenter=bool(job.get("show_presenter")))
        out = work / f"techtalq-{aid}-{job['slug'][:60]}.mp4"
        render.render_video(reel, audio, out)
        size = out.stat().st_size
        print(f"Видео: {duration:.1f} с, {size / 1e6:.1f} МБ")
        url = upload(out)
        print("Ссылка:", url)
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc()
        call("reel_publish", {"article_id": aid, "error": f"{type(exc).__name__}: {exc}"[:300]})
        return 1
    if PREVIEW:  # предпросмотр: видео в релизе, в соцсети не публикуем
        call("reel_publish", {"article_id": aid, "preview_url": url})
        print("ПРЕДПРОСМОТР:", url)
        return 0
    body = {"article_id": aid, "video_url": url, "teaser": job.get("teaser")}
    if "supabase.co" in url:
        # Диагностика: с 30.11 Instagram не публикует рилсы по ссылке Supabase (2207085), а по ссылке GitHub
        # публиковал. Пока репозиторий открыт — кладём копию в релиз и отдаём её Instagram.
        try:
            body["ig_video_url"] = upload_github(out)
        except Exception as exc:  # noqa: BLE001
            print(f"⚠️ копия для Instagram в GitHub не загрузилась: {exc}", flush=True)
    if CHAT:  # ручной рилс — только превью одному получателю
        body.update(review_only=True, chat=CHAT)
    res = call("reel_publish", body, timeout=320)
    print(json.dumps({k: v for k, v in res.items() if k != "seconds"}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
