# Release settings shared by the projects that vcxproj_update.py generates
# (Opera, plugin_wrapper, OperaMAPI) and by the static legacy projects.

# ClCompile settings that MSBuild emits by default for every legacy project but
# that the CMake-generated projects leave empty.
set(PRESTO_MSBUILD_CL_DEFAULTS /Gm- /fp:precise /Zc:forScope /Zc:inline /Gd /FC)

# What MSBuild substitutes for %(AdditionalDependencies) in a legacy Link item.
# The link line keeps the legacy order: project libraries, these defaults, then
# libraries from project references (libvpx for the browser DLL). The order of
# library searches decides which identical functions /OPT:ICF folds.
set(PRESTO_MSBUILD_DEFAULT_LIBS kernel32.lib user32.lib gdi32.lib winspool.lib comdlg32.lib
  advapi32.lib shell32.lib ole32.lib oleaut32.lib uuid.lib odbc32.lib odbccp32.lib)

# <WholeProgramOptimization>true</WholeProgramOptimization> in a legacy
# project's configuration: /GL for its compile items and /LTCG:incremental for
# its link. (CMake's INTERPROCEDURAL_OPTIMIZATION produces the same switches but
# also blanks LinkIncremental, which drops the legacy /INCREMENTAL:NO.)
function(presto_whole_program_optimization target)
  target_compile_options(${target} PRIVATE "$<$<COMPILE_LANGUAGE:C,CXX>:/GL>")
  get_target_property(type ${target} TYPE)
  if(type STREQUAL "STATIC_LIBRARY")
    set_property(TARGET ${target} APPEND PROPERTY STATIC_LIBRARY_OPTIONS /LTCG)
  else()
    if(PRESTO_ARCH STREQUAL "x64")
      target_link_options(${target} PRIVATE /LTCG:incremental)
    else()
      target_link_options(${target} PRIVATE /LTCG)
    endif()
  endif()
endfunction()

# Applies the per-file settings that vcxproj_update.py writes into the
# generated projects. They are scoped to targets that carry the
# PRESTO_GENERATED_PROJECT property, because the launcher compiles some of the
# same files with its own project-wide settings.
function(presto_apply_inventory_file_settings)
  set(in_generated "$<BOOL:$<TARGET_PROPERTY:PRESTO_GENERATED_PROJECT>>")
  foreach(rel IN LISTS PRESTO_PCH_CREATE_SOURCES)
    set_property(SOURCE "${PRESTO_SOURCE_DIR}/${rel}" APPEND PROPERTY COMPILE_OPTIONS "$<${in_generated}:/Yccore/pch.h>")
  endforeach()
  foreach(rel IN LISTS PRESTO_PCH_NONE_SOURCES)
    set_property(SOURCE "${PRESTO_SOURCE_DIR}/${rel}" APPEND PROPERTY COMPILE_OPTIONS "$<${in_generated}:/Y->")
  endforeach()
  foreach(rel IN LISTS PRESTO_PCH_JUMBO_SOURCES)
    set_property(SOURCE "${PRESTO_SOURCE_DIR}/${rel}" APPEND PROPERTY COMPILE_OPTIONS "$<${in_generated}:/Yucore/pch_jumbo.h>")
  endforeach()
  # optimize_speed.txt modules: <Optimization Condition="Release">MaxSpeed</Optimization>
  foreach(rel IN LISTS PRESTO_OPTIMIZE_SPEED_SOURCES)
    set_property(SOURCE "${PRESTO_SOURCE_DIR}/${rel}" APPEND PROPERTY COMPILE_OPTIONS "$<${in_generated}:/O2>")
  endforeach()
  foreach(rel IN LISTS PRESTO_ALLOW_SYSTEM_INCLUDES_SOURCES)
    set_property(SOURCE "${PRESTO_SOURCE_DIR}/${rel}" APPEND PROPERTY COMPILE_DEFINITIONS "$<${in_generated}:ALLOW_SYSTEM_INCLUDES>")
  endforeach()
endfunction()

