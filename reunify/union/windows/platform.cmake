if(NOT CMAKE_GENERATOR STREQUAL "Visual Studio 18 2026")
  message(FATAL_ERROR "This port uses the Visual Studio 18 2026 generator (got ${CMAKE_GENERATOR}).")
endif()
string(TOLOWER "${CMAKE_GENERATOR_PLATFORM}" _platform)
if(NOT _platform STREQUAL PRESTO_ARCH OR NOT CMAKE_CXX_COMPILER_ID STREQUAL "MSVC")
  message(FATAL_ERROR "This port builds ${PRESTO_ARCH} with MSVC (platform '${CMAKE_GENERATOR_PLATFORM}', compiler ${CMAKE_CXX_COMPILER_ID}).")
endif()
# Native ARM64 host and ARM64-hosted compiler, as in the legacy windows-arm64.yml
# job (native runner, native MSBuild).
if(PRESTO_ARCH STREQUAL "arm64" AND NOT CMAKE_HOST_SYSTEM_PROCESSOR STREQUAL "ARM64")
  message(FATAL_ERROR "This port builds on a native Windows ARM64 host (host processor ${CMAKE_HOST_SYSTEM_PROCESSOR}).")
endif()
if(PRESTO_ARCH STREQUAL "arm64" AND NOT CMAKE_CXX_COMPILER MATCHES "/[Hh]ost[Aa][Rr][Mm]64/[Aa][Rr][Mm]64/cl\\.exe$")
  message(FATAL_ERROR "Expected the ARM64-hosted ARM64 compiler (Hostarm64/arm64/cl.exe), got ${CMAKE_CXX_COMPILER}.")
endif()
set(CMAKE_CONFIGURATION_TYPES Release CACHE STRING "The legacy port covers Release only." FORCE)

set(PRESTO_SOURCE_DIR "${PRESTO_WORKSPACE_DIR}/source")
set(PRESTO_STAGE_DIR "${PRESTO_WORKSPACE_DIR}/stage")
set(PRESTO_EVIDENCE_DIR "${PRESTO_WORKSPACE_DIR}/evidence")
set(PRESTO_STATE_DIR "${CMAKE_BINARY_DIR}/presto_setup")
set(PRESTO_BIN_DIR "${CMAKE_BINARY_DIR}/bin/$<CONFIG>")
set(PRESTO_PACKAGE_TEMP_DIR "${CMAKE_BINARY_DIR}/package_temp")
# --- Tools ---------------------------------------------------------------------
find_package(Python3 3.12 REQUIRED COMPONENTS Interpreter)
set(PRESTO_PERL_ROOT "C:/Strawberry" CACHE PATH "Strawberry Perl root (perl with XML::Twig, vsyasm)")
find_program(PRESTO_PERL perl HINTS "${PRESTO_PERL_ROOT}/perl/bin" NO_DEFAULT_PATH REQUIRED)
if(PRESTO_ARCH STREQUAL "x64")
  find_program(PRESTO_VSYASM vsyasm HINTS "${PRESTO_PERL_ROOT}/c/bin" ENV PATH REQUIRED)
endif()
find_program(PRESTO_7Z 7z HINTS ENV PRESTO_7Z_DIR "C:/Program Files/7-Zip" REQUIRED)
cmake_host_system_information(RESULT _kits_root QUERY WINDOWS_REGISTRY
  "HKLM/SOFTWARE/Microsoft/Windows Kits/Installed Roots" VALUE KitsRoot10)
find_program(PRESTO_MIDL midl
  HINTS "${_kits_root}/bin/${CMAKE_VS_WINDOWS_TARGET_PLATFORM_VERSION}/${PRESTO_ARCH}" NO_DEFAULT_PATH REQUIRED)
set(PRESTO_VC_DIR "${CMAKE_GENERATOR_INSTANCE}/VC")
if(DEFINED ENV{VCPKG_ROOT})
  set(_vcpkg_default "$ENV{VCPKG_ROOT}")
else()
  set(_vcpkg_default "$ENV{VCPKG_INSTALLATION_ROOT}")
endif()
set(PRESTO_VCPKG_TRIPLET "${PRESTO_ARCH}-windows-static")
set(PRESTO_VCPKG_ROOT "${_vcpkg_default}" CACHE PATH "vcpkg root with ${PRESTO_VCPKG_TRIPLET} curl[ssl], openssl and zlib")
foreach(lib libcurl libssl libcrypto libzs)
  if(NOT EXISTS "${PRESTO_VCPKG_ROOT}/installed/${PRESTO_VCPKG_TRIPLET}/lib/${lib}.lib")
    message(FATAL_ERROR "${lib}.lib is missing from ${PRESTO_VCPKG_ROOT}/installed/${PRESTO_VCPKG_TRIPLET} (set PRESTO_VCPKG_ROOT).")
  endif()
endforeach()
execute_process(COMMAND "${PRESTO_PERL}" -MXML::Twig -e 1 RESULT_VARIABLE _twig)
if(NOT _twig EQUAL 0)
  message(FATAL_ERROR "${PRESTO_PERL} cannot load XML::Twig.")
endif()

# --- Snapshot, legacy generators and source inventory --------------------------
set(PRESTO_SETUP_COMMAND "${Python3_EXECUTABLE}" "${PRESTO_PORT_DIR}/scripts/presto_setup.py"
  --canonical "${PRESTO_CANONICAL_DIR}" --snapshot "${PRESTO_SOURCE_DIR}" --state "${PRESTO_STATE_DIR}"
  --python "${Python3_EXECUTABLE}" --platform "${CMAKE_GENERATOR_PLATFORM}")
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

include("${PRESTO_PORT_DIR}/cmake/helpers.cmake")
include("${PRESTO_PORT_DIR}/cmake/idl.cmake")
include("${PRESTO_PORT_DIR}/cmake/libvpx.cmake")
include("${PRESTO_PORT_DIR}/cmake/autoupdate.cmake")
include("${PRESTO_PORT_DIR}/cmake/browser.cmake")
include("${PRESTO_PORT_DIR}/cmake/stage.cmake")
# Opera_vc2010.sln builds the update checker before the browser DLL.
add_dependencies(Opera autoupdate_checker)
