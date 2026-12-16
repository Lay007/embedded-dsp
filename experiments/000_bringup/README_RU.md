# Experiment 000 · Первый запуск NUCLEO-F767ZI

[English](README.md) · [Результаты](results/README_RU.md) · [Проверка тактирования и подключение приборов](clock-validation_RU.md)

Цель эксперимента включает подключение SWD, воспроизводимую сборку, периодический сигнал на GPIO и UART, два режима тактирования и проверку счётчика тактов. Минимальная проверка CMSIS-DSP выполняет по одному скалярному произведению в форматах float32 и Q15.

## Оборудование и инструменты

Используйте USB-разъём ST-LINK CN1 на плате MB1137 и кабель с линиями данных. В этом эксперименте оставьте внешние модули отключёнными. При штатной разводке LD1 подключён к PB0, а USART3 использует PD8 TX и PD9 RX с альтернативной функцией 7. Сверьте перемычки SB120/SB119 для LD1 и SB5/SB6 для виртуального порта ST-LINK на своей плате. Параметры UART: 115200 бод, 8 бит данных, без чётности, 1 стоп-бит, без управления потоком. Запишите ревизию с маркировки платы.

Прошивка находится в [exp000_bringup](exp000_bringup/CMakeLists.txt). Проект создан в STM32CubeIDE for VS Code из шаблона Empty. В проекте сохранены код запуска, скрипт линковки и закреплённые версии пакетов Cube. При первой конфигурации CMake загружает три архива по закреплённым коммитам и проверяет SHA-256 перед распаковкой. В сборку входят CMSIS-Core из релиза CMSIS_5 5.9.0, STM32F7 device v1.2.10 и CMSIS-DSP v1.16.2. В сборку входят заголовки устройства STM32, системная инициализация и два исходника DSP. В сгенерированных исходниках сохранены исходные уведомления об авторстве.

## Сборка

В VS Code откройте папку `experiments/000_bringup/exp000_bringup` с включённым расширением STM32CubeIDE for VS Code. Установите версии из Bundles Manager. Выберите пресеты Debug для конфигурации и сборки в CMake Tools. Этот пресет по умолчанию собирает режим 16 МГц. Для 216 МГц выберите Debug-216. ELF находится по пути `build/<пресет>/exp000_bringup.elf`.

В Windows начните из корня репозитория и добавьте к PATH текущей сессии PowerShell каталоги установленных GNU Tools и Ninja. Команды сохраняют оба ELF в отдельных каталогах.

```powershell
$bundles = "$env:LOCALAPPDATA/stm32cube/bundles"
$env:Path = "$bundles/gnu-tools-for-stm32/15.3.1+st.1/bin;$bundles/ninja/1.13.2+st.1/bin;$env:Path"
Set-Location experiments/000_bringup/exp000_bringup
cmake --preset Debug -B build/bringup-16
cmake --build build/bringup-16
cmake --preset Debug-216 -B build/bringup-216
cmake --build build/bringup-216
arm-none-eabi-size build/bringup-16/exp000_bringup.elf build/bringup-216/exp000_bringup.elf
arm-none-eabi-objdump -h build/bringup-216/exp000_bringup.elf
```


На Ubuntu 24.04 используйте пакеты дистрибутива. Та же процедура выполняется в CI при кросс-сборке.

```bash
sudo apt-get install --no-install-recommends git cmake ninja-build gcc-arm-none-eabi libnewlib-arm-none-eabi
cd experiments/000_bringup/exp000_bringup
cmake --preset Debug -B build/bringup-16
cmake --build build/bringup-16
cmake --preset Debug-216 -B build/bringup-216
cmake --build build/bringup-216
```


Скрипт линковки размещает код и таблицу векторов в 2 МиБ Flash начиная с `0x08000000`. Область RAM начинается с `0x20000000` и занимает 512 КиБ, включая DTCM и SRAM. Эксперимент обращается к памяти из CPU. Перед подключением DMA проверьте доступ контроллера к шине и банку памяти. Сборка использует Thumb, Cortex-M7, FPv5-D16 и аппаратный ABI для плавающей точки.

## SWD, запись и GDB

Проверьте SWD перед записью. Если во Flash уже есть прошивка, согласуйте замену и сохраните образ вне репозитория. Для устройства с 2 МиБ Flash команда CubeProgrammer `-u 0x08000000 0x200000 <backup.bin>` читает весь образ. Команды ниже запускаются из папки прошивки и используют Under Reset с аппаратным сбросом на 950 кГц. Для проверки второго режима укажите ELF из `build/bringup-216`.

