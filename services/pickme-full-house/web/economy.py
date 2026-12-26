import time

import db
from config import ACCRUAL_AMOUNT, ACCRUAL_INTERVAL, ACCRUAL_RETRIES


def accrue(username: str, now: int | None = None) -> int:
    current = int(time.time()) if now is None else now
    for _ in range(ACCRUAL_RETRIES):
        state = db.get_balance_state(username)
        if state is None:
            return 0
        balance, last_accrual = state
        ticks = max(0, current - last_accrual) // ACCRUAL_INTERVAL
        if ticks == 0:
            return balance
        new_balance = balance + ticks * ACCRUAL_AMOUNT
        new_last_accrual = last_accrual + ticks * ACCRUAL_INTERVAL
        if db.apply_accrual(username, new_balance, new_last_accrual, last_accrual):
            return new_balance
    return db.get_balance(username)


def get_balance(username: str) -> int:
    return db.get_balance(username)


def spend(username: str, amount: int) -> bool:
    if amount <= 0:
        return False
    return db.debit_balance(username, amount)


def credit(username: str, amount: int) -> None:
    if amount > 0:
        db.credit_balance(username, amount)


def penalize(username: str, amount: int) -> None:
    if amount > 0:
        db.debit_balance_up_to(username, amount)
