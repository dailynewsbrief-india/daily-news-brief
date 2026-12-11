"""India Money Decoded (formerly Daily News Brief) - video engine.

Reads a daily script JSON (scripts/YYYY-MM-DD.json), builds a narrated
1080p video (AI voice + stock footage + on-screen graphics) and uploads it
to YouTube. Runs on GitHub Actions (free). Usage:
    python engine/render.py scripts/2026-12-11.json [--no-upload] [--stub-tts]
"""
import hashlib, json, os, random, re, subprocess, sys, textwrap, wave
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W, H, FPS = 1920, 1080, 30
OUT = Path("build")
CHANNEL = "INDIA MONEY DECODED"
VOICES = os.environ.get("DNB_VOICES", "bm_george,bf_emma").split(",")  # Kokoro anchors: male, female
SR = 24000
SPEED = float(os.environ.get("DNB_SPEED", "1.3"))  # voice speed, 1.0 = normal
SPEED_DISCLAIMER = 1.5

SECTION_COLORS = {
    "markets": (0, 170, 140), "corporate": (40, 120, 230), "economy": (235, 150, 20),
    "global": (150, 90, 220), "geopolitics": (210, 60, 70), "political": (210, 60, 70),
    "banking": (20, 150, 200), "default": (230, 80, 40),
}

# Fixed opening disclaimer, added to every video automatically.
DISCLAIMER = {
    "type": "disclaimer",
    "script": ("Before we begin: this video summarises news reports for information only. "
               "It is not investment advice and not a recommendation to buy or sell any stock. "
               "Some reports may be early, unconfirmed or based on sources, so please verify before you act."),
}
DISCLAIMER_LINES = [
    "For information only. Not investment advice.",
    "No buy, sell or hold recommendation on any stock.",
    "Some news may be early, unconfirmed or based on sources.",
    "Please verify before you act.",
]

# ---------------------------------------------------------------- fonts
def font(size, bold=True):
    cands = [
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for c in cands:
        if os.path.exists(c):
            return ImageFont.truetype(c, size)
    return ImageFont.load_default()

def accent(section):
    s = (section or "").lower()
    for k, v in SECTION_COLORS.items():
        if k in s:
            return v
    return SECTION_COLORS["default"]

def wrap(draw, text, fnt, width):
    words, lines, cur = (text or "").split(), [], ""
    for w_ in words:
        t = (cur + " " + w_).strip()
        if draw.textlength(t, font=fnt) <= width:
            cur = t
        else:
            if cur: lines.append(cur)
            cur = w_
    if cur: lines.append(cur)
    return lines

def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stderr[-3000:]); raise RuntimeError("command failed: " + " ".join(cmd[:6]))
    return r.stdout

def duration(path):
    return float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)]).strip())

# ---------------------------------------------------------------- TTS
def speakable(t):
    t = t.replace("₹", " Rs ")
    t = re.sub(r"Rs\s*([\d,\.]+)\s*(lakh crore|crore|lakh|billion|million|trillion)?",
               lambda m: f"{m.group(1)} {m.group(2) or ''} rupees", t)
    t = re.sub(r"\$\s*([\d,\.]+)\s*(billion|million|trillion)?", lambda m: f"{m.group(1)} {m.group(2) or ''} dollars", t)
    t = t.replace("%", " percent").replace("bps", " basis points").replace("&", " and ")
    t = t.replace("FY", "F Y ").replace("YoY", "year on year").replace("QoQ", "quarter on quarter")
    return re.sub(r"\s+", " ", t).strip()

_pipe = None
def tts(text, path, stub=False, speed=1.0, voice=None):
    text = speakable(text)
    if stub:  # silent audio sized like speech (~2.6 words/sec) for local tests
        n = int(SR * max(1.5, len(text.split()) / (2.6 * speed)))
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(b"\0\0" * n)
        return
    global _pipe
    voice = voice or VOICES[0]
    import numpy as np, soundfile as sf
    from kokoro import KPipeline
    if _pipe is None:
        _pipe = {}
    if voice[0] not in _pipe:
        _pipe[voice[0]] = KPipeline(lang_code=voice[0])
    chunks = [a for _, _, a in _pipe[voice[0]](text, voice=voice, speed=speed)]
    pad = np.zeros(int(SR * 0.15), dtype="float32")
    sf.write(str(path), np.concatenate([pad] + [c.numpy() if hasattr(c, "numpy") else c for c in chunks] + [pad]), SR)

