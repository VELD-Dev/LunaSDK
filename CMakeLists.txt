cmake_minimum_required(VERSION 3.22)  # 3.22 = the ps3dev container's CMake
project(LunaSDK LANGUAGES C CXX ASM)
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# Two configurations (see CMakePresets.json):
#   host - host tools and their tests (no PS3 toolchain needed)
#   ppu  - PRX modules, bootstrap and in-game tests, with
#          sdk/cmake/ps3-ppu.toolchain.cmake
list(APPEND CMAKE_MODULE_PATH "${CMAKE_CURRENT_SOURCE_DIR}/sdk/cmake")
include(LunaPython)
enable_testing()

add_subdirectory(sdk)
add_subdirectory(tools)
add_subdirectory(tests/host)

if(LUNA_PPU)
    include(LunaPrx)
    include(LunaMod)
    add_subdirectory(loader)
    add_subdirectory(mods/luna.ui)
    add_subdirectory(tests/ingame)
endif()
