# In-game tests (built here, run by hand: see docs/procedures/).

# Phase 0: hello-world PRX, installed as the loader the bootstrap loads.
luna_add_prx(luna_hello NAME LunaHello SOURCES hello/hello.c OUTPUT_NAME LunaModLoader)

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
