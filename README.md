# Aisha Studio

**Create, edit and share videos like a pro.** Aisha Studio turns long videos and live streams into captioned
vertical clips ready for YouTube Shorts, Instagram Reels and TikTok — free to start, with your own AI key.

Paste a YouTube, Twitch or Kick link (or upload a file), and Aisha Studio finds the moments worth clipping, cuts
them to 9:16, adds word-by-word captions and a hook, and can post them to your connected accounts. It can also
record a creator's live stream and clip the highlights while the stream is still running.

![Aisha Studio](web/brand/hero-studio.jpg)

## What it does

- **Clips from any video.** Transcribes the audio, asks an AI which moments would hold a stranger's attention and
  renders each one with captions in one of three styles.
- **Live clipping.** Records a stream into a rolling buffer and clips as it happens, using loudness, chat activity
  and the transcript.
- **Workspaces per creator.** Channels, a category (Gaming, Comedy, Music...), clip settings, posting rules and an
  activity log for each creator.
- **Posting.** Connect YouTube, Facebook, Instagram and TikTok, then queue or auto-post finished clips with spacing
  and daily caps (see [DEPLOY.md](DEPLOY.md#connecting-youtube-facebook-instagram-and-tiktok)).
- **Posting calendar.** A week or month view of every post: time, channel and category, the clip and its platforms.
  **Plan my week** lets Gemini fill it from the finished clips, keeping each channel's category in mind; the same
  plan is made locally when no AI key is set, and every post can be moved, added or cancelled by hand.
- **Post from the phone, with no setup.** Every finished clip has a **Share** button (on its card, and in the clip
  window). It puts the MP4 and its post text into Android's own share sheet, so the YouTube, Facebook, Instagram or
  TikTok app can upload it straight away. This works even before any platform app is registered on the server.
- **Edit studio.** Open any finished clip (or a demo reel) on a VN-style timeline: music, caption, sticker, video
  and colour-cut tracks; trim, split, undo/redo and 0.5×–2× speed; eight looks plus brightness, contrast, saturation
  and warmth; video and audio fades; 9:16, 4:5, 1:1 and 16:9 frames; six voice effects, three music beds, a clip and
  music mixer, and a blurred-background cutout; gold on-screen text and stickers; a live preview that keeps playing;
  and one press to let Gemini plan the whole cut. Export writes HD H.264/AAC with the same look, sound, speed, fades,
  text and stickers you saw. **VN Kit** in the toolbar shows the feature audit and what is next.
- **Real accounts.** With `AISHA_ACCOUNTS=1` (the default in this folder's `.env`) visitors sign up, confirm their
  email and sign in; everyone only sees their own videos.

### Where the AI key goes

The AI is optional; everything else works without it. To turn on clipping and auto edit, sign in as the owner and
open **AI** in the sidebar (or press **Connect Gemini** on Home, or **Connect Gemini** in the Edit studio). On a
personal install opened at `127.0.0.1` the person using it can add the key even without an admin account; set
`AISHA_AI_LOCAL=0` to keep it owner-only on a shared server. Paste a
Gemini key from <https://aistudio.google.com/apikey> (new keys start with **AQ**; older **AIza** keys still work),
press **Save & test**, and it is stored in `data/ai.json` on this machine. No key is needed to run the tests.

## Quick start

You need Python 3.10 or newer and `ffmpeg`. On Windows: `winget install Gyan.FFmpeg`. On a Mac: `brew install ffmpeg`.
On Linux: `sudo apt install ffmpeg` (Termux: `pkg install ffmpeg`).

```bash
git clone <this repository> aisha
cd aisha
python -m venv .venv
. .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m studio.server
```

Open **http://127.0.0.1:8765**. The first time, the English speech model (about 480 MB) downloads by itself;
`python -m studio.fetch_model` gets it ahead of time.

### Settings

Copy `.env.example` to `.env` to change anything. The settings used on this machine are already in `.env`:

| Setting | What it does |
|---|---|
| `AISHA_ACCOUNTS=1` | Turns on sign-up and sign-in. `0` opens straight into the dashboard. |
| `AISHA_PORT=8765` | The port the site answers on. |
| `AISHA_DATA=./data` | Videos, clips, the database and the speech models. |
| `AISHA_AI_KEY=...` | Your AI key (or add it in Settings → AI once signed in). |
| `AISHA_API_TOKEN=...` | Turns on the token-protected automation API at `/api/aisha/v1` (off when empty). See [docs/INTEGRATION.md](docs/INTEGRATION.md). |
| `AISHA_API_USER=<id>` | With accounts on, the one account the automation API works as. |

Add an AI key to get clip selection, hooks and titles. Without one, Aisha Studio still makes clips from the
loudest moments that contain speech.

### Always on

`scripts/` keeps the site running on this phone, so it can be opened from Chrome at any time:

```bash
./scripts/start.sh      # start it (does nothing if it is already up)
./scripts/status.sh     # is it up? which process is running it?
./scripts/stop.sh       # stop it and its supervisor
```

- `scripts/supervise.sh` runs the server and starts it again 3 seconds after any crash.
- `scripts/watchdog.sh` checks `http://127.0.0.1:8765/`; if the server is down (for example Android cleaned up
  its processes) it starts the supervisor again. An automation named **Aisha Studio watchdog** runs it every
  minute. Logs are in `../.logs/` (`watchdog.log`, `supervisor.log`, `aisha-server.log`).
- `scripts/install-hooks.sh` adds a start-up check to `.profile`, `.bashrc` and `.zshrc`, and a Termux:Boot hook
  at `~/.termux/boot/10-aisha.sh`. It also asks Android to keep the CPU awake while the server runs.

After the phone is switched off and on, Android must run the app once before any script exists again. Open
AntiGem (or install Termux:Boot) and the watchdog starts the server by itself within a minute.

## Default accounts

- Sign up at `/signup`; with no mail server configured (`AISHA_VERIFY_EMAIL=0`) the account is usable immediately.
- Make someone an admin: `python -m studio.admin grant you@example.com`.
- Admins see `/admin` for users, storage and server settings.

## Brand

The logo, favicon and hero image live in `web/brand/`. The palette is charcoal purple, violet glow and an
orange CTA gradient. Pages are plain HTML, CSS and JavaScript with no build step; the signed-in app is
`web/index.html`.

## Tests

```bash
python tests/run.py
```

It starts a throwaway copy on a spare port with an empty data folder. No keys are needed.

## Layout

| Path | What it is |
|---|---|
| `studio/server.py` | Every web route and the gate that runs before each request |
| `studio/config.py` | Every setting, read from environment variables |
| `studio/ai.py`, `studio/brain.py` | The AI providers and the prompts |
| `studio/jobs.py`, `studio/live.py` | The video pipeline and live recording |
| `studio/editor.py` | The Edit studio's plan and its ffmpeg render (looks, grade, speed, fades, frames, voice, text, cuts) |
| `studio/auth.py`, `studio/accounts.py` | Sign-up, sign-in, sessions, Google |
| `web/landing.html` | The public site |
| `web/auth.html`, `web/reset.html` | Sign in / sign up and password reset |
| `web/index.html` | The whole signed-in studio, one file |
| `scripts/` | Start, stop, status, the crash supervisor and the watchdog that keeps the site up |

See [AGENTS.md](AGENTS.md) for the contributor map and the rules worth knowing.

## Licence

MIT. See [LICENSE](LICENSE).
