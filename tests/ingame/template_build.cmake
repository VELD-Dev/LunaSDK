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
