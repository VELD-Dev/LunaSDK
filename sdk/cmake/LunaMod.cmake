# Staging and mods.
#
# Everything the game needs lands in <build>/USRDIR/, laid out like the
# game's USRDIR (docs/mod-manifest.md): copy its contents into
# /dev_hdd0/game/<TITLE_ID>/USRDIR/ to install.
#
# luna_stage(<prx target> <subdirectory>)
#   Copies the target's .sprx to <build>/USRDIR/<subdirectory>/ after a build.
#
# luna_add_mod(<target>
#              ID <mod id>                    letters, digits, '_', '.', '-'
#              VERSION <x.y.z>
#              SOURCES <sources...>
#              [NAME <display name>]          default: the id
#              [GAMES <game or TITLEID-APPVER>...]   default: acit
#              [API <minimum loader API>]     default: LUNA_API_VERSION
#              [PRIORITY <integer>]           lower loads first; default 0
#              [DEPENDS <id>=<min version>...]
#              [ICON <png file>]
#              [FILES <extra files...>])      copied next to the module
#   Builds <id>.sprx, writes its mod.json and stages both, with the icon and
#   the extra files, in <build>/USRDIR/mods/<id>/.

include_guard(GLOBAL)
include("${CMAKE_CURRENT_LIST_DIR}/LunaPrx.cmake")

set(LUNA_STAGE_DIR "${CMAKE_BINARY_DIR}/USRDIR")

# The API version mods are built against (sdk/include/luna/version.h).
file(STRINGS "${LUNA_SDK_ROOT}/sdk/include/luna/version.h" _luna_api_line
     REGEX "^#define LUNA_API_VERSION [0-9]+$")
string(REGEX REPLACE ".* " "" LUNA_API_VERSION "${_luna_api_line}")

function(luna_stage target subdir)
    get_target_property(_sprx ${target} LUNA_SPRX_FILE)
    set(_dir "${LUNA_STAGE_DIR}/${subdir}")
    add_custom_command(TARGET ${target} POST_BUILD
        COMMAND "${CMAKE_COMMAND}" -E make_directory "${_dir}"
        COMMAND "${CMAKE_COMMAND}" -E copy_if_different "${_sprx}" "${_dir}/"
        VERBATIM)
endfunction()

function(_luna_json_string out value)
    string(REPLACE "\\" "\\\\" value "${value}")
    string(REPLACE "\"" "\\\"" value "${value}")
    set(${out} "\"${value}\"" PARENT_SCOPE)
endfunction()

function(luna_add_mod target)
    cmake_parse_arguments(MOD "" "ID;VERSION;NAME;API;PRIORITY;ICON" "SOURCES;GAMES;DEPENDS;FILES" ${ARGN})
    foreach(_required ID VERSION SOURCES)
        if(NOT MOD_${_required})
            message(FATAL_ERROR "luna_add_mod(${target}): ${_required} is required")
        endif()
    endforeach()
    if(NOT MOD_ID MATCHES "^[A-Za-z0-9_-][A-Za-z0-9_.-]*$")
        message(FATAL_ERROR "luna_add_mod(${target}): ID '${MOD_ID}' may use letters, digits, '_', '.' and '-' only")
    endif()
    if(NOT MOD_VERSION MATCHES "^[0-9]+(\\.[0-9]+)?(\\.[0-9]+)?(\\.[0-9]+)?$")
        message(FATAL_ERROR "luna_add_mod(${target}): VERSION '${MOD_VERSION}' must be numbers separated by dots")
    endif()
    if(NOT MOD_NAME)
        set(MOD_NAME "${MOD_ID}")
    endif()
    if(NOT MOD_GAMES)
        set(MOD_GAMES acit)
    endif()
    if(NOT DEFINED MOD_API)
        set(MOD_API ${LUNA_API_VERSION})
    endif()
    if(NOT DEFINED MOD_PRIORITY)
        set(MOD_PRIORITY 0)
    endif()

    # The PRX module name is at most 27 characters.
    string(SUBSTRING "${MOD_ID}" 0 27 _module_name)
    luna_add_prx(${target} NAME "${_module_name}" OUTPUT_NAME "${MOD_ID}" SOURCES ${MOD_SOURCES})
    target_include_directories(${target}_objects PRIVATE "${LUNA_SDK_ROOT}/sdk/include")
    luna_stage(${target} "mods/${MOD_ID}")

    # mod.json
    set(_json "{}")
    foreach(_key ID NAME VERSION)
        string(TOLOWER ${_key} _k)
        _luna_json_string(_v "${MOD_${_key}}")
        string(JSON _json SET "${_json}" ${_k} "${_v}")
    endforeach()
    string(JSON _json SET "${_json}" api "${MOD_API}")
    set(_games "[]")
    set(_i 0)
    foreach(_g IN LISTS MOD_GAMES)
        _luna_json_string(_v "${_g}")
        string(JSON _games SET "${_games}" ${_i} "${_v}")
        math(EXPR _i "${_i} + 1")
    endforeach()
    string(JSON _json SET "${_json}" games "${_games}")
    string(JSON _json SET "${_json}" priority "${MOD_PRIORITY}")
    if(MOD_DEPENDS)
        set(_deps "{}")
        foreach(_d IN LISTS MOD_DEPENDS)
            if(NOT _d MATCHES "^([A-Za-z0-9_.-]+)=([0-9.]+)$")
                message(FATAL_ERROR "luna_add_mod(${target}): DEPENDS '${_d}' must be <id>=<min version>")
            endif()
            _luna_json_string(_v "${CMAKE_MATCH_2}")
            string(JSON _deps SET "${_deps}" "${CMAKE_MATCH_1}" "${_v}")
        endforeach()
        string(JSON _json SET "${_json}" dependencies "${_deps}")
    endif()
    _luna_json_string(_v "${MOD_ID}.sprx")
    string(JSON _json SET "${_json}" module "${_v}")
    set(_extra ${MOD_FILES})
    if(MOD_ICON)
        get_filename_component(_icon_name "${MOD_ICON}" NAME)
        _luna_json_string(_v "${_icon_name}")
        string(JSON _json SET "${_json}" icon "${_v}")
        list(APPEND _extra "${MOD_ICON}")
    endif()

    set(_manifest "${CMAKE_CURRENT_BINARY_DIR}/${MOD_ID}.mod.json")
    file(WRITE "${_manifest}.tmp" "${_json}\n")
    file(COPY_FILE "${_manifest}.tmp" "${_manifest}" ONLY_IF_DIFFERENT)
    set(_dir "${LUNA_STAGE_DIR}/mods/${MOD_ID}")
    set(_copies COMMAND "${CMAKE_COMMAND}" -E copy_if_different "${_manifest}" "${_dir}/mod.json")
    foreach(_f IN LISTS _extra)
        get_filename_component(_f "${_f}" ABSOLUTE)
        list(APPEND _copies COMMAND "${CMAKE_COMMAND}" -E copy_if_different "${_f}" "${_dir}/")
    endforeach()
    add_custom_command(TARGET ${target} POST_BUILD
        COMMAND "${CMAKE_COMMAND}" -E make_directory "${_dir}"
        ${_copies}
        VERBATIM)
endfunction()
