# A LunaSDK mod. Copy this folder anywhere, then change the four values below.
#
# Needs PS3DEV (the ps3toolchain install) and LUNA_SDK (the LunaSDK checkout).
# Either copy CMakeUserPresets.json.example to CMakeUserPresets.json and put
# both paths in it (CLion and Visual Studio then show a "ppu-local" preset),
# or set them in the environment and use the "ppu" preset. Inside the LunaSDK
# checkout (examples/<mod>/) LUNA_SDK is found on its own.
#   cmake --preset ppu-local && cmake --build --preset ppu-local
#   cmake --build --preset ppu-local --target menu_example_install    # into RPCS3
# The mod is staged in build/<preset>/USRDIR/mods/<guid>/ (docs/sdk.md).
cmake_minimum_required(VERSION 3.22)

set(LUNA_SDK "$ENV{LUNA_SDK}" CACHE PATH "LunaSDK checkout")
if(NOT LUNA_SDK)
    # A mod inside the checkout: the first parent folder holding the SDK.
    get_filename_component(_dir "${CMAKE_CURRENT_SOURCE_DIR}" DIRECTORY)
    while(_dir AND NOT EXISTS "${_dir}/sdk/cmake/LunaMod.cmake")
        get_filename_component(_up "${_dir}" DIRECTORY)
        if(_up STREQUAL _dir)
            set(_dir "")
        else()
            set(_dir "${_up}")
        endif()
    endwhile()
    if(_dir)
        set(LUNA_SDK "${_dir}" CACHE PATH "LunaSDK checkout" FORCE)
    endif()
endif()
if(NOT EXISTS "${LUNA_SDK}/sdk/cmake/LunaMod.cmake")
    message(FATAL_ERROR "LUNA_SDK must point to the LunaSDK checkout (got '${LUNA_SDK}'): "
                        "set it in CMakeUserPresets.json, the environment or with -DLUNA_SDK=...")
endif()
if(NOT CMAKE_TOOLCHAIN_FILE)
    set(CMAKE_TOOLCHAIN_FILE "${LUNA_SDK}/sdk/cmake/ps3-ppu.toolchain.cmake")
endif()

project(MenuExample LANGUAGES C CXX ASM)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

include("${LUNA_SDK}/sdk/cmake/LunaMod.cmake")

luna_add_mod(menu_example
    GUID luna.menu_example              # the same as in ReLunacy's export (menu/mod.json)
    VERSION 1.0.0
    NAME "Menu Example"
    DESCRIPTION "A main menu entry whose menu is filled and driven by C++."
    AUTHOR "LunaSDK"
    GAMES "NPUA80966:[01.20,01.20]"     # A Crack in Time 01.20
    UI menu                             # ReLunacy's export: mod.json and ui/
    SOURCES src/main.cpp)
