# Finds a Python 3 interpreter with PyYAML for the LunaSDK tools.
# Result: LUNA_PYTHON, a command (possibly several words, e.g. when the host's
# Python is reached from a distrobox through distrobox-host-exec).

include_guard(GLOBAL)

if(NOT LUNA_PYTHON)
    find_package(Python3 3.9 COMPONENTS Interpreter)
    set(_luna_python "")
    if(Python3_FOUND)
        execute_process(COMMAND "${Python3_EXECUTABLE}" -c "import yaml"
                        RESULT_VARIABLE _yaml OUTPUT_QUIET ERROR_QUIET)
        if(_yaml EQUAL 0)
            set(_luna_python "${Python3_EXECUTABLE}")
        endif()
    endif()
    if(NOT _luna_python)
        find_program(LUNA_DISTROBOX_HOST_EXEC distrobox-host-exec)
        if(LUNA_DISTROBOX_HOST_EXEC)
            execute_process(COMMAND "${LUNA_DISTROBOX_HOST_EXEC}" python3 -c "import yaml"
                            RESULT_VARIABLE _yaml OUTPUT_QUIET ERROR_QUIET)
            if(_yaml EQUAL 0)
                set(_luna_python "${LUNA_DISTROBOX_HOST_EXEC};python3")
            endif()
        endif()
    endif()
    if(NOT _luna_python)
        message(FATAL_ERROR
            "LunaSDK needs Python 3.9+ with PyYAML (pip install -r tools/requirements.txt), "
            "or set LUNA_PYTHON to such an interpreter.")
    endif()
    set(LUNA_PYTHON "${_luna_python}" CACHE STRING "Python 3 command with PyYAML")
endif()
message(STATUS "LunaSDK Python: ${LUNA_PYTHON}")
