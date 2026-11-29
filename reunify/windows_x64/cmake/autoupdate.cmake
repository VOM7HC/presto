# updatechecker/opera_autoupdate.exe and TinyXML (Release|x64), ported from
# adjunct/autoupdate/autoupdate_checker/autoupdate_checker_vc2010.vcxproj and
# .../platforms/universal_adaptation_layer/tinyxml/tinyxml_lib.vcxproj.

set(AUC_DIR "${PRESTO_SOURCE_DIR}/adjunct/autoupdate/autoupdate_checker")
set(AUC_VCPKG "${PRESTO_VCPKG_ROOT}/installed/x64-windows-static")

# --- tinyxml.lib (CharacterSet=MultiByte: MSBuild adds _MBCS) ---
add_library(tinyxml STATIC
  "${AUC_DIR}/platforms/universal_adaptation_layer/tinyxml/tinystr.cpp"
  "${AUC_DIR}/platforms/universal_adaptation_layer/tinyxml/tinyxml.cpp"
  "${AUC_DIR}/platforms/universal_adaptation_layer/tinyxml/tinyxmlerror.cpp"
  "${AUC_DIR}/platforms/universal_adaptation_layer/tinyxml/tinyxmlparser.cpp")
target_compile_definitions(tinyxml PRIVATE WIN32 [[TIXML_CONFIG_FILE="platforms/windows/includes/tinyxml_conf.h"]]
  NDEBUG _LIB _VC80_UPGRADE=0x0600)
target_compile_options(tinyxml PRIVATE /W3 /O2 /Ob1 /GF /Gy ${PRESTO_MSBUILD_CL_DEFAULTS} /GS /Zc:wchar_t /EHsc)
set_target_properties(tinyxml PROPERTIES
  MSVC_RUNTIME_LIBRARY MultiThreaded
  MSVC_DEBUG_INFORMATION_FORMAT ProgramDatabase
  ARCHIVE_OUTPUT_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/autoupdate_lib/$<CONFIG>")

# --- opera_autoupdate.exe ---
add_executable(autoupdate_checker WIN32
  "${AUC_DIR}/autoupdatechecker.cpp"
  "${AUC_DIR}/platforms/universal_adaptation_layer/networkimpl.cpp"
  "${AUC_DIR}/platforms/universal_adaptation_layer/protocolimpl.cpp"
  "${AUC_DIR}/platforms/windows/globalstorageimpl.cpp"
  "${AUC_DIR}/platforms/windows/ipcimpl.cpp"
  "${AUC_DIR}/platforms/windows/main_win.cpp"
  "${AUC_DIR}/platforms/windows/systeminfoimpl.cpp"
  "${AUC_DIR}/platforms/windows/systemutilsimpl.cpp")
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
