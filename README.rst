pylolka
=======

**Fork of** `pycord <https://github.com/Pycord-Development/pycord>`_ **(MIT License, © 2015-2021 Rapptz, © 2021-present Pycord Development).**

``pylolka`` (imported as ``import lolka``) is a Python wrapper for the **lolka** bot API, built on
py-cord 2.8.1. It targets lolka by default — no manual REST/Gateway overrides needed — decodes lolka
snowflakes, and resolves lolka CDN asset URLs. Slash commands, cogs, UI components, ``lolka.ext.commands``,
``lolka.ext.bridge``, ``lolka.ext.pages`` and ``lolka.ext.tasks`` keep the py-cord API. See ``LICENSE`` for
licensing (the original MIT copyrights are retained).

Installing
----------

**Python 3.10 or higher is required**

.. code:: sh

    # Linux/macOS
    python3 -m pip install -U pylolka

    # Windows
    py -3 -m pip install -U pylolka

Quick Example
-------------

.. code:: py

    import lolka

    bot = lolka.Bot()

    @bot.slash_command()
    async def ping(ctx):
        await ctx.respond("pong")

    bot.run("token")

Bot Example
~~~~~~~~~~~

.. code:: py

    import lolka
    from lolka.ext import commands

    intents = lolka.Intents.default()
    intents.message_content = True
    bot = commands.Bot(command_prefix=">", intents=intents)

    @bot.command()
    async def ping(ctx):
        await ctx.send("pong")

    bot.run("token")

Configuration
-------------

The defaults point to lolka. They are read from the environment when ``lolka`` is imported,
so set them before ``import lolka``:

