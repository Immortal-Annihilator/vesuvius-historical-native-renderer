"""Offline regression for vc_render_tifxyz. Standard-library Python, no corpus.

python3 -B check_cli.py /path/to/vc_render_tifxyz --expect stock
python3 -B check_cli.py /path/to/new/vc_render_tifxyz --expect patched
"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import tempfile

X, Y, W, H, D = 43, 37, 47, 35, 4
LEGACY = "legacy-ink"


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def write_json(path, obj):
    path.write_text(json.dumps(obj, sort_keys = True, indent = 2) + "\n")


def tiff(plane):
    """Single-strip little-endian 8 by 8 IEEE float32, black-is-zero."""
    tags = [(256, 4, 8), (257, 4, 8), (258, 3, 32), (259, 3, 1),
            (262, 3, 1), (273, 4, 0), (277, 3, 1), (278, 4, 8),
            (279, 4, 256), (284, 3, 1), (339, 3, 3)]
    start = 8 + 2 + len(tags) * 12 + 4
    records = b"".join(struct.pack("<HHII", tag, typ, 1, start if tag == 273 else v)
                       for tag, typ, v in tags)
    return struct.pack("<2sHIH", b"II", 42, 8, len(tags)) + records + struct.pack("<I64f", 0, *plane)


def fixture(root):
    # The entire 80-cube is one real raw block. The test aperture avoids clipping.
    store = root / "volume.zarr"
    block = store / "0/0/0/0"
    block.parent.mkdir(parents = True)
    raw = bytes(min(255, max(1, 3 * x + y + 3 * z))
                for z in range(80) for y in range(80) for x in range(80))
    block.write_bytes(raw)
    write_json(store / ".zgroup", dict(zarr_format = 2))
    axes = [dict(name = a, type = "space") for a in "zyx"]
    levels = [dict(path = "0", coordinateTransformations = [dict(type = "scale", scale = [1, 1, 1])])]
    write_json(store / ".zattrs", dict(multiscales = [dict(name = "/", version = "0.4",
                                                           axes = axes, datasets = levels)]))
    write_json(store / "0/.zarray", dict(zarr_format = 2, shape = [80] * 3, chunks = [80] * 3,
                                          dtype = "|u1", compressor = None, filters = None, order = "C",
                                          fill_value = 0, dimension_separator = "/"))
    chart = root / "curve.tifxyz"
    chart.mkdir()
    vertices = [(-1, -1, -1) if (r, c) == (2, 1) else (8 + 8 * c, 8 + 4 * r, 10 + 3 * (c - 3) ** 2)
                for r in range(8) for c in range(8)]
    for axis, plane in zip("xyz", zip(*vertices)):
        (chart / (axis + ".tif")).write_bytes(tiff(plane))
    meta = dict(format = "tifxyz", type = "seg", scale = [.05, .05], uuid = "curve",
                bbox = [[8, 8, 10], [64, 36, 58]])
    write_json(chart / "meta.json", meta)
    return chart / "meta.json", meta


def oracle():
    """Exact historical values in units of 1/40. All valid values have odd numerator."""
    out = bytearray()
    round_diff = 0
    for k in range(D):
        for y in range(Y, Y + H):
            for x in range(X, X + W):
                # Pixel centers (x + .5, y + .5) at mesh pitch 1/20.
                u, v = 2 * x + 1, 2 * y + 1
                c, r = (u + 20) // 40, (v + 20) // 40
                if (r, c) == (2, 2):  # centered left derivative uses missing vertex (2, 1)
                    out.append(0)
                    continue
                i, frac = divmod(u, 40)
                # F = 3X + Y + 3Z, with the piecewise-linear chord of the quadratic Z.
                base = 62 * 40 + 24 * u + 4 * v + 9 * (40 * (i - 3) ** 2 + (2 * i - 5) * frac)
                # Unit column-cross-row normals at c = 2,3,4 give F slopes 21/5,15/5,3/5.
                slope5 = {2: 21, 3: 15, 4: 3}[c]
                value = base + 4 * (D - 1 - 2 * k) * slope5
                q, rem = divmod(value, 40)
                require(1 <= q < 254 and rem % 2 == 1, "oracle bound or integer tie")
                round_diff += int(rem > 20)
                out.append(q)
    require(out.count(0) == D * 7 * 13 and round_diff > 0, "oracle lost the mask or quantization control")
    return bytes(out), round_diff


def stock_check(raw, mode):
    """Use only the unaffected right side. Keep a fixed guard around half-integer ties."""
    tested = mismatched = 0
    for k in range(D):
        for y in range(Y, Y + H):
            for x in range(60, X + W):
                u, v = (x + .5) / 20, (y + .5) / 20
                if mode == "default":
                    h = (u - 3) ** 2  # centered Hermite exactly reproduces this quadratic
                    nx, nz = -.75 * (u - 3), 1.
                else:
                    i = math.floor(u)
                    t = u - i
                    h = (i - 3) ** 2 + t * (2 * i - 5)
                    a, b = -.75 * (i - 3), -.75 * (i - 2)
                    w0, w1 = (1 - t) / math.hypot(a, 1), t / math.hypot(b, 1)
                    nx, nz = a * w0 + b * w1, w0 + w1
                slope = 3 * (nx + nz) / math.hypot(nx, nz)
                value = 62 + 24 * u + 4 * v + 9 * h + (1.5 - k) * slope
                if abs(value % 1 - .5) <= .02:
                    continue
                tested += 1
                observed = raw[(k * H + y - Y) * W + x - X]
                mismatched += int(observed != round(value))
    require(tested > 3800 and not mismatched, f"{mode}: {mismatched} / {tested} outside stock formula")
    return tested


def read_output(path):
    desc = json.loads((path / "0/.zarray").read_bytes())
    require(desc["shape"] == desc["chunks"] == [D, H, W] and desc["dtype"] == "|u1" and
            desc["order"] == "C" and desc["compressor"] is None and not desc["filters"],
            f"unexpected output array {desc}")
    key = desc.get("dimension_separator", ".").join(["0"] * 3)
    raw = (path / "0" / key).read_bytes()
    require(len(raw) == D * H * W, "missing or truncated chunk")
    return raw, json.loads((path / ".zattrs").read_bytes())


def environment(root):
    config = root / "config"
    config.mkdir()
    write_json(config / "cache.json", dict(version = 1, root = str(root / "cache")))
    (config / "VC3D.ini").write_text("[perf]\nremote_offline = on\nremote_download_automatic = false\n"
                                      "remote_download_parallelism = 1\n")
    env = dict(PATH = "/usr/bin:/bin", LC_ALL = "C", VC3D_CONFIG_DIR = str(config),
               VC_READER_CACHE_DIR = str(root / "catalog"), XDG_CACHE_HOME = str(root / "xdg_cache"),
               XDG_CONFIG_HOME = str(root / "xdg_config"))
    env.update({k: str(root) for k in ("TMPDIR", "TMP", "TEMP", "HOME")})
    env.update({k: "1" for k in ("OMP_NUM_THREADS", "OMP_THREAD_LIMIT", "BLOSC_NTHREADS",
                                 "VECLIB_MAXIMUM_THREADS", "MKL_NUM_THREADS", "OPENCV_FOR_THREADS_NUM",
                                 "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS")})
    return env


def run(cli, expected, root):
    meta_file, meta = fixture(root)
    env = environment(root)
    oracle_raw, round_diff = oracle()
    require(sha(oracle_raw) == "02d5e3bb6e80d45f6b19ab539bf20053a494daec4f2c8d12e6596524f16c479c",
            "analytical fixture changed")
    info = dict(binary_sha256 = sha(cli.read_bytes()), expectation = expected,
                legacy_expected_sha256 = sha(oracle_raw), expected_zero_bytes = oracle_raw.count(0),
                nearest_instead_of_truncate = round_diff, cases = {})
    flags = ["--volume", "volume.zarr", "--segmentation", "curve.tifxyz", "--scale", "1",
             "--crop-x", str(X), "--crop-y", str(Y), "--crop-width", str(W), "--crop-height", str(H),
             "--group-idx", "0", "--num-slices", str(D), "--slice-step", "1", "--voxel-size", "9.362",
             "--voxel-unit", "micrometer", "--cache-gb", "1", "--zarr-compressor", "none",
             "--zarr-separator", "/", "--pyramid", "false"]

    def invoke(case, mode, destination, refusal = None, flip = True, extra = ()):
        args = flags + ["--zarr-output", destination]
        if mode:
            args += ["--surface-interpolation", mode]
        if flip:
            args.append("--flip-normals")
        args += list(extra)
        result = subprocess.run([str(cli)] + args, cwd = root, env = env, stdin = subprocess.DEVNULL,
                                stdout = subprocess.PIPE, stderr = subprocess.STDOUT, text = True, timeout = 20)
        record = info["cases"][case] = dict(status = result.returncode, flags = args)
        folder = root / destination
        if refusal:
            require(result.returncode == 1 and refusal in result.stdout, case + " wrong refusal: " + result.stdout)
            record["diagnostic"] = refusal
            return None
        require(result.returncode == 0, case + " failed: " + result.stdout)
        raw, attrs = read_output(folder)
        record["sha256"] = sha(raw)
        if mode == LEGACY:
            want = oracle_raw if flip else b"".join(reversed([oracle_raw[i:i + H * W]
                                                         for i in range(0, len(oracle_raw), H * W)]))
            require(raw == want, case + f" disagrees with exact historical formula at {sum(a != b for a, b in zip(raw, want))} bytes")
            for key, value in dict(surface_interpolation = LEGACY, offset_normals = "nearest-centered-vertex",
                                   flip_normals = flip, integer_conversion = "truncate", crop_xywh = [X, Y, W, H]).items():
                require(attrs.get(key) == value, f"{case} metadata mismatch: {key}")
        else:
            record["checked_samples"] = stock_check(raw, case)
            record["differ_from_oracle"] = sum(a != b for a, b in zip(raw, oracle_raw))
            require(record["differ_from_oracle"] > 0, "stock unexpectedly equals legacy")
        return raw

    default = invoke("default", None, "default.zarr")
    linear = invoke("linear", "linear", "linear.zarr")
    require(default != linear, "stock interpolation switch has no effect")
    if expected == "stock":
        invoke("unsupported", LEGACY, "forbidden.zarr", "invalid --surface-interpolation")
        require(not (root / "forbidden.zarr").exists(), "unexpected legacy output")
    else:
        path = "nested/legacy.zarr/"
        invoke("historical", LEGACY, path)
        invoke("unflipped", LEGACY, "forward.zarr", flip = False)
        folder = root / path
        def snapshot():
            return {str(p.relative_to(folder)): sha(p.read_bytes()) for p in folder.rglob("*") if p.is_file()}
        before = snapshot()
        invoke("reuse", LEGACY, path, "refuses existing output directories")
        require(snapshot() == before, "reuse modified output")
        invoke("resume", LEGACY, "resume.zarr", "requires one new output", extra = ["--resume"])
        write_json(meta_file, dict(meta, components = [[0, 4], [4, 8]]))
        invoke("seam", LEGACY, "seam.zarr", "cannot interpret masked component seams")
        require(not any((root / p).exists() for p in ("resume.zarr", "seam.zarr")), "created refused output")
    return info


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description = __doc__)
    parser.add_argument("binary", type = Path)
    parser.add_argument("--expect", choices = ("stock", "patched"), required = True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(dir = Path.cwd()) as temp:
        result = run(args.binary.resolve(strict = True), args.expect, Path(temp))
    print(json.dumps(result, indent = 2))
