# CMake toolchain file for the PS3 PPU (ps3toolchain / PSL1GHT).
#
# The toolchain location comes from PS3DEV (cache variable or environment);
# nothing is hard-coded. See docs/toolchain.md.

set(CMAKE_SYSTEM_NAME Generic)
set(CMAKE_SYSTEM_PROCESSOR ppc64)

if(NOT PS3DEV)
    set(PS3DEV "$ENV{PS3DEV}")
endif()
if(NOT PS3DEV OR NOT EXISTS "${PS3DEV}/ppu/bin/ppu-gcc")
    message(FATAL_ERROR
        "PS3DEV must point to a ps3toolchain install containing ppu/bin/ppu-gcc "
        "(got '${PS3DEV}'). Set it in the environment or with -DPS3DEV=...")
endif()
set(PS3DEV "${PS3DEV}" CACHE PATH "ps3toolchain install (contains ppu/bin)")
# try_compile re-reads this file in a fresh project: forward PS3DEV to it.
list(APPEND CMAKE_TRY_COMPILE_PLATFORM_VARIABLES PS3DEV)

set(_ppu "${PS3DEV}/ppu/bin")
set(CMAKE_C_COMPILER   "${_ppu}/ppu-gcc")
set(CMAKE_CXX_COMPILER "${_ppu}/ppu-g++")
set(CMAKE_ASM_COMPILER "${_ppu}/ppu-gcc")
set(CMAKE_AR           "${_ppu}/ppu-ar"      CACHE FILEPATH "")
set(CMAKE_LINKER       "${_ppu}/ppu-ld"      CACHE FILEPATH "")
set(CMAKE_OBJCOPY      "${_ppu}/ppu-objcopy" CACHE FILEPATH "")
set(CMAKE_READELF      "${_ppu}/ppu-readelf" CACHE FILEPATH "")
# Fake-signed SELF wrapper (PSL1GHT tools): RPCS3 and HEN load modules only as SELFs.
set(LUNA_FSELF         "${PS3DEV}/bin/fself" CACHE FILEPATH "")

# Compiler checks build a static library: PRX linking is done by luna_add_prx.
set(CMAKE_TRY_COMPILE_TARGET_TYPE STATIC_LIBRARY)

set(CMAKE_FIND_ROOT_PATH "${PS3DEV}/ppu" "${PS3DEV}/psl1ght/ppu")
set(CMAKE_FIND_ROOT_PATH_MODE_PROGRAM NEVER)   # host tools (Python) stay findable
set(CMAKE_FIND_ROOT_PATH_MODE_LIBRARY ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_INCLUDE ONLY)

set(LUNA_PPU ON)
