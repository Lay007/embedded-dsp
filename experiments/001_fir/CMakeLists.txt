cmake_minimum_required(VERSION 3.20)
option(EXP001_TARGET "Build for NUCLEO-F767ZI instead of the host" OFF)
set(BRINGUP "${CMAKE_CURRENT_LIST_DIR}/../000_bringup/exp000_bringup")
if(EXP001_TARGET)
    include("${BRINGUP}/cmake/target.cmake")
    include("${BRINGUP}/cmake/gcc-arm-none-eabi.cmake")
endif()
project(exp001_fir LANGUAGES C ASM)
set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)
add_executable(exp001_fir src/backend.c src/suite.c ../../algorithms/fir/fir_f32.c)
target_include_directories(exp001_fir PRIVATE src ../../algorithms/fir ../../tests/vectors/001_fir)
target_compile_options(exp001_fir PRIVATE -O2 -g -Wall -Wextra -Wpedantic
    -ffp-contract=off -fno-fast-math -fno-lto -ffunction-sections -fdata-sections -fstack-usage)
target_compile_definitions(exp001_fir PRIVATE ARM_MATH_LOOPUNROLL)

if(EXP001_TARGET)
    set(EXP001_CLOCK_MHZ 216 CACHE STRING "Core clock: 16 or 216 MHz")
    if(NOT EXP001_CLOCK_MHZ MATCHES "^(16|216)$")
        message(FATAL_ERROR "EXP001_CLOCK_MHZ must be 16 or 216")
    endif()
    # Reuse the validated startup, clock/UART adapter and pinned dependencies unchanged.
    include("${BRINGUP}/cmake/dependencies.cmake")
    target_sources(exp001_fir PRIVATE src/main_target.c
        "${BRINGUP}/Src/board.c" "${BRINGUP}/Src/cycle_counter.c"
        "${BRINGUP}/Src/syscall.c" "${BRINGUP}/Src/sysmem.c"
        "${BRINGUP}/Src/startup_stm32f767xx.S")
    target_include_directories(exp001_fir PRIVATE "${BRINGUP}/Inc")
    target_compile_definitions(exp001_fir PRIVATE EXP000_CLOCK_MHZ=${EXP001_CLOCK_MHZ})
    target_compile_options(exp001_fir PRIVATE ${CPU_FLAGS})
    target_link_options(exp001_fir PRIVATE ${CPU_FLAGS} --specs=nosys.specs
        "-T${BRINGUP}/stm32f767xi_flash.ld" -Wl,--gc-sections
        "-Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/exp001_fir.map" -Wl,--print-memory-usage)
    set_target_properties(exp001_fir PROPERTIES SUFFIX .elf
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
    target_sources(exp001_fir PRIVATE src/main_host.c)
    target_include_directories(exp001_fir SYSTEM PRIVATE "${cmsis_dsp_SOURCE_DIR}/Include"
        "${cmsis_dsp_SOURCE_DIR}/PrivateInclude")
    target_compile_definitions(exp001_fir PRIVATE __GNUC_PYTHON__)
    option(EXP001_SANITIZE "Enable host address and undefined-behavior sanitizers" OFF)
    if(EXP001_SANITIZE)
        target_compile_options(exp001_fir PRIVATE -fsanitize=address,undefined -fno-omit-frame-pointer)
        target_link_options(exp001_fir PRIVATE -fsanitize=address,undefined)
    endif()
endif()
target_sources(exp001_fir PRIVATE
    "${cmsis_dsp_SOURCE_DIR}/Source/FilteringFunctions/arm_fir_f32.c"
    "${cmsis_dsp_SOURCE_DIR}/Source/FilteringFunctions/arm_fir_init_f32.c")
target_link_libraries(exp001_fir PRIVATE m)
