# Native historical CT layer replay for existing ink models

**Source-only Progress Prize research contribution; no contest entry has been submitted.** This contribution is a standalone, Apple Silicon CPU renderer that uses the installed VC Reader shared library to regenerate historical model-input CT layers from a verified local native Zarr array and matching tifxyz mesh. It does not require installing an older VC3D application, changing the installed app, rebuilding full Villa, or accessing the internet during rendering.

The input shift has been documented in [Villa issue #3093](https://github.com/ScrollPrize/villa/issues/3093). The historical interpolation rule and prior independent Python implementation are credited to the [earlier public report and reproducibility notes](https://github.com/andreaenea0/scroll-layers/blob/dae89608440c0918f905f2c23fa2031224b46909/recto/winding/render-compat.md). The contribution here is a corrected **native C++ standalone command using the installed, pinned Dec 5 VC Reader APIs**, with required source-block existence and full-length checks (source identity verified externally), explicit layer order, and completion marker written only after TIFF writes, and verification on two exposed manuscript fields. The separate proposed full Villa CLI patch remains unbuilt; it is not included or claimed as a tested integration.

Earlier standalone Apple Silicon CPU Python work by [AndreasHad04 (commit 3506341)](https://github.com/AndreasHad04/villa-apple-silicon/commit/3506341) reported 99.68% median exact equality over 31 on-grid PHerc0800 layers (remaining differences one gray level); [Carson Rodrigues’s independent PHerc0813 on-grid comparison](https://github.com/rodriguescarson/eligible-scroll-atlas/blob/evidence/window-layer-drift/renderer-check/ongrid.md) reported 99.603% median exact equality across 31 layers, maximum difference one. [Villa issue #2049](https://github.com/ScrollPrize/villa/issues/2049) documents the earlier version-reproducibility problem. These are author-reported comparisons, not our reruns. This is not the first standalone historical renderer on Apple Silicon and no superiority in correctness, ink accuracy or speed over earlier work is claimed. The contribution is the pinned VC Reader native C++ implementation and its independently checked new controls and refusal behavior.

## Real results

| Real previously exposed control | Decoded layers | Exact versus independent compiled component | Exact versus publisher | Maximum difference |
|---|---:|---:|---:|---:|
| PHerc0211 9.362 µm, v9 center, 480 × 320 × 28, reversed | 28 / 28 | 4,300,800 / 4,300,800 | 4,286,519 / 4,300,800 | 1 DN |
| PHerc1447 8.64 µm, w060 intermediate, 256 × 256 × 24, forward | 24 / 24 | 1,572,864 / 1,572,864 | 196,051 / 196,608 | 1 DN |

Only three PHerc1447 output layers had published raster references in this exact 52-layer archived verification (00, 12, 23); the full 24-layer comparison is against an independently reproduced prior component digest. No invalid rays occurred on either real field. A separate reviewer staged the exact original CT blocks and mesh independently, decoded every TIFF using a different library, reproduced all 52 decoded-layer hashes and checked the corrected boundary behavior. A fresh archive extraction and build also passed all 15 synthetic refusals and required positive controls.

These are input reproducibility measurements. They do **not** establish improved ink accuracy, legibility, a new letter, a physically correct writing face, or an eligible direct 3D inference approach. Historical normal discontinuities are intentional for replay, not useful for physical surface tracing. A supported frame and valid source integrity must be verified separately; matching file sizes alone cannot establish that the source is correct.

## Reproduction

The exact independently checked original source archive, including its original private-evaluation wording as historical provenance, has been unpacked unchanged under [`historical-layers/`](historical-layers/README.md). It contains no executable, CT, mesh, model weights, outputs or private source data. The installed Mac arm64 library at the pinned VC Reader revision `20d3626e9ef32ce2cb0be3f75a157c4375d815a9` is a prerequisite. It is not redistributed. The build checks its exact digest. This is not a Linux or generic VC3D build.

Use the explicit `FRAMEWORKS` argument as documented in the included README. Synthetic tests need Python, NumPy and tifffile; runtime rendering does not. Verify the inner source checksum manifest before building:

```sh
cd historical-layers
shasum -a 256 -c SHA256SUMS
sh build_checked.sh "$FRAMEWORKS"
python3 -B smoke.py ./historical-layers
python3 -B edges.py ./historical-layers
```

The full real-source replay requires independently obtained authorized original Zarr inputs and matching chart. It is not bundled. Follow the exact reconstruction IDs, chart identifiers, crop and explicit depth order in the inner README. The public challenge data are subject to their own terms.

See [review summary](REVIEW-SUMMARY.md) and [notices](NOTICE.md). This source-only material is AI-agent work and review. No human-origin upstream contribution, external adoption, prize award or contest entry is asserted. Original project code is released under MIT with project-owner approval; upstream notices accompany the original files. Any actual prize entry requires separate owner approval.
