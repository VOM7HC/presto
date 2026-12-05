# Stage 1 standalone CMake port: Linux ARM64 (AArch64) Release .deb.
#
#   cmake --preset release
#   cmake --build --preset release          (builds and runs the `stage` target)
#
# Workspace (see document/reunify-plan.md and document/linux-arm64.md):
#   out/release/source    private snapshot of the canonical product files; the
#                         legacy generators write their source-relative files here
#   out/release/build     this build tree. Like Flower's build root it holds
#                         src/ (generated sources), etc/ (language and encoding
#                         files), bin/ (linked binaries), obj/ (PCH files) and
#                         libvpx/, plus CMake's own objects and presto_setup/
#   out/release/stage     the Debian payload Paxage staged (DEBIAN/ and usr/)
#   out/release/packages  the candidate .deb, Paxage's repack bundle and records
#   out/release/evidence  verification logs and comparison results
cmake_minimum_required(VERSION 3.28)
set(CMAKE_USER_MAKE_RULES_OVERRIDE "${CMAKE_CURRENT_LIST_DIR}/cmake/gcc_rules.cmake")
project(presto_linux_arm64 LANGUAGES C CXX)

if(NOT CMAKE_HOST_SYSTEM_NAME STREQUAL "Linux" OR NOT CMAKE_HOST_SYSTEM_PROCESSOR STREQUAL "aarch64")
  message(FATAL_ERROR "This port builds natively on AArch64 Linux (host ${CMAKE_HOST_SYSTEM_NAME} ${CMAKE_HOST_SYSTEM_PROCESSOR}).")
endif()
if(CMAKE_CROSSCOMPILING)
  message(FATAL_ERROR "This port is a native build; cross-compiling is not supported.")
endif()
if(NOT CMAKE_GENERATOR STREQUAL "Ninja")
  message(FATAL_ERROR "This port uses the Ninja generator (got ${CMAKE_GENERATOR}); use the `release` preset.")
endif()
if(NOT CMAKE_C_COMPILER_ID STREQUAL "GNU" OR NOT CMAKE_CXX_COMPILER_ID STREQUAL "GNU")
  message(FATAL_ERROR "This port builds with GCC (got ${CMAKE_C_COMPILER_ID}/${CMAKE_CXX_COMPILER_ID}).")
endif()
if(NOT CMAKE_BUILD_TYPE STREQUAL "Release")
  message(FATAL_ERROR "The port covers Flower's Release configuration only (CMAKE_BUILD_TYPE=${CMAKE_BUILD_TYPE}).")
endif()
foreach(var CFLAGS CXXFLAGS CPPFLAGS LDFLAGS)
  if(NOT "$ENV{${var}}" STREQUAL "")
    message(FATAL_ERROR "${var} is set in the environment; Flower ignores it, so this port refuses it.")
  endif()
endforeach()
# Link dependency files are a CMake addition; Flower's link lines have none.
set(CMAKE_LINK_DEPENDS_USE_LINKER OFF)

# --- Workspace ---------------------------------------------------------------
set(PRESTO_PORT_DIR "${CMAKE_CURRENT_SOURCE_DIR}")
cmake_path(GET PRESTO_PORT_DIR PARENT_PATH _reunify)
cmake_path(GET _reunify PARENT_PATH PRESTO_CANONICAL_DIR)
set(PRESTO_WORKSPACE_DIR "${PRESTO_PORT_DIR}/out/release" CACHE PATH "Release workspace (source, build, stage, packages, evidence)")
set(PRESTO_SOURCE_DIR "${PRESTO_WORKSPACE_DIR}/source")
set(PRESTO_STAGE_DIR "${PRESTO_WORKSPACE_DIR}/stage")
set(PRESTO_PACKAGES_DIR "${PRESTO_WORKSPACE_DIR}/packages")
set(PRESTO_EVIDENCE_DIR "${PRESTO_WORKSPACE_DIR}/evidence")
set(PRESTO_GEN_DIR "${CMAKE_BINARY_DIR}/src")     # Flower buildrootSources
set(PRESTO_ETC_DIR "${CMAKE_BINARY_DIR}/etc")     # Flower buildrootExtra
set(PRESTO_BIN_DIR "${CMAKE_BINARY_DIR}/bin")     # Flower buildrootBinaries
set(PRESTO_OBJ_DIR "${CMAKE_BINARY_DIR}/obj")     # Flower buildrootObjects (PCH files)
set(PRESTO_STATE_DIR "${CMAKE_BINARY_DIR}/presto_setup")
cmake_path(COMPARE "${CMAKE_BINARY_DIR}" EQUAL "${PRESTO_WORKSPACE_DIR}/build" _in_workspace)
if(NOT _in_workspace)
  message(FATAL_ERROR "The build tree must be ${PRESTO_WORKSPACE_DIR}/build (use the `release` preset).")
