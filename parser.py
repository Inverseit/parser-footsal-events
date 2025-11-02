# pyright: reportMissingImports=false
import os
import re
import time
from typing import List, Tuple

from selenium import webdriver  # type: ignore
from selenium.webdriver.common.by import By  # type: ignore
from selenium.webdriver.support.ui import WebDriverWait, Select  # type: ignore
from selenium.webdriver.support import expected_conditions as EC  # type: ignore
from selenium.common.exceptions import TimeoutException, StaleElementReferenceException  # type: ignore
from webdriver_manager.chrome import ChromeDriverManager  # type: ignore
from selenium.webdriver.chrome.service import Service  # type: ignore


BASE_URL = "https://www.futsalplanet.com/championship.aspx"
OUTPUT_ROOT = os.path.join(os.path.dirname(__file__), "outputs", "championship")
YEAR_START = 1996
YEAR_END = 2025


def slugify(text: str) -> str:
    text = re.sub(r"[\\/:*?\"<>|]", " ", text)
    text = re.sub(r"\s+", "_", text).strip("_")
    return text or "untitled"


def ensure_dir(path: str) -> None:
    if not os.path.isdir(path):
        os.makedirs(path, exist_ok=True)


def write_html(content_html: str, out_path: str) -> None:
    ensure_dir(os.path.dirname(out_path))
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(content_html)


def wait_for_staleness_and_refetch(driver: webdriver.Chrome, old_element, locator: Tuple[str, str], timeout: int = 25):
    try:
        WebDriverWait(driver, timeout).until(EC.staleness_of(old_element))
    except TimeoutException:
        pass
    return WebDriverWait(driver, timeout).until(EC.presence_of_element_located(locator))


def build_driver(show: bool = False) -> webdriver.Chrome:
    options = webdriver.ChromeOptions()
    if not show:
        options.add_argument("--headless=new")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-gpu")
    options.add_argument("--window-size=1400,1000")
    service = Service(ChromeDriverManager().install())
    driver = webdriver.Chrome(service=service, options=options)
    driver.set_page_load_timeout(45)
    return driver


def get_select(driver: webdriver.Chrome, select_id: str) -> Select:
    elem = WebDriverWait(driver, 25).until(EC.presence_of_element_located((By.ID, select_id)))
    return Select(elem)


def list_competitions(driver: webdriver.Chrome) -> List[Tuple[str, str]]:
    comps_select = get_select(driver, "ctl00_ContentPlaceHolder1_cmb02")
    options = []
    for opt in comps_select.options:
        value = opt.get_attribute("value")
        text = opt.text.strip()
        if not value:
            continue
        options.append((value, text))
    return options


def click_rounds_and_save(driver: webdriver.Chrome, year: int, competition_text: str) -> None:
    rounds_container = WebDriverWait(driver, 20).until(
        EC.presence_of_element_located((By.ID, "ctl00_ContentPlaceHolder1_pnlFasi"))
    )
    round_links = rounds_container.find_elements(By.CSS_SELECTOR, "a.lnkButton")

    if not round_links:
        return

    for idx in range(len(round_links)):
        rounds_container = driver.find_element(By.ID, "ctl00_ContentPlaceHolder1_pnlFasi")
        round_links = rounds_container.find_elements(By.CSS_SELECTOR, "a.lnkButton")
        if idx >= len(round_links):
            break

        link = round_links[idx]
        round_name = link.text.strip() or f"round_{idx+1}"

        content_panel = driver.find_element(By.ID, "ctl00_ContentPlaceHolder1_pnlGare")
        link.click()

        try:
            WebDriverWait(driver, 25).until(EC.staleness_of(content_panel))
        except TimeoutException:
            pass

        content_panel = WebDriverWait(driver, 25).until(
            EC.presence_of_element_located((By.ID, "ctl00_ContentPlaceHolder1_pnlGare"))
        )

        html = content_panel.get_attribute("outerHTML") or ""
        out_dir = os.path.join(OUTPUT_ROOT, str(year), slugify(competition_text))
        file_path = os.path.join(out_dir, f"{slugify(round_name)}.html")
        write_html(html, file_path)

        time.sleep(0.3)


def scrape():
    ensure_dir(OUTPUT_ROOT)
    show_browser = os.environ.get("SHOW_BROWSER") == "1"
    driver = build_driver(show=show_browser)
    try:
        driver.get(BASE_URL)

        for year in range(YEAR_START, YEAR_END + 1):
            year_select_elem = WebDriverWait(driver, 25).until(
                EC.presence_of_element_located((By.ID, "ctl00_ContentPlaceHolder1_cmb01"))
            )
            year_select = Select(year_select_elem)

            try:
                year_select.select_by_value(str(year))
            except Exception:
                # If the year is missing, skip
                continue

            # Wait for competitions select to be present/ready after postback (no staleness wait)
            WebDriverWait(driver, 20).until(
                EC.presence_of_element_located((By.ID, "ctl00_ContentPlaceHolder1_cmb02"))
            )

            time.sleep(0.2)

            competitions = list_competitions(driver)
            for comp_value, comp_text in competitions:
                comps_select_elem = WebDriverWait(driver, 20).until(
                    EC.presence_of_element_located((By.ID, "ctl00_ContentPlaceHolder1_cmb02"))
                )
                comps_select = Select(comps_select_elem)

                try:
                    comps_select.select_by_value(comp_value)
                except StaleElementReferenceException:
                    comps_select_elem = WebDriverWait(driver, 20).until(
                        EC.presence_of_element_located((By.ID, "ctl00_ContentPlaceHolder1_cmb02"))
                    )
                    comps_select = Select(comps_select_elem)
                    comps_select.select_by_value(comp_value)
                except Exception:
                    # If the option disappears for some reason, skip it
                    continue

                # Wait for rounds container to be present after competition postback
                WebDriverWait(driver, 20).until(
                    EC.presence_of_element_located((By.ID, "ctl00_ContentPlaceHolder1_pnlFasi"))
                )

                try:
                    click_rounds_and_save(driver, year, comp_text)
                except Exception:
                    # Skip problematic competition, continue to next
                    continue

    finally:
        driver.quit()


if __name__ == "__main__":
    scrape()


