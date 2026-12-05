# IDL_files.vcxproj (Release|ARM64): MIDL for the IAccessible2 interfaces.
# Like the legacy project, MIDL writes into platforms/windows/IDL/ — here the
# private snapshot — because the browser sources include the outputs by that
# source-relative path. MSBuild's ARM64 target environment is /env arm64.

set(IDL_SRC_DIR "${PRESTO_SOURCE_DIR}/platforms/windows/IDL/IAccessible2")
set(IDL_OUT_DIR "${PRESTO_SOURCE_DIR}/platforms/windows/IDL")

# name -> MIDL outputs besides the header (MIDL writes no interface identifier
# or proxy file for definition-only IDL files).
set(IDL_FILES
  Accessible2 AccessibleAction AccessibleApplication AccessibleComponent
  AccessibleEditableText AccessibleEventId AccessibleHyperlink AccessibleHypertext
  AccessibleImage AccessibleRelation AccessibleRole AccessibleStates AccessibleTable
  AccessibleText AccessibleValue IA2CommonTypes IA2TypeLibrary)
set(IDL_HEADER_ONLY AccessibleEventId AccessibleRole AccessibleStates IA2CommonTypes)
set(IDL_NO_PROXY IA2TypeLibrary)

set(IDL_OUTPUTS)
foreach(name IN LISTS IDL_FILES)
  set(outs "${IDL_OUT_DIR}/${name}.h")
  if(NOT name IN_LIST IDL_HEADER_ONLY)
    list(APPEND outs "${IDL_OUT_DIR}/${name}_i.c")
    if(NOT name IN_LIST IDL_NO_PROXY)
      list(APPEND outs "${IDL_OUT_DIR}/${name}_p.c")
    endif()
  endif()
  presto_scan_includes(imports "${IDL_SRC_DIR}/${name}.idl" "^[ \t]*import[ \t]+\"([^\"]+)\"" SEARCH "${IDL_SRC_DIR}")
  add_custom_command(OUTPUT ${outs}
    COMMAND "${PRESTO_MIDL}" "/I${IDL_SRC_DIR}" /W1 /nologo /char signed /env arm64
            /out "${IDL_OUT_DIR}/" /h "${name}.h" /iid "${name}_i.c" /proxy "${name}_p.c"
            /notlb /target NT60 "${IDL_SRC_DIR}/${name}.idl"
    MAIN_DEPENDENCY "${IDL_SRC_DIR}/${name}.idl"
    DEPENDS ${imports}
    WORKING_DIRECTORY "${PRESTO_SOURCE_DIR}/platforms/windows"
    COMMENT "MIDL ${name}.idl"
    VERBATIM)
  list(APPEND IDL_OUTPUTS ${outs})
endforeach()

add_custom_target(IDL_files DEPENDS ${IDL_OUTPUTS})
add_dependencies(IDL_files presto_sources)
