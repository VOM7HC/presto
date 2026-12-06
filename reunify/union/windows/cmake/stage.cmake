# The `stage` target: the runnable product in out/release/stage.
#
# Mirrors the legacy solution order. The browser, plugin wrapper and MAPI
# projects copy their binaries next to the staged tree in a custom build step
# (which is why the staged browser DLL is spelled Opera.dll), then
# BuildResources.vcxproj runs the package builder (scripts/stage.pl here).
# Staging always starts from an empty directory, and only re-runs when a binary,
# a snapshot input or the staging scripts changed.

set(PRESTO_STAGE_STAMP "${CMAKE_BINARY_DIR}/stage.stamp")
cmake_path(GET CMAKE_CXX_COMPILER PARENT_PATH PRESTO_CL_DIR)
cmake_path(GET Python3_EXECUTABLE PARENT_PATH PRESTO_PYTHON_DIR)
cmake_path(GET PRESTO_7Z PARENT_PATH PRESTO_7Z_DIR)

add_custom_command(OUTPUT "${PRESTO_STAGE_STAMP}"
  COMMAND "${Python3_EXECUTABLE}" "${PRESTO_PORT_DIR}/../scripts/clean.py" "${PRESTO_WORKSPACE_DIR}" stage build/package_temp
  COMMAND "${CMAKE_COMMAND}" -E make_directory "${PRESTO_STAGE_DIR}/pluginwrapper" "${PRESTO_STAGE_DIR}/mapi"
  COMMAND "${CMAKE_COMMAND}" -E copy "$<TARGET_FILE:Opera>" "${PRESTO_STAGE_DIR}/Opera.dll"
  COMMAND "${CMAKE_COMMAND}" -E copy "$<TARGET_FILE:plugin_wrapper>" "${PRESTO_STAGE_DIR}/pluginwrapper/opera_plugin_wrapper.exe"
  COMMAND "${CMAKE_COMMAND}" -E copy "$<TARGET_FILE:OperaMAPI>" "${PRESTO_STAGE_DIR}/mapi/OperaMAPI.dll"
  COMMAND "${PRESTO_PERL}" "${PRESTO_PORT_DIR}/scripts/stage.pl"
          --source "${PRESTO_SOURCE_DIR}" --stage "${PRESTO_STAGE_DIR}" --temp "${PRESTO_PACKAGE_TEMP_DIR}"
          --bin "${PRESTO_BIN_DIR}" --vc-dir "${PRESTO_VC_DIR}" --configuration "$<CONFIG>" --platform "${CMAKE_GENERATOR_PLATFORM}"
          --path "${PRESTO_7Z_DIR}" --path "${PRESTO_PYTHON_DIR}" --path "${PRESTO_CL_DIR}"
  COMMAND "${CMAKE_COMMAND}" -E touch "${PRESTO_STAGE_STAMP}"
  DEPENDS Opera desktop_starter plugin_wrapper OperaMAPI autoupdate_checker
          "${PRESTO_STATE_DIR}/inputs.stamp" "${PRESTO_PORT_DIR}/scripts/stage.pl"
  BYPRODUCTS "${PRESTO_STAGE_DIR}/opera.exe" "${PRESTO_STAGE_DIR}/Opera.dll"
             "${PRESTO_STAGE_DIR}/skin/standard_skin.zip" "${PRESTO_STAGE_DIR}/locale/en/en.zip"
  COMMENT "Staging the Release product in ${PRESTO_STAGE_DIR}"
  VERBATIM)
add_custom_target(stage DEPENDS "${PRESTO_STAGE_STAMP}")
