"""India Money Decoded - YouTube Shorts maker.

Turns each story of a daily script (scripts/YYYY-MM-DD.json) into its own vertical 9:16 short:
  1. Disclaimer card (2 s, silent)
  2. "Top news of the day" card (1 s, silent)
  3. The story: stock footage + narrated, highlighted caption bullets
  4. End card: "For more such news, subscribe to our channel" (spoken)
Usage:
    python engine/shorts.py scripts/2026-12-12.json --ranks 3 [--stub-tts] [--no-upload] [--privacy private]
    --ranks accepts a comma list (3,5,9) or "all".
"""
import json, os, sys, wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import render as R
from PIL import Image, ImageDraw, ImageFilter

SW, SH, FPS = 1080, 1920, 30
OUT = Path("build_shorts")
DISC_SEC, TOP_SEC = 2.0, 1.0
END_LINE = "For more such news, subscribe to our channel."
VOICES = R.VOICES

def chrome(d, date_txt):
    d.rectangle([54, 60, 70, 126], fill=(230, 80, 40))
    d.text((88, 58), R.CHANNEL, font=R.font(38), fill="white")
    d.text((88, 106), date_txt, font=R.font(26, False), fill=(205, 210, 220))

def gradient(color, path):
    img = Image.new("RGB", (SW, SH), (12, 16, 28)); d = ImageDraw.Draw(img)
    for i in range(0, SH, 6):
        a = i / SH
        d.line([(0, i), (SW, i - 300)], fill=tuple(int(12 + c * 0.35 * a) for c in color), width=6)
    img.filter(ImageFilter.GaussianBlur(30)).save(path)
    return path

def centered(d, text, f, y, fill="white", width=SW - 160):
    for ln in R.wrap(d, text, f, width):
        w = d.textlength(ln, font=f); d.text(((SW - w) / 2, y), ln, font=f, fill=fill); y += int(f.size * 1.3)
    return y

def card_disclaimer(date_txt, path):
    img = Image.new("RGB", (SW, SH), (6, 10, 20)); d = ImageDraw.Draw(img); chrome(d, date_txt)
    col = (235, 150, 20)
    d.rectangle([80, 520, 96, 1330], fill=col)
    d.text((130, 520), "DISCLAIMER", font=R.font(100), fill=col)
    y = 700
    for ln in R.DISCLAIMER_LINES:
        for part in R.wrap(d, ln, R.font(52, False), SW - 220):
            d.text((130, y), part, font=R.font(52, False), fill="white"); y += 72
        y += 36
    img.save(path)

def card_top(seg, date_txt, path):
    img = Image.new("RGB", (SW, SH), (6, 10, 20)); d = ImageDraw.Draw(img); chrome(d, date_txt)
    col = R.accent(seg.get("section"))
    d.rectangle([80, 760, 96, 1160], fill=col)
    d.text((130, 760), "TOP NEWS", font=R.font(120), fill="white")
    d.text((130, 910), "OF THE DAY", font=R.font(120), fill=col)
    d.text((130, 1080), date_txt, font=R.font(46, False), fill=(205, 210, 220))
    img.save(path)

def card_end(date_txt, path):
    img = Image.new("RGB", (SW, SH), (6, 10, 20)); d = ImageDraw.Draw(img); chrome(d, date_txt)
    y = centered(d, "For more such news", R.font(84), 700)
    y = centered(d, "subscribe to our channel", R.font(84), y, fill=(230, 80, 40))
    d.rounded_rectangle([240, y + 80, SW - 240, y + 230], 40, fill=(220, 30, 30))
    centered(d, "SUBSCRIBE", R.font(80), y + 108)
    centered(d, R.CHANNEL, R.font(46, False), y + 330, fill=(205, 210, 220))
    centered(d, "Information only. Not investment advice.", R.font(34, False), SH - 160, fill=(170, 175, 190))
    img.save(path)

