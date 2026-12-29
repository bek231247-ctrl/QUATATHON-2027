# TRACE Lite

> **«Follow the money. Reveal the network. Protect the people.»**

Веб-прототип для банковского аналитика: загрузка CSV с транзакциями, обнаружение подозрительных операций, объяснимый риск-скоринг **0–100** (1–3 причины простыми словами), агрегация графа связей между счетами и экспорт `results.csv`.

---

## 1. Архитектура

| Папка | Статус | Зона ответственности |
| :--- | :--- | :--- |
| `backend/` | Готов (`main`) | FastAPI + Pydantic v2 + stdlib multipart parser: валидация и нормализация CSV (схема `CASE.md` и обратная совместимость с `contracts/api.json` v0.1.0), агрегация счетов и рёбер графа, REST API (`GET /health`, `POST /api/analyze`, `GET /api/results.csv`, `POST /api/results/save`), CORS (`*`), in-memory кэш запусков (до 20 последних), детерминированный fallback при ошибке движка. |
| `fraud_engine/` | Готов и интегрирован (`main`, v2.2) | Только стандартная библиотека Python. Объяснимые детерминированные правила риска на шкале **0–100** (`low`: `0–39`, `medium`: `40–69`, `high`: `70–100`, порог тревоги `70`), 1–3 русские причины на транзакцию и счёт. Два собственных признака: `CYCLE_RETURN` (кольцевой возврат денег за 3–5 переводов в пределах 48 ч, суммы ±30%) и `SPLIT_AND_MERGE` (сумма разделилась между 2+ счетами и снова собралась на одном), а также `RELAY_CHAIN` (окно до 6 ч, допуск комиссии мула до 20%), `COLLECT_AND_FORWARD` (окно до 48 ч), `COLLECT_SOURCE`, `PASS_THROUGH_TRANSIT`, `PASS_THROUGH_SOURCE`, `AMOUNT_SPIKE`, `STRUCTURING_THRESHOLD`, `SPLIT_PAYMENT`, `NEW_RECIPIENT`, `BURST_TRANSFERS`, `NIGHT_SERIES`, `FAN_IN_RECEIVER`, `NIGHT_OPERATION`, `NEW_ACCOUNT_HIGH_VALUE`, `NEW_ACCOUNT_TRANSIT` и модель Isolation Forest (`MODEL_ANOMALY`, до 12 баллов). |
| `frontend/` | Готов (`main`) | React + TypeScript + Vite + Tailwind. Загрузка CSV с проверкой, `Обзор` с блоком «Что нашли» по схемам, `Операции`, `Граф` с повтором цепочек (включая `SPLIT_AND_MERGE`) и подсветкой сообществ, `Экспорт`, панель расследования (статусы, заметка, черновик ИИ-ассистента, `.md`/`.json`/PDF), адаптив под мобильные экраны (375 px) и демо-режим без сервера. Подробнее: `frontend/README.md`. |
| `contracts/` | Зафиксирован (`v0.1.0`) | Общий контракт API (`contracts/api.json`) и опциональный `sample_transactions.csv`. |

### Основные REST-эндпоинты

- `GET /health` — статус сервера, `risk_scale: "0-100"`, `alert_threshold: 70`, `fraud_engine_connected: true`, `sample_file_present`.
- `POST /api/analyze[?save_results=true]` — принимает `multipart/form-data` (поле `file`) или JSON `{"use_sample": true}`; возвращает `job_id`, `summary` (включая `total_amount`), `transactions`, `accounts` (с `risk_level` и `reasons`) и `edges`.
- `GET /api/results.csv[?job_id=...]` — скачивает `results.csv` (`transaction_id,risk_score`).
- `POST /api/results/save[?job_id=...]` — сохраняет `results.csv` в корень репозитория (также принимает JSON `{"job_id": "..."}`).

---

## 2. Быстрый запуск с нуля

### Запуск в два клика (Windows)
В корне репозитория лежит портативный скрипт `start_trace_lite.bat`:
- автоматически находит Python (`.venv` → `python` → `py -3`) и `npm.cmd`;
- при первом запуске сам доустанавливает недостающие зависимости (`backend/requirements.txt` и `frontend/node_modules`);
- запускает **Backend** (`http://127.0.0.1:8000`) и **Frontend** (`http://localhost:5173/`) в двух отдельных окнах и открывает браузер;
- чтобы вынести запуск на рабочий стол: правый клик по `start_trace_lite.bat` → **Отправить → Рабочий стол (создать ярлык)**.

### Зависимости
- **Python 3.10+** (`fraud_engine/` использует только стандартную библиотеку).
- **Node.js 22.18+** для `frontend/`.
- Пакеты backend указаны в `backend/requirements.txt`: `fastapi`, `uvicorn`, `pydantic`, `python-multipart`, `httpx`, `pytest`.

