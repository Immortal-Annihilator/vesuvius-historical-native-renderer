// Opt-in approximation to November 2026 raw ink-model inputs. Never for surface editing.
// Recreates the nearest-vertex discontinuities of the historical renderer on purpose.
#pragma once
#include <vc_reader/grid.hpp>

#include <cmath>
#include <cstddef>
#include <cstdint>
#include <limits>
#include <stdexcept>
#include <vector>

namespace legacy_ink {

struct Tile {
    std::vector<float> positions, directions;
    int width, height;

    vcr::grid::Points points() const {
        return {positions.data(), directions.data(), width, height};
    }
};

// One complete, contiguous, single-piece mesh. Invalid sentinels must already be NaNs.
// Guard the whole position cell and the selected knot's centered differences independently.
// No extrapolation, one-sided derivatives, patch-normal fallback or extra axis shift.
inline Tile prepare(const float* xyz, int rows, int cols, const vcr::grid::Raster& raster)
{
    if (!xyz || rows < 3 || cols < 3 || raster.width <= 0 || raster.height <= 0 ||
        raster.kx != 0 || raster.ky != 0 || !(raster.sx > 0) || !(raster.sy > 0) ||
        !std::isfinite(raster.sx) || !std::isfinite(raster.sy) ||
        !std::isfinite(raster.x0) || !std::isfinite(raster.y0))
        throw std::invalid_argument("legacy-ink requires an axis-aligned raster and a complete mesh");

    const float missing = std::numeric_limits<float>::quiet_NaN();
    Tile tile{{}, {}, raster.width, raster.height};
    tile.positions.assign(std::size_t(raster.width) * raster.height * 3, missing);
    tile.directions.assign(tile.positions.size(), missing);
    const auto at = [&](int row, int col) {
        return xyz + (std::size_t(row) * cols + col) * 3;
    };
    const auto valid = [](const float* p) {
        return std::isfinite(p[0]) && std::isfinite(p[1]) && std::isfinite(p[2]);
    };
    for (int j = 0; j < raster.height; ++j) {
        const float y = float(raster.y0 + double(j) * raster.sy);
        if (!(y >= 0 && double(y) < rows - 1)) continue;
        const int iy = int(y);
        const float fy = y - float(iy);
        const int row = iy + int(fy >= 0.5f);
        if (row <= 0 || row >= rows - 1) continue;

        for (int i = 0; i < raster.width; ++i) {
            const float x = float(raster.x0 + double(i) * raster.sx);
            if (!(x >= 0 && double(x) < cols - 1)) continue;
            const int ix = int(x);
            const float fx = x - float(ix);
            const int col = ix + int(fx >= 0.5f);
            if (col <= 0 || col >= cols - 1) continue;

            const float *a = at(iy, ix), *b = at(iy, ix + 1);
            const float *c = at(iy + 1, ix), *d = at(iy + 1, ix + 1);
            const float *left = at(row, col - 1), *right = at(row, col + 1);
            const float *top = at(row - 1, col), *bottom = at(row + 1, col);
            if (!valid(a) || !valid(b) || !valid(c) || !valid(d) ||
                !valid(left) || !valid(right) || !valid(top) || !valid(bottom))
                continue;
            float du[3], dv[3], position[3];
            for (int k = 0; k < 3; ++k) {
                du[k] = right[k] - left[k];
                dv[k] = bottom[k] - top[k];
                position[k] = (a[k] * (1 - fx) + b[k] * fx) * (1 - fy) +
                              (c[k] * (1 - fx) + d[k] * fx) * fy;
            }
            const float n[3]{du[1] * dv[2] - du[2] * dv[1],
                             du[2] * dv[0] - du[0] * dv[2],
                             du[0] * dv[1] - du[1] * dv[0]};
            const float norm = std::sqrt(n[0] * n[0] + n[1] * n[1] + n[2] * n[2]);
            if (!(norm > 0) || !std::isfinite(norm) || !valid(position)) continue;
            const std::size_t offset = (std::size_t(j) * raster.width + i) * 3;
            for (int k = 0; k < 3; ++k) {
                tile.positions[offset + k] = position[k];
                tile.directions[offset + k] = n[k] / norm;
            }
        }
    }
    return tile;
}

}  // namespace legacy_ink
