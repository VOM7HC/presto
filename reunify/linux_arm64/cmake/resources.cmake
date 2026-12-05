# Packaged data files that Flower builds before packaging (paxage flow.py
# packageSetup): the character tables and encoding.bin (core locale.flow.py
# charTables and encodingBin) and one .lng file per language in
# adjunct/resources/lang_list.txt (languageFile with the Quix makelang flags).
# Each command matches Flower's, run from the snapshot root, with the
# build-root paths in <build>/etc and <build>/src.

# config.operaVersion (quix product.conf.py): VER_NUM_STR from
# adjunct/quick/quick-version.h, expanded by the preprocessor.
presto_flower_flags(GLOBAL preprocessor none _pp)
execute_process(
  COMMAND "${CMAKE_CXX_COMPILER}" -E -P -imacros adjunct/quick/quick-version.h ${_pp} -
  INPUT_FILE "${PRESTO_STATE_DIR}/version-macro.txt"
  WORKING_DIRECTORY "${PRESTO_SOURCE_DIR}"
  OUTPUT_VARIABLE _ver OUTPUT_STRIP_TRAILING_WHITESPACE RESULT_VARIABLE _ver_rc)
if(NOT _ver_rc EQUAL 0 OR NOT _ver MATCHES "^\"([0-9.]+)\"$")
  message(FATAL_ERROR "Cannot read VER_NUM_STR from adjunct/quick/quick-version.h (${_ver})")
endif()
set(PRESTO_OPERA_VERSION "${CMAKE_MATCH_1}")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${PRESTO_CANONICAL_DIR}/adjunct/quick/quick-version.h")
message(STATUS "Opera version ${PRESTO_OPERA_VERSION}, build ${PRESTO_BUILD_NUMBER}")

set(_s "${PRESTO_SOURCE_DIR}")

# Character tables (little-endian: AArch64 Linux; 00-platform.conf.py bigendian
# is sys.byteorder == "big").
set(PRESTO_CHARTABLES "${PRESTO_ETC_DIR}/chartables.bin")
add_custom_command(OUTPUT "${PRESTO_CHARTABLES}"
  COMMAND "${CMAKE_COMMAND}" -E make_directory "${PRESTO_ETC_DIR}"
  COMMAND "${Python3_EXECUTABLE}" "${_s}/data/i18ndata/tables/chrtblgen.py" --little-endian
          --output "${PRESTO_CHARTABLES}" --tempdir "${PRESTO_ETC_DIR}/plain-le" "${_s}/data/i18ndata/tables/tables-all.txt"
  DEPENDS "${_s}/data/i18ndata/tables/tables-all.txt" "${_s}/data/i18ndata/tables/chrtblgen.py" presto_sources
  WORKING_DIRECTORY "${_s}/data/i18ndata/tables"
  COMMENT "Generating chartables.bin"
  VERBATIM)

set(PRESTO_ENCODING_BIN "${PRESTO_ETC_DIR}/encoding.bin")
add_custom_command(OUTPUT "${PRESTO_ENCODING_BIN}"
  COMMAND data/i18ndata/tables/utilities/gettablelist.pl -l -e "${PRESTO_ETC_DIR}" -f "${PRESTO_CHARTABLES}"
  DEPENDS "${_s}/data/i18ndata/tables/utilities/gettablelist.pl" "${PRESTO_CHARTABLES}" presto_sources
  WORKING_DIRECTORY "${_s}"
  COMMENT "Generating encoding.bin"
  VERBATIM)

# Language files.
file(STRINGS "${PRESTO_CANONICAL_DIR}/adjunct/resources/lang_list.txt" _lang_lines)
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${PRESTO_CANONICAL_DIR}/adjunct/resources/lang_list.txt")
set(PRESTO_LANGUAGES "")
foreach(line IN LISTS _lang_lines)
  string(REGEX REPLACE "#.*$" "" item "${line}")
  string(STRIP "${item}" item)
  if(item)
    list(APPEND PRESTO_LANGUAGES "${item}")
  endif()
endforeach()
set(_db_files data/strings/english.db adjunct/quick/english_local.db)  # quix locale.conf.py
set(_build_strings "${PRESTO_GEN_DIR}/data/strings/build.strings")
set(PRESTO_LNG_FILES "")
foreach(lang IN LISTS PRESTO_LANGUAGES)
  set(out "${PRESTO_ETC_DIR}/${lang}.lng")
  set(po "data/translations/${lang}/${lang}.po")
  add_custom_command(OUTPUT "${out}"
    COMMAND "${CMAKE_COMMAND}" -E make_directory "${PRESTO_ETC_DIR}"
    COMMAND data/strings/scripts/makelang.pl -d "${PRESTO_ETC_DIR}" -o "${out}" -L -t "${po}" -b "${_build_strings}"
            -c 9 -C -p "Linux,${PRESTO_OPERA_VERSION},${PRESTO_BUILD_NUMBER}" -u ${_db_files}
    DEPENDS "${_s}/data/strings/scripts/makelang.pl" "${_build_strings}" "${_s}/${po}"
            "${_s}/data/strings/english.db" "${_s}/adjunct/quick/english_local.db" presto_sources
    WORKING_DIRECTORY "${_s}"
    COMMENT "Processing translation for ${lang}"
    VERBATIM)
  list(APPEND PRESTO_LNG_FILES "${out}")
endforeach()
add_custom_target(presto_resources DEPENDS "${PRESTO_ENCODING_BIN}" ${PRESTO_LNG_FILES})
