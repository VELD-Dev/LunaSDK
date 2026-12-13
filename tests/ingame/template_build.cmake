# ppu.template_builds: configure and build sdk/template as an outside project
# would. -DSDK=<LunaSDK> -DBIN=<build dir> -DPS3DEV=... -DPYTHON=...
file(REMOVE_RECURSE "${BIN}")
execute_process(COMMAND "${CMAKE_COMMAND}" -S "${SDK}/sdk/template" -B "${BIN}" -DLUNA_SDK=${SDK}
                        -DPS3DEV=${PS3DEV} "-DLUNA_PYTHON=${PYTHON}" RESULT_VARIABLE r)
if(r)
    message(FATAL_ERROR "configure failed")
endif()
execute_process(COMMAND "${CMAKE_COMMAND}" --build "${BIN}" RESULT_VARIABLE r)
if(r)
    message(FATAL_ERROR "build failed")
endif()
foreach(f mod.json me.mymod.sprx)
    if(NOT EXISTS "${BIN}/USRDIR/mods/me.mymod/${f}")
        message(FATAL_ERROR "not staged: ${f}")
    endif()
endforeach()

# A copy of the template inside the checkout (BIN is under build/) finds
# LUNA_SDK on its own, as examples/<mod>/ does.
set(_inside "${BIN}-inside")
file(REMOVE_RECURSE "${_inside}")
file(COPY "${SDK}/sdk/template/" DESTINATION "${_inside}/src")
execute_process(COMMAND "${CMAKE_COMMAND}" -E env --unset=LUNA_SDK
                        "${CMAKE_COMMAND}" -S "${_inside}/src" -B "${_inside}/build"
                        -DPS3DEV=${PS3DEV} "-DLUNA_PYTHON=${PYTHON}" RESULT_VARIABLE r)
if(r)
    message(FATAL_ERROR "configure without LUNA_SDK failed")
endif()
execute_process(COMMAND "${CMAKE_COMMAND}" --build "${_inside}/build" RESULT_VARIABLE r)
if(r OR NOT EXISTS "${_inside}/build/USRDIR/mods/me.mymod/me.mymod.sprx")
    message(FATAL_ERROR "build without LUNA_SDK failed")
endif()
