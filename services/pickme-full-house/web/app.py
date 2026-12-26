import logging
import re
import secrets
import sqlite3
import time
from functools import wraps
from threading import Thread
from typing import Any, Callable

from flask import (
    Flask,
    abort,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.serving import make_server

import chairs
import crypto
import db
import economy
import roulette
from config import (
    DEFAULT_PORT,
    DEFAULT_VOTING_SECONDS,
    EQUAL_CHANCE,
    EVENT_ID_BYTES,
    EVENT_OUTCOMES,
    FLAG_PRICE,
    MAX_METADATA_BYTES,
    MAX_REQUEST_BYTES,
    MIN_BET,
    PASSWORD_MAX_LENGTH,
    PASSWORD_MIN_LENGTH,
    PERCENT_DIGITS,
    PERCENT_SCALE,
    QUESTION_MAX_LENGTH,
    RESULT_DISPLAY_SECONDS,
    SCHEDULER_INTERVAL_SECONDS,
    SESSION_SECRET_BYTES,
    SESSION_SECRET_PATH,
    STORAGE_DIR,
    USERNAME_MAX_LENGTH,
    USERNAME_MIN_LENGTH,
    USERNAME_PATTERN,
)

USERNAME_RE = re.compile(USERNAME_PATTERN)
LOGGER = logging.getLogger(__name__)


def _load_session_secret() -> str:
    if SESSION_SECRET_PATH.exists():
        stored = SESSION_SECRET_PATH.read_text(encoding="utf-8").strip()
        if stored:
            return stored
    STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    generated = secrets.token_hex(SESSION_SECRET_BYTES)
    SESSION_SECRET_PATH.write_text(generated, encoding="utf-8")
    return generated


app = Flask(__name__)
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["MAX_CONTENT_LENGTH"] = MAX_REQUEST_BYTES
app.secret_key = _load_session_secret()
db.init_db()
crypto.load_keypair()


def login_required(view: Callable[..., Any]) -> Callable[..., Any]:
    @wraps(view)
    def wrapped(*args: Any, **kwargs: Any) -> Any:
        if not session.get("agent"):
            return redirect(url_for("login"))
        return view(*args, **kwargs)

    return wrapped


@app.before_request
def refresh_session_and_accrual() -> None:
    username = session.get("agent")
    if not username:
        return
    if db.get_user(username) is None:
        session.clear()
        return
    economy.accrue(username)


@app.context_processor
def inject_current_player() -> dict[str, Any]:
    return {
        "agent": session.get("agent"),
        "username_max": USERNAME_MAX_LENGTH,
        "ad_banner": chairs.current_ad(),
    }


def _validate_username(username: str) -> str | None:
    if not USERNAME_MIN_LENGTH <= len(username) <= USERNAME_MAX_LENGTH:
        return (
            f"Имя игрока должно быть от {USERNAME_MIN_LENGTH} "
            f"до {USERNAME_MAX_LENGTH} символов"
        )
    if USERNAME_RE.fullmatch(username) is None:
        return "Имя игрока может содержать только латинские буквы, цифры и _"
    return None


def _validate_passwords(password: str, password_repeat: str) -> str | None:
    if not PASSWORD_MIN_LENGTH <= len(password) <= PASSWORD_MAX_LENGTH:
        return (
            f"Пароль должен быть от {PASSWORD_MIN_LENGTH} "
            f"до {PASSWORD_MAX_LENGTH} символов"
        )
    if password != password_repeat:
        return "Пароли не совпадают"
    return None


def _event_view(event: sqlite3.Row) -> dict[str, Any]:
    pool_yes = int(event["pool_yes"])
    pool_no = int(event["pool_no"])
    total = pool_yes + pool_no
    if total > 0:
        yes_chance = round(pool_yes * PERCENT_SCALE / total, PERCENT_DIGITS)
        no_chance = round(pool_no * PERCENT_SCALE / total, PERCENT_DIGITS)
    else:
        yes_chance = EQUAL_CHANCE
        no_chance = EQUAL_CHANCE
    return {
        "id": event["id"],
        "question": event["question"],
        "author": event["author"],
        "deadline": event["deadline"],
        "status": event["status"],
        "pool_yes": pool_yes,
        "pool_no": pool_no,
        "yes_chance": yes_chance,
        "no_chance": no_chance,
        "resolved_outcome": (
            event["resolved_outcome"] if event["status"] == "resolved" else None
        ),
    }


def _resolve_event_row(event_row: sqlite3.Row, resolved_at: int) -> bool:
    try:
        payload = crypto.decrypt_payload(event_row["meta_c"])
    except ValueError:
        return False
    payouts = db.resolve_event(event_row["id"], payload["outcome"], resolved_at)
    if payouts is None:
        return False
    for winner, payout in payouts:
        economy.credit(winner, payout)
    return True


def _is_event_author(event_row: sqlite3.Row, username: str) -> bool:
    return event_row["author"].casefold() == username.casefold()


def _finalize_due_events(current_time: int) -> None:
    for event_row in db.list_due_active_events(current_time):
        _resolve_event_row(event_row, int(event_row["deadline"]))


def _event_redirect(
    event_id: str,
    message: str | None = None,
    category: str = "error",
) -> Any:
    if message is not None:
        flash(message, category)
    return redirect(url_for("event_page", event_id=event_id))


def _render_create_form(form: Any, status_code: int = 200) -> Any:
    return (
        render_template(
            "create_event.html",
            form=form,
            question_max=QUESTION_MAX_LENGTH,
            metadata_max=MAX_METADATA_BYTES,
        ),
        status_code,
    )


def _error_page(code: int, message: str) -> tuple[str, int]:
    return render_template("error.html", code=code, message=message), code


@app.errorhandler(400)
def handle_bad_request(_error: Any) -> tuple[str, int]:
    return _error_page(400, "Некорректный запрос")


@app.errorhandler(403)
def handle_forbidden(_error: Any) -> tuple[str, int]:
    return _error_page(403, "Доступ запрещён")


@app.errorhandler(404)
def handle_not_found(_error: Any) -> tuple[str, int]:
    return _error_page(404, "Страница не найдена")


@app.errorhandler(405)
def handle_method_not_allowed(_error: Any) -> tuple[str, int]:
    return _error_page(405, "Метод не поддерживается")


@app.errorhandler(413)
def handle_request_too_large(_error: Any) -> tuple[str, int]:
    return _error_page(413, "Слишком большой запрос")


@app.errorhandler(500)
def handle_server_error(_error: Any) -> tuple[str, int]:
    return _error_page(500, "Внутренняя ошибка сервиса")


@app.route("/login", methods=["GET", "POST"])
def login() -> Any:
    if request.method == "POST":
        username = (request.form.get("user") or "").strip()
        password = request.form.get("pwd") or ""
        user = db.get_user(username)
        if user is not None and check_password_hash(user["password_hash"], password):
            session.clear()
            session["agent"] = username
            return redirect(url_for("lobby"))
        flash("Неверное имя игрока или пароль", "error")
    return render_template("login.html")


@app.route("/register", methods=["GET", "POST"])
def register() -> Any:
    if request.method != "POST":
        return render_template("register.html")

    username = (request.form.get("user") or "").strip()
    password = request.form.get("pwd") or ""
    password_repeat = request.form.get("pwd2") or ""
    error = _validate_username(username) or _validate_passwords(
        password, password_repeat
    )
    if error is not None:
        flash(error, "error")
        return render_template("register.html")

    try:
        db.create_user(username, generate_password_hash(password), int(time.time()))
    except sqlite3.IntegrityError:
        flash("Игрок с таким именем уже существует", "error")
        return render_template("register.html")
    except sqlite3.Error:
        flash("Не удалось создать игрока, попробуйте ещё раз", "error")
        return render_template("register.html")

    flash("Игрок создан! Теперь войдите в аккаунт.", "success")
    return redirect(url_for("login"))


@app.route("/logout")
@login_required
def logout() -> Any:
    session.clear()
    return redirect(url_for("login"))


@app.route("/")
@login_required
def lobby() -> Any:
    return render_template(
        "lobby.html",
        balance=economy.get_balance(session["agent"]),
    )


@app.route("/events")
@login_required
def events_page() -> Any:
    rows = db.list_visible_events(RESULT_DISPLAY_SECONDS, int(time.time()))
    return render_template("events.html", events=[_event_view(row) for row in rows])


@app.route("/events/create", methods=["GET", "POST"])
@login_required
def create_event_page() -> Any:
    if request.method == "GET":
        return _render_create_form({})

    question = (request.form.get("question") or "").strip()
    outcome = (request.form.get("outcome") or "").strip().upper()
    metadata = request.form.get("metadata") or ""

    errors: list[str] = []
    if not 1 <= len(question) <= QUESTION_MAX_LENGTH:
        errors.append(f"Вопрос должен быть от 1 до {QUESTION_MAX_LENGTH} символов")
    if outcome not in EVENT_OUTCOMES:
        errors.append("Исход должен быть YES или NO")

    meta_c = ""
    if not errors:
        try:
            meta_c = crypto.encrypt_payload(outcome, metadata)
        except ValueError as exc:
            errors.append(str(exc))

    if errors:
        for message in errors:
            flash(message, "error")
        return _render_create_form(request.form, 400)

    current_time = int(time.time())
    event_id = secrets.token_hex(EVENT_ID_BYTES)
    db.create_event(
        event_id=event_id,
        author=session["agent"],
        question=question,
        deadline=current_time + DEFAULT_VOTING_SECONDS,
        created_at=current_time,
        meta_c=meta_c,
    )
    flash("Событие создано!", "success")
    return redirect(url_for("event_page", event_id=event_id))


@app.route("/event/<event_id>")
@login_required
def event_page(event_id: str) -> Any:
    event_row = db.get_event(event_id)
    if event_row is None:
        abort(404)
    return render_template(
        "event.html",
        event=_event_view(event_row),
        commitment=crypto.public_commitment(event_row["meta_c"]),
        is_author=_is_event_author(event_row, session["agent"]),
        min_bet=MIN_BET,
    )


@app.route("/event/<event_id>/oracle")
@login_required
def oracle_page(event_id: str) -> Any:
    event_row = db.get_event(event_id)
    if event_row is None:
        abort(404)
    if not _is_event_author(event_row, session["agent"]):
        abort(403)
    try:
        payload = crypto.decrypt_payload(event_row["meta_c"])
    except ValueError:
        return _event_redirect(
            event_id,
            "Не удалось расшифровать метаданные события",
        )
    return render_template(
        "oracle.html",
        event=_event_view(event_row),
        outcome=payload["outcome"],
        meta=payload["meta"],
    )


@app.route("/event/<event_id>/bet", methods=["POST"])
@login_required
def bet_page(event_id: str) -> Any:
    event_row = db.get_event(event_id)
    if event_row is None:
        abort(404)

    option = (request.form.get("option") or "").strip().upper()
    try:
        amount = int((request.form.get("amount") or "").strip())
    except (TypeError, ValueError):
        return _event_redirect(event_id, "Ставка должна быть целым числом")
    if amount < MIN_BET:
        return _event_redirect(event_id, f"Минимальная ставка — {MIN_BET} PMC")
    if option not in EVENT_OUTCOMES:
        return _event_redirect(event_id, "Выберите исход YES или NO")

    current_time = int(time.time())
    if event_row["status"] != "active" or event_row["deadline"] <= current_time:
        return _event_redirect(event_id, "Событие уже недоступно для ставок")

    username = session["agent"]
    if amount > economy.get_balance(username) or not economy.spend(username, amount):
        return _event_redirect(event_id, "Недостаточно пикмикоинов для ставки")

    if not db.place_bet(event_id, username, option, amount, current_time):
        economy.credit(username, amount)
        return _event_redirect(event_id, "Ставка не принята: событие уже недоступно")

    return _event_redirect(
        event_id,
        f"Ставка {amount} PMC на {option} принята!",
        "success",
    )


@app.route("/roulette")
@login_required
def roulette_page() -> Any:
    return render_template(
        "roulette.html",
        events=db.list_active_events(int(time.time())),
        history=roulette.history(session["agent"]),
        balance=economy.get_balance(session["agent"]),
        spin_cost=roulette.SPIN_COST,
        small_win=roulette.SMALL_WIN,
        jackpot_win=roulette.JACKPOT_WIN,
        symbols=list(roulette.SYMBOLS),
    )


@app.route("/roulette/spin", methods=["POST"])
@login_required
def spin_page() -> Any:
    username = session["agent"]
    event_id = (request.form.get("event_id") or "").strip()
    event_row = db.get_event(event_id) if event_id else None
    if (
        event_row is None
        or event_row["status"] != "active"
        or event_row["deadline"] <= int(time.time())
    ):
        flash("Выберите активное событие для джекпота", "error")
        return redirect(url_for("roulette_page"))

    if not economy.spend(username, roulette.SPIN_COST):
        flash(
            f"Недостаточно пикмикоинов: спин стоит {roulette.SPIN_COST} PMC",
            "error",
        )
        return redirect(url_for("roulette_page"))

    moment = time.time()
    reels = roulette.roll(moment)
    jackpot = roulette.is_jackpot(reels)
    small_win = roulette.is_small_win(reels)
    if jackpot:
        economy.credit(username, roulette.JACKPOT_WIN)
    elif small_win:
        economy.credit(username, roulette.SMALL_WIN)
    db.add_spin(username, event_id, reels, jackpot, int(moment))

    jackpot_meta: str | None = None
    if jackpot:
        try:
            jackpot_meta = crypto.decrypt_payload(event_row["meta_c"])["meta"]
        except ValueError:
            flash("Не удалось расшифровать метаданные события", "error")

    return render_template(
        "spin_result.html",
        reels=reels,
        jackpot=jackpot,
        small_win=small_win,
        jackpot_meta=jackpot_meta,
        event_question=event_row["question"],
        balance=economy.get_balance(username),
        small_win_amount=roulette.SMALL_WIN,
        jackpot_win_amount=roulette.JACKPOT_WIN,
    )


@app.route("/chairs")
@login_required
def chairs_page() -> Any:
    return render_template(
        "chairs.html",
        state=chairs.get_state(session["agent"]),
        survival_reward=chairs.SURVIVAL_REWARD,
        prick_penalty=chairs.PRICK_PENALTY,
    )


@app.route("/chairs/sit", methods=["POST"])
@login_required
def sit_page() -> Any:
    try:
        chair = int(request.form.get("chair") or "")
    except (TypeError, ValueError):
        chair = 0
    if not chairs.is_valid_chair(chair):
        flash("Выберите стул 1 или 2", "error")
        return redirect(url_for("chairs_page"))
    chairs.sit(session["agent"], chair)
    flash(f"Вы выбрали стул {chair}", "success")
    return redirect(url_for("chairs_page"))


def _render_profile(
    username: str,
    purchased_meta: str | None = None,
    purchased_question: str | None = None,
) -> Any:
    survived, pricked = db.get_chair_stats(username)
    return render_template(
        "profile.html",
        username=username,
        balance=economy.get_balance(username),
        survived=survived,
        pricked=pricked,
        badge=chairs.badge_for(survived, pricked),
        events=db.list_active_events(int(time.time())),
        flag_price=FLAG_PRICE,
        purchased_meta=purchased_meta,
        purchased_question=purchased_question,
    )


@app.route("/profile")
@login_required
def profile_page() -> Any:
    return _render_profile(session["agent"])


@app.route("/profile/buy-flag", methods=["POST"])
@login_required
def buy_flag_page() -> Any:
    username = session["agent"]
    event_id = (request.form.get("event_id") or "").strip()
    event_row = db.get_event(event_id) if event_id else None
    if event_row is None:
        flash("Выберите событие для покупки флага", "error")
        return redirect(url_for("profile_page"))

    try:
        metadata = crypto.decrypt_payload(event_row["meta_c"])["meta"]
    except ValueError:
        flash("Не удалось расшифровать метаданные события", "error")
        return redirect(url_for("profile_page"))

    if not economy.spend(username, FLAG_PRICE):
        flash(f"Недостаточно пикмикоинов: флаг стоит {FLAG_PRICE} PMC", "error")
        return redirect(url_for("profile_page"))

    return _render_profile(username, metadata, event_row["question"])


def _scheduler_tick(current_time: int) -> None:
    _finalize_due_events(current_time)
    chairs.sync_rounds(current_time)


def _scheduler_loop() -> None:
    while True:
        try:
            _scheduler_tick(int(time.time()))
        except Exception:
            LOGGER.exception("Ошибка фонового таймера")
        time.sleep(SCHEDULER_INTERVAL_SECONDS)


def _start_scheduler() -> None:
    Thread(target=_scheduler_loop, daemon=True).start()


def _start_ipv6_loopback_server() -> None:
    try:
        server = make_server("::1", DEFAULT_PORT, app, threaded=True)
    except OSError:
        return
    Thread(target=server.serve_forever, daemon=True).start()


if __name__ == "__main__":
    _start_scheduler()
    _start_ipv6_loopback_server()
    app.run(host="0.0.0.0", port=DEFAULT_PORT, debug=False)
