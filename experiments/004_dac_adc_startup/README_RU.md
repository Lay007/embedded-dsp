# Experiment 004 DAC/ADC Startup Transient

[English](README.md) · [План](plan_RU.md) · [Ревизия последовательности](sequence_review_RU.md) · [Результаты пилотов](pilot_results_RU.md) · [Независимая регистрация USART3](usart3_observation_RU.md)

Хостовые средства используют существующую прошивку Experiment 003. Основные измерения ожидают разбора пилотов. Контракт и исторические данные Experiment 003 сохранены.

Регистратор записывает UTC и монотонное время хоста, исчезновение/появление порта, попытки открытия, смещения байтов, ready, подтверждение оператора и передачу R. Для каждой попытки нужен новый каталог. Живая работа требует pyserial из зависимостей Experiment 003. Команды сборки и тестов парсера находятся в [Experiment 000](../000_bringup/README_RU.md#проверки-регистратора-запуска).

Запускать из корня репозитория с фактической схемой и текущим портом ST-LINK. Сохранённый файл соединений относится к подтверждению этого сеанса и не подтверждает новую сессию.

```powershell
python experiments/004_dac_adc_startup/startup.py pilot --kind power --port COMx --connection experiments/004_dac_adc_startup/connection.json --output experiments/004_dac_adc_startup/captures/pilot/power-NNN --capture
```

Выполнять физическое действие только после сообщения ARMED. После подтверждения оператора во втором терминале создать отметку. Её время относится к получению подтверждения хостом.

```powershell
python experiments/004_dac_adc_startup/startup.py mark --folder experiments/004_dac_adc_startup/captures/pilot/power-NNN
```

Для отдельного пилота RESET выбрать kind reset и новый каталог reset-NNN, сохраняя питание CN1. Без --capture выполняется только наблюдение готовности. Пропуск ready останавливает попытку без R. Задержка команды равна 1 с после выполнения условий ready и подтверждения оператора. Интервал ready–R также включает ожидание подтверждения и сохраняется в журнале, он не равен фиксированной 1 с.

Подготовить расписание основной серии без обращения к плате.

```powershell
python experiments/004_dac_adc_startup/startup.py prepare --connection experiments/004_dac_adc_startup/connection.json --output experiments/004_dac_adc_startup/captures/main/series-NNN
```

После разбора пилотов команда события выполняет три R на одном открытом порте. Расписание из двадцати событий чередует питание и RESET, по десять каждого типа. Для каждого события нужны физическое действие по инструкции и отдельная отметка. Отказ блокирует следующее событие. Первое событие питания задаёт исходное ожидание команды. До разрешения вопроса наблюдаемости ready после питания основную серию не начинать.

```powershell
python experiments/004_dac_adc_startup/startup.py event --series experiments/004_dac_adc_startup/captures/main/series-NNN --index 1 --port COMx --reviewed-pilots
python experiments/004_dac_adc_startup/startup.py analyze --events experiments/004_dac_adc_startup/captures/pilot/power-NNN experiments/004_dac_adc_startup/captures/pilot/reset-NNN --output experiments/004_dac_adc_startup/captures/pilot/summary-NNN
```

uart.bin содержит все полученные байты, включая данные до взведения и повреждённые строки. events.ndjson задаёт смещения в этом потоке. Каталоги команд сохраняют UART и диагностику 003, первые 64 значения, поздний/полный остаток и исходную приёмку. manifest.json содержит хеши исходников/артефактов и причины отказа. Неполный прогон сохраняет полученные данные. Времена хоста не устанавливают физический фронт RESET, время готовности MCU, полный разряд и причину аналогового выброса. Запрошенные DTR/RTS записаны, электрическое поведение не измерено.
