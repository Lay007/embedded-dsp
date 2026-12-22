cmake_minimum_required(VERSION 3.20)
option(EXP005_TARGET "Build for NUCLEO-F767ZI instead of the host" OFF)
set(BRINGUP "${CMAKE_CURRENT_LIST_DIR}/../000_bringup/exp000_bringup")
if(EXP005_TARGET)
    include("${BRINGUP}/cmake/target.cmake")
    include("${BRINGUP}/cmake/gcc-arm-none-eabi.cmake")
    project(exp005_fir LANGUAGES C ASM)
else()
    project(exp005_fir LANGUAGES C)
endif()
set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)
find_package(Python3 REQUIRED COMPONENTS Interpreter)

set(VECTORS "${CMAKE_CURRENT_LIST_DIR}/../../tests/vectors/005_bit_exact_fir")
file(GLOB VECTOR_FILES CONFIGURE_DEPENDS "${VECTORS}/*.csv" "${VECTORS}/*.json")
set(FIXTURES "${CMAKE_CURRENT_BINARY_DIR}/fixtures.c")
add_custom_command(OUTPUT "${FIXTURES}"
    COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_LIST_DIR}/scripts/make_fixtures.py" "${FIXTURES}"
    DEPENDS scripts/make_fixtures.py scripts/vectors.py ${VECTOR_FILES}
        "${CMAKE_CURRENT_LIST_DIR}/../../tests/vectors/001_fir/vectors.json" VERBATIM)

add_executable(exp005_fir src/backend.c src/suite.c "${FIXTURES}"
    ../../algorithms/fir/fir_f32.c ../../algorithms/fir/fir_q15.c ../../algorithms/fir/fir_q15_dual.c)
target_include_directories(exp005_fir PRIVATE src ../../algorithms/fir)
target_compile_definitions(exp005_fir PRIVATE ARM_MATH_LOOPUNROLL)
if(MSVC)
    target_compile_options(exp005_fir PRIVATE /O2 /W4 /fp:strict)
else()
    # Same numerical and optimization flags as Experiment 001.
    target_compile_options(exp005_fir PRIVATE -O2 -g -Wall -Wextra -Wpedantic
        -ffp-contract=off -fno-fast-math -fno-lto -ffunction-sections -fdata-sections -fstack-usage)
endif()

if(EXP005_TARGET)
    set(EXP005_CLOCK_MHZ 216 CACHE STRING "Core clock: 16 or 216 MHz")
    if(NOT EXP005_CLOCK_MHZ MATCHES "^(16|216)$")
        message(FATAL_ERROR "EXP005_CLOCK_MHZ must be 16 or 216")
    endif()
    option(EXP005_CACHES "Enable I/D caches; OFF keeps Experiment 001 comparability" OFF)
    # Reuse the validated startup, clock/UART adapter and pinned dependencies unchanged.
    include("${BRINGUP}/cmake/dependencies.cmake")
    target_sources(exp005_fir PRIVATE src/main_target.c
        "${BRINGUP}/Src/board.c" "${BRINGUP}/Src/cycle_counter.c"
        "${BRINGUP}/Src/syscall.c" "${BRINGUP}/Src/sysmem.c"
        "${BRINGUP}/Src/startup_stm32f767xx.S")
    target_include_directories(exp005_fir PRIVATE "${BRINGUP}/Inc")
    target_compile_definitions(exp005_fir PRIVATE EXP000_CLOCK_MHZ=${EXP005_CLOCK_MHZ}
        EXP005_CACHES=$<BOOL:${EXP005_CACHES}>)
    target_compile_options(exp005_fir PRIVATE ${CPU_FLAGS})
    # Unicorn's Cortex-M7 has no double-precision FPU. Only the checking code
    # uses double; kernel code generation does not depend on this option.
    option(EXP005_EMULATION "Use software double precision for scripts/emulate_m7.py" OFF)
    if(EXP005_EMULATION)
        list(APPEND CPU_FLAGS -mfpu=fpv5-sp-d16)
        target_compile_options(exp005_fir PRIVATE -mfpu=fpv5-sp-d16)
    endif()
    target_link_options(exp005_fir PRIVATE ${CPU_FLAGS} --specs=nosys.specs
        "-T${BRINGUP}/stm32f767xi_flash.ld" -Wl,--gc-sections
        "-Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/exp005_fir.map" -Wl,--print-memory-usage)
    set_target_properties(exp005_fir PROPERTIES SUFFIX .elf
        LINK_DEPENDS "${BRINGUP}/stm32f767xi_flash.ld")
