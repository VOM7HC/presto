# The four native targets of the legacy project, with the legacy target names:
#
#   OperaFramework   Opera.framework (Opera.app/Contents/Frameworks), links libvpx
#   PluginWrapper64  PluginWrapper64.app (Opera.app/Contents/Resources/pluginwrapper)
#   Update           Update.app (resources and Info.plist only; buildresources.pl
#                    copies the launcher in as its executable)
#   OperaApp         Opera.app, the launcher
#
# Sources come from the Sources phases of the legacy project (inventory.cmake,
# same membership and order, so the link file lists have the legacy order). The
# build settings are the legacy ones (xcode-settings.cmake, written by
# scripts/xcode_settings.py): prefix headers and their precompilation, search
# paths, defines, warnings, -O3, the deployment target (10.13, 11.0 for arm64:
# the effective one), the export list,
# install names, map files, deployment postprocessing (strip, owner and mode)
# and the output locations inside Opera.app.
#
# The legacy Frameworks build phases (libvpx.a and the system frameworks) are
# passed as PRESTO_LINK_PHASE at the end of the arm64 OTHER_LDFLAGS, which is
# where Xcode puts phase entries: the link commands keep the legacy order. A
# CMake link phase would be sorted, and CMake would add the SDK framework
# directory to FRAMEWORK_SEARCH_PATHS.
#
# Growl: OperaFramework.xcconfig links it only as
# OTHER_LDFLAGS[arch=x86_64] = $(inherited) -weak_framework Growl; that
# conditional setting is ported unchanged and does not apply to this arm64
# build. The ARM64 notifier (platforms/mac/pi/MacOpNotifier.mm) compiles the
# Cocoa notification path, and buildresources.pl stages neither
# Growl.framework nor its registration ticket for arm64.

set(PRESTO_PROJECT_DIR "${PRESTO_SOURCE_DIR}/platforms/mac")  # the legacy PROJECT_DIR
set(PRESTO_PRODUCTS_DIR "${PRESTO_PRODUCTS_ROOT}/Release")      # BUILT_PRODUCTS_DIR
set(PRESTO_APP_DIR "${PRESTO_PRODUCTS_DIR}/Opera.app")
set(PRESTO_FRAMEWORK_DIR "${PRESTO_APP_DIR}/Contents/Frameworks/Opera.framework")
set(PRESTO_FRAMEWORK_BINARY "${PRESTO_FRAMEWORK_DIR}/Versions/A/Opera")
set(PRESTO_LAUNCHER_BINARY "${PRESTO_APP_DIR}/Contents/MacOS/Opera")
set(PRESTO_PLUGINWRAPPER_BINARY "${PRESTO_APP_DIR}/Contents/Resources/pluginwrapper/PluginWrapper64.app/Contents/MacOS/PluginWrapper64")

function(presto_link_phase target)
  set(items "")
  foreach(item IN LISTS ARGN)
    if(item MATCHES "^lib(.*)\\.a$")
      list(APPEND items "-l${CMAKE_MATCH_1}")
    else()
      list(APPEND items -framework ${item})
    endif()
  endforeach()
  list(JOIN items " " phase)
  set_property(TARGET ${target} PROPERTY XCODE_ATTRIBUTE_PRESTO_LINK_PHASE "${phase}")
  get_property(cond TARGET ${target} PROPERTY "XCODE_ATTRIBUTE_OTHER_LDFLAGS[arch=arm64]")
  if(NOT cond)
    set(cond "$(inherited)")
  endif()
  set_property(TARGET ${target} PROPERTY "XCODE_ATTRIBUTE_OTHER_LDFLAGS[arch=arm64]" "${cond} $(PRESTO_LINK_PHASE)")
endfunction()

function(presto_common target)
  set_target_properties(${target} PROPERTIES
    ARCHIVE_OUTPUT_DIRECTORY "${PRESTO_PRODUCTS_ROOT}"
    LIBRARY_OUTPUT_DIRECTORY "${PRESTO_PRODUCTS_ROOT}"
    RUNTIME_OUTPUT_DIRECTORY "${PRESTO_PRODUCTS_ROOT}"
    XCODE_GENERATE_SCHEME OFF)
endfunction()

# --- OperaFramework -----------------------------------------------------------
add_library(OperaFramework SHARED ${PRESTO_FRAMEWORK_SOURCES})
# Apple Clang varies the SIMD reduction order in getHuffmanCode between
# clean arm64 builds. Keep this encoder's counting loop scalar.
if(CMAKE_OSX_ARCHITECTURES STREQUAL "arm64")
  set_property(SOURCE "${PRESTO_SOURCE_DIR}/modules/jaypeg/src/encoder/jayjfifencoder.cpp"
    APPEND PROPERTY COMPILE_OPTIONS -fno-vectorize)
endif()
presto_common(OperaFramework)
set_target_properties(OperaFramework PROPERTIES
  FRAMEWORK TRUE
  FRAMEWORK_VERSION A
  OUTPUT_NAME Opera)
add_dependencies(OperaFramework libvpx presto_framework_headers)