def story_overlay(seg, sent, k, n, date_txt, path):
    img = Image.new("RGBA", (SW, SH), (0, 0, 0, 0)); d = ImageDraw.Draw(img)
    col = R.accent(seg.get("section"))
    # solid black top panel: channel + tag + headline
    f_hl, hl_lines, _ = R.fit_lines(d, seg.get("headline", ""), 70, SW - 120, 3, True)
    hh = 170 + 40 + int(f_hl.size * 1.25) * min(3, len(hl_lines)) + 40
    d.rectangle([0, 0, SW, hh], fill=(6, 10, 20, 250)); d.rectangle([0, hh, SW, hh + 8], fill=col + (255,))
    chrome(d, date_txt)
    d.text((54, 160), f"{seg.get('section','News').upper()}  ·  {int(seg.get('rank',0)):02d}/30", font=R.font(30), fill=col)
    y = 215
    for ln in hl_lines[:3]:
        d.text((54, y), ln, font=f_hl, fill="white"); y += int(f_hl.size * 1.25)
    # solid black caption panel at the bottom: current sentence, white text
    f, lines, _ = R.fit_lines(d, sent, 50, SW - 170, 8, True)
    lh = int(f.size * 1.32); ph = lh * len(lines) + 70
    y0 = SH - 200 - ph
    d.rounded_rectangle([40, y0, SW - 40, SH - 200], 24, fill=(6, 10, 20, 250))
    d.rectangle([40, y0, 52, SH - 200], fill=col + (255,))
    y = y0 + 35
    for ln in lines:
        d.text((90, y), ln, font=f, fill="white"); y += lh
    # progress dots
    for j in range(n):
        d.ellipse([SW // 2 - n * 18 + j * 36, SH - 120, SW // 2 - n * 18 + j * 36 + 18, SH - 102],
                  fill=(col + (255,)) if j == k else (255, 255, 255, 70))
    img.save(path)

def mux(parts_cmd_out):
    R.run(parts_cmd_out)

def silent_card(png, sec, out):
    R.run(["ffmpeg", "-y", "-loop", "1", "-t", f"{sec}", "-i", str(png), "-f", "lavfi", "-t", f"{sec}",
           "-i", "anullsrc=r=48000:cl=stereo", "-vf", f"fps={FPS},format=yuv420p", "-shortest",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-r", str(FPS),
           "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2", str(out)])

def voiced_card(png, wav, out):
    dur = R.wav_dur(wav) + 0.4
    R.run(["ffmpeg", "-y", "-loop", "1", "-t", f"{dur:.2f}", "-i", str(png), "-i", str(wav),
           "-vf", f"fps={FPS},format=yuv420p", "-af", "apad", "-t", f"{dur:.2f}",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-r", str(FPS),
           "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2", str(out)])

def story_clip(seg, date_txt, wd, stub, tag):
    rank = int(seg.get("rank", 1))
    voice = seg.get("voice") or VOICES[(rank - 1) % len(VOICES)]
    sents = R.sentences(seg["script"])
    parts = []
    for k, t in enumerate(sents):
        ap = wd / f"{tag}_a{k:02d}.wav"; R.tts(t, ap, stub, R.SPEED, voice); parts.append(ap)
    sd = [R.wav_dur(p) for p in parts]
    audio = wd / f"{tag}_audio.wav"; R.concat_wavs(parts, audio)
    dur = sum(sd) + 0.2
    frames = []
    for k, t in enumerate(sents):
        fp = wd / f"{tag}_o{k:02d}.png"; story_overlay(seg, t, k, len(sents), date_txt, fp); frames.append(fp)
    rows = ["ffconcat version 1.0"]
    for k, fp in enumerate(frames):
        dk = sd[k] if k < len(frames) - 1 else dur - sum(sd[:k])
        rows += [f"file '{fp.resolve()}'", f"duration {max(0.05, dk):.3f}"]
    rows.append(f"file '{frames[-1].resolve()}'")
    lst = wd / f"{tag}_ov.txt"; lst.write_text("\n".join(rows) + "\n")
    qs = seg.get("visuals") or ([seg["visual"]] if seg.get("visual") else [])
    bg = R.footage(qs, f"short-{seg.get('rank')}", wd, f"short {rank:02d} {seg.get('headline','')}"[:90]) if qs else None
    out = wd / f"{tag}_story.mp4"
    pan = "crop=1080:1920:'(in_w-out_w)/2+sin(t/6)*70':'(in_h-out_h)/2'"
    if bg:
        inputs = ["-stream_loop", "-1", "-i", str(bg)]
        vf = f"[0:v]scale=1200:2000:force_original_aspect_ratio=increase,{pan},eq=brightness=-0.10:saturation=0.8,fps={FPS}[b]"
    else:
        g = wd / f"{tag}_g.png"; gradient(R.accent(seg.get("section")), g)
        inputs = ["-loop", "1", "-i", str(g)]
        vf = f"[0:v]fps={FPS}[b]"
    fo = max(0.1, dur - 0.25)
    fc = (vf + f";[1:v]fps={FPS},format=rgba[o];[b][o]overlay=0:0:format=auto,format=yuv420p[v];"
          f"[2:a]afade=in:st=0:d=0.1,apad,aresample=48000,aformat=channel_layouts=stereo[a]")
    R.run(["ffmpeg", "-y", *inputs, "-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(audio),
           "-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-t", f"{dur:.2f}",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-r", str(FPS),
           "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2", str(out)])
    return out

def build_short(seg, data, wd, stub):
    rank = int(seg.get("rank", 1)); tag = f"r{rank:02d}"
    date_txt = data.get("date_label", data["date"])
    p1 = wd / f"{tag}_c1.png"; card_disclaimer(date_txt, p1)
    p2 = wd / f"{tag}_c2.png"; card_top(seg, date_txt, p2)
    p4 = wd / f"{tag}_c4.png"; card_end(date_txt, p4)
    c1, c2, c4 = wd / f"{tag}_c1.mp4", wd / f"{tag}_c2.mp4", wd / f"{tag}_c4.mp4"
    silent_card(p1, DISC_SEC, c1); silent_card(p2, TOP_SEC, c2)
    ew = wd / f"{tag}_end.wav"; R.tts(END_LINE, ew, stub, R.SPEED, VOICES[-1]); voiced_card(p4, ew, c4)
    c3 = story_clip(seg, date_txt, wd, stub, tag)
    final = OUT / f"short_{data['date']}_{rank:02d}.mp4"
    lst = wd / f"{tag}_list.txt"
    lst.write_text("".join(f"file '{p.resolve()}'\n" for p in (c1, c2, c3, c4)))
    R.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(final)])
    return final

