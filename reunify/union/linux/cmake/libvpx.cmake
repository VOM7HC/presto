# libvpx for the browser (quix libvpx.flow.py: build/libvpx/libvpx.a).
#
# scripts/libvpx_setup.py runs the bundled build/opera/unix/Makefile in dry-run
# mode at configure time. Its recipe configures libvpx with the Opera options
# (x86_64-linux-gcc, yasm, PIC, runtime CPU detection, no multithreading or
# postprocessing) and libvpx's make writes vpx_config.h, vpx_rtcd.h,
# vpx_config.asm and asm_enc_offsets.asm. The printed commands become the
# C objects, the Yasm custom commands, the libvpx_g.a archive (same member
# order) and the strip step that produces libvpx.a.

set(PRESTO_VPX_DIR "${CMAKE_BINARY_DIR}/libvpx")
set(PRESTO_VPX_LIBRARY "${PRESTO_VPX_DIR}/libvpx.a")
set(_vpx_inventory "${PRESTO_STATE_DIR}/libvpx.cmake")
message(STATUS "Configuring libvpx with the bundled Makefile")
execute_process(
  COMMAND "${Python3_EXECUTABLE}" "${PRESTO_PORT_DIR}/scripts/libvpx_setup.py"
          --target "${PRESTO_VPX_TARGET}" --snapshot "${PRESTO_SOURCE_DIR}" --build "${PRESTO_VPX_DIR}" --inventory "${_vpx_inventory}"
  RESULT_VARIABLE _vpx_rc)
if(NOT _vpx_rc EQUAL 0)
  message(FATAL_ERROR "libvpx configuration failed (${_vpx_rc}); see ${PRESTO_STATE_DIR}/libvpx-dry-run.log")
endif()
include("${_vpx_inventory}")

# The configuration depends on libvpx's build scripts and headers (the offset
# tables and RTCD header are generated from them) and on the generated files
# themselves, so editing or deleting one reconfigures.
file(GLOB_RECURSE _vpx_inputs LIST_DIRECTORIES false RELATIVE "${PRESTO_CANONICAL_DIR}"
  "${PRESTO_CANONICAL_DIR}/platforms/media_backends/libvpx/*")
list(FILTER _vpx_inputs EXCLUDE REGEX "\\.(c|asm)$")
list(TRANSFORM _vpx_inputs PREPEND "${PRESTO_CANONICAL_DIR}/")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS
  ${_vpx_inputs} ${PRESTO_VPX_GENERATED} "${PRESTO_PORT_DIR}/scripts/libvpx_setup.py")

# Yasm objects, assembled in the libvpx build directory as libvpx's make does.
if(PRESTO_VPX_ASM_SOURCES)
  list(LENGTH PRESTO_VPX_ASM_SOURCES _n)
  math(EXPR _last "${_n} - 1")
  foreach(i RANGE ${_last})
    list(GET PRESTO_VPX_ASM_SOURCES ${i} src)
    list(GET PRESTO_VPX_ASM_OBJECTS ${i} obj)
    set(out "${PRESTO_VPX_DIR}/${obj}")
    cmake_path(GET out PARENT_PATH out_dir)
    add_custom_command(OUTPUT "${out}"
      COMMAND "${CMAKE_COMMAND}" -E make_directory "${out_dir}"
      COMMAND "${PRESTO_YASM}" ${PRESTO_VPX_ASM_FLAGS} -o "${obj}" "${src}"
      DEPENDS "${src}" ${PRESTO_VPX_ASM_DEPS_${i}} presto_sources
      WORKING_DIRECTORY "${PRESTO_VPX_DIR}"
      COMMENT "Assembling ${obj}"
      VERBATIM)
    set(_vpx_asm_obj_${obj} "${out}")
  endforeach()
endif()

# Archive members in libvpx's order. C sources compile with CMake from the
# dry-run flags; '-I.' became the libvpx build directory.
set(_vpx_archive_sources "")
foreach(member IN LISTS PRESTO_VPX_MEMBERS)
  list(FIND PRESTO_VPX_C_OBJECTS "${member}" ci)
  if(ci GREATER -1)
    list(GET PRESTO_VPX_C_SOURCES ${ci} src)
    list(APPEND _vpx_archive_sources "${src}")
  else()
    list(APPEND _vpx_archive_sources "${_vpx_asm_obj_${member}}")
    set_source_files_properties("${_vpx_asm_obj_${member}}" PROPERTIES EXTERNAL_OBJECT TRUE GENERATED TRUE)
  endif()
endforeach()
add_library(libvpx_g STATIC ${_vpx_archive_sources})
presto_shell_group(_vpx_c_group ${PRESTO_VPX_C_FLAGS})
set_target_properties(libvpx_g PROPERTIES
  OUTPUT_NAME vpx_g
  ARCHIVE_OUTPUT_DIRECTORY "${PRESTO_VPX_DIR}"
  COMPILE_OPTIONS "${_vpx_c_group}"
  POSITION_INDEPENDENT_CODE OFF)
add_dependencies(libvpx_g presto_sources)
# vpx_config.h, vpx_rtcd.h and the offset tables exist before the build (they
# are configure outputs); compiler dependency files track who includes them.

# build/make/Makefile: strip --strip-unneeded, keeping every global symbol.
list(GET PRESTO_VPX_STRIP_COMMAND 0 _vpx_strip)
add_custom_command(OUTPUT "${PRESTO_VPX_LIBRARY}"
  COMMAND sh -c "${_vpx_strip}"
  DEPENDS libvpx_g "$<TARGET_FILE:libvpx_g>"
  WORKING_DIRECTORY "${PRESTO_VPX_DIR}"
  COMMENT "Stripping libvpx.a"
  VERBATIM)
add_custom_target(libvpx DEPENDS "${PRESTO_VPX_LIBRARY}")
