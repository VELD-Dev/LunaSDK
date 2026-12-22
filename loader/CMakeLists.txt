add_subdirectory(bootstrap)

# Phase 4: LunaModLoader.sprx, the mod loader the bootstrap starts.
#
# Supported game versions are compiled in: tools/symbols/gamestable.py turns
# the symbol files into a table of check words (loader/core/detect.h).
set(LUNA_LOADER_SYMBOLS "${LUNA_BOOTSTRAP_SYMBOLS}"
    CACHE STRING "Symbol files the loader recognises (list; default: the bootstrap's)")
set(LUNA_USRDIR_FORMAT "/dev_hdd0/game/%s/USRDIR"
    CACHE STRING "The game's USRDIR (%s = title ID): mods/ and luna.log live there")

set(_gamestable "${PROJECT_SOURCE_DIR}/tools/symbols/gamestable.py")
set(_games "${CMAKE_CURRENT_BINARY_DIR}/games.gen.cpp")
add_custom_command(
    OUTPUT "${_games}"
    COMMAND ${LUNA_PYTHON} "${_gamestable}" -o "${_games}" ${LUNA_LOADER_SYMBOLS}
    DEPENDS "${_gamestable}" ${LUNA_LOADER_SYMBOLS}
    COMMENT "Generating the loader's game table"
    VERBATIM)

set(_core "${CMAKE_CURRENT_SOURCE_DIR}/core")
set(_hook "${CMAKE_CURRENT_SOURCE_DIR}/hook")
set(_api "${CMAKE_CURRENT_SOURCE_DIR}/api")
luna_add_prx(luna_loader NAME LunaModLoader OUTPUT_NAME LunaModLoader
    SOURCES ${_core}/loader.cpp ${_core}/text.cpp ${_core}/json.cpp ${_core}/version.cpp ${_core}/manifest.cpp
            ${_core}/order.cpp ${_core}/detect.cpp ${_core}/log.cpp ${_core}/lv2.cpp
            ${_core}/lv2_call.S ${_core}/rt.cpp "${_games}"
            ${_hook}/hook.cpp ${_hook}/hook_ppu.cpp ${_hook}/hook_entry.S ${_api}/api.cpp)
target_include_directories(luna_loader_objects PRIVATE "${_core}" "${_hook}" "${_api}"
                           "${PROJECT_SOURCE_DIR}/sdk/include")
target_compile_definitions(luna_loader_objects PRIVATE "LUNA_USRDIR_FORMAT=\"${LUNA_USRDIR_FORMAT}\"")
target_compile_options(luna_loader_objects PRIVATE
    $<$<COMPILE_LANGUAGE:CXX>:-Wall -Wextra -Werror -fno-threadsafe-statics>)
luna_stage(luna_loader "")

# luna_loader_install (not built by default): copies the loader into RPCS3
# next to each supported title's EBOOT and regenerates its patch (luna.py
# install-loader). LUNA_RPCS3 (LunaMod.cmake) overrides RPCS3's folder.
set(_install)
foreach(symbols IN LISTS LUNA_LOADER_SYMBOLS)
    get_filename_component(_stem "${symbols}" NAME_WLE)
    string(REGEX MATCH "^[A-Z0-9]+" _title "${_stem}")
    set(_rpcs3)
    if(LUNA_RPCS3)
        set(_rpcs3 --rpcs3 "${LUNA_RPCS3}")
    endif()
    list(APPEND _install COMMAND ${LUNA_PYTHON} "${PROJECT_SOURCE_DIR}/tools/luna/luna.py" -t ${_title}
         ${_rpcs3} --build "${CMAKE_BINARY_DIR}" install-loader)
endforeach()
add_custom_target(luna_loader_install ${_install} DEPENDS luna_loader luna_bootstrap luna_ui VERBATIM
                  COMMENT "Installing LunaModLoader.sprx into RPCS3")
