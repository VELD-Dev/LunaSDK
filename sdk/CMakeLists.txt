# The SDK's public headers as a target, so IDEs (CLion) index them with the
# right include path and standard, in both configurations.
#   luna::sdk          - interface target: sdk/include, C++17
#   luna_sdk_headers   - compiles tests/host/headers/include_all.cpp, which
#                        includes every public header (built by default, so a
#                        header that stops compiling fails the build)
file(GLOB_RECURSE LUNA_SDK_HEADERS CONFIGURE_DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/include/*.h")

add_library(luna_sdk INTERFACE)
add_library(luna::sdk ALIAS luna_sdk)
target_include_directories(luna_sdk INTERFACE "${CMAKE_CURRENT_SOURCE_DIR}/include")
target_compile_features(luna_sdk INTERFACE cxx_std_17)
target_sources(luna_sdk INTERFACE ${LUNA_SDK_HEADERS})

add_library(luna_sdk_headers OBJECT "${PROJECT_SOURCE_DIR}/tests/host/headers/include_all.cpp")
target_link_libraries(luna_sdk_headers PRIVATE luna_sdk)
target_compile_options(luna_sdk_headers PRIVATE -Wall -Wextra -Werror)
set_target_properties(luna_sdk_headers PROPERTIES CXX_STANDARD 17 CXX_EXTENSIONS OFF)
