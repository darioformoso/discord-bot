"""Discord bot that streams your PC's audio into a voice channel and posts live English captions."""
import asyncio
import os

import discord
from discord import app_commands
from dotenv import load_dotenv

from audio_capture import LoopbackCapture
from transcriber import Transcriber
from voice_source import LivePCMSource

load_dotenv()

TOKEN = os.environ["DISCORD_TOKEN"]
GUILD_ID = os.getenv("GUILD_ID")  # optional: makes slash commands show up instantly in your server
SKIP_ENGLISH = os.getenv("SKIP_ENGLISH", "true").lower() == "true"
MIN_LANG_PROB = float(os.getenv("MIN_LANG_PROB", "0.5"))

intents = discord.Intents.default()
intents.voice_states = True


class TranslatorBot(discord.Client):
    def __init__(self):
        super().__init__(intents=intents)
        self.tree = app_commands.CommandTree(self)
        apps = os.getenv("CAPTURE_APPS", "").strip()
        if apps:
            from process_capture import ProcessCapture  # only needed in app mode
            self.capture = ProcessCapture(apps.split(","))
        else:
            self.capture = LoopbackCapture(os.getenv("CAPTURE_DEVICE"))
        self.transcriber = None
        self.voice_source = None
        self.caption_channel = None
        self.captions_on = True
        self.caption_task = None

    async def setup_hook(self):
        # Load Whisper off the event loop (it takes a few seconds).
        loop = asyncio.get_running_loop()
        self.transcriber = await loop.run_in_executor(
            None,
            lambda: Transcriber(
                model_size=os.getenv("WHISPER_MODEL", "large-v3"),
                device=os.getenv("WHISPER_DEVICE", "cuda"),
                compute_type=os.getenv("WHISPER_COMPUTE", "float16"),
                chunk_seconds=float(os.getenv("CHUNK_SECONDS", "6")),
            ),
        )
        self.capture.add_listener(self._on_audio)
        self.capture.start()
        self.caption_task = asyncio.create_task(self._caption_loop())
        asyncio.create_task(self._now_playing_loop())

        try:
            if GUILD_ID:
                guild = discord.Object(id=int(GUILD_ID))
                self.tree.copy_global_to(guild=guild)
                await self.tree.sync(guild=guild)
                print(f"[discord] Slash commands synced to server {GUILD_ID}")
            else:
                await self.tree.sync()
                print("[discord] Slash commands synced globally (can take up to an hour to appear)")
        except discord.Forbidden:
            print(
                "[discord] Couldn't register slash commands (403 Forbidden).\n"
                "  Fix: re-invite the bot with BOTH the 'bot' and 'applications.commands' scopes\n"
                "  (Developer Portal > OAuth2 > URL Generator), and check that GUILD_ID in .env\n"
                "  is the server you invited it to. The bot will keep running meanwhile."
            )

    def _on_audio(self, samples, rate):
        # Runs on the capture thread.
        if self.voice_source is not None:
            self.voice_source.push(samples, rate)
        if self.caption_channel is not None and self.captions_on:
            self.transcriber.push(samples, rate)

    async def _now_playing_loop(self):
        # In media mode, post the song/video title whenever it changes.
        last = None
        while True:
            await asyncio.sleep(2)
            title = getattr(self.capture, "now_playing", None)
            if title and title != last and self.caption_channel is not None:
                last = title
                try:
                    await self.caption_channel.send(f"🎵 **Now playing:** {title}"[:2000])
                except discord.HTTPException:
                    pass

    async def _caption_loop(self):
        loop = asyncio.get_running_loop()
        while True:
            chunk = self.transcriber.take_chunk()
            if chunk is None:
                await asyncio.sleep(0.25)
                continue
            try:
                result = await loop.run_in_executor(None, self.transcriber.translate, chunk)
            except Exception as e:
                print(f"[whisper] error: {e}")
                continue
            if not result or self.caption_channel is None:
                continue
            lang, prob, text = result
            if SKIP_ENGLISH and lang == "en":
                continue
            if prob < MIN_LANG_PROB:
                continue
            try:
                await self.caption_channel.send(f"`{lang.upper()} → EN` {text}"[:2000])
            except discord.HTTPException as e:
                print(f"[discord] couldn't send caption: {e}")


bot = TranslatorBot()


@bot.event
async def on_ready():
    print(f"[discord] Logged in as {bot.user} (id {bot.user.id})")


@bot.tree.command(description="Join your voice channel, stream your PC audio, and post captions here")
@app_commands.describe(stream_audio="Also play your PC audio in the voice channel (default: on)")
async def join(interaction: discord.Interaction, stream_audio: bool = True):
    member = interaction.user
    if not isinstance(member, discord.Member) or member.voice is None or member.voice.channel is None:
        await interaction.response.send_message("Join a voice channel first.", ephemeral=True)
        return

    await interaction.response.defer(thinking=True)
    channel = member.voice.channel
    vc = interaction.guild.voice_client
    if vc is None:
        vc = await channel.connect()
    elif vc.channel != channel:
        await vc.move_to(channel)

    bot.caption_channel = interaction.channel
    if stream_audio and not vc.is_playing():
        bot.voice_source = LivePCMSource()
        vc.play(bot.voice_source)
    elif not stream_audio:
        vc.stop()
        bot.voice_source = None

    if stream_audio:
        await interaction.followup.send(f"🔊 Streaming your PC audio in **{channel.name}**")
    else:
        await interaction.followup.send(f"Joined **{channel.name}** (audio off, captions only)")
    await interaction.channel.send(f"🌐 Captions will appear here (source: `{bot.capture.device_name}`)")


@bot.tree.command(description="Stop streaming and leave the voice channel")
async def leave(interaction: discord.Interaction):
    vc = interaction.guild.voice_client
    bot.voice_source = None
    bot.caption_channel = None
    if vc:
        await vc.disconnect()
    await interaction.response.send_message("👋 Left the voice channel.")


@bot.tree.command(description="Turn live translation captions on or off")
async def captions(interaction: discord.Interaction, on: bool):
    bot.captions_on = on
    await interaction.response.send_message(f"Captions {'on' if on else 'off'}.")


if __name__ == "__main__":
    bot.run(TOKEN)
