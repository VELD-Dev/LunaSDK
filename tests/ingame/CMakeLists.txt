# In-game tests (built here, run by hand: see docs/procedures/).

# Phase 0: hello-world PRX. Installed as LunaModLoader.sprx, it is what the
# bootstrap loads (docs/procedures/phase0-hello-world.md).
luna_add_prx(luna_hello NAME LunaHello SOURCES hello/hello.c OUTPUT_NAME hello)

# The host tests read committed copies of this module's ELF (prxgen input)
# and SELF (unself input). Check they still match what the sources build;
# `cmake --build --preset ppu -t update-fixtures` refreshes them.
get_target_property(_hello_elf luna_hello LUNA_ELF_FILE)
get_target_property(_hello_sprx luna_hello LUNA_SPRX_FILE)
set(_fixtures "${PROJECT_SOURCE_DIR}/tests/host/fixtures")
add_test(NAME ppu.elf_fixture_up_to_date
         COMMAND "${CMAKE_COMMAND}" -E compare_files "${_hello_elf}" "${_fixtures}/hello.elf")
add_test(NAME ppu.sprx_fixture_up_to_date
         COMMAND "${CMAKE_COMMAND}" -E compare_files "${_hello_sprx}" "${_fixtures}/hello.sprx")
add_custom_target(update-fixtures
    COMMAND "${CMAKE_COMMAND}" -E copy "${_hello_elf}" "${_fixtures}/hello.elf"
    COMMAND "${CMAKE_COMMAND}" -E copy "${_hello_sprx}" "${_fixtures}/hello.sprx"
    DEPENDS luna_hello
    COMMENT "Updating tests/host/fixtures/hello.{elf,sprx}"
    VERBATIM)

# Phase 4: loader test mods (docs/procedures/phase4-loader.md), staged in
# <build>/USRDIR/mods/ next to the loader. Expected load order:
# zz-first (priority -1), mm-plugin (priority -5, but needs zz-first),
# aa-second (priority 0). broken-start fails in module_start, which also
# skips broken-dependent; broken-manifest has an invalid mod.json.
# (luna_add_mod is called directly: forwarding ranges through ${ARGN} breaks
# on their unbalanced brackets, see sdk/cmake/LunaMod.cmake.)
function(_luna_test_mod target id result)
    target_compile_definitions(${target}_objects PRIVATE "TEST_MOD_ID=\"${id}\"" TEST_MOD_RESULT=${result})
    target_include_directories(${target}_objects PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/loader")
endfunction()
set(_src loader/test_mod.c)
set(_game "NPUA80966:01.20")
luna_add_mod(luna_test_first GUID zz-first VERSION 1.0.0 GAMES ${_game} PRIORITY -1 SOURCES ${_src})
_luna_test_mod(luna_test_first zz-first 0)
luna_add_mod(luna_test_plugin GUID mm-plugin VERSION 1.0.0 GAMES ${_game} PRIORITY -5
             DEPENDS "zz-first:[1.0.0,2.0.0)" SOURCES ${_src})
_luna_test_mod(luna_test_plugin mm-plugin 0)
luna_add_mod(luna_test_second GUID aa-second VERSION 1.0.0 GAMES "NPUA80966:[01.00,)" "NPEA00453:(,01.20]"
             SOURCES ${_src})
_luna_test_mod(luna_test_second aa-second 0)
luna_add_mod(luna_test_broken_start GUID broken-start VERSION 1.0.0 GAMES ${_game} SOURCES ${_src})
_luna_test_mod(luna_test_broken_start broken-start -1)
luna_add_mod(luna_test_broken_dependent GUID broken-dependent VERSION 1.0.0 GAMES ${_game}
             DEPENDS broken-start SOURCES ${_src})
_luna_test_mod(luna_test_broken_dependent broken-dependent 0)
add_custom_target(luna_test_broken_manifest ALL
    COMMAND "${CMAKE_COMMAND}" -E make_directory "${LUNA_STAGE_DIR}/mods/broken-manifest"
    COMMAND "${CMAKE_COMMAND}" -E copy_if_different "${CMAKE_CURRENT_SOURCE_DIR}/loader/broken-manifest/mod.json"
            "${LUNA_STAGE_DIR}/mods/broken-manifest/"
    VERBATIM)

# Phase 5: hook test mods (docs/procedures/phase5-hooks.md). hook-a loads
# first (priority -2), hook-b after it (priority -1), both before the phase 4
# mods. Their hook priorities (0, 10) are separate from the load priority.
luna_add_mod(luna_test_hook_a GUID hook-a VERSION 1.0.0 GAMES ${_game} PRIORITY -2 SOURCES hooks/hook_a.c)
luna_add_mod(luna_test_hook_b GUID hook-b VERSION 1.0.0 GAMES ${_game} PRIORITY -1
             SOURCES hooks/hook_b.c "${PROJECT_SOURCE_DIR}/loader/core/lv2_call.S")

# Phase 6: build check of the C++ SDK (not an example mod: the example mod is
# written by hand from sdk/template). Title NPXX00000 does not exist, so the
# loader skips it if it is copied. Checks: the hook targets reach mod.json.
luna_add_mod(luna_sdk_smoke GUID sdk-smoke VERSION 1.0.0 GAMES NPXX00000 SOURCES sdk/smoke.cpp)
add_test(NAME ppu.sdk_smoke_hooks
         COMMAND ${LUNA_PYTHON} -c "import json,sys; h=json.load(open(sys.argv[1]))['hooks']; sys.exit(h != ['Class_SizeOf','GameStates_Request','GameStates_Update','Hero_Get','Level_StartGameplay'])"
                 "${LUNA_STAGE_DIR}/mods/sdk-smoke/mod.json")

# Menus: LUNA_UI_COMMAND, UI::Movie / Clip, and luna_add_mod(... UI). The
# "movies" of the fixture are text files; the mod is never loaded.
luna_add_mod(luna_sdk_smoke_ui GUID sdk.smoke_ui VERSION 1.0.0 GAMES NPXX00000 UI sdk/ui SOURCES sdk/smoke_ui.cpp)
add_test(NAME ppu.sdk_smoke_ui
         COMMAND ${LUNA_PYTHON} "${CMAKE_CURRENT_SOURCE_DIR}/sdk/check_ui.py"
                 "${LUNA_STAGE_DIR}/mods/sdk.smoke_ui")

# In-game check of the second Lua pass (docs/procedures/acit-lua-second-pass.md):
# a test fixture for the real title, logging Lua native results.
luna_add_mod(luna_test_lua_check GUID lua-check VERSION 1.0.0 GAMES ${_game} SOURCES sdk/lua_check.cpp)

# Luna::Unsafe build check: raw hooks by unknown descriptor and by address,
# traces; the manifest is unsafe with the EBOOT hash.
luna_add_mod(luna_sdk_smoke_unsafe GUID sdk-smoke-unsafe VERSION 1.0.0 GAMES NPXX00000 UNSAFE AUTHOR "Luna, Tests"
             EBOOT_SHA1 4bd056916d41d060ea784c9bfd6790af56c71ed3 SOURCES sdk/smoke_unsafe.cpp)
add_test(NAME ppu.sdk_smoke_unsafe_manifest
         COMMAND ${LUNA_PYTHON} -c "import json,sys; m=json.load(open(sys.argv[1])); sys.exit(not (m['author'] == 'Luna, Tests' and m['unsafe'] and m['eboot_sha1'] == '4bd056916d41d060ea784c9bfd6790af56c71ed3' and m['hooks'] == ['0x0021703C','0x00669840','sub_21D5DC','sub_4FB5C']))"
                 "${LUNA_STAGE_DIR}/mods/sdk-smoke-unsafe/mod.json")

# The mod template builds as an outside project (sdk/template).
add_test(NAME ppu.template_builds
         COMMAND "${CMAKE_COMMAND}" "-DSDK=${PROJECT_SOURCE_DIR}" "-DBIN=${CMAKE_CURRENT_BINARY_DIR}/template-build"
                 "-DPS3DEV=${PS3DEV}" "-DPYTHON=${LUNA_PYTHON}" -P "${CMAKE_CURRENT_SOURCE_DIR}/template_build.cmake")
