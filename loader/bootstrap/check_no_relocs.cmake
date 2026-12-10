# cmake -DREADELF=<ppu-readelf> -DOBJECT=<bootstrap.o> -P check_no_relocs.cmake
# The bootstrap runs from a cave at an unknown address: it must not need any
# relocation.
execute_process(COMMAND "${READELF}" -r "${OBJECT}" OUTPUT_VARIABLE out RESULT_VARIABLE rc)
if(NOT rc EQUAL 0)
    message(FATAL_ERROR "readelf failed on ${OBJECT}")
endif()
if(out MATCHES "Relocation section")
    message(FATAL_ERROR "bootstrap has relocations, it must be position-independent:\n${out}")
endif()