else()
    include(FetchContent)
    if(POLICY CMP0135)
        cmake_policy(SET CMP0135 NEW)
    endif()
    FetchContent_Declare(cmsis_dsp
        URL https://codeload.github.com/ARM-software/CMSIS-DSP/tar.gz/d5717e454fec0337bef114a21f1d2d01d74f2701
        URL_HASH SHA256=6258f7084969eff97a70ecc93a87e14ad15667381a6b89effc6f5326a54f049f
        SOURCE_SUBDIR unused)
    FetchContent_MakeAvailable(cmsis_dsp)
    target_sources(exp005_fir PRIVATE src/main_host.c)
    target_include_directories(exp005_fir SYSTEM PRIVATE "${cmsis_dsp_SOURCE_DIR}/Include"
        "${cmsis_dsp_SOURCE_DIR}/PrivateInclude")
    if(NOT MSVC)
        target_compile_definitions(exp005_fir PRIVATE __GNUC_PYTHON__)
    endif()
    option(EXP005_SANITIZE "Enable host address and undefined-behavior sanitizers" OFF)
    if(EXP005_SANITIZE)
        target_compile_options(exp005_fir PRIVATE -fsanitize=address,undefined
            -fno-sanitize-recover=all -fno-omit-frame-pointer)
        target_link_options(exp005_fir PRIVATE -fsanitize=address,undefined)
    endif()

    # The unrolled Q15 path calls __SMLALD. Its generic C emulation in CMSIS-DSP
    # adds two products in 32 bits, so two (-32768)^2 products overflow. Use the
    # scalar path on the host; the Arm build and emulate_m7.py cover the other.
    option(EXP005_CMSIS_HOST_UNROLL "Reproduce the CMSIS-DSP host emulation overflow" OFF)
    if(NOT EXP005_CMSIS_HOST_UNROLL)
        set_source_files_properties(
            "${cmsis_dsp_SOURCE_DIR}/Source/FilteringFunctions/arm_fir_q15.c"
            PROPERTIES COMPILE_OPTIONS "$<IF:$<C_COMPILER_ID:MSVC>,/UARM_MATH_LOOPUNROLL,-UARM_MATH_LOOPUNROLL>")
    endif()
    if(EXP005_SANITIZE)
        target_compile_definitions(exp005_fir PRIVATE EXP005_SANITIZE)
    endif()

    enable_testing()
    set(ANALYZE "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_LIST_DIR}/scripts/analyze.py")
    add_test(NAME vectors COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_LIST_DIR}/scripts/vectors.py")
    add_test(NAME kernels COMMAND ${ANALYZE} --run $<TARGET_FILE:exp005_fir>
        --output "${CMAKE_CURRENT_BINARY_DIR}/checks")
    add_test(NAME analyzer COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_LIST_DIR}/scripts/test_analyze.py")
    set_tests_properties(kernels PROPERTIES FIXTURES_SETUP record)
    set_tests_properties(analyzer PROPERTIES FIXTURES_REQUIRED record
        ENVIRONMENT "EXP005_RAW=${CMAKE_CURRENT_BINARY_DIR}/checks/raw.ndjson")
    add_test(NAME negative_control COMMAND ${ANALYZE} --run $<TARGET_FILE:exp005_fir> --negative-control
        --output "${CMAKE_CURRENT_BINARY_DIR}/negative_control")

    add_executable(exp005_cmsis_padding src/test_cmsis_padding.c
        "${cmsis_dsp_SOURCE_DIR}/Source/FilteringFunctions/arm_fir_q15.c"
        "${cmsis_dsp_SOURCE_DIR}/Source/FilteringFunctions/arm_fir_init_q15.c")
    foreach(property INCLUDE_DIRECTORIES COMPILE_DEFINITIONS COMPILE_OPTIONS LINK_OPTIONS)
        set_target_properties(exp005_cmsis_padding PROPERTIES
            ${property} "$<TARGET_PROPERTY:exp005_fir,${property}>")
    endforeach()
    if(NOT MSVC)
        target_link_libraries(exp005_cmsis_padding PRIVATE m)
    endif()
    add_test(NAME cmsis_padding COMMAND exp005_cmsis_padding)

    # The default flags and the strongest strict-aliasing assumptions.
    foreach(level default O3)
        add_executable(exp005_sink_${level} src/test_sink.c)
        target_compile_options(exp005_sink_${level} PRIVATE "$<TARGET_PROPERTY:exp005_fir,COMPILE_OPTIONS>")
        target_link_options(exp005_sink_${level} PRIVATE "$<TARGET_PROPERTY:exp005_fir,LINK_OPTIONS>")
        add_test(NAME sink_${level} COMMAND exp005_sink_${level})
    endforeach()
    if(NOT MSVC)
        target_compile_options(exp005_sink_O3 PRIVATE -O3 -fstrict-aliasing -Wstrict-aliasing=2)
    endif()
endif()
target_sources(exp005_fir PRIVATE
    "${cmsis_dsp_SOURCE_DIR}/Source/FilteringFunctions/arm_fir_f32.c"
    "${cmsis_dsp_SOURCE_DIR}/Source/FilteringFunctions/arm_fir_init_f32.c"
    "${cmsis_dsp_SOURCE_DIR}/Source/FilteringFunctions/arm_fir_q15.c"
    "${cmsis_dsp_SOURCE_DIR}/Source/FilteringFunctions/arm_fir_init_q15.c")
if(NOT MSVC)
    target_link_libraries(exp005_fir PRIVATE m)
endif()