```powershell
# 1. (Опционально) создать и активировать виртуальное окружение
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Установить зависимости backend
pip install -r backend/requirements.txt

# 3. Запустить API-сервер из корня репозитория
python -m uvicorn backend.main:app --reload --port 8000

# 4. Во втором терминале запустить интерфейс: http://localhost:5173
cd frontend
npm install
npm run dev
# или без сервера, на встроенных вымышленных данных:
npm run dev:mock
```

> Парсинг `multipart/form-data` реализован через stdlib (`email.parser.BytesParser`), поэтому загрузка CSV работает даже без установленного `python-multipart`.

Проверка готовности:
- Health-check: `http://127.0.0.1:8000/health` (ожидается `"fraud_engine_connected": true`, `"risk_scale": "0-100"`, `"alert_threshold": 70`).
- Интерактивная документация Swagger UI: `http://127.0.0.1:8000/docs`.

### Проверка `frontend/` на машине с Node.js 22.18+

```powershell
cd frontend
npm.cmd install
npm.cmd test
npm.cmd run build
# Опционально (при запущенном uvicorn на :8000): обновить демо-мок для npm.cmd run dev:mock
npm.cmd run make-mock
```

### Запуск тестов (Python)

```powershell
# Backend (27 тестов)
python -m pytest backend/tests -v

# Fraud Engine (22 теста)
python -m unittest discover -s fraud_engine/tests -t . -v

# Сравнение качества на размеченной синтетике (Precision 0.957, Recall 0.951, F1 0.954, AP 0.972, false_alerts 65)
python -m fraud_engine.evaluate
```

---

## 3. Демо-данные и генерация финального `results.csv`

### Где лежат демо-данные и результаты оценки
- `./transactions.csv` — официальный демо-набор на **1000 транзакций** (`T000001..T001000`) из материалов кейса (личный кабинет / чат организаторов хакатона), отслеживается прямо в корне репозитория.
- `./results.csv` — итоговый файл риск-оценок по `./transactions.csv` в корне репозитория (`1000` строк `T000001..T001000`, колонки `transaction_id,risk_score`, UTF-8 без BOM, **91** сработка `>= 70`, 100% совпадение с `POST /api/analyze` и `backend/results_exporter.py`).
- `contracts/sample_transactions.csv` — дополнительный синтетический резервный набор (`1000` строк).

### Входной формат CSV (`CASE.md`)
```text
transaction_id,timestamp,sender_account,receiver_account,amount,channel,city,sender_account_age_days
```
- Валюта по умолчанию — `KZT`.
- `timestamp` поддерживается в форматах `YYYY-MM-DD HH:MM:SS` и ISO-8601 (`...Z` / `+05:00`).
- Для обратной совместимости также принимается legacy-схема из `contracts/api.json` v0.1.0 (`tx_id,timestamp,from_account,to_account,amount,currency`).

### Приоритет автовыбора демо-данных
При `POST /api/analyze` с `{"use_sample": true}` или запуске CLI без аргументов backend ищет файл строго в следующем порядке:
1. `transactions.csv` (в корне репозитория — официальный демо-файл организаторов на 1000 строк)
2. `contracts/sample_transactions.csv` (синтетический резервный набор на 1000 строк)
3. Встроенный fallback `backend/sample_data.py` (12 строк в формате `CASE.md`)

### Требования к `results.csv`
- Расположение: **корень репозитория** (`./results.csv`).
- Формат: ровно две колонки `transaction_id,risk_score`, разделитель — запятая.
- Кодировка: **UTF-8 без BOM**.
- Оценки: целые числа `0..100`, порог тревоги — **70** (`risk_score >= 70`).
- **100% совпадение** с оценками в ответе `POST /api/analyze` и в интерфейсе (экспорт читает закэшированный результат анализа).

### Точные команды генерации финального `results.csv`

```powershell
# Рекомендуемый способ для демо-файла на 1000 строк в корне репозитория
python -m backend.results_exporter transactions.csv --output results.csv

# Автовыбор источника (transactions.csv -> contracts/sample_transactions.csv -> backend/sample_data.py)
python -m backend.results_exporter
```

Альтернатива через REST API:
```powershell
# Автосохранение сразу при анализе
curl.exe -X POST "http://127.0.0.1:8000/api/analyze?save_results=true" -F "file=@transactions.csv"

# Или сохранить последний посчитанный job_id в корень репозитория
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/results/save

# Скачать выгрузку results.csv
Invoke-RestMethod -Method Get -Uri http://127.0.0.1:8000/api/results.csv
```

---

## 4. Этика и ограничения

