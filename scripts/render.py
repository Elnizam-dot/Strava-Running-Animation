#!/usr/bin/env python3
"""Turn a running GPX into a vertical (1080x1920) animated MP4."""
import argparse, bisect, datetime as dt, functools, io, math, os, shutil, subprocess, sys
import urllib.request, xml.etree.ElementTree as ET
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

W, H, FPS = 1080, 1920, 30
ORANGE, WHITE, GREY = (252, 82, 0), (255, 255, 255), (170, 170, 178)
ESRI = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
ESRI_CREDIT = "Imagery © Esri, Maxar, Earthstar Geographics"
TEXT = {
    "id": dict(interval="INTERVAL", pace="PACE /KM", dist="JARAK", adist="JARAK AKTIF", time="WAKTU",
               rest="ISTIRAHAT", run="WAKTU LARI", avg="PACE RATA²", temp="SUHU", per="PACE PER INTERVAL",
               total="Total durasi {} termasuk istirahat",
               months="Januari Februari Maret April Mei Juni Juli Agustus September Oktober November Desember"),
    "en": dict(interval="INTERVAL", pace="PACE /KM", dist="DISTANCE", adist="ACTIVE DIST.", time="TIME",
               rest="REST", run="MOVING TIME", avg="AVG PACE", temp="TEMP", per="PACE PER INTERVAL",
               total="Elapsed {} including rest",
               months="January February March April May June July August September October November December"),
}

def args():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("gpx")
    a.add_argument("-o", "--out", default="run.mp4")
    a.add_argument("--title", help="default: track name in the GPX")
    a.add_argument("--place", default="", help="subtitle on the intro, e.g. 'Balikpapan, Kalimantan Timur'")
    a.add_argument("--utc-offset", type=float, help="hours; default: estimated from longitude")
    a.add_argument("--lang", choices=TEXT, default="id")
    a.add_argument("--gap", type=float, default=20, help="seconds without a point that count as a pause")
    a.add_argument("--seconds", type=float, default=30, help="length of the running part of the video")
    a.add_argument("--tiles", default="esri", help="'esri', 'none', or a URL template with {z} {x} {y}")
    a.add_argument("--credit", help="map attribution for a custom tile URL")
    a.add_argument("--music", help="audio file you have the right to use")
    a.add_argument("--music-start", type=float, default=0, help="seconds into the audio file")
    return a.parse_args()

def haversine(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a["lat"], a["lon"], b["lat"], b["lon"]))
    h = math.sin((la2-la1)/2)**2 + math.cos(la1)*math.cos(la2)*math.sin((lo2-lo1)/2)**2
    return 12742000*math.asin(math.sqrt(h))

def world(lat, lon):
    """Web Mercator, both axes in 0..1."""
    return (lon+180)/360, (1-math.asinh(math.tan(math.radians(lat)))/math.pi)/2

def load(path):
    root = ET.parse(path).getroot()
    pts, name = [], None
    for el in root.iter():
        tag = el.tag.rsplit("}", 1)[-1]
        if tag == "name" and name is None:
            name = el.text
        if tag != "trkpt":
            continue
        p = {"lat": float(el.get("lat")), "lon": float(el.get("lon"))}
        for e in el.iter():
            t = e.tag.rsplit("}", 1)[-1]
            if t in ("cad", "atemp", "hr", "power", "PowerInWatts") and e.text:
                p["power" if t == "PowerInWatts" else t] = float(e.text)
            if t == "time":
                d = dt.datetime.fromisoformat(e.text.strip().replace("Z", "+00:00"))
                p["t"] = (d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)).timestamp()
        if "t" in p:
            p["x"], p["y"] = world(p["lat"], p["lon"])
            pts.append(p)
    if len(pts) < 2:
        sys.exit("This GPX has no timed track points. Export the recorded activity, not a planned route.")
    pts.sort(key=lambda p: p["t"])
    return pts, name or "Morning Run"

