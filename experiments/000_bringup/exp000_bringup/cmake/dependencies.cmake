include(FetchContent)
if(POLICY CMP0135)
    cmake_policy(SET CMP0135 NEW)
endif()

# Fetch only source trees. The experiment builds two DSP kernels and the device startup support.
FetchContent_Declare(cmsis_core
    URL https://codeload.github.com/ARM-software/CMSIS_5/tar.gz/2b7495b8535bdcb306dac29b9ded4cfb679d7e5c # 5.9.0
    URL_HASH SHA256=9f7f0080795b1635b82d9f7b084d37011866cd78365749997391ba0f9602f9fe
    DOWNLOAD_NAME cmsis-core.tar.gz
    SOURCE_SUBDIR unused)
FetchContent_Declare(cmsis_dsp
    URL https://codeload.github.com/ARM-software/CMSIS-DSP/tar.gz/d5717e454fec0337bef114a21f1d2d01d74f2701 # v1.16.2
    URL_HASH SHA256=6258f7084969eff97a70ecc93a87e14ad15667381a6b89effc6f5326a54f049f
    DOWNLOAD_NAME cmsis-dsp.tar.gz
    SOURCE_SUBDIR unused)
FetchContent_Declare(stm32f7_device
    URL https://codeload.github.com/STMicroelectronics/cmsis_device_f7/tar.gz/2352e888e821aa0f4fe549bd5ea81d29c67a3222 # v1.2.10
    URL_HASH SHA256=5777d4a3bd4976ba4ea91c9913fa6031458f574d3d973ad58986200244a6cdfd
    DOWNLOAD_NAME stm32f7-device.tar.gz
    SOURCE_SUBDIR unused)
FetchContent_MakeAvailable(cmsis_core cmsis_dsp stm32f7_device)

target_sources(${PROJECT_NAME} PRIVATE
    "${stm32f7_device_SOURCE_DIR}/Source/Templates/system_stm32f7xx.c"
    "${cmsis_dsp_SOURCE_DIR}/Source/BasicMathFunctions/arm_dot_prod_f32.c"
    "${cmsis_dsp_SOURCE_DIR}/Source/BasicMathFunctions/arm_dot_prod_q15.c")
target_include_directories(${PROJECT_NAME} SYSTEM PRIVATE
    "${cmsis_core_SOURCE_DIR}/CMSIS/Core/Include"
    "${cmsis_dsp_SOURCE_DIR}/Include"
    "${cmsis_dsp_SOURCE_DIR}/PrivateInclude"
    "${stm32f7_device_SOURCE_DIR}/Include")
target_compile_definitions(${PROJECT_NAME} PRIVATE STM32F767xx)
