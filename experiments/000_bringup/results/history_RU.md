# Предыдущие записи Experiment 000

Записи до добавления внешних осциллограмм сохранены для прослеживаемости. [Текущий отчёт](README_RU.md).

[English](history.md) · [Команды воспроизведения](../README_RU.md)

## Первоначальный аудит

В репозитории уже были материалы по плате, базовая документация и CI-проверка документов. В каталоге эксперимента находился неотслеживаемый проект STM32CubeIDE из шаблона Empty. Сохранённая конфигурация CMake использовала пакеты STM32Cube, а приложение входило в пустой цикл. Исходный проект собран в чистом каталоге с GCC 15.3.1, системным CMake 4.4.4 и Ninja 1.13.2. По отчёту линковщика ELF занимал 1064 байта Flash и 1976 байт RAM. Таблица векторов начинается с `0x08000000`.

## Наблюдения SWD

2 декабря 2026 года STM32CubeProgrammer 2.24.0 подключился в режиме Normal SWD на 4 МГц через ST-LINK с прошивкой V2J49M36. Инструмент зарегистрировал 3,21 В, идентификатор 0x451, Rev Z и 2 МиБ Flash. Чтение CPUID вернуло 0x411FC270. Windows определила COM7 как виртуальный порт ST-LINK. В предыдущем образе была заполнена таблица векторов. До записи полная копия объёмом 2 097 152 байта прочитана в локальное хранилище вне репозитория.

### Предыдущие попытки восстановления

После сеанса GDB на 16 МГц CubeProgrammer сообщил `Unable to get core ID`. Переподключение платы и попытки в режимах Hot Plug и Under Reset дали ту же ошибку. Windows по-прежнему видела виртуальный порт ST-LINK, а прошивка 16 МГц передавала отчёты по UART. Причина сбоя SWD пока неизвестна.

