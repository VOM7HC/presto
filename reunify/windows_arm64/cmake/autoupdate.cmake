# updatechecker/opera_autoupdate.exe and TinyXML (Release|ARM64), ported from
# adjunct/autoupdate/autoupdate_checker/autoupdate_checker_vc2010.vcxproj and
# .../platforms/universal_adaptation_layer/tinyxml/tinyxml_lib.vcxproj. Their
# compile items come from the projects (inventory.cmake). cURL, OpenSSL and
# zlib come from vcpkg's arm64-windows-static triplet, as the projects'
# VcpkgTriplet selects for ARM64.

set(AUC_DIR "${PRESTO_SOURCE_DIR}/adjunct/autoupdate/autoupdate_checker")
set(AUC_VCPKG "${PRESTO_VCPKG_ROOT}/installed/${PRESTO_VCPKG_TRIPLET}")

# --- tinyxml.lib (CharacterSet=MultiByte: MSBuild adds _MBCS) ---
presto_snapshot_paths(tinyxml_sources ${PRESTO_TINYXML_SOURCES})
add_library(tinyxml STATIC ${tinyxml_sources})
target_compile_definitions(tinyxml PRIVATE WIN32 [[TIXML_CONFIG_FILE="platforms/windows/includes/tinyxml_conf.h"]]
  NDEBUG _LIB _VC80_UPGRADE=0x0600)
target_compile_options(tinyxml PRIVATE /W3 /O2 /Ob1 /GF /Gy ${PRESTO_MSBUILD_CL_DEFAULTS} /GS /Zc:wchar_t /EHsc)
set_target_properties(tinyxml PROPERTIES
  MSVC_RUNTIME_LIBRARY MultiThreaded
  MSVC_DEBUG_INFORMATION_FORMAT ProgramDatabase
  ARCHIVE_OUTPUT_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/autoupdate_lib/$<CONFIG>")
# The project sets no WholeProgramOptimization; the global
# WholeProgramOptimization=true of windows-arm64.yml applies (/GL, lib /LTCG).
presto_whole_program_optimization(tinyxml)

# --- opera_autoupdate.exe ---
presto_snapshot_paths(auc_sources ${PRESTO_AUTOUPDATE_CHECKER_SOURCES})
add_executable(autoupdate_checker WIN32 ${auc_sources})
target_include_directories(autoupdate_checker PRIVATE "${AUC_DIR}" "${AUC_VCPKG}/include" "${PRESTO_SOURCE_DIR}")
target_compile_definitions(autoupdate_checker PRIVATE
  [[OAUC_PLATFORM_INCLUDES="platforms/windows/includes/platform.h"]] NDEBUG CURL_STATICLIB
  CURL_DISABLE_GOPHER CURL_DISABLE_SMTP CURL_DISABLE_IMAP CURL_DISABLE_POP3 CURL_DISABLE_TFTP
  CURL_DISABLE_TELNET CURL_DISABLE_DICT CURL_DISABLE_PROXY CURL_DISABLE_LDAPS CURL_DISABLE_LDAP
  CURL_DISABLE_FILE CURL_DISABLE_FTP CURL_DISABLE_RTSP USE_OPENSSL USE_SSLEAY _CRT_SECURE_NO_WARNINGS
  _UNICODE UNICODE)
target_compile_options(autoupdate_checker PRIVATE /W3 /O2 /Gy /Oi ${PRESTO_MSBUILD_CL_DEFAULTS} /GS /Zc:wchar_t /EHsc)
target_link_directories(autoupdate_checker PRIVATE "${AUC_VCPKG}/lib")
target_link_libraries(autoupdate_checker PRIVATE
  libcrypto.lib libssl.lib tinyxml ws2_32.lib crypt32.lib wldap32.lib advapi32.lib user32.lib
  normaliz.lib iphlpapi.lib secur32.lib bcrypt.lib libcurl.lib libzs.lib ${PRESTO_MSBUILD_DEFAULT_LIBS})
# nothrownew.obj is a CRT object in the legacy AdditionalDependencies; CMake would
# treat it as a library name, so it is passed to the linker directly.
target_link_options(autoupdate_checker PRIVATE nothrownew.obj /OPT:REF /OPT:ICF)
set_target_properties(autoupdate_checker PROPERTIES
  OUTPUT_NAME opera_autoupdate
  MSVC_RUNTIME_LIBRARY MultiThreaded
  MSVC_DEBUG_INFORMATION_FORMAT ProgramDatabase
  RUNTIME_OUTPUT_DIRECTORY "${PRESTO_BIN_DIR}"
  PDB_OUTPUT_DIRECTORY "${PRESTO_BIN_DIR}")
presto_whole_program_optimization(autoupdate_checker)
add_dependencies(autoupdate_checker presto_sources)
add_dependencies(tinyxml presto_sources)
