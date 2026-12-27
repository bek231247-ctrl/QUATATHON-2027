# TRACE Lite

> **«Follow the money. Reveal the network. Protect the people.»**

Веб-прототип для банковского аналитика: загрузка CSV с транзакциями, обнаружение подозрительных операций, объяснимый риск-скоринг **0–100** (1–3 причины простыми словами), агрегация графа связей между счетами и экспорт `results.csv`.

---

## 1. Архитектура

| Папка | Статус | Зона ответственности |
| :--- | :--- | :--- |
| `backend/` | Готов (`main`) | FastAPI + Pydantic v2 + stdlib multipart parser: валидация и нормализация CSV (схема `CASE.md` и обратная совместимость с `contracts/api.json` v0.1.0), агрегация счетов и рёбер графа, REST API (`GET /health`, `POST /api/analyze`, `GET /api/results.csv`, `POST /api/results/save`), CORS (`*`), in-memory кэш запусков (до 20 последних), детерминированный fallback при ошибке движка. |
| `fraud_engine/` | Готов и интегрирован (`main`) | Только стандартная библиотека Python. Объяснимые детерминированные правила риска на шкале **0–100** (`low`: `0–39`, `medium`: `40–69`, `high`: `70–100`, порог тревоги `70`), 1–3 русские причины на транзакцию и счёт. Собственный признак: `CYCLE_RETURN` (кольцевой возврат денег за 3–5 переводов в пределах 48 ч, суммы ±30%), а также `PASS_THROUGH_TRANSIT`, `PASS_THROUGH_SOURCE`, `AMOUNT_SPIKE`, `STRUCTURING_THRESHOLD`, `BURST_TRANSFERS`, `FAN_IN_RECEIVER`, `NIGHT_OPERATION`, `NEW_ACCOUNT_HIGH_VALUE`, `RELAY_CHAIN`, `COLLECT_AND_FORWARD`, `NEW_RECIPIENT` и модель Isolation Forest (`MODEL_ANOMALY`, до 12 баллов). |
| `frontend/` | Готов | React + TypeScript + Vite + Tailwind. Загрузка CSV с проверкой, `Обзор`, `Операции`, `Граф` с повтором цепочек, `Экспорт`, панель расследования, демо-режим без сервера. Подробнее: `frontend/README.md`. |
| `contracts/` | Зафиксирован (`v0.1.0`) | Общий контракт API (`contracts/api.json`) и опциональный `sample_transactions.csv`. |

### Основные REST-эндпоинты

- `GET /health` — статус сервера, `risk_scale: "0-100"`, `alert_threshold: 70`, `fraud_engine_connected: true`, `sample_file_present`.
- `POST /api/analyze[?save_results=true]` — принимает `multipart/form-data` (поле `file`) или JSON `{"use_sample": true}`; возвращает `job_id`, `summary` (включая `total_amount`), `transactions`, `accounts` (с `risk_level` и `reasons`) и `edges`.
- `GET /api/results.csv[?job_id=...]` — скачивает `results.csv` (`transaction_id,risk_score`).
- `POST /api/results/save[?job_id=...]` — сохраняет `results.csv` в корень репозитория (также принимает JSON `{"job_id": "..."}`).

---

## 2. Быстрый запуск с нуля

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
npm install
npm test
npm run build
# Опционально (при запущенном uvicorn на :8000): обновить демо-мок для npm run dev:mock
npm run make-mock
```

### Запуск тестов (Python)

```powershell
# Backend (19 тестов)
python -m pytest backend/tests -v

# Fraud Engine (13 тестов)
python -m unittest discover -s fraud_engine/tests -t . -v

# Сравнение качества на размеченной синтетике
python -m fraud_engine.evaluate
```

---

## 3. Демо-данные и генерация финального `results.csv`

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
- **Без дискриминации:** поля `city`, `channel` и `sender_account_age_days` **не могут в одиночку дать `high` риск (`>= 70`)**. В `fraud_engine/` город и канал не участвуют в скоринге вообще, а возраст счёта добавляет максимум `+15` баллов и только в сочетании с крупной суммой (`>= 40 000`). Ни одно правило по отдельности не превышает порог `70`.
- **Возможные ложные срабатывания:** круговые расчёты между друзьями или компаниями; пересылка зарплаты/аренды сразу после получения; обычные цены чуть ниже круглых сумм (например, `49 900`); популярные магазины с большим числом отправителей; ночные покупки.
- **Только вымышленные данные:** никаких реальных имён, номеров карт, ИИН или банковских дампов. Если позже добавляется LLM-справка, передаются только обезличенные признаки, а ответ явно помечается как черновик.

---

## 5. Чеклист сдачи (до 29 декабря, 23:59)

- [x] **Публичный GitHub-репозиторий:** `https://github.com/bek231247-ctrl/QUATATHON-2027` (`main`, без секретов, временных дампов и лишнего `/transactions.csv`).
- [x] **`results.csv` на 1000 строк в корне репозитория:** ровно `transaction_id,risk_score`, UTF-8 без BOM, **45** сработок (`>= 70`), `max_risk=95`, 100% совпадение с API/UI.
- [x] **Запуск с нуля и `README.md`:** зависимости (`backend/requirements.txt`, `frontend/package.json`), команды `uvicorn`, генерации `results.csv` и проверки `frontend/` на Node.js 22.18+.
- [x] **Демо-данные (`transactions.csv`, 1000 строк):** прогнаны через `fraud_engine/` v2 + `backend/`; локальный `/transactions.csv` добавлен в `.gitignore`.
- [x] **Интеграция `frontend/` и этика:** код влит в `main`, запрещённых меток «заблокировать/виновен» нет — только «Отметить для проверки» и `needsEthicsWarning`. *(Финальный `npm install && npm test && npm run build` выполнить на машине с Node 22.18+.)*
- [ ] **Видео-демо на YouTube (≤ 3 мин, доступ по ссылке):**
  - `0:00–0:25` — проблема и представление команды (роли).
  - `0:25–1:05` — загрузка `transactions.csv`, сводка (`Обзор`: 1000 операций, 205 счетов, 45 сработок).
  - `1:05–1:55` — `Операции`, фильтр по риску `>= 70`, карточка с 1–3 причинами и «Отметить для проверки» (подчеркнуть этику: решение за аналитиком).
  - `1:55–2:35` — `Граф` и разбор кольца `CYCLE_RETURN` (`ACC0071 → ACC0144 → ACC0066 → ACC0071`) / цепочки посредников `RELAY_CHAIN`.
  - `2:35–3:00` — `Экспорт` `results.csv` и итоги (`transaction_id,risk_score`, 1000 строк, совпадение с API).
- [ ] **PDF-презентация (≤ 5 стр.):**
  1. **Титул / задача:** TRACE Lite, боль аналитика, девиз, состав и роли команды.
  2. **Архитектура и запуск:** `backend/` + `fraud_engine/` v2 + `frontend/`, схема CSV, API, команды запуска с нуля.
  3. **Признаки риска и свой признак:** веса (ни один один не даёт `>= 70`), `MODEL_ANOMALY`, собственный `CYCLE_RETURN` с примерами из данных (`T000367/T000380/T000381`).
  4. **Находки в `transactions.csv`:** 45 сработок (`4.5%`), 2 кольца, 5 цепочек `RELAY_CHAIN`, распределение `low/medium/high`, совпадение `results.csv`.
  5. **Этика, ограничения и ложные срабатывания:** «отметить для проверки», город/канал/возраст не дают `high` в одиночку, примеры false positive и дальнейшие шаги.
