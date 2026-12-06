set(VPX_DIR "${PRESTO_SOURCE_DIR}/platforms/media_backends/libvpx")

if(PRESTO_ARCH STREQUAL "x64")
  include("${PRESTO_PORT_DIR}/cmake/libvpx_x64_asm.cmake")
endif()
presto_snapshot_paths(vpx_sources ${PRESTO_LIBVPX_SOURCES})
add_library(libvpx STATIC ${vpx_sources} ${VPX_ASM_OBJECTS})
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
if(PRESTO_ARCH STREQUAL "arm64")
  presto_whole_program_optimization(libvpx)
else()
  set_source_files_properties(${VPX_ASM_OBJECTS} PROPERTIES EXTERNAL_OBJECT TRUE GENERATED TRUE)
  add_dependencies(libvpx libvpx_int_extract)
endif()
add_dependencies(libvpx presto_sources)
