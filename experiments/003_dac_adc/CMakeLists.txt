cmake_minimum_required(VERSION 3.20)
set(BRINGUP "${CMAKE_CURRENT_LIST_DIR}/../000_bringup/exp000_bringup")
set(STREAMING "${CMAKE_CURRENT_LIST_DIR}/../002_adc_dma")
include("${BRINGUP}/cmake/target.cmake")
include("${BRINGUP}/cmake/gcc-arm-none-eabi.cmake")
project(exp003_dac_adc LANGUAGES C ASM)
set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)
add_executable(exp003_dac_adc src/acquisition.c src/main.c
    "${STREAMING}/src/ownership.c" "${STREAMING}/src/telemetry.c"
    "${BRINGUP}/Src/board.c" "${BRINGUP}/Src/cycle_counter.c"
    "${BRINGUP}/Src/syscall.c" "${BRINGUP}/Src/sysmem.c"
    "${BRINGUP}/Src/startup_stm32f767xx.S")
include("${BRINGUP}/cmake/dependencies.cmake")
target_sources(exp003_dac_adc PRIVATE
    "${cmsis_dsp_SOURCE_DIR}/Source/FilteringFunctions/arm_fir_f32.c"
    "${cmsis_dsp_SOURCE_DIR}/Source/FilteringFunctions/arm_fir_init_f32.c")
target_include_directories(exp003_dac_adc PRIVATE src "${STREAMING}/src" "${BRINGUP}/Inc"
    ../../tests/vectors/001_fir ../../tests/vectors/003_dac_adc)
target_compile_definitions(exp003_dac_adc PRIVATE EXP000_CLOCK_MHZ=216 ARM_MATH_LOOPUNROLL)
target_compile_options(exp003_dac_adc PRIVATE ${CPU_FLAGS} -O2 -g -Wall -Wextra -Wpedantic
    -ffp-contract=off -fno-fast-math -fno-lto -ffunction-sections -fdata-sections -fstack-usage)
target_link_options(exp003_dac_adc PRIVATE ${CPU_FLAGS} --specs=nosys.specs
    "-T${STREAMING}/memory.ld" -Wl,--gc-sections
    "-Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/exp003_dac_adc.map" -Wl,--print-memory-usage)
target_link_libraries(exp003_dac_adc PRIVATE m)
set_target_properties(exp003_dac_adc PROPERTIES SUFFIX .elf LINK_DEPENDS "${STREAMING}/memory.ld")
