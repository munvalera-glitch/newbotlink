import os
import re
import telebot
from telebot.types import InputMediaPhoto

from config import BOT_TOKEN
from image_parser import parse_and_download_images
from browser_screenshot import screenshot_manager

# Важно: запускаем бота в один поток (non-threaded), 
# чтобы Playwright не ругался на использование из разных потоков.
bot = telebot.TeleBot(BOT_TOKEN, threaded=False)

@bot.message_handler(commands=['start', 'help'])
def send_welcome(message):
    help_text = (
        "Привет! Я многофункциональный бот.\n\n"
        "1. **Скриншот Skyscanner и Agoda**: Отправьте мне одно сообщение с одной или двумя ссылками (например, на билеты и отель). "
        "Я открою их одновременно, подожду 60 секунд и пришлю вам склеенный скриншот.\n\n"
        "2. **Скачивание картинок**: Отправьте мне любую другую ссылку (http:// или https://), "
        "и я скачаю с неё все картинки и пришлю их вам."
    )
    bot.reply_to(message, help_text, parse_mode="Markdown")

@bot.message_handler(func=lambda message: True)
def handle_message(message):
    text = message.text.strip()
    chat_id = message.chat.id
    
    # Ищем все ссылки в сообщении (одна или несколько)
    urls = re.findall(r'(https?://[^\s]+)', text)
    
    if not urls:
        bot.reply_to(message, "Пожалуйста, отправьте корректную ссылку (начинающуюся с http:// или https://).")
        return

    # Проверяем, есть ли среди ссылок skyscanner или agoda
    is_browser_task = False
    for url in urls:
        if "skyscanner" in url.lower() or "agoda" in url.lower():
            is_browser_task = True
            break

    if is_browser_task:
        target_urls = urls[:2]

        status_msg = bot.reply_to(
            message,
            f"Открываю {len(target_urls)} ссылок в браузере... ⏳\n"
            "Жду загрузки страниц (~40 сек), потом сделаю серию скриншотов."
        )

        screenshot_files = []
        try:
            screenshot_files = screenshot_manager.take_multiple_screenshots(target_urls, chat_id)

            if not screenshot_files:
                bot.edit_message_text(
                    "❌ Произошла ошибка при загрузке страниц. Возможно, сайт заблокировал бота.",
                    chat_id=chat_id, message_id=status_msg.message_id
                )
                return

            bot.edit_message_text(
                f"✅ Готово! Отправляю {len(screenshot_files)} скриншотов...",
                chat_id=chat_id, message_id=status_msg.message_id
            )

            # Отправляем каждый скриншот: как документ (без сжатия) если > 4 МБ, иначе как фото
            for i, fpath in enumerate(screenshot_files):
                if os.path.exists(fpath):
                    caption = f"📷 {i+1}/{len(screenshot_files)}"
                    file_size = os.path.getsize(fpath)
                    with open(fpath, 'rb') as f:
                        if file_size > 4 * 1024 * 1024:
                            # Telegram сжимает фото > ~5MB, отправляем файлом
                            bot.send_document(chat_id, f, caption=caption)
                        else:
                            bot.send_photo(chat_id, f, caption=caption)

        except Exception as e:
            bot.edit_message_text(
                f"Произошла непредвиденная ошибка: {e}",
                chat_id=chat_id, message_id=status_msg.message_id
            )
        finally:
            for fpath in screenshot_files:
                if fpath and os.path.exists(fpath):
                    os.remove(fpath)

        return

    # =======================================================
    # Иначе это обычная ссылка для скачивания картинок
    # =======================================================
    # Берём только первую ссылку для старого парсера картинок
    url = urls[0]
    status_msg = bot.reply_to(message, "Начинаю парсинг и скачивание изображений. Это может занять некоторое время...")
    save_dir = f"bot_images_{chat_id}"
    
    try:
        downloaded_files = parse_and_download_images(url, save_dir=save_dir)
        
        if not downloaded_files:
            bot.edit_message_text("Изображения не найдены или произошла ошибка при парсинге.", chat_id=chat_id, message_id=status_msg.message_id)
            return
            
        bot.edit_message_text(f"Найдено {len(downloaded_files)} изображений. Отправляю...", chat_id=chat_id, message_id=status_msg.message_id)
        
        # Отправляем группами по 10 картинок (ограничение Telegram)
        media_group = []
        for i, file_path in enumerate(downloaded_files):
            try:
                with open(file_path, "rb") as f:
                    media_group.append(InputMediaPhoto(f.read()))
            except Exception as e:
                print(f"Error reading file {file_path}: {e}")
                
            if len(media_group) == 10 or i == len(downloaded_files) - 1:
                try:
                    bot.send_media_group(chat_id, media_group)
                except Exception as e:
                    print(f"Error sending media group: {e}")
                    for media in media_group:
                        try:
                            bot.send_photo(chat_id, media.media)
                        except Exception as e_inner:
                            print(f"Error sending single photo: {e_inner}")
                media_group = []
                
        bot.send_message(chat_id, "Все изображения отправлены!")
        
    except Exception as e:
        bot.edit_message_text(f"Произошла ошибка: {str(e)}", chat_id=chat_id, message_id=status_msg.message_id)
    finally:
        if os.path.exists(save_dir):
            import shutil
            shutil.rmtree(save_dir, ignore_errors=True)


if __name__ == "__main__":
    print("Запускаю браузер...")
    screenshot_manager.start()
    print("Бот запущен...")
    bot.infinity_polling(timeout=10, long_polling_timeout=5)
    
    # При остановке скрипта закрываем браузер
    screenshot_manager.stop()
