import os
import time
from PIL import Image
from DrissionPage import ChromiumPage, ChromiumOptions

# Количество прокруток (шагов скролла) для каждого сайта
SCROLL_STEPS = {
    "skyscanner": 3,   # 3 прокрутки = 4 фрагмента
    "agoda":      6,   # 6 прокруток = 7 фрагментов
    "default":    4,
}

# Пикселей прокрутки за один шаг (меньше высоты viewport, чтобы был нахлёст)
SCROLL_AMOUNT = 800
VIEWPORT_HEIGHT = 900  # совпадает с --window-size


class ScreenshotManager:
    def __init__(self):
        self.page = None

    def start(self):
        print("Starting persistent DrissionPage browser...")
        co = ChromiumOptions()
        co.set_user_agent(
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/115.0.0.0 Safari/537.36"
        )
        co.set_argument(f"--window-size=1280,{VIEWPORT_HEIGHT}")

        ext_path = os.path.abspath("2captcha-solver")
        if os.path.exists(ext_path):
            print("Loading CAPTCHA extension...")
            co.add_extension(ext_path)

        self.page = ChromiumPage(co)

    def stop(self):
        if self.page:
            self.page.quit()

    # ------------------------------------------------------------------ #
    #  Склейка фрагментов с учётом нахлёста
    def _stitch_with_positions(self, fragment_paths, scroll_positions, dpr, output_path):
        """
        Точная склейка на основе реальных scrollY-позиций и Device Pixel Ratio.
        Никаких фиксированных нахлёстов — мы знаем точно, на сколько пикселей
        нужно обрезать каждый фрагмент сверху.
        """
        images = [Image.open(p) for p in fragment_paths]
        viewport_px = images[0].height  # реальная высота скриншота в пикселях
        width = images[0].width

        # crop_top[i] = сколько пикселей срезать сверху у i-го фрагмента
        # Фрагмент i покрывает CSS-пиксели [scroll[i] .. scroll[i] + VIEWPORT_HEIGHT]
        # Предыдущий покрывал [scroll[i-1] .. scroll[i-1] + VIEWPORT_HEIGHT]
        # Новый контент начинается с CSS-пикселя = scroll[i-1] + VIEWPORT_HEIGHT
        # Его позиция внутри i-го фрагмента (CSS) = VIEWPORT_HEIGHT - (scroll[i] - scroll[i-1])
        # В пикселях скриншота множим на DPR
        crop_tops = [0]
        for i in range(1, len(images)):
            actual_scroll_css = scroll_positions[i] - scroll_positions[i - 1]
            crop_css = VIEWPORT_HEIGHT - actual_scroll_css
            crop_px = round(crop_css * dpr)
            crop_px = max(0, min(crop_px, viewport_px - 1))
            crop_tops.append(crop_px)
            print(f"  Fragment {i}: scrolled {actual_scroll_css}px CSS, crop top = {crop_px}px")

        # Считаем итоговую высоту
        total_height = sum(
            (img.height - ct) for img, ct in zip(images, crop_tops)
        )

        canvas = Image.new("RGB", (width, total_height), (255, 255, 255))
        y_offset = 0
        for img, ct in zip(images, crop_tops):
            cropped = img.crop((0, ct, img.width, img.height))
            canvas.paste(cropped, (0, y_offset))
            y_offset += cropped.height

        canvas.save(output_path, format="PNG", optimize=False)
        return output_path

    # ------------------------------------------------------------------ #
    #  Защита
    # ------------------------------------------------------------------ #
    def _is_captcha_page(self, tab):
        """Проверяем, что страница — это именно страница-проверка (а не обычный сайт)."""
        try:
            title = tab.title.lower()
            url = tab.url.lower()
            # Cloudflare challenge / PerimeterX / Скайсканер-блок
            cloudflare_signs = [
                "just a moment", "checking your browser", "cf-browser-verification",
                "attention required", "cloudflare"
            ]
            return any(s in title or s in url for s in cloudflare_signs)
        except:
            return False

    def _try_pass_captcha(self, tab, chat_id):
        # PerimeterX (Press & Hold) — ищем в основной странице и фреймах
        # Срабатывает только если элемент реально найден на странице
        px_btn = tab.ele('xpath=//*[@id="px-captcha"]', timeout=1)
        frame_to_use = tab
        if not px_btn:
            try:
                for frame in tab.get_frames():
                    px_btn = frame.ele('xpath=//*[@id="px-captcha"]', timeout=0.5)
                    if px_btn:
                        frame_to_use = frame
                        break
            except:
                pass

        if px_btn:
            print(f"[{chat_id}] PerimeterX: holding 10s...")
            try:
                frame_to_use.actions.move_to(px_btn).hold().wait(10).release()
                tab.wait(3)
            except Exception as e:
                print("PX Hold error:", e)

        # Cloudflare checkbox — кликаем ТОЛЬКО если это страница-проверка Cloudflare,
        # чтобы случайно не нажать чекбоксы на самом сайте (напр. Agoda)
        if self._is_captcha_page(tab):
            cf_btn = tab.ele(
                'xpath=//input[@type="checkbox"] | //div[@class="ctp-checkbox-container"]',
                timeout=1
            )
            if cf_btn:
                print(f"[{chat_id}] Cloudflare: clicking checkbox...")
                try:
                    cf_btn.click()
                    tab.wait(3)
                except:
                    pass
        else:
            print(f"[{chat_id}] Not a captcha page — skipping checkbox click.")

    # ------------------------------------------------------------------ #
    #  Сортировка Skyscanner
    # ------------------------------------------------------------------ #
    def _try_sort_skyscanner(self, tab, chat_id):
        labels = [
            '최저가', 'Самая низкая цена', 'самая низкая цена',
            'Самый дешевый', 'Самые дешевые', 'Cheapest', 'Дешевые'
        ]
        for text in labels:
            btn = tab.ele(text, timeout=0.5)
            if btn:
                try:
                    btn.click()
                    print(f"[{chat_id}] Sorted Skyscanner by cheapest.")
                    tab.wait(4)
                    return True
                except:
                    pass
        return False

    # ------------------------------------------------------------------ #
    #  Фильтры Agoda: рейтинг 8+
    # ------------------------------------------------------------------ #
    def _apply_agoda_filters(self, tab, chat_id):
        """Ставит галочку 'Рейтинг отеля 8+' на Agoda."""
        # Пробуем разные варианты текста кнопки/чекбокса рейтинга
        rating_labels = [
            '8+', 'Выше 8', 'Отлично: 8+', '8.0+', 'Рейтинг 8',
            'Exceptional', 'Wonderful', '좋음: 8+'
        ]
        for label in rating_labels:
            btn = tab.ele(label, timeout=0.5)
            if btn:
                try:
                    btn.click(by_js=True)
                    print(f"[{chat_id}] Agoda: applied rating 8+ filter ('{label}').")
                    tab.wait(3)
                    return True
                except Exception as e:
                    print(f"[{chat_id}] Rating filter click error: {e}")

        # Пробуем через xpath — ищем чекбокс рядом с текстом '8'
        xpath_variants = [
            '//label[contains(., "8+")]',
            '//span[contains(., "8+")]/ancestor::label',
            '//div[contains(@data-selenium-id, "8")]',
            '//li[contains(., "8+")]//input[@type="checkbox"]',
        ]
        for xp in xpath_variants:
            btn = tab.ele(f'xpath={xp}', timeout=0.5)
            if btn:
                try:
                    btn.click(by_js=True)
                    print(f"[{chat_id}] Agoda: rating filter via xpath.")
                    tab.wait(3)
                    return True
                except:
                    pass

        print(f"[{chat_id}] Agoda: rating 8+ filter not found.")
        return False

    # ------------------------------------------------------------------ #
    #  Создание длинного скриншота для одной вкладки
    # ------------------------------------------------------------------ #
    def _long_screenshot(self, tab, url, chat_id, tab_idx):
        """
        Плавный скролл → точная склейка по реальным scrollY + DPR → один PNG без потерь качества.
        """
        steps = SCROLL_STEPS.get(
            next((k for k in SCROLL_STEPS if k in url.lower()), "default"),
            SCROLL_STEPS["default"]
        )

        # Узнаём Device Pixel Ratio (на Mac Retina = 2, обычный монитор = 1)
        try:
            dpr = float(tab.run_js("return window.devicePixelRatio") or 1)
        except:
            dpr = 1.0
        print(f"[{chat_id}] DPR = {dpr}")

        fragment_paths = []
        scroll_positions = []

        # Возвращаемся на начало страницы
        tab.run_js("window.scrollTo(0, 0)")
        tab.wait(1)

        for step in range(steps + 1):
            # Фиксируем точную позицию скролла перед снимком
            try:
                scroll_y = int(tab.run_js("return window.scrollY") or 0)
            except:
                scroll_y = step * SCROLL_AMOUNT
            scroll_positions.append(scroll_y)

            frag_path = f"_frag_{chat_id}_{tab_idx}_{step}.png"
            try:
                tab.get_screenshot(path=frag_path, full_page=False)
                fragment_paths.append(frag_path)
                print(f"[{chat_id}] Fragment {step+1}/{steps+1} at scrollY={scroll_y}")
            except Exception as e:
                print(f"[{chat_id}] Fragment error: {e}")
                scroll_positions.pop()  # убираем позицию, если снимок не удался

            if step < steps:
                try:
                    tab.scroll.down(SCROLL_AMOUNT)
                    tab.wait(1.2)  # ждём подгрузку lazy-load
                except:
                    pass

        if not fragment_paths:
            return None

        output_path = f"long_{chat_id}_{tab_idx}.png"
        self._stitch_with_positions(fragment_paths, scroll_positions, dpr, output_path)

        # Удаляем фрагменты
        for p in fragment_paths:
            try:
                os.remove(p)
            except:
                pass

        return output_path

    # ------------------------------------------------------------------ #
    #  Главный метод
    # ------------------------------------------------------------------ #
    def take_multiple_screenshots(self, urls, chat_id):
        if not self.page:
            self.start()

        result_paths = []
        tab_ids = []

        try:
            # 1. Открываем вкладки
            for url in urls:
                tab = self.page.new_tab(url)
                tab_ids.append(tab.tab_id)
                print(f"[{chat_id}] Opening: {url}")

            # 2. Первичная загрузка + попытка обхода защиты
            self.page.wait(5)
            for t_id in tab_ids:
                tab = self.page.get_tab(t_id)
                self._try_pass_captcha(tab, chat_id)

            # 3. Ждём рендера результатов (~35 сек суммарно)
            print(f"[{chat_id}] Waiting for results to render...")
            self.page.wait(30)

            # 4. Сортировка + длинный скриншот
            for idx, t_id in enumerate(tab_ids):
                tab = self.page.get_tab(t_id)
                url = tab.url

                if "skyscanner" in url.lower():
                    self._try_sort_skyscanner(tab, chat_id)

                if "agoda" in url.lower():
                    self._apply_agoda_filters(tab, chat_id)

                long_path = self._long_screenshot(tab, url, chat_id, idx)
                if long_path:
                    result_paths.append(long_path)

            return result_paths

        except Exception as e:
            print(f"[{chat_id}] Error: {e}")
            return result_paths if result_paths else []

        finally:
            # Закрываем ВСЕ вкладки браузера кроме одной (оставляем пустую new tab)
            try:
                all_tabs = self.page.get_tabs()
                print(f"[{chat_id}] Total open tabs before cleanup: {len(all_tabs)}")
                tabs_to_close = all_tabs[1:]  # оставляем первую вкладку
                for t in tabs_to_close:
                    try:
                        t.close()
                    except:
                        pass
                print(f"[{chat_id}] Closed {len(tabs_to_close)} tabs. Done.")
            except Exception as e:
                print(f"[{chat_id}] Tab cleanup error: {e}")


screenshot_manager = ScreenshotManager()
