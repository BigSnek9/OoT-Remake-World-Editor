// The map editor's bridge to MeshCodec (third_party/MeshCodec, GPL-2.0): Nintendo's mesh compression, as TotK and
// this game use it. Built by native/build_mc.sh into oot/mc.dll; called from oot/meshcodec.py with ctypes.
#include "mc_MeshCodec.h"
#include <cstdlib>
#include <cstring>

#define API extern "C" __declspec(dllexport)

static const size_t WORK = 64u << 20;   // (more than any header asks for)

// a .bfres.mc package's decompressed size (0: not a package)
API size_t mc_package_size(const void* src, size_t n) {
    if (n < sizeof(mc::ResMeshCodecPackageHeader)) return 0;
    auto h = static_cast<const mc::ResMeshCodecPackageHeader*>(src);
    return h->magic == mc::ResMeshCodecPackageHeader::cMagic ? h->GetDecompressedSize() : 0;
}

// a whole .bfres.mc package -> the BFRES (with its vertex and index data decoded after it). 1: done
API int mc_decompress_package(const void* src, size_t n, void* dst, size_t dst_size) {
    void* work = std::malloc(WORK);
    if (!work) return 0;
    std::memset(dst, 0, dst_size);
    bool ok = mc::DecompressMC(dst, dst_size, src, n, work, WORK);
    std::free(work);
    return ok ? 1 : 0;
}

// an FMSH stream (header + frames) -> index data, then vertex data (aligned as the header says). 0: done
API unsigned mc_decompress_fmsh(const void* src, size_t n, void* dst, size_t dst_size) {
    void* work = std::malloc(WORK);
    if (!work) return 0xffffffffu;
    unsigned r = mc::DecompressFMSH(dst, dst_size, src, n, work);
    std::free(work);
    return r;
}
