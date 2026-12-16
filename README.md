# Discord Live Translator

A Discord bot that listens to whatever is playing on your Windows PC (YouTube, anime, games, Spotify), streams it into a voice channel, and posts live English captions in a text channel. Translation runs locally on your GPU using [faster-whisper](https://github.com/SYSTRAN/faster-whisper).

```
PC audio ──► loopback capture ──┬──► Discord voice channel (live audio)
                                └──► Whisper large-v3 (GPU) ──► English captions in text chat
```

## Requirements

- Windows 10/11 (system audio capture uses WASAPI loopback)
- Python 3.10–3.12
- NVIDIA GPU (built for an RTX 5070 Ti). Works on CPU too, just slower.

## Setup

1. **Create the bot.** Go to the [Discord Developer Portal](https://discord.com/developers/applications), click *New Application*, open *Bot*, and copy the token.
2. **Invite it.** Under *OAuth2 → URL Generator*, tick `bot` and `applications.commands`. Under bot permissions, tick *Send Messages*, *Connect* and *Speak*. Open the generated link and add the bot to your server.
3. **Install:**
   ```powershell
   git clone https://github.com/darioformoso/discord-bot
   cd discord-bot
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   copy .env.example .env
   ```
4. Put your token (and optionally your server ID) in `.env`.
5. **Run:** `python bot.py`. The first run downloads the Whisper model (~3 GB).

## Commands

| Command | What it does |
|---|---|
| `/join` | Joins your voice channel, streams your PC audio there, and posts captions in the channel you typed it in |
| `/join stream_audio:False` | Captions only, no audio |
| `/captions on:False` | Pauses captions (audio keeps streaming) |
| `/leave` | Disconnects |

## Capture only your media (not Discord or system sounds)

**Recommended:** set this in `.env`:

```
CAPTURE_APPS=media
```

The bot then follows Windows' media session, the same "now playing" info shown in the volume flyout and by apps like Wallpaper Engine. It captures **only the app that's playing media** and switches automatically when you switch from, say, YouTube to Spotify. It also posts the title when the song or video changes.

Or pick fixed apps by their .exe names:

```
CAPTURE_APPS=chrome.exe,spotify.exe
```

Both modes capture audio from **only those apps**, using Windows' built-in per-app capture (Windows 10 version 2004 or newer, or Windows 11). Discord, game sounds and notifications are ignored. Apps opened after the bot starts are picked up within a few seconds.

Common names: `chrome.exe`, `msedge.exe`, `firefox.exe`, `opera.exe`, `brave.exe`, `spotify.exe`, `vlc.exe`. To find another app's name, open Task Manager → **Details** tab.

Leave `CAPTURE_APPS` empty to capture all PC audio. You can also set `CAPTURE_DEVICE` to capture one audio output device instead (run `python audio_capture.py` to list them).

## Tips and troubleshooting

- **Echo:** by default the bot captures *everything* your PC plays, including your friends' voices in Discord. Set `CAPTURE_APPS` (above) to fix that.
- **CUDA / cuDNN errors:** make sure your NVIDIA driver is up to date. As a quick fallback, set `WHISPER_DEVICE=cpu`, `WHISPER_COMPUTE=int8` and `WHISPER_MODEL=small` in `.env`.
- **"davey is not installed":** Discord now requires end-to-end encrypted voice (DAVE). Run `pip install -U "discord.py[voice]" davey`.
- **No captions:** captions only appear for non-English speech by default. Set `SKIP_ENGLISH=false` to caption English too.
- **Slash commands not showing:** set `GUILD_ID` in `.env`, then restart the bot.
