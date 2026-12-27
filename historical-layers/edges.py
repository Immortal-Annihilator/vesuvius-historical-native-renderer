"""Cross-block and metadata cases inspired by the independent one-ray review."""
import sys
import json
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from smoke import read, environment, invoke
from check_cli import tiff, fixture, write_json

def boundary(binary, work):
    env = environment(work)
    mesh = work / "test.tifxyz"
    mesh.mkdir()
    write_json(mesh / "meta.json", dict(format = "tifxyz", type = "seg", scale = [1, 1], uuid = "flat"))
    array = work / "vol/0"
    keys = list(product(range(2), repeat = 3))
    for k, (z, y, x) in enumerate(keys):
        path = array / str(z) / str(y) / str(x)
        path.parent.mkdir(parents = True, exist_ok = True)
        path.write_bytes(bytes([80 + 8 * k]) * (32 ** 3))
    write_json(array / ".zarray", dict(zarr_format = 2, shape = [64] * 3, chunks = [32] * 3, order = "C",
                                       compressor = None, filters = None, dtype = "|u1", fill_value = 0, dimension_separator = "/"))
    def set_tangent(point):
        pts = [(29 + c, 29 + r, 31.5) for r in range(8) for c in range(8)]
        pts[3 * 8 + 4] = point
        for axis, plane in zip("xyz", zip(*pts)):
            (mesh / (axis + ".tif")).write_bytes(tiff(plane))

    args = [array, mesh, 2, 2, 1, 1, 2, "forward"]
    def denied(name, reason):
        invoke(binary, work, env, [*args, name], reason)
        assert not (work / name).exists()

    for k, tangent in enumerate([(-1, 32, 31.5), (33, -1, 31.5), (33, 32, -1)]):
        set_tangent(tangent)
        denied("negative" + str(k), "no supported rays")
    set_tangent((33, 32, 31.5))
    write_json(array / ".zattrs", {"_ARRAY_DIMENSIONS": ["x", "y", "z"]})
    denied("array_axes", "axes must be ZYX")
    write_json(array / ".zattrs", {"_ARRAY_DIMENSIONS": ["z", "y", "x"]})
    info = dict(axes = ["y", "z", "x"], datasets = [dict(path = "0")])
    def group():
        write_json(array.parent / ".zattrs", {"multiscales": [info]})
    group()
    denied("parent_axes", "axes must be ZYX")
    info["axes"] = ["z", "y", "x"]
    info["datasets"] = [dict(path = "1"), dict(path = "0")]
    group()
    denied("level", "expected level zero first")
    info["datasets"] = [dict(path = "0", coordinateTransformations = [dict(type = "translation", translation = [1, 0, 0])])]
    group()
    denied("translation", "unsupported placement")
    info["datasets"] = [dict(path = "0")]
    group()
    invoke(binary, work, env, [*args, "flat"])
    doc, stack = read(work / "flat", [2, 2, 1, 1], 2, "forward")
    assert doc["donor_keys_zyx"] == list(map(list, keys)) and stack.ravel().tolist() == [92, 124]
    (array / "1/1/1").rename(work / "withheld")
    denied("corner", "missing or short source block")


def mask(binary, work):
    env = environment(work)
    fixture(work)
    crop = [43, 37, 47, 35]
    invoke(binary, work, env, ["volume.zarr/0", "curve.tifxyz", *crop, 4, "flip", "mixed"])
    meta, image = read(work / "mixed", crop, 4, "flip")
    expected = [47 * y + x for y in range(13) for x in range(7)]
    assert meta["invalid_row_major_indices"] == expected and meta["invalid_rays"] == len(expected)
    assert (image == 0).all(axis = 0).ravel().nonzero()[0].tolist() == expected
    print("Three invalid tangents, four metadata errors and missing corner rejected. Eight keys and 91 invalid indices verified.")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    for test in (boundary, mask):
        with TemporaryDirectory() as work:
            test(Path(sys.argv[1]).resolve(strict = True), Path(work))
