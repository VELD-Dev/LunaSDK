# Host tests: pure Python, no compiler needed; registered in both
# configurations so `ctest` always covers them.
foreach(module test_prxgen test_rpcs3patch test_unself test_fieldslint)
    add_test(NAME host.${module}
             COMMAND ${LUNA_PYTHON} -m unittest -v ${module}
             WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}")
endforeach()

# Phase 1: the pinned ReLunacy .fields lint clean apart from the accepted
# known issues; a fixed issue left in the list also fails (stale entry).
set(_luna_classes "${PROJECT_SOURCE_DIR}/external/relunacy/ReLunacy.Engine/Resources/Classes")
file(GLOB _luna_fields "${_luna_classes}/*.fields")
if(_luna_fields)
    add_test(NAME fieldslint.relunacy
             COMMAND ${LUNA_PYTHON} "${PROJECT_SOURCE_DIR}/tools/fieldslint/fieldslint.py"
                     -q --known "${PROJECT_SOURCE_DIR}/tools/fieldslint/known-issues.txt"
                     --class-table "ACrackInTime.fields=${PROJECT_SOURCE_DIR}/symbols/acit/NPUA80966-01.20-classes.csv"
                     ${_luna_fields})
else()
    message(WARNING "external/relunacy is not checked out: fieldslint.relunacy is not registered "
                    "(git submodule update --init external/relunacy)")
endif()
