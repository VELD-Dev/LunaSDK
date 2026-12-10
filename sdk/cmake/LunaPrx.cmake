# luna_add_prx(<target>
#              NAME <module name, max 27 characters>
#              SOURCES <c/c++/asm sources...>
#              [OUTPUT_NAME <file name without extension>])
#
# Builds <OUTPUT_NAME or target>.sprx in the current binary directory:
#   1. compiles the sources plus sdk/prx/prx_module.S (module info, exports);
#   2. links them with ppu-ld and sdk/prx/prx.ld, keeping relocations
#      -> <name>.elf;
#   3. converts the result with tools/prx/prxgen.py -> <name>.prx;
#   4. wraps it as a fake-signed SELF with fself -> <name>.sprx (RPCS3 rejects
#      a plain PRX: docs/prx-format.md), then checks with tools/prx/unself.py
#      that RPCS3 would extract exactly <name>.prx from it.
# Target properties LUNA_ELF_FILE, LUNA_PRX_FILE and LUNA_SPRX_FILE give the
# paths. PPU configuration only.

include_guard(GLOBAL)
include("${CMAKE_CURRENT_LIST_DIR}/LunaPython.cmake")

get_filename_component(LUNA_SDK_ROOT "${CMAKE_CURRENT_LIST_DIR}/../.." ABSOLUTE)
set(LUNA_PRX_LINKER_SCRIPT "${LUNA_SDK_ROOT}/sdk/prx/prx.ld")
set(LUNA_PRX_MODULE_SOURCE "${LUNA_SDK_ROOT}/sdk/prx/prx_module.S")
set(LUNA_PRXGEN "${LUNA_SDK_ROOT}/tools/prx/prxgen.py")
set(LUNA_UNSELF "${LUNA_SDK_ROOT}/tools/prx/unself.py")

# Code generation every PRX needs: position-independent, freestanding, no
# unwind tables (prx.ld discards .eh_frame).
set(LUNA_PRX_COMPILE_OPTIONS
    -O2 -fPIC -ffreestanding -fno-asynchronous-unwind-tables -fno-exceptions
    -ffunction-sections -fdata-sections -mcpu=cell)

function(luna_add_prx target)
    cmake_parse_arguments(PRX "" "NAME;OUTPUT_NAME" "SOURCES" ${ARGN})
    if(NOT LUNA_PPU)
        message(FATAL_ERROR "luna_add_prx needs the PPU toolchain (preset 'ppu')")
    endif()
    if(NOT PRX_NAME OR NOT PRX_SOURCES)
        message(FATAL_ERROR "luna_add_prx(${target}): NAME and SOURCES are required")
    endif()
    string(LENGTH "${PRX_NAME}" _len)
    if(_len GREATER 27)
        message(FATAL_ERROR "luna_add_prx(${target}): NAME '${PRX_NAME}' exceeds 27 characters")
    endif()
    if(NOT PRX_OUTPUT_NAME)
        set(PRX_OUTPUT_NAME "${target}")
    endif()

    set(_objects "${target}_objects")
    add_library(${_objects} OBJECT ${PRX_SOURCES} "${LUNA_PRX_MODULE_SOURCE}")
    target_compile_options(${_objects} PRIVATE
        $<$<COMPILE_LANGUAGE:C,CXX>:${LUNA_PRX_COMPILE_OPTIONS}>
        $<$<COMPILE_LANGUAGE:CXX>:-fno-rtti>)
    target_compile_definitions(${_objects} PRIVATE "LUNA_PRX_NAME=\"${PRX_NAME}\"")

    set(_elf "${CMAKE_CURRENT_BINARY_DIR}/${PRX_OUTPUT_NAME}.elf")
    set(_prx "${CMAKE_CURRENT_BINARY_DIR}/${PRX_OUTPUT_NAME}.prx")
    set(_sprx "${CMAKE_CURRENT_BINARY_DIR}/${PRX_OUTPUT_NAME}.sprx")
    add_custom_command(
        OUTPUT "${_elf}"
        COMMAND "${CMAKE_LINKER}" -q --no-relax -z max-page-size=0x100
                -T "${LUNA_PRX_LINKER_SCRIPT}" -o "${_elf}" $<TARGET_OBJECTS:${_objects}>
        DEPENDS ${_objects} $<TARGET_OBJECTS:${_objects}> "${LUNA_PRX_LINKER_SCRIPT}"
        COMMAND_EXPAND_LISTS
        COMMENT "Linking PRX ELF ${PRX_OUTPUT_NAME}.elf"
        VERBATIM)
    add_custom_command(
        OUTPUT "${_prx}"
        COMMAND ${LUNA_PYTHON} "${LUNA_PRXGEN}" "${_elf}" "${_prx}"
        DEPENDS "${_elf}" "${LUNA_PRXGEN}"
        COMMENT "Generating PRX ${PRX_OUTPUT_NAME}.prx"
        VERBATIM)
    add_custom_command(
        OUTPUT "${_sprx}"
        COMMAND "${LUNA_FSELF}" "${_prx}" "${_sprx}"
        COMMAND ${LUNA_PYTHON} "${LUNA_UNSELF}" "${_sprx}" "${_prx}"
        DEPENDS "${_prx}" "${LUNA_UNSELF}"
        COMMENT "Wrapping ${PRX_OUTPUT_NAME}.sprx (fake-signed SELF)"
        VERBATIM)
    add_custom_target(${target} ALL DEPENDS "${_sprx}")
    set_target_properties(${target} PROPERTIES
        LUNA_ELF_FILE "${_elf}" LUNA_PRX_FILE "${_prx}" LUNA_SPRX_FILE "${_sprx}")
endfunction()
