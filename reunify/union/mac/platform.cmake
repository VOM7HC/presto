if(PRESTO_ARCH STREQUAL "x64")
  set(_processor x86_64)
  set(_deployment 10.13)
else()
  set(_processor arm64)
  set(_deployment 11.0)
endif()
if(NOT CMAKE_HOST_SYSTEM_NAME STREQUAL "Darwin" OR NOT CMAKE_HOST_SYSTEM_PROCESSOR STREQUAL _processor)
  message(FATAL_ERROR "${PRESTO_TARGET} requires native ${_processor} macOS.")
endif()
execute_process(COMMAND sysctl -n sysctl.proc_translated OUTPUT_VARIABLE _translated OUTPUT_STRIP_TRAILING_WHITESPACE ERROR_QUIET)
if(_translated STREQUAL "1")
  message(FATAL_ERROR "This port needs a native host; CMake runs translated.")
endif()
if(NOT CMAKE_GENERATOR STREQUAL "Xcode")
  message(FATAL_ERROR "This port uses the Xcode generator (got ${CMAKE_GENERATOR}); use the `${PRESTO_TARGET}` preset.")
endif()
foreach(lang C CXX OBJC OBJCXX)
  if(NOT CMAKE_${lang}_COMPILER_ID STREQUAL "AppleClang")
    message(FATAL_ERROR "This port builds with Apple Clang (${lang}: ${CMAKE_${lang}_COMPILER_ID}).")
  endif()
endforeach()
if(NOT CMAKE_CONFIGURATION_TYPES STREQUAL "Release")
  message(FATAL_ERROR "The port covers the legacy Release configuration only (CMAKE_CONFIGURATION_TYPES=${CMAKE_CONFIGURATION_TYPES}).")
endif()
if(NOT CMAKE_OSX_ARCHITECTURES STREQUAL _processor OR NOT CMAKE_OSX_DEPLOYMENT_TARGET STREQUAL _deployment)
  message(FATAL_ERROR "The legacy build is thin ${_processor} with a ${_deployment} deployment target (got '${CMAKE_OSX_ARCHITECTURES}', '${CMAKE_OSX_DEPLOYMENT_TARGET}').")
endif()

# --- Workspace ---------------------------------------------------------------
set(PRESTO_SOURCE_DIR "${PRESTO_WORKSPACE_DIR}/source")
set(PRESTO_STAGE_DIR "${PRESTO_WORKSPACE_DIR}/stage")
set(PRESTO_PACKAGES_DIR "${PRESTO_WORKSPACE_DIR}/packages")
set(PRESTO_STATE_DIR "${CMAKE_BINARY_DIR}/presto_setup")
set(PRESTO_PRODUCT_BUILD_DIR "${CMAKE_BINARY_DIR}/product")
set(PRESTO_PRODUCTS_ROOT "${CMAKE_BINARY_DIR}/products")
set(PRESTO_VPX_DIR "${CMAKE_BINARY_DIR}/libvpx")
set(PRESTO_DMG "${PRESTO_PACKAGES_DIR}/Opera-macos-${PRESTO_ARCH}.dmg")
cmake_path(COMPARE "${CMAKE_BINARY_DIR}" EQUAL "${PRESTO_WORKSPACE_DIR}/build" _in_workspace)
if(NOT _in_workspace)
  message(FATAL_ERROR "The build tree must be ${PRESTO_WORKSPACE_DIR}/build (use the `${PRESTO_TARGET}` preset).")
endif()
file(MAKE_DIRECTORY "${PRESTO_STATE_DIR}")

# --- Tools (the legacy job's dependencies) ------------------------------------
find_program(Python3_EXECUTABLE NAMES python3 REQUIRED)
find_package(Python3 3.8 REQUIRED COMPONENTS Interpreter)
find_program(PRESTO_PERL perl REQUIRED)
# The legacy job installs yasm and the libvpx Makefile passes --as=yasm, but
# libvpx's generic-gnu target (the ARM64 one) assembles nothing; libvpx.cmake
# fails if the dry run ever prints a yasm command and yasm is missing.
find_program(PRESTO_YASM yasm)
if(NOT PRESTO_YASM)
  if(PRESTO_ARCH STREQUAL "x64")
    message(FATAL_ERROR "Intel libvpx requires yasm.")
  endif()
  set(PRESTO_YASM "")
