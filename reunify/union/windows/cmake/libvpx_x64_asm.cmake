set(VPX_GEN_DIR "${CMAKE_CURRENT_BINARY_DIR}/libvpx_asm")   # legacy: msvc2010/$(Configuration)/x64

# --- libvpx_asm_offsets.vcxproj: static library of the offset definitions ---
add_library(libvpx_asm_offsets STATIC
  "${VPX_DIR}/vp8/common/asm_com_offsets.c"
  "${VPX_DIR}/vp8/decoder/asm_dec_offsets.c"
  "${VPX_DIR}/vp8/encoder/asm_enc_offsets.c")
target_include_directories(libvpx_asm_offsets PRIVATE "${VPX_DIR}/build/opera/msvc" "${VPX_DIR}")
target_compile_definitions(libvpx_asm_offsets PRIVATE WIN32 NDEBUG _LIB _UNICODE UNICODE)
target_compile_options(libvpx_asm_offsets PRIVATE /W0 /Od /Oi ${PRESTO_MSBUILD_CL_DEFAULTS} /GS /Zc:wchar_t /EHsc)
set_target_properties(libvpx_asm_offsets PROPERTIES
  MSVC_RUNTIME_LIBRARY MultiThreadedDLL
  MSVC_DEBUG_INFORMATION_FORMAT ProgramDatabase
  # WholeProgramOptimization=true for the project, false for ClCompile: the
  # objects are compiled without /GL and the librarian runs with /LTCG.
  STATIC_LIBRARY_OPTIONS "/LTCG")

# --- libvpx_int_extract.vcxproj: extracts the offsets into Yasm includes ---
add_executable(libvpx_int_extract "${VPX_DIR}/build/make/obj_int_extract.c")
target_include_directories(libvpx_int_extract PRIVATE "${VPX_DIR}/build/opera/msvc" "${VPX_DIR}")
target_compile_definitions(libvpx_int_extract PRIVATE WIN32 NDEBUG _CONSOLE _UNICODE UNICODE)
target_compile_options(libvpx_int_extract PRIVATE /W0 /O2 /Gy /Oi ${PRESTO_MSBUILD_CL_DEFAULTS} /GS /Zc:wchar_t /EHsc)
target_link_options(libvpx_int_extract PRIVATE /DEBUG /SUBSYSTEM:CONSOLE /OPT:REF /OPT:ICF)
set_target_properties(libvpx_int_extract PROPERTIES
  MSVC_RUNTIME_LIBRARY MultiThreadedDLL
  MSVC_DEBUG_INFORMATION_FORMAT ProgramDatabase)
presto_whole_program_optimization(libvpx_int_extract)
add_dependencies(libvpx_int_extract libvpx_asm_offsets)

# Post-build event of libvpx_int_extract: one Yasm include per offset object.
set(VPX_OFFSET_INCLUDES)
foreach(part com dec enc)
  set(out "${VPX_GEN_DIR}/asm_${part}_offsets.asm")
  add_custom_command(OUTPUT "${out}"
    COMMAND "${CMAKE_COMMAND}" -E make_directory "${VPX_GEN_DIR}"
    COMMAND "${CMAKE_COMMAND}" "-DOUTPUT=${out}" -P "${PRESTO_PORT_DIR}/cmake/run_to_file.cmake" --
            "$<TARGET_FILE:libvpx_int_extract>" rvds
            "${CMAKE_CURRENT_BINARY_DIR}/libvpx_asm_offsets.dir/$<CONFIG>/asm_${part}_offsets.obj"
    DEPENDS libvpx_int_extract libvpx_asm_offsets "${PRESTO_PORT_DIR}/cmake/run_to_file.cmake"
    COMMENT "Extracting struct offsets (asm_${part}_offsets.asm)"
    VERBATIM)
  list(APPEND VPX_OFFSET_INCLUDES "${out}")
endforeach()

# --- vsyasm.targets: one vsyasm.exe call per YASM item ---
set(VPX_ASM_OBJECTS)
set(VPX_ASM_OBJ_DIR "${CMAKE_CURRENT_BINARY_DIR}/libvpx.dir/$<CONFIG>")   # $(IntDir) of libvpx
foreach(rel IN LISTS PRESTO_LIBVPX_YASM)
  set(asm "${PRESTO_SOURCE_DIR}/${rel}")
  get_filename_component(name "${asm}" NAME_WE)
  get_filename_component(asm_dir "${asm}" DIRECTORY)
  set(obj "${VPX_ASM_OBJ_DIR}/${name}.obj")
  presto_scan_includes(asm_includes "${asm}" "^[ \t]*%include[ \t]+\"([^\"]+)\""
    SEARCH "${VPX_DIR}" "${VPX_DIR}/build/opera/msvc")
  add_custom_command(OUTPUT "${obj}"
    COMMAND "${CMAKE_COMMAND}" -E make_directory "${VPX_ASM_OBJ_DIR}"
    COMMAND "${PRESTO_VSYASM}" -f x64 -X vc
            "-I${VPX_DIR}/." "-I${VPX_DIR}/build/opera/msvc/." "-I${VPX_GEN_DIR}/." "-I${asm_dir}/."
            -o "${obj}" "${asm}"
    MAIN_DEPENDENCY "${asm}"
    DEPENDS ${VPX_OFFSET_INCLUDES} ${asm_includes}
    COMMENT "Yasm ${asm}"
    VERBATIM)
  list(APPEND VPX_ASM_OBJECTS "${obj}")
endforeach()
