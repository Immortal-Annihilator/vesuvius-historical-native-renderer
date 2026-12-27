"""Exercise the local C++ command on a synthetic fixture including a hole."""
from pathlib import Path
from tempfile import TemporaryDirectory
from hashlib import sha256
import json
import subprocess
import sys
import tifffile
import numpy as np

HERE = Path(__file__).resolve().parent
if not (HERE / "check_cli.py").exists():
    sys.path.insert(0, str(HERE.parent / "cli_check27"))
from check_cli import fixture, oracle, environment, write_json

def invoke(binary, root, env, flags, error = None):
    command = [str(binary), *map(str, flags)]
    done = subprocess.run(command, cwd = root, env = env, stdin = subprocess.DEVNULL,
                          stdout = subprocess.PIPE, stderr = subprocess.STDOUT, text = True, timeout = 40)
    print(flags[-1], done.returncode, done.stdout.strip()[:165], flush = True)
    if error is None:
        assert done.returncode == 0, done.stdout
    else:
        assert done.returncode == 1 and error in done.stdout, done.stdout


def read(directory, crop, n, sign):
    x, y, w, h = crop
    assert {f.name for f in directory.iterdir()} == {"complete.json", *(f"{k:02d}.tif" for k in range(n))}
    meta = json.loads((directory / "complete.json").read_bytes())
    assert meta["crop_xywh"] == list(crop) and meta["direction"] == sign
    assert meta["offsets"] == [(1 if sign == "forward" else -1) * (k - (n - 1) / 2) for k in range(n)]
    assert meta["surface_interpolation"] == "legacy-ink" and meta["integer_conversion"] == "truncate"
    assert meta["offset_normals"] == "nearest-centered-vertex"
    assert meta["api_commit"] == "20d3626e9ef32ce2cb0be3f75a157c4375d815a9"
    data = np.stack([tifffile.imread(directory / f"{k:02d}.tif", maxworkers = 1) for k in range(n)])
    assert data.shape == (n, h, w) and data.dtype == np.uint8
    return meta, data


def run(binary, tmp):
    env = environment(tmp)
    path, meta = fixture(tmp)
    crop = (43, 37, 47, 35)
    inputs = ["volume.zarr/0", "curve.tifxyz"]
    args = [*inputs, *crop, 4]
    expected, _ = oracle()
    assert sha256(expected).hexdigest() == "02d5e3bb6e80d45f6b19ab539bf20053a494daec4f2c8d12e6596524f16c479c"
    for sign in ("flip", "forward"):
        invoke(binary, tmp, env, [*args, sign, sign + "/"])
        info, stack = read(tmp / sign, crop, 4, sign)
        assert info["donor_keys_zyx"] == [[0, 0, 0]] and info["invalid_rays"] == 91
        observed = stack if sign == "flip" else stack[::-1]
        print("Decoded", sign, sha256(observed.tobytes()).hexdigest(), flush = True)
        assert observed.tobytes() == expected
    def snapshot():
        return {p.name: sha256(p.read_bytes()).hexdigest() for p in (tmp / "flip").iterdir()}
    before = snapshot()
    invoke(binary, tmp, env, [*args, "flip", "flip"], "need fresh output")
    assert snapshot() == before
    def refusal(test, request, diagnostic):
        invoke(binary, tmp, env, [*request, test], diagnostic)
        assert not (tmp / test).exists()
    refusal("outside", [*inputs, 142, 60, 25, 30, 4, "flip"], "crop outside chart")
    refusal("sign", [*args, "guess"], "choose forward or flip")
    refusal("nonlocal", ["nonlocal:fixture", *args[1:], "flip"], "local paths only")
    write_json(path, dict(meta, components = [[0, 2], [2, 8]]))
    refusal("seam", [*args, "flip"], "component seams")
    write_json(path, meta)
    block = tmp / "volume.zarr/0/0/0/0"
    block.rename(tmp / "saved")
    refusal("missing", [*args, "flip"], "missing or short source block")
    block.write_bytes((tmp / "saved").read_bytes()[:-1])
    refusal("truncated", [*args, "flip"], "missing or short source block")
    print("Both orders reproduced and seven refusals passed")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    with TemporaryDirectory() as work:
        run(Path(sys.argv[1]).resolve(strict = True), Path(work))