- **Человек принимает решение:** риск-скор — это вспомогательный сигнал для аналитика, а не обвинение или автоматическое решение. В интерфейсе запрещены действия/метки «заблокировать» и «виновен» — используется только **«отметить для проверки»**.
- **Объяснимость:** каждая транзакция и каждый счёт получают **1–3** понятные причины на русском языке (`code`, `severity`, `message`).
- **Без дискриминации:** поля `city`, `channel` и `sender_account_age_days` **не могут в одиночку дать `high` риск (`>= 70`)**. В `fraud_engine/` город и канал не участвуют в скоринге вообще, а возраст счёта добавляет максимум `+15` баллов (`NEW_ACCOUNT_HIGH_VALUE`, только при сумме `>= 40 000`) или `+40` баллов (`NEW_ACCOUNT_TRANSIT`, только если новый счёт сразу переслал полученные деньги дальше). Ни одно правило по отдельности не превышает порог `70`.
- **Возможные ложные срабатывания:** круговые расчёты между друзьями или компаниями; пересылка зарплаты/аренды сразу после получения; обычные цены чуть ниже круглых сумм (например, `49 900`); популярные магазины с большим числом отправителей; ночные покупки.
- **Только вымышленные данные:** никаких реальных имён, номеров карт, ИИН или банковских дампов. Если позже добавляется LLM-справка, передаются только обезличенные признаки, а ответ явно помечается как черновик.

---

## 5. Чеклист сдачи (до 29 декабря, 23:59)

- [x] **Публичный GitHub-репозиторий:** `https://github.com/bek231247-ctrl/QUATATHON-2027` (`main`, без секретов и временных дампов).
- [x] **`results.csv` на 1000 строк в корне репозитория:** ровно `transaction_id,risk_score`, UTF-8 без BOM, **91** сработка (`>= 70`, `9.1%`), `29` medium, `880` low, `max_risk=95`, 100% совпадение ID, порядка и оценок с `POST /api/analyze`, `GET /api/results.csv` и `backend/results_exporter.py`.
- [x] **Запуск с нуля и `README.md`:** зависимости (`backend/requirements.txt`, `frontend/package.json`), команды `uvicorn`, генерации `results.csv` и проверки `frontend/` на Node.js 22.18+ (`npm.cmd test`: 19 passed, `npm.cmd run build`: OK).
- [x] **Демо-данные (`transactions.csv`, 1000 строк):** в репозитории (как и резервный `contracts/sample_transactions.csv`), прогнаны через `fraud_engine/` v2.2 + `backend/`. Кнопка «Взять демо-набор» и `npm.cmd run make-mock` автоматически используют официальный `transactions.csv` (с fallback на `contracts/sample_transactions.csv`).
- [x] **Интеграция `frontend/` и этика:** `feat/fraud-engine` v2.2 и `feat/design` влиты в `main`, запрещённых меток «заблокировать/виновен» нет — только «Отметить для проверки» и `needsEthicsWarning`.
- [ ] **Видео-демо на YouTube (≤ 3 мин, доступ по ссылке):**
  - `0:00–0:25` — проблема и представление команды (роли).
  - `0:25–1:05` — загрузка `transactions.csv`, сводка (`Обзор`: 1000 операций, 205 счетов, 91 сработка, блок «Что нашли» по 6 схемам).
  - `1:05–1:55` — `Операции`, фильтр по риску `>= 70`, карточка с 1–3 причинами и «Отметить для проверки» (подчеркнуть этику: решение за аналитиком).
  - `1:55–2:35` — `Граф` и разбор собственных признаков `CYCLE_RETURN` (`ACC0071 → ACC0144 → ACC0066 → ACC0071`) и `SPLIT_AND_MERGE` (`ACC0223 → 3 счёта → ACC0137`, 900 000 ₸) / цепочки посредников `RELAY_CHAIN`.
  - `2:35–3:00` — `Экспорт` `results.csv` и итоги (`transaction_id,risk_score`, 1000 строк, совпадение с API).
- [ ] **PDF-презентация (≤ 5 стр.):**
  1. **Титул / задача:** TRACE Lite, боль аналитика, девиз, состав и роли команды.
  2. **Архитектура и запуск:** `backend/` + `fraud_engine/` v2.2 + `frontend/`, схема CSV, API, команды запуска с нуля.
  3. **Признаки риска и свои признаки:** веса (ни один один не даёт `>= 70`), `MODEL_ANOMALY`, собственные признаки `CYCLE_RETURN` (`T000367/T000380/T000381`) и `SPLIT_AND_MERGE` (`T000803–T000806`, `T000808–T000810`).
  4. **Находки в `transactions.csv`:** 91 сработка (`9.1%`: сборщики `24`, цепочки посредников `22`, дробление `16`, ночные серии `15`, кольца `7`, «разделили и собрали» `7`), `evaluate.py` (Precision `0.957`, Recall `0.951`, F1 `0.954`, `false_alerts: 65` на 10 синтетических наборах), распределение `low/medium/high`, совпадение `results.csv`.
  5. **Этика, ограничения и ложные срабатывания:** «отметить для проверки», город/канал/возраст не дают `high` в одиночку, примеры false positive и дальнейшие шаги.
