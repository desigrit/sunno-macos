"""Shared construction for live listening and paced replay. Never substitute another model."""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
from dataclasses import replace
from pathlib import Path

import numpy as np

from server.config import Settings, SAMPLE_RATE
from server.engine import Transcript
from server.paths import data_dir, INSTALL_ROOT

ROOT = Path(__file__).resolve().parent
METHODS = {m["id"]: m for m in json.loads((ROOT / "methods.json").read_text(encoding="utf8"))}
VERSION = (ROOT / "version.txt").read_text().strip()


def words(text):
    return re.findall(r"[a-z0-9]+", text.lower().replace("’", "").replace("'", ""))


class Fluid:
    def __init__(self, settings):
        from server.asr_whisperkit import _exchange
        self.call = _exchange
        self.settings = settings
        binary = INSTALL_ROOT / "beta-service/.build/release/beta-service"
        self.proc = subprocess.Popen([str(binary)], stdin=-1, stdout=-1)
        try:
            self.call(self.proc, dict(op="load", model=settings.model_size, path=str(data_dir() / "CoreML")))
        except BaseException:
            self.close()
            raise
        self.samples = 0

    def reset_stream(self):
        self.call(self.proc, {"op": "reset"})
        self.samples = 0

    def stream(self, uid, audio, is_final):
        start = time.perf_counter()
        response = self.call(self.proc, dict(op="transcribe", final=is_final), audio)
        self.samples += len(audio)
        return Transcript(response["text"].strip(), self.samples / SAMPLE_RATE,
                          (time.perf_counter() - start) * 1000, is_final)

    def final(self, audio):
        self.samples = 0
        return self.stream(0, audio, True)

    def warmup(self):
        self.final(np.zeros(SAMPLE_RATE * 2, np.float32))
        self.reset_stream()

    def close(self):
        if self.proc.stdin:
            self.proc.stdin.close()
        try:
            self.proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
        self.proc.stdout.close()


def join_draft(older, previous, tail):
    """Only reuse a prefix if a unique anchor in the new window agreed in two prior drafts."""
    def tokens(text):
        return [(w, i) for i, token in enumerate(text.split()) for w in words(token)]
    a, b, c = [tokens(t) for t in (older, previous, tail)]
    stable = 0
    for x, y in zip(a, b):
        if x[0] != y[0]:
            break
        stable += 1
    prev = [w for w, _ in b]
    new = [w for w, _ in c]
    # Ignore a cut word at the leading edge. Do not join at a repeated clause.
    for i in range(min(4, len(c) - 2)):
        anchor = new[i:i+3]
        matches = [k for k in range(len(b) - 2) if prev[k:k+3] == anchor]
        if len(matches) != 1 or matches[0] + 3 > stable:
            continue
        pos = matches[0]
        if not pos or len(b) - pos > len(c) + 2 or c[i][1] == (c[i-1][1] if i else -1):
            continue
        if b[pos][1] == b[pos-1][1]:
            continue
        return " ".join(previous.split()[:b[pos][1]] + tail.split()[c[i][1]:])
    return None


class Instrument:
    """One clock for actual model calls (including failed overlap attempts) and queue delays."""
    def __init__(self, raw, trace):
        self.raw, self.trace = raw, trace
        self.uid = None
        self.settings = raw.settings

    def run(self, op, audio, final):
        start = time.monotonic()
        result = (self.raw.stream(self.uid, audio, final) if op == "stream"
                  else getattr(self.raw, op)(audio))
        if self.trace:
            self.trace("inference", self.uid, phase="review" if self.reviewer else "final" if final else "draft",
                       samples=len(audio), ms=(time.monotonic() - start) * 1000,
                       stages=getattr(self.raw, "last_stages", {}))
        return result

    reviewer = True

    def final(self, audio):
        return self.run("final", audio, True)

    def close(self):
        if hasattr(self.raw, "close"):
            self.raw.close()