- ``LOLKA_API_BASE`` — REST API base URL (default ``https://lolka.app/api/bot``)
- ``LOLKA_GATEWAY`` — Gateway URL (default ``wss://lolka.app/ws/bot``)
- ``LOLKA_CDN`` — CDN base URL for asset links (default ``https://cdn.lolka.app``)
- ``LOLKA_WEB`` — web client URL used for jump links and the bot authorize URL (default ``https://lolka.app``)
- ``LOLKA_INVITE`` — short invite URL base (default ``https://lolka.gg``)

The Lolka CDN does not resize or convert images (webp only), so ``with_size``, ``with_format``
and ``replace`` on assets validate their arguments but never change the URL.

Voice
-----

Voice works over WebRTC (lolka's voice stack), not Discord's UDP/PyNaCl/DAVE transport.
The required dependencies ship with the base install — nothing extra to add, and the system libopus
is not needed.

What goes on the wire:

- Opus sources (``FFmpegOpusAudio``) are sent as is, without decoding or re-encoding. Packets of several 20 ms frames
  are split into single frames. Single frames of other lengths (10 ms, 40/60 ms SILK) are sent as is too, but the
  speaking indicator may not light up for them.
- PCM sources (``FFmpegPCMAudio``) are encoded to Opus exactly once, with the parameters of ``vc.play()``
  (``application``, ``bitrate``, ``fec``, ``expected_packet_loss``, ``bandwidth``; ``signal_type`` is ignored).
- The stream is stereo, and the speaking indicator of the bot works.
- Encoder errors (and read errors of the source) are not raised from ``vc.play()``: they arrive in ``after(error)``.
- When nothing is playing, on pause and in digital silence the bot sends no packets at all. When it stops speaking
  (pause, stop, end of the source) it first sends 100 ms of silence frames, then nothing.
- Receiving is off until you ask for it: assigning ``vc.on_receive_track`` or calling ``vc.start_recording()``
  turns it on (it stays on until the end of the session). Without them the client does not even create a receiving
  transport.
- ``vc.stats()`` returns the counters of the outgoing stream (``packets_sent``, ``bytes_sent``, ``underruns``,
  ``late_ticks``, ``bursts``, ``resyncs``, ``silent_skipped``) plus ``receiving`` and ``consumers``.

The API stays py-cord-compatible — ``await channel.connect()`` returns a ``VoiceClient`` that speaks
lolka's WebRTC voice under the hood:

.. code:: py

    vc = await channel.connect()
    vc.play(lolka.FFmpegPCMAudio("song.mp3"))

    # receive other participants' audio (optional):
    async def on_track(track, user_id, producer_id):
        ...  # track is an aiortc MediaStreamTrack
    vc.on_receive_track = on_track

    ...
    await vc.disconnect()

The track passed to ``on_receive_track`` only delivers frames from the moment it was handed over and
keeps just the latest one, so read it (``await track.recv()`` in a loop until ``MediaStreamError``)
or call ``track.stop()`` if you do not need it. Only audio producers are consumed (video is ignored).
Participants who were already in the channel when you assigned the callback (or started recording) are handed
over right away.

To keep a bot with many rooms light:

- play through ``FFmpegOpusAudio`` (better, ``FFmpegOpusAudio.from_probe``: Opus sources (also Opus in WebM) are then
  copied with ``-c:a copy`` without any re-encoding); ``FFmpegPCMAudio`` costs more, and ``PCMVolumeTransformer``
  costs more still because it scales every sample in Python;
- set the volume in ffmpeg: ``FFmpegOpusAudio(..., options="-af volume=0.5")``;
- do not assign ``on_receive_track`` and do not record unless you need to;
- on Linux and macOS run the bot on uvloop (``pip install pylolka[speed]``): ``uvloop.run(main())``
  where ``main`` does ``async with bot: await bot.start(TOKEN)``;
- Python 3.12 or newer is noticeably faster;
- ffmpeg is started with a lowered priority so it does not get in the way of sending; plan for roughly one CPU core
  per 50 voice channels when you re-encode (even more under a hard CPU limit such as a container or Kubernetes limit);
  ready Opus (``FFmpegOpusAudio`` with copy) hardly loads the CPU;
- there is no sharding for bots: a second process with the same token receives the same events as the first one and does not split the load – plan for the whole bot to run in one process.

``after`` callbacks of ``vc.play()`` run in a helper thread, like in pycord, so they may block or call
``vc.play()`` again; use ``asyncio.run_coroutine_threadsafe(coro, vc.loop)`` to run a coroutine from them.
Unlike in pycord, ``after`` is called after ``source.cleanup()`` (not before); if the source's ``read()``
hangs, ``after`` is called after 2 seconds, before ``cleanup()``, which runs once ``read()`` returns.
``vc.stop_recording()`` finalizes the sink asynchronously: the recording callback arrives after the call
returns. A new ``start_recording`` right after ``stop_recording()`` works when called from the event loop;
from another thread the finalization is scheduled through the loop, and until it runs ``start_recording``
raises ``ClientException``.

If the voice connection is lost (the voice server restarted, the network dropped), the client disconnects
and leaves the channel; ``reconnect=True`` is accepted for compatibility but reconnecting is up to the bot.

Recording works through the usual sinks. Every participant's incoming audio is written to the sink as
48 kHz 16-bit stereo PCM under the participant's user ID. Only audio received after
``start_recording()`` is written, and no silence is inserted between talking: the tracks of different
users are not time-aligned. Both pycord callback contracts are supported. With extra arguments (or an
``async def`` callback) it is the pycord 2.0 - 2.6 style, ``callback(sink, *args)``:

.. code:: py

    async def finished(sink, channel):
        files = [lolka.File(audio.file, f"{user_id}.wav") for user_id, audio in sink.audio_data.items()]
        await channel.send("Done recording!", files=files)

    vc = await channel.connect()
    vc.start_recording(lolka.sinks.WaveSink(), finished, text_channel)
    ...
    vc.stop_recording()

Without extra arguments and with a regular function it is the pycord 2.7+ style, ``callback(error)``,
where ``error`` is the first exception raised while recording or finishing the sink (or ``None``);
keep a reference to the sink yourself:

.. code:: py

    sink = lolka.sinks.WaveSink()

    def finished(error):
        if error is None:
            print(len(sink.audio_data), "users recorded")

    vc.start_recording(sink, finished)
    ...
    vc.stop_recording()

The sink is finalized (e.g. mp3/ogg conversion through ffmpeg) in a worker thread, so the bot stays responsive.

Recording starts when receiving is up; to not lose the beginning, turn receiving on in advance (assign ``on_receive_track``).
Recording and ``on_receive_track`` can be used together. Raw UDP helpers (``send_audio_packet``) are not
available over WebRTC — use ``vc.play()`` with an audio source.

What's new in 0.2.0
-------------------

- Opus sources are sent without decoding and re-encoding; PCM sources are encoded once with the parameters
  of ``vc.play()`` (they were ignored before). The system libopus is no longer needed and ``OpusNotLoaded``
  is no longer raised by ``vc.play()``.
- The bot's audio is stereo for listeners, and its speaking indicator works for Opus sources too.
- Nothing is sent while idle, paused or silent, so the speaking indicator goes out then.
- Receiving starts when ``vc.on_receive_track`` is assigned or a recording starts, not on connect (before, every
  bot received and decoded everybody). Tracks of participants already in the channel are handed over on assignment.
- One 20 ms timer per process instead of one per connection; no requests to Google STUN.
- ``vc.stats()`` is new.

Migrating from pycord
---------------------

Already have a pycord bot? You don't have to rewrite it — just alias the import:

.. code:: py

    import lolka as discord
    from lolka.ext import commands

    # everything below is unmodified pycord bot code
    bot = commands.Bot(command_prefix=">", intents=discord.Intents.default())

    @bot.slash_command()
    async def ping(ctx):
        await ctx.respond("pong")

    bot.run("token")

``import lolka as discord`` covers every ``discord.Whatever`` attribute access in your existing code
(``discord.Bot``, ``discord.Intents``, ``discord.Embed``, ``discord.option``, ``discord.sinks``,
``discord.ui`` and so on). The only lines that actually need editing are explicit submodule imports,
since Python resolves those by real module path rather than by the alias:

- ``import discord`` → ``import lolka as discord``
- ``from discord import X`` → ``from lolka import X``
- ``from discord import option`` → ``from lolka import option``
- ``from discord.ext import commands`` → ``from lolka.ext import commands`` (same for ``bridge``, ``pages``, ``tasks``)
- ``from discord.commands import ...`` → ``from lolka.commands import ...``
- ``from discord.ui import ...`` → ``from lolka.ui import ...``
- in general, ``from discord.<sub> import …`` → ``from lolka.<sub> import …`` for any submodule (``sinks``, ``voice``, ``commands``, ``ext.*``, ``ui``, …)

That's it — the rest of your bot's code stays exactly as it is.
