# CMAKE_USER_MAKE_RULES_OVERRIDE: start from empty compiler and linker flags.
# The legacy Release flags come from the Xcode build settings that
# scripts/xcode_settings.py ports (GCC_OPTIMIZATION_LEVEL, OTHER_CFLAGS,
# GCC_PREPROCESSOR_DEFINITIONS, ...). CMake's defaults (-O3 -DNDEBUG for
# Release) would add their own Xcode settings on top.
foreach(lang C CXX OBJC OBJCXX)
  set(CMAKE_${lang}_FLAGS_INIT "")
  foreach(cfg DEBUG RELEASE RELWITHDEBINFO MINSIZEREL)
    set(CMAKE_${lang}_FLAGS_${cfg}_INIT "")
  endforeach()
endforeach()
foreach(kind EXE SHARED MODULE STATIC)
  set(CMAKE_${kind}_LINKER_FLAGS_INIT "")
  foreach(cfg DEBUG RELEASE RELWITHDEBINFO MINSIZEREL)
    set(CMAKE_${kind}_LINKER_FLAGS_${cfg}_INIT "")
  endforeach()
endforeach()
# Platform/Darwin.cmake adds -Wl,-search_paths_first -Wl,-headerpad_max_install_names
# to executable links and -dynamiclib to library links. Xcode adds what the
# legacy settings ask for (-dynamiclib) by itself.
foreach(lang C CXX OBJC OBJCXX)
  set(CMAKE_${lang}_LINK_FLAGS "")
  set(CMAKE_SHARED_LIBRARY_CREATE_${lang}_FLAGS "")
  set(CMAKE_SHARED_MODULE_CREATE_${lang}_FLAGS "")
endforeach()
