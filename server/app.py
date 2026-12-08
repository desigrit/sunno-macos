"""Entry point: mic -> VAD -> Whisper -> WebSocket, with the UI served over HTTP."""

from __future__ import annotations

from .startup import startup

import argparse
import asyncio
import functools
import http.server
import json
import os
import socket
import socketserver
import sys
import threading
import time
from pathlib import Path

from . import cuda_setup  # noqa: F401  (must precede ctranslate2 import)
from .config import Settings
from .paths import bundled_model, data_dir, speaker_profiles_path, ui_dir
from .pipeline import CaptionPipeline, SessionController

startup.mark("imports_ready")

UI_DIR = ui_dir()


def _local_ip() -> str:
    """Best-effort LAN address, so the UI can be opened from another device."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))  # no packets sent; just picks the route
        return sock.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        sock.close()


def _fresh_devices() -> list[dict] | None:
    """Re-read the device list in a child process, or None if that could not be done.

    PortAudio fixes its device list at Pa_Initialize, so this process cannot see anything
    plugged in since it started, and it cannot simply look again: re-initialising while a
    capture stream is open invalidates that stream and the next read fails. A child process
    starts its own PortAudio, reads the current hardware, and exits without ever touching
    this one's capture.

    Returning None rather than raising, because the caller's answer to "the refresh did not
    work" is to serve the cached list, which is still usable.
    """
    import os
    import subprocess
    import sys

    root = str(Path(__file__).resolve().parents[1])
    # cwd alone would work here, because Python puts the working directory on sys.path for
    # -m. It is not worth depending on: an embeddable interpreter with a ._pth file does not,
    # and the failure is a ModuleNotFoundError inside a child whose only visible symptom is a
    # refresh button that quietly does nothing. PYTHONPATH says it outright. Prepended rather
    # than assigned so an interpreter that needs its own entries keeps them.
    env = dict(os.environ)
    env["PYTHONPATH"] = root + os.pathsep + env.get("PYTHONPATH", "")
    env["SUNNO_AUDIO_CHILD"] = "1"

    try:
        proc = subprocess.run(
            [sys.executable, "-m", "server.enum_devices"],
            capture_output=True,
            text=True,
            timeout=4,
            cwd=root,
            env=env,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception as exc:  # noqa: BLE001  (spawn failure, timeout, missing interpreter)
        print(f"[devices] refresh could not run ({type(exc).__name__}), serving cached list",
              flush=True)
        return None

    if proc.returncode != 0:
        # stderr carries the child's traceback, and also its own diagnostics, so only the
        # last line goes to the log. Device names are never in either.
        tail = (proc.stderr or "").strip().splitlines()[-1:] or ["no detail"]
        print(f"[devices] refresh failed (exit {proc.returncode}): {tail[0]}", flush=True)
        return None

    try:
        payload = json.loads(proc.stdout)
        devices = payload["devices"]
    except Exception as exc:  # noqa: BLE001
        print(f"[devices] refresh returned unreadable output ({type(exc).__name__})", flush=True)
        return None

    if not isinstance(devices, list):
        print("[devices] refresh returned the wrong shape", flush=True)
        return None
    return devices


class _UiRequestHandler(http.server.SimpleHTTPRequestHandler):
    ws_port: int = 8766
    _devices_cache: list[dict] | None = None
    _devices_lock = threading.Lock()

    def end_headers(self) -> None:
        # The UI is served from disk and edited in place; browser caching would silently
        # serve a stale page after every change.
        self.send_header("Cache-Control", "no-store, must-revalidate")
        super().end_headers()

    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?")[0]
        if path == "/config.json":
            self._json({"wsPort": self.ws_port})
            return
        if path == "/devices.json":
            # Fresh enumeration is bounded and isolated from capture and inference.
            fresh = "fresh=1" in self.path.partition("?")[2].split("&")
            with self._devices_lock:
                cached = self._devices_cache
            if fresh or cached is None:
                devices = _fresh_devices()
                if devices is not None:
                    with self._devices_lock:
                        type(self)._devices_cache = devices
                    self._json({"devices": devices})
                    return
                # Falling through to the cached list rather than erroring: a slightly stale
                # picker still lets someone choose a microphone, and an empty one does not.
                # Flagged so the UI can say so in its log instead of quietly believing this
                # was a real refresh.

            payload = {"devices": cached or []}
            if fresh or cached is None:
                payload["stale"] = True
            self._json(payload)
            return
        super().do_GET()

    def _json(self, payload: dict) -> None:
        body = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args) -> None:  # silence per-request logging
        pass


class _UiHttpServer(http.server.ThreadingHTTPServer):
    def server_bind(self) -> None:
        # HTTPServer normally reverse-resolves even 127.0.0.1 during binding.
        # Sunno serves local assets and needs no hostname. A slow/offline resolver
        # must not prevent its control socket and speech engine from starting.
        socketserver.TCPServer.server_bind(self)
        self.server_name = self.server_address[0]
        self.server_port = self.server_address[1]


def _serve_ui(host: str, port: int, ws_port: int) -> None:
    handler = functools.partial(_UiRequestHandler, directory=str(UI_DIR))
    _UiRequestHandler.ws_port = ws_port
    httpd = _UiHttpServer((host, port), handler)
    threading.Thread(target=httpd.serve_forever, name="ui-http", daemon=True).start()


def parse_args() -> tuple[Settings, argparse.Namespace]:
    parser = argparse.ArgumentParser(description="Offline live captioning server")
    parser.add_argument("--list-devices", action="store_true", help="list input devices and exit")
    parser.add_argument("--device", default=None, help="legacy input device index or name")
    parser.add_argument("--input-kind", choices=("microphone", "loopback", "combined"), default=None)
    parser.add_argument("--endpoint-id", default=None, help="stable Core Audio device UID")
    parser.add_argument("--device-name", default=None, help="remembered input name for migration")
    parser.add_argument("--follow-default", action="store_true", help="follow the macOS default input")
    parser.add_argument(
        "--loopback-device", type=int, default=None,
        help="WASAPI output endpoint index to capture instead of the microphone, so system "
             "audio (calls, video) is transcribed",
    )
    parser.add_argument("--wav", default=None, help="replay a WAV file instead of the mic")
    parser.add_argument(
        "--engine", default="auto", choices=("auto", "whisperkit", "ct2", "onnx", "stream"),
        help="which speech engine to use. 'auto' prefers WhisperKit on macOS when its service "
             "has been built, because it reaches the Neural Engine and the GPU where "
             "CTranslate2 reaches neither",
    )
    parser.add_argument(
        "--pcm-port", type=int, default=None,
        help="localhost port serving mono float32 PCM at 16 kHz, used by the macOS client to "
             "hand over system audio it captured with ScreenCaptureKit",
    )
    parser.add_argument(
        "--fast", action="store_true", help="with --wav, replay as fast as possible"
    )
    parser.add_argument("--model", default=None,
                        help="Whisper model size; defaults to the best one this hardware "
                             "can keep up with")
    parser.add_argument("--compute-type", default=None,
                        help="ctranslate2 compute type; defaults to float16 on GPU, int8 on CPU")
    parser.add_argument("--compute-device", default="auto", choices=("auto", "cuda", "cpu"),
                        help="where to run the model; 'auto' uses the GPU when one is usable")
    parser.add_argument("--translate-to", default="off", help="local translation target")
    parser.add_argument("--language", default="en", help="forced language, or 'auto'")
    parser.add_argument("--recordings-path", default=None,
                        help="where recordings are written (default: ~/Sunno/Recordings)")
    parser.add_argument("--resume-recording", default=None,
                        help="continue writing into this recording folder rather than "
                             "finalising it; used when restarting mid-recording")
    parser.add_argument("--host", default="127.0.0.1", help="bind address (0.0.0.0 for LAN)")
    parser.add_argument("--http-port", type=int, default=8765)
    parser.add_argument("--ws-port", type=int, default=8766)
    parser.add_argument("--end-silence-ms", type=int, default=520)
    parser.add_argument("--partial-interval-ms", type=int, default=450)
    parser.add_argument("--fixed-timing", action="store_true",
                        help="disable adaptive cadence for controlled comparisons")
    parser.add_argument(
        "--echo-transcript",
        action="store_true",
        help="print recognised words to the console. Off by default, and deliberately so: "
             "the desktop app captures this process's stdout into a permanent log file, so "
             "echoing transcripts here would leave a plaintext record of every conversation "
             "the app has ever heard, including from people who never consented to it",
    )
    parser.add_argument(
        "--start-stopped",
        action="store_true",
        help="launch paused; press Start in the UI to begin capturing",
    )
    parser.add_argument(
        "--no-speakers", action="store_true", help="disable speaker labelling"
    )
    parser.add_argument(
        "--vocabulary",
        default="",
        help="comma-separated names/places to bias transcription (e.g. 'Hyderabad,Priya')",
    )
    args = parser.parse_args()

    device: int | str | None = args.device
    if isinstance(device, str) and device.isdigit():
        device = int(device)

    # Resolve the compute device before anything imports CTranslate2 for real. Most Windows
    # PCs have no usable NVIDIA GPU, and this used to be hardcoded to CUDA — which turned
    # every such machine into an install that raised at startup and never captioned.
    from . import hardware, models as model_catalog

    compute_device = hardware.resolve_device(args.compute_device)
    compute_type = args.compute_type or hardware.compute_type_for(compute_device)
    model = args.model or hardware.default_model(
        [entry["id"] for entry in model_catalog.CATALOG], compute_device
    )

    settings = Settings(
        model_size=model,
        device=compute_device,
        compute_type=compute_type,
        language=None if args.language == "auto" else args.language,
        host=args.host,
        http_port=args.http_port,
        ws_port=args.ws_port,
        input_device=device,
        loopback_device=args.loopback_device,
        input_kind=args.input_kind,
        input_endpoint_id=args.endpoint_id,
        input_device_name=args.device_name,
        follow_default_input=args.follow_default,
        recordings_path=args.recordings_path,
        end_silence_ms=args.end_silence_ms,
        partial_interval_ms=args.partial_interval_ms,
        adaptive_timing=not args.fixed_timing,
        vocabulary=tuple(v.strip() for v in args.vocabulary.split(",") if v.strip()),
    )
    return settings, args


async def run(settings: Settings, args: argparse.Namespace) -> None:
    from websockets.asyncio.server import serve

    startup.enable()
    loop = asyncio.get_running_loop()
    clients: set = set()
    languages = None
    desired_language = settings.language or 'auto'
    events: asyncio.Queue[dict] = asyncio.Queue()
    controller = SessionController(running=not args.start_stopped)
    optional_ready = asyncio.Event()
    catalog_ready = asyncio.Event()
    catalog_task = None
    recovering_folder = None
    recovery_folders = set()
    latest_status: dict = {"type": "status", "state": "starting", "running": False,
                           "wanted": controller.is_running}

    speaker = None

    def load_speaker():
        from .speaker import SpeakerIdentifier

        return SpeakerIdentifier(
            bundled_model(settings.speaker_model),
            threshold=settings.speaker_threshold,
            max_speakers=settings.max_speakers,
            min_identify_s=settings.speaker_min_identify_s,
            min_new_speaker_s=settings.speaker_min_new_s,
            profile_path=speaker_profiles_path(),
        )

    def emit(event: dict) -> None:
        """Thread-safe bridge from pipeline threads into the asyncio loop."""
        if event.get("type") == "status" and event.get("state") == "listening":
            startup.mark("capture_ready")
        # Finished lines go to the recording as they happen, from whichever thread produced
        # them, so a kill loses at most the sentence being spoken.
        def deliver():
            # Live and correction workers can emit concurrently. Serialize transcript writes
            # with recording start/stop on this loop, so no late correction hits a closed file.
            if event.get("type") in ("final", "correction") and recorder["active"] is not None:
                try:
                    recorder["active"].add_line(event)
                except Exception:
                    pass
            events.put_nowait(event)
            if event.get("type") in ("final", "correction"):
                translations.submit(event)
            elif event.get("type") == "translation":
                active = recorder["active"]
                if active is not None:
                    try:
                        active.add_translation(event)
                    except OSError:
                        pass
        loop.call_soon_threadsafe(deliver)

    # One recording at a time, held in a dict so the closures below and the audio tap all see
    # the same object without a nonlocal chain through several nested functions.
    recorder: dict = {"active": None}
    from .translation import TranslationQueue
    translations = TranslationQueue(emit)
    if getattr(args, "translate_to", "off") != "off":
        translations.select(args.translate_to, explicit=False)
    from .capture import CaptureManager
    from .capture_target import AudioTarget
    capture = CaptureManager(AudioTarget.from_settings(settings), controller, emit, settings.model_size)

    def recordings_root() -> Path:
        from . import recorder as rec_mod

        chosen = getattr(settings, "recordings_path", None)
        return Path(chosen) if chosen else rec_mod.default_root()

    def recording_frame() -> dict:
        active = recorder["active"]
        return {
            "type": "recording",
            "state": "recording" if active is not None else "idle",
            "elapsed_s": round(active.elapsed_s, 1) if active is not None else 0.0,
            # Sent so the app can hand it straight back as `resume` when the backend is
            # restarted for a new microphone or model. Without it a restart mid-recording
            # would begin a second file rather than continuing the first.
            "folder": str(active.folder) if active is not None else None,
        }

    def start_recording(path: str | None = None, resume: str | None = None) -> None:
        if recorder["active"] is not None:
            return
        from . import recorder as rec_mod

        if resume:
            resumed = Path(resume).resolve()
            if resumed == recovering_folder:
                emit({"type": "recording", "state": "failed",
                      "message": "This recording is being recovered. Try again shortly."})
                return
            recovery_folders.discard(resumed)
        try:
            root = Path(path) if path else recordings_root()
            recorder["active"] = rec_mod.Recorder(root, resume=resume)
            verb = "Resuming" if resume else "Recording to"
            print(f"{verb} {recorder['active'].folder}", flush=True)
            emit(recording_frame())
        except Exception as exc:
            # A destination that cannot be written is the likely failure here, and it must
            # not touch captions: report it and carry on transcribing.
            print(f"[error] could not start recording: {exc}", flush=True)
            emit({"type": "recording", "state": "failed", "message": str(exc)})

    def stop_recording() -> None:
        """Finish the recording, if there is one.

        Always emits a terminal frame, even with nothing to stop. Changing microphone
        restarts the backend, and if the app still believed it was recording while this
        process had no recorder, an early return left the pill on screen with nothing behind
        it: pressing it did nothing at all, for the rest of the session, with no way back.
        """
        active = recorder["active"]
        if active is None:
            emit({"type": "recording", "state": "idle", "elapsed_s": 0.0})
            return
        recorder["active"] = None
        emit({"type": "recording", "state": "saving"})
        try:
            from . import recorder as rec_mod

            saved = active.stop()
            if saved.duration_s < 1.0 and saved.lines == 0:
                # Pressed by accident. A folder holding a second of silence is clutter, and
                # the user did not ask for a file, they asked to start and then not to.
                rec_mod.discard(saved.folder)
                print("Recording discarded (nothing captured)", flush=True)
                emit({"type": "recording", "state": "idle", "elapsed_s": 0.0})
                return
            print(f"Saved {saved.name} ({saved.duration_s:.0f}s, {saved.lines} lines)",
                  flush=True)
            emit({
                "type": "recording",
                "state": "saved",
                "name": saved.name,
                "folder": str(saved.folder),
                "duration_s": saved.duration_s,
                "lines": saved.lines,
            })
        except Exception as exc:
            print(f"[error] could not save recording: {exc}", flush=True)
            emit({"type": "recording", "state": "failed", "message": str(exc)})

    locale_revision = 0
    preparing_locale = None
    locale_lock = asyncio.Lock()
    locale_tasks = set()

    async def install_locale(session, code, revision):
        nonlocal preparing_locale
        try:
            async with locale_lock:
                if revision != locale_revision:
                    return
                await asyncio.to_thread(asr_apple.prepare_locale, code)
            if revision == locale_revision:
                preparing_locale = None
                session.select(code)
        except (OSError, RuntimeError, ValueError) as exc:
            if revision == locale_revision:
                preparing_locale = None
                emit(session.state(message=str(exc)))

    async def handler(ws) -> None:  # noqa: ANN001
        nonlocal catalog_task, locale_revision, preparing_locale
        clients.add(ws)
        await ws.send(json.dumps(latest_status))
        if languages is not None:
            await ws.send(json.dumps(languages.state(preparing=preparing_locale)))
        await ws.send(json.dumps(translations.state()))
        if capture.snapshot() is not None:
            await ws.send(json.dumps(capture.snapshot()))
        # A client that reconnects mid-recording must not show an idle button over a running
        # recording. Sent after the status frame so it cannot be overwritten by the replay.
        if recorder["active"] is not None:
            await ws.send(json.dumps(recording_frame()))
        if speaker is not None:
            await ws.send(json.dumps({"type": "roster", "speakers": speaker.roster()}))
        try:
            async for raw in ws:
                try:
                    msg = json.loads(raw)
                except (TypeError, ValueError):
                    continue
                if not isinstance(msg, dict):
                    continue
                cmd = msg.get("cmd")
                if cmd == "start":
                    capture.retry()
                    controller.start()
                elif cmd == "stop":
                    controller.pause()
                elif cmd == "toggle":
                    controller.toggle()
                    if controller.is_running:
                        capture.retry()
                elif cmd == "translate_to":
                    try:
                        translations.select(msg.get("language"))
                    except ValueError as exc:
                        await ws.send(json.dumps(translations.state(message=str(exc))))
                elif cmd == "set_language" and languages is not None:
                    code = msg.get("language")
                    try:
                        if not isinstance(code, str) or code not in languages.choices:
                            raise ValueError("This speech model does not support that language.")
                        if asr_apple.is_apple_model(languages.model):
                            locale_revision += 1
                            preparing_locale = code
                            emit(languages.state(preparing=code))
                            task = asyncio.create_task(install_locale(languages, code, locale_revision))
                            locale_tasks.add(task)
                            task.add_done_callback(locale_tasks.discard)
                        else:
                            languages.select(code)
                    except (RuntimeError, ValueError) as exc:
                        await ws.send(json.dumps(languages.state(message=str(exc))))
                elif cmd == "set_input":
                    request_id = msg.get("request_id")
                    try:
                        if not isinstance(request_id, str) or not 1 <= len(request_id) <= 80:
                            raise ValueError("Invalid input request.")
                        capture.select(AudioTarget.from_dict(msg.get("target")), request_id)
                    except ValueError as exc:
                        await ws.send(json.dumps({"type": "input", "state": "rejected",
                                                 "request_id": request_id, "message": str(exc)}))
                elif cmd == "devices_changed":
                    capture.devices_changed()
                elif cmd == "start_recording":
                    start_recording(msg.get("path"), msg.get("resume"))
                elif cmd == "stop_recording":
                    stop_recording()
                elif cmd == "download_model":
                    requested = str(msg.get("model") or settings.model_size)
                    loop.create_task(ensure_model(requested))
                elif cmd == "list_models":
                    # The first-run gate only advertises the catalogue when a model is missing.
                    # The switcher needs it whenever asked, including once one is already loaded.
                    async def send_catalog() -> None:
                        await catalog_ready.wait()
                        from . import models as model_catalog

                        emit({
                            "type": "model_catalog",
                            "current": settings.model_size,
                            "device": settings.device,
                            "catalog": await startup.run(
                                "catalog", model_catalog.catalog_with_status, settings.device
                            ),
                        })

                    if catalog_task is None or catalog_task.done():
                        catalog_task = loop.create_task(send_catalog())
                elif cmd == "rename_speaker" and speaker is not None:
                    if speaker.rename(int(msg.get("id", -1)), str(msg.get("name", ""))):
                        emit({"type": "roster", "speakers": speaker.roster()})
                elif cmd == "set_self" and speaker is not None:
                    if speaker.set_self(int(msg.get("id", -1)), bool(msg.get("value", True))):
                        emit({"type": "roster", "speakers": speaker.roster()})
                elif cmd == "merge_speakers" and speaker is not None:
                    source = int(msg.get("source", -1))
                    target = int(msg.get("target", -1))
                    if speaker.merge(source, target):
                        # Announced before the roster, and it has to stay that way. Speaker
                        # ids are durable now, so a merged-away id simply vanishes from the
                        # roster and the UI's relabel pass skips the captions carrying it -
                        # they would keep the old name for good. This tells the UI to move
                        # those lines onto the survivor first; the roster that follows then
                        # names them correctly.
                        emit({"type": "speaker_merged", "from": source, "into": target})
                        emit({"type": "roster", "speakers": speaker.roster()})
                elif cmd == "delete_speaker" and speaker is not None:
                    target_id = int(msg.get("id", -1))
                    fallback = speaker.delete(target_id)
                    if fallback is not None:
                        # Like speaker_merged, this goes out before the roster and for the
                        # same reason: the deleted id is gone from the roster, so the UI's
                        # relabel pass skips those captions and they would keep the name of
                        # someone the user just asked the app to forget.
                        emit({"type": "speaker_deleted", "id": target_id, "label": fallback})
                        emit({"type": "roster", "speakers": speaker.roster()})
                elif cmd == "reset_speakers" and speaker is not None:
                    speaker.reset()
                    emit({"type": "roster", "speakers": speaker.roster()})
        finally:
            clients.discard(ws)

    async def broadcaster() -> None:
        nonlocal latest_status
        while True:
            event = await events.get()
            kind = event.get("type")
            if kind == "status":
                latest_status = event
            elif kind == "final" and event.get("text"):
                clarity = event.get("clarity")
                meta = f"{event['latency_ms']:>6.0f} ms"
                if clarity is not None:
                    meta += f", clarity {clarity:>3}%"
                if args.echo_transcript:
                    who = event.get("speaker")
                    prefix = f"{who}: " if who else ""
                    print(f"  [{meta}] {prefix}{event['text']}", flush=True)
                else:
                    # Neither the words nor the speaker's name go on stdout. The app captures
                    # this stream into %LOCALAPPDATA%\Sunno\backend.log, which has no rotation
                    # and no size cap, so anything printed here is kept forever in plaintext.
                    # That is the opposite of what this app promises the room it is sitting in.
                    # The numeric id and length still prove captions are flowing and how fast,
                    # which is all the log is for.
                    sid = event.get("speaker_id")
                    # Not `or "-"`: speaker 0 is a real speaker and is falsy.
                    print(f"  [{meta}] speaker {'-' if sid is None else sid}, "
                          f"{len(event['text'])} chars", flush=True)
            elif kind == "error":
                print(f"  [error] {event.get('message')}", flush=True)
            if not clients:
                continue
            message = json.dumps(event)
            for ws in list(clients):
                try:
                    await ws.send(message)
                except Exception:
                    clients.discard(ws)

    _serve_ui(settings.host, settings.http_port, settings.ws_port)
    ui_host = _local_ip() if settings.host == "0.0.0.0" else settings.host
    print(f"  UI:        http://{ui_host}:{settings.http_port}")
    print(f"  WebSocket: ws://{ui_host}:{settings.ws_port}")

    # Apple Speech and WhisperKit do not need an unused CTranslate2 import.
    from . import hardware as _hw

    from .engine import resolve_engine
    if resolve_engine(args.engine, settings.model_size) == "ct2":
        _hw.engine_importable()

    # Recorded plainly rather than as [error], because emulation is not by itself a failure:
    # Prism emulates AVX2 on recent Windows, so the x64 engine may load and run, just slowly.
    # If it does not load, engine_importable() reports the real failure with the same machine name.
    if _hw.is_emulated():
        print("  Note:      x64 engine running under ARM64 emulation; expect it to be slow")

    model_ready = asyncio.Event()
    chosen_model = settings.model_size
    downloading = False

    def model_backing(model_id: str):
        """Whether a model is here, and how to fetch it, for the engine that will decode it.

        The Core ML weights WhisperKit needs are a different artifact from the CTranslate2 ones,
        living in a different place and downloaded by a different mechanism. Asking the wrong
        one is why the app could sit on "Loading the model" for the length of a multi-gigabyte
        download: the CTranslate2 weights were present, so nothing thought a download was
        happening, while WhisperKit quietly fetched its own.
        """
        from . import models as model_catalog
        from .engine import resolve_engine

        if resolve_engine(args.engine, model_id) == "apple":
            from . import asr_apple
            from functools import partial
            return (asr_apple.model_is_available(model_id, desired_language),
                    partial(asr_apple.download_model, language=desired_language))

        if resolve_engine(args.engine, model_id) == "whisperkit":
            from . import asr_whisperkit

            return asr_whisperkit.model_is_available(model_id), asr_whisperkit.download_model
        return model_catalog.is_available(model_id).available, model_catalog.download

    async def ensure_model(model_id: str) -> None:
        """Download a model if it isn't cached, reporting progress, then release the loader."""
        nonlocal chosen_model, downloading
        if downloading:
            return
        downloading = True
        chosen_model = model_id
        try:
            present, fetch = await asyncio.to_thread(model_backing, model_id)
            if not present:
                emit({"type": "download_started", "model": model_id})
                print(f"Downloading {model_id} ...", flush=True)

                last = [0.0]

                def on_progress(done: int, total: int) -> None:
                    # Throttle: the hub reports in small chunks and the UI only needs ~10 Hz.
                    now = time.monotonic()
                    if done < total and now - last[0] < 0.1:
                        return
                    last[0] = now
                    emit({
                        "type": "download_progress",
                        "model": model_id,
                        "downloaded": done,
                        "total": total,
                        "percent": round(100 * done / total, 1) if total else 0.0,
                    })

                await asyncio.to_thread(fetch, model_id, on_progress)
                print(f"Downloaded {model_id}", flush=True)

            emit({"type": "download_complete", "model": model_id})
            model_ready.set()
        except Exception as exc:
            emit({"type": "download_failed", "model": model_id, "message": str(exc)})
            print(f"[error] model download failed: {exc}", flush=True)
        finally:
            downloading = False

    from . import recorder as rec_mod
    try:
        recovery_folders.update(rec_mod.recovery_candidates(recordings_root(), skip=args.resume_recording))
    except OSError:
        pass

    async with serve(handler, settings.host, settings.ws_port):
        asyncio.create_task(broadcaster())

        startup.mark("control_ready")

        async def recover_recordings():
            nonlocal recovering_folder
            await optional_ready.wait()
            while recovery_folders:
                recovering_folder = recovery_folders.pop()
                try:
                    await startup.run("recording_recovery", rec_mod.recover, recordings_root(),
                                      candidates=(recovering_folder,))
                except Exception as exc:
                    print(f"[error] could not recover past recordings: {exc}", flush=True)
                finally:
                    recovering_folder = None

        recovery_task = asyncio.create_task(recover_recordings())

        # Pick the recording back up before any client connects, so the first frame a
        # reconnecting app receives already says "still recording" rather than "idle".
        if args.resume_recording:
            start_recording(None, args.resume_recording)

        # Decide up front whether we can load, or must ask the user to pick and download.
        from . import models as model_catalog

        if (await startup.run("cache_lookup", model_backing, settings.model_size))[0]:
            model_ready.set()
        else:
            catalog_ready.set()
            optional_ready.set()
            catalog = await startup.run(
                "catalog", model_catalog.catalog_with_status, settings.device
            )
            latest_status = {
                "type": "model_required",
                "requested": settings.model_size,
                "device": settings.device,
                "catalog": catalog,
            }
            emit(dict(latest_status))
            print(f"Model '{settings.model_size}' not downloaded yet; waiting for a choice.")

        await model_ready.wait()
        settings.model_size = chosen_model
        from .spoken_language import SpokenLanguage
        locales = None
        from . import asr_apple
        if asr_apple.is_apple_model(chosen_model):
            locales = await asyncio.to_thread(asr_apple.supported_locales, chosen_model)
        languages = SpokenLanguage(chosen_model, desired_language, emit, locales)
        selection = languages.choice().code
        settings.language = "en" if selection == "auto" else selection
        emit(languages.state())

        # A mis-staged CUDA payload should not be fatal any more: the CPU path works, just
        # slower, and a captioning app that runs behind is far better than one that refuses
        # to start. hardware.resolve_device() has already proved CUDA loads, so reaching
        # here means the payload broke between that check and now.
        if settings.device == "cuda":
            from . import hardware
            from .cuda_setup import register_cuda_dlls

            try:
                register_cuda_dlls(required=True)
            except RuntimeError as exc:
                settings.device = "cpu"
                settings.compute_type = hardware.compute_type_for("cpu")
                print(f"[error] GPU unavailable ({exc}); falling back to CPU", flush=True)

        # Not every model is a Whisper checkpoint any more, and this line ends up in the
        # backend log a user attaches to a bug report, where "Loading Whisper stream-en"
        # would send whoever reads it looking for a Whisper model that does not exist.
        from .engine import resolve_engine
        from .models import is_stream_model

        # `settings.device` is CTranslate2's word for where *it* would run, and on macOS the
        # answer is always "cpu" because CTranslate2 reaches nothing else. Printing it while
        # WhisperKit decodes on the Neural Engine said "Loading Whisper small (int8) on cpu"
        # over a run that never touched the processor for the decode, in the one line a
        # maintainer reads first when a bug report says captions are slow. The engine that
        # will actually run gets to name itself, and reports its own compute units a moment
        # later once Core ML has resolved them.
        chosen = resolve_engine(args.engine, settings.model_size)
        if chosen == "apple":
            print(f"\nLoading {settings.model_size} through Apple SpeechAnalyzer ...")
        elif is_stream_model(settings.model_size):
            print(f"\nLoading {settings.model_size} on cpu ...")
        elif chosen == "whisperkit":
            print(f"\nLoading Whisper {settings.model_size} through WhisperKit ...")
        else:
            print(f"\nLoading Whisper {settings.model_size} ({settings.compute_type}) on "
                  f"{settings.device} ...")
        emit({"type": "status", "state": "loading", "model": settings.model_size})

        from .engine import create_engine

        engine = await startup.run("model_load", create_engine, settings, args.engine)
        warmup_ms = await startup.run("model_warmup", engine.warmup)
        print(f"Model ready (warmup {warmup_ms:.0f} ms)")

        pipeline = await startup.run("pipeline_ready", CaptionPipeline,
            settings, engine, emit, languages=languages,
            should_run=lambda: controller.is_running,
            speaker=speaker,
            # Every frame, including silence, and only while a recording is running. The
            # lookup is per frame, which is what lets record and stop take effect without
            # rebuilding the pipeline.
            on_audio=lambda frame: (
                recorder["active"].add_audio(frame) if recorder["active"] is not None else None
            ),
        )

        def pump() -> None:
            """Recognition survives switches, stalled drivers, and missing endpoints."""
            try:
                capture.model = settings.model_size
                if not args.wav and not args.pcm_port:
                    capture.run(pipeline)
                elif args.pcm_port:
                    # Compatibility for an older client serving ScreenCaptureKit PCM.
                    from .pcm_socket import PCMSocketStream
                    while not controller.is_shutdown:
                        if not controller.is_running:
                            controller.wait_for_start(timeout=.1)
                            continue
                        try:
                            with PCMSocketStream(args.pcm_port) as stream:
                                emit({"type": "status", "state": "listening", "running": True,
                                      "model": settings.model_size, "device": "System audio"})
                                pipeline.run(stream.frames(lambda: controller.is_running))
                        except Exception:
                            emit({"type": "status", "state": "recovering", "running": False,
                                  "wanted": controller.is_running})
                            time.sleep(.25)
                else:
                    from .audio import WavFileStream
                    while not controller.is_shutdown:
                        if not controller.is_running:
                            controller.wait_for_start(timeout=0.25)
                            continue
                        with WavFileStream(args.wav, realtime=not args.fast) as stream:
                            emit({"type": "status", "state": "listening", "running": True,
                                  "model": settings.model_size, "device": stream.device_name})
                            pipeline.run(stream.frames(lambda: controller.is_running))
                        if controller.is_running:
                            pipeline.drain()
                            break
            finally:
                # Let go of the files without finalising. This process is ending, but the
                # recording may not be: changing microphone or model restarts the backend,
                # and the next process reopens the same folder and carries on. A recording
                # ends when the user stops it or closes Sunno, and closing Sunno finalises it
                # on the next launch through recover().
                active = recorder["active"]
                if active is not None:
                    try:
                        active.detach()
                        print(f"Released {active.folder} for the next process", flush=True)
                    except Exception:
                        pass
                translations.close()
                pipeline.close()

        async def attach_speaker():
            nonlocal speaker
            try:
                loaded = await startup.run("speaker_load", load_speaker)
                if not controller.is_shutdown:
                    speaker = loaded
                    pipeline.set_speaker(loaded)
                    emit({"type": "roster", "speakers": loaded.roster()})
            except Exception:
                pass  # Optional labels cannot stop live captions.

        speaker_task = (asyncio.create_task(attach_speaker())
                        if settings.enable_speakers and not args.no_speakers else None)
        optional_ready.set()
        catalog_ready.set()
        print("Press Ctrl+C to stop.\n")
        worker = asyncio.to_thread(pump)
        try:
            await worker
        except asyncio.CancelledError:
            controller.shutdown()
            pipeline.stop()
            raise
        finally:
            if speaker_task is not None:
                speaker_task.cancel()
            if catalog_task is not None:
                catalog_task.cancel()
            recovery_task.cancel()


def main() -> None:
    if os.environ.get("SUNNO_WATCH_PARENT") == "1":
        # EOF survives UI crashes and SIGKILL. Closing this process closes every
        # capture child's stdin too, so a blocked native call cannot stay orphaned.
        def watch_parent():
            while sys.stdin.buffer.readline():
                pass
            os._exit(0)
        threading.Thread(target=watch_parent, daemon=True, name="backend-parent").start()
    with startup.measure("hardware"):
        settings, args = parse_args()
    if args.list_devices:
        from .enum_devices import collect
        print(json.dumps({"devices": collect()}, ensure_ascii=True))
        return
    try:
        asyncio.run(run(settings, args))
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
