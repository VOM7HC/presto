# Flower's Release GCC configuration for the Linux ARM64 (AArch64) .deb.
#
# Ported from platforms/flower/module.build/00-gcc.conf.py, 00-core.conf.py,
# 00-flags.conf.py and default.py with the Quix overrides in
# platforms/quix/module.build (flags, gcc, product, plugins, toolkits,
# autoupdatechecker) for
#   ./flower --release --without-kde4 --without-gstreamer --package=deb
#
# Release (quix flags.conf.py): optimize, no debug code, no frame pointers,
# map files; debug symbols stay on (-ggdb); size optimization, LTO, warnings,
# selftests and lib-per-module stay off; jumbo stays on.
#
# Flags keep Flower's order and its repeated pkg-config include and library
# entries. Compile and link options are passed as one SHELL: group per
# language so CMake does not de-duplicate them.

set(PRESTO_BUILD_NUMBER 9999)  # product.conf.py operaBuild

# util.PkgConfig: one `pkg-config --cflags --libs NAME` call, split into
# defines, include paths, library paths and library names. LINK OFF keeps only
# the preprocessor part (gtk+-2.0 for the plugin wrapper).
function(presto_pkg_config name link out)
  execute_process(COMMAND "${PRESTO_PKG_CONFIG}" --cflags --libs "${name}"
    OUTPUT_VARIABLE text RESULT_VARIABLE rc OUTPUT_STRIP_TRAILING_WHITESPACE)
  if(NOT rc EQUAL 0)
    message(FATAL_ERROR "pkg-config cannot find ${name}")
  endif()
  separate_arguments(words UNIX_COMMAND "${text}")
  set(opts "")
  set(pending_isystem OFF)
  foreach(w IN LISTS words)
    if(pending_isystem)
      list(APPEND opts "-I${w}")
      set(pending_isystem OFF)
    elseif(w STREQUAL "-isystem")
      set(pending_isystem ON)
    else()
      list(APPEND opts "${w}")
    endif()
  endforeach()
  set(defs "")
  set(incs "")
  set(libdirs "")
  set(libs "")
  foreach(o IN LISTS opts)
    if(o MATCHES "^-D(.*)$")
      list(APPEND defs "${CMAKE_MATCH_1}")
    elseif(o MATCHES "^-I(.*)$")
      list(APPEND incs "${CMAKE_MATCH_1}")
    elseif(o MATCHES "^-L(.*)$")
      if(link)
        list(APPEND libdirs "${CMAKE_MATCH_1}")
      endif()
    elseif(o MATCHES "^-l(.*)$")
      if(link)
        list(APPEND libs "${CMAKE_MATCH_1}")
      endif()
    elseif(NOT o STREQUAL "-pthread")
      message(FATAL_ERROR "pkg-config ${name}: unexpected option ${o}")
    endif()
  endforeach()
  set(${out}_DEFINES "${defs}" PARENT_SCOPE)
  set(${out}_INCLUDES "${incs}" PARENT_SCOPE)
  set(${out}_LIBDIRS "${libdirs}" PARENT_SCOPE)
  set(${out}_LIBS "${libs}" PARENT_SCOPE)
endfunction()

# The libraries of each Flower binary, in configuration order. Entries are
# pkg:<name>, pkg-nolink:<name> or std:<name> (util.StandardLibrary).
set(PRESTO_LIBS_opera                     pkg:freetype2 pkg:fontconfig pkg:sm pkg:ice pkg:xext pkg:xrender std:pthread std:rt std:dl)
set(PRESTO_LIBS_liboperagtk2.so           pkg:gtk+-unix-print-2.0 pkg:gtk+-2.0)
set(PRESTO_LIBS_liboperagtk3.so           pkg:gtk+-unix-print-3.0 pkg:gtk+-3.0)
set(PRESTO_LIBS_operapluginwrapper-native pkg:x11 pkg-nolink:gtk+-2.0 std:pthread std:rt std:dl)
set(PRESTO_LIBS_opera_autoupdatechecker   pkg:sqlite3 pkg:tinyxml pkg:libcurl)

