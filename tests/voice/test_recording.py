"""
The MIT License (MIT)

Copyright (c) 2015-2021 Rapptz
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

from __future__ import annotations

import asyncio
import io
import threading
import wave

import pytest

from lolka.errors import ClientException
from lolka.sinks import Sink, WaveSink
from lolka.voice._lolka_voice import _core

from .fakes import FakeSession, join, make_vc, vserveru, wait_for

pytestmark = pytest.mark.asyncio

WAV_HEADER = 44
PCM = b"\x01\x02" * 1920  # 20 ms of 48 kHz s16 stereo


def feed(audio, batches=5):
    """The participant talks: the session hands the decoded PCM over in batches."""
    for i in range(batches):
        audio._push(i * 960, PCM)


async def test_start_recording_turns_receiving_on_and_the_migration_keeps_it():
    vc, _ = make_vc()
    conn = vc._conn
    assert conn.kwargs["receive"] is False
    vc.start_recording(WaveSink(), lambda err: None)
    assert conn.receive_requests == 1
    await vc.on_voice_server_update(vserveru("t2", "ep2"))
    await wait_for(lambda: len(FakeSession.instances) == 2 and FakeSession.instances[1].started)
    assert FakeSession.instances[1].kwargs["receive"] is True
    vc.stop_recording()
    await asyncio.sleep(0.1)
    await vc.on_voice_server_update(vserveru("t3", "ep3"))
    await wait_for(lambda: len(FakeSession.instances) == 3 and FakeSession.instances[2].started)
    assert FakeSession.instances[2].kwargs["receive"] is False


async def test_recording_writes_the_pcm_of_a_participant_under_an_int_user_id():
    vc, _ = make_vc()
    done = []
    sink = WaveSink()
    vc.start_recording(sink, done.append)
    assert vc.is_recording() and vc.recording
    audio = join(vc, "7", "p1")  # the session gives the user id as a string
    feed(audio)
    vc.stop_recording()
    assert not vc.is_recording()
    await wait_for(lambda: done)
    assert done == [None]
    assert set(sink.audio_data) == {7} and all(type(user) is int for user in sink.audio_data)
    with wave.open(sink.audio_data[7].file) as f:
        assert (f.getnchannels(), f.getsampwidth(), f.getframerate()) == (2, 2, 48000)
        assert f.readframes(f.getnframes()) == PCM * 5


async def test_recording_gets_tracks_that_were_consumed_before_it_started():
    vc, _ = make_vc()
    vc.on_receive_track = lambda *a: None
    audio = join(vc, 7, "p1")
    sink = WaveSink()
    vc.start_recording(sink, lambda err: None)
    feed(audio, 3)
    vc.stop_recording()
    await wait_for(lambda: sink.finished)
    assert sink.audio_data[7].file.getbuffer().nbytes > 0


async def test_only_audio_after_the_start_of_the_recording_is_written():
    vc, _ = make_vc()
    audio = join(vc, 7, "p1")
    feed(audio, 3)  # nobody subscribed: nothing is written
    sink = WaveSink()
    vc.start_recording(sink, lambda err: None)
    assert not sink.audio_data
    feed(audio, 2)
    vc.stop_recording()
    await wait_for(lambda: sink.finished)
    with wave.open(sink.audio_data[7].file) as f:
        assert f.getnframes() * 4 == len(PCM) * 2


async def test_recording_of_participants_who_are_already_in_the_channel_survives_a_move():
    vc, _ = make_vc()
    first, second = join(vc, 5, "p1"), join(vc, 6, "p2")
    done = []
    sink = WaveSink()
    vc.start_recording(sink, done.append)  # no on_receive_track
    feed(first)
    feed(second)

    # the move: the new session brings the same participants under new producers
    await vc.on_voice_server_update(vserveru("t2", "ep2"))
    await wait_for(lambda: len(FakeSession.instances) == 2 and FakeSession.instances[1].started)
    assert FakeSession.instances[1].kwargs["receive"] is True
    assert first.ended and second.ended
    assert not vc._record_subs
    moved = join(vc, "5", "p1b")
    assert "p1b" in vc._record_subs
    before = sink.audio_data[5].file.getbuffer().nbytes
    feed(moved)

    vc.stop_recording()
    await wait_for(lambda: done)
    assert set(sink.audio_data) == {5, 6}
    assert done == [None]
    assert sink.audio_data[5].file.getbuffer().nbytes > before  # the moved track goes into the same sink


async def test_ended_track_stops_its_subscription():
    vc, _ = make_vc()
    sink = WaveSink()
    vc.start_recording(sink, lambda err: None)
    audio = join(vc, 5, "p1")
    assert "p1" in vc._record_subs
    audio._end()
    vc._conn.on_track_ended("p1")
    assert "p1" not in vc._record_subs and "p1" not in vc._remote_tracks
    feed(audio)  # nobody listens any more
    assert not sink.audio_data
    vc.stop_recording()
    await wait_for(lambda: sink.finished)


async def test_audio_after_stop_recording_is_not_written():
    vc, _ = make_vc()
    done = []
    sink = WaveSink()
    vc.start_recording(sink, done.append)
    audio = join(vc, 5, "p1")
    feed(audio, 2)
    vc.stop_recording()
    feed(audio, 5)  # between stop_recording() and the end of the finalization
    await wait_for(lambda: done)
    assert sink.audio_data[5].file.getbuffer().nbytes == WAV_HEADER + 2 * len(PCM)
    feed(audio, 5)
    assert sink.audio_data[5].file.getbuffer().nbytes == WAV_HEADER + 2 * len(PCM)
    assert not vc._record_subs


async def test_a_new_recording_starts_while_the_previous_one_is_finalized():
    vc, _ = make_vc()
    audio = join(vc, 5, "p1")
    first, second = WaveSink(), WaveSink()
    vc.start_recording(first, lambda err: None)
    feed(audio, 2)
    vc.stop_recording()
    vc.start_recording(second, lambda err: None)
    feed(audio, 3)
    vc.stop_recording()
    await wait_for(lambda: first.finished and second.finished)
    assert first.audio_data[5].file.getbuffer().nbytes == WAV_HEADER + 2 * len(PCM)
    assert second.audio_data[5].file.getbuffer().nbytes == WAV_HEADER + 3 * len(PCM)


async def test_a_failing_sink_gives_its_first_error_to_the_callback_and_stops_that_participant():
    class Broken(Sink):
        def write(self, data, user):
            raise ValueError("disk is full")

    vc, _ = make_vc()
    done = []
    vc.start_recording(Broken(), done.append)
    audio = join(vc, 5, "p1")
    feed(audio)
    assert "p1" not in vc._record_subs  # like the failed recording task: this participant is not recorded any more
    vc.stop_recording()
    await wait_for(lambda: done)
    assert len(done) == 1 and isinstance(done[0], ValueError)


async def test_py_cord_callback_contract_with_arguments():
    vc, _ = make_vc()
    got = []

    async def finished(sink, channel):
        got.append((sink, channel))

    sink = WaveSink()
    vc.start_recording(sink, finished, "chan")
    vc.stop_recording()
    await wait_for(lambda: got)
    assert got == [(sink, "chan")]


async def test_recording_errors_of_the_api():
    vc, _ = make_vc()
    with pytest.raises(Exception, match="not recording"):
        vc.stop_recording()
    with pytest.raises(TypeError):
        vc.start_recording(object())
    vc.start_recording(WaveSink())
    with pytest.raises(ClientException, match="Already recording"):
        vc.start_recording(WaveSink())
    vc.stop_recording()
    await wait_for(lambda: not vc._finishing)
    vc._connected = False
    with pytest.raises(Exception, match="not connected"):
        vc.start_recording(WaveSink())


async def test_disconnect_finishes_the_recording():
    vc, _ = make_vc()
    vc._leave_wait = 0.05
    done = []
    sink = WaveSink()
    vc.start_recording(sink, done.append)
    feed(join(vc, 5, "p1"))
    await vc.disconnect()
    assert done == [None] and sink.finished
    assert not vc.is_recording() and not vc._record_subs


async def test_decoder_describes_the_recorded_pcm():
    vc, _ = make_vc()
    decoder = vc.decoder
    assert (decoder.CHANNELS, decoder.SAMPLING_RATE) == (2, 48000)


async def test_real_session_has_the_receiver_api_the_recording_uses():
    import inspect

    from lolka.voice import _lolka_voice as lv

    vc, _ = make_vc()
    vc._lv = lv
    vc._player.close()
    vc._player = None
    session = vc._make_conn("ws://127.0.0.1:1", "tok")
    try:
        assert isinstance(session.receiver, lv.Receiver)
        assert list(inspect.signature(session.receiver.subscribe_pcm).parameters) == ["producer_id", "write"]
        with pytest.raises(KeyError):
            session.receiver.subscribe_pcm("nobody", lambda pcm, user: None)
        assert callable(lv.PcmSubscription.close)
    finally:
        vc._release_player()


async def test_failing_sink_is_called_once_and_its_decoding_is_switched_off():
    calls = []

    class Broken(Sink):
        def write(self, data, user):
            calls.append(user)
            raise ValueError("disk is full")

    vc, _ = make_vc()
    vc.start_recording(Broken(), lambda err: None)
    audio = join(vc, 5, "p1")
    feed(audio, 5)
    assert calls == [5]
    assert audio.mode == _core.MODE_NONE and not audio._subs
    vc.stop_recording()
    await wait_for(lambda: not vc._finishing)


async def test_stop_recording_closes_the_subscriptions_and_drops_late_batches():
    vc, _ = make_vc()
    done = []
    sink = WaveSink()
    vc.start_recording(sink, done.append)
    audio = join(vc, 5, "p1")
    assert audio.mode == _core.MODE_PCM
    feed(audio, 2)
    vc.stop_recording()
    feed(audio, 3)  # between stop_recording() and the finalization
    await wait_for(lambda: done)
    assert audio.mode == _core.MODE_NONE and not audio._subs
    assert sink.audio_data[5].file.getbuffer().nbytes == WAV_HEADER + 2 * len(PCM)


async def test_stop_recording_from_another_thread_closes_the_subscriptions():
    vc, _ = make_vc()
    done = []
    vc.start_recording(WaveSink(), done.append)
    audio = join(vc, 5, "p1")
    await asyncio.get_running_loop().run_in_executor(None, vc.stop_recording)
    await wait_for(lambda: done)
    assert done == [None]
    assert audio.mode == _core.MODE_NONE and not audio._subs


async def test_recording_callback_error_contract_gets_sink_cleanup_error():
    class BadSink(WaveSink):
        def cleanup(self):
            raise ValueError("boom")

    vc, _ = make_vc()
    got = []
    vc.start_recording(BadSink(), got.append)
    vc.stop_recording()
    await wait_for(lambda: got)
    assert len(got) == 1 and isinstance(got[0], ValueError)


async def test_recording_callback_legacy_contract_with_coroutine_function():
    vc, _ = make_vc()
    got = []

    async def callback(sink, *args):
        got.append((sink, args))

    sink = WaveSink()
    vc.start_recording(sink, callback)
    vc.stop_recording()
    await wait_for(lambda: got)
    assert got == [(sink, ())]


async def test_sink_cleanup_runs_off_the_event_loop_thread():
    seen = []

    class ThreadSink(WaveSink):
        def cleanup(self):
            seen.append(threading.get_ident())
            super().cleanup()

    vc, _ = make_vc()
    vc.start_recording(ThreadSink())
    vc.stop_recording()
    await wait_for(lambda: seen)
    assert seen[0] != threading.get_ident()


async def test_view_is_readable_while_recording_and_decoding_lasts_while_the_view_lives():
    vc, _ = make_vc()
    views = []
    vc.on_receive_track = lambda track, uid, pid: views.append(track)
    audio = join(vc, 7, "p")
    sink = WaveSink()
    vc.start_recording(sink, lambda err: None)
    feed(audio, 3)
    frames = []
    for _ in range(3):
        frames.append(await asyncio.wait_for(views[0].recv(), 1))
    assert audio.mode == _core.MODE_PCM
    vc.stop_recording()
    await wait_for(lambda: sink.finished)
    assert audio.mode == _core.MODE_PCM  # the view of the callback is still alive
    views[0].stop()
    assert audio.mode == _core.MODE_NONE
    assert sink.audio_data[7].file.getbuffer().nbytes == WAV_HEADER + 3 * len(PCM)
