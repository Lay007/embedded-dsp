# Set the minimum version of CMake that can be used
cmake_minimum_required(VERSION 3.20)

# Enable compile command to ease indexing with e.g. clangd
set(CMAKE_EXPORT_COMPILE_COMMANDS TRUE)
set(CMAKE_C_COMPILER_FORCED TRUE)
set(CMAKE_CXX_COMPILER_FORCED TRUE)

# Set target definition variables required by the toolchain file
include(${CMAKE_CURRENT_SOURCE_DIR}/cmake/target.cmake)

# Set the toolchain file for cross-compilation
include(${CMAKE_CURRENT_SOURCE_DIR}/cmake/gcc-arm-none-eabi.cmake)

# Project definition
project(exp000_bringup)

# Enable CMake support for ASM and C/CPP languages
enable_language(C CXX ASM)

set(PROJECT_NAME exp000_bringup)

# Create an executable object type
add_executable(${PROJECT_NAME})

# Include additional CMake files for flags, components, and files
include(${CMAKE_CURRENT_SOURCE_DIR}/cmake/flags.cmake)
include(${CMAKE_CURRENT_SOURCE_DIR}/cmake/components.cmake)
include(${CMAKE_CURRENT_SOURCE_DIR}/cmake/files.cmake)

# Add sources to executable/library
target_sources(${PROJECT_NAME} PRIVATE
  Src/board.c
  Src/cycle_counter.c
  Src/smoke.c
  Src/clock_validation.c
)

# Add include directories
target_include_directories(${PROJECT_NAME} PRIVATE
  # User defined include directories
)

# Compiler options
target_compile_options(${PROJECT_NAME} PRIVATE
  # User defined compiler options
)

# Add additional defined symbols
target_compile_definitions(${PROJECT_NAME} PRIVATE
  # Add additional defined symbols here
)

# Linker options
target_link_options(${PROJECT_NAME} PRIVATE
  # User defined linker options
)

# Add additional linker search directories
target_link_directories(${PROJECT_NAME} PRIVATE
  # Add additional linker search directories here
)

# Add additional linker libraries
target_link_libraries(${PROJECT_NAME} PRIVATE
  # Add additional linker libraries here
)

set(EXP000_CLOCK_MHZ 16 CACHE STRING "Core clock in MHz (16 or 216)")
set_property(CACHE EXP000_CLOCK_MHZ PROPERTY STRINGS 16 216)
if(NOT EXP000_CLOCK_MHZ MATCHES "^(16|216)$")
    message(FATAL_ERROR "EXP000_CLOCK_MHZ must be 16 or 216")
endif()
target_compile_definitions(${PROJECT_NAME} PRIVATE EXP000_CLOCK_MHZ=${EXP000_CLOCK_MHZ})
include(cmake/dependencies.cmake)

set(EXP000_PWM_MODE constant CACHE STRING "PWM output mode (constant or fixed)")
set_property(CACHE EXP000_PWM_MODE PROPERTY STRINGS constant fixed)
if(NOT EXP000_PWM_MODE MATCHES "^(constant|fixed)$")
    message(FATAL_ERROR "EXP000_PWM_MODE must be constant or fixed")
endif()
option(EXP000_MCO2 "Enable SYSCLK/5 on PC9 (MCO2)" OFF)
target_compile_definitions(${PROJECT_NAME} PRIVATE
    EXP000_PWM_FIXED=$<STREQUAL:${EXP000_PWM_MODE},fixed>
    EXP000_MCO2=$<BOOL:${EXP000_MCO2}>)