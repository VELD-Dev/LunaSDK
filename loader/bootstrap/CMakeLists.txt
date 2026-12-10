# One bootstrap blob and one RPCS3 patch per symbol file (i.e. per game).
#
# The loader lives next to the game's EBOOT, in its USRDIR (mods go in
# USRDIR/mods/), so the path differs per title: {TITLE_ID} in the pattern is
# replaced by each symbol file's title ID.

set(LUNA_LOADER_PATH_PATTERN "/dev_hdd0/game/{TITLE_ID}/USRDIR/LunaModLoader.sprx"
    CACHE STRING "Path the bootstrap loads the mod loader from ({TITLE_ID} is substituted)")
set(LUNA_BOOTSTRAP_SYMBOLS "${PROJECT_SOURCE_DIR}/symbols/acit/NPUA80966-01.20.yaml"
    CACHE STRING "Symbol files to generate a bootstrap patch for (list)")

set(_rpcs3patch "${PROJECT_SOURCE_DIR}/tools/rpcs3patch/rpcs3patch.py")
set(_outputs "")
set(_title_ids "")
foreach(symbols IN LISTS LUNA_BOOTSTRAP_SYMBOLS)
    # Symbol files are named <TITLE_ID>-<APP_VER>.yaml.
    get_filename_component(_stem "${symbols}" NAME_WLE)
    string(REGEX MATCH "^[A-Z0-9]+" _title_id "${_stem}")
    string(LENGTH "${_title_id}" _len)
    if(NOT _len EQUAL 9)
        message(FATAL_ERROR "${symbols}: name must start with a 9-character title ID")
    endif()
    if(_title_id IN_LIST _title_ids)
        message(FATAL_ERROR "${_title_id}: several symbol files share a title ID; "
                            "merging them into one patch file is not supported yet")
    endif()
    list(APPEND _title_ids "${_title_id}")
    string(REPLACE "{TITLE_ID}" "${_title_id}" _loader_path "${LUNA_LOADER_PATH_PATTERN}")

    set(_object luna_bootstrap_${_title_id})
    add_library(${_object} OBJECT bootstrap.S)
    target_compile_definitions(${_object} PRIVATE "LUNA_LOADER_PATH=\"${_loader_path}\"")

    set(_bin "${CMAKE_CURRENT_BINARY_DIR}/bootstrap-${_title_id}.bin")
    add_custom_command(
        OUTPUT "${_bin}"
        COMMAND "${CMAKE_COMMAND}" -DREADELF=${CMAKE_READELF}
                "-DOBJECT=$<TARGET_OBJECTS:${_object}>"
                -P "${CMAKE_CURRENT_SOURCE_DIR}/check_no_relocs.cmake"
        COMMAND "${CMAKE_OBJCOPY}" -O binary -j .text "$<TARGET_OBJECTS:${_object}>" "${_bin}"
        DEPENDS ${_object} $<TARGET_OBJECTS:${_object}>
        COMMENT "Extracting bootstrap-${_title_id}.bin"
        VERBATIM)

    # RPCS3 loads patches/<TITLE_ID>_patch.yml at boot (patch_engine::
    # append_title_patches); other names are ignored.
    set(_patch "${CMAKE_CURRENT_BINARY_DIR}/${_title_id}_patch.yml")
    add_custom_command(
        OUTPUT "${_patch}"
        COMMAND ${LUNA_PYTHON} "${_rpcs3patch}" bootstrap --bin "${_bin}"
                --symbols "${symbols}" --loader-path "${_loader_path}" --out "${_patch}"
        DEPENDS "${_bin}" "${symbols}" "${_rpcs3patch}"
        COMMENT "Generating RPCS3 patch ${_title_id}_patch.yml"
        VERBATIM)
    list(APPEND _outputs "${_bin}" "${_patch}")
endforeach()
add_custom_target(luna_bootstrap ALL DEPENDS ${_outputs})
