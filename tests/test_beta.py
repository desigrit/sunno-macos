"""Beta components used by the macOS app. Does not require a microphone or a model."""
import json
import sys
import tempfile
import hashlib
import zipfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np

from Beta.engines import LiveEngine, METHODS, ROOT, join_draft, words
from Beta.bench import cases, distance, summarize
from Beta.report import assess, metrics, write
from server.config import Settings
from server.engine import Transcript
from server.pipeline import AsrWorker, _Job


class Fake:
    def __init__(self):
        self.settings = Settings()
        self.calls = []
        self.closed = False

    def final(self, audio):
        self.calls.append(len(audio))
        return Transcript("corrected", 1, 1, True)

    def partial(self, audio):
        self.calls.append(len(audio))
        return Transcript("the project was ready for review", 1, 1, False)

    def close(self):
        self.closed = True


class Stream(Fake):
    def reset_stream(self):
        pass

    def stream(self, uid, audio, is_final):
        self.calls.append(len(audio))
        return Transcript("" if is_final else "first", 1, 1, is_final)


def event(t, ms, text=""):
    return dict(type=t, id=1, text=text, ms_at=ms)


def result(ref="one two"):
    return summarize(dict(name="<trial>", accent="Indian English", group="Conversation", reference=ref,
                          pcm=np.zeros(16000), ends=[400, 800]),
                     [event("partial",500,"one"),event("partial",700,"won"),
                      event("final",1200,"one too"),event("correction",1550,"one two")], 0)


