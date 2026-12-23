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
#              GUID <guid>                    letters, digits, '_', '.', '-' (e.g. me.mymod)
#              VERSION <semver>               e.g. 1.4.2 or 2.0.0-beta.1
#              GAMES <TITLEID[:range]>...     e.g. "NPUA80966:[01.00,)"
#              SOURCES <sources...>
#              [NAME <display name>]          default: the guid
#              [DESCRIPTION <text>]
#              [AUTHOR <text>]                 several authors as "A, B"
#              [API <minimum loader API>]     default: LUNA_API_VERSION
#              [PRIORITY <integer>]           lower loads first; default 0
#              [UNSAFE]                       the mod uses Luna::Unsafe (luna/unsafe.h)
#              [EBOOT_SHA1 <sha1>]            UNSAFE: the EBOOT it is built against;
#                                             default: the one symbols/ file of its GAMES title
#              [DEPENDS <guid[:range]>...]    e.g. "me.lib:[1.0.0,2.0.0)"
#              [ICON <png file>]
#              [UI <folder>]                  menus exported by the ReLunacy UI editor (mod.json
#                                             with the same guid, and ui/): docs/sdk.md "Menus"
#              [FILES <extra files...>])      copied next to the module
#   Builds <guid>.sprx, writes its mod.json (docs/mod-manifest.md) and stages
#   both, with the icon, the ui/ folder and the extra files, in
#   <build>/USRDIR/mods/<guid>/.
#   Target <target>_install (not built by default) installs the staged mod
#   (luna_deploy installs every mod of the project: the IDE task's target)
#   into RPCS3 with tools/luna/luna.py install, for each GAMES title that has
#   a symbol file; LUNA_RPCS3 sets RPCS3's configuration folder (default:
#   luna.py's), LUNA_SDK_BUILD the SDK's PPU build folder (bootstrap blob).
#   The functions the mod declares with LUNA_CODE_HOOK_TARGET are added to
#   the staged mod.json as "hooks" after each build.
#   The loader checks the ranges; quote them in CMake.
#   An UNSAFE mod is compiled with LUNA_UNSAFE (luna/unsafe.h needs it), and
#   its mod.json names the EBOOT it was built against ("eboot_sha1"): the
#   loader loads it on that EBOOT only.

include_guard(GLOBAL)
include("${CMAKE_CURRENT_LIST_DIR}/LunaPrx.cmake")
include("${CMAKE_CURRENT_LIST_DIR}/LunaUi.cmake")

set(LUNA_STAGE_DIR "${CMAKE_BINARY_DIR}/USRDIR")

# Where `luna install` finds the bootstrap blob: this build when it is the
# SDK's own, else $LUNA_SDK_BUILD (the dev container's prebuilt SDK), else the
# SDK checkout's build/ppu-local.
if(CMAKE_PROJECT_NAME STREQUAL "LunaSDK")
    set(_luna_sdk_build_default "${CMAKE_BINARY_DIR}")
elseif(DEFINED ENV{LUNA_SDK_BUILD})
    set(_luna_sdk_build_default "$ENV{LUNA_SDK_BUILD}")
else()
    set(_luna_sdk_build_default "${LUNA_SDK_ROOT}/build/ppu-local")
endif()
set(LUNA_SDK_BUILD "${_luna_sdk_build_default}" CACHE PATH "LunaSDK PPU build folder (holds loader/bootstrap)")
# Empty: luna.py's default ($LUNA_RPCS3, then the usual folders).
set(LUNA_RPCS3 "" CACHE PATH "RPCS3 configuration folder for <mod>_install (empty: luna.py's default)")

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