endif()
foreach(tool make ditto hdiutil lipo strip plutil unzip zip xcrun xcodebuild)
  find_program(_tool_${tool} ${tool} REQUIRED)
endforeach()
if(NOT EXISTS /usr/bin/gcc)
  message(FATAL_ERROR "/usr/bin/gcc (the Xcode command line shim) is required by the legacy resource steps.")
endif()
# The legacy job installs XML::Twig into ~/perl5 and exports PERL5LIB.
if(DEFINED ENV{PERL5LIB} AND NOT "$ENV{PERL5LIB}" STREQUAL "")
  set(_perl5lib_default "$ENV{PERL5LIB}")
else()
  set(_perl5lib_default "$ENV{HOME}/perl5/lib/perl5")
endif()
set(PRESTO_PERL5LIB "${_perl5lib_default}" CACHE STRING "PERL5LIB for the legacy Perl scripts (XML::Twig)")
execute_process(COMMAND "${CMAKE_COMMAND}" -E env "PERL5LIB=${PRESTO_PERL5LIB}" "${PRESTO_PERL}" -MXML::Twig -e 1
                RESULT_VARIABLE _twig)
if(NOT _twig EQUAL 0)
  message(FATAL_ERROR "${PRESTO_PERL} cannot load XML::Twig with PERL5LIB=${PRESTO_PERL5LIB} (cpanm --local-lib=~/perl5 XML::Twig).")
endif()

# The product build runs xcodebuild from inside this project's build, so it gets
# a clean environment: these variables, and PATH as it was at configure time.
set(_env_json "")
foreach(var HOME USER LOGNAME SHELL TMPDIR LANG LC_ALL DEVELOPER_DIR)
  if(DEFINED ENV{${var}})
    string(REPLACE "\\" "\\\\" _v "$ENV{${var}}")
    string(REPLACE "\"" "\\\"" _v "${_v}")
    string(APPEND _env_json ", \"${var}\": \"${_v}\"")
  endif()
endforeach()
string(REPLACE "\"" "\\\"" _path "$ENV{PATH}")
file(CONFIGURE OUTPUT "${PRESTO_STATE_DIR}/setup-config.json" CONTENT
  "{\"python\": \"${Python3_EXECUTABLE}\", \"perl\": \"${PRESTO_PERL}\", \"perl5lib\": \"${PRESTO_PERL5LIB}\", \"cmake\": \"${CMAKE_COMMAND}\", \"env\": {\"PATH\": \"${_path}\"${_env_json}}}\n")

# --- Snapshot, legacy generators, inventory and settings ----------------------
set(PRESTO_SETUP_ARGS
  --canonical "${PRESTO_CANONICAL_DIR}" --snapshot "${PRESTO_SOURCE_DIR}" --state "${PRESTO_STATE_DIR}"
  --products "${PRESTO_PRODUCTS_ROOT}/Release" --product-inputs "${PRESTO_PORT_DIR}/product/Resources"
  --arch "${_processor}" --vpx-dir "${PRESTO_VPX_DIR}" --config "${PRESTO_STATE_DIR}/setup-config.json")
message(STATUS "Syncing ${PRESTO_SOURCE_DIR} and running the legacy source generation steps")
execute_process(COMMAND "${Python3_EXECUTABLE}" -I "${PRESTO_PORT_DIR}/scripts/presto_setup.py" configure ${PRESTO_SETUP_ARGS}
                RESULT_VARIABLE _setup)
if(NOT _setup EQUAL 0)
  message(FATAL_ERROR "Source setup failed (${_setup}); see ${PRESTO_STATE_DIR}/logs.")
endif()

