"""
The MIT License (MIT)

Copyright (c) 2021-present Pycord Development

Permission is hereby granted, free of charge, to any person obtaining a
copy of this software and associated documentation files (the "Software"),
to deal in the Software without restriction, including without limitation
the rights to use, copy, modify, merge, publish, distribute, sublicense,
and/or sell copies of the Software, and to permit persons to whom the
Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS
OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING
FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER
DEALINGS IN THE SOFTWARE.
"""

import lolka.player as player_module


class DummySource(player_module.AudioSource):
    def read(self) -> bytes:
        return b""

    def is_opus(self) -> bool:
        return True


class DummyClient:
    def __init__(self) -> None:
        self.ws = None
        self.client = self
        self.loop = None


def test_audio_player_resume_preserves_played_frames():
    player = player_module.AudioPlayer(DummySource(), DummyClient())
    player.loops = 25
    player._played_frames_offset = 50

    player.resume(update_speaking=False)

    assert player._played_frames_offset == 75
    assert player.loops == 0
    assert player.played_frames() == 75


class _DeadProcess:
    pid = 4242
    returncode = -9

    def poll(self):
        return -9

    def kill(self):
        pass

    def communicate(self):
        return b"", b""


def _fake_ffmpeg_source(cls, **attrs):
    # a source without a real ffmpeg: __init__ would start the process
    import io

    from lolka.utils import MISSING

    source = object.__new__(cls)
    source._process = _DeadProcess()
    source._stdout = io.BytesIO(b"")
    source._stdin = source._stderr = None
    source._current_error = None
    source._stopped = False
    for name, value in attrs.items():
        setattr(source, name, value)
    assert source._process is not MISSING
    return source


def test_dead_ffmpeg_gives_an_error_on_empty_read_of_opus_and_pcm_sources():
    from lolka.errors import FFmpegProcessError
    from lolka.player import FFmpegOpusAudio, FFmpegPCMAudio

    opus = _fake_ffmpeg_source(FFmpegOpusAudio, _packet_iter=iter(()))
    assert opus.read() == b""
    assert isinstance(opus._current_error, FFmpegProcessError)
    assert "-9" in str(opus._current_error)
    pcm = _fake_ffmpeg_source(FFmpegPCMAudio)
    assert pcm.read() == b""
    assert isinstance(pcm._current_error, FFmpegProcessError)


def test_intentional_stop_of_ffmpeg_is_not_an_error():
    from lolka.player import FFmpegPCMAudio

    pcm = _fake_ffmpeg_source(FFmpegPCMAudio, _stopped=True)
    assert pcm.read() == b""
    assert pcm._current_error is None
    pcm = _fake_ffmpeg_source(FFmpegPCMAudio)
    pcm.cleanup()
    assert pcm._stopped