class LiveEngine(Instrument):
    reviewer = False
    review_empty = True

    def __init__(self, raw, corrector, trace, rolling):
        super().__init__(raw, trace)
        self.corrector = Instrument(corrector, trace) if corrector else None
        self.rolling = rolling
        self.drafts = []
        if raw.settings.model_size in ("eou", "nemotron", "apple", "stream-en"):
            self.stream = lambda uid, audio, final: self.run("stream", audio, final)
            self.reset_stream = raw.reset_stream

    def observe_job(self, job, phase):
        if phase in ("draft", "final"):
            if self.uid != job.utterance_id:
                self.drafts.clear()
            self.uid = job.utterance_id
        if phase == "review":
            self.corrector.uid = job.utterance_id
        if self.trace:
            self.trace("job_" + phase if phase in ("draft", "final", "review") else phase,
                       job.utterance_id, age_ms=(time.monotonic() - job.queued_at) * 1000)

    def partial(self, audio):
        if not self.rolling:
            return self.run("partial", audio, False)
        result = None
        if len(audio) > SAMPLE_RATE * 6 and len(self.drafts) == 2:
            tail = self.run("partial", audio[-SAMPLE_RATE * 5:], False)
            joined = join_draft(*self.drafts, tail.text)
            if joined:
                result = replace(tail, text=joined, duration_s=len(audio) / SAMPLE_RATE)
            if self.trace:
                self.trace("reuse" if joined else "fallback", self.uid)
        if result is None:
            result = self.run("partial", audio, False)
        self.drafts = [*self.drafts[-1:], result.text]
        return result

    def shutdown(self):
        self.close()
        if self.corrector:
            self.corrector.close()


def load_engine(method, notify, trace=None):
    from server import asr_apple, asr_whisperkit, models
    from server.asr_stream import StreamingEngine
    settings = Settings(enable_speakers=False, language="en", device="cpu")
    os.environ["SUNNO_PROGRESSIVE"] = "1" if method.get("fast") else "0"

    def load(key):
        label = {"stream-en": "Zipformer", "tdt": "Parakeet TDT v2", "apple": "Apple Speech",
                 "eou": "Parakeet Live", "nemotron": "Nemotron"}.get(key, "Whisper " + key)
        notify("Preparing " + label)
        last = -1

        def progress(done, total):
            nonlocal last
            pct = int(100 * done / max(1, total))
            if pct != last:
                last = pct
                notify(f"Downloading {label} · {pct}%")

        cfg = replace(settings, model_size=key)
        if key in ("tdt", "nemotron", "eou"):
            return Fluid(cfg)
        if key == "apple":
            if not asr_apple.is_supported_os():
                raise RuntimeError("Apple Speech requires macOS 26 or later.")
            asr_apple.prepare_locale("en-US")
            return asr_apple.AppleSpeechEngine(replace(cfg, language="en-US"))
        if key == "stream-en":
            if not models.is_available(key).available:
                models.download(key, progress)
            return StreamingEngine(cfg)
        if not asr_whisperkit.model_is_available(key):
            asr_whisperkit.download_model(key, progress)
        try:
            return asr_whisperkit.WhisperKitEngine(cfg, compute_profile=method.get("compute", "default"))
        except asr_whisperkit.WhisperKitServiceError:
            # A cancelled download can leave an incomplete directory behind.
            asr_whisperkit.download_model(key, progress)
            return asr_whisperkit.WhisperKitEngine(cfg, compute_profile=method.get("compute", "default"))

    raw = load(method["engine"])
    review = None
    try:
        if method.get("review"):
            review = load(method["review"])
        notify("Warming up")
        raw.warmup()
        if review:
            review.warmup()
        return LiveEngine(raw, review, trace, method.get("rolling", False))
    except BaseException:
        for model in (raw, review):
            if hasattr(model, "close"):
                model.close()
        raise
