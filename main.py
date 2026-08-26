import asyncio
import json
import os
import re
import secrets
import shutil
import tempfile
import time
from pathlib import Path
from typing import Literal

import httpx
import yt_dlp
from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

app = FastAPI(title="ClipScribe yt-dlp API", version="1.0.0")
DOWNLOADS: dict[str, dict] = {}
YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be", "music.youtube.com"}


class DownloadRequest(BaseModel):
    url: str
    kind: Literal["video", "audio", "subtitle"]
    format: str = "1080p"


def require_key(x_api_key: str | None = Header(default=None)):
    expected = os.environ.get("API_KEY")
    if expected and not secrets.compare_digest(x_api_key or "", expected):
        raise HTTPException(401, "Invalid API key")


def validate_youtube_url(value: str) -> str:
    from urllib.parse import urlparse
    parsed = urlparse(value.strip())
    if parsed.scheme != "https" or (parsed.hostname or "").lower() not in YOUTUBE_HOSTS:
        raise HTTPException(400, "Only HTTPS YouTube URLs are supported")
    return value.strip()


def clean_old_downloads():
    now = time.time()
    for token, item in list(DOWNLOADS.items()):
        if now - item["created"] > 900:
            shutil.rmtree(item["directory"], ignore_errors=True)
            DOWNLOADS.pop(token, None)


def seconds_to_clock(value):
    if not value:
        return None
    value = int(value)
    hours, rest = divmod(value, 3600)
    minutes, seconds = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"


def transcript_from_info(info: dict) -> str | None:
    tracks = info.get("subtitles") or {}
    automatic = info.get("automatic_captions") or {}
    available = tracks or automatic
    if not available:
        return None
    language = "en" if "en" in available else next(iter(available))
    choices = available[language]
    track = next((item for item in choices if item.get("ext") == "json3"), None)
    if not track or not track.get("url"):
        return None
    try:
        response = httpx.get(track["url"], timeout=15, follow_redirects=True)
        response.raise_for_status()
        events = response.json().get("events", [])
        pieces = []
        for event in events:
            text = "".join(segment.get("utf8", "") for segment in event.get("segs", []))
            text = re.sub(r"\s+", " ", text).strip()
            if text and text != "\n":
                pieces.append(text)
        return " ".join(pieces) or None
    except Exception:
        return None


def extract_info(url: str) -> dict:
    options = {"quiet": True, "no_warnings": True, "skip_download": True, "noplaylist": True}
    with yt_dlp.YoutubeDL(options) as ydl:
        info = ydl.extract_info(url, download=False)
    return {
        "id": info.get("id"),
        "title": info.get("title") or "Untitled video",
        "author": info.get("uploader") or info.get("channel") or "YouTube",
        "thumbnail": info.get("thumbnail"),
        "duration": seconds_to_clock(info.get("duration")),
        "transcript": transcript_from_info(info),
    }


def make_download(payload: DownloadRequest) -> tuple[Path, Path]:
    workdir = Path(tempfile.mkdtemp(prefix="clipscribe-"))
    output = str(workdir / "%(title).120s [%(id)s].%(ext)s")
    common = {"quiet": True, "no_warnings": True, "noplaylist": True, "restrictfilenames": True, "outtmpl": output}
    if payload.kind == "audio":
        options = {**common, "format": "bestaudio/best", "postprocessors": [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}]}
    elif payload.kind == "subtitle":
        options = {**common, "skip_download": True, "writesubtitles": True, "writeautomaticsub": True, "subtitleslangs": ["en", "en.*"], "subtitlesformat": "srt/best", "postprocessors": [{"key": "FFmpegSubtitlesConvertor", "format": "srt"}]}
    else:
        height = int(re.sub(r"\D", "", payload.format) or "1080")
        options = {**common, "format": f"bestvideo[height<={height}]+bestaudio/best[height<={height}]", "merge_output_format": "mp4"}
    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            ydl.download([payload.url])
        files = [path for path in workdir.iterdir() if path.is_file() and not path.name.endswith((".part", ".ytdl"))]
        if not files:
            raise RuntimeError("No downloadable file was produced")
        return max(files, key=lambda path: path.stat().st_size), workdir
    except Exception:
        shutil.rmtree(workdir, ignore_errors=True)
        raise


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/info", dependencies=[Depends(require_key)])
async def info(url: str):
    clean_old_downloads()
    try:
        return await asyncio.to_thread(extract_info, validate_youtube_url(url))
    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(422, f"Could not read this video: {str(error)[:180]}")


@app.post("/download", dependencies=[Depends(require_key)])
async def download(payload: DownloadRequest):
    clean_old_downloads()
    payload.url = validate_youtube_url(payload.url)
    try:
        file_path, directory = await asyncio.to_thread(make_download, payload)
    except Exception as error:
        raise HTTPException(422, f"Download failed: {str(error)[:180]}")
    token = secrets.token_urlsafe(24)
    DOWNLOADS[token] = {"path": file_path, "directory": directory, "created": time.time()}
    base = os.environ.get("PUBLIC_URL", "").rstrip("/")
    return {"downloadUrl": f"{base}/files/{token}"}


@app.get("/files/{token}")
def serve_file(token: str, background_tasks: BackgroundTasks):
    item = DOWNLOADS.pop(token, None)
    if not item or not item["path"].exists():
        raise HTTPException(404, "This download link has expired")
    background_tasks.add_task(shutil.rmtree, item["directory"], True)
    return FileResponse(item["path"], filename=item["path"].name, background=background_tasks)