```powershell
$programmer = Get-ChildItem "$env:LOCALAPPDATA/stm32cube/bundles/programmer" -Filter STM32_Programmer_CLI.exe -Recurse |
    Select-Object -First 1 -ExpandProperty FullName
& $programmer -c port=SWD mode=UR reset=HWrst freq=950 -r32 0xE000ED00 4
& $programmer -c port=SWD mode=UR reset=HWrst freq=950 -w build/bringup-16/exp000_bringup.elf -v -rst
```


Запустите сервер GDB, используя расположение CubeProgrammer из примера выше.

```powershell
$server = Get-ChildItem "$env:LOCALAPPDATA/stm32cube/bundles/stlink-gdbserver" -Filter ST-LINK_gdbserver.exe -Recurse |
    Select-Object -First 1 -ExpandProperty FullName
& $server -d -p 61234 -cp (Split-Path -Parent $programmer)
```

Во втором терминале PowerShell из папки прошивки откройте нужный отладочный ELF.

```powershell
$gdb = Get-ChildItem "$env:LOCALAPPDATA/stm32cube/bundles/gnu-gdb-for-stm32" -Filter arm-none-eabi-gdb.exe -Recurse |
    Select-Object -First 1 -ExpandProperty FullName
& $gdb build/bringup-16/exp000_bringup.elf
```

Выполните в GDB следующие команды.

```text
target remote localhost:61234
hbreak main
continue
```


Возобновите выполнение перед чтением UART. При HardFault остановитесь в GDB и выполните `p/x hardfault`, чтобы увидеть указатель стека, EXC_RETURN и регистры ошибок. Значения MMFAR и BFAR используйте при установленных битах их достоверности в CFSR.

## Сбор и проверка UART

Из корня репозитория установите pyserial, выведите список портов и прочитайте отчёты выбранного режима. Если порт не определяется однозначно, укажите `--port COMx` или `--port /dev/ttyACMx`. Для второго режима укажите `--clock 216` и отдельные выходные файлы.

```powershell
python -m pip install -r experiments/000_bringup/requirements.txt
python -m unittest discover -s experiments/000_bringup/scripts -v
python experiments/000_bringup/scripts/uart.py list
New-Item -ItemType Directory -Force experiments/000_bringup/captures
python experiments/000_bringup/scripts/uart.py capture --clock 16 --samples 10 `
    --log experiments/000_bringup/captures/16mhz.log `
    --json experiments/000_bringup/captures/16mhz.json `
    --csv experiments/000_bringup/captures/16mhz.csv