2 декабря 2026 года после перезапуска VS Code CubeProgrammer снова сообщил `Unable to get core ID`. OpenOCD прочитал SWD DPIDR `0x5BA02477`. Получить доступ к ядру Cortex-M7 не удалось ни напрямую, ни в режиме HLA. Прямое подключение также не удалось под аппаратным сбросом на двух скоростях адаптера и в пяти попытках, приуроченных к началу отчёта UART. Прошивка 16 МГц продолжила выдавать корректные отчёты. [Сборка OpenOCD, использованная при проверке](https://github.com/xpack-dev-tools/openocd-xpack/releases/tag/v0.12.0-7).

### После обновления ST-LINK до V2J49M36

По результатам проверки пользователя на 950 кГц напряжение составило 3,21–3,22 В. CubeProgrammer определил устройство `0x451`, Rev Z, с 2 МиБ Flash.

| Режим подключения | Результат |
| --- | --- |
| Normal | PASS |
| Under Reset | PASS |
| HotPlug | FAIL в двух попытках |

В режиме HotPlug получены ошибки `Unable to read device id from ROM table.` и `Cannot identify the device.` При последующей проверке через CLI режим Normal с программным сбросом вернул `Unable to read device id from ROM table` и `DEV_TARGET_RESET_ERR`. Under Reset с аппаратным сбросом прочитал CPUID `0x411FC270`. В этом режиме удалось записать и верифицировать образ 216 МГц.

Между отчётами UART выполняется `__WFI()`, ядро просыпается по прерыванию SysTick. Приложение и подключённая `SystemInit` оставляют `SCB->SCR.SLEEPDEEP` в состоянии после сброса, поэтому ядро входит в обычный Sleep. В исходниках нет `WFE`, перехода в Stop и настройки `DBGMCU_CR`. Для отчёта читается `DBGMCU->IDCODE`. Инициализация GPIO настраивает PB0 и PD8/PD9. PA13 (SWDIO) и PA14 (SWCLK) сохраняют функции после сброса. [Цикл ожидания](../exp000_bringup/Src/main.c#L73-L76) · [Инициализация GPIO](../exp000_bringup/Src/board.c#L70-L84) · [Назначение выводов STM32F767](https://www.st.com/resource/en/datasheet/stm32f767ig.pdf#page=79).

Состояние исполняемой программы может влиять на HotPlug. Этот режим подключается без сброса, а тактирование отладки STM32F7 в Sleep зависит от `DBGMCU_CR.DBG_SLEEP`. Значение этого бита и точное состояние ядра в момент неудачных попыток не измерялись, поэтому связь со Sleep остаётся гипотезой. HotPlug зафиксирован как известное ограничение эксперимента. Для записи проверен режим Under Reset. [RM0410, отладка в режимах энергосбережения](https://www.st.com/resource/en/reference_manual/rm0410-stm32f76xxx-and-stm32f77xxx-advanced-armbased-32bit-mcus-stmicroelectronics.pdf#page=1912) · [Режимы подключения CubeProgrammer](https://dev.st.com/stm32cube-docs/prog/2.24.0/en/docs/markup/CubeProg_Command_Lines.html).

## Проверенные сборки

| Сборка Debug в Windows | Flash, байт | RAM, байт |
| --- | ---: | ---: |
| Исходный шаблон Empty | 1 064 | 1 976 |
| Диагностика 16 МГц | 37 920 | 5 560 |
| Диагностика 216 МГц | 38 288 | 5 560 |

Размеры диагностических сборок взяты из отчёта линковщика GNU. Оба образа имеют формат ARM ELF32 little-endian и атрибут EABI hard-float. Таблица векторов остаётся по адресу `0x08000000`. Секция `.data` загружается из Flash и размещается с `0x20000000` в RAM. В объём RAM входят области кучи и стека, зарезервированные линковщиком.

В Windows использовались GCC и G++ 15.3.1, binutils 2.45.1.20260126, CMake 4.4.4 и Ninja 1.13.2. Обёртка расширения STM32CubeIDE 3.12.0 также собрала ELF для 16 МГц со своим CMake 4.4.3. Загрузка архивов средствами CMake на этом хосте зависала. Для чистых конфигураций использовались уже скачанные архивы, проверенные по закреплённым SHA-256. Инструменты найдены в локальном каталоге пакетов STM32Cube. Версия ST-LINK GDB Server 7.14.0, `arm-none-eabi-gdb` сообщил версию 16.3.90.20250906-git.

Оба режима также собраны в Ubuntu 24.04 под WSL с GCC 13.2.1, CMake 3.28.3 и Ninja 1.11.1. Использовались локальные исходники CMSIS и распакованные пакеты инструментов Ubuntu. Линковщик Ubuntu указал 32 248 байт Flash для 16 МГц, 32 616 байт для 216 МГц и 5 096 байт RAM в каждой сборке.

## Запуск на 16 МГц

CubeProgrammer записал и верифицировал ELF объёмом 37 920 байт и сбросил MCU. GDB остановился на аппаратной точке останова в `main()`. PB0 был настроен как выход. Три чтения GPIOB_ODR перед последовательными вызовами `board_toggle_led()` дали значения бита 0, 1 и 0. Маркировка ревизии платы и свечение светодиода в эту проверку не входили.

На скорости 115200 8N1 инструмент UART подтвердил десять последовательных отчётов с метками SysTick от 1045 до 10045. Настроенные SYSCLK, HCLK, PCLK1 и PCLK2 составили 16 МГц. Доступ к FPU включён, оба кэша выключены, DWT CYCCNT работает. Оба результата CMSIS-DSP совпали со скалярными эталонами. За 32 мс SysTick счётчик DWT зарегистрировал 511 967 тактов при расчётных 512 000. На настроенной частоте это 31 997 мкс. Внешним прибором частота не измерялась. [Исходный журнал UART](uart-16mhz.txt).

## Запуск на 216 МГц

2 декабря 2026 года CubeProgrammer 2.24.0 записал и верифицировал отладочный ELF объёмом 38 288 байт через Under Reset с аппаратным сбросом на 950 кГц, затем выполнил сброс MCU. UART-инструмент подтвердил десять последовательных отчётов на 115200 8N1 с метками SysTick от 1034 до 10034. Прошивка сообщила 216 МГц для SYSCLK и HCLK, 54 МГц для PCLK1 и 108 МГц для PCLK2. Доступ к FPU и DWT CYCCNT включены. Оба кэша выключены.

За 32 мс SysTick счётчик DWT зарегистрировал 6 911 919 тактов при расчётных 6 912 000. Оба скалярных произведения CMSIS-DSP совпали с эталонами. Результат float32 равен 13, необработанное значение аккумулятора Q15 равно 33 554 432. Сопоставление с SysTick проверяет время относительно настроенной частоты. Абсолютная частота в этом запуске не измерялась. [Исходный журнал UART](uart-216mhz.txt).

## Воспроизведение проверок

Команды поиска инструментов, сборки CMake, записи Flash, отладки GDB и захвата UART приведены в [руководстве эксперимента](../README_RU.md). Из корня репозитория выполните команды для проверки обоих журналов UART, тестов парсера, линтера и документации.

```powershell
python experiments/000_bringup/scripts/uart.py check --clock 16 experiments/000_bringup/results/uart-16mhz.txt
python experiments/000_bringup/scripts/uart.py check --clock 216 experiments/000_bringup/results/uart-216mhz.txt
python -m unittest discover -s experiments/000_bringup/scripts -v
python -m ruff check experiments/000_bringup/scripts tools/check_docs.py
python tools/check_docs.py
```

Локально прошли семь тестов парсера, Ruff и проверка документации. GitHub Actions настроен на хостовые проверки и кросс-сборку обоих режимов. Аппаратная проверка выполняется на подключённой плате с помощью UART-инструмента.

## Проверка тактирования, протокол 2

Все четыре варианта записаны и верифицированы через Under Reset с аппаратным сбросом на 950 кГц. Для обоих профилей GDB остановился в main(). GPIOB_ODR изменялся 0/1/0, TIM2_CNT менялся между остановками. В регистрах TIM2 подтверждены PSC, ARR и CCR1. Свечение LED и форма сигнала на контакте имели статус NOT TESTED. GDB напечатал предупреждение кодировки CP1252, точки останова и чтение памяти сработали.

| Параметр | 16 МГц | 216 МГц |
| --- | --- | --- |
| Заданный SYSCLK | 16 MHz | 216 MHz |
| SYSCLK из регистров | 16000000 Hz | 216000000 Hz |
| Внешняя оценка SYSCLK | NOT TESTED | NOT TESTED |
| Частота TIM2 | 16000000 Hz | 108000000 Hz |
| Расчётный PWM, constant / fixed | 1000 / 1000 Hz | 1000 / 6750 Hz |
| Измеренный PWM | NOT TESTED | NOT TESTED |
| Номинал опционального MCO2 / текущая настройка | 3.2 MHz / OFF | 43.2 MHz / OFF |
| Измеренный MCO | NOT TESTED | NOT TESTED |
| Расчётный DWT, 32 мс | 512000 | 6912000 |
| Средний DWT, сборка fixed | 511985 | 6911911 |
| CMSIS-DSP float32 / Q15 | PASS / PASS | PASS / PASS |
| Доступ к FPU | PASS, включён | PASS, включён |
| Состояние I-Cache / D-Cache | PASS, выключен / выключен | PASS, выключен / выключен |
| Стабильность, сборка fixed | PASS, короткий захват | PASS, 612,055 с по хосту, 622 отчёта |
| PWM на контакте / свечение LED | NOT TESTED / NOT TESTED | NOT TESTED / NOT TESTED |

### DWT

| Сборка | n | Среднее | Выборочное СКО | Минимум | Максимум | Абсолютная ошибка | Ошибка со знаком, % | Накладные расходы min/max |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 16-constant | 13 | 511968 | 0.0 | 511968 | 511968 | 32 | -0.006250000 | 63/102 |
| 16-fixed | 13 | 511985 | 0.0 | 511985 | 511985 | 15 | -0.002929688 | 63/102 |
| 216-constant | 14 | 6911984 | 0.0 | 6911984 | 6911984 | 16 | -0.000231481 | 111/149 |
| 216-fixed | 622 | 6911911 | 0.0 | 6911911 | 6911911 | 89 | -0.001287616 | 111/149 |

Для каждого отчёта измерения выполнены заново. Нулевое стандартное отклонение отражает совпадение отсчётов в этом прогоне. 622 отчёта длительного теста покрывают 621 секунду SysTick. Пропуски, ошибки парсинга, изменения параметров и неожиданные сбросы не обнаружены. Цикл HardFault останавливает UART, такого прекращения передачи не наблюдалось. SysTick и DWT используют общий источник времени. Отдельный стартовый тест реального переполнения DWT прошёл в обоих профилях.

Сборки выполнены в Windows с GCC 15.3.1, CMake 4.4.4 и Ninja 1.13.2, а также в Ubuntu 24.04 WSL с GCC 13.2.1, CMake 3.28.3 и Ninja 1.11.1. В WSL проверены оба режима PWM и вариант MCO для 216 МГц. В Windows дополнительно собран MCO для 16 МГц. Физический MCO имеет статус NOT TESTED. Для сборок использованы локальные исходники закреплённых зависимостей. Образ Flash длительного прогона совпал по SHA-256 с финальной сборкой 216-fixed.

### Материалы проверки

- 16-constant. [UART](clock-16-constant/uart.txt), [decoded reports](clock-16-constant/reports.json), [summary](clock-16-constant/summary.json), [DWT CSV](clock-16-constant/dwt.csv), [build identity](clock-16-constant/build.json).
- 16-fixed. [UART](clock-16-fixed/uart.txt), [decoded reports](clock-16-fixed/reports.json), [summary](clock-16-fixed/summary.json), [DWT CSV](clock-16-fixed/dwt.csv), [build identity](clock-16-fixed/build.json).
- 216-constant. [UART](clock-216-constant/uart.txt), [decoded reports](clock-216-constant/reports.json), [summary](clock-216-constant/summary.json), [DWT CSV](clock-216-constant/dwt.csv), [build identity](clock-216-constant/build.json).
- 216-fixed. [UART](clock-216-fixed/uart.txt), [decoded reports](clock-216-fixed/reports.json), [summary](clock-216-fixed/summary.json), [DWT CSV](clock-216-fixed/dwt.csv), [build identity](clock-216-fixed/build.json).
- GDB. [16 MHz](clock-16-fixed/gdb.txt), [216 MHz](clock-216-fixed/gdb.txt).

build.json содержит базовый Git HEAD, признак изменённого рабочего дерева, хеши исходников и SHA-256 образа Flash. Исходники этой проверки на момент захвата ещё не были закоммичены. Команды сборки, захвата и внешних измерений находятся в [методике](../clock-validation_RU.md). Плата была оставлена на 216 МГц с fixed PWM, номинально 6,75 кГц на PA0. MCO выключен.

### Команды

```text
cmake --preset <Debug or Debug-216> -B build/clock-<MHz>-<mode> -DEXP000_PWM_MODE=<constant or fixed>
cmake --build build/clock-<MHz>-<mode>
STM32_Programmer_CLI -c port=SWD mode=UR reset=HWrst freq=950 -w <matching.elf> -v -rst
ST-LINK_gdbserver -d -k --halt --frequency 950 -p 61235 -cp <CubeProgrammer bin>
GDB: target remote localhost:61235, hbreak main, continue, hbreak board_toggle_led, continue, memory reads, detach
python scripts/monitor.py --clock 216 --duration 612 --minimum-span 600 --output captures/stability-216-fixed
python scripts/monitor.py --clock <MHz> --duration 14 --minimum-span 10 --output results/clock-<variant>
```

В этом этапе изменены CMakeLists.txt, main.c и smoke.c, добавлены clock_validation.h/.c, clock_reports.py, monitor.py, external_measurement.py, save_evidence.py, report-v2.schema.json и test_clock_reports.py. Обновлены uart.py, CI-матрица PWM, руководства и обе версии отчёта. Отдельные файлы результатов перечислены выше. Внешние измерения, ревизия PCB и прямой просмотр схемы на этом этапе оставались открытыми. HotPlug остаётся неблокирующим ограничением.

Проверка документации, Ruff и все 13 тестов Python прошли локально. CI-матрица дополнена обоими режимами PWM. Запуск GitHub Actions для текущих изменений ожидает публикации.

Все 662 полных отчёта протокола 2 повторно прочитаны финальным парсером и проверены по report-v2.schema.json с помощью jsonschema 4.25.1. В исходных файлах сохранена неполная последняя строка, если захват завершился во время передачи. При чтении файла обрабатываются строки с завершающим переводом строки, как и при живом захвате.
