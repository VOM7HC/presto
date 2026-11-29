# Stage 1 standalone CMake port: Windows x64 Release.
#
#   cmake --preset release
#   cmake --build --preset release          (builds and runs the `stage` target)
#
# Workspace (see document/reunify-plan.md):
#   out/release/source    private snapshot of the canonical sources; the legacy
#                         generators write their source-relative outputs here
#   out/release/build     this build tree (objects, binaries, logs of the setup)
#   out/release/stage     staged runnable product
#   out/release/evidence  verification logs and comparison artifacts
cmake_minimum_required(VERSION 4.2)
# Keep repeated libraries on link lines: the legacy browser DLL links
# advapi32.lib twice (once from its own list, once from MSBuild's defaults).
cmake_policy(SET CMP0156 OLD)
set(CMAKE_USER_MAKE_RULES_OVERRIDE "${CMAKE_CURRENT_LIST_DIR}/cmake/msvc_flag_overrides.cmake")
project(presto_windows_x64 LANGUAGES C CXX RC ASM_MASM)

if(NOT CMAKE_GENERATOR STREQUAL "Visual Studio 18 2026")
  message(FATAL_ERROR "This port uses the Visual Studio 18 2026 generator (got ${CMAKE_GENERATOR}).")
endif()
if(NOT CMAKE_GENERATOR_PLATFORM STREQUAL "x64" OR NOT CMAKE_CXX_COMPILER_ID STREQUAL "MSVC")
  message(FATAL_ERROR "This port builds x64 with MSVC (platform '${CMAKE_GENERATOR_PLATFORM}', compiler ${CMAKE_CXX_COMPILER_ID}).")
endif()
set(CMAKE_CONFIGURATION_TYPES Release CACHE STRING "The legacy port covers Release only." FORCE)

# --- Workspace ---------------------------------------------------------------
set(PRESTO_PORT_DIR "${CMAKE_CURRENT_SOURCE_DIR}")
cmake_path(ABSOLUTE_PATH PRESTO_PORT_DIR NORMALIZE OUTPUT_VARIABLE PRESTO_PORT_DIR)
cmake_path(GET PRESTO_PORT_DIR PARENT_PATH _reunify)
cmake_path(GET _reunify PARENT_PATH PRESTO_CANONICAL_DIR)
set(PRESTO_WORKSPACE_DIR "${PRESTO_PORT_DIR}/out/release" CACHE PATH "Release workspace (source, build, stage, evidence)")
set(PRESTO_SOURCE_DIR "${PRESTO_WORKSPACE_DIR}/source")
set(PRESTO_STAGE_DIR "${PRESTO_WORKSPACE_DIR}/stage")
set(PRESTO_EVIDENCE_DIR "${PRESTO_WORKSPACE_DIR}/evidence")
set(PRESTO_STATE_DIR "${CMAKE_BINARY_DIR}/presto_setup")
set(PRESTO_BIN_DIR "${CMAKE_BINARY_DIR}/bin/$<CONFIG>")
set(PRESTO_PACKAGE_TEMP_DIR "${CMAKE_BINARY_DIR}/package_temp")
cmake_path(COMPARE "${CMAKE_BINARY_DIR}" EQUAL "${PRESTO_WORKSPACE_DIR}/build" _in_workspace)
if(NOT _in_workspace)
  message(FATAL_ERROR "The build tree must be ${PRESTO_WORKSPACE_DIR}/build (use the `release` preset).")
endif()

# --- Tools ---------------------------------------------------------------------
find_package(Python3 3.12 REQUIRED COMPONENTS Interpreter)
set(PRESTO_PERL_ROOT "C:/Strawberry" CACHE PATH "Strawberry Perl root (perl with XML::Twig, vsyasm)")
find_program(PRESTO_PERL perl HINTS "${PRESTO_PERL_ROOT}/perl/bin" NO_DEFAULT_PATH REQUIRED)
find_program(PRESTO_VSYASM vsyasm HINTS "${PRESTO_PERL_ROOT}/c/bin" ENV PATH REQUIRED)
find_program(PRESTO_7Z 7z HINTS ENV PRESTO_7Z_DIR "C:/Program Files/7-Zip" REQUIRED)
cmake_host_system_information(RESULT _kits_root QUERY WINDOWS_REGISTRY
  "HKLM/SOFTWARE/Microsoft/Windows Kits/Installed Roots" VALUE KitsRoot10)
