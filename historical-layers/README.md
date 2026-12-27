# Historical CT layers for existing ink models

Private evaluation kit · 27 December 2026 · Apple Silicon · Local CPU

This standalone command recovers historical layer inputs from a local CT array and a matching chart. It uses the installed VC Reader shared library for Zarr, tifxyz, trilinear sampling and TIFF output. The opt-in historical geometry and byte rule follow [the producer](https://github.com/ScrollPrize/villa/tree/87757aa400e795582c5bb4203386d62fc1246373) and [earlier public work](https://github.com/ScrollPrize/villa/issues/3093#issuecomment-7952884080). The [reported input shift](https://github.com/ScrollPrize/villa/issues/3093) motivates this command. A separate patch for the full Villa CLI remains unbuilt.

## Build and test

Use the Mac arm64 VC3D bundle 20d3626-2026-12-05 and Apple Clang with C++20. Keep the bundle in place. The build records its Frameworks directory as the runtime search path. All 23 headers are supplied and pinned. The archive excludes the library, executable, source CT and model weights. Run these commands from the unpacked kit, setting FRAMEWORKS to the absolute path of the matching VC3D.app/Contents/Frameworks directory.

```sh
shasum -a 256 -c SHA256SUMS
sh build_checked.sh "$FRAMEWORKS"
python3 -B smoke.py ./historical-layers
python3 -B edges.py ./historical-layers
```

The two tests require Python 3, NumPy and tifffile. The renderer itself needs no Python. The tests read back the real TIFF files in both depth orders, check a missing vertex and eight-block interpolation, and exercise fifteen refusal cases. The build intentionally declines to overwrite an existing executable. An optional second argument sets the output pathname. The application reports its command family as `legacy-render` in help.

## Run

Pass the local Zarr level-zero array, matching local tifxyz directory, X, Y, width, height, number of layers, direction and fresh output directory in that order. Coordinates start at zero on the full-resolution chart. Width and height must each be at most 1,024. Choose 1 to 64 layers with at most 16,777,216 total samples. One unit of normal displacement equals one native voxel. For example, with the original PHerc0211 v9 inputs described below, set ARRAY to the level-zero directory ending in /0 and MESH to the extracted original segment.

```sh
./historical-layers "$ARRAY" "$MESH" 2720 760 480 320 28 flip ./v9-output
```

For PHerc1447 w060 use the **intermediate** flattened mesh and corresponding native volume. Set ARRAY and MESH to those paths first.

```sh
./historical-layers "$ARRAY" "$MESH" 4080 2080 256 256 24 forward ./w060-output
```

* `forward` uses k − (n − 1) / 2. `flip` reverses that order. Confirm each producer's order independently. Only the two combinations below were tested on real manuscripts.
* Require an existing output parent and a fresh destination. A successful process writes 00.tif onward and publishes complete.json last. Ignore partial directories after a failure. Verify every expected decoded image. The record includes depth offsets, source block keys, mesh scale, crop, and a count of invalid rays. When nonzero, invalid_row_major_indices lists the invalid XY positions as local y × width + x. These return black at every depth. Preserve measured zero intensities.
* Supply verified ZYX, uint8, uncompressed C-order Zarr v2 data with slash-separated full-size blocks. Use a single local untransformed isotropic tifxyz segment in native coordinates, with no component seams or auxiliary mask. Confirm coordinate frame, physical identity, integrity and the level-zero origin externally. The tool rejects declared axis conflicts in the supported metadata and checks required block lengths. It cannot infer an undeclared axis swap, wrong chart or same-size damage. Retain the source manifest. Use trusted immutable input trees and a separate output location.

## Verified controls and limits

| Reconstruction | Crop and direction | Equality to compiled component | Equality to historical reference |
|---|---|---:|---:|
| PHerc0211 20250821151803, 20261028201525-crop1711-lines123-v9 | 480 × 320, flipped 28 | 4,300,800 / 4,300,800 | 4,286,519 / 4,300,800 |
| PHerc1447 20250521151220, 20260928183144-w060 | 256 × 256, forward 24 | 1,572,864 / 1,572,864 | 196,051 / 196,608 |

Both real comparisons use one previously exposed field each. The second has only layers 00, 12 and 23 as published references. The other 21 have a component comparison only. The first field uses a 0.05 pitch at 9.362 µm and the second uses 0.25 at 8.64 µm. Historical normals change discontinuously. Use this for reproducing inputs only. No better legibility, new letters, physical ownership or valid inference for the raw 3D prize follows.

[Header provenance](headers.json) · [Villa license](VILLA-LICENSE.txt) · [JSON license](JSON-LICENSE.txt) · [Reproduction code](src/checked.cpp) · [Geometry](src/LegacyInk.hpp). Keep private pending approval.
