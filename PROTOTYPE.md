# Проверка GigaAM-v4

## Окно Hearer

На компьютере с настроенным окружением откройте PowerShell в папке проекта:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\start-hearer.ps1
```

На новом Intel-ноутбуке стартовый скрипт сам вызовет `intel-laptop.ps1 -SetupOnly`, установит зависимости в `.venv-intel` и откроет окно. Модель скачивается при первом распознавании. Отдельный тест GPU и записи по-прежнему можно запустить через `intel-laptop.ps1` без `-SetupOnly`.

Нажмите «Запись», затем «Остановить». В окне появляются готовые блоки текста с отметками времени и источниками «Я» и «Участники». «Копировать весь текст» доступно во время записи. Встреча сохраняется в `results\meeting-*`. Кнопка «Открыть папку» ведёт к WAV, отчёту захвата и `transcript.txt`.

Окно использует устройства Windows по умолчанию. При отсутствии микрофона остаётся системная дорожка и появляется предупреждение. Прототип распознаёт восьмисекундные фрагменты, поэтому задержка зависит от устройства и первый блок может ждать загрузку модели. Фраза на границе фрагментов может разделиться на две реплики. После остановки оставшийся звук обрабатывается в фоне.

Чтобы проверить только системный звук, запустите окно с `-SystemOnly`, затем включите звук на устройстве вывода Windows по умолчанию.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\start-hearer.ps1 -SystemOnly
```

Для диагностики запуска записи откройте `capture.log` в папке последней встречи. Если двухдорожечный захват завершается до начала записи, окно показывает предупреждение и пробует открыть только системную дорожку.

## Установка и проверка на ноутбуке с Intel Iris Xe

Перенесите файлы проекта, включая папку `testdata`, на ноутбук с актуальным драйвером Intel Graphics. Чтобы использовать уже загруженные веса и экспорт ONNX, дополнительно скопируйте `.cache\gigaam`. Папки `.venv` и `.venv-intel` между компьютерами копировать не нужно.

Откройте PowerShell в папке проекта и выполните:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\intel-laptop.ps1
```

Скрипт установит Python 3.11 и FFmpeg через WinGet, если их нет, и подготовит отдельное окружение `.venv-intel` с CPU-сборкой PyTorch, OpenVINO и PyAudioWPatch. На первую установку и загрузку весов потребуется интернет. Тест GigaAM-v4 RNNT запускается на Intel GPU. Если тест GPU завершится ошибкой, скрипт всё равно попробует записать звук и сообщит об ошибке GPU в конце.

После обратного отсчёта говорите в микрофон и воспроизведите звук через выбранный выход Windows. По умолчанию запись длится 30 секунд. Параметр `-Seconds 60` задаёт другую длительность, `-Audio .\speech.wav` подставляет свой образец для теста распознавания. Для выбора устройств есть `-Mic` и `-Loopback` с индексами из списка WASAPI.

Результаты каждого запуска находятся в новой папке `results\intel-*`. Отчёт `iris.json` содержит название GPU, текст и время распознавания. В подпапке `capture` лежат `microphone.wav`, `system.wav` и статистика записи `capture.json`.

## Ручная установка на ПК с NVIDIA

Для CUDA-режима нужен совместимый драйвер NVIDIA. Для сборки PyTorch 2.8 с CUDA 12.8 отдельная установка CUDA Toolkit не нужна.

На чистом ПК сначала установите зависимости через `intel-laptop.ps1 -SetupOnly`. Затем установите CUDA-сборку в то же окружение. Если вы уже настроили `.venv` вручную и папки `.venv-intel` нет, замените путь к Python в командах.

```powershell
.\.venv-intel\Scripts\python.exe -m pip install 'torch==2.8.0+cu128' 'torchaudio==2.8.0+cu128' --extra-index-url https://download.pytorch.org/whl/cu128
.\.venv-intel\Scripts\python.exe -c "import torch; print(torch.__version__, torch.version.cuda); print(torch.ones(1, device='cuda'))"
```

Для запуска файлового теста из PowerShell используйте Python из своего окружения:

```powershell
.\.venv\Scripts\python.exe -X utf8 prototype.py '.\testdata\smoke-ru.wav' --output '.\results\smoke-rnnt.json'
.\.venv\Scripts\python.exe -X utf8 prototype.py 'F:\recordings\meeting.wav' --model v4_rnnt --output '.\results\rnnt.json'
.\.venv\Scripts\python.exe -X utf8 prototype.py 'F:\recordings\meeting.wav' --model v4_ctc --output '.\results\ctc.json'
```

Для своих записей подставьте путь к файлу. Нужны FFmpeg и FFprobe в PATH. При первом запуске каждой модели веса загружаются в `.cache\gigaam`.

## Выбор движка

`--device auto` используется по умолчанию. Прототип проверяет CUDA, затем пытается собрать графы OpenVINO для обнаруженного Intel GPU и при недоступности этих вариантов загружает модель PyTorch на CPU. Переход на следующий движок происходит при ошибке инициализации. Выбранный вариант записывается в поле `backend` отчёта. Явный выбор через `--device cuda`, `--device openvino` или `--device cpu` требует успешной инициализации выбранного движка.

```powershell
.\.venv\Scripts\python.exe -m pip install 'openvino==2026.5.1' 'PyAudioWPatch==0.2.12.9'
.\.venv\Scripts\python.exe -X utf8 prototype.py testdata\smoke-ru.wav --device auto --output results\auto.json
.\.venv\Scripts\python.exe -X utf8 prototype.py testdata\smoke-ru.wav --device openvino --output results\iris.json
```

Для Intel-ноутбука установите CPU-сборку PyTorch и актуальный драйвер Intel Graphics. При первом запуске OpenVINO прототип экспортирует модель и VAD в `.cache\gigaam\onnx`. Повторные запуски используют эти файлы. `--device openvino --openvino-target CPU` проверяет экспорт и распознавание на компьютере без Intel GPU.

## Запись через WASAPI

```powershell
.\.venv\Scripts\python.exe -X utf8 record.py --list
.\.venv\Scripts\python.exe -X utf8 record.py --seconds 60 --output results\meeting-01
```

По умолчанию выбираются микрофон и выход Windows. Для выбора из списка добавьте `--mic <индекс>` и `--loopback <индекс>`. Запустите звонок или воспроизведение на выбранном выходе. Ctrl+C завершает запись раньше срока. Выходная папка должна быть новой.

В папке появятся `microphone.wav`, `system.wav` и `capture.json`. WAV пишутся на диск по мере захвата. Дорожки имеют общий нулевой момент, сохраняют родную частоту дискретизации и число каналов. Прототип использует времена пакетов PortAudio и дополняет промежутки тишиной. Отчёт показывает количество записанных и дополненных кадров и ошибки обратных вызовов. Точность зависит от временных оценок WASAPI и требует проверки на целевой гарнитуре.

В отчёте `real_time_factor` — время обработки, делённое на длительность записи. Значение ниже 1 означает обработку быстрее длительности записи. Время загрузки моделей измеряется отдельно и при первом запуске включает скачивание. `peak_allocated_mib` показывает память, выделенную PyTorch, без учёта видеосвязи и других приложений.

Два пути в одной команде обрабатываются последовательно с одной загрузкой модели. Это позволяет измерить суммарную нагрузку для двух дорожек. Для оценки качества сравните отчёты RNNT, CTC и Meetily на одной записи длительностью 10–15 минут.
