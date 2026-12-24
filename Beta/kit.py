"""Read the adjacent interview kit. Only copy assets pinned by the signed app."""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def records():
    return json.loads(Path(__file__).with_name("model-files.json").read_text(encoding="utf8"))


def seed(models, cache, entries, progress, stopped):
    """Make independent cache files. A broken download recovery must never delete the kit."""
    total = sum(size for size, *_ in entries.values())
    done = 0
    for name, (size, digest, _) in entries.items():
        if stopped():
            return False
        source = models / name
        dest = cache / name
        progress(f"Checking speech models · {done * 100 // total}%")
        done += size
        if dest.is_file() and not dest.is_symlink() and dest.stat().st_size == size and sha(dest) == digest:
            continue
        if (source.is_symlink() or not source.is_file() or source.stat().st_size != size
                or not source.resolve().is_relative_to(models.resolve())):
            raise ValueError(f"Missing or incomplete model file {name}. Unzip the complete test folder again.")
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.parent.resolve().is_relative_to(cache.resolve()):
            raise ValueError("The model cache points outside Sunno Beta.")
        with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
            copy = Path(tmp) / "verified"
            # APFS copy-on-write keeps the original portable and avoids a second full copy.
            if sys.platform != "darwin" or subprocess.run(
                    ["/bin/cp", "-c", str(source), str(copy)], stderr=subprocess.DEVNULL).returncode:
                shutil.copyfile(source, copy)
            if copy.is_symlink() or sha(copy) != digest:
                raise ValueError(f"Model file {name} failed verification. Unzip the test folder again.")
            os.replace(copy, dest)
    return True


def prepare(interviews, cache, progress, stopped):
    if not interviews or interviews.name != "Sunno Interviews.zip":
        return None
    config = interviews.with_name("Sunno Test.json")
    if not config.is_file() or config.is_symlink():
        return None
    if config.stat().st_size > 8192:
        raise ValueError("The test settings file is too large.")
    kit = json.loads(config.read_text(encoding="utf8"))
    if kit.get("format") != 1 or sha(interviews) != kit.get("interviews_sha256"):
        raise ValueError("The interview ZIP does not match this test. Unzip the complete folder again.")
    seed(config.parent / "Models", cache, records(), progress, stopped)
    # A PC timing comparison is valid only on exactly the same audio and test length.
    values = kit.get("pc", {})
    keys = ("first", "p95", "lag", "lag95", "settled")
    if all(isinstance(values.get(key), (float, int)) and math.isfinite(values[key])
           and 0 < values[key] < 1_000_000 for key in keys):
        return {key: values[key] for key in keys}
    return None
