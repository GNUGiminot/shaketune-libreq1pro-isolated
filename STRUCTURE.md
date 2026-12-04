# Назначение

Изолировать анализ ShakeTune от Python-среды LibreQ1Pro без изменения глобального NumPy и системных служб.

- upstream/, upstream.tar.gz, upstream-version.json — закреплённые оригинальные исходники.
- shaketune/ — адаптированный измерительный код и исходные вычислительные модули.
- isolated_worker.py — отдельный процесс анализа/сжатия.
- offline/ и requirements-frozen.txt — полные закреплённые зависимости.
- install.sh, activate.sh, start.sh, stop.sh — автономная установка и ограниченное управление.
- tests/ — проверки без принтера.
- fixtures/ — реальные исходники анализа Klipper для теста на NUC, не конфигурация устройства.
- artifacts/ — результаты проверок и сборки; не пользовательская печать.
- conversations/ — краткий экспорт задания без токенов.

- shaketune/isolated_runtime.py — стандартная библиотека: выбор отдельного Python и очистка окружения.
- shaketune/helpers/measurement_data.py — проверка записей, кадров сжатия и всего набора входных файлов.
- verify_offline.py — проверка целостности поставляемых wheels без установки.
- prepare_validation.py, offline/bootstrap/ — подготовка Linux-среды тестирования без сети/ensurepip.
- tests/test_reliability.py, tests/test_vibrations_worker.py — ошибки записи, таймауты и синтетический профиль CoreXY.
- artifacts/offline-*-tests.txt — фактические протоколы; офлайн-архив 0.2.0 и его SHA256.

- `README.en.md`, `docs/images/` — публичные инструкции и реальные изображения для GitHub.
