import os
import re
import requests
import yaml
from pathlib import Path
from bs4 import BeautifulSoup
from dotenv import load_dotenv


load_dotenv()
    
BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.yaml"
SOURCE_DIR = BASE_DIR / "data"

# Настройки бэкенда для отправки данных
BACKEND_URL = os.getenv("BACKEND_URL")
INGEST_TOKEN = os.getenv("INGEST_TOKEN")

# Размер пачки для отправки
BATCH_SIZE = int(os.getenv("BATCH_SIZE", 10))

TARGET_EXTENSIONS = {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx"}

def load_config():
    if not CONFIG_PATH.exists():
        return {}
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)

def find_target_files(base_dir: Path, excluded_folders: set):
    """Ищет index_inc.php и index_right.php, не заходя в исключённые папки"""
    result = []

    for root, dirs, files in os.walk(base_dir):
        # Удаляем исключённые папки из обхода
        dirs[:] = [d for d in dirs if d not in excluded_folders]

        if "index_inc.php" in files:
            result.append(Path(root) / "index_inc.php")
        if "index_right.php" in files:
            result.append(Path(root) / "index_right.php")

    return result

def clean_php_and_html(raw_content: str) -> BeautifulSoup:
    content_no_php = re.sub(r'<\?php.*?\?>|<\?=.*?\?>', '', raw_content, flags=re.DOTALL)
    soup = BeautifulSoup(content_no_php, "html.parser")
    for element in soup(["style", "script", "noscript", "meta"]):
        element.decompose()
    return soup

def extract_title(soup: BeautifulSoup) -> str:
    for tag_name in ["h1", "h2", "h3"]:
        header = soup.find(tag_name)
        if header:
            text = header.get_text(strip=True)
            if text:
                return text
    return ''

def extract_links(soup: BeautifulSoup) -> list:
    documents =[]
    for a_tag in soup.find_all("a", href=True):
        href = a_tag["href"].strip()
        if any(href.lower().endswith(ext) for ext in TARGET_EXTENSIONS):
            link_text = a_tag.get_text(strip=True) or a_tag.get("title", "").strip() or "Документ без названия"

            documents.append({
                "doc_name": link_text,
                "url": href
            })
    return documents

def extract_clean_text(soup: BeautifulSoup) -> str:
    for tag in soup(["span", "a", "b", "i", "strong", "em", "u"]):
        tag.unwrap()
    raw_text = soup.get_text(separator="\n", strip=True)
    clean_text = re.sub(r'[ \t\xa0]+', ' ', raw_text)
    clean_text = re.sub(r'\n\s*\n+', '\n\n', clean_text).strip()
    return clean_text

def send_batch(batch: list, headers: dict):
    """Отправляет накопленную пачку документов на бэкенд."""
    if not batch:
        return

    payload = {"pages": batch}
    print(payload)
    
    try:
        response = requests.post(BACKEND_URL, json=payload, headers=headers, timeout=30)
        response.raise_for_status()
        
        data = response.json()
        processed = data.get("processed", len(batch))
        failed = data.get("failed", 0)
        # print(batch, headers)
        print(f"[BATCH OK] Отправлено: {len(batch)} | Успех: {processed} | Ошибок: {failed}")
        
    except requests.exceptions.RequestException as e:
        print(f"  [BATCH ERROR] Критическая ошибка отправки пачки: {e}")
        # Для отладки
        if hasattr(e, 'response') and e.response is not None:
            print(f"  Ответ сервера: {e.response.text}")

def parse_and_send(config: dict):
    excluded_folders = set(config.get("excluded_folders",[]))
    
    headers = {
        "X-API-Key": INGEST_TOKEN,
        "Content-Type": "application/json"
    }

    total_files = 0
    files = find_target_files(SOURCE_DIR, excluded_folders)
    
    # 1. Словарь для группировки данных по URL
    grouped_pages = {}

    # Ищем и парсим все файлы
    for file_path in files:
        if any(part in excluded_folders for part in file_path.parts):
            continue
            
        rel_path = str(file_path.relative_to(SOURCE_DIR)).replace("\\", "/")
        page_url = "/" + rel_path
        page_url = page_url.replace("/index_inc.php", "").replace("/index_right.php", "")
        if not page_url:
            page_url = "/"

        total_files += 1
        print(f"Обработка: {page_url} (исходный файл: {file_path.name})")
        
        try:
            raw_content = file_path.read_text(encoding="utf-8", errors="ignore")
        except Exception as e:
            print(f"Ошибка чтения {file_path}: {e}")
            continue

        soup = clean_php_and_html(raw_content)
        title = extract_title(soup)
        links = extract_links(soup)
        content_text = extract_clean_text(soup)
        
        if not content_text:
            print(f"Пропуск {page_url} (файл {file_path.name}) - нет текста")
            continue
            
        # 2. Логика склеивания (конкатенации)
        if page_url in grouped_pages:
            # Склеиваем текст через 2 переноса строки
            grouped_pages[page_url]["content"] += f"\n\n{content_text}"
            # Добавляем ссылки
            grouped_pages[page_url]["links"].extend(links)
            # Обновляем заголовок, если ранее он не был найден
            if not grouped_pages[page_url]["title"] and title:
                grouped_pages[page_url]["title"] = title
        else:
            grouped_pages[page_url] = {
                "source_url": page_url,
                "title": title,
                "content": content_text,
                "links": links
            }

    # 3. Разбиваем сгруппированные уникальные страницы на батчи и отправляем
    batch_payload =[]
    
    for page_data in grouped_pages.values():
        # Убираем дубликаты ссылок (на случай, если одна и та же ссылка есть и в inc, и в right)
        unique_links = {link['url']: link for link in page_data["links"]}.values()
        page_data["links"] = list(unique_links)

        batch_payload.append(page_data)

        # Если накопили BATCH_SIZE уникальных страниц — отправляем
        if len(batch_payload) >= BATCH_SIZE:
            send_batch(batch_payload, headers)
            batch_payload =[]

    # 4. Отправляем остатки
    if batch_payload:
        send_batch(batch_payload, headers)
        
    print(f"\n[ГОТОВО] Всего обработано файлов: {total_files}. Сформировано уникальных страниц: {len(grouped_pages)}")

if __name__ == "__main__":
    # Загружаем конфигурацию
    config = load_config()
    
    # Запускаем парсинг
    print("Запуск парсера и отправки данных...")
    parse_and_send(config)