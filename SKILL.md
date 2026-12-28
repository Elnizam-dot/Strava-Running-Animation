---
name: strava-running-animation
description: Turn a running activity GPX (from Strava, Garmin, Coros, etc.) into a vertical animated video with a satellite map, speed-coloured route, live pace and stats, interval detection and a summary card. Use when someone shares a GPX and asks for a running animation, a Strava animation, a route video or a Story/Reels clip of their run.
---

# Strava Running Animation

Renders a 1080x1920, 30 fps MP4 from a recorded GPX with `scripts/render.py` (in this skill's folder).

## Steps

1. Get the GPX file path. On Strava: open the activity on the web, then "..." → "Export GPX".
2. Check dependencies: Python 3.10+, `pip install pillow`, and ffmpeg (or `pip install imageio-ffmpeg`).
3. Render:

   ```bash
   python3 scripts/render.py activity.gpx -o run.mp4 \
     --title "Morning Run" --place "City, Region" --utc-offset 8 --lang id
   ```

   Set `--utc-offset` to the runner's time zone (the default is a guess from longitude).
   `--lang` is `id` or `en`; reply to the user in their language.
4. Look at a few frames before handing it over:
   `ffmpeg -ss 12 -i run.mp4 -frames:v 1 frame.png`
5. Send the video and report the numbers the script printed.

## Options

| Flag | Use |
|---|---|
| `--gap 20` | Seconds without a point that count as a pause (splits intervals) |
| `--seconds 30` | Length of the running part |
| `--tiles esri\|none\|URL` | Map source; `none` works offline and sends nothing out |
| `--music file.mp3 --music-start 65` | Add the user's own audio, faded in and out |

## Things to tell the user

- Pauses split the run into intervals, and distance, time and pace count only the recorded running.
  These can differ from the totals on Strava, so say so. If the pauses were just stops, not intervals,
  raise `--gap`.
- Music: only use an audio file the user supplies. Do not download copyrighted songs. Social apps may
  mute videos with embedded music.
- Privacy: the video shows where the person ran, often near home. Mention it before they post.
  Fetching map tiles also reveals the area to the tile provider.
- Map imagery belongs to its provider. Keep the attribution on screen and check the provider's terms
  for commercial use.

## Changing the look

Edit `scripts/render.py`: colours are near the top, the live panel is `hud()`, the summary card is in the
outro block, and labels are in `TEXT`.
