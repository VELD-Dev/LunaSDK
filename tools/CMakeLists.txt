# Developer tasks as CMake targets, so they run from an IDE's target list
# (CLion, VS Code) as well as with `cmake --build --preset <p> -t <target>`.
# None is part of the default build.
#
#   headergen         regenerate sdk/include/luna/games/*/ (classes, types,
#                     functions, globals, unsafe)
#   declslint         lint decls/ against the .fields and symbols/
#   fieldslint        lint the pinned ReLunacy .fields, warnings included
#   ps3dev-image      build the toolchain container image (podman or docker)
#   ps3dev-toolchain  build the pinned PS3 toolchain into LUNA_TOOLCHAIN_DIR,
#                     inside that image (30-90 min)
#   dev-image         build the mod dev container image (toolchain + SDK +
#                     loader, tools/devcontainer, docs/vscode.md; 30-90 min)

set(_classes "${PROJECT_SOURCE_DIR}/external/relunacy/ReLunacy.Engine/Resources/Classes")
file(GLOB _fields "${_classes}/*.fields")

add_custom_target(headergen
    COMMAND ${LUNA_PYTHON} "${CMAKE_CURRENT_SOURCE_DIR}/headergen/headergen.py"
    WORKING_DIRECTORY "${PROJECT_SOURCE_DIR}"
    COMMENT "Regenerating the SDK game headers (docs/headergen.md)"
    VERBATIM USES_TERMINAL)

add_custom_target(declslint
    COMMAND ${LUNA_PYTHON} "${CMAKE_CURRENT_SOURCE_DIR}/declslint/declslint.py"
    WORKING_DIRECTORY "${PROJECT_SOURCE_DIR}"
    COMMENT "Linting decls/ (docs/decls-format.md)"
    VERBATIM USES_TERMINAL)

if(_fields)
    add_custom_target(fieldslint
        COMMAND ${LUNA_PYTHON} "${CMAKE_CURRENT_SOURCE_DIR}/fieldslint/fieldslint.py"
                --known "${CMAKE_CURRENT_SOURCE_DIR}/fieldslint/known-issues.txt"
                --class-table "ACrackInTime.fields=${PROJECT_SOURCE_DIR}/symbols/acit/NPUA80966-01.20-classes.csv"
                ${_fields}
        WORKING_DIRECTORY "${PROJECT_SOURCE_DIR}"
        COMMENT "Linting the ReLunacy .fields (docs/fieldslint.md)"
        VERBATIM USES_TERMINAL)
endif()

find_program(LUNA_CONTAINER_ENGINE NAMES podman docker
             DOC "Container engine for the ps3dev targets")
set(LUNA_TOOLCHAIN_DIR "$ENV{HOME}/ps3dev" CACHE PATH
    "Where the ps3dev-toolchain target installs the PS3 toolchain (then use it as PS3DEV)")
set(LUNA_TOOLCHAIN_IMAGE "localhost/luna-ps3dev" CACHE STRING "Toolchain container image name")
if(LUNA_CONTAINER_ENGINE)
    add_custom_target(ps3dev-image
        COMMAND "${LUNA_CONTAINER_ENGINE}" build -t "${LUNA_TOOLCHAIN_IMAGE}"
                -f "${CMAKE_CURRENT_SOURCE_DIR}/ps3dev/Containerfile" "${CMAKE_CURRENT_SOURCE_DIR}/ps3dev"
        COMMENT "Building the toolchain image ${LUNA_TOOLCHAIN_IMAGE} (docs/toolchain.md)"
        VERBATIM USES_TERMINAL)
    # The toolchain is mounted at the same path inside and outside the
    # container, so the installed tools also run on the host.
    add_custom_target(ps3dev-toolchain
        COMMAND "${CMAKE_COMMAND}" -E make_directory "${LUNA_TOOLCHAIN_DIR}" "${LUNA_TOOLCHAIN_DIR}-work"
        COMMAND "${LUNA_CONTAINER_ENGINE}" run --rm
                -v "${PROJECT_SOURCE_DIR}:/src:ro,z"
                -v "${LUNA_TOOLCHAIN_DIR}:${LUNA_TOOLCHAIN_DIR}:z"
                -v "${LUNA_TOOLCHAIN_DIR}-work:${LUNA_TOOLCHAIN_DIR}-work:z"
                "${LUNA_TOOLCHAIN_IMAGE}"
                /src/tools/ps3dev/build-toolchain.sh "${LUNA_TOOLCHAIN_DIR}" "${LUNA_TOOLCHAIN_DIR}-work"
        DEPENDS ps3dev-image
        COMMENT "Building the PS3 toolchain into ${LUNA_TOOLCHAIN_DIR} (30-90 min)"
        VERBATIM USES_TERMINAL)
    set(LUNA_DEV_IMAGE "localhost/lunasdk-dev" CACHE STRING "Mod dev container image name")
    add_custom_target(dev-image
        COMMAND "${LUNA_CONTAINER_ENGINE}" build -t "${LUNA_DEV_IMAGE}"
                -f "${CMAKE_CURRENT_SOURCE_DIR}/devcontainer/Containerfile" "${PROJECT_SOURCE_DIR}"
        COMMENT "Building the mod dev image ${LUNA_DEV_IMAGE} (docs/vscode.md; 30-90 min)"
        VERBATIM USES_TERMINAL)
endif()
