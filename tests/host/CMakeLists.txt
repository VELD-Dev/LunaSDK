# Host tests: pure Python, no compiler needed; registered in both
# configurations so `ctest` always covers them.
foreach(module test_prxgen test_rpcs3patch test_unself)
    add_test(NAME host.${module}
             COMMAND ${LUNA_PYTHON} -m unittest -v ${module}
             WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}")
endforeach()
