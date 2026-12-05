# CMAKE_USER_MAKE_RULES_OVERRIDE for the Windows ARM64 port.
#
# CMake's MSVC defaults (/DWIN32 /D_WINDOWS /EHsc /GR, /O2 /Ob2 /DNDEBUG, the
# default import library list and /INCREMENTAL:NO) do not match the legacy
# projects. Every target sets its own complete Release settings instead, so the
# initial flags only keep what is common to all legacy projects.
set(CMAKE_C_FLAGS_INIT "")
set(CMAKE_CXX_FLAGS_INIT "")
foreach(cfg DEBUG RELEASE MINSIZEREL RELWITHDEBINFO)
  set(CMAKE_C_FLAGS_${cfg}_INIT "")
  set(CMAKE_CXX_FLAGS_${cfg}_INIT "")
  foreach(kind EXE SHARED MODULE STATIC)
    set(CMAKE_${kind}_LINKER_FLAGS_${cfg}_INIT "")
  endforeach()
  # LinkIncremental=false, RandomizedBaseAddress and DataExecutionPrevention as
  # in the legacy Release projects. (The update checker does not set
  # LinkIncremental; it links with /LTCG and without /DEBUG, which is not
  # incremental either.)
  set(CMAKE_EXE_LINKER_FLAGS_${cfg}_INIT "/INCREMENTAL:NO /DYNAMICBASE /NXCOMPAT")
  set(CMAKE_SHARED_LINKER_FLAGS_${cfg}_INIT "/INCREMENTAL:NO /DYNAMICBASE /NXCOMPAT")
endforeach()
# No implicit import libraries: each target lists MSBuild's defaults
# (PRESTO_MSBUILD_DEFAULT_LIBS) where its legacy project expands
# %(AdditionalDependencies), so the library search order matches.
set(CMAKE_C_STANDARD_LIBRARIES_INIT "")
set(CMAKE_CXX_STANDARD_LIBRARIES_INIT "")
set(CMAKE_RC_FLAGS_INIT "")
