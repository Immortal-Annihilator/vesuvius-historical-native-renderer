// Private offline historical layer renderer. Requires matching VC Reader headers and library.
#include "LegacyInk.hpp"
#include <vc_reader/display.hpp>
#include <vc_reader/image_write.hpp>
#include <vc_reader/tifxyz.hpp>
#include <vc_reader/zarr.hpp>
#include <algorithm>
#include <array>
#include <charconv>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <set>
#include <sstream>
#include <string>

namespace fs = std::filesystem;
using Json = nlohmann::json;
using Key = std::array<int, 3>;

static void require(bool test, const std::string& reason) {
    if (!test) throw std::runtime_error(reason);
}

static int number(const std::string& arg, int low, int high) {
    int value = 0;
    auto stop = arg.data() + arg.size();
    auto result = std::from_chars(arg.data(), stop, value);
    require(result.ec == std::errc{} && result.ptr == stop && value >= low && value <= high, "invalid integer");
    return value;
}

static fs::path local(const std::string& name) {
    require(!name.empty() && name.find(':') == std::string::npos && !name.starts_with("//"), "local paths only");
    return fs::absolute(name).lexically_normal();
}

static vcr::zarr::OpenOptions offline(const std::string& path) {
    require(local(path).is_absolute(), "local source required");
    vcr::zarr::OpenOptions options;
    options.threads = 1;
    options.offline = true;
    options.cacheWrites = false;
    options.offlineFill = false;
    return options;
}

static Json readJson(const fs::path& path) {
    require(fs::is_regular_file(path) && fs::file_size(path) < 1048576, "missing or excessive metadata");
    std::ifstream in(path);
    return Json::parse(in);
}

static void checkChart(const fs::path& mesh) {
    const auto doc = readJson(mesh / "meta.json");
    require(doc.is_object() && doc.at("format") == "tifxyz" && doc.at("type") == "seg", "expected a tifxyz segment");
    require(!doc.contains("components") || (doc.at("components").is_array() && doc.at("components").empty()),
            "component seams are unsupported");
    require(doc.at("scale").is_array() && doc.at("scale").size() == 2, "invalid mesh scale");
    require(!fs::exists(mesh / "mask.tif") && !fs::exists(mesh / "mask.tiff"), "masked grids unsupported");
    for (auto file : {"x.tif", "y.tif", "z.tif"}) require(fs::is_regular_file(mesh / file), "missing coordinates");
}

static void axes(const Json& list) {
    require(list.is_array() && list.size() == 3, "missing or invalid ZYX declaration");
    for (int i = 0; i < 3; ++i) {
        const auto& item = list[i];
        const auto& name = item.is_object() ? item.at("name") : item;
        require(name == std::string(1, "zyx"[i]), "axes must be ZYX");
    }
}

static void placement(const Json& meta) {
    if (!meta.contains("coordinateTransformations")) return;
    const auto& steps = meta.at("coordinateTransformations");
    require(steps.is_array(), "invalid placement");
    for (const auto& step : steps) {
        if (step.at("type") == "scale") {
            const auto& values = step.at("scale");
            require(values.is_array() && values.size() == 3 && values[0].is_number() &&
                    values[0] > 0 && values[1] == values[0] && values[2] == values[0],
                    "expected isotropic scale");
        } else {
            require(step.at("type") == "translation" && step.at("translation") == Json::array({0, 0, 0}),
                    "unsupported placement");
        }
    }
}

static void metadata(const Json& attrs, bool parent) {
    require(attrs.is_object(), "invalid Zarr metadata");
    if (attrs.contains("_ARRAY_DIMENSIONS")) axes(attrs.at("_ARRAY_DIMENSIONS"));
    if (attrs.contains("axes")) axes(attrs.at("axes"));
    placement(attrs);
    if (!attrs.contains("multiscales")) return;
    const auto& multi = attrs.at("multiscales");
    require(parent && multi.is_array() && multi.size() == 1, "ambiguous pyramid");
    const auto& series = multi[0];
    axes(series.at("axes"));
    placement(series);
    const auto& levels = series.at("datasets");
    require(levels.is_array() && !levels.empty() && levels.at(0).at("path") == "0", "expected level zero first");
    placement(levels[0]);
}

