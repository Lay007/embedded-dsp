# Эксперимент 005: побитово точный FIR от C++ до Cortex-M7 и FPGA

[English](README.md) · [План](plan_RU.md) · [Численный контракт](numeric_contract_RU.md) · [Отчёт](report_RU.md) · [Состояние](status_RU.md) · [План измерений](hardware_plan_RU.md)

Одно определение FIR в Q1.15 проверяется в переносимом C, C++, CMSIS-DSP, инструкциях DSP Cortex-M7 и SystemVerilog. Каждый выход сравнивается как целое число. Реализации с другим контрактом округления сравниваются со своим эталоном.

**Состояние.** Завершены проверки на ПК, симуляция RTL, эмуляция Cortex-M7 и трассировка out-of-context. Прошивка эксперимента 005 на плате не запускалась, поэтому измеренных тактов в этом эксперименте пока нет.

## Состав

| Путь | Содержание |
| --- | --- |
| [numeric_contract_RU.md](numeric_contract_RU.md) | Уравнение, профили округления, разрядность аккумулятора, составляющие ошибки |
| [векторы](../../tests/vectors/005_bit_exact_fir/README_RU.md) | Снимок 40 сценариев из cpp-dsp-showcase, закреплённый по SHA-256 |
| `src/` | Общий для ПК и платы набор тестов, прошивка для измерений |
| `scripts/vectors.py` | Проверка lock-файла и независимый целочисленный пересчёт |
| `scripts/analyze.py` | Повторная проверка записей NDJSON на ПК |
| `scripts/emulate_m7.py` | Запуск ARM-образа в Unicorn |
| `scripts/numeric_study.py` | Смещение и спектр округления, обработка записей эксперимента 003 |
| `scripts/rounding_study.py` | Зависимости от параметров и контрпримеры для правил округления половин |
| `scripts/mutation_test.py` | Вносит дефекты во временные копии и называет обнаружившие их тесты |
| [hardware_plan_RU.md](hardware_plan_RU.md) | Этапы, сопоставимость с экспериментом 001 и порядок работы с платой |
| `results/` | Машиночитаемые сводки |
| [fir_q15_dual.c](../../algorithms/fir/fir_q15_dual.c) | Ядро с двумя MAC на инструкцию, соблюдающее контракт |

RTL и testbench находятся в zynq-sdr-course: `blocks/block_05_fpga_hdl_flow/rtl/fir_q15_stream.sv`.

## Методика проверки

1. Генератор в cpp-dsp-showcase вычисляет точные аккумуляторы и округляет их как дроби. Семь прежних сценариев обязаны воспроизвести существующие CSV.
2. `vectors.py` пересчитывает всё транспонированным FIR и округлением на сдвигах.
3. Набор на C прогоняет пять ядер на 40 сценариях и 11 размерах блока, каждый дважды. Перед каждым прогоном состояние содержит ненулевые данные, которые обязана очистить инициализация.
4. `analyze.py` сам вычисляет ожидаемый хеш выхода, поэтому ошибка сравнения на устройстве не может выдать успех. Выходы float32 передаются полностью для одного размера блока и проверяются по границе ошибки; для остальных размеров хеш должен совпасть.
5. Отрицательный контроль использует неверное правило округления и должен ошибиться ровно в предсказанном числе отсчётов.

Анализатор принимает запись, только если программа завершилась с кодом 0, все обязательные поля имеют нужный тип и есть обе проверки CMSIS, требуемые для этой сборки. Каталог результата всегда описывает последнюю попытку: `raw.ndjson`, `stderr.txt` и `summary.json` с состоянием `PASS`, `FAIL` или `INCOMPLETE`, причиной и SHA-256 исходной записи. Коды завершения: 0, 1 и 3. Команда `analyze.py --verify --output DIR` пересчитывает сохранённый PASS по исходной записи.

Для первого несовпадения выводятся номер отсчёта, входное окно, коэффициенты, аккумулятор, ожидаемое и фактическое значения, ошибка в LSB.

## Сценарии

В `manifest.json` для каждого сценария записаны назначение, seed, размеры, число ties и контрольная сумма.

