# Host tests: pure Python, no compiler needed; registered in both
# configurations so `ctest` always covers them.
foreach(module test_prxgen test_rpcs3patch test_unself test_fieldslint test_headergen test_declslint test_lunasym test_lunasync test_ps3mem test_skeletons test_ppcflow test_luabind test_gamestable test_luna test_symboldb test_luna_ui)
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

# Phase 2: the committed headers are what headergen makes from the pinned
# .fields, and every SDK header compiles warning-free with this configuration's
# C++ compiler (host g++/clang++, or ppu-g++ in the ppu preset).
if(_luna_fields)
    add_test(NAME headergen.up_to_date
             COMMAND ${LUNA_PYTHON} "${PROJECT_SOURCE_DIR}/tools/headergen/headergen.py" --check)
    # decls/ is consistent with the .fields and with every symbol file: each
    # declared function can be called (and hooked, if hookable) in every version.
    add_test(NAME declslint.acit
             COMMAND ${LUNA_PYTHON} "${PROJECT_SOURCE_DIR}/tools/declslint/declslint.py" --game acit)
endif()
# A named descriptor warns unless LUNA_ALLOW_NAMED is defined (luna/decl.h):
# with -Werror the compile fails, and the message must be the LUNA_NAMED one.
add_test(NAME host.named_warns
         COMMAND ${CMAKE_CXX_COMPILER} -std=c++17 -fsyntax-only -Wall -Wextra -Werror
                 -I "${PROJECT_SOURCE_DIR}/sdk/include"
                 "${CMAKE_CURRENT_SOURCE_DIR}/headers/named_warns.cpp")
set_tests_properties(host.named_warns PROPERTIES PASS_REGULAR_EXPRESSION "named: not verified in game")
# The call and hook examples in the generated function docs compile.
add_test(NAME host.usage_snippets
         COMMAND ${LUNA_PYTHON} "${CMAKE_CURRENT_SOURCE_DIR}/headers/usage_snippets.py" ${CMAKE_CXX_COMPILER}
                 "${PROJECT_SOURCE_DIR}/sdk/include" acit "${CMAKE_CURRENT_BINARY_DIR}/usage")
add_test(NAME host.headers_compile
         COMMAND ${CMAKE_CXX_COMPILER} -std=c++17 -fsyntax-only -Wall -Wextra -Werror
                 -I "${PROJECT_SOURCE_DIR}/sdk/include"
                 "${CMAKE_CURRENT_SOURCE_DIR}/headers/include_all.cpp")

# Phase 4: the loader's portable core (loader/core), built for the host.
if(NOT LUNA_PPU)
    set(_luna_core "${PROJECT_SOURCE_DIR}/loader/core")
    add_executable(loader_core_tests loader_core/test_core.cpp
                   ${_luna_core}/text.cpp ${_luna_core}/json.cpp ${_luna_core}/version.cpp ${_luna_core}/manifest.cpp
                   ${_luna_core}/order.cpp ${_luna_core}/detect.cpp)
    target_include_directories(loader_core_tests PRIVATE "${_luna_core}")
    target_compile_options(loader_core_tests PRIVATE -Wall -Wextra -Werror)
    add_test(NAME host.loader_core COMMAND loader_core_tests)

    # Phase 5: the hook engine's portable part (loader/hook/hook.cpp).
    add_executable(loader_hook_tests loader_core/test_hook.cpp
                   "${PROJECT_SOURCE_DIR}/loader/hook/hook.cpp" ${_luna_core}/detect.cpp)
    target_include_directories(loader_hook_tests PRIVATE "${_luna_core}" "${PROJECT_SOURCE_DIR}/loader/hook"
                               "${PROJECT_SOURCE_DIR}/sdk/include")
    target_compile_options(loader_hook_tests PRIVATE -Wall -Wextra -Werror)
    add_test(NAME host.loader_hook COMMAND loader_hook_tests)

    # Phase 6: the SDK runtime's portable parts (sdk/src json.cpp, config.cpp, reflect.cpp).
    add_executable(sdk_tests sdk/test_sdk.cpp "${PROJECT_SOURCE_DIR}/sdk/src/json.cpp"
                   "${PROJECT_SOURCE_DIR}/sdk/src/config.cpp" "${PROJECT_SOURCE_DIR}/sdk/src/reflect.cpp"
                   ${_luna_core}/text.cpp ${_luna_core}/json.cpp)
    target_include_directories(sdk_tests PRIVATE "${PROJECT_SOURCE_DIR}/sdk/include" "${PROJECT_SOURCE_DIR}/sdk/src"
                               "${_luna_core}")
    target_compile_options(sdk_tests PRIVATE -Wall -Wextra -Werror)
    add_test(NAME host.sdk COMMAND sdk_tests)

    # Phase 7b: the game-independent part of the built-in UI mod.
    add_executable(ui_logic_tests sdk/test_ui_logic.cpp)
    target_include_directories(ui_logic_tests PRIVATE "${PROJECT_SOURCE_DIR}/mods/luna.ui/src"
                               "${PROJECT_SOURCE_DIR}/sdk/include")
    target_compile_options(ui_logic_tests PRIVATE -Wall -Wextra -Werror)
    add_test(NAME host.ui_logic COMMAND ui_logic_tests)
endif()