# ---------------------------------------------------------------- footage
_used = set()
def footage(query, seed, workdir):
    key = os.environ.get("PIXABAY_KEY")
    if not key or not query:
        return None
    try:
        r = requests.get("https://pixabay.com/api/videos/", params={
            "key": key, "q": query[:90], "per_page": 20, "safesearch": "true", "video_type": "film"}, timeout=30)
        hits = [h for h in r.json().get("hits", []) if h["id"] not in _used]
        if not hits and " " in query:
            return footage(query.rsplit(" ", 1)[0], seed, workdir)
        if not hits:
            return None
        rnd = random.Random(seed); h = rnd.choice(hits[: min(8, len(hits))]); _used.add(h["id"])
        v = h["videos"].get("large") or h["videos"].get("medium")
        if not v or not v.get("url"):
            v = h["videos"]["medium"]
        p = workdir / f"bg_{h['id']}.mp4"
        if not p.exists():
            with requests.get(v["url"], timeout=120, stream=True) as d:
                d.raise_for_status()
                with open(p, "wb") as f:
                    for c in d.iter_content(1 << 20): f.write(c)
        return p
    except Exception as e:
        print("footage error:", query, e); return None

def gradient_bg(color, path):
    img = Image.new("RGB", (W, H), (12, 16, 28)); d = ImageDraw.Draw(img)
    for i in range(0, W, 6):
        a = i / W
        d.line([(i, 0), (i - 400, H)], fill=tuple(int(12 + c * 0.35 * a) for c in color), width=6)
    img.filter(ImageFilter.GaussianBlur(30)).save(path)
    return path

# ---------------------------------------------------------------- overlays
def chrome(d, date_txt):
    d.rectangle([60, 48, 60 + 18, 48 + 54], fill=(230, 80, 40))
    d.text((92, 50), CHANNEL, font=font(34), fill="white")
    d.text((92, 92), date_txt, font=font(22, False), fill=(200, 205, 215))

def story_overlay(seg, layout, date_txt, n_total, path):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
    col = accent(seg.get("section"))
    chrome(d, date_txt)
    tag = f"{seg.get('section','News').upper()}  ·  {int(seg.get('rank',0)):02d}/{n_total}"
    hl, key = seg.get("headline", ""), seg.get("on_screen", "")
    nums = [x for x in (seg.get("key_numbers") or []) if x and x.lower() != "not applicable"][:3]
    src = "Source: " + seg["source"] if seg.get("source") else ""
    if layout == 0:  # lower third
        top = H - 360
        d.rectangle([0, top, W, H], fill=(8, 12, 22, 215)); d.rectangle([0, top, W, top + 8], fill=col + (255,))
        d.text((80, top + 30), tag, font=font(26), fill=col)
        y = top + 70
        for ln in wrap(d, hl, font(58), W - 160)[:2]:
            d.text((80, y), ln, font=font(58), fill="white"); y += 70
        d.text((80, y + 8), key, font=font(34, False), fill=(215, 220, 230))
        x = 80
        for nm in nums:
            tw = d.textlength(nm, font=font(28)) + 40
            if x + tw > W - 420: break
            d.rounded_rectangle([x, H - 70, x + tw, H - 26], 12, fill=col + (255,)); d.text((x + 20, H - 66), nm, font=font(28), fill="white"); x += tw + 16
        d.text((W - 80 - d.textlength(src, font=font(22, False)), H - 60), src, font=font(22, False), fill=(170, 175, 190))
    elif layout == 1:  # left panel
        d.rectangle([0, 0, 760, H], fill=(8, 12, 22, 225)); d.rectangle([760, 0, 768, H], fill=col + (255,))
        chrome(d, date_txt)
        d.text((70, 220), tag, font=font(26), fill=col)
        y = 270
        for ln in wrap(d, hl, font(56), 620)[:4]:
            d.text((70, y), ln, font=font(56), fill="white"); y += 68
        y += 20
        for ln in wrap(d, key, font(32, False), 620)[:3]:
            d.text((70, y), ln, font=font(32, False), fill=(215, 220, 230)); y += 42
        y += 30
        for nm in nums:
            d.rounded_rectangle([70, y, 690, y + 64], 14, fill=(255, 255, 255, 30)); d.rectangle([70, y, 80, y + 64], fill=col + (255,))
            d.text((100, y + 12), nm, font=font(32), fill="white"); y += 80
        d.text((70, H - 80), src, font=font(22, False), fill=(170, 175, 190))
    else:  # top headline band + number cards bottom right
        d.rectangle([0, 150, W, 380], fill=(8, 12, 22, 210)); d.rectangle([0, 150, 12, 380], fill=col + (255,))
        d.text((70, 168), tag, font=font(26), fill=col)
        y = 208
        for ln in wrap(d, hl, font(60), W - 140)[:2]:
            d.text((70, y), ln, font=font(60), fill="white"); y += 72
        cw, x = 420, W - 70 - 420
        yb = H - 70 - 120
        for nm in reversed(nums):
            d.rounded_rectangle([x, yb, x + cw, yb + 110], 18, fill=(8, 12, 22, 220)); d.rectangle([x, yb, x + cw, yb + 8], fill=col + (255,))
            for i, ln in enumerate(wrap(d, nm, font(30), cw - 40)[:2]):
                d.text((x + 20, yb + 22 + i * 38), ln, font=font(30), fill="white")
            x -= cw + 20
        d.rectangle([0, H - 64, W, H], fill=(8, 12, 22, 200))
        d.text((70, H - 54), key, font=font(30, False), fill=(225, 228, 235))
        d.text((W - 70 - d.textlength(src, font=font(22, False)), H - 50), src, font=font(22, False), fill=(170, 175, 190))
    img.save(path)

