# `stage`: package the Release binaries and resources with the unchanged
# Paxage packager (paxage flow.py packageOS) into packages/ and keep the
# Debian payload Paxage staged in stage/.
#
# Flower's packaging command, run from the snapshot root (the host platform
# maps uname -m aarch64 to Flower's aarch64; Paxage's global.inc maps that to
# the Debian architecture arm64):
#   platforms/paxage/package --os Linux --arch aarch64 --version <ver> --build 9999
#     --timestamp packages/timestamp --buildroot build
#     --manifest adjunct/resources/package.xml --manifest platforms/paxage/manifest.xml
#     --target plugins --target liboperagtk2 --target liboperagtk3
#     --target opera_autoupdatechecker --output packages --repack-bundle deb
# scripts/stage.py adds `--clean never` so the staged tree survives, then
# moves it to stage/. Paxage's dependency record (timestamp.d) becomes the
# Ninja depfile, so the stage re-runs when any packaged input changes.

set(PRESTO_PACKAGE_TARGETS plugins liboperagtk2 liboperagtk3 opera_autoupdatechecker)  # paxage conf.py packageTargets
set(PRESTO_PACKAGE_TIMESTAMP "${PRESTO_PACKAGES_DIR}/timestamp")
set(PRESTO_STAGE_DEPFILE "${CMAKE_BINARY_DIR}/paxage/stage.d")

set(_targets "")
foreach(t IN LISTS PRESTO_PACKAGE_TARGETS)
  list(APPEND _targets --target "${t}")
endforeach()
add_custom_command(OUTPUT "${PRESTO_PACKAGE_TIMESTAMP}"
  BYPRODUCTS "${PRESTO_PACKAGES_DIR}/opera-next_${PRESTO_OPERA_VERSION}.${PRESTO_BUILD_NUMBER}_arm64.deb"
             "${PRESTO_PACKAGES_DIR}/RB-opera-${PRESTO_OPERA_VERSION}-${PRESTO_BUILD_NUMBER}.aarch64.Linux.tar.xz"
             "${PRESTO_PACKAGES_DIR}/packages.list" "${PRESTO_PACKAGES_DIR}/timestamp.d"
  COMMAND "${Python3_EXECUTABLE}" "${PRESTO_PORT_DIR}/scripts/stage.py"
          --snapshot "${PRESTO_SOURCE_DIR}" --buildroot "${CMAKE_BINARY_DIR}"
          --packages "${PRESTO_PACKAGES_DIR}" --stage "${PRESTO_STAGE_DIR}" --depfile "${PRESTO_STAGE_DEPFILE}"
          --
          --os Linux --arch aarch64 --version "${PRESTO_OPERA_VERSION}" --build "${PRESTO_BUILD_NUMBER}"
          --timestamp "${PRESTO_PACKAGE_TIMESTAMP}" --buildroot "${CMAKE_BINARY_DIR}"
          --manifest adjunct/resources/package.xml --manifest platforms/paxage/manifest.xml
          ${_targets} --output "${PRESTO_PACKAGES_DIR}" --repack-bundle deb
  DEPENDS opera liboperagtk2 liboperagtk3 operapluginwrapper opera_autoupdatechecker presto_resources
          "$<TARGET_FILE:opera>" "$<TARGET_FILE:liboperagtk2>" "$<TARGET_FILE:liboperagtk3>"
          "$<TARGET_FILE:operapluginwrapper>" "$<TARGET_FILE:opera_autoupdatechecker>"
          "${PRESTO_ENCODING_BIN}" ${PRESTO_LNG_FILES} "${PRESTO_PORT_DIR}/scripts/stage.py"
  DEPFILE "${PRESTO_STAGE_DEPFILE}"
  WORKING_DIRECTORY "${PRESTO_SOURCE_DIR}"
  COMMENT "Packaging opera-next as deb (Paxage) and staging the payload"
  VERBATIM)
add_custom_target(stage ALL DEPENDS "${PRESTO_PACKAGE_TIMESTAMP}")
