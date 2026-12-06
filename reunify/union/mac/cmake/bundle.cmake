# OperaApp's ShellScript phase, between the link and Xcode's Strip (so the
# launcher copied into Update.app is the unstripped one, as in the legacy
# build), with the legacy commands, run from the legacy project directory:
#
#   /usr/bin/gcc -E -P -traditional -x c -include "$PROJECT_DIR/Resources/version.pch"
#       "$PROJECT_DIR/Resources/version.plist" -o "$TARGET_BUILD_DIR/Opera.app/Contents/version.plist"
#   /usr/bin/env python3 "$PROJECT_DIR/../../ubs/common/package/strip_file.py" <version.plist> <version.plist>
#   perl "$PROJECT_DIR/../../platforms/mac/scripts/buildresources.pl" "$PROJECT_DIR" "$TARGET_BUILD_DIR" Release <arch>
#
# buildresources.pl stages the resource manifest (adjunct/resources/package.xml
# with scripts/macdirs.xml), the language files, encoding.bin and the GStreamer
# binaries (thinned to the selected architecture), copies the launcher into Update.app and
# Update.app into Opera.app. For arm64 it removes any Growl.framework and
# registration ticket instead of unpacking them (Growl is Intel-only; the ARM64
# build uses Cocoa notifications). The legacy phase runs on every build; here it runs when one of its
# inputs changed: a snapshot or generated file (presto_setup's snapshot.stamp),
# the framework (stripsymbols stamp), the launcher (relinked: its
# LD_DEPENDENCY_INFO_FILE), the plugin wrapper or the two Info.plist files.
set(PRESTO_BUNDLE_STAMP "${PRESTO_STATE_DIR}/bundle.stamp")
add_custom_command(TARGET OperaApp POST_BUILD
  COMMAND "${Python3_EXECUTABLE}" -I "${PRESTO_PORT_DIR}/scripts/run_if_changed.py" --name buildresources
          --stamp "${PRESTO_BUNDLE_STAMP}" --input-env LD_DEPENDENCY_INFO_FILE
          --input "${PRESTO_STATE_DIR}/snapshot.stamp" --input "${PRESTO_STRIP_STAMP}"
          --input "${PRESTO_PLUGINWRAPPER_BINARY}" --input "${PRESTO_APP_DIR}/Contents/Info.plist"
          --input "${PRESTO_PRODUCTS_DIR}/Update.app/Contents/Info.plist"
          --cwd "${PRESTO_PROJECT_DIR}" --
          /usr/bin/gcc -E -P -traditional -x c -include "${PRESTO_PROJECT_DIR}/Resources/version.pch"
          "${PRESTO_PROJECT_DIR}/Resources/version.plist" -o "${PRESTO_APP_DIR}/Contents/version.plist"
          ::
          /usr/bin/env python3 "${PRESTO_PROJECT_DIR}/../../ubs/common/package/strip_file.py"
          "${PRESTO_APP_DIR}/Contents/version.plist" "${PRESTO_APP_DIR}/Contents/version.plist"
          ::
          "${CMAKE_COMMAND}" -E env "PERL5LIB=${PRESTO_PERL5LIB}"
          "${PRESTO_PERL}" "${PRESTO_PROJECT_DIR}/../../platforms/mac/scripts/buildresources.pl"
          "${PRESTO_PROJECT_DIR}" "${PRESTO_PRODUCTS_DIR}" Release "${CMAKE_OSX_ARCHITECTURES}"
  VERBATIM)
