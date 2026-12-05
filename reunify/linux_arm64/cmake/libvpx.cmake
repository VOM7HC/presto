# libvpx for the browser (quix libvpx.flow.py: build/libvpx/libvpx.a).
#
# scripts/libvpx_setup.py runs the bundled build/opera/unix/Makefile in dry-run
# mode at configure time. On AArch64 Linux its recipe configures libvpx with
# the Opera options and --target=generic-gnu (portable C, no assembly; yasm is
# named by --as=yasm but never runs, PIC, runtime CPU detection, no
# multithreading or postprocessing), and libvpx's make writes vpx_config.h,
# vpx_config.c and vpx_rtcd.h. The printed commands become the C objects, the
# libvpx_g.a archive (same member order) and the strip step that produces
# libvpx.a.

set(PRESTO_VPX_DIR "${CMAKE_BINARY_DIR}/libvpx")
set(PRESTO_VPX_LIBRARY "${PRESTO_VPX_DIR}/libvpx.a")
set(_vpx_inventory "${PRESTO_STATE_DIR}/libvpx.cmake")
message(STATUS "Configuring libvpx (generic-gnu) with the bundled Makefile")
execute_process(
  COMMAND "${Python3_EXECUTABLE}" "${PRESTO_PORT_DIR}/scripts/libvpx_setup.py"
          --snapshot "${PRESTO_SOURCE_DIR}" --build "${PRESTO_VPX_DIR}" --inventory "${_vpx_inventory}"
  RESULT_VARIABLE _vpx_rc)
if(NOT _vpx_rc EQUAL 0)
  message(FATAL_ERROR "libvpx configuration failed (${_vpx_rc}); see ${PRESTO_STATE_DIR}/libvpx-dry-run.log")
endif()
include("${_vpx_inventory}")

# The configuration depends on libvpx's build scripts and headers (the RTCD
# header and vpx_config.* are generated from them) and on the generated files
# themselves, so editing or deleting one reconfigures.
file(GLOB_RECURSE _vpx_inputs LIST_DIRECTORIES false RELATIVE "${PRESTO_CANONICAL_DIR}"
  "${PRESTO_CANONICAL_DIR}/platforms/media_backends/libvpx/*")
list(FILTER _vpx_inputs EXCLUDE REGEX "\\.(c|asm)$")
list(TRANSFORM _vpx_inputs PREPEND "${PRESTO_CANONICAL_DIR}/")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS
  ${_vpx_inputs} ${PRESTO_VPX_GENERATED} "${PRESTO_PORT_DIR}/scripts/libvpx_setup.py")

# Archive members in libvpx's order. C sources compile with CMake from the
# dry-run flags; '-I.' became the libvpx build directory. generic-gnu has only
# C members (libvpx_setup.py rejects any assembler command).
set(_vpx_archive_sources "")
foreach(member IN LISTS PRESTO_VPX_MEMBERS)
  list(FIND PRESTO_VPX_C_OBJECTS "${member}" ci)
  if(ci LESS 0)
    message(FATAL_ERROR "libvpx archive member ${member} has no compile command")
  endif()
  list(GET PRESTO_VPX_C_SOURCES ${ci} src)
  list(APPEND _vpx_archive_sources "${src}")
endforeach()
add_library(libvpx_g STATIC ${_vpx_archive_sources})
presto_shell_group(_vpx_c_group ${PRESTO_VPX_C_FLAGS})
set_target_properties(libvpx_g PROPERTIES
  OUTPUT_NAME vpx_g
  ARCHIVE_OUTPUT_DIRECTORY "${PRESTO_VPX_DIR}"
  COMPILE_OPTIONS "${_vpx_c_group}"
  POSITION_INDEPENDENT_CODE OFF)
add_dependencies(libvpx_g presto_sources)
# vpx_config.h and vpx_rtcd.h exist before the build (they are configure
# outputs); compiler dependency files track who includes them.

# build/make/Makefile: strip --strip-unneeded, keeping every global symbol.
list(GET PRESTO_VPX_STRIP_COMMAND 0 _vpx_strip)
add_custom_command(OUTPUT "${PRESTO_VPX_LIBRARY}"
  COMMAND sh -c "${_vpx_strip}"
  DEPENDS libvpx_g "$<TARGET_FILE:libvpx_g>"
  WORKING_DIRECTORY "${PRESTO_VPX_DIR}"
  COMMENT "Stripping libvpx.a"
  VERBATIM)
add_custom_target(libvpx DEPENDS "${PRESTO_VPX_LIBRARY}")
