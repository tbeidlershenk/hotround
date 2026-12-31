import time
import requests
from logger import logger

headers = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none"
}


MAX_RATE_LIMIT_RETRIES = 5
DEFAULT_RETRY_AFTER = 60


def get_request_avoid_rate_limit(url: str, sleep_time: int = 2) -> requests.Response:
    """
    Makes a GET request, then sleeps to throttle the caller. If rate limited, waits for as long as
    the server asks (or DEFAULT_RETRY_AFTER seconds) and retries up to MAX_RATE_LIMIT_RETRIES times.
    Args:
        url (str): The URL to send the GET request to.
        sleep_time (int, optional): Seconds to sleep after a successful request. Defaults to 2.
    Returns:
        requests.Response: The response object from the GET request.
    Raises:
        requests.exceptions.HTTPError: If the response has an error status, including a 429 that outlasts the retries.
    """

    for _ in range(MAX_RATE_LIMIT_RETRIES):
        response = requests.get(url, timeout=30)
        if response.status_code != 429:
            break
        retry_after = response.headers.get("Retry-After", "")
        delay = int(retry_after) if retry_after.isdigit() else DEFAULT_RETRY_AFTER
        logger.info(f"Rate limited, retrying in {delay}s: {url}")
        time.sleep(delay)
    else:
        response = requests.get(url, timeout=30)

    response.raise_for_status()
    time.sleep(sleep_time)
    return response
