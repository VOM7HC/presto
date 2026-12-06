# The five Flower binaries of the Release .deb (compile.flow.py linkBinary and
# paxage flow.py packageSetup): the browser, the GTK 2 and GTK 3 toolkit
# libraries, the native plugin wrapper and the update checker.
#
# Sources and PCH groups come from the jumbo source lists that the hardcore
# 'sources' step writes (presto_setup.py applies scanSources). Objects link in
# Flower's list order. Each binary's PCH headers are precompiled into
# obj/<binary>/core/<stem>.h.gch, which -I<obj>/<binary> lets GCC find before
# the generated header, exactly as in Flower.

# presto_product(<target> <flower binary> <inventory id> <EXECUTABLE|SHARED> [PCH])
function(presto_product target binary id kind use_pch)
  presto_flower_flags(${binary} compiler c++ cxx)
  presto_flower_flags(${binary} compiler c c)
  presto_flower_flags(${binary} linker none link)
  # CMake's Ninja compile rule writes the dependency file (-MD -MT -MF).
  list(REMOVE_ITEM cxx -MMD)
  list(REMOVE_ITEM c -MMD)

  set(sources ${PRESTO_${id}_SOURCES})
  set(groups ${PRESTO_${id}_PCH_GROUPS})
  if(kind STREQUAL "EXECUTABLE")
    add_executable(${target} ${sources})
  else()
    add_library(${target} SHARED ${sources})
    set_target_properties(${target} PROPERTIES NO_SONAME ON DEFINE_SYMBOL "" POSITION_INDEPENDENT_CODE OFF PREFIX "" SUFFIX "")
  endif()
  presto_shell_group(cxx_group ${cxx})
  presto_shell_group(c_group ${c})
  presto_shell_group(link_group ${link})
  set_target_properties(${target} PROPERTIES
    OUTPUT_NAME "${binary}"
    RUNTIME_OUTPUT_DIRECTORY "${PRESTO_BIN_DIR}"
    LIBRARY_OUTPUT_DIRECTORY "${PRESTO_BIN_DIR}"
    LINKER_LANGUAGE CXX
    COMPILE_OPTIONS "$<$<COMPILE_LANGUAGE:CXX>:${cxx_group}>;$<$<COMPILE_LANGUAGE:C>:${c_group}>"
    LINK_OPTIONS "${link_group}")
  add_dependencies(${target} presto_sources)

  # Precompiled headers (compile.flow.py precompiledHeader). The update
  # checker disables them (autoupdatechecker.flow.py).
  if(use_pch)
    set(stems ${groups})
    list(REMOVE_DUPLICATES stems)
    list(REMOVE_ITEM stems nopch)
    presto_flower_flags(${binary} compiler c++ pch_flags)
    foreach(stem IN LISTS stems)
      set(header "${PRESTO_GEN_DIR}/core/${stem}.h")
      set(gch "${PRESTO_OBJ_DIR}/${binary}/core/${stem}.h.gch")
      add_custom_command(OUTPUT "${gch}"
        COMMAND "${CMAKE_COMMAND}" -E make_directory "${PRESTO_OBJ_DIR}/${binary}/core"
        COMMAND "${CMAKE_CXX_COMPILER}" -c -o "${gch}" "${header}" ${pch_flags}
        DEPENDS "${header}" presto_sources
        DEPFILE "${PRESTO_OBJ_DIR}/${binary}/core/${stem}.h.d"
        COMMENT "Precompiling core/${stem}.h for ${binary}"
        VERBATIM)
      set(gch_${stem} "${gch}")
      list(APPEND gch_files "${gch}")
    endforeach()
    add_custom_target(${target}_pch DEPENDS ${gch_files})
    add_dependencies(${target} ${target}_pch)
    # Each source depends on the PCH of its group: GCC does not list a used
    # PCH (or the headers inside it) in the object's dependency file. Every
    # binary is defined in its own directory (product/CMakeLists.txt), so a
    # source shared by two binaries gets each binary's PCH separately.
    list(LENGTH sources n)
    if(n GREATER 0)
      math(EXPR last "${n} - 1")
      foreach(i RANGE ${last})
        list(GET groups ${i} g)
        if(NOT g STREQUAL "nopch")
          list(GET sources ${i} s)
          set_property(SOURCE "${s}" APPEND PROPERTY OBJECT_DEPENDS "${gch_${g}}")
        endif()
      endforeach()
    endif()
  endif()

  set(libs ${link_LIBS})
  if(binary STREQUAL "opera")
    # compile.flow.py appends build/libvpx/libvpx.a to the browser's list.
    target_link_libraries(${target} PRIVATE "${PRESTO_VPX_LIBRARY}")
    add_dependencies(${target} libvpx)
  endif()
  if(libs)
    list(JOIN libs " " libs_text)
    target_link_libraries(${target} PRIVATE "${libs_text}")
  endif()
endfunction()

# target, Flower binary, inventory id, kind, PCH
set(PRESTO_PRODUCTS
  "opera|opera|opera|EXECUTABLE|ON"
  "liboperagtk2|liboperagtk2.so|gtk2|SHARED|ON"
  "liboperagtk3|liboperagtk3.so|gtk3|SHARED|ON"
  "operapluginwrapper|operapluginwrapper-native|pluginwrapper|EXECUTABLE|ON"
  "opera_autoupdatechecker|opera_autoupdatechecker|autoupdatechecker|EXECUTABLE|OFF")
foreach(entry IN LISTS PRESTO_PRODUCTS)
  string(REPLACE "|" ";" PRESTO_PRODUCT_ARGS "${entry}")
  list(GET PRESTO_PRODUCT_ARGS 2 _id)
  add_subdirectory("${PRESTO_PORT_DIR}/product" "${CMAKE_BINARY_DIR}/product/${_id}")
endforeach()