class Tests(unittest.TestCase):
    def test_rolling_does_not_guess_at_a_join(self):
        old = "we agreed that the project was ready for review"
        self.assertEqual(join_draft(old, old, "the project was ready for review today"), old+" today")
        self.assertIsNone(join_draft("", old, "the project was ready"))
        self.assertIsNone(join_draft(old, old, "no words agree"))
        repeated = "then one two three one two three"
        self.assertIsNone(join_draft(repeated, repeated, "one two three"))

    def test_rolling_never_trims_final(self):
        raw = Fake()
        wrap = LiveEngine(raw, None, None, True)
        wrap.drafts = ["now the project was ready for review"] * 2
        audio = np.zeros(16000 * 10, np.float32)
        self.assertTrue(wrap.partial(audio).text.startswith("now the project"))
        wrap.final(audio)
        self.assertEqual(raw.calls, [80000, 160000])
        wrap.observe_job(_Job(2, audio, False), "draft")
        self.assertFalse(wrap.drafts)

    def test_empty_fast_pass_still_gets_review_and_each_sample_only_once(self):
        fast, review, events = Stream(), Fake(), []
        fast.settings.model_size = "eou"
        engine = LiveEngine(fast, review, None, False)
        worker = AsrWorker(engine, events.append)
        worker.start()
        try:
            worker.submit_partial(_Job(1, np.zeros(3200), False))
            self.assertTrue(worker.drain(1))
            worker.submit_final(_Job(1, np.zeros(9300), True))
            self.assertTrue(worker.drain(1))
            self.assertEqual(fast.calls, [3200, 6100])
            self.assertEqual(review.calls, [9300])
            self.assertEqual([e["type"] for e in events], ["partial","final","correction"])
        finally:
            worker.stop()
        self.assertTrue(fast.closed and review.closed)

    def test_score(self):
        self.assertEqual(distance(words("It’s a new point."),words("its a point")),1)
        r = result()
        self.assertEqual(r["errors"],0)
        self.assertEqual(r["initial_errors"],1)
        self.assertEqual(r["word_lags_ms"],[800,750])
        self.assertEqual(r["first_ms"],500)
        self.assertEqual(r["settled_ms"],550)
        self.assertEqual(r["retracted"],3)
        self.assertIn("Text in quiet audio",result("")["issues"])

    def test_missing_speech_and_failures_do_not_win(self):
        missing = summarize(dict(name="Blank",group="Conversation",accent="A",reference="One two",
                                 pcm=np.zeros(8)), [], 0)
        self.assertEqual(missing["errors"],2)
        self.assertIsNone(missing["first_ms"])
        self.assertTrue(missing["issues"])
        run = dict(id="zip",trial=1,status="ok",clips=[result(),missing],peak_mib=200,setup_s=2)
        self.assertEqual(assess("zip",metrics([run]),None,{}),"Check failures")
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            meta = dict(suite="quick",hardware="M1",os="26",ram=32,date="now",version="test",
                        repeat=1,methods=["control","zip"])
            report = write(folder,meta,[run,dict(id="control",status="failed",message="Error <test>")])
            self.assertIn("Error &lt;test&gt;",report.read_text(encoding="utf8"))
            self.assertNotIn("<trial>",report.read_text(encoding="utf8"))
            self.assertIn("zip",json.loads((folder/"results.json").read_text())["summary"])

    def test_accuracy_gate(self):
        base = dict(issues=0, first=550, p95=850, settled=1200, wer=8, by_group={"A":10},
                    initial=8, misses=0, lag=600,lag95=900,aligned=100,lateness=0)
        row = dict(base,first=300, lag=400, wer=7)
        self.assertEqual(assess("zip",row,base,dict(suite="full",repeat=2)), "Try live")
        self.assertEqual(assess("zip",dict(row,by_group={"A":11}),base,{}),"Review A")
        self.assertEqual(assess("zip",dict(row,wer=8.1),base,{}),"More errors")
        self.assertEqual(assess("zip",dict(row,lag=610),base,{}),"Review word lag")

    def test_private_audio_replaces_public_clips_and_never_assumes_accuracy(self):
        from Beta.interviews import read_set
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            transcript = "English conversation"
            meta = dict(format=1, reviewed=False, clips=[
                dict(id="clip-01", source="Remote", ends_ms=[420, 980],
                     reference_sha256=hashlib.sha256(transcript.encode()).hexdigest())])
            (root/"interviews.json").write_text(json.dumps(meta))
            (root/"clip-01.txt").write_text(transcript)
            wav = next((ROOT/"Corpus").glob("EDACC-C09*.wav"))
            (root/"clip-01.wav").write_bytes(wav.read_bytes())
            z = root/"examples.zip"
            with zipfile.ZipFile(z, "w") as package:
                for name in ("interviews.json", "clip-01.wav", "clip-01.txt"):
                    package.write(root/name, "pack/"+name)
            for path in (z,root):
                clips = list(cases("full",interviews=path))
                self.assertEqual([c["group"] for c in clips],["Remote","Quiet","Quiet"])
                self.assertEqual(len(clips[0]["ends"]),2)
                self.assertEqual(len(list(cases("endurance", interviews=path))),4)
                self.assertFalse(read_set(path,"full")[1])
            (root/"clip-01.txt").write_text("Human correction")
            self.assertFalse(read_set(root,"full")[0][0]["ends"])
            row = dict(issues=0,first=100,settled=50,lateness=0)
            self.assertEqual(assess("zip",row,row,dict(interviews=True,reviewed=False)), "Review draft text")
            meta["clips"][0]["id"] = "../clip-01"
            (root/"interviews.json").write_text(json.dumps(meta))
            with self.assertRaises(ValueError):
                read_set(root,"full")

    def test_kit_hashes_models_and_comparison(self):
        from Beta.kit import prepare, records, seed, sha
        from unittest.mock import patch
        entries = records()
        self.assertGreater(len(entries), 100)
        for name, (size, digest, url) in entries.items():
            self.assertFalse(Path(name).is_absolute() or ".." in Path(name).parts)
            self.assertGreater(size, 0)
            self.assertEqual(len(digest), 64)
            self.assertTrue(url.startswith("https://huggingface.co/"))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            models, cache = root / "Models", root / "cache"
            models.mkdir()
            sample = models / "example"
            sample.write_bytes(b"weights")
            known = {"example": [7, sha(sample), ""]}
            archive = root / "Sunno Interviews.zip"
            archive.write_bytes(b"test")
            def load():
                return prepare(archive, cache, lambda _: None, lambda: False)
            self.assertIsNone(load())
            times = dict(first=100, p95=200, lag=120, lag95=160, settled=800)
            settings = dict(format=1, interviews_sha256=sha(archive), pc=times)
            (root / "Sunno Test.json").write_text(json.dumps(settings))
            with patch("Beta.kit.records", return_value=known):
                self.assertEqual(load(), times)
                self.assertEqual((cache/"example").read_bytes(), b"weights")
                sample.write_bytes(b"corrupt")
                self.assertEqual(load(), times)
                (cache/"example").write_bytes(b"wrong")
                with self.assertRaisesRegex(ValueError, "verification"):
                    load()
                self.assertEqual((cache/"example").read_bytes(), b"wrong")
                archive.write_bytes(b"other")
                with self.assertRaisesRegex(ValueError, "interview ZIP"):
                    load()
                self.assertFalse(seed(models, cache, known, lambda _: None, lambda: True))

    def test_catalog_and_audio(self):
        self.assertEqual(len(METHODS),15)
        self.assertEqual(len(json.loads((ROOT/"methods.json").read_text(encoding="utf8"))),15)
        for suite,n in [("quick",8),("full",29),("endurance",121)]:
            clips = list(cases(suite))
            self.assertEqual(len(clips),n)
            self.assertTrue(all(np.isfinite(c["pcm"]).all() for c in clips))
            for c in clips:
                if c.get("ends"):
                    self.assertEqual(len(c["ends"]),len(words(c["reference"])))
                    self.assertLess(abs(c["ends"][-1]-len(c["pcm"])/16),1200)


if __name__ == "__main__":
    unittest.main()