python experiments/000_bringup/scripts/uart.py check --clock 16 experiments/000_bringup/captures/16mhz.log
```


Отчёт включает DIAG, DSP, семь строк TIMING, CLOCK_CHECK и BOOT_OK. DIAG содержит CPUID, идентификатор и ревизию MCU, размер Flash, тактовые частоты, состояния FPU, кэшей и DWT. Поле `reset_flags` содержит биты источника сброса из RCC_CSR до их очистки. BOOT_OK передаёт настроенную частоту HCLK и метку времени SysTick.

## Проверки хоста Experiment 003

Запускайте из корня репозитория после изменения парсера петли или дополнительных средств исследования щупа. Эти проверки не обращаются к плате и не программируют её. Рисунки требуют `experiments/003_dac_adc/requirements-plots.txt`, живой захват требует его `requirements.txt`. Команды захвата находятся в [дополнительном руководстве](../003_dac_adc/scope_study_RU.md).

```powershell
python experiments/003_dac_adc/scripts/generate_stimuli.py --verify
python -m unittest discover -s experiments/003_dac_adc/scripts -v
python experiments/003_dac_adc/scripts/analyze_loopback.py --model --output experiments/003_dac_adc/captures/model
$bundles = "$env:LOCALAPPDATA/stm32cube/bundles"
$env:Path = "$bundles/gnu-tools-for-stm32/15.3.1+st.1/bin;$bundles/ninja/1.13.2+st.1/bin;$env:Path"
cmake -S experiments/003_dac_adc -B experiments/003_dac_adc/build/target -G Ninja
cmake --build experiments/003_dac_adc/build/target
arm-none-eabi-size experiments/003_dac_adc/build/target/exp003_dac_adc.elf
python tools/check_docs.py
```

Для независимой проверки без платы запустите в отдельном окружении Python 3.12 с NumPy той же версии, что и в CI. Проверка также прошла на Python 3.13 с NumPy 2.5.3. Сборка выше не записывает Flash.

```powershell
python -m pip install numpy==1.26.4
python experiments/003_dac_adc/scripts/audit_scope.py
```

## Ожидаемые значения тактирования

| Режим | SYSCLK/HCLK | PCLK1 | PCLK2 | Такты ожидания Flash |
| --- | ---: | ---: | ---: | ---: |
| HSI | 16 МГц | 16 МГц | 16 МГц | 0 |
| HSI + PLL | 216 МГц | 54 МГц | 108 МГц | 7 |

В режиме 216 МГц используются HSI, PLLM=16, PLLN=432, PLLP=2, PLLQ=9, шкала напряжения 1 и OverDrive. Семь тактов ожидания Flash применяются при 2,7–3,6 В. Проверьте питание платы перед запуском этого режима. Прошивка рассчитывает частоты из регистров и номинала HSI.

## Проверка счётчика и DSP

Прошивка включает DWT CYCCNT и проверяет, что счётчик увеличивается. Беззнаковое вычитание учитывает переход через ноль для интервалов короче периода 32-разрядного счётчика, около 268,4 с при 16 МГц или 19,9 с при 216 МГц. Для перевода тактов во время используется настроенная частота ядра.

Каждая нагрузка выполняется 32 раза с включённым прерыванием SysTick. Состояние кэшей попадает в отчёт. Пустой замер определяет стоимость вызова и чтения счётчика. Эти накладные расходы остаются в результатах. Прошивка сохраняет все 32 отсчёта и выводит минимум, нижнюю медиану, p95 и p99 по методу ближайшего ранга, максимум. Тесты NOP, целочисленной арифметики, float32 и float64 выполняют по 64 итерации. Прошивка передаёт UART после измерений. В протоколе 2 каждый отчёт выполняет измерения заново. Ранние журналы без версии содержат результаты стартового прогона. Для интервала SysTick в 32 мс допустимое отклонение составляет 2% от расчётного числа тактов. Оба таймера используют тактирование ядра. Для независимой проверки частоты используйте MCO или GPIO и измерительный прибор.

Скалярные произведения используют четыре отсчёта с точно представимыми числами float32 и знаковыми целыми Q15. Ожидаемый результат float32 равен 13. В UART передаётся значение 104 после умножения на 8. Для Q15 ожидается значение 33554432 в 64-разрядном аккумуляторе формата 34.30. Прошивка сравнивает оба результата с простыми скалярными реализациями.

## Типовые ошибки

В пакете Newlib Ubuntu 24.04 на CI может отсутствовать `PRId64`, несмотря на подключённый `<inttypes.h>`. Телеметрия Q63 использует стандартный формат `%lld` с аргументами `long long`. Исправление переносимости сборки сохраняет аппаратные записи без изменений. См. [проверки и воспроизведение CI](../../docs/ci_RU.md).

- HotPlug завершается ошибкой идентификации. Используйте Under Reset с аппаратным сбросом на 950 кГц. [Наблюдения SWD](results/README_RU.md).
- Цель не видна по SWD. Проверьте напряжение, кабель CN1 и перемычки между ST-LINK и MCU. Закройте другие сеансы отладки.
- UART молчит. Убедитесь, что выбран порт ST-LINK. Закройте другие терминалы, проверьте маршрутизацию PD8/PD9 и возобновите выполнение либо сбросьте MCU.
- UART показывает другую частоту. Проверьте, какой ELF записан. Воспроизведите запуск на 16 МГц, затем проверьте питание, OverDrive и задержку Flash для 216 МГц.
- Сборка не находит GCC или Ninja. Проверьте версии пакетов и PATH той оболочки, в которой запущен CMake. При смене инструментов используйте новый каталог сборки.
- Загрузка зависимостей зависает. Возьмите ссылки и SHA-256 из [dependencies.cmake](exp000_bringup/cmake/dependencies.cmake). Проверьте и распакуйте архивы и укажите каталоги переменными CMake `FETCHCONTENT_SOURCE_DIR_CMSIS_CORE`, `FETCHCONTENT_SOURCE_DIR_CMSIS_DSP` и `FETCHCONTENT_SOURCE_DIR_STM32F7_DEVICE`.

## Справочные материалы

- [UM1974, плата MB1137 и паяные перемычки](https://www.st.com/resource/en/user_manual/dm00244518-stm32-nucleo-144-boards-mb1137-stmicroelectronics.pdf#page=27)
- [RM0410, регистры и тактирование STM32F76xxx/STM32F77xx](https://www.st.com/resource/en/reference_manual/rm0410-stm32f76xxx-and-stm32f77xxx-advanced-armbased-32bit-mcus.pdf)
- [UM1905, пример ST с OverDrive и семью тактами ожидания Flash](https://www.st.com/resource/en/user_manual/um1905-description-of-stm32f7-hal-and-lowlayer-drivers-stmicroelectronics.pdf#page=30)

## Проверки регистратора запуска

Отдельное [исследование Startup Transient](../004_dac_adc_startup/README_RU.md) использует существующую прошивку Experiment 003. Тесты имитируют события хоста без платы. Для регистрации с платой нужна уже используемая библиотека pyserial.

```powershell
python -m unittest discover -s experiments/004_dac_adc_startup -v
python -m ruff check experiments/004_dac_adc_startup
python tools/check_docs.py
```
