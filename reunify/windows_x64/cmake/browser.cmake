# The three projects that platforms/windows/vcxproj_update.py generates from
# its templates. Their compile items, order and per-file settings come from the
# generated projects (inventory.cmake); the project-wide Release|x64 settings
# below are ported from Opera.vcxproj.template, plugin_wrapper.vcxproj.template
# and OperaMAPI.vcxproj.template.

set(PRESTO_COMMON_DEFINITIONS MSWIN _CRT_SECURE_NO_DEPRECATE _CRT_NONSTDC_NO_DEPRECATE _CRT_NON_CONFORMING_SWPRINTFS WIN32 NDEBUG _WINDOWS)
set(PRESTO_INCLUDES "${PRESTO_SOURCE_DIR}" "${PRESTO_SOURCE_DIR}/modules/libopeay")
presto_apply_inventory_file_settings()
set_source_files_properties(${PRESTO_GENERATED_COMPILED_ABS} PROPERTIES GENERATED TRUE)

# --- Opera.dll (Opera.vcxproj) ---
presto_snapshot_paths(opera_sources ${PRESTO_OPERA_SOURCES} ${PRESTO_OPERA_RESOURCES})
add_library(Opera SHARED ${opera_sources})
set_target_properties(Opera PROPERTIES PRESTO_GENERATED_PROJECT ON OUTPUT_NAME Opera)
presto_browser_family_settings(Opera
  DEFINITIONS OPERA_DLL STRICT ${PRESTO_COMMON_DEFINITIONS}
  OPTIONS /O1 /Ob2 /MP /UMBCS /U_MBCS
  INCLUDES ${PRESTO_INCLUDES})
target_link_directories(Opera PRIVATE "${PRESTO_SOURCE_DIR}/platforms/windows/directx-10/x64")
target_link_libraries(Opera PRIVATE
  Oleacc.lib Psapi.lib UxTheme.lib Msimg32.lib Secur32.lib Wintrust.lib Crypt32.lib rasapi32.lib
  oldnames.lib winmm.lib advapi32.lib version.lib wsock32.lib imm32.lib strmiids.lib Ws2_32.lib
  ${PRESTO_MSBUILD_DEFAULT_LIBS}
  libvpx libvpx_asm_offsets)
target_link_options(Opera PRIVATE /DEBUG "/MAP:${PRESTO_BIN_DIR}/Opera.map"
  /SUBSYSTEM:WINDOWS /LARGEADDRESSAWARE /OPT:REF /OPT:ICF)
add_dependencies(Opera IDL_files)

# --- opera_plugin_wrapper.exe (plugin_wrapper.vcxproj) ---
presto_snapshot_paths(wrapper_sources ${PRESTO_PLUGIN_WRAPPER_SOURCES} ${PRESTO_PLUGIN_WRAPPER_RESOURCES}
  ${PRESTO_PLUGIN_WRAPPER_MASM})
add_executable(plugin_wrapper WIN32 ${wrapper_sources})
set_target_properties(plugin_wrapper PROPERTIES PRESTO_GENERATED_PROJECT ON OUTPUT_NAME opera_plugin_wrapper)
presto_browser_family_settings(plugin_wrapper
  DEFINITIONS PLUGIN_WRAPPER ${PRESTO_COMMON_DEFINITIONS}
  OPTIONS /O2
  INCLUDES ${PRESTO_INCLUDES})
# The resource compiler receives PLUGIN_WRAPPER with the other target definitions.
target_link_libraries(plugin_wrapper PRIVATE version.lib Winmm.lib ${PRESTO_MSBUILD_DEFAULT_LIBS})
target_link_options(plugin_wrapper PRIVATE /NODEFAULTLIB:LIBC.lib /MANIFEST:NO /DEBUG
  "/MAP:${PRESTO_BIN_DIR}/opera_plugin_wrapper.map" /LARGEADDRESSAWARE /OPT:REF /OPT:ICF)

# --- OperaMAPI.dll (OperaMAPI.vcxproj) ---
presto_snapshot_paths(mapi_sources ${PRESTO_OPERAMAPI_SOURCES} ${PRESTO_OPERAMAPI_RESOURCES})
add_library(OperaMAPI SHARED ${mapi_sources})
set_target_properties(OperaMAPI PROPERTIES PRESTO_GENERATED_PROJECT ON OUTPUT_NAME OperaMAPI)
presto_browser_family_settings(OperaMAPI
  DEFINITIONS OPERA_MAPI ${PRESTO_COMMON_DEFINITIONS}
  OPTIONS /O2
  INCLUDES ${PRESTO_INCLUDES})
target_link_libraries(OperaMAPI PRIVATE version.lib Winmm.lib ${PRESTO_MSBUILD_DEFAULT_LIBS})
target_link_options(OperaMAPI PRIVATE /NODEFAULTLIB:LIBC.lib
  "/DEF:${PRESTO_SOURCE_DIR}/platforms/windows/mapi/OperaMapi.def" /MANIFEST:NO /DEBUG
  "/MAP:${PRESTO_BIN_DIR}/OperaMAPI.map" /SUBSYSTEM:WINDOWS /LARGEADDRESSAWARE /OPT:REF /OPT:ICF)

# --- Opera.exe launcher (desktop_starter/desktop_starter.vcxproj, not generated) ---
presto_snapshot_paths(launcher_sources
  adjunct/autoupdate/updater/audatafile_reader.cpp
  adjunct/autoupdate/updater/austringutils.cpp
  adjunct/autoupdate/updater/auupdater.cpp
  adjunct/desktop_util/version/operaversion.cpp
  adjunct/quick/managers/LaunchManager.cpp
  platforms/crashlog/src/crashlog_windows.cpp
  platforms/windows_common/utils/proc_loader.cpp
  platforms/windows/pch.cpp
  platforms/windows/utils/proc_loader_windows.cpp
  platforms/windows/utils/shared.cpp
  platforms/windows/WindowsLaunch.cpp
  platforms/windows/desktop_starter/dep.cpp
  platforms/windows/desktop_starter/desktop_starter.cpp
  platforms/windows/desktop_starter/WindowsAUFileUtils.cpp
  platforms/windows/desktop_starter/WindowsAUInstaller.cpp
  platforms/windows/desktop_starter/win_file_utils.cpp
  platforms/windows/desktop_starter/ods.rc
  platforms/crashlog/src/crashlog_winx64.asm)
add_executable(desktop_starter WIN32 ${launcher_sources})
set_target_properties(desktop_starter PROPERTIES OUTPUT_NAME Opera PDB_NAME desktop_starter)
presto_browser_family_settings(desktop_starter
  DEFINITIONS DESKTOP_STARTER ${PRESTO_COMMON_DEFINITIONS}
  OPTIONS /O1
  INCLUDES ${PRESTO_INCLUDES})
set_property(SOURCE "${PRESTO_SOURCE_DIR}/platforms/windows/pch.cpp" APPEND PROPERTY COMPILE_OPTIONS
  "$<$<STREQUAL:$<TARGET_PROPERTY:NAME>,desktop_starter>:/Yccore/pch.h>")
target_link_libraries(desktop_starter PRIVATE Psapi.lib Wintrust.lib Crypt32.lib ${PRESTO_MSBUILD_DEFAULT_LIBS})
target_link_options(desktop_starter PRIVATE /MANIFEST:NO
  "/MAP:${PRESTO_BIN_DIR}/Opera.exe.map" /LARGEADDRESSAWARE /OPT:REF /OPT:ICF /SAFESEH:NO)
