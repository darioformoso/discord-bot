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

By default the bot captures everything your speakers play. To capture just your media apps, give them their own audio output:

1. Install [VB-Audio Virtual Cable](https://vb-audio.com/Cable/) (free) and restart.
2. Open **Settings → System → Sound → Volume mixer**. Set the output of your media apps (browser, Spotify, VLC…) to **CABLE Input**. Leave Discord and everything else on your normal speakers.
3. So you can still hear your media: open **Control Panel → Sound → Recording**, double-click **CABLE Output**, go to the **Listen** tab, tick **Listen to this device**, and choose your speakers or headphones.
4. In `.env`, set `CAPTURE_DEVICE=CABLE` and restart the bot.

Run `python audio_capture.py` to list device names. If you already have two outputs (for example, a headset for Discord and speakers for media), you don't need the cable: send media to one, then put part of its name in `CAPTURE_DEVICE`.

## Tips and troubleshooting

- **Echo:** by default the bot captures *everything* your PC plays, including your friends' voices in Discord. The section above fixes that.
- **CUDA / cuDNN errors:** make sure your NVIDIA driver is up to date. As a quick fallback, set `WHISPER_DEVICE=cpu`, `WHISPER_COMPUTE=int8` and `WHISPER_MODEL=small` in `.env`.
- **"davey is not installed":** Discord now requires end-to-end encrypted voice (DAVE). Run `pip install -U "discord.py[voice]" davey`.
- **No captions:** captions only appear for non-English speech by default. Set `SKIP_ENGLISH=false` to caption English too.
- **Slash commands not showing:** set `GUILD_ID` in `.env`, then restart the bot.
