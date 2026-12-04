cmake_minimum_required(VERSION 3.20)
option(EXP002_TARGET "Build the STM32 ADC/DMA experiment" OFF)
set(BRINGUP "${CMAKE_CURRENT_LIST_DIR}/../000_bringup/exp000_bringup")
if(EXP002_TARGET)
    include("${BRINGUP}/cmake/target.cmake")
    include("${BRINGUP}/cmake/gcc-arm-none-eabi.cmake")
endif()
project(exp002_adc_dma LANGUAGES C ASM)
set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)
add_executable(exp002_adc_dma src/ownership.c)
target_include_directories(exp002_adc_dma PRIVATE src)
target_compile_options(exp002_adc_dma PRIVATE -O2 -g -Wall -Wextra -Wpedantic
    -ffp-contract=off -fno-fast-math -fno-lto -ffunction-sections -fdata-sections -fstack-usage)
if(EXP002_TARGET)
    include("${BRINGUP}/cmake/dependencies.cmake")
    target_sources(exp002_adc_dma PRIVATE src/acquisition.c src/telemetry.c src/main.c
        "${BRINGUP}/Src/board.c" "${BRINGUP}/Src/cycle_counter.c"
        "${BRINGUP}/Src/syscall.c" "${BRINGUP}/Src/sysmem.c"
        "${BRINGUP}/Src/startup_stm32f767xx.S"
        "${cmsis_dsp_SOURCE_DIR}/Source/FilteringFunctions/arm_fir_f32.c"
        "${cmsis_dsp_SOURCE_DIR}/Source/FilteringFunctions/arm_fir_init_f32.c")
    target_include_directories(exp002_adc_dma PRIVATE "${BRINGUP}/Inc" ../../tests/vectors/001_fir)
    target_compile_definitions(exp002_adc_dma PRIVATE EXP000_CLOCK_MHZ=216 ARM_MATH_LOOPUNROLL)
    target_compile_options(exp002_adc_dma PRIVATE ${CPU_FLAGS})
    target_link_options(exp002_adc_dma PRIVATE ${CPU_FLAGS} --specs=nosys.specs
        "-T${CMAKE_CURRENT_SOURCE_DIR}/memory.ld" -Wl,--gc-sections
        "-Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/exp002_adc_dma.map" -Wl,--print-memory-usage)
    target_link_libraries(exp002_adc_dma PRIVATE m)
    set_target_properties(exp002_adc_dma PROPERTIES SUFFIX .elf
        LINK_DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/memory.ld")
else()
    target_sources(exp002_adc_dma PRIVATE src/test_ownership.c)
    target_compile_options(exp002_adc_dma PRIVATE -fsanitize=address,undefined -fno-omit-frame-pointer -UNDEBUG)
    target_link_options(exp002_adc_dma PRIVATE -fsanitize=address,undefined)
endif()