| Требование | Сценарии |
| --- | --- |
| Импульс, ступень, положительный и отрицательный DC | `impulse`, `step`, `dc_positive`, `dc_negative` |
| Один и два тона | `tone`, `two_tone` |
| Случайные сигнал и коэффициенты с фиксированным seed | `random_1` … `random_127`, `random_lowpass` |
| Чередование полной шкалы | `alternating`, `alternating_rails` |
| Положительное и отрицательное насыщение | `saturate_positive`, `saturate_negative`, `rail_ties` |
| Границы half-LSB | `half_lsb`, `half_lsb_near`, `rail_ties`, `ties_dense`, `legacy_ties` |
| Нагрузка аккумулятора и взаимная компенсация | `accumulator_max_*`, `accumulator_min_127`, `cancellation`, `legacy_wide_sum` |
| Переходы между блоками | `block_boundary` и все сценарии при всех размерах блока |
| Сброс и начальное состояние | второй проход каждого сценария |
| Асимметричные коэффициенты, 31 коэффициент | `impulse`, `legacy_stream`; `random_31` и сценарии с ФНЧ |
| Нулевой вход, нулевые коэффициенты, -32768 | `zero_input`, `zero_taps`, `endpoint` |
| Вход короче фильтра | `short_input` |

## Воспроизведение на ПК

Нужны Python 3.12+, CMake 3.20+ и GCC, Clang или MSVC. При первой конфигурации загружается закреплённый архив CMSIS-DSP. Из корня репозитория:

```sh
cmake -S experiments/005_bit_exact_fir -B experiments/005_bit_exact_fir/build/host -DEXP005_SANITIZE=ON
cmake --build experiments/005_bit_exact_fir/build/host --config Release
ctest --test-dir experiments/005_bit_exact_fir/build/host -C Release --output-on-failure
```

Для MSVC уберите `-DEXP005_SANITIZE=ON`. Опция `-DEXP005_CMSIS_HOST_UNROLL=ON` воспроизводит дефект программной замены в CMSIS-DSP 1.16.2, описанный в отчёте; тест `kernels` при этом должен упасть.

Исследования округления, мутационный тест и межрепозиторная проверка:

```sh
python -m pip install -r experiments/005_bit_exact_fir/requirements.txt
python experiments/005_bit_exact_fir/scripts/numeric_study.py experiments/005_bit_exact_fir/results/numeric_study.json --check
python experiments/005_bit_exact_fir/scripts/rounding_study.py experiments/005_bit_exact_fir/results/rounding_study.json --check
python experiments/005_bit_exact_fir/scripts/mutation_test.py
python experiments/005_bit_exact_fir/scripts/vectors.py --source ../cpp-dsp-showcase
```

Чтобы принять новый набор векторов, закоммитьте его в cpp-dsp-showcase и выполните последнюю команду с `--sync`. Для снимка в zynq-sdr-course повторите её с `--directory`.

## Прошивка и эмуляция

Настройка ARM-тулчейна описана в [эксперименте 001](../001_fir/README_RU.md).

```sh
cmake -S experiments/005_bit_exact_fir -B experiments/005_bit_exact_fir/build/target-216 -G Ninja -DEXP005_TARGET=ON
cmake --build experiments/005_bit_exact_fir/build/target-216
cmake -S experiments/005_bit_exact_fir -B experiments/005_bit_exact_fir/build/emulation -G Ninja -DEXP005_TARGET=ON -DEXP005_EMULATION=ON
cmake --build experiments/005_bit_exact_fir/build/emulation
python experiments/005_bit_exact_fir/scripts/emulate_m7.py experiments/005_bit_exact_fir/build/emulation/exp005_fir.elf raw.ndjson
python experiments/005_bit_exact_fir/scripts/analyze.py --input raw.ndjson --output experiments/005_bit_exact_fir/build/emulation/checks
```

У модели Cortex-M7 в Unicorn нет FPU двойной точности. Поэтому образ для эмуляции использует программный `double`, нужный только проверяющему коду. Эмулятор выполняет и код измерений. Счётчик тактов в нём просто возрастает на единицу, поэтому времени в этих записях нет: они показывают, что все измеряемые выходы верны. Дизассемблированный код всех пяти ядер в обоих образах одинаков.

## Запуск на плате (не выполнялся)

Порядок описан в [плане измерений](hardware_plan_RU.md). Нужны разрешение, копия Flash и повторное измерение эксперимента 001; только после этого можно использовать такты Q15.

Прошивка повторяет полный кадр: численные проверки, затем в каждой серии по 1000 измеренных вызовов после восьми прогревочных. Серии `q15_taps` содержат пустой вызов и пять ядер при блоках 16, 32, 64, 128 и 256; используется ФНЧ эксперимента 001, квантованный в Q1.15. Серии `exp001` берут исходные коэффициенты float и шум при 16, 64 и 128 отсчётах. Контрольную сумму всех измеряемых выходов ПК вычисляет заново. `-DEXP005_CACHES=ON` собирает отдельный вариант с включёнными кэшами; сравнивать его с экспериментом 001 нельзя.
