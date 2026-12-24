"""Exercise the portable layout on a clean Mac using public models only."""
import concurrent.futures
import pathlib
import sys
import tempfile
import time
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from Beta.kit import records, seed, sha


def fetch(pair):
    name, (size, digest, url) = pair
    path = source/name
    path.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(4):
        try:
            urllib.request.urlretrieve(url + ("?download=true" if attempt % 2 else ""), path)
            if path.stat().st_size != size or sha(path) != digest:
                raise ValueError("Incomplete model " + name)
            return
        except (OSError, ValueError):
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)


if __name__ == "__main__":
    cache = pathlib.Path.home() / "Library/Application Support/Sunno Beta"
    group = sys.argv[1]
    assert group in ("CoreML", "whisperkit")
    entries = {name: value for name, value in records().items()
               if name.startswith((group + "/", "stream-models/"))}
    with tempfile.TemporaryDirectory() as tmp:
        source = pathlib.Path(tmp) / "Models"
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(fetch, entries.items()))
        assert seed(source, cache, entries, lambda _: None, lambda: False)
        print("Verified and imported", len(entries), "portable model files")