static void checkArray(const fs::path& array) {
    require(array.filename() == "0" && !fs::exists(array / "zarr.json"), "expected Zarr v2 array named 0");
    const auto j = readJson(array / ".zarray");
    metadata(j, false);
    for (bool parent : {false, true}) {
        auto path = (parent ? array.parent_path() : array) / ".zattrs";
        if (fs::exists(path)) metadata(readJson(path), parent);
    }
    require(j.at("zarr_format") == 2 && j.at("order") == "C" && j.at("dtype") == "|u1" &&
            j.at("dimension_separator") == "/" && j.at("compressor").is_null() &&
            (j.at("filters").is_null() || (j.at("filters").is_array() && j.at("filters").empty())),
            "expected uncompressed uint8 C-order ZYX with slash-separated chunks");
    for (auto field : {"shape", "chunks"}) {
        const auto& dims = j.at(field);
        require(dims.is_array() && dims.size() == 3, "expected three dimensions");
        for (const auto& d : dims)
            require(d.is_number_integer() && d > 0 && d <= (field[0] == 's' ? 1000000 : 256), "invalid dimensions");
    }
}

static std::set<Key> donors(const legacy_ink::Tile& tile, const vcr::zarr::ArrayMeta& spec,
                            const std::vector<float>& offsets, int& missing) {
    std::set<Key> keys;
    Key previous{-1, -1, -1};
    missing = 0;
    for (int p = 0; p < tile.width * tile.height; ++p) {
        if (!std::isfinite(tile.positions[3 * p])) {
            ++missing;
            continue;
        }
        for (float d : offsets) {
            Key lo{}, hi{};
            for (int axis = 0; axis < 3; ++axis) {
                int i = 3 * p + 2 - axis;
                float point = tile.positions[i] + d * tile.directions[i];
                require(std::isfinite(point) && point >= 0 && point < float(spec.shape.at(axis) - 1),
                        "sample outside L0");
                int v = int(std::floor(point)), edge = int(spec.chunks.at(axis));
                lo[axis] = v / edge;
                hi[axis] = (v + 1) / edge;
            }
            if (lo == previous && hi == lo) continue;
            for (int z = lo[0]; z <= hi[0]; ++z)
                for (int y = lo[1]; y <= hi[1]; ++y)
                    for (int x = lo[2]; x <= hi[2]; ++x)
                        keys.insert({z, y, x});
            previous = lo;
        }
    }
    require(!keys.empty(), "no supported rays");
    return keys;
}