find_program(PRESTO_MIDL midl
  HINTS "${_kits_root}/bin/${CMAKE_VS_WINDOWS_TARGET_PLATFORM_VERSION}/x64" NO_DEFAULT_PATH REQUIRED)
set(PRESTO_VC_DIR "${CMAKE_GENERATOR_INSTANCE}/VC")
if(DEFINED ENV{VCPKG_ROOT})
  set(_vcpkg_default "$ENV{VCPKG_ROOT}")
else()
  set(_vcpkg_default "$ENV{VCPKG_INSTALLATION_ROOT}")
endif()
set(PRESTO_VCPKG_ROOT "${_vcpkg_default}" CACHE PATH "vcpkg root with x64-windows-static curl[ssl], openssl and zlib")
foreach(lib libcurl libssl libcrypto libzs)
  if(NOT EXISTS "${PRESTO_VCPKG_ROOT}/installed/x64-windows-static/lib/${lib}.lib")
    message(FATAL_ERROR "${lib}.lib is missing from ${PRESTO_VCPKG_ROOT}/installed/x64-windows-static (set PRESTO_VCPKG_ROOT).")
  endif()
endforeach()
execute_process(COMMAND "${PRESTO_PERL}" -MXML::Twig -e 1 RESULT_VARIABLE _twig)
if(NOT _twig EQUAL 0)
  message(FATAL_ERROR "${PRESTO_PERL} cannot load XML::Twig.")
endif()

# --- Snapshot, legacy generators and source inventory --------------------------
set(PRESTO_SETUP_COMMAND "${Python3_EXECUTABLE}" "${PRESTO_PORT_DIR}/scripts/presto_setup.py"
  --canonical "${PRESTO_CANONICAL_DIR}" --snapshot "${PRESTO_SOURCE_DIR}" --state "${PRESTO_STATE_DIR}"
  --python "${Python3_EXECUTABLE}")
message(STATUS "Syncing ${PRESTO_SOURCE_DIR} and running the legacy source generators")
execute_process(COMMAND ${PRESTO_SETUP_COMMAND} configure RESULT_VARIABLE _setup)
if(NOT _setup EQUAL 0)
  message(FATAL_ERROR "Source setup failed (${_setup}); see ${PRESTO_STATE_DIR}/logs.")
endif()
include("${PRESTO_STATE_DIR}/inventory.cmake")
include("${PRESTO_STATE_DIR}/inventory-inputs.cmake")
# Reconfigure when a canonical inventory input changes, and when the build-time
# check (below) had to write a different inventory.
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS
  ${PRESTO_INVENTORY_INPUTS} "${PRESTO_PORT_DIR}/scripts/presto_setup.py" "${PRESTO_STATE_DIR}/inventory.cmake")
list(TRANSFORM PRESTO_GENERATED_COMPILED_SOURCES PREPEND "${PRESTO_SOURCE_DIR}/"
  OUTPUT_VARIABLE PRESTO_GENERATED_COMPILED_ABS)

# Build-time snapshot sync. Re-runs the generators when one of their inputs
# changed or a generated file is missing.
add_custom_target(presto_sources
  COMMAND ${PRESTO_SETUP_COMMAND} build-check
  BYPRODUCTS ${PRESTO_GENERATED_COMPILED_ABS}
  COMMENT "Syncing the source snapshot and checking generated sources"
  VERBATIM)

include(cmake/helpers.cmake)
include(cmake/idl.cmake)
include(cmake/libvpx.cmake)
include(cmake/autoupdate.cmake)
include(cmake/browser.cmake)
include(cmake/stage.cmake)
# Opera_vc2010.sln builds the update checker before the browser DLL.
add_dependencies(Opera autoupdate_checker)
