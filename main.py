import os
import requests
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
import pytz
from email.utils import parsedate_to_datetime
import logging
import asyncio
from telethon import TelegramClient
from telethon.sessions import StringSession
import time

# ========== CONFIGURATION ==========
DATA_FOLDER = '/data'
RSS_FEEDS = [
    'https://feeds.bbci.co.uk/news/rss.xml',
    'https://feeds.bbci.co.uk/news/world/rss.xml',
    'https://feeds.bbci.co.uk/news/business/rss.xml',
    'https://feeds.bbci.co.uk/news/technology/rss.xml',
]

# Telegram configuration
API_ID = int(os.getenv('API_ID', 29142851))
API_HASH = os.getenv('API_HASH', "d2766523475220b45234fc013e")
BOT_TOKEN = os.getenv('BOT_TOKEN', "75940624FIC45252462UQ18262434624653223425_8eCPhmU")
CHANNEL_LINK = os.getenv('CHANNEL_LINK', "https://t.me/+vR326262ZU5363NzUy")
BOT_SESSION_STRING = os.getenv('BOT_SESSION_STRING')

HEADERS = {'User-Agent': 'Mozilla/5.0 (compatible; BBCNewsScraper/1.0)'}
TIMEZONE = pytz.utc
PERIOD = timedelta(hours=4)  # Период - 4 часа

# Moscow timezone
MOSCOW_TZ = pytz.timezone('Europe/Moscow')

# ========== LOGGING ==========
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger('bbc_news_scraper')

# ========== UTILS ==========
def ensure_dir(path):
    os.makedirs(path, exist_ok=True)

# ========== FETCH FEED ==========
def fetch_feed_xml(url):
    try:
        resp = requests.get(url, headers=HEADERS, timeout=10)
        resp.raise_for_status()
        return resp.content
    except requests.RequestException as e:
        logger.error(f"Ошибка получения {url}: {e}")
        return None

# ========== PARSE FEED ITEMS ==========
def parse_feed_items(xml_content, cutoff):
    items = []
    try:
        root = ET.fromstring(xml_content)
    except ET.ParseError as e:
        logger.error(f"Ошибка разбора XML: {e}")
        return items

    for item in root.findall('.//item'):
        title_el = item.find('title')
        link_el = item.find('link')
        pubdate_el = item.find('pubDate')
        
        if title_el is None or link_el is None or pubdate_el is None:
            continue
            
        try:
            pub_dt = parsedate_to_datetime(pubdate_el.text)
            pub_dt = pub_dt.astimezone(TIMEZONE)
        except Exception:
            continue
            
        if pub_dt >= cutoff:
            items.append({
                'title': title_el.text.strip(),
                'link': link_el.text.strip(),
                'published': pub_dt.strftime('%Y-%m-%d %H:%M:%S %Z')
            })
    return items

# ========== TELEGRAM SENDER ==========
async def send_to_telegram_channel(message):
    """Отправка сообщения в телеграм-канал"""
    try:
        bot_client = TelegramClient(
            StringSession(BOT_SESSION_STRING) if BOT_SESSION_STRING else 'session_bot',
            API_ID, API_HASH
        )
        await bot_client.start(bot_token=BOT_TOKEN)
        
        entity = await bot_client.get_entity(CHANNEL_LINK)
        await bot_client.send_message(entity, message, link_preview=False)
        logger.info(f"Сообщение отправлено в Telegram")
    except Exception as e:
        logger.error(f"Ошибка отправки в Telegram: {e}")
    finally:
        if bot_client.is_connected():
            await bot_client.disconnect()

# ========== MAIN ==========
async def main():
    logger.info("Запуск сбора новостей BBC за последние 4 часа")
    
    now = datetime.now(TIMEZONE)
    cutoff = now - PERIOD
    news_items = []
    
    # Сбор новостей из всех RSS-лент
    for url in RSS_FEEDS:
        xml = fetch_feed_xml(url)
        if not xml:
            continue
            
        parsed = parse_feed_items(xml, cutoff)
        logger.info(f"{url}: найдено {len(parsed)} статей за последние 4 часа")
        news_items.extend(parsed)
    
    # Формирование сообщения для Telegram
    if news_items:
        message = "📰 *Последние новости BBC за 4 часа:*\n\n"
        for item in news_items:
            message += f"• [{item['title']}]({item['link']})\n"
        
        # Отправка сообщения в Telegram
        await send_to_telegram_channel(message)
        logger.info(f"Отправлено {len(news_items)} новостей в Telegram")
    else:
        logger.info("Нет новостей для отправки")
        await send_to_telegram_channel("ℹ️ За последние 4 часа новостей от BBC не обнаружено")

def calculate_next_run():
    """Вычисляет время следующего запуска (00:00, 04:00, 08:00 и т.д. по Москве)"""
    now = datetime.now(MOSCOW_TZ)
    current_hour = now.hour

    # Вычисляем ближайший час, кратный 4
    target_hour = ((current_hour // 4) * 4 + 4) % 24
    next_run = now.replace(
        hour=target_hour,
        minute=0,
        second=0,
        microsecond=0
    )

    # Если ближайшее время уже прошло сегодня, планируем на завтра
    if next_run < now:
        next_run += timedelta(days=1)
    
    logger.info(f"Следующий запуск в: {next_run.strftime('%Y-%m-%d %H:%M:%S %Z%z')}")
    return next_run

async def scheduler():
    """Планировщик, запускающий задачу каждые 4 часа"""
    while True:
        next_run = calculate_next_run()
        sleep_seconds = (next_run - datetime.now(MOSCOW_TZ)).total_seconds()
        
        logger.info(f"Ожидание {sleep_seconds / 3600:.2f} часов до следующего запуска")
        await asyncio.sleep(sleep_seconds)
        
        try:
            await main()
        except Exception as e:
            logger.error(f"Ошибка в основном задании: {e}")

if __name__ == '__main__':
    asyncio.run(scheduler())