def title_card(title, sub, date_txt, color, path, big=True):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, H], fill=(6, 10, 20, 150)); chrome(d, date_txt)
    f = font(92 if big else 76)
    lines = wrap(d, title, f, W - 300)[:3]
    y = H // 2 - len(lines) * 55 - 30
    d.rectangle([150, y - 30, 166, y + len(lines) * 110], fill=color + (255,))
    for ln in lines:
        d.text((200, y), ln, font=f, fill="white"); y += 110
    if sub:
        for ln in wrap(d, sub, font(38, False), W - 400)[:2]:
            d.text((200, y + 20), ln, font=font(38, False), fill=(210, 215, 225)); y += 50
    img.save(path)

def disclaimer_card(date_txt, path):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, H], fill=(6, 10, 20, 225)); chrome(d, date_txt)
    col = (235, 150, 20)
    d.rectangle([150, 250, 166, 800], fill=col + (255,))
    d.text((200, 250), "DISCLAIMER", font=font(84), fill=col)
    y = 400
    for ln in DISCLAIMER_LINES:
        d.text((200, y), ln, font=font(46, False), fill="white"); y += 95
    img.save(path)

def markets_card(seg, date_txt, path):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, H], fill=(6, 10, 20, 200)); chrome(d, date_txt)
    d.text((120, 170), "MARKETS SNAPSHOT", font=font(64), fill="white")
    d.text((120, 250), seg.get("as_of", ""), font=font(28, False), fill=(170, 175, 190))
    items = seg.get("items", [])[:8]
    cols, cw, ch = 4, 400, 230
    for i, it in enumerate(items):
        x, y = 120 + (i % cols) * (cw + 22), 330 + (i // cols) * (ch + 26)
        chg = str(it.get("change", ""))
        up = not chg.strip().startswith("-")
        c = (0, 185, 120) if up else (225, 70, 70)
        if not chg: c = (150, 155, 170)
        d.rounded_rectangle([x, y, x + cw, y + ch], 20, fill=(255, 255, 255, 22)); d.rectangle([x, y, x + cw, y + 8], fill=c + (255,))
        d.text((x + 28, y + 30), str(it.get("label", "")), font=font(30, False), fill=(200, 205, 215))
        d.text((x + 28, y + 82), str(it.get("value", "")), font=font(54), fill="white")
        if chg:
            d.text((x + 28, y + 160), ("▲ " if up else "▼ ") + chg, font=font(36), fill=c)
    img.save(path)

# ---------------------------------------------------------------- segment render
def render_segment(i, seg, ctx):
    wd = ctx["work"]; date_txt = ctx["date_txt"]; seed = f"{ctx['date']}-{i}"
    typ = seg.get("type", "story")
    speed = SPEED_DISCLAIMER if typ == "disclaimer" else SPEED
    # two anchors: stories alternate; transitions use anchor 2; the rest use anchor 1
    if seg.get("voice"):
        voice = seg["voice"]
    elif typ == "story":
        voice = VOICES[(int(seg.get("rank", 1)) - 1) % len(VOICES)]
    elif typ == "transition":
        voice = VOICES[-1]
    else:
        voice = VOICES[0]
    audio = wd / f"a{i:03d}.wav"; tts(seg["script"], audio, ctx["stub"], speed, voice)
    dur = duration(audio) + 0.15
    col = accent(seg.get("section"))
    ov = wd / f"o{i:03d}.png"
    if typ == "story":
        layout = int(hashlib.md5(seed.encode()).hexdigest(), 16) % 3
        if ctx["last_layout"] == layout: layout = (layout + 1) % 3
        ctx["last_layout"] = layout
        story_overlay(seg, layout, date_txt, ctx["n_stories"], ov)
    elif typ == "markets":
        markets_card(seg, date_txt, ov)
    elif typ == "disclaimer":
        disclaimer_card(date_txt, ov)
    elif typ == "intro":
        title_card(seg.get("on_screen") or "Today's top 30 business stories", seg.get("sub", ""), date_txt, (230, 80, 40), ov)
    elif typ == "outro":
        title_card(seg.get("on_screen") or "Thanks for watching", "Information only. Not investment advice.", date_txt, (230, 80, 40), ov, big=False)
    else:  # transition / section opener
        title_card(seg.get("section") or seg.get("on_screen", ""), seg.get("on_screen") if seg.get("section") else "", date_txt, col, ov, big=False)
    bg = footage(seg.get("visual") or seg.get("section") or "business", seed, wd) if typ not in ("markets", "disclaimer") else None
    out = wd / f"s{i:03d}.mp4"
    zoom = "scale=2112:1188,crop=1920:1080:'(in_w-out_w)/2+sin(t/5)*60':'(in_h-out_h)/2'"
    darken = "eq=brightness=-0.08:saturation=0.85"
    if bg:
        inputs = ["-stream_loop", "-1", "-i", str(bg)]
        vf = f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},{zoom},{darken},fps={FPS}[b]"
    else:
        g = wd / f"g{i:03d}.png"; gradient_bg(col, g)
        inputs = ["-loop", "1", "-i", str(g)]
        vf = f"[0:v]{zoom},fps={FPS}[b]"
    fo = max(0.1, dur - 0.3)
    fc = vf + (f";[1:v]format=rgba,fade=in:st=0:d=0.5:alpha=1[o];[b][o]overlay=0:0,"
               f"fade=in:st=0:d=0.3,fade=out:st={fo:.2f}:d=0.3,format=yuv420p[v];"
               f"[2:a]afade=in:st=0:d=0.15,afade=out:st={fo:.2f}:d=0.3[a]")
    run(["ffmpeg", "-y", *inputs, "-loop", "1", "-i", str(ov), "-i", str(audio),
         "-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-t", f"{dur:.2f}",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-r", str(FPS),
         "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2", str(out)])
    return out, dur

