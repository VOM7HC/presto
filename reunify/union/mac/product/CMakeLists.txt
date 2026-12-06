# Product project of the macOS union build: the legacy native targets, libvpx and
# the bundle assembly, generated with the Xcode generator. The driver project
# (../platform.cmake) configures it at configure time and, at build time,
# scripts/product_build.py refreshes the snapshot, reconfigures this project
# when one of its inputs changed (so new sources build in the same invocation)
# and builds its `OperaApp` target. It is not meant to be configured on its own.
cmake_minimum_required(VERSION 3.28)
set(CMAKE_USER_MAKE_RULES_OVERRIDE "${CMAKE_CURRENT_LIST_DIR}/../cmake/xcode_rules.cmake")
project(presto_${PRESTO_TARGET}_product LANGUAGES C CXX OBJC OBJCXX)
# CMake would link the Objective-C runtime (-lobjc, an implicit library of OBJC
# and OBJCXX) into the C++-linked targets; Xcode's -fobjc-link-runtime already
# covers it, as in the legacy link commands. (Set after project(): compiler ABI
# detection writes these lists.)
list(REMOVE_ITEM CMAKE_OBJC_IMPLICIT_LINK_LIBRARIES objc)
list(REMOVE_ITEM CMAKE_OBJCXX_IMPLICIT_LINK_LIBRARIES objc)

foreach(var PRESTO_PORT_DIR PRESTO_SOURCE_DIR PRESTO_STATE_DIR PRESTO_PRODUCTS_ROOT PRESTO_VPX_DIR
            Python3_EXECUTABLE PRESTO_PERL PRESTO_PERL5LIB PRESTO_YASM)
  if(NOT DEFINED ${var})
    message(FATAL_ERROR "${var} is not set; configure the driver project (cmake --preset release) instead.")
  endif()
endforeach()
if(NOT CMAKE_GENERATOR STREQUAL "Xcode")
  message(FATAL_ERROR "The product project uses the Xcode generator.")
endif()
set(CMAKE_CONFIGURATION_TYPES Release CACHE STRING "" FORCE)

include("${PRESTO_STATE_DIR}/inventory.cmake")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS
  "${PRESTO_STATE_DIR}/inventory.cmake" "${PRESTO_STATE_DIR}/xcode-settings.cmake")

include("${PRESTO_PORT_DIR}/cmake/libvpx.cmake")
include("${PRESTO_PORT_DIR}/cmake/products.cmake")
include("${PRESTO_PORT_DIR}/cmake/bundle.cmake")
