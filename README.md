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

## Tips and troubleshooting

- **Echo:** the bot captures *everything* your PC plays, including your friends' voices in Discord. To avoid sending them back into the call, set Discord's output to a different device (for example, headphones on a separate output), or just use `stream_audio:False`.
- **CUDA / cuDNN errors:** make sure your NVIDIA driver is up to date. As a quick fallback, set `WHISPER_DEVICE=cpu`, `WHISPER_COMPUTE=int8` and `WHISPER_MODEL=small` in `.env`.
- **"davey is not installed":** Discord now requires end-to-end encrypted voice (DAVE). Run `pip install -U "discord.py[voice]" davey`.
- **No captions:** captions only appear for non-English speech by default. Set `SKIP_ENGLISH=false` to caption English too.
- **Slash commands not showing:** set `GUILD_ID` in `.env`, then restart the bot.