# Names that resolve to nothing in the including file's directory or SEARCH
# (SDK IDLs, generated offset tables) are skipped.
function(presto_scan_includes out file regex)
  cmake_parse_arguments(PARSE_ARGV 3 arg "" "" "SEARCH")
  set(found)
  set(queue "${file}")
  while(queue)
    list(POP_FRONT queue current)
    get_filename_component(current_dir "${current}" DIRECTORY)
    set(dirs "${current_dir}" ${arg_SEARCH})
    file(STRINGS "${current}" lines REGEX "${regex}")
    foreach(line IN LISTS lines)
      string(REGEX MATCH "${regex}" _ "${line}")
      set(name "${CMAKE_MATCH_1}")
      foreach(dir IN LISTS dirs)
        cmake_path(ABSOLUTE_PATH name BASE_DIRECTORY "${dir}" NORMALIZE OUTPUT_VARIABLE candidate)
        if(EXISTS "${candidate}")
          if(NOT candidate IN_LIST found)
            list(APPEND found "${candidate}")
            list(APPEND queue "${candidate}")
          endif()
          break()
        endif()
      endforeach()
    endforeach()
  endwhile()
  presto_reconfigure_when_canonical_changes("${file}" ${found})
  set(${out} "${found}" PARENT_SCOPE)
endfunction()

function(presto_reconfigure_when_canonical_changes)
  set(canonical)
  foreach(f IN LISTS ARGN)
    cmake_path(RELATIVE_PATH f BASE_DIRECTORY "${PRESTO_SOURCE_DIR}" OUTPUT_VARIABLE rel)
    list(APPEND canonical "${PRESTO_CANONICAL_DIR}/${rel}")
  endforeach()
  set_property(DIRECTORY "${PROJECT_SOURCE_DIR}" APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS ${canonical})
endfunction()

function(presto_snapshot_paths out)
  set(result)
  foreach(rel IN LISTS ARGN)
    list(APPEND result "${PRESTO_SOURCE_DIR}/${rel}")
  endforeach()
  set(${out} "${result}" PARENT_SCOPE)
endfunction()

# ClCompile settings common to the browser, plugin wrapper, MAPI and launcher
# projects (Release). C and C++ files share them, as in MSBuild; resource
# and MASM items only receive the settings MSBuild gives them.
function(presto_browser_family_settings target)
  cmake_parse_arguments(PARSE_ARGV 1 arg "" "" "DEFINITIONS;OPTIONS;INCLUDES")
  set(cc "$<COMPILE_LANGUAGE:C,CXX>")
  target_include_directories(${target} PRIVATE "$<${cc}:${arg_INCLUDES}>")
  # CharacterSet=Unicode adds _UNICODE;UNICODE after the project definitions;
  # CMake selects that character set when the definitions contain _UNICODE.
  # Note: the Visual Studio generator also hands the ClCompile definitions to
  # the resource compiler and MASM. The legacy projects give those tools none;
  # the verification compares the resulting .res files byte for byte.
  target_compile_definitions(${target} PRIVATE ${arg_DEFINITIONS} _UNICODE UNICODE)
  target_compile_options(${target} PRIVATE
    "$<${cc}:/W4;/Gy;/Oi;/GF;/GS-;/Zc:wchar_t-;/GR-;/Oy;/FC;/Yucore/pch.h;${PRESTO_MSBUILD_CL_DEFAULTS};${arg_OPTIONS}>")
  # MASM items keep MSBuild's default /Zi.
  get_target_property(srcs ${target} SOURCES)
  foreach(src IN LISTS srcs)
    if(src MATCHES "\\.asm$")
      set_property(SOURCE "${src}" APPEND PROPERTY COMPILE_OPTIONS /Zi)
    endif()
  endforeach()
  set_target_properties(${target} PROPERTIES
    MSVC_RUNTIME_LIBRARY MultiThreaded
    MSVC_DEBUG_INFORMATION_FORMAT ProgramDatabase
    RUNTIME_OUTPUT_DIRECTORY "${PRESTO_BIN_DIR}"
    LIBRARY_OUTPUT_DIRECTORY "${PRESTO_BIN_DIR}"
    ARCHIVE_OUTPUT_DIRECTORY "${PRESTO_BIN_DIR}"
    PDB_OUTPUT_DIRECTORY "${PRESTO_BIN_DIR}"
    DEFINE_SYMBOL "")
  presto_whole_program_optimization(${target})
  add_dependencies(${target} presto_sources)
endfunction()
