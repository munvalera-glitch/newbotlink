import os
import shutil
from playwright.sync_api import sync_playwright
import requests
from urllib.parse import urljoin, urlparse

def get_extension(url):
    path = urlparse(url).path
    ext = os.path.splitext(path)[1].lower()
    if ext in [".jpg", ".jpeg", ".png", ".webp", ".gif"]:
        return ext
    return ".jpg"

def download_image(url, index, save_dir):
    try:
        response = requests.get(url, timeout=20)
        response.raise_for_status()

        ext = get_extension(url)
        file_path = os.path.join(save_dir, f"image_{index}{ext}")

        with open(file_path, "wb") as f:
            f.write(response.content)
            
        return file_path

    except Exception as e:
        print(f"Failed to download {url}: {e}")
        return None

def extract_images_from_page(page):
    image_urls = set()

    imgs = page.eval_on_selector_all(
        "img",
        """
        imgs => imgs.flatMap(img => [
            img.src,
            img.getAttribute("data-src"),
            img.getAttribute("data-original"),
            img.getAttribute("data-lazy"),
            img.getAttribute("srcset")
        ]).filter(Boolean)
        """
    )

    for item in imgs:
        if "," in item and " " in item:
            parts = item.split(",")
            for part in parts:
                image_urls.add(part.strip().split(" ")[0])
        else:
            image_urls.add(item)

    bg_images = page.eval_on_selector_all(
        "*",
        """
        els => els.flatMap(el => {
            const bg = getComputedStyle(el).backgroundImage;
            if (!bg || bg === "none") {
                return [];
            }
            return [...bg.matchAll(/url\\(["']?([^"')]+)["']?\\)/g)].map(match => match[1]);
        })
        """
    )

    for bg in bg_images:
        image_urls.add(bg)

    return image_urls

def parse_and_download_images(url, save_dir="bot_images"):
    # Clear directory if it exists
    if os.path.exists(save_dir):
        shutil.rmtree(save_dir)
    os.makedirs(save_dir, exist_ok=True)
    
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()

        try:
            page.goto(url, wait_until="networkidle", timeout=60000)
            
            page.evaluate("""
                async () => {
                    for (let y = 0; y < document.body.scrollHeight; y += 600) {
                        window.scrollTo(0, y);
                        await new Promise(resolve => setTimeout(resolve, 300));
                    }
                    window.scrollTo(0, 0);
                }
            """)

            image_urls = set()
            image_urls.update(extract_images_from_page(page))

            count = page.locator("img").count()
            
            for i in range(count):
                try:
                    img = page.locator("img").nth(i)
                    img.scroll_into_view_if_needed(timeout=3000)
                    img.click(timeout=3000)
                    page.wait_for_timeout(1000)

                    image_urls.update(extract_images_from_page(page))

                    page.keyboard.press("Escape")
                    page.wait_for_timeout(300)
                except Exception:
                    pass

        except Exception as e:
            print(f"Error parsing page: {e}")
        finally:
            browser.close()

        full_urls = []
        for img_url in image_urls:
            full_url = urljoin(url, img_url)
            parsed = urlparse(full_url)
            if parsed.scheme in ["http", "https"]:
                full_urls.append(full_url)

        full_urls = list(set(full_urls))
        
        downloaded_files = []
        for index, img_url in enumerate(full_urls, start=1):
            file_path = download_image(img_url, index, save_dir)
            if file_path:
                downloaded_files.append(file_path)
                
        return downloaded_files
