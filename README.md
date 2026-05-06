# Travel Search Bot 🤖

Telegram-бот для автоматического скриншота результатов поиска на **Skyscanner** и **Agoda**.

## Что умеет

- Принимает одну или две ссылки (Skyscanner + Agoda)
- Открывает их в браузере, ждёт загрузки
- Автоматически обходит PerimeterX / Cloudflare (через 2Captcha)
- На **Skyscanner** — сортирует по самой низкой цене
- На **Agoda** — применяет фильтр "Рейтинг 8+"
- Делает длинный скриншот с плавным скроллом (без потери качества)
- Отправляет результат в Telegram

## Установка

### 1. Клонировать репозиторий
```bash
git clone <your-repo-url>
cd parser-test
```

### 2. Установить зависимости
```bash
pip3 install pyTelegramBotAPI DrissionPage Pillow
```

### 3. Убедиться, что Chrome установлен
DrissionPage использует системный Chrome. Скачать: https://www.google.com/chrome/

### 4. Настроить ключи
```bash
cp config.example.py config.py
```
Открыть `config.py` и вставить свои ключи:
- `BOT_TOKEN` — токен бота от [@BotFather](https://t.me/BotFather)
- `CAPTCHA_API_KEY` — ключ от [2captcha.com](https://2captcha.com)

### 5. Настроить расширение 2Captcha
Скопировать папку `2captcha-solver/` (с уже вставленным ключом) в папку проекта.  
**Эта папка не хранится в Git — нужно перенести вручную.**

### 6. Запустить бота
```bash
python3 telegram_bot.py
```

## Структура файлов

| Файл | Описание |
|---|---|
| `telegram_bot.py` | Главный файл бота |
| `browser_screenshot.py` | Браузерная автоматизация и склейка скриншотов |
| `image_parser.py` | Парсер картинок для обычных ссылок |
| `config.py` | **Секретные ключи (НЕ в Git!)** |
| `config.example.py` | Шаблон для config.py |
| `2captcha-solver/` | **Расширение с ключом (НЕ в Git!)** |

## Использование

Отправьте боту одну или две ссылки в одном сообщении:
```
https://www.skyscanner.net/...
https://www.agoda.com/...
```
Бот пришлёт склеенный длинный скриншот для каждого сайта.
