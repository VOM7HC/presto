# libvpx for the browser DLL (Release|ARM64), ported from
# platforms/media_backends/libvpx/build/opera/msvc2010/libvpx.vcxproj.
#
# The compile items come from the project itself (inventory.cmake,
# PRESTO_LIBVPX_SOURCES): for ARM64 it compiles the generic C sources and the
# NEON variance and SAD kernels (vp8/common/arm/neon/variance_arm64.c) and
# excludes the x86 C files. The x86 Yasm items, vsyasm.targets and the
# libvpx_asm_offsets / libvpx_int_extract helper projects are x64-only: their
# ProjectReferences and the solution's Release|ARM64 mapping skip them.

set(VPX_DIR "${PRESTO_SOURCE_DIR}/platforms/media_backends/libvpx")

presto_snapshot_paths(vpx_sources ${PRESTO_LIBVPX_SOURCES})
add_library(libvpx STATIC ${vpx_sources})
target_include_directories(libvpx PRIVATE
  "${VPX_DIR}/build/opera/msvc" "${VPX_DIR}" "${VPX_DIR}/vp8/common" "${VPX_DIR}/vp8/decoder")
target_compile_definitions(libvpx PRIVATE WIN32 NDEBUG _CRT_SECURE_NO_WARNINGS HAVE_CONFIG_H=vpx_config.h _UNICODE UNICODE)
target_compile_options(libvpx PRIVATE /W0 /O2 ${PRESTO_MSBUILD_CL_DEFAULTS} /GS /Zc:wchar_t /EHsc)
set_target_properties(libvpx PROPERTIES
  MSVC_RUNTIME_LIBRARY MultiThreaded
  MSVC_DEBUG_INFORMATION_FORMAT "")
# The project sets WholeProgramOptimization=false, but windows-arm64.yml builds
# the solution with the global property WholeProgramOptimization=true, which
# overrides it: the objects get /GL and the librarian runs with /LTCG.
presto_whole_program_optimization(libvpx)
add_dependencies(libvpx presto_sources)