# prebuildscript.pl: the framework's Headers directory with EmBrowserInit.h and
# the Headers symlink (`cp -f` and `ln -fs`, as the prebuild runs them).
set(_fw_header "${PRESTO_FRAMEWORK_DIR}/Versions/A/Headers/EmBrowserInit.h")
add_custom_command(OUTPUT "${_fw_header}"
  COMMAND mkdir -p "${PRESTO_FRAMEWORK_DIR}/Versions/A/Headers"
  COMMAND ln -fs "Versions/A/Headers" "${PRESTO_FRAMEWORK_DIR}/Headers"
  COMMAND cp -f "${PRESTO_PROJECT_DIR}/embrowser/EmBrowserInit.h" "${PRESTO_FRAMEWORK_DIR}/Versions/A/Headers/"
  DEPENDS "${PRESTO_PROJECT_DIR}/embrowser/EmBrowserInit.h"
  COMMENT "Framework headers (prebuildscript.pl)"
  VERBATIM)
add_custom_target(presto_framework_headers DEPENDS "${_fw_header}")

# OperaFramework's ShellScript phase, between the link and Xcode's Strip:
# stripsymbols.pl keeps the unstripped binary as OperaUnstripped and strips the
# framework binary to its export list. It runs after each link of the target
# (the linker rewrites LD_DEPENDENCY_INFO_FILE) or when opera.exp changes.
set(PRESTO_STRIP_STAMP "${PRESTO_STATE_DIR}/stripsymbols.stamp")
add_custom_command(TARGET OperaFramework POST_BUILD
  COMMAND "${Python3_EXECUTABLE}" -I "${PRESTO_PORT_DIR}/scripts/run_if_changed.py" --name stripsymbols
          --stamp "${PRESTO_STRIP_STAMP}" --input-env LD_DEPENDENCY_INFO_FILE --input "${PRESTO_PROJECT_DIR}/opera.exp"
          --cwd "${PRESTO_PROJECT_DIR}" --
          "${PRESTO_PERL}" "${PRESTO_PROJECT_DIR}/../../platforms/mac/scripts/stripsymbols.pl"
          "${PRESTO_PROJECT_DIR}" "${PRESTO_PRODUCTS_DIR}" Release
  VERBATIM)
# CMake 4.x gives the POST_BUILD phase of a bundle target the input
# $(TARGET_BUILD_DIR)/$(INFOPLIST_PATH) (for Xcode 16). For this framework that
# is Versions/A/Resources/Info.plist, and Xcode 16 creates the product structure
# directory of any planned input, an empty Versions/A/Resources the legacy
# framework does not have. The framework has no Info.plist (INFOPLIST_FILE is
# unset, as in the legacy project), so INFOPLIST_PATH names nothing else in this
# build; an undefined-setting reference empties it and the input becomes
# $(TARGET_BUILD_DIR)/, a directory that exists anyway.
set_property(TARGET OperaFramework PROPERTY XCODE_ATTRIBUTE_INFOPLIST_PATH "$(PRESTO_EMPTY)")

# --- PluginWrapper64 ----------------------------------------------------------
add_executable(PluginWrapper64 MACOSX_BUNDLE ${PRESTO_PLUGINWRAPPER_SOURCES})
presto_common(PluginWrapper64)
set_target_properties(PluginWrapper64 PROPERTIES OUTPUT_NAME PluginWrapper64)

# --- Update -------------------------------------------------------------------
set(_update_icns "${PRESTO_PROJECT_DIR}/Update/Update.icns")
add_executable(Update MACOSX_BUNDLE "${_update_icns}")
presto_common(Update)
set_target_properties(Update PROPERTIES OUTPUT_NAME Update LINKER_LANGUAGE C RESOURCE "${_update_icns}")
# CMake gives a target without sources a generated Update-CMakeForceLinker.c;
# the legacy Update target compiles and links nothing, so Xcode skips that file.
set_property(TARGET Update PROPERTY XCODE_ATTRIBUTE_EXCLUDED_SOURCE_FILE_NAMES "Update-CMakeForceLinker.c")

# --- OperaApp -----------------------------------------------------------------
set(_app_resources "${PRESTO_PROJECT_DIR}/Resources/opera-extension.icns"
                   "${PRESTO_PROJECT_DIR}/Resources/zoom_in.cur"
                   "${PRESTO_PROJECT_DIR}/Resources/zoom_out.cur")
add_executable(OperaApp MACOSX_BUNDLE ${PRESTO_APP_SOURCES} ${_app_resources})
presto_common(OperaApp)
set_target_properties(OperaApp PROPERTIES OUTPUT_NAME Opera RESOURCE "${_app_resources}")
add_dependencies(OperaApp OperaFramework PluginWrapper64 Update)

# The legacy build settings for the four targets, then their Frameworks phases
# (project-skeleton.txt, PBXFrameworksBuildPhase, in order).
include("${PRESTO_STATE_DIR}/xcode-settings.cmake")
presto_link_phase(OperaFramework libvpx.a IOKit AddressBook SystemConfiguration Security AppKit CoreVideo
                  QuartzCore AGL OpenGL ApplicationServices CoreFoundation)
presto_link_phase(PluginWrapper64 AppKit ApplicationServices CoreFoundation CoreServices QuartzCore OpenGL Foundation)
presto_link_phase(OperaApp Security AppKit ApplicationServices CoreFoundation)
