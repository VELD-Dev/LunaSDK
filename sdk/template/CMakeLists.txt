# A LunaSDK mod. Copy this folder anywhere, then change the four values below.
#
# Configure with PS3DEV (the ps3toolchain install) and LUNA_SDK (the LunaSDK
# checkout) set, in the environment or with -D: CMakePresets.json does it
# from the environment, so CLion's "ppu" profile works once they are set.
#   cmake --preset ppu && cmake --build --preset ppu
#   cmake --build --preset ppu --target my_mod_install    # into RPCS3
# The mod is staged in build/ppu/USRDIR/mods/<guid>/ (docs/sdk.md).
cmake_minimum_required(VERSION 3.22)

set(LUNA_SDK "$ENV{LUNA_SDK}" CACHE PATH "LunaSDK checkout")
if(NOT EXISTS "${LUNA_SDK}/sdk/cmake/LunaMod.cmake")
    message(FATAL_ERROR "LUNA_SDK must point to the LunaSDK checkout (got '${LUNA_SDK}')")
endif()
if(NOT CMAKE_TOOLCHAIN_FILE)
    set(CMAKE_TOOLCHAIN_FILE "${LUNA_SDK}/sdk/cmake/ps3-ppu.toolchain.cmake")
endif()

project(MyMod LANGUAGES C CXX ASM)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

include("${LUNA_SDK}/sdk/cmake/LunaMod.cmake")

luna_add_mod(my_mod
    GUID me.mymod                       # unique: letters, digits, '_', '.', '-'
    VERSION 1.0.0
    NAME "My mod"
    DESCRIPTION "What it does."
    GAMES "NPUA80966:[01.20,01.20]"     # A Crack in Time 01.20
    SOURCES src/main.cpp)
