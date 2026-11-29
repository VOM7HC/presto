# libvpx for the browser DLL: the C library, the x64 Yasm objects and the
# assembly offset tables they include. Ported from
# platforms/media_backends/libvpx/build/opera/msvc2010/{libvpx,libvpx_asm_offsets,libvpx_int_extract}.vcxproj
# (Release|x64). Paths are relative to platforms/media_backends/libvpx.

set(VPX_DIR "${PRESTO_SOURCE_DIR}/platforms/media_backends/libvpx")
set(VPX_GEN_DIR "${CMAKE_CURRENT_BINARY_DIR}/libvpx_asm")   # legacy: msvc2010/$(Configuration)/x64

# libvpx.vcxproj ClCompile items built for x64, in project order.
set(VPX_C_SOURCES
  vp8/common/alloccommon.c
  vp8/common/blockd.c
  vp8/common/context.c
  vp8/common/debugmodes.c
  vp8/common/dequantize.c
  vp8/common/entropy.c
  vp8/common/entropymode.c
  vp8/common/entropymv.c
  vp8/common/extend.c
  vp8/common/filter.c
  vp8/common/findnearmv.c
  vp8/common/generic/systemdependent.c
  vp8/common/idctllm.c
  vp8/common/idct_blk.c
  vp8/common/loopfilter.c
  vp8/common/loopfilter_filters.c
  vp8/common/mbpitch.c
  vp8/common/mfqe.c
  vp8/common/modecont.c
  vp8/common/postproc.c
  vp8/common/quant_common.c
  vp8/common/reconinter.c
  vp8/common/reconintra.c
  vp8/common/reconintra4x4.c
  vp8/common/rtcd.c
  vp8/common/sad_c.c
  vp8/common/setupintrarecon.c
  vp8/common/swapyv12buffer.c
  vp8/common/textblit.c
  vp8/common/treecoder.c
  vp8/common/variance_c.c
  vp8/common/x86/filter_x86.c
  vp8/common/x86/idct_blk_mmx.c
  vp8/common/x86/idct_blk_sse2.c
  vp8/common/x86/loopfilter_x86.c
  vp8/common/x86/postproc_x86.c
  vp8/common/x86/recon_wrapper_sse2.c
  vp8/common/x86/variance_mmx.c
  vp8/common/x86/variance_sse2.c
  vp8/common/x86/variance_ssse3.c
  vp8/common/x86/vp8_asm_stubs.c
  vp8/decoder/dboolhuff.c
  vp8/decoder/decodemv.c
  vp8/decoder/decodframe.c
  vp8/decoder/detokenize.c
  vp8/decoder/onyxd_if.c
  vp8/decoder/threading.c
  vp8/encoder/bitstream.c
  vp8/encoder/boolhuff.c
  vp8/encoder/dct.c
  vp8/encoder/denoising.c
  vp8/encoder/encodeframe.c
  vp8/encoder/encodeintra.c
  vp8/encoder/encodemb.c
  vp8/encoder/encodemv.c
  vp8/encoder/ethreading.c
  vp8/encoder/firstpass.c
  vp8/encoder/lookahead.c
  vp8/encoder/mcomp.c
  vp8/encoder/modecosts.c
  vp8/encoder/onyx_if.c
  vp8/encoder/pickinter.c
  vp8/encoder/picklpf.c
  vp8/encoder/psnr.c
  vp8/encoder/quantize.c
  vp8/encoder/ratectrl.c
  vp8/encoder/rdopt.c
  vp8/encoder/segmentation.c
  vp8/encoder/ssim.c
  vp8/encoder/temporal_filter.c
  vp8/encoder/tokenize.c
  vp8/encoder/treewriter.c
  vp8/encoder/x86/vp8_enc_stubs_mmx.c
  vp8/encoder/x86/vp8_enc_stubs_sse2.c
  vp8/vp8_cx_iface.c
  vp8/vp8_dx_iface.c
  vpx/src/vpx_codec.c
  vpx/src/vpx_decoder.c
  vpx/src/vpx_encoder.c
  vpx/src/vpx_image.c
  vpx_mem/vpx_mem.c
  vpx_ports/x86_cpuid.c
  vpx_scale/generic/gen_scalers.c
  vpx_scale/generic/vpxscale.c
  vpx_scale/generic/yv12config.c
  vpx_scale/generic/yv12extend.c
  build/opera/msvc/vpx_config.c
)

