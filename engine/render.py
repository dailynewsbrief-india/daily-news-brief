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
STOP = {"the", "and", "for", "with", "india", "indian", "usa", "building", "close", "view", "people", "person"}
BLOCK = {"bird", "pigeon", "animal", "wildlife", "nature", "flower", "insect", "butterfly", "bee", "dog", "cat",
         "horse", "cow", "duck", "fish", "forest", "tree", "beach", "ocean", "wave", "mountain", "waterfall", "snow",
         "sunset", "sunrise", "cloud", "garden", "leaf", "leaves", "grass", "river", "lake", "park", "rain", "christmas",
         "love", "wedding", "firework", "jellyfish", "squirrel", "fantasy", "abstract", "particle", "smoke", "fire",
         "candle", "religion", "church", "temple", "statue", "protest", "war", "soldier", "army", "gun", "weapon",
         "explosion", "halloween", "skull", "zombie", "space", "planet", "galaxy", "star", "moon", "kid", "child",
         "baby", "girl", "boy", "model", "fashion", "dance", "party", "beer", "drink", "cocktail", "sexy", "bikini",
         "bitcoin", "cryptocurrency", "crypto", "brexit", "iceberg", "arctic", "glacier", "ice", "toy", "game", "cartoon",
         "euro", "vietnam", "sicily", "italy", "glove", "gloves",
         # foreign places: an Indian story must not show another country's streets, flags or money
         "spain", "spanish", "pakistan", "pakistani", "dubai", "sheikh", "china", "chinese", "thailand", "bangkok",
         "france", "paris", "germany", "berlin", "russia", "moscow", "turkey", "istanbul", "mexico", "brazil",
         "japan", "tokyo", "korea", "ukraine", "israel", "iran", "egypt", "morocco", "indonesia", "bangladesh",
         "nepal", "philippine", "malaysia", "portugal", "greece", "croatia", "netherland", "amsterdam", "poland",
         "prague", "beijing", "shanghai", "canada", "australia"}
FOOTAGE_LOG = []

def _norm(w):
    w = w.lower()
    if len(w) > 4 and w.endswith("ies"): return w[:-3] + "y"
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"): return w[:-1]
    return w

def _words(t):
    return {_norm(w) for w in re.findall(r"[a-zA-Z]+", t or "") if w.lower() not in STOP and len(w) > 2}

def _search(key, q):
    r = requests.get("https://pixabay.com/api/videos/", params={
        "key": key, "q": q[:90], "per_page": 60, "safesearch": "true", "video_type": "film"}, timeout=30)
    return r.json().get("hits", [])

def _pick(hits, qwords, subject, india=False):
    need = 2 if len(qwords) >= 2 else 1   # every tag match must cover most of the query, not one loose word
    best = []
    for h in hits:
        if h["id"] in _used or h.get("duration", 0) < 6:
            continue
        tl = [t.strip() for t in h.get("tags", "").split(",") if t.strip()]
        tags = _words(" ".join(tl))                  # all tags: used for blocking
        main = _words(" ".join(tl[:6]))              # first tags = what the clip is really about
        top = _words(" ".join(tl[:12]))
        hit = len(top & qwords)
        if subject not in main or hit < need or (tags & (BLOCK - qwords)):
            continue
        if india and not ({"india", "indian"} & {w.lower() for w in re.findall(r"[a-zA-Z]+", " ".join(tl))}):
            continue
        best.append((hit, h.get("downloads", 0), h))
    best.sort(key=lambda x: (-x[0], -x[1]))
    return [b[2] for b in best[:6]]

def footage(queries, seed, workdir, label=""):
    """queries: list of search phrases for THIS story (best first). Returns None if nothing clearly relevant;
    the segment then uses a plain branded background instead of unrelated footage."""
    key = os.environ.get("PIXABAY_KEY")
    if not key or not queries:
        FOOTAGE_LOG.append(f"{label} | NONE (no query)"); return None
    rnd = random.Random(seed)
    for q in queries:
        try:
            subject = next((_norm(w) for w in re.findall(r"[a-zA-Z]+", q) if w.lower() not in STOP and len(w) > 2), "")
            cands = _pick(_search(key, q), _words(q), subject, "india" in q.lower())
        except Exception as e:
            print("footage error:", q, e); continue
        if not cands:
            continue
        h = rnd.choice(cands[:3]); _used.add(h["id"])
        FOOTAGE_LOG.append(f"{label} | '{q}' | tags: {h.get('tags','')} | https://pixabay.com/videos/id-{h['id']}/")
        v = h["videos"].get("large") or h["videos"].get("medium")
        if not v or not v.get("url"):
            v = h["videos"]["medium"]
        p = workdir / f"bg_{h['id']}.mp4"
        try:
            if not p.exists():
                with requests.get(v["url"], timeout=120, stream=True) as d:
                    d.raise_for_status()
                    with open(p, "wb") as f:
                        for c in d.iter_content(1 << 20): f.write(c)
            return p
        except Exception as e:
            print("download error:", e)
    FOOTAGE_LOG.append(f"{label} | NONE (nothing relevant for {queries})")
    return None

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

