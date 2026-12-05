# ARM64 libvpx for Opera.framework (legacy target `libvpx`, see
# scripts/libvpx_setup.py). The bundled Makefile is dry-run at configure time;
# its configure step (target generic-gnu, `-arch arm64 -mmacosx-version-min=11.0`)
# writes vpx_config.h, vpx_rtcd.h and the other generated files into
# ${PRESTO_VPX_DIR} (the legacy tmp/slices/arm64) and libvpx's make prints the
# commands that CMake runs here, unchanged and in the same working directory:
# the portable C compiles with the slice's gcc command line (generic-gnu
# assembles nothing), `ar -rusc libvpx_g.a <members>` and `cp libvpx_g.a libvpx.a`.

set(PRESTO_VPX_LIBRARY "${PRESTO_VPX_DIR}/libvpx.a")
set(_vpx_inventory "${PRESTO_STATE_DIR}/libvpx.cmake")
message(STATUS "Configuring libvpx with the bundled Makefile")
execute_process(
  COMMAND "${Python3_EXECUTABLE}" -I "${PRESTO_PORT_DIR}/scripts/libvpx_setup.py"
          --snapshot "${PRESTO_SOURCE_DIR}" --build "${PRESTO_VPX_DIR}" --inventory "${_vpx_inventory}"
  RESULT_VARIABLE _vpx_rc)
if(NOT _vpx_rc EQUAL 0)
  message(FATAL_ERROR "libvpx configuration failed (${_vpx_rc}); see ${PRESTO_STATE_DIR}/libvpx-dry-run.log")
endif()
include("${_vpx_inventory}")

# libvpx's build scripts and headers decide the configuration and the RTCD and
# offset headers, so editing one (or deleting a generated header) reconfigures.
file(GLOB_RECURSE _vpx_inputs LIST_DIRECTORIES false "${PRESTO_SOURCE_DIR}/platforms/media_backends/libvpx/*")
list(FILTER _vpx_inputs EXCLUDE REGEX "\\.(c|asm)$")
list(FILTER _vpx_inputs EXCLUDE REGEX "/build/opera/unix/tmp/")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS
  ${_vpx_inputs} ${PRESTO_VPX_GENERATED} "${PRESTO_PORT_DIR}/scripts/libvpx_setup.py")
file(GLOB_RECURSE _vpx_headers LIST_DIRECTORIES false "${PRESTO_SOURCE_DIR}/platforms/media_backends/libvpx/*.h")
list(FILTER _vpx_headers EXCLUDE REGEX "/build/opera/unix/tmp/")

set(_vpx_outputs "")
list(LENGTH PRESTO_VPX_C_SOURCES _n)
math(EXPR _last "${_n} - 1")
foreach(i RANGE ${_last})  # libvpx_setup.py fails unless there is at least one C source
  list(GET PRESTO_VPX_C_SOURCES ${i} src)
  list(GET PRESTO_VPX_C_OBJECTS ${i} obj)
  set(out "${PRESTO_VPX_DIR}/${obj}")
  cmake_path(GET out PARENT_PATH out_dir)
  add_custom_command(OUTPUT "${out}"
    COMMAND "${CMAKE_COMMAND}" -E make_directory "${out_dir}"
    COMMAND ${PRESTO_VPX_CC} ${PRESTO_VPX_C_FLAGS} -c -o "${obj}" "${src}"
    DEPENDS "${src}" ${_vpx_headers} ${PRESTO_VPX_GENERATED}
    WORKING_DIRECTORY "${PRESTO_VPX_DIR}"
    COMMENT "[CC] ${obj}"
    VERBATIM)
  list(APPEND _vpx_outputs "${out}")
endforeach()
list(LENGTH PRESTO_VPX_ASM_SOURCES _n)
if(_n GREATER 0 AND NOT PRESTO_YASM)
  message(FATAL_ERROR "The libvpx build prints ${_n} yasm commands but yasm was not found.")
endif()
if(_n GREATER 0)  # none for generic-gnu (foreach RANGE 0 -1 would still iterate)
  math(EXPR _last "${_n} - 1")
  foreach(i RANGE ${_last})
    list(GET PRESTO_VPX_ASM_SOURCES ${i} src)
    list(GET PRESTO_VPX_ASM_OBJECTS ${i} obj)
    set(out "${PRESTO_VPX_DIR}/${obj}")
    cmake_path(GET out PARENT_PATH out_dir)
    add_custom_command(OUTPUT "${out}"
      COMMAND "${CMAKE_COMMAND}" -E make_directory "${out_dir}"
      COMMAND "${PRESTO_YASM}" ${PRESTO_VPX_ASM_FLAGS} -o "${obj}" "${src}"
      DEPENDS "${src}" ${PRESTO_VPX_ASM_DEPS_${i}} ${PRESTO_VPX_GENERATED}
      WORKING_DIRECTORY "${PRESTO_VPX_DIR}"
      COMMENT "[AS] ${obj}"
      VERBATIM)
    list(APPEND _vpx_outputs "${out}")
  endforeach()
endif()

# Archive in libvpx's member order (a fresh archive each time, as after a
# clean slice), then libvpx's final copy.
list(GET PRESTO_VPX_AR_COMMAND 0 _vpx_ar)
add_custom_command(OUTPUT "${PRESTO_VPX_DIR}/libvpx_g.a" "${PRESTO_VPX_LIBRARY}"
  COMMAND "${CMAKE_COMMAND}" -E rm -f libvpx_g.a
  COMMAND ${PRESTO_VPX_AR_COMMAND}
  COMMAND ${PRESTO_VPX_FINAL_COMMAND}
  DEPENDS ${_vpx_outputs}
  WORKING_DIRECTORY "${PRESTO_VPX_DIR}"
  COMMENT "[AR] libvpx_g.a, [CP] libvpx.a < libvpx_g.a"
  VERBATIM)
add_custom_target(libvpx DEPENDS "${PRESTO_VPX_LIBRARY}")