def meta(seg, data):
    hl = seg.get("headline", "").strip()
    title = f"{hl} | India Money Decoded"
    if len(title) > 95: title = hl[:95]
    kn = seg.get("key_numbers") or []
    desc = (f"{hl}\n\n{seg.get('why','').strip()}\n\n"
            + ("Key numbers: " + " | ".join(kn) + "\n\n" if kn else "")
            + f"Source reports: {seg.get('source','newspaper reports')}\n"
            + (f"Full daily brief: {os.environ['FULL_VIDEO_URL']}\n" if os.environ.get("FULL_VIDEO_URL") else "")
            + "\nSubscribe to India Money Decoded for a clear, neutral summary of India's business news every day.\n\n"
            "#Shorts #IndiaMoneyDecoded #BusinessNews #StockMarket #India\n\n"
            "Narration is AI-generated; stories are summarised in our own words from public newspaper reports. "
            "Footage: Pixabay. For information and education only. Not investment advice.")
    tags = ["shorts", "India business news", "India Money Decoded"] + [t for t in data.get("tags", []) if t][:8]
    return title, desc[:4900], tags[:15]

def upload(video, seg, data, privacy):
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    cs = json.loads(os.environ["GOOGLE_CLIENT_SECRET_JSON"]); cs = cs.get("web") or cs.get("installed")
    creds = Credentials(None, refresh_token=os.environ["YT_REFRESH_TOKEN"], token_uri=cs["token_uri"],
                        client_id=cs["client_id"], client_secret=cs["client_secret"],
                        scopes=["https://www.googleapis.com/auth/youtube.upload"])
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    title, desc, tags = meta(seg, data)
    body = {"snippet": {"title": title, "description": desc, "tags": tags, "categoryId": "25",
                        "defaultLanguage": "en", "defaultAudioLanguage": "en"},
            "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False, "containsSyntheticMedia": False}}
    req = yt.videos().insert(part="snippet,status", body=body,
                             media_body=MediaFileUpload(str(video), chunksize=4 << 20, resumable=True))
    resp = None
    while resp is None:
        st, resp = req.next_chunk()
    print(f"UPLOADED rank {seg.get('rank')} https://youtube.com/shorts/{resp['id']} ({privacy})")
    return resp["id"]

def main():
    a = sys.argv[1:]
    data = json.loads(Path(a[0]).read_text(encoding="utf-8"))
    stub = "--stub-tts" in a
    privacy = a[a.index("--privacy") + 1] if "--privacy" in a else "private"
    sel = a[a.index("--ranks") + 1] if "--ranks" in a else "all"
    stories = [s for s in data["segments"] if s.get("type") == "story"]
    if sel != "all":
        want = {int(x) for x in sel.split(",") if x.strip()}
        stories = [s for s in stories if int(s.get("rank", 0)) in want]
    wd = OUT / "work"; wd.mkdir(parents=True, exist_ok=True)
    can_up = "--no-upload" not in a and os.environ.get("YT_REFRESH_TOKEN")
    for seg in stories:
        v = build_short(seg, data, wd, stub)
        print(f"BUILT {v} {R.duration(v):.1f}s")
        if can_up:
            try:
                upload(v, seg, data, privacy)
            except Exception as e:  # keep going; quota or network errors must not stop the rest
                print("UPLOAD FAILED rank", seg.get("rank"), e)
    (OUT / "footage.txt").write_text("\n".join(R.FOOTAGE_LOG) + "\n")

if __name__ == "__main__":
    main()