def stitch_fast(parts, out):
    lst = OUT / "work" / "list.txt"
    lst.write_text("".join(f"file '{p.resolve()}'\n" for p in parts))
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(out)])

def fmt_ts(s):
    s = int(s); return f"{s//3600}:{s%3600//60:02d}:{s%60:02d}" if s >= 3600 else f"{s//60}:{s%60:02d}"

def thumbnail(data, path):
    img = Image.new("RGB", (1280, 720), (8, 12, 24)); d = ImageDraw.Draw(img)
    d.rectangle([0, 0, 1280, 14], fill=(230, 80, 40))
    d.text((60, 50), CHANNEL, font=font(40), fill=(230, 80, 40))
    d.text((60, 105), data.get("date_label", data["date"]), font=font(30, False), fill=(200, 205, 215))
    y = 200
    for ln in wrap(d, data.get("thumbnail_text") or data.get("title", ""), font(78), 1160)[:4]:
        d.text((60, y), ln, font=font(78), fill="white"); y += 96
    d.rounded_rectangle([60, 610, 470, 680], 14, fill=(230, 80, 40)); d.text((84, 620), "TOP 30 STORIES", font=font(40), fill="white")
    img.save(path, quality=92)

# ---------------------------------------------------------------- upload
def upload(video, thumb, data, chapters):
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    cs = json.loads(os.environ["GOOGLE_CLIENT_SECRET_JSON"]); cs = cs.get("web") or cs.get("installed")
    creds = Credentials(None, refresh_token=os.environ["YT_REFRESH_TOKEN"], token_uri=cs["token_uri"],
                        client_id=cs["client_id"], client_secret=cs["client_secret"],
                        scopes=["https://www.googleapis.com/auth/youtube.upload"])
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    desc = data.get("description", "").strip() + "\n\nChapters:\n" + "\n".join(chapters) + \
        "\n\nNarration is AI-generated; stories are selected, summarised and explained in our own words from public newspaper reports. " \
        "Footage: Pixabay. This video is for information and education only. It is not investment advice."
    body = {"snippet": {"title": data["title"][:100], "description": desc[:4900], "tags": data.get("tags", [])[:15],
                        "categoryId": "25", "defaultLanguage": "en", "defaultAudioLanguage": "en"},
            "status": {"privacyStatus": os.environ.get("DNB_PRIVACY", "public"), "selfDeclaredMadeForKids": False,
                       "containsSyntheticMedia": False}}
    req = yt.videos().insert(part="snippet,status", body=body, media_body=MediaFileUpload(str(video), chunksize=8 << 20, resumable=True))
    resp = None
    while resp is None:
        st, resp = req.next_chunk()
        if st: print(f"upload {int(st.progress()*100)}%")
    vid = resp["id"]; print("UPLOADED https://youtu.be/" + vid)
    try:
        yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(thumb))).execute()
    except Exception as e:
        print("thumbnail not set (channel may need phone verification):", e)
    return vid