@functools.lru_cache(maxsize=None)
def font(size, weight="Bold"):
    bold = weight != "Regular"
    for f in (f"/usr/share/fonts/opentype/inter/InterDisplay-{weight}.otf",
              "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf",
              "arialbd.ttf" if bold else "arial.ttf",
              "/System/Library/Fonts/Supplemental/Arial Bold.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            pass
    return ImageFont.load_default(size)

def text(d, x, y, s, size, fill=WHITE, weight="Bold", anchor="ls"):
    d.text((x, y), s, font=font(size, weight), fill=fill, anchor=anchor)

class Map:
    def __init__(self, template):
        self.template = None if template == "none" else ESRI if template == "esri" else template
        self.failed = 0

    @functools.lru_cache(maxsize=1500)
    def tile(self, z, x, y):
        url = self.template.format(z=z, x=x, y=y)
        req = urllib.request.Request(url, headers={"User-Agent": "gpx-run-animation/1.0"})
        for _ in range(3):
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    return Image.open(io.BytesIO(r.read())).convert("RGB").resize((256, 256))
            except OSError:
                pass
        self.failed += 1
        if self.failed > 20:
            sys.exit("Map tiles keep failing. Check network access, or rerun with --tiles none.")
        return Image.new("RGB", (256, 256), (24, 26, 30))

    def view(self, box):
        """box is (x0, y0, x1, y1) in world units; returns a W x H image."""
        if not self.template:
            return Image.new("RGBA", (W, H), (22, 24, 30, 255))
        z = max(1, min(18, math.ceil(math.log2(W/(box[2]-box[0])/256))))
        n = 256*2**z
        px = [v*n for v in box]
        tx0, ty0 = int(px[0]//256), int(px[1]//256)
        tx1, ty1 = int(px[2]//256), int(px[3]//256)
        canvas = Image.new("RGB", ((tx1-tx0+1)*256, (ty1-ty0+1)*256))
        for tx in range(tx0, tx1+1):
            for ty in range(ty0, ty1+1):
                canvas.paste(self.tile(z, tx % 2**z, ty), ((tx-tx0)*256, (ty-ty0)*256))
        im = canvas.transform((W, H), Image.EXTENT,
                              (px[0]-tx0*256, px[1]-ty0*256, px[2]-tx0*256, px[3]-ty0*256), Image.BILINEAR)
        im = ImageEnhance.Brightness(ImageEnhance.Color(im).enhance(.65)).enhance(.62)
        return im.convert("RGBA")

def pace(speed):
    if speed < .5:
        return "--:--"
    s = round(1000/speed)
    return f"{s//60}:{s % 60:02d}"

def mmss(s):
    s = int(s)
    return f"{s//3600}:{s//60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s//60}:{s % 60:02d}"

def ease(u):
    u = min(max(u, 0), 1)
    return u*u*(3-2*u)

def mean(values):
    return sum(values)/len(values) if values else None

def ffmpeg_path():
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        sys.exit("ffmpeg not found: install ffmpeg, or `pip install imageio-ffmpeg`.")

def main():
    A = args()
    L = TEXT[A.lang]
    if A.music and not os.path.isfile(A.music):
        sys.exit(f"Music file not found: {A.music}")
    P, name = load(A.gpx)
    title = (A.title or name).upper()

    # split at pauses; distance only accumulates inside a segment
    S = [[P[0]]]
    for a, b in zip(P, P[1:]):
        if b["t"]-a["t"] > A.gap:
            S.append([b])
        else:
            S[-1].append(b)
    S = [s for s in S if len(s) > 1 and s[-1]["t"]-s[0]["t"] >= 5]
    if not S:
        sys.exit("No continuous running found; try a larger --gap.")
    info, done = [], 0.0
    for s in S:
        d = 0.0
        s[0]["d"] = 0.0
        for a, b in zip(s, s[1:]):
            d += haversine(a, b)
            b["d"] = d
        info.append(dict(T=[p["t"] for p in s], dur=s[-1]["t"]-s[0]["t"], dist=d, before=done))
        done += d
    N = len(S)
    total_d, total_t = done, sum(i["dur"] for i in info)
    elapsed = P[-1]["t"]-P[0]["t"]
    active = [p for s in S for p in s]
    cads = [p["cad"] for p in active if p.get("cad", 0) > 20]
    cad_mult = 2 if cads and sorted(cads)[len(cads)//2] < 120 else 1  # one-leg rpm -> steps per minute

    def at(k, t, key):
        s, T = S[k], info[k]["T"]
        j = min(max(bisect.bisect_right(T, t), 1), len(s)-1)
        a, b = s[j-1], s[j]
        u = min(max((t-a["t"])/max(b["t"]-a["t"], 1e-6), 0), 1)
        va, vb = a.get(key, b.get(key, 0)), b.get(key, a.get(key, 0))
        return va+(vb-va)*u

    def speed(k, t):
        T = info[k]["T"]
        a, b = max(t-5, T[0]), min(t+5, T[-1])
        if b-a < 8:
            a, b = max(b-8, T[0]), min(a+8, T[-1])
        return (at(k, b, "d")-at(k, a, "d"))/max(b-a, 1e-6)

    step = max(1.0, total_t/1500)
    samples = []
    for k, i in enumerate(info):
        ts = [i["T"][0]+j*step for j in range(int(i["dur"]/step)+1)]
        if ts[-1] < i["T"][-1]:
            ts.append(i["T"][-1])
        samples.append([(t, at(k, t, "x"), at(k, t, "y"), speed(k, t)) for t in ts])
    speeds = sorted(v for s in samples for *_, v in s)
    slow, fast = speeds[len(speeds)//20], speeds[len(speeds)*19//20]

    def colour(v):
        u = min(max((v-slow)/max(fast-slow, .3), 0), 1)
        stops = [(255, 196, 0), ORANGE, (255, 20, 100)]
        a, b, u = (stops[0], stops[1], u*2) if u < .5 else (stops[1], stops[2], u*2-1)
        return tuple(int(x+(y-x)*u) for x, y in zip(a, b))
    trail = [[(t, x, y, colour(v)) for t, x, y, v in s] for s in samples]

    xs, ys = [p["x"] for p in P], [p["y"] for p in P]
    mid_lat = mean([p["lat"] for p in P])
    metre = 1/(40075016*math.cos(math.radians(mid_lat)))  # world units per metre
    w, h = max(max(xs)-min(xs), 120*metre), max(max(ys)-min(ys), 120*metre)
    follow = W/min(max(max(w, h)/metre*.7, 300), 1200)/metre  # screen px per world unit
    overview = ((min(xs)+max(xs))/2, (min(ys)+max(ys))/2, min(900/w, 900/h))
    end_cam = (overview[0], overview[1], min(900/w, 720/h))

    world_map = Map(A.tiles)
    credit = ESRI_CREDIT if A.tiles == "esri" else "" if A.tiles == "none" else A.credit
    if credit is None:
        sys.exit("A custom tile URL needs --credit with its attribution.")

    alpha = Image.new("L", (1, H))
    for y in range(H):
        alpha.putpixel((0, y), int(max(235*max(0, 1-y/420), 245*min(1, max(0, (y-1220)/360)))))
    shade = Image.new("RGBA", (W, H), (8, 8, 12, 0))
    shade.putalpha(alpha.resize((W, H)))

    offset = A.utc_offset if A.utc_offset is not None else round(P[0]["lon"]/15)
    when = dt.datetime.fromtimestamp(P[0]["t"], dt.timezone(dt.timedelta(hours=offset)))
    kind = "Interval Run" if N > 1 else "Run"
    subtitle = f"{when.day} {L['months'].split()[when.month-1]} {when.year}  •  {when:%H.%M}  •  {kind}"

    def fit(s, size, width, weight="Bold"):
        while size > 20 and font(size, weight).getlength(s) > width:
            size -= 2
        return size

    def header(im):
        d = ImageDraw.Draw(im)
        d.rounded_rectangle([60, 72, 72, 196], 6, fill=ORANGE)
        text(d, 96, 130, title, fit(title, 62, 940, "ExtraBold"), weight="ExtraBold")
        text(d, 96, 188, subtitle, 32, GREY, "Medium")
        if credit:
            text(d, W-20, H-14, credit, 20, (150, 150, 155), "Regular", "rs")

    def scene(cam, upto, cur=None, pulse=0, ty=840):
        cx, cy, z = cam
        box = (cx-W/2/z, cy-ty/z, cx+W/2/z, cy+(H-ty)/z)
        im = world_map.view(box)

        def scr(x, y):
            return (x-box[0])*z, (y-box[1])*z
        line = Image.new("RGBA", (W*2, H*2))
        d = ImageDraw.Draw(line)
        for k, tmax in upto:
            pts = [(scr(x, y), c) for t, x, y, c in trail[k] if t <= tmax]
            if cur and k == cur[0]:
                pts.append((scr(at(k, tmax, "x"), at(k, tmax, "y")), colour(speed(k, tmax))))
            for (a, _), (b, c) in zip(pts, pts[1:]):
                d.line([a[0]*2, a[1]*2, b[0]*2, b[1]*2], fill=c+(255,), width=22)
                d.ellipse([b[0]*2-11, b[1]*2-11, b[0]*2+11, b[1]*2+11], fill=c+(255,))
        line = line.resize((W, H), Image.LANCZOS)
        glow = line.resize((W//4, H//4)).filter(ImageFilter.GaussianBlur(6)).resize((W, H))
        for layer in (glow, glow, line):
            im.alpha_composite(layer)
        if cur:
            k, t = cur
            x, y = scr(at(k, t, "x"), at(k, t, "y"))
            o = Image.new("RGBA", (W, H))
            d = ImageDraw.Draw(o)
            r = 22+55*pulse
            d.ellipse([x-r, y-r, x+r, y+r], outline=(255, 255, 255, int(200*(1-pulse))), width=5)
            d.ellipse([x-21, y-21, x+21, y+21], fill=WHITE)
            d.ellipse([x-13, y-13, x+13, y+13], fill=ORANGE)
            im.alpha_composite(o)
        im.alpha_composite(shade)
        header(im)
        return im

    def hud(im, k, t):
        d = ImageDraw.Draw(im)
        i, el = info[k], t-info[k]["T"][0]
        slot = (960+12)/N
        gap = min(12, slot*.2)
        for j in range(N):
            x = 60+j*slot
            d.rounded_rectangle([x, 1420, x+slot-gap, 1434], min(7, (slot-gap)/2), fill=(70, 70, 78))
            u = 1 if j < k else el/i["dur"] if j == k else 0
            if u > 0:
                width = max(1, (slot-gap)*min(u, 1))
                d.rounded_rectangle([x, 1420, x+width, 1434], min(7, width/2), fill=ORANGE)
        if N > 1:
            text(d, 60, 1500, f"{L['interval']} {k+1} / {N}", 36, ORANGE, "ExtraBold")
        text(d, W-60, 1500, f"total {mmss(t-P[0]['t'])}", 32, GREY, "Medium", "rs")
        text(d, 60, 1545, L["pace"], 28, GREY, "SemiBold")
        text(d, 50, 1700, pace(speed(k, t)), 176, weight="ExtraBold")
        km = f"{(i['before']+at(k, t, 'd'))/1000:.2f}"
        text(d, 640, 1545, L["adist"] if N > 1 else L["dist"], 28, GREY, "SemiBold")
        text(d, 640, 1650, km, 104)
        text(d, 656+font(104).getlength(km), 1650, "km", 40, GREY)
        cells = [(L["time"], mmss(el))]
        for key, label, mult in (("hr", "HEART RATE", 1), ("cad", "CADENCE spm", cad_mult), ("power", "POWER W", 1)):
            if any(key in p for p in active):
                cells.append((label, f"{at(k, t, key)*mult:.0f}"))
        cw = 960/len(cells)
        for j, (label, v) in enumerate(cells):
            text(d, 60+j*cw, 1775, label, 26, GREY, "SemiBold")
            text(d, 60+j*cw, 1850, v, 66)

    silent = A.out + ".silent.mp4" if A.music else A.out
    ff = subprocess.Popen(
        [ffmpeg_path(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
         "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-crf", "19", "-pix_fmt", "yuv420p",
         "-movflags", "+faststart", "-f", "mp4", silent], stdin=subprocess.PIPE)
    frames = 0

    def put(im):
        nonlocal frames
        ff.stdin.write(im.convert("RGB").tobytes())
        frames += 1

    # intro
    start = (S[0][0]["x"], S[0][0]["y"], follow)
    for f in range(75):
        u = ease((f-35)/40)
        im = scene(tuple(a+(b-a)*u for a, b in zip(overview, start)), [])
        d = ImageDraw.Draw(im)
        head = f"{N} INTERVAL" if N > 1 else f"{total_d/1000:.2f} KM"
        text(d, W/2, 1600, head, 120, weight="ExtraBold", anchor="ms")
        if A.place:
            text(d, W/2, 1690, A.place, fit(A.place, 40, 960, "Medium"), GREY, "Medium", "ms")
        put(im)

    cam = list(start)
    full = [(k, math.inf) for k in range(N)]
    rest_frames = max(12, min(36, int(FPS*8/max(N-1, 1))))
    for k, s in enumerate(S):
        a, b = s[0]["t"], s[-1]["t"]
        if k:
            rest = a-S[k-1][-1]["t"]
            c0 = tuple(cam)
            for f in range(rest_frames):
                u = ease(f/(rest_frames-6))
                cam = [c0[0]+(s[0]["x"]-c0[0])*u, c0[1]+(s[0]["y"]-c0[1])*u,
                       follow*(1-.23*math.sin(math.pi*u))]
                im = scene(cam, full[:k])
                d = ImageDraw.Draw(im)
                p = info[k-1]
                text(d, W/2, 1560, L["rest"], 44, ORANGE, "ExtraBold", "ms")
                text(d, W/2, 1720, mmss(rest*min(1, f/(rest_frames-8))), 170, weight="ExtraBold", anchor="ms")
                text(d, W/2, 1820, f"Interval {k}:  {p['dist']:.0f} m  •  {mmss(p['dur'])}  •  "
                     f"{pace(p['dist']/p['dur'])} /km", 36, GREY, "Medium", "ms")
                put(im)
        count = max(30, int(A.seconds*FPS*info[k]["dur"]/total_t))
        for f in range(count+1):
            t = a+(b-a)*f/count
            cam[0] += (at(k, t, "x")-cam[0])*.12
            cam[1] += (at(k, t, "y")-cam[1])*.12
            cam[2] = follow
            im = scene(cam, full[:k]+[(k, t)], (k, t), (frames % 24)/24)
            hud(im, k, t)
            put(im)

    # outro
    stats = [(L["adist"] if N > 1 else L["dist"], f"{total_d/1000:.2f} km"), (L["run"], mmss(total_t)),
             (L["avg"], f"{pace(total_d/total_t)} /km")]
    for key, label, unit, mult in (("hr", "HEART RATE", " bpm", 1), ("cad", "CADENCE", " spm", cad_mult),
                                   ("power", "POWER", " W", 1), ("atemp", L["temp"], " °C", 1)):
        v = mean([p[key] for p in active if key in p and (key != "cad" or p[key] > 20)])
        if v is not None:
            stats.append((label, f"{v*mult:.0f}{unit}"))
    # chart: intervals if there are 2..10 of them, otherwise km splits of a continuous run
    bars, heading = [], L["per"]
    if 2 <= N <= 10:
        bars = [(i["dist"]/i["dur"], f"{i['dist']:.0f} m") for i in info]
    elif N == 1 and total_d >= 2000:
        heading = "SPLIT /KM"
        T = info[0]["T"]
        marks, j = [T[0]], 1
        for p in S[0]:
            while p["d"] >= j*1000:
                marks.append(p["t"])
                j += 1
        bars = [(1000/max(b-a, 1), f"km {n+1}") for n, (a, b) in enumerate(zip(marks, marks[1:]))][:10]
    c0 = tuple(cam)
    for f in range(210):
        u = ease(f/60)
        im = scene(tuple(a+(b-a)*u for a, b in zip(c0, end_cam)), full, ty=int(840-270*u))
        o = Image.new("RGBA", (W, H))
        d = ImageDraw.Draw(o)
        d.rounded_rectangle([40, 1010, 1040, 1885], 36, fill=(14, 14, 18, 236))
        for j, (label, v) in enumerate(stats[:6]):
            x, y = 90+(j % 3)*320, 1080+(j//3)*140
            text(d, x, y, label, 26, GREY, "SemiBold")
            text(d, x, y+70, v, fit(v, 60, 300))
        if bars:
            text(d, 90, 1400, heading, 30, ORANGE, "ExtraBold")
            best = max(v for v, _ in bars)
            grow, slot = ease((f-60)/45), 924/max(len(bars), 7)
            for j, (v, label) in enumerate(bars):
                x, bh, bw = 90+j*slot, 300*(v/best)**2.5*grow, slot-24
                d.rounded_rectangle([x, 1780-bh, x+bw, 1788], 10, fill=ORANGE if v == best else (110, 110, 122))
                text(d, x+bw/2, 1765-bh, pace(v), fit(pace(v), 34, slot-6), anchor="ms")
                text(d, x+bw/2, 1825, label, fit(label, 26, slot-6, "Medium"), GREY, "Medium", "ms")
        if N > 1:
            text(d, 540, 1865, L["total"].format(mmss(elapsed)), 26, GREY, "Medium", "ms")
        a = ease((f-35)/30)
        o.putalpha(o.getchannel("A").point(lambda v: int(v*a)))
        im.alpha_composite(o)
        put(im)
    ff.stdin.close()
    if ff.wait():
        sys.exit("ffmpeg failed while encoding.")

    length = frames/FPS
    if A.music:
        subprocess.run(
            [ffmpeg_path(), "-y", "-loglevel", "error", "-i", silent, "-ss", str(A.music_start), "-i", A.music,
             "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
             "-af", f"apad,afade=t=in:d=1,afade=t=out:st={length-2:.2f}:d=2", "-t", f"{length:.3f}", A.out],
            check=True)
        os.remove(silent)
    print(f"{A.out}: {length:.1f}s | segments {N} | {total_d/1000:.2f} km | moving {mmss(total_t)} | "
          f"elapsed {mmss(elapsed)} | {pace(total_d/total_t)} /km | UTC{offset:+g}")
    if world_map.failed:
        print(f"warning: {world_map.failed} map tiles failed and were left blank")

if __name__ == "__main__":
    main()