# libvpx.vcxproj YASM items built for x64, in project order.
set(VPX_ASM_SOURCES
  vp8/common/x86/dequantize_mmx.asm
  vp8/common/x86/idctllm_mmx.asm
  vp8/common/x86/idctllm_sse2.asm
  vp8/common/x86/iwalsh_mmx.asm
  vp8/common/x86/iwalsh_sse2.asm
  vp8/common/x86/loopfilter_block_sse2.asm
  vp8/common/x86/loopfilter_mmx.asm
  vp8/common/x86/loopfilter_sse2.asm
  vp8/common/x86/mfqe_sse2.asm
  vp8/common/x86/postproc_mmx.asm
  vp8/common/x86/postproc_sse2.asm
  vp8/common/x86/recon_mmx.asm
  vp8/common/x86/recon_sse2.asm
  vp8/common/x86/sad_mmx.asm
  vp8/common/x86/sad_sse2.asm
  vp8/common/x86/sad_sse3.asm
  vp8/common/x86/sad_sse4.asm
  vp8/common/x86/sad_ssse3.asm
  vp8/common/x86/subpixel_mmx.asm
  vp8/common/x86/subpixel_sse2.asm
  vp8/common/x86/subpixel_ssse3.asm
  vp8/common/x86/variance_impl_mmx.asm
  vp8/common/x86/variance_impl_sse2.asm
  vp8/common/x86/variance_impl_ssse3.asm
  vp8/encoder/x86/dct_mmx.asm
  vp8/encoder/x86/dct_sse2.asm
  vp8/encoder/x86/encodeopt.asm
  vp8/encoder/x86/fwalsh_sse2.asm
  vp8/encoder/x86/quantize_mmx.asm
  vp8/encoder/x86/quantize_sse2.asm
  vp8/encoder/x86/quantize_sse4.asm
  vp8/encoder/x86/quantize_ssse3.asm
  vp8/encoder/x86/ssim_opt.asm
  vp8/encoder/x86/subtract_mmx.asm
  vp8/encoder/x86/subtract_sse2.asm
  vp8/encoder/x86/temporal_filter_apply_sse2.asm
  vpx_ports/emms.asm
)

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
foreach(asm IN LISTS VPX_ASM_SOURCES)
  get_filename_component(name "${asm}" NAME_WE)
  get_filename_component(asm_dir "${VPX_DIR}/${asm}" DIRECTORY)
  set(obj "${VPX_ASM_OBJ_DIR}/${name}.obj")
  presto_scan_includes(asm_includes "${VPX_DIR}/${asm}" "^[ \t]*%include[ \t]+\"([^\"]+)\""
    SEARCH "${VPX_DIR}" "${VPX_DIR}/build/opera/msvc")
  add_custom_command(OUTPUT "${obj}"
    COMMAND "${CMAKE_COMMAND}" -E make_directory "${VPX_ASM_OBJ_DIR}"
    COMMAND "${PRESTO_VSYASM}" -f x64 -X vc
            "-I${VPX_DIR}/." "-I${VPX_DIR}/build/opera/msvc/." "-I${VPX_GEN_DIR}/." "-I${asm_dir}/."
            -o "${obj}" "${VPX_DIR}/${asm}"
    MAIN_DEPENDENCY "${VPX_DIR}/${asm}"
    DEPENDS ${VPX_OFFSET_INCLUDES} ${asm_includes}
    COMMENT "Yasm ${asm}"
    VERBATIM)
  list(APPEND VPX_ASM_OBJECTS "${obj}")
endforeach()

# --- libvpx.vcxproj ---
list(TRANSFORM VPX_C_SOURCES PREPEND "${VPX_DIR}/")
add_library(libvpx STATIC ${VPX_C_SOURCES} ${VPX_ASM_OBJECTS})
set_source_files_properties(${VPX_ASM_OBJECTS} PROPERTIES EXTERNAL_OBJECT TRUE GENERATED TRUE)
target_include_directories(libvpx PRIVATE
  "${VPX_DIR}/build/opera/msvc" "${VPX_DIR}" "${VPX_DIR}/vp8/common" "${VPX_DIR}/vp8/decoder")
target_compile_definitions(libvpx PRIVATE WIN32 NDEBUG _CRT_SECURE_NO_WARNINGS HAVE_CONFIG_H=vpx_config.h _UNICODE UNICODE)
target_compile_options(libvpx PRIVATE /W0 /O2 ${PRESTO_MSBUILD_CL_DEFAULTS} /GS /Zc:wchar_t /EHsc)
set_target_properties(libvpx PROPERTIES
  MSVC_RUNTIME_LIBRARY MultiThreaded
  MSVC_DEBUG_INFORMATION_FORMAT "")
add_dependencies(libvpx libvpx_int_extract presto_sources)
