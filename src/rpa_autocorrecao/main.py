import logging

from playwright.sync_api import Page, sync_playwright
from tenacity import retry, stop_after_attempt, wait_exponential

from rpa_autocorrecao.config import settings

logger = logging.getLogger(__name__)


@retry(stop=stop_after_attempt(3), wait=wait_exponential(max=10), reraise=True)
def ler_titulo(page: Page, url: str) -> str:
    page.goto(url)
    return page.title()


def main() -> None:
    logging.basicConfig(level=settings.log_level)
    with sync_playwright() as p:
        # Usa o Edge ja instalado no Windows, sem baixar outro navegador.
        browser = p.chromium.launch(channel="msedge", headless=settings.headless)
        try:
            logger.info("Titulo: %s", ler_titulo(browser.new_page(), "https://example.com"))
        finally:
            browser.close()


if __name__ == "__main__":
    main()