static void render(char** argv) {
    const auto array = local(argv[1]), mesh = local(argv[2]);
    const int x = number(argv[3], 0, 1000000), y = number(argv[4], 0, 1000000);
    const int w = number(argv[5], 1, 1024), h = number(argv[6], 1, 1024), n = number(argv[7], 1, 64);
    require(w * h * n <= 16777216, "excessive crop");
    const std::string sign = argv[8];
    require(sign == "forward" || sign == "flip", "choose forward or flip explicitly");
    auto output = local(argv[9]);
    if (!output.has_filename()) output = output.parent_path();
    require(!fs::exists(output) && !fs::is_symlink(output) && fs::is_directory(output.parent_path()), "need fresh output with existing parent");
    checkChart(mesh);
    checkArray(array);
    vcr::sources::SourceReader::Settings settings;
    settings.options = offline;
    vcr::tifxyz::Reader reader(mesh.string(), false, settings);
    const auto shape = reader.shape();
    require(shape[0] >= 3 && shape[1] >= 3 && shape[0] <= 100000 && shape[1] <= 100000 &&
            shape[0] * shape[1] <= 4194304, "unsupported grid size");
    const auto scale = reader.metadata().scale;
    const double pitch = float(scale[0]);
    require(scale[0] == scale[1] && pitch >= 0.001 && pitch <= 1, "expected isotropic scale");
    const int rows = int(shape[0]), cols = int(shape[1]);
    const int fullW = int(std::round(cols / pitch)), fullH = int(std::round(rows / pitch));
    require(x + w <= fullW && y + h <= fullH, "crop outside chart");
    auto grid = reader.whole();
    require(grid.rows == rows && grid.cols == cols && grid.xyz.size() == std::size_t(rows) * cols * 3,
            "grid shape mismatch");
    require(grid.valid.size() == std::size_t(rows) * cols, "invalid mesh mask");
    for (std::size_t i = 0; i < grid.xyz.size(); i += 3)
        if (!grid.valid[i / 3] || !vcr::tifxyz::vertexValid(grid.xyz.data() + i))
            grid.xyz[i] = grid.xyz[i + 1] = grid.xyz[i + 2] = NAN;
    auto origin = [pitch](int m, int extent, int start) {
        float center = float(m * .5 / pitch);
        float at = -0.5f * (extent - 1.0f) + float(start);
        return (double(at) + center) * pitch;
    };
    vcr::grid::Raster raster{origin(cols, fullW, x), origin(rows, fullH, y), pitch, pitch, w, h};
    const auto tile = legacy_ink::prepare(grid.xyz.data(), rows, cols, raster);
    auto volume = vcr::zarr::openArray(array.string(), offline(array.string()));
    const auto& meta = volume.meta;
    require(meta.dtype == "|u1" && !meta.v3 && meta.codec().empty() && meta.separator == "/" &&
            meta.shape.size() == 3 && meta.chunks.size() == 3, "unexpected volume");
    vcr::grid::Request request;
    request.levels = {vcr::zarr::gridLevel(volume)};
    request.reportInside = true;
    request.offsets.clear();
    for (int k = 0; k < n; ++k)
        request.offsets.push_back((sign == "flip" ? -1.f : 1.f) * (k - (n - 1) * .5f));
    int holes = 0;
    const auto keys = donors(tile, meta, request.offsets, holes);
    for (const auto& key : keys) {
        fs::path p = array;
        for (auto i : key) p /= std::to_string(i);
        require(fs::is_regular_file(p) && fs::file_size(p) == meta.chunkBytes(), "missing or short source block " + p.string());
    }
    const auto data = vcr::grid::sample(tile.points(), request);
    const std::size_t area = std::size_t(w) * h;
    require(data.layers == n && data.values.size() == area * n && data.inside.size() == area, "incomplete result");
    for (std::size_t i = 0; i < area; ++i) {
        const bool valid = std::isfinite(tile.positions[3 * i]);
        require(bool(data.inside[i]) == valid, "coverage disagreement");
        for (int k = 0; k < n; ++k)
            require(std::isfinite(data.values[k * area + i]) == valid, "incomplete ray");
    }
    volume.close();
    require(fs::create_directory(output), "output collision");
    std::vector<std::uint8_t> pixels(area);
    for (int k = 0; k < n; ++k) {
        vcr::display::toUint8(data.values.data() + k * area, area, pixels.data(), nullptr,
                             {1, vcr::display::Rounding::Truncate, true});
        std::ostringstream name;
        name << std::setfill('0') << std::setw(2) << k << ".tif";
        vcr::sources::writeTiff(output / name.str(), pixels.data(), "|u1", h, w);
    }
    Json record = {{"mesh", reader.metadata().uuid}, {"surface_interpolation", "legacy-ink"},
        {"integer_conversion", "truncate"}, {"crop_xywh", {x, y, w, h}}, {"direction", sign},
        {"offsets", request.offsets}, {"shape_zyx", meta.shape}, {"chunk_zyx", meta.chunks},
        {"invalid_rays", holes}, {"donor_keys_zyx", keys}, {"mesh_scale", scale},
        {"offset_normals", "nearest-centered-vertex"}, {"api_commit", "20d3626e9ef32ce2cb0be3f75a157c4375d815a9"}};
    if (holes) {
        auto& indices = record["invalid_row_major_indices"];
        indices = Json::array();
        for (std::size_t i = 0; i < area; ++i)
            if (!data.inside[i]) indices.push_back(i);
        require(indices.size() == std::size_t(holes), "invalid index count");
    }
    std::ofstream out(output / "incomplete.json");
    out.exceptions(std::ios::badbit | std::ios::failbit);
    out << record.dump(2) << '\n';
    out.close();
    fs::rename(output / "incomplete.json", output / "complete.json");
    std::cout << n << " layers, " << keys.size() << " blocks, " << holes << " invalid rays\n";
}

int main(int argc, char** argv) {
    if (argc != 10) {
        std::cerr << "Usage: legacy-render ARRAY/0 SEGMENT.tifxyz X Y W H LAYERS forward|flip NEW_DIRECTORY\n";
        return argc == 2 && std::string(argv[1]) == "--help" ? 0 : 2;
    }
    try {
        render(argv);
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "Refused: " << e.what() << '\n';
        return 1;
    }
}
