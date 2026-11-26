#!/bin/sh
#
# Starts the plugin wrapper. Opera on Linux is 64-bit only and ships only the
# native (x86-64) wrapper, so the wrapper is always "native". Any -type
# argument is passed through to the wrapper unchanged.

wrapper="$0"-native

exec ${OPERA_PLUGINWRAPPER_PREFIX} "$wrapper" "$@"