# A JSON array of the strings in `list`, each matching `regex`. Ranges such as
# "[01.00,)" have unbalanced brackets, and CMake does not split a list at a
# ';' inside brackets ("foreach(IN LISTS)" would merge entries): split by hand.
function(_luna_json_array out list regex what)
    set(_array "[]")
    set(_i 0)
    set(_rest "${list}")
    while(NOT _rest STREQUAL "")
        string(FIND "${_rest}" ";" _at)
        if(_at EQUAL -1)
            set(_e "${_rest}")
            set(_rest "")
        else()
            string(SUBSTRING "${_rest}" 0 ${_at} _e)
            math(EXPR _at "${_at} + 1")
            string(SUBSTRING "${_rest}" ${_at} -1 _rest)
        endif()
        if(NOT _e MATCHES "${regex}")
            message(FATAL_ERROR "luna_add_mod: ${what} '${_e}' is not valid")
        endif()
        _luna_json_string(_v "${_e}")
        string(JSON _array SET "${_array}" ${_i} "${_v}")
        math(EXPR _i "${_i} + 1")
    endwhile()
    set(${out} "${_array}" PARENT_SCOPE)
endfunction()

function(luna_add_mod target)
    # PARSE_ARGV, not ${ARGN}: an unbalanced '[' in a range would swallow the
    # following keywords.
    cmake_parse_arguments(PARSE_ARGV 1 MOD "UNSAFE" "GUID;VERSION;NAME;DESCRIPTION;AUTHOR;API;PRIORITY;ICON;UI;EBOOT_SHA1"
                          "SOURCES;GAMES;DEPENDS;FILES")
    foreach(_required GUID VERSION GAMES SOURCES)
        if(NOT MOD_${_required})
            message(FATAL_ERROR "luna_add_mod(${target}): ${_required} is required")
        endif()
    endforeach()
    if(NOT MOD_GUID MATCHES "^[A-Za-z0-9_-][A-Za-z0-9_.-]*$")
        message(FATAL_ERROR "luna_add_mod(${target}): GUID '${MOD_GUID}' may use letters, digits, '_', '.' and '-' only")
    endif()
    if(NOT MOD_VERSION MATCHES "^(0|[1-9][0-9]*)\\.(0|[1-9][0-9]*)\\.(0|[1-9][0-9]*)(-[0-9A-Za-z.-]+)?(\\+[0-9A-Za-z.-]+)?$")
        message(FATAL_ERROR "luna_add_mod(${target}): VERSION '${MOD_VERSION}' is not semver (MAJOR.MINOR.PATCH)")
    endif()
    _luna_json_array(_games "${MOD_GAMES}" "^[A-Z][A-Z][A-Z][A-Z][0-9][0-9][0-9][0-9][0-9](:.+)?$"
                     "GAMES entry (TITLEID or TITLEID:range)")
    _luna_json_array(_deps "${MOD_DEPENDS}" "^[A-Za-z0-9_-][A-Za-z0-9_.-]*(:.+)?$"
                     "DEPENDS entry (guid or guid:range)")
    if(NOT MOD_NAME)
        set(MOD_NAME "${MOD_GUID}")
    endif()
    if(NOT DEFINED MOD_API)
        set(MOD_API ${LUNA_API_VERSION})
    endif()
    if(NOT DEFINED MOD_PRIORITY)
        set(MOD_PRIORITY 0)
    endif()

    # The PRX module name is at most 27 characters.
    string(SUBSTRING "${MOD_GUID}" 0 27 _module_name)
    # The SDK runtime (sdk/src/runtime.cpp: module_start, hooks, Luna::Log)
    # and the loader's text formatter and memcpy/memset, compiled into each mod.
    set(_runtime "${LUNA_SDK_ROOT}/sdk/src/runtime.cpp" "${LUNA_SDK_ROOT}/sdk/src/files.cpp"
                 "${LUNA_SDK_ROOT}/sdk/src/json.cpp" "${LUNA_SDK_ROOT}/sdk/src/config.cpp"
                 "${LUNA_SDK_ROOT}/sdk/src/reflect.cpp"
                 "${LUNA_SDK_ROOT}/loader/core/text.cpp"
                 "${LUNA_SDK_ROOT}/loader/core/rt.cpp")
    if(MOD_UNSAFE)
        list(APPEND _runtime "${LUNA_SDK_ROOT}/sdk/src/unsafe.cpp")   # Luna::Unsafe: dumps, traces
    endif()
    luna_add_prx(${target} NAME "${_module_name}" OUTPUT_NAME "${MOD_GUID}" SOURCES ${MOD_SOURCES} ${_runtime})
    target_include_directories(${target}_objects PRIVATE "${LUNA_SDK_ROOT}/sdk/include")
    set_source_files_properties(${_runtime} TARGET_DIRECTORY ${target}_objects PROPERTIES
                                INCLUDE_DIRECTORIES "${LUNA_SDK_ROOT}/loader/core")
    target_compile_options(${target}_objects PRIVATE $<$<COMPILE_LANGUAGE:CXX>:-fno-threadsafe-statics>)
    luna_stage(${target} "mods/${MOD_GUID}")

    # mod.json
    set(_json "{}")
    foreach(_key NAME DESCRIPTION AUTHOR GUID VERSION)
        if(DEFINED MOD_${_key})
            string(TOLOWER ${_key} _k)
            _luna_json_string(_v "${MOD_${_key}}")
            string(JSON _json SET "${_json}" ${_k} "${_v}")
        endif()
    endforeach()
    string(JSON _json SET "${_json}" api "${MOD_API}")
    string(JSON _json SET "${_json}" priority "${MOD_PRIORITY}")
    if(MOD_UNSAFE)
        string(JSON _json SET "${_json}" unsafe true)
        if(NOT MOD_EBOOT_SHA1)
            # The symbol file of the (single) targeted title: its eboot_sha1.
            list(LENGTH MOD_GAMES _n)
            list(GET MOD_GAMES 0 _game)
            string(SUBSTRING "${_game}" 0 9 _title)
            file(GLOB _symfiles "${LUNA_SDK_ROOT}/symbols/*/${_title}-*.yaml")
            list(LENGTH _symfiles _nsym)
            if(NOT _n EQUAL 1 OR NOT _nsym EQUAL 1)
                message(FATAL_ERROR "luna_add_mod(${target}): an UNSAFE mod targets one EBOOT: give EBOOT_SHA1, "
                                    "or a single GAMES title with a single symbols/ file")
            endif()
            file(STRINGS "${_symfiles}" _line REGEX "^eboot_sha1: *[0-9a-f]+")
            string(REGEX REPLACE "^eboot_sha1: *([0-9a-f]+).*" "\\1" MOD_EBOOT_SHA1 "${_line}")
        endif()
        if(NOT MOD_EBOOT_SHA1 MATCHES "^[0-9a-f]+$")
            message(FATAL_ERROR "luna_add_mod(${target}): EBOOT_SHA1 '${MOD_EBOOT_SHA1}' is not 40 lowercase hex digits")
        endif()
        string(LENGTH "${MOD_EBOOT_SHA1}" _len)
        if(NOT _len EQUAL 40)
            message(FATAL_ERROR "luna_add_mod(${target}): EBOOT_SHA1 '${MOD_EBOOT_SHA1}' is not 40 lowercase hex digits")
        endif()
        _luna_json_string(_v "${MOD_EBOOT_SHA1}")
        string(JSON _json SET "${_json}" eboot_sha1 "${_v}")
        target_compile_definitions(${target}_objects PRIVATE LUNA_UNSAFE=1)
    else()
        string(JSON _json SET "${_json}" unsafe false)
    endif()
    string(JSON _json SET "${_json}" games "${_games}")
    if(MOD_DEPENDS)
        string(JSON _json SET "${_json}" dependencies "${_deps}")
    endif()
    _luna_json_string(_v "${MOD_GUID}.sprx")
    string(JSON _json SET "${_json}" module "${_v}")
    set(_extra ${MOD_FILES})
    if(MOD_ICON)
        get_filename_component(_icon_name "${MOD_ICON}" NAME)
        _luna_json_string(_v "${_icon_name}")
        string(JSON _json SET "${_json}" icon "${_v}")
        list(APPEND _extra "${MOD_ICON}")
    endif()

    if(MOD_UI)
        get_filename_component(_ui_folder "${MOD_UI}" ABSOLUTE)
        luna_read_ui(_v "${_ui_folder}" "${MOD_GUID}")
        string(JSON _json SET "${_json}" ui "${_v}")
        # A new export changes the manifest: configure again.
        set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${_ui_folder}/mod.json")
    endif()

    set(_manifest "${CMAKE_CURRENT_BINARY_DIR}/${MOD_GUID}.mod.json")
    file(WRITE "${_manifest}.tmp" "${_json}\n")
    file(COPY_FILE "${_manifest}.tmp" "${_manifest}" ONLY_IF_DIFFERENT)
    set(_dir "${LUNA_STAGE_DIR}/mods/${MOD_GUID}")
    set(_copies COMMAND "${CMAKE_COMMAND}" -E copy_if_different "${_manifest}" "${_dir}/mod.json")
    foreach(_f IN LISTS _extra)
        get_filename_component(_f "${_f}" ABSOLUTE)
        list(APPEND _copies COMMAND "${CMAKE_COMMAND}" -E copy_if_different "${_f}" "${_dir}/")
    endforeach()
    if(MOD_UI)
        list(APPEND _copies COMMAND "${CMAKE_COMMAND}" "-DUI_FROM=${_ui_folder}" "-DUI_TO=${_dir}"
                                    -P "${LUNA_SDK_ROOT}/sdk/cmake/LunaUi.cmake")
    endif()
    # The code hook targets declared with LUNA_CODE_HOOK_TARGET go into the
    # staged mod.json ("hooks"), read by `luna sync` (docs/hooks.md).
    get_target_property(_elf ${target} LUNA_ELF_FILE)
    add_custom_command(TARGET ${target} POST_BUILD
        COMMAND "${CMAKE_COMMAND}" -E make_directory "${_dir}"
        ${_copies}
        COMMAND ${LUNA_PYTHON} "${LUNA_SDK_ROOT}/tools/luna/luna.py" hooks-from-elf
                --elf "${_elf}" --manifest "${_dir}/mod.json"
        VERBATIM)

    set(_install)
    set(_rpcs3)
    if(LUNA_RPCS3)
        set(_rpcs3 --rpcs3 "${LUNA_RPCS3}")
    endif()
    # Titles by regex: a range like [01.00,) keeps CMake from splitting the list.
    string(REGEX MATCHALL "[A-Z][A-Z][A-Z][A-Z][0-9][0-9][0-9][0-9][0-9]" _titles "${MOD_GAMES}")
    list(REMOVE_DUPLICATES _titles)
    foreach(_title IN LISTS _titles)
        file(GLOB _symfiles "${LUNA_SDK_ROOT}/symbols/*/${_title}-*.yaml")
        if(_symfiles)
            list(APPEND _install COMMAND ${LUNA_PYTHON} "${LUNA_SDK_ROOT}/tools/luna/luna.py" -t ${_title}
                 ${_rpcs3} --build "${LUNA_SDK_BUILD}" install "${_dir}")
        endif()
    endforeach()
    if(_install)
        add_custom_target(${target}_install ${_install} DEPENDS ${target} VERBATIM
                          COMMENT "Installing ${MOD_GUID} into RPCS3")
        # luna_deploy: every mod of the project, one name for IDE tasks.
        if(NOT TARGET luna_deploy)
            add_custom_target(luna_deploy COMMENT "Mods installed into RPCS3; restart the game")
        endif()
        add_dependencies(luna_deploy ${target}_install)
    endif()
endfunction()