# Ordered dictionary of preprocessor definitions (Python dict semantics: a
# repeated name keeps its first position and takes the last value).
macro(_presto_def name value)
  if(NOT "${name}" IN_LIST _def_keys)
    list(APPEND _def_keys "${name}")
  endif()
  set("_def_value_${name}" "${value}")
endmacro()

# Shell-quote one word for a SHELL: option group.
function(_presto_shell_quote word out)
  if(word MATCHES "^[A-Za-z0-9_./=+:,@%-]+$")
    set(${out} "${word}" PARENT_SCOPE)
  else()
    set(${out} "'${word}'" PARENT_SCOPE)
  endif()
endfunction()

function(presto_shell_group out)
  set(quoted "")
  foreach(w IN LISTS ARGN)
    _presto_shell_quote("${w}" q)
    list(APPEND quoted "${q}")
  endforeach()
  list(JOIN quoted " " text)
  set(${out} "SHELL:${text}" PARENT_SCOPE)
endfunction()

# presto_flower_flags(<binary> <role> <lang> <out>)
#   binary  opera, liboperagtk2.so, liboperagtk3.so, operapluginwrapper-native,
#           opera_autoupdatechecker, or GLOBAL (the context of the hardcore
#           generator steps: no binary, libraries and defines of 'opera')
#   role    compiler | linker | preprocessor
#   lang    c++ | c | none
# Sets <out> to the GCC.flags list and <out>_LIBS to the linker library flags.
function(presto_flower_flags binary role lang out)
  set(libbinary "${binary}")
  if(binary STREQUAL "GLOBAL")
    set(libbinary opera)
  endif()
  set(shared OFF)
  if(binary MATCHES "\\.so$")
    set(shared ON)
  endif()

  # Libraries (default.py libraries, extended per binary).
  set(lib_defines "")
  set(lib_includes "")
  set(linker_flags "")
  foreach(entry IN LISTS PRESTO_LIBS_${libbinary})
    if(entry MATCHES "^(pkg|pkg-nolink):(.*)$")
      set(link ON)
      if(CMAKE_MATCH_1 STREQUAL "pkg-nolink")
        set(link OFF)
      endif()
      presto_pkg_config("${CMAKE_MATCH_2}" ${link} pc)
      list(APPEND lib_defines ${pc_DEFINES})
      list(APPEND lib_includes ${pc_INCLUDES})
      foreach(d IN LISTS pc_LIBDIRS)
        list(APPEND linker_flags "-L${d}")
      endforeach()
      foreach(l IN LISTS pc_LIBS)
        list(APPEND linker_flags "-l${l}")
      endforeach()
    elseif(entry MATCHES "^std:(.*)$")
      list(APPEND linker_flags "-l${CMAKE_MATCH_1}")
    endif()
  endforeach()

  # defines: default.py (library defines), 00-core.conf.py, then the Quix
  # autoupdatechecker, plugins and product layers, in conf-file order.
  set(_def_keys "")
  foreach(d IN LISTS lib_defines)
    if(d MATCHES "^([^=]+)=(.*)$")
      _presto_def("${CMAKE_MATCH_1}" "=${CMAKE_MATCH_2}")
    else()
      _presto_def("${d}" "")
    endif()
  endforeach()
  foreach(d STASHED_DEFINES _LARGEFILE_SOURCE WCHAR_IS_UNICHAR _REENTRANT NDEBUG)
    _presto_def(${d} "")
  endforeach()
  if(binary STREQUAL "opera_autoupdatechecker")
    _presto_def(OAUC_PLATFORM_INCLUDES "=\"platforms/posix/autoupdate_checker/includes/platform.h\"")
    _presto_def(TIXML_USE_STL "=YES")
    _presto_def(POSIX_AUTOUPDATECHECKER_IMPLEMENTATION "=YES")
    _presto_def(OAUC_STANDALONE "=YES")
    _presto_def(NO_OPENSSL "=YES")
  endif()
  if(binary MATCHES "^operapluginwrapper-")
    _presto_def(PLUGIN_WRAPPER "")
  endif()
  _presto_def(UNIX "")
  _presto_def(FEATURE_SELFTEST "=NO")
  _presto_def(BROWSER_BUILD_NUMBER "=\"${PRESTO_BUILD_NUMBER}\"")
  _presto_def(BROWSER_BUILD_NUMBER_INT "=${PRESTO_BUILD_NUMBER}")

  # includePaths: '.', then the binary's object directory (where its PCH is)
  # and the generated sources, except for the update checker.
  set(includes "${PRESTO_SOURCE_DIR}")
  if(NOT binary STREQUAL "opera_autoupdatechecker")
    if(NOT binary STREQUAL "GLOBAL")
      list(APPEND includes "${PRESTO_OBJ_DIR}/${binary}")
    endif()
    list(APPEND includes "${PRESTO_GEN_DIR}")
  endif()
  list(APPEND includes ${lib_includes})

  set(preprocessor "")
  foreach(k IN LISTS _def_keys)
    list(APPEND preprocessor "-D${k}${_def_value_${k}}")
  endforeach()
  foreach(i IN LISTS includes)
    list(APPEND preprocessor "-I${i}")
  endforeach()
  if(role STREQUAL "preprocessor")
    set(${out} "${preprocessor}" PARENT_SCOPE)
    return()
  endif()

  # codeFlags (00-gcc, autoupdatechecker -fexceptions). The quix gcc override
  # adds -m64 only when the target architecture is x86_64; on AArch64 GCC
  # uses the native LP64 ABI with no architecture flag.
  set(code -fshort-wchar -fsigned-char)
  if(lang STREQUAL "c++")
    list(APPEND code -std=gnu++98 -fpermissive -fno-threadsafe-statics -fno-exceptions -fno-rtti)
  endif()
  if(shared)
    list(APPEND code -fpic)
  endif()
  if(binary STREQUAL "opera_autoupdatechecker")
    list(APPEND code -fexceptions)
  endif()

  # optimizeFlags (Release: --optimize, speed)
  set(optimize -ffunction-sections -fdata-sections)
  if(role STREQUAL "linker")
    list(APPEND optimize -Wl,--gc-sections)
  endif()
  list(APPEND optimize -O3 -fno-tree-vectorize -fno-strict-aliasing -fno-delete-null-pointer-checks)

  # debugFlags (Release: no frame pointers, debug symbols)
  set(debug -fomit-frame-pointer -ggdb)

  set(flags -pipe)
  if(role STREQUAL "compiler")
    # -MMD: Ninja's -MD -MT -MF replaces it for CMake's own compile rule.
    list(APPEND flags -MMD)
  endif()
  list(APPEND flags ${code} ${optimize} ${debug})
  if(role STREQUAL "linker")
    if(shared)
      list(APPEND flags -shared)
    endif()
    list(APPEND flags "-Wl,-Map,${PRESTO_BIN_DIR}/${binary}.map")  # Release map files
  else()
    list(APPEND flags -Winvalid-pch -fmessage-length=0 -Wchar-subscripts -Wformat -Wformat-security -Wmultichar
                      -Wpointer-arith -Wreturn-type -Wstrict-aliasing)
    if(lang STREQUAL "c")
      list(APPEND flags -Wimplicit -Wsequence-point)
    endif()
    list(APPEND flags -Wno-unknown-pragmas -Wno-format-y2k -Wno-switch -Wno-parentheses -Wno-unused-parameter)
    list(APPEND flags ${preprocessor})
  endif()
  set(${out} "${flags}" PARENT_SCOPE)
  set(${out}_LIBS "${linker_flags}" PARENT_SCOPE)
endfunction()
