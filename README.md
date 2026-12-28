# Strava-Running-Animation

A [Claude](https://claude.com) skill that turns your run's GPX file into an animated vertical video:
satellite map, speed-coloured route, live pace and stats, interval detection and a summary card.

<p align="center"><img src="docs/demo.gif" width="300" alt="Animasi contoh"></p>

![Pembuka, animasi lari, dan ringkasan](docs/preview.jpg)

<sub>Contoh dari data buatan. Imagery © Esri, Maxar, Earthstar Geographics.</sub>

## Pakai dengan Claude (Bahasa Indonesia)

1. Export aktivitasmu dari Strava sebagai GPX.
2. Kirim file GPX itu ke Claude Code, lalu tulis:

   > Clone repo ini dan ikuti SKILL.md-nya, buatkan animasi lari dari GPX saya.
   > https://github.com/Elnizam-dot/Strava-Running-Animation

Supaya skill-nya selalu tersedia:

```bash
git clone https://github.com/Elnizam-dot/Strava-Running-Animation ~/.claude/skills/strava-running-animation
```

Di claude.ai: download repo sebagai ZIP, lalu upload di pengaturan Skills (perlu code execution aktif).
Peta satelit butuh akses jaringan ke `server.arcgisonline.com`; tanpa itu pakai `--tiles none`.

## Run it yourself

```bash
pip install pillow imageio-ffmpeg
python3 scripts/render.py activity.gpx -o run.mp4 --title "Morning Run" --utc-offset 7
```

No GPX handy? `python3 scripts/make_sample.py sample.gpx` writes a synthetic one.

## Notes

- Your video shows where you run. Think before posting it, and never commit your GPX to a public repo.
- Satellite imagery: Esri, Maxar, Earthstar Geographics. Their terms apply; keep the attribution.
- Not affiliated with or endorsed by Strava.

## License

MIT
