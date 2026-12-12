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
function(_luna_test_mod target id result)
    luna_add_mod(${target} ID ${id} VERSION 1.0.0 SOURCES loader/test_mod.c ${ARGN})
    target_compile_definitions(${target}_objects PRIVATE "TEST_MOD_ID=\"${id}\"" TEST_MOD_RESULT=${result})
    target_include_directories(${target}_objects PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/loader")
endfunction()
_luna_test_mod(luna_test_first zz-first 0 PRIORITY -1)
_luna_test_mod(luna_test_plugin mm-plugin 0 PRIORITY -5 DEPENDS zz-first=1.0)
_luna_test_mod(luna_test_second aa-second 0)
_luna_test_mod(luna_test_broken_start broken-start -1)
_luna_test_mod(luna_test_broken_dependent broken-dependent 0 DEPENDS broken-start=1.0)
add_custom_target(luna_test_broken_manifest ALL
    COMMAND "${CMAKE_COMMAND}" -E make_directory "${LUNA_STAGE_DIR}/mods/broken-manifest"
    COMMAND "${CMAKE_COMMAND}" -E copy_if_different "${CMAKE_CURRENT_SOURCE_DIR}/loader/broken-manifest/mod.json"
            "${LUNA_STAGE_DIR}/mods/broken-manifest/"
    VERBATIM)
