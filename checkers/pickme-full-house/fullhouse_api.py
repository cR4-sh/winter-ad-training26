import random
import re
from typing import Any, Optional
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

PORT = 10000
REQUEST_TIMEOUT = 10
USER_AGENTS = [f"python-requests/2.{minor}.0" for minor in range(15, 28)]
EVENT_ID_PATTERN = re.compile(r"/event/([A-Za-z0-9_-]+)")


class FullHouseApi:
    """Клиент для регистрации, событий, оракула и рулетки."""

    def __init__(self, host: str) -> None:
        self.host = host
        self.port = PORT
        self.base_url = f"http://{self.host}:{self.port}"
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": random.choice(USER_AGENTS)})

    def _request(
        self,
        method: str,
        path: str,
        **kwargs: Any,
    ) -> Optional[requests.Response]:
        kwargs.setdefault("timeout", REQUEST_TIMEOUT)
        try:
            return self.session.request(method, f"{self.base_url}{path}", **kwargs)
        except requests.RequestException:
            return None

    def ping(self) -> bool:
        response = self._request("GET", "/login")
        if response is None or response.status_code != 200:
            return False
        page = BeautifulSoup(response.text, "html.parser")
        if page.title is None:
            return False
        return "pickme full house" in page.title.get_text(strip=True)

    def register(
        self,
        username: str,
        password: str,
        password_repeat: Optional[str] = None,
    ) -> bool:
        repeat = password if password_repeat is None else password_repeat
        response = self._request(
            "POST",
            "/register",
            data={"user": username, "pwd": password, "pwd2": repeat},
            allow_redirects=False,
        )
        if response is None or response.status_code != 302:
            return False
        return "login" in response.headers.get("Location", "")

    def login(self, username: str, password: str) -> bool:
        response = self._request(
            "POST",
            "/login",
            data={"user": username, "pwd": password},
            allow_redirects=False,
        )
        if response is None or response.status_code != 302:
            return False
        return urlparse(response.headers.get("Location", "")).path == "/"

    def create_event(
        self,
        question: str,
        outcome: str,
        metadata: str,
    ) -> Optional[str]:
        data = {
            "question": question,
            "outcome": outcome,
            "metadata": metadata,
        }
        response = self._request(
            "POST",
            "/events/create",
            data=data,
            allow_redirects=False,
        )
        if response is None or response.status_code != 302:
            return None
        location = urlparse(response.headers.get("Location", ""))
        match = EVENT_ID_PATTERN.search(location.path)
        return match.group(1) if match else None

    def get_page(self, path: str) -> Optional[str]:
        response = self._request("GET", path)
        if response is None or response.status_code != 200:
            return None
        return response.text

    def get_event(self, event_id: str) -> Optional[str]:
        return self.get_page(f"/event/{event_id}")

    def get_commitment(self, event_id: str) -> Optional[dict[str, str]]:
        page_text = self.get_event(event_id)
        if page_text is None:
            return None
        page = BeautifulSoup(page_text, "html.parser")
        commitment: dict[str, str] = {}
        for key, element_id in (
            ("c", "commit-c"),
            ("n", "commit-n"),
            ("e", "commit-e"),
        ):
            element = page.find(id=element_id)
            if element is None:
                return None
            commitment[key] = element.get_text(strip=True)
        return commitment

    def get_oracle(self, event_id: str) -> Optional[str]:
        return self.get_page(f"/event/{event_id}/oracle")

    def get_balance(self) -> Optional[int]:
        page_text = self.get_page("/profile")
        if page_text is None:
            return None
        page = BeautifulSoup(page_text, "html.parser")
        for term in page.find_all("dt"):
            if term.get_text(strip=True) != "Баланс":
                continue
            value = term.find_next_sibling("dd")
            if value is None:
                return None
            match = re.search(r"(\d+)", value.get_text(strip=True))
            return int(match.group(1)) if match else None
        return None

    def sit(self, chair: int) -> bool:
        response = self._request(
            "POST",
            "/chairs/sit",
            data={"chair": str(chair)},
            allow_redirects=False,
        )
        if response is None or response.status_code != 302:
            return False
        return response.headers.get("Location", "").endswith("/chairs")

    def spin(self, event_id: str) -> Optional[str]:
        response = self._request(
            "POST",
            "/roulette/spin",
            data={"event_id": event_id},
        )
        if response is None or response.status_code != 200:
            return None
        return response.text