# --- Product project ----------------------------------------------------------
set(PRESTO_PRODUCT_CONFIGURE
  "${CMAKE_COMMAND}" -S "${PRESTO_PORT_DIR}/product" -B "${PRESTO_PRODUCT_BUILD_DIR}" -G Xcode
  "-DCMAKE_CONFIGURATION_TYPES=Release" "-DCMAKE_OSX_ARCHITECTURES=${_processor}" "-DCMAKE_OSX_DEPLOYMENT_TARGET=${_deployment}"
  "-DPRESTO_TARGET=${PRESTO_TARGET}" "-DPRESTO_PORT_DIR=${PRESTO_PORT_DIR}" "-DPRESTO_SOURCE_DIR=${PRESTO_SOURCE_DIR}"
  "-DPRESTO_STATE_DIR=${PRESTO_STATE_DIR}" "-DPRESTO_PRODUCTS_ROOT=${PRESTO_PRODUCTS_ROOT}"
  "-DPRESTO_VPX_DIR=${PRESTO_VPX_DIR}" "-DPython3_EXECUTABLE=${Python3_EXECUTABLE}"
  "-DPRESTO_PERL=${PRESTO_PERL}" "-DPRESTO_PERL5LIB=${PRESTO_PERL5LIB}" "-DPRESTO_YASM=${PRESTO_YASM}")
if(CMAKE_OSX_SYSROOT)
  list(APPEND PRESTO_PRODUCT_CONFIGURE "-DCMAKE_OSX_SYSROOT=${CMAKE_OSX_SYSROOT}")
endif()
message(STATUS "Configuring the product project in ${PRESTO_PRODUCT_BUILD_DIR}")
execute_process(COMMAND ${PRESTO_PRODUCT_CONFIGURE} RESULT_VARIABLE _product
                OUTPUT_FILE "${PRESTO_STATE_DIR}/logs/product-configure.log"
                ERROR_FILE "${PRESTO_STATE_DIR}/logs/product-configure.log")
if(NOT _product EQUAL 0)
  file(READ "${PRESTO_STATE_DIR}/logs/product-configure.log" _log)
  message(FATAL_ERROR "Configuring the product project failed (${_product}):\n${_log}")
endif()

# --- Build-time targets ----------------------------------------------------------
# presto_product: refresh the snapshot and generated sources, reconfigure the
# product project if needed, build it (Opera.app in products/Release). Its own
# steps are incremental, so an unchanged build rewrites nothing.
add_custom_target(presto_product ALL
  COMMAND "${Python3_EXECUTABLE}" -I "${PRESTO_PORT_DIR}/scripts/product_build.py"
          --setup-args-file "${PRESTO_STATE_DIR}/setup-args.json" --product-build "${PRESTO_PRODUCT_BUILD_DIR}"
          --config "${PRESTO_STATE_DIR}/setup-config.json"
  COMMENT "Refreshing the snapshot and building the product project"
  VERBATIM)
# stage: copy the assembled Opera.app to stage/ and package the DMG, when the
# assembled bundle changed (scripts/stage.py compares a content digest).
add_custom_target(stage ALL
  COMMAND "${Python3_EXECUTABLE}" -I "${PRESTO_PORT_DIR}/scripts/stage.py"
          --app "${PRESTO_PRODUCTS_ROOT}/Release/Opera.app" --stage "${PRESTO_STAGE_DIR}"
          --arch "${_processor}" --dmg "${PRESTO_DMG}" --state "${PRESTO_STATE_DIR}" --make-dmg "${PRESTO_PORT_DIR}/scripts/make_dmg.sh"
  COMMENT "Staging Opera.app and packaging Opera-macos-${PRESTO_ARCH}.dmg"
  VERBATIM)
add_dependencies(stage presto_product)

string(REPLACE "\\" "\\\\" _args_json "${PRESTO_SETUP_ARGS}")
string(REPLACE "\"" "\\\"" _args_json "${_args_json}")
string(REPLACE ";" "\", \"" _args_json "${_args_json}")
file(CONFIGURE OUTPUT "${PRESTO_STATE_DIR}/setup-args.json" CONTENT
  "{\"python\": \"${Python3_EXECUTABLE}\", \"script\": \"${PRESTO_PORT_DIR}/scripts/presto_setup.py\", \"args\": [\"${_args_json}\"]}\n")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS
  "${PRESTO_PORT_DIR}/product/CMakeLists.txt")