endif()
file(MAKE_DIRECTORY "${PRESTO_STATE_DIR}")

# --- Tools (the legacy job's dependencies) ------------------------------------
# Flower runs the generators with `python3` ($PYTHON in the legacy job), not a
# versioned name such as python3.12 that FindPython would otherwise pick.
find_program(Python3_EXECUTABLE NAMES python3)
find_package(Python3 3.8 REQUIRED COMPONENTS Interpreter)
find_program(PRESTO_PERL perl REQUIRED)
# No assembler: on AArch64 the bundled libvpx Makefile selects generic-gnu,
# which has no Yasm sources (cmake/libvpx.cmake).
find_program(PRESTO_PKG_CONFIG pkg-config REQUIRED)
foreach(tool make strip nm ar fakeroot dpkg-deb dpkg-shlibdeps xz)
  find_program(_tool_${tool} ${tool} REQUIRED)
endforeach()
execute_process(COMMAND "${PRESTO_PERL}" -MXML::Twig -e 1 RESULT_VARIABLE _twig)
if(NOT _twig EQUAL 0)
  message(FATAL_ERROR "${PRESTO_PERL} cannot load XML::Twig (libxml-twig-perl).")
endif()

include(cmake/flower_gcc.cmake)

# --- Snapshot, generators and source inventory --------------------------------
# The hardcore generator steps get Flower's preprocessor flags of the global
# context (00-hardcore.conf.py hardcoreFlags).
presto_flower_flags(GLOBAL preprocessor none PRESTO_GLOBAL_PREPROCESSOR_FLAGS)
set(_cfg_flags "")
foreach(f IN LISTS PRESTO_GLOBAL_PREPROCESSOR_FLAGS)
  string(REPLACE "\\" "\\\\" f "${f}")
  string(REPLACE "\"" "\\\"" f "${f}")
  list(APPEND _cfg_flags "\"${f}\"")
endforeach()
list(JOIN _cfg_flags ", " _cfg_flags)
file(CONFIGURE OUTPUT "${PRESTO_STATE_DIR}/setup-config.json" CONTENT
  "{\"python\": \"${Python3_EXECUTABLE}\", \"c_compiler\": \"${CMAKE_C_COMPILER}\", \"preprocessor_flags\": [${_cfg_flags}]}\n")
file(CONFIGURE OUTPUT "${PRESTO_STATE_DIR}/version-macro.txt" CONTENT "VER_NUM_STR")

set(PRESTO_SETUP_COMMAND "${Python3_EXECUTABLE}" "${PRESTO_PORT_DIR}/scripts/presto_setup.py"
  --canonical "${PRESTO_CANONICAL_DIR}" --snapshot "${PRESTO_SOURCE_DIR}" --gen "${PRESTO_GEN_DIR}"
  --state "${PRESTO_STATE_DIR}" --config "${PRESTO_STATE_DIR}/setup-config.json")
message(STATUS "Syncing ${PRESTO_SOURCE_DIR} and running the Flower source generation steps")
execute_process(COMMAND ${PRESTO_SETUP_COMMAND} configure RESULT_VARIABLE _setup)
if(NOT _setup EQUAL 0)
  message(FATAL_ERROR "Source setup failed (${_setup}); see ${PRESTO_STATE_DIR}/logs.")
endif()
include("${PRESTO_STATE_DIR}/inventory.cmake")
include("${PRESTO_STATE_DIR}/inventory-inputs.cmake")
# Reconfigure when a canonical inventory input changes (module manifests,
# module registries, the hardcore scripts) and when the build-time check had
# to write a different inventory.
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS
  ${PRESTO_INVENTORY_INPUTS} "${PRESTO_PORT_DIR}/scripts/presto_setup.py" "${PRESTO_STATE_DIR}/inventory.cmake")

# Build-time snapshot sync and generator check. It runs on every build; its
# byproducts (every snapshot file and every generated file) carry Ninja's
# restat, so only files it actually rewrites make their dependents rebuild in
# the same invocation.
add_custom_target(presto_sources
  COMMAND ${PRESTO_SETUP_COMMAND} build-check
  BYPRODUCTS ${PRESTO_SNAPSHOT_FILES} ${PRESTO_GENERATED_FILES}
  COMMENT "Syncing the source snapshot and checking generated sources"
  VERBATIM)

include(cmake/libvpx.cmake)
include(cmake/products.cmake)
include(cmake/resources.cmake)
include(cmake/stage.cmake)
