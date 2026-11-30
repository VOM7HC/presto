# CMAKE_USER_MAKE_RULES_OVERRIDE: start from empty toolchain flags. Every
# compile and link flag comes from the Flower Release configuration
# (cmake/flower_gcc.cmake), so CMake must not add its own defaults
# (-O3 -DNDEBUG for Release, -fPIC and -shared for shared libraries).
foreach(lang C CXX)
  set(CMAKE_${lang}_FLAGS_INIT "")
  set(CMAKE_${lang}_FLAGS_DEBUG_INIT "")
  set(CMAKE_${lang}_FLAGS_RELEASE_INIT "")
  set(CMAKE_${lang}_FLAGS_RELWITHDEBINFO_INIT "")
  set(CMAKE_${lang}_FLAGS_MINSIZEREL_INIT "")
  set(CMAKE_SHARED_LIBRARY_${lang}_FLAGS "")
  set(CMAKE_SHARED_LIBRARY_CREATE_${lang}_FLAGS "")
  set(CMAKE_SHARED_LIBRARY_LINK_${lang}_FLAGS "")
endforeach()
set(CMAKE_EXE_LINKER_FLAGS_INIT "")
set(CMAKE_SHARED_LINKER_FLAGS_INIT "")
