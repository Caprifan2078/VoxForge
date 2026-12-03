cmake_minimum_required(VERSION 3.18)
project(voxlab LANGUAGES C CXX)
set(CMAKE_C_STANDARD 99)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)
set(VENDOR "${CMAKE_CURRENT_SOURCE_DIR}/../vendor")
set(RN "${VENDOR}/rnnoise")
add_library(rnnoise STATIC
    "${RN}/src/denoise.c"
    "${RN}/src/rnn.c"
    "${RN}/src/rnn_data.c"
    "${RN}/src/rnn_reader.c"
    "${RN}/src/pitch.c"
    "${RN}/src/kiss_fft.c"
    "${RN}/src/celt_lpc.c")
target_include_directories(rnnoise PUBLIC "${RN}/include" PRIVATE "${RN}/src")
target_compile_options(rnnoise PRIVATE -O2)
if(NOT MSVC)
    target_link_libraries(rnnoise PUBLIC m)
endif()
add_library(voxlab_core STATIC processor.cpp)
target_include_directories(voxlab_core PUBLIC . PRIVATE "${VENDOR}/stretch" "${VENDOR}/linear/include")
target_link_libraries(voxlab_core PUBLIC rnnoise)
target_compile_options(voxlab_core PRIVATE -O2)
if(ANDROID)
    add_subdirectory("${VENDOR}/oboe" "${CMAKE_CURRENT_BINARY_DIR}/oboe")
    add_library(voxlab SHARED jni.cpp oboe_capture.cpp)
    target_link_libraries(voxlab PRIVATE voxlab_core oboe)
    target_link_options(voxlab PRIVATE "-Wl,-z,max-page-size=16384" "-Wl,-z,common-page-size=16384")
else()
    enable_testing()
    add_executable(voxlab_test test.cpp)
    find_package(Threads REQUIRED)
    target_link_libraries(voxlab_test PRIVATE voxlab_core Threads::Threads)
    add_test(NAME processor COMMAND voxlab_test)
    add_executable(voxlab_render render.cpp)
    target_link_libraries(voxlab_render PRIVATE voxlab_core)
endif()