def title_card(title, sub, date_txt, color, path, big=True):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, H], fill=(6, 10, 20, 200)); chrome(d, date_txt)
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
        val, vs = str(it.get("value", "")), 54
        while vs > 30 and d.textlength(val, font=font(vs)) > cw - 56: vs -= 2
        d.text((x + 28, y + 82 + (54 - vs) // 2), val, font=font(vs), fill="white")
        if chg:
            ax, ay = x + 28, y + 172
            if up:
                d.polygon([(ax, ay + 22), (ax + 26, ay + 22), (ax + 13, ay)], fill=c)
            else:
                d.polygon([(ax, ay), (ax + 26, ay), (ax + 13, ay + 22)], fill=c)
            d.text((x + 66, y + 160), chg, font=font(36), fill=c)
    img.save(path)


# ---------------------------------------------------------------- captions (spoken text as highlighted bullet points)
def sentences(text):
    parts = [x.strip() for x in re.split(r'(?<=[.!?])\s+(?=[A-Z0-9"\'₹$])', (text or "").strip()) if x.strip()]
    out = []
    for x in parts:
        if out and len(out[-1].split()) < 6:
            out[-1] += " " + x
        else:
            out.append(x)
    return out or [text]

def fit_lines(d, text, size, width, max_lines, bold):
    while True:
        f = font(size, bold); lines = wrap(d, text, f, width)
        if len(lines) <= max_lines or size <= 24:
            return f, lines[:max_lines + 1], size
        size -= 2

def left_shade(img):
    sh = Image.new("L", (W, 1))
    for x in range(W):
        a = 238 if x < 1220 else max(120, int(238 - (x - 1220) * 0.3))
        sh.putpixel((x, 0), a)
    sh = sh.resize((W, H))
    black = Image.new("RGBA", (W, H), (6, 10, 20, 0)); black.putalpha(sh)
    img.alpha_composite(black)

def story_frame(seg, sents, k, date_txt, n_total, path):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
    col = accent(seg.get("section"))
    chrome(d, date_txt)
    d.rounded_rectangle([60, 130, 1240, H - 90], 20, fill=(0, 0, 0, 255))   # solid black panel behind all text; footage itself is left untouched
    tag = f"{seg.get('section','News').upper()}  ·  {int(seg.get('rank',0)):02d}/{n_total}"
    d.text((90, 150), tag, font=font(26), fill=col)
    f_hl, hl_lines, _ = fit_lines(d, seg.get("headline", ""), 52, 1700, 2, True)
    y = 190
    for ln in hl_lines[:2]:
        d.text((90, y), ln, font=f_hl, fill="white"); y += int(f_hl.size * 1.22)
    d.rectangle([90, y + 14, 290, y + 20], fill=col + (255,))
    top, bottom, bx, bw = y + 50, H - 110, 110, 1060
    # measure each bullet as active / inactive
    def lay(i, active):
        if active:
            f, lines, sz = fit_lines(d, sents[i], 40, bw - 40, 4, True)
        else:
            f = font(30, False); lines = wrap(d, sents[i], f, bw - 40)
            if len(lines) > 2:
                lines = lines[:2]; lines[1] = lines[1].rstrip(" ,.;") + "…"
        return f, lines, int(f.size * 1.3) * len(lines) + (34 if active else 22)
    start = max(0, k - 1)
    while True:
        tot, idx = 0, []
        for i in range(start, len(sents)):
            h = lay(i, i == k)[2]
            if tot + h > bottom - top:
                break
            tot += h; idx.append(i)
        if k in idx or start == k:
            break
        start += 1
    y = top
    for i in idx:
        f, lines, h = lay(i, i == k)
        lh = int(f.size * 1.3)
        if i == k:
            box = Image.new("RGBA", (W, H), (0, 0, 0, 0)); bd = ImageDraw.Draw(box)
            bd.rounded_rectangle([bx - 30, y - 10, bx + bw, y + h - 20], 16, fill=(34, 42, 62, 255))
            bd.rectangle([bx - 30, y - 10, bx - 20, y + h - 20], fill=col + (255,))
            img.alpha_composite(box); d = ImageDraw.Draw(img)
            colr = (255, 255, 255)
        else:
            colr = (195, 200, 214) if i < k else (170, 176, 192)
            d.ellipse([bx - 2, y + lh // 2 - 6, bx + 10, y + lh // 2 + 6], fill=colr)
        for ln in lines:
            d.text((bx + 26, y), ln, font=f, fill=colr); y += lh
        y += 34 if i == k else 22
    # key numbers on the right
    nums = [x for x in (seg.get("key_numbers") or []) if x and x.lower() != "not applicable"][:3]
    yn = top
    for nm in nums:
        f, lines, _ = fit_lines(d, nm, 32, 500, 2, True)
        hh = 40 + int(f.size * 1.25) * len(lines)
        d.rounded_rectangle([1300, yn, 1840, yn + hh], 18, fill=(12, 18, 32, 245)); d.rectangle([1300, yn, 1310, yn + hh], fill=col + (255,))
        ty = yn + 20
        for ln in lines:
            d.text((1332, ty), ln, font=f, fill="white"); ty += int(f.size * 1.25)
        yn += hh + 18
    src = "Source: " + seg["source"] if seg.get("source") else ""
    if src:
        tw = d.textlength(src, font=font(22, False))
        d.rounded_rectangle([W - 100 - tw, H - 68, W - 60, H - 28], 10, fill=(10, 14, 26, 235))
        d.text((W - 80 - tw, H - 62), src, font=font(22, False), fill=(200, 205, 218))
    img.save(path)

def caption_bar(base_png, text, path):
    img = Image.open(base_png).convert("RGBA"); d = ImageDraw.Draw(img)
    f, lines, _ = fit_lines(d, text, 38, W - 320, 3, True)
    lh = int(f.size * 1.3); hh = lh * len(lines) + 44
    y0 = H - 60 - hh
    d.rounded_rectangle([120, y0, W - 120, H - 60], 18, fill=(10, 14, 26, 248))
    d.rectangle([120, y0, 130, H - 60], fill=(230, 80, 40, 255))
    y = y0 + 22
    for ln in lines:
        d.text((160, y), ln, font=f, fill="white"); y += lh
    img.save(path)

def concat_wavs(paths, out):
    with wave.open(str(paths[0])) as w0:
        params = w0.getparams()
    with wave.open(str(out), "wb") as o:
        o.setparams(params)
        for p in paths:
            with wave.open(str(p)) as w:
                o.writeframes(w.readframes(w.getnframes()))

def wav_dur(p):
    with wave.open(str(p)) as w:
        return w.getnframes() / w.getframerate()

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
    audio = wd / f"a{i:03d}.wav"
    sents = [seg["script"]] if typ == "disclaimer" else sentences(seg["script"])
    if len(sents) == 1:
        tts(sents[0], audio, ctx["stub"], speed, voice); sd = [wav_dur(audio)]
    else:
        parts = []
        for k, t in enumerate(sents):
            ap = wd / f"a{i:03d}_{k:02d}.wav"; tts(t, ap, ctx["stub"], speed, voice); parts.append(ap)
        sd = [wav_dur(x) for x in parts]; concat_wavs(parts, audio)
    dur = sum(sd) + 0.15
    col = accent(seg.get("section"))
    base = wd / f"o{i:03d}.png"
    frames = []
    if typ == "story":
        for k in range(len(sents)):
            fp = wd / f"o{i:03d}_{k:02d}.png"; story_frame(seg, sents, k, date_txt, ctx["n_stories"], fp); frames.append(fp)
    else:
        if typ == "markets":
            markets_card(seg, date_txt, base)
        elif typ == "disclaimer":
            disclaimer_card(date_txt, base)
        elif typ == "intro":
            title_card(seg.get("on_screen") or "Today's top 30 business stories", seg.get("sub", ""), date_txt, (230, 80, 40), base)
        elif typ == "outro":
            title_card(seg.get("on_screen") or "Thanks for watching", "Information only. Not investment advice.", date_txt, (230, 80, 40), base, big=False)
        else:  # transition / section opener
            title_card(seg.get("section") or seg.get("on_screen", ""), seg.get("on_screen") if seg.get("section") else "", date_txt, col, base, big=False)
        if typ == "disclaimer":
            frames = [base]
        else:
            for k, t in enumerate(sents):
                fp = wd / f"o{i:03d}_{k:02d}.png"; caption_bar(base, t, fp); frames.append(fp)
    # overlay timeline: frame k shown while sentence k is spoken
    lst = wd / f"ov{i:03d}.txt"
    rows = ["ffconcat version 1.0"]
    for k, fp in enumerate(frames):
        dk = sd[k] if k < len(sd) else 0.5
        if k == len(frames) - 1:
            dk = dur - sum(sd[:k])
        rows += [f"file '{fp.resolve()}'", f"duration {max(0.05, dk):.3f}"]
    rows.append(f"file '{frames[-1].resolve()}'")
    lst.write_text("\n".join(rows) + "\n")
    ctx["timeline"].append((i, typ, sd))
    qs = seg.get("visuals") or ([seg["visual"]] if seg.get("visual") else [])
    if typ == "intro" and not qs: qs = ["mumbai skyline", "stock market chart"]
    bg = footage(qs, seed, wd, f"{i:02d} {typ} {seg.get('headline') or seg.get('on_screen') or ''}"[:90]) \
        if typ in ("story", "intro", "outro") else None
    out = wd / f"s{i:03d}.mp4"
    zoom = "scale=2112:1188,crop=1920:1080:'(in_w-out_w)/2+sin(t/5)*60':'(in_h-out_h)/2'"
    darken = "eq=brightness=-0.12:saturation=0.75:contrast=0.95"
    if bg:
        inputs = ["-stream_loop", "-1", "-i", str(bg)]
        vf = f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},{zoom},{darken},fps={FPS}[b]"
    else:
        g = wd / f"g{i:03d}.png"; gradient_bg(col, g)
        inputs = ["-loop", "1", "-i", str(g)]
        vf = f"[0:v]{zoom},fps={FPS}[b]"
    fo = max(0.1, dur - 0.3)
    fc = vf + (f";[1:v]fps={FPS},format=rgba[o];[b][o]overlay=0:0:format=auto,"
               f"fade=in:st=0:d=0.3,fade=out:st={fo:.2f}:d=0.3,format=yuv420p[v];"
               f"[2:a]afade=in:st=0:d=0.15,afade=out:st={fo:.2f}:d=0.3[a]")
    run(["ffmpeg", "-y", *inputs, "-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(audio),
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
    if "--upload-only" in args:  # publish a video already rendered and approved
        video = Path(args[args.index("--upload-only") + 1])
        chapters = (OUT / "chapters.txt").read_text().splitlines()
        thumb = OUT / "thumb.jpg"
        if not thumb.exists(): thumbnail(data, thumb)
        upload(video, thumb, data, chapters); return
    stub = "--stub-tts" in args
    work = OUT / "work"; work.mkdir(parents=True, exist_ok=True)
    segs = [DISCLAIMER] + [s for s in data["segments"] if s.get("type") != "disclaimer"]
    if "--limit" in args: segs = segs[: int(args[args.index("--limit") + 1])]
    ctx = {"work": work, "date": data["date"], "date_txt": data.get("date_label", data["date"]), "stub": stub,
           "n_stories": sum(1 for s in segs if s.get("type", "story") == "story"), "last_layout": -1, "timeline": []}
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
    # review material: one still per segment (mid second sentence), contact sheets, footage log
    pv = OUT / "previews"; pv.mkdir(exist_ok=True); t0, shots = 0.0, []
    for (i, typ, sd), dd in zip(ctx["timeline"], durs):
        if typ != "transition":
            k = min(1, len(sd) - 1)
            shots.append((t0 + sum(sd[:k]) + sd[k] * 0.6, f"{i:02d}_{typ}"))
        t0 += dd
    stills = []
    for ts, name in shots:
        p = pv / f"{name}.jpg"
        run(["ffmpeg", "-y", "-ss", f"{ts:.2f}", "-i", str(final), "-frames:v", "1", "-vf", "scale=1280:-2", "-q:v", "3", str(p)])
        stills.append(p)
    for n in range(0, len(stills), 12):
        sheet = Image.new("RGB", (1920, 1440), (0, 0, 0))
        for j, p in enumerate(stills[n:n + 12]):
            im = Image.open(p).resize((640, 360))
            sheet.paste(im, ((j % 3) * 640, (j // 3) * 360))
        sheet.save(pv / f"sheet_{n // 12 + 1}.jpg", quality=85)
    (pv / "footage.txt").write_text("\n".join(FOOTAGE_LOG) + "\n")
    (OUT / "chapters.txt").write_text("\n".join(chapters))
    if "--no-upload" not in args and os.environ.get("YT_REFRESH_TOKEN"):
        upload(final, thumb, data, chapters)
    else:
        print("upload skipped")

if __name__ == "__main__":
    main()
