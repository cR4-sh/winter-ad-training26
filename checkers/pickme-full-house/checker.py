import random
import sys
from typing import Optional

from bs4 import BeautifulSoup
from checklib import BaseChecker, Status, assert_, assert_eq, cquit, rnd_password

import fullhouse_api
from fullhouse_generator import fullhouse_question, fullhouse_username

SMOKE_PAGES = (
    ("/events", "/events/create"),
    ("/roulette", 'name="event_id"'),
    ("/chairs", 'id="round-countdown"'),
)
SPIN_BALANCE_DELTAS = (-10, -6, 90)
CHAIR_SIT_ATTEMPTS = 2


def _selected_chair(page_text: str) -> Optional[str]:
    page = BeautifulSoup(page_text, "html.parser")
    card = page.select_one(".chair-card.chair-mine")
    if card is None:
        return None
    title = card.find(class_="chair-title")
    return title.get_text(strip=True) if title is not None else None


class Checker(BaseChecker):
    vulns: int = 3
    timeout: int = 20
    uses_attack_data: bool = True

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.api = fullhouse_api.FullHouseApi(self.host)

    def check(self) -> None:
        assert_(self.api.ping(), "Service is down", Status.DOWN)

        username = fullhouse_username()
        password = rnd_password(16)
        assert_(
            self.api.register(username, password, password),
            "Smoke registration failed",
            Status.DOWN,
        )
        assert_(self.api.login(username, password), "Smoke login failed", Status.DOWN)

        for path, marker in SMOKE_PAGES:
            page_text = self.api.get_page(path)
            assert_(
                page_text is not None and marker in page_text,
                f"Smoke page failed: {path}",
                Status.DOWN,
            )

        profile_text = self.api.get_page("/profile")
        assert_(
            profile_text is not None
            and username in profile_text
            and "/profile/buy-flag" in profile_text,
            "Smoke page failed: /profile",
            Status.DOWN,
        )

        self._check_chairs()
        self.cquit(Status.OK)

    def _check_chairs(self) -> None:
        for chair in (1, 2):
            shown = False
            for _ in range(CHAIR_SIT_ATTEMPTS):
                assert_(self.api.sit(chair), "Chair sit failed", Status.DOWN)
                page_text = self.api.get_page("/chairs")
                assert_(page_text is not None, "Chairs page unavailable", Status.DOWN)
                if _selected_chair(page_text) == f"СТУЛ {chair}":
                    shown = True
                    break
            assert_(shown, f"Chair {chair} is not shown as selected", Status.DOWN)

    def put(self, flag_id: str, flag: str, vuln: str) -> None:
        username = fullhouse_username()
        password = rnd_password(16)

        assert_(self.api.register(username, password, password), "Registration failed")
        assert_(self.api.login(username, password), "Login failed")

        outcome = random.choice(("YES", "NO"))
        question = fullhouse_question()

        event_id = self.api.create_event(question, outcome, flag)
        assert_(event_id is not None, "Event creation failed")

        commitment = self.api.get_commitment(event_id)
        assert_(commitment is not None, "Commitment missing")
        c_hex = commitment["c"]

        self._check_spin(event_id)

        public = {"user": username, "event_id": event_id}
        private = f"{username}:{password}:{event_id}:{c_hex}"
        self.cquit(Status.OK, public, private)

    def _check_spin(self, event_id: str) -> None:
        balance_before = self.api.get_balance()
        assert_(balance_before is not None, "Profile balance unavailable")

        spin_result = self.api.spin(event_id)
        assert_(spin_result is not None, "Spin failed")

        balance_after = self.api.get_balance()
        assert_(balance_after is not None, "Profile balance unavailable")
        delta = balance_after - balance_before
        assert_(delta in SPIN_BALANCE_DELTAS, f"Unexpected spin balance delta: {delta}")

        roulette_page = self.api.get_page("/roulette")
        assert_(roulette_page is not None, "Roulette page unavailable")
        page = BeautifulSoup(roulette_page, "html.parser")
        assert_(page.find(class_="history-item") is not None, "Spin history missing")

    def get(self, flag_id: str, flag: str, vuln: str) -> None:
        username, password, event_id, c_hex = flag_id.split(":", 3)

        assert_(self.api.login(username, password), "Login failed", Status.CORRUPT)

        commitment = self.api.get_commitment(event_id)
        assert_(commitment is not None, "Commitment missing", Status.CORRUPT)
        assert_eq(commitment["c"], c_hex, "Commitment mismatch", Status.CORRUPT)

        oracle = self.api.get_oracle(event_id)
        assert_(oracle is not None, "Oracle unavailable", Status.CORRUPT)
        oracle_text = BeautifulSoup(oracle, "html.parser").get_text()
        assert_(flag in oracle_text, "Flag missing in oracle", Status.CORRUPT)

        self.cquit(Status.OK)


if __name__ == "__main__":
    c = Checker(sys.argv[2])
    try:
        c.action(sys.argv[1], *sys.argv[3:])
    except c.get_check_finished_exception():
        cquit(Status(c.status), c.public, c.private)
