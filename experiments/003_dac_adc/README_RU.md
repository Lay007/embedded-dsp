# Experiment 003: переменный сигнал в петле DAC/АЦП

[English](README.md) · [Инженерный план](plan_RU.md) · [Результаты](results/README_RU.md)

Непрерывный участок входа и выхода существующего FIR на 31 коэффициент захватывается с использованием DAC MCU и внешней перемычки. [План](plan_RU.md) и [контракт](contract.json) определяют гипотезы, сигналы, порядок, критерии и ограничения до реализации.

Пользователь подтвердил свободные PA4/CN11-32 и PA0/CN11-28 и согласовал выбор. При подготовке перемычка остаётся отключённой. Физическое соединение и замена Flash для этого эксперимента пока не выполнены.

## Сборка и хостовая проверка

Используются закреплённые код запуска/тактирование/DWT из Experiment 000 и неизменённые владение буферами, передатчик UART и линкер SRAM1 из Experiment 002. Новый код управляет DAC, внешним запуском АЦП и захватом полного участка. Семь тестов Python проверяют независимый эталон, фазовую задержку, разомкнутый вход, допустимый сдвиг источника, хеши и повреждённые записи протокола/выхода.

Из корня репозитория:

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

Тесты и модель используют только стандартную библиотеку Python; поддерживается также Python 3.12+ в Linux/WSL. Для локальных зависимостей CMake задайте три каталога `FETCHCONTENT_SOURCE_DIR_*` из [Experiment 000](../000_bringup/README_RU.md). Зафиксированные [сигналы и происхождение](../../tests/vectors/003_dac_adc/README_RU.md) нельзя перегенерировать ради сокрытия ошибки реализации. MODEL явно маркируется и не заменяет аппаратное свидетельство.

## Соединение и аппаратный захват

Выводы согласованы, но разрешение на Flash и физическая готовность ещё ожидаются отдельно. После одобрения конкретной сборки отключите питание USB и соедините **CN11-32 (PA4, DAC_OUT1) с CN11-28 (PA0, ADC1_IN0)**. Оба контакта чётные на CN11; перед отсчётом найдите контакт 1 по маркировке платы/руководству. Не используйте контакт питания. Для первого захвата снимите с этих выводов модули и щупы, затем верните USB-питание ST-LINK CN1 и подтвердите готовность. Земля на одной плате общая; вторая перемычка не требуется. [UM1974, таблица 21](https://www.st.com/resource/en/user_manual/dm00244518-stm32-nucleo-144-boards-mb1137-stmicroelectronics.pdf#page=70).

Через проверенный Under Reset / аппаратный сброс / 950 кГц запишите и верифицируйте `build/target/exp003_dac_adc.elf`. Прошивка ждёт `R` в UART; в ожидании выход DAC выключен. После `R` каждый случай сохраняет 4096 пар в RAM, останавливает таймер/DMA и передаёт 64 последовательных пакета. АЦП останавливается на 64-й реальной границе блока. Таймаут захвата в одну секунду и счётчики ошибок отклоняют неполный захват. Ошибки DMA источника/АЦП и опустошение DAC сохраняются; TC от остановки не считается полученными данными.

```powershell
python -m pip install -r experiments/003_dac_adc/requirements.txt
python experiments/003_dac_adc/scripts/analyze_loopback.py --port COMx --output experiments/003_dac_adc/captures/hardware --elf experiments/003_dac_adc/build/target/exp003_dac_adc.elf
python experiments/003_dac_adc/scripts/analyze_loopback.py --input experiments/003_dac_adc/captures/hardware/uart.ndjson --output experiments/003_dac_adc/captures/replay --elf experiments/003_dac_adc/build/target/exp003_dac_adc.elf
```

Замените COMx фактическим портом VCP. Исходный живой захват сохраняется и при неуспешной проверке. Принятый каталог содержит полный вход/выход, сводку численного сравнения/отклика/времени и хеши исходников/сборки. Одного флага `pass` транспортной проверки MCU недостаточно: хост отдельно проверяет структуру физического сигнала и весь численный участок. Аппаратный результат пока не заявляется.

Необязательный рисунок после принятого физического прогона:

```powershell
python -m pip install -r experiments/003_dac_adc/requirements-plots.txt
python experiments/003_dac_adc/scripts/plot_loopback.py --input experiments/003_dac_adc/captures/hardware/uart.ndjson --output experiments/003_dac_adc/captures/figures
```

Скрипт отклоняет MODEL и записывает хеши исходных данных/рисунков и версии построения. Сравниваются полученный вход и выход MCU; оси показывают нормированные коды и номинальную частоту, а не калиброванные вольты/герцы. Критерии и ограничения приведены в [плане](plan_RU.md).