# ---------------------------------------------------------------- main
def main():
    args = sys.argv[1:]
    data = json.loads(Path(args[0]).read_text(encoding="utf-8"))
    stub = "--stub-tts" in args
    work = OUT / "work"; work.mkdir(parents=True, exist_ok=True)
    segs = [DISCLAIMER] + [s for s in data["segments"] if s.get("type") != "disclaimer"]
    if "--limit" in args: segs = segs[: int(args[args.index("--limit") + 1])]
    ctx = {"work": work, "date": data["date"], "date_txt": data.get("date_label", data["date"]), "stub": stub,
           "n_stories": sum(1 for s in segs if s.get("type", "story") == "story"), "last_layout": -1}
    parts, durs = [], []
    for i, s in enumerate(segs):
        p, dd = render_segment(i, s, ctx); parts.append(p); durs.append(dd)
        print(f"segment {i+1}/{len(segs)} {s.get('type','story')} {dd:.1f}s")
    final = OUT / f"DailyNewsBrief_{data['date']}.mp4"
    stitch_fast(parts, final); T = 0
    # chapters from real durations
    chapters, t = [], 0.0
    for s, dd in zip(segs, durs):
        label = {"disclaimer": "Disclaimer", "intro": "Intro", "markets": "Markets snapshot", "outro": "Wrap-up"}.get(s.get("type"))
        if s.get("type", "story") == "story":
            label = s.get("headline", "")
        if s.get("type") == "transition":
            label = None
        if label:
            chapters.append(f"{fmt_ts(t)} {label}")
        t += dd - T
    if chapters: chapters[0] = "0:00 " + chapters[0].split(" ", 1)[1]
    total = duration(final); print(f"FINAL {final} {total/60:.1f} min")
    thumb = OUT / "thumb.jpg"; thumbnail(data, thumb)
    (OUT / "chapters.txt").write_text("\n".join(chapters))
    if "--no-upload" not in args and os.environ.get("YT_REFRESH_TOKEN"):
        upload(final, thumb, data, chapters)
    else:
        print("upload skipped")

if __name__ == "__main__":
    main()
