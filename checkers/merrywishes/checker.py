#!/usr/bin/env python3
"""ForcAD checker for MerryWishes (legitimate functionality only).

Actions:
    check <host>
    put   <host> <flag_id> <flag> <vuln>
    get   <host> <flag_id> <flag> <vuln>
    info  <host>

The host may optionally include a port ("host:port"); otherwise
MERRYWISHES_PORT or port 1337 is used.
"""

import hashlib
import os
import re
import secrets
import socket
import sys
import traceback
from collections import namedtuple
from contextlib import contextmanager

from checklib import BaseChecker, Status, cquit

PROMPT = b"\n> "
DEFAULT_PORT = int(os.environ.get("MERRYWISHES_PORT", "1337"))
SOCKET_TIMEOUT = 10.0
MAX_RESPONSE_SIZE = 16 * 1024 * 1024
MAX_WISH_LENGTH = 256
FLAG_IMPORTANCE = 10

DRAFT_LINE_RE = re.compile(rb"^(\d+)\. \[importance (\d+)\] (.*)$")
WISH_LINE_RE = re.compile(
    rb"^(\d+)\. \[(open|fulfilled)\] \[importance (\d+)\] (.*)$"
)

Wish = namedtuple("Wish", "id status importance payload")


class ProtocolError(Exception):
    pass


class Client:
    def __init__(self, host, port, timeout=SOCKET_TIMEOUT):
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.sock.settimeout(timeout)
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.buffer = b""

        try:
            self._read_until_prompt()
        except Exception:
            self.close()
            raise

    def _recv(self):
        chunk = self.sock.recv(4096)
        if not chunk:
            raise ProtocolError("connection closed before prompt")
        self.buffer += chunk
        if len(self.buffer) > MAX_RESPONSE_SIZE:
            raise ProtocolError("response exceeded size limit")
        return chunk

    def _read_until_prompt(self):
        while not self.buffer.endswith(PROMPT):
            self._recv()
        data = self.buffer
        self.buffer = b""
        return data

    def recv_until(self, marker):
        while marker not in self.buffer:
            self._recv()
        end = self.buffer.index(marker) + len(marker)
        data = self.buffer[:end]
        self.buffer = self.buffer[end:]
        return data

    def send_line(self, line):
        if isinstance(line, str):
            line = line.encode()
        if b"\n" in line or b"\r" in line:
            raise ValueError("command must be a single line")
        self.sock.sendall(line + b"\n")

    def command(self, line):
        self.send_line(line)
        return self._read_until_prompt()[: -len(PROMPT)]

    def quit(self):
        self.send_line(b"QUIT")
        data = bytearray(self.buffer)
        self.buffer = b""
        while True:
            chunk = self.sock.recv(4096)
            if not chunk:
                break
            data += chunk
        return bytes(data)

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


class Checker(BaseChecker):
    timeout = 20

    def __init__(self, host: str):
        super().__init__(host)
        self.port = DEFAULT_PORT
        if host.count(":") == 1:
            host_part, port_part = host.rsplit(":", 1)
            if host_part and port_part.isdigit():
                self.host = host_part
                self.port = int(port_part)

    # ------------------------------------------------------------------ helpers

    @contextmanager
    def _open(self):
        client = None
        try:
            try:
                client = Client(self.host, self.port)
            except (OSError, socket.timeout) as exc:
                self.cquit(Status.DOWN, "Service is unavailable", repr(exc))
            except ProtocolError as exc:
                self.cquit(Status.MUMBLE, "Service did not show a valid prompt",
                           str(exc))
            yield client
        finally:
            if client is not None:
                client.close()

    def _mumble(self, public, private=None):
        self.cquit(Status.MUMBLE, public, private if private is not None else public)

    def _require(self, condition, message, private=None):
        if not condition:
            self._mumble(message, private)

    def _text(self, response):
        try:
            return response.decode("utf-8")
        except UnicodeDecodeError:
            self._mumble("Service returned non-UTF-8 data", repr(response))

    def _command(self, client, line):
        try:
            return client.command(line)
        except socket.timeout as exc:
            self.cquit(Status.DOWN, "Service timed out", repr(exc))
        except OSError as exc:
            self.cquit(Status.DOWN, "Connection error", repr(exc))
        except ProtocolError as exc:
            self._mumble("Unexpected end of service response", str(exc))

    def _expect(self, client, line, expected):
        response = self._command(client, line)
        text = self._text(response)
        if expected not in text:
            command_name = line.split()[0] if isinstance(line, str) else "command"
            self.cquit(
                Status.MUMBLE,
                f"Unexpected response to {command_name}",
                f"Expected substring {expected!r}, got: {text!r}",
            )
        return text

    def _recv_until(self, client, marker):
        try:
            return client.recv_until(marker)
        except socket.timeout as exc:
            self._mumble("Expected confirmation prompt was not received", repr(exc))
        except OSError as exc:
            self.cquit(Status.DOWN, "Connection error while reading response",
                       repr(exc))
        except ProtocolError as exc:
            self._mumble("Connection closed before expected prompt", str(exc))

    def _gain_level(self, client, expected_level, confirm_level):
        try:
            client.send_line("GAIN_LVL")
        except OSError as exc:
            self.cquit(Status.DOWN, "Connection error while sending GAIN_LVL",
                       repr(exc))

        prompt = f"Confirm your new level (enter {expected_level}): ".encode()
        self._recv_until(client, prompt)

        response = self._command(client, str(confirm_level))
        return self._text(response)

    def _quit(self, client, expected="Goodbye."):
        try:
            response = client.quit()
        except socket.timeout as exc:
            self.cquit(Status.DOWN, "Service timed out during QUIT", repr(exc))
        except OSError as exc:
            self.cquit(Status.DOWN, "Connection error during QUIT", repr(exc))

        text = self._text(response)
        if expected not in text:
            self.cquit(Status.MUMBLE, "Unexpected QUIT response", text)

    def _parse_drafts(self, response):
        if response == b"No draft wishes.":
            return []

        drafts = []
        for line in response.splitlines():
            match = DRAFT_LINE_RE.match(line)
            if match is None:
                self._mumble("Malformed DRAFTS response", repr(response))
            drafts.append((
                int(match.group(1)),
                int(match.group(2)),
                match.group(3),
            ))
        return drafts

    def _parse_wishes(self, response):
        if response == b"No wishes yet." or response == b"No accessible wishes.":
            return []

        wishes = []
        for line in response.splitlines():
            match = WISH_LINE_RE.match(line)
            if match is None:
                self._mumble("Malformed LIST response", repr(response))
            wishes.append(Wish(
                id=int(match.group(1)),
                status=match.group(2).decode(),
                importance=int(match.group(3)),
                payload=match.group(4),
            ))
        return wishes

    @staticmethod
    def _find_santa_wish(wishes, importance, message):
        suffix = b": " + message.encode()
        for wish in wishes:
            if wish.importance == importance and wish.payload.endswith(suffix):
                return wish
        return None

    @staticmethod
    def _flag_account(flag_id):
        digest = hashlib.sha256(("merrywishes:" + flag_id).encode()).hexdigest()
        return "f" + digest[:16], "p" + digest[16:32]

    def _validate_flag(self, flag):
        flag_bytes = flag.encode()
        if (not flag_bytes or len(flag_bytes) > MAX_WISH_LENGTH or
                b"\n" in flag_bytes or b"\r" in flag_bytes):
            self.cquit(Status.ERROR, "Unsupported flag value",
                       f"flag length={len(flag_bytes)}")
        return flag_bytes

    # -------------------------------------------------------------- check action

    def check(self, *_args, **_kwargs):
        suffix = secrets.token_hex(5)
        helper = f"helper_{suffix}"
        santa = f"santa_{suffix}"
        password = f"pw_{suffix}"
        base = f"mw-{suffix}"

        imp1 = [f"{base}-imp1-{i}" for i in range(6)]
        imp2 = f"{base}-imp2"
        imp3 = f"{base}-imp3"
        imp10 = f"{base}-imp10"

        # Logged-out behaviour.
        with self._open() as client:
            self._expect(client, "LIST", "Please LOGIN first.")
            self._expect(client, "LOGOUT", "Please LOGIN first.")
            self._expect(client, "WISH 1 x", "Please LOGIN first.")
            self._expect(client, "DRAFTS", "Please LOGIN first.")
            self._expect(client, "DELETE 1", "Please LOGIN first.")
            self._expect(client, "COMMIT", "Please LOGIN first.")
            self._expect(client, "GAIN_LVL", "Please LOGIN first.")
            self._expect(client, "FULFILL 1", "Please LOGIN first.")
            self._expect(client, "SEARCH nobody", "Please LOGIN first.")
            self._quit(client)

        # User registration, draft workflow, deletion, commit and user LIST.
        with self._open() as client:
            self._expect(client, f"REGISTER {helper} {password} user",
                        "Registered successfully.")
            self._expect(client, f"REGISTER {helper} {password} user",
                        "Username already exists.")
            self._expect(client, f"REGISTER {helper}_x {password} admin",
                        "Role must be 'user' or 'santa'.")
            self._expect(client, f"LOGIN {helper} wrong",
                        "Invalid username or password.")
            self._expect(client, f"LOGIN {helper} {password}",
                        f"Logged in as {helper} (user).")
            self._expect(client, f"LOGIN {helper} {password}",
                        "Already logged in. Use LOGOUT first.")
            self._expect(client, f"REGISTER {helper}_x {password} user",
                        "Already logged in. Use LOGOUT first.")
            self._expect(client, "FULFILL 1",
                        "Command not available for your role.")
            self._expect(client, "GAIN_LVL",
                        "Command not available for your role.")
            self._expect(client, f"SEARCH {helper}",
                        "Command not available for your role.")
            self._expect(client, "WISH 0 bad",
                        "Importance must be a number from 1 to 10.")
            self._expect(client, "WISH 1 " + "X" * 257,
                        "Wish must be at most 256 characters.")
            self._expect(client, "WISH 1", "Usage: WISH")

            for message in imp1:
                self._expect(client, f"WISH 1 {message}",
                            "Wish added to draft list.")
            self._expect(client, f"WISH 2 {imp2}", "Wish added to draft list.")
            self._expect(client, f"WISH 3 {imp3}", "Wish added to draft list.")
            self._expect(client, f"WISH 10 {imp10}", "Wish added to draft list.")

            drafts = self._parse_drafts(self._command(client, "DRAFTS"))
            expected_drafts = (
                [(i + 1, 1, imp1[i].encode()) for i in range(6)] +
                [(7, 2, imp2.encode()), (8, 3, imp3.encode()),
                 (9, 10, imp10.encode())]
            )
            self._require(drafts == expected_drafts,
                          "DRAFTS returned unexpected draft list", repr(drafts))

            self._expect(client, "LIST", "No wishes yet.")
            self._expect(client, "DELETE 6", "Draft deleted.")
            self._expect(client, "DELETE 99", "Draft not found.")

            drafts = self._parse_drafts(self._command(client, "DRAFTS"))
            expected_drafts = (
                [(i + 1, 1, imp1[i].encode()) for i in range(5)] +
                [(6, 2, imp2.encode()), (7, 3, imp3.encode()),
                 (8, 10, imp10.encode())]
            )
            self._require(drafts == expected_drafts,
                          "DRAFTS was not compacted after DELETE",
                          repr(drafts))

            self._expect(client, "COMMIT", "Committed 8 wishes.")
            self._expect(client, "DRAFTS", "No draft wishes.")

            wishes = self._parse_wishes(self._command(client, "LIST"))
            self._require(len(wishes) == 8,
                          "User LIST did not return 8 committed wishes",
                          repr(wishes))
            self._require(len({wish.id for wish in wishes}) == 8,
                          "User LIST returned duplicate wish IDs", repr(wishes))

            expected_importance = {
                imp1[0]: 1, imp1[1]: 1, imp1[2]: 1, imp1[3]: 1, imp1[4]: 1,
                imp2: 2, imp3: 3, imp10: 10,
            }
            by_message = {wish.payload: wish for wish in wishes}
            self._require(set(by_message) ==
                          {message.encode() for message in expected_importance},
                          "User LIST returned unexpected wishes", repr(wishes))

            wish_ids = {}
            for message, importance in expected_importance.items():
                wish = by_message[message.encode()]
                self._require(wish.status == "open" and
                              wish.importance == importance,
                              f"Wrong status/importance for {message}",
                              repr(wish))
                wish_ids[message] = wish.id

            self._expect(client, "LOGOUT", "Logged out.")
            self._quit(client)

        # Santa registration, level 1 restrictions, fulfillment and GAIN_LVL.
        with self._open() as client:
            self._expect(client, f"REGISTER {santa} {password} santa",
                        "Registered successfully.")
            self._expect(client, f"LOGIN {santa} {password}",
                        f"Logged in as {santa} (santa, level 1).")
            self._expect(client, f"WISH 1 {base}-santa",
                        "Command not available for your role.")
            self._expect(client, "DRAFTS",
                        "Command not available for your role.")
            self._expect(client, "DELETE 1",
                        "Command not available for your role.")
            self._expect(client, "COMMIT",
                        "Command not available for your role.")
            self._expect(client, "GAIN_LVL",
                        "You must fulfill at least 5 wishes to gain a level.")

            search_text = self._text(self._command(client, f"SEARCH {helper}"))
            try:
                searched_ids = [int(token) for token in search_text.split()]
            except ValueError:
                self._mumble("Malformed SEARCH response", search_text)
            self._require(searched_ids == sorted(wish_ids.values()),
                          "SEARCH did not return all wish IDs",
                          f"expected {sorted(wish_ids.values())}, "
                          f"got {search_text!r}")
            self._expect(client, f"SEARCH {helper}_missing",
                        "No wishes found.")
            self._expect(client, "SEARCH", "Usage: SEARCH <username>")

            santa_wishes = self._parse_wishes(self._command(client, "LIST"))
            for message in imp1[:5]:
                self._require(self._find_santa_wish(santa_wishes, 1, message)
                              is not None,
                              f"Level-1 santa cannot see {message}")
            for message, importance in ((imp2, 2), (imp3, 3), (imp10, 10)):
                self._require(self._find_santa_wish(
                                  santa_wishes, importance, message) is None,
                              f"Level-1 santa sees inaccessible {message}")

            self._expect(client, f"FULFILL {wish_ids[imp2]}",
                        "Wish not found or not accessible.")

            for message in imp1[:5]:
                self._expect(client, f"FULFILL {wish_ids[message]}",
                            "Wish marked as fulfilled.")
            self._expect(client, f"FULFILL {wish_ids[imp1[0]]}",
                        "Wish is already fulfilled.")

            response = self._gain_level(client, 2, 2)
            self._require("Level increased to 2." in response,
                          "GAIN_LVL did not increase santa to level 2",
                          response)

            santa_wishes = self._parse_wishes(self._command(client, "LIST"))
            wish2 = self._find_santa_wish(santa_wishes, 2, imp2)
            self._require(wish2 is not None and wish2.status == "open",
                          "Level-2 santa cannot see open importance-2 wish")
            self._require(self._find_santa_wish(santa_wishes, 3, imp3) is None,
                          "Level-2 santa sees inaccessible importance-3 wish")
            self._require(self._find_santa_wish(santa_wishes, 10, imp10) is None,
                          "Level-2 santa sees inaccessible importance-10 wish")
            wish1 = self._find_santa_wish(santa_wishes, 1, imp1[0])
            self._require(wish1 is not None and wish1.status == "fulfilled",
                          "Fulfilled importance-1 wish has wrong status")

            self._expect(client, f"FULFILL {wish_ids[imp2]}",
                        "Wish marked as fulfilled.")

            response = self._gain_level(client, 3, 3)
            self._require("Level increased to 3." in response,
                          "GAIN_LVL did not increase santa to level 3",
                          response)

            santa_wishes = self._parse_wishes(self._command(client, "LIST"))
            wish3 = self._find_santa_wish(santa_wishes, 3, imp3)
            self._require(wish3 is not None and wish3.status == "open",
                          "Level-3 santa cannot see open importance-3 wish")
            self._require(self._find_santa_wish(santa_wishes, 10, imp10) is None,
                          "Level-3 santa sees inaccessible importance-10 wish")

            self._expect(client, f"FULFILL {wish_ids[imp10]}",
                        "Wish not found or not accessible.")
            self._expect(client, f"FULFILL {wish_ids[imp3]}",
                        "Wish marked as fulfilled.")
            self._expect(client, "GAIN_LVL", "Level > 3 is gained by")
            self._expect(client, "LOGOUT", "Logged out.")
            self._expect(client, f"LOGIN {santa} {password}",
                        f"Logged in as {santa} (santa, level 3).")
            self._quit(client)

        # User sees the statuses updated by the santa.
        with self._open() as client:
            self._expect(client, f"LOGIN {helper} {password}",
                        f"Logged in as {helper} (user).")
            wishes = self._parse_wishes(self._command(client, "LIST"))
            self._require(len(wishes) == 8,
                          "User LIST changed size after santa actions",
                          repr(wishes))
            by_message = {wish.payload: wish for wish in wishes}

            expected_status = {
                imp1[0]: "fulfilled", imp1[1]: "fulfilled",
                imp1[2]: "fulfilled", imp1[3]: "fulfilled",
                imp1[4]: "fulfilled", imp2: "fulfilled",
                imp3: "fulfilled", imp10: "open",
            }
            for message, status in expected_status.items():
                wish = by_message.get(message.encode())
                self._require(wish is not None,
                              f"Wish {message} disappeared from user LIST")
                self._require(wish.id == wish_ids[message],
                              f"Wish ID changed for {message}")
                self._require(wish.status == status,
                              f"Wrong final status for {message}: {wish.status}")
                self._require(wish.importance == expected_importance[message],
                              f"Wrong final importance for {message}")

            self._quit(client)

        self.cquit(Status.OK, "Service healthy",
                   f"checked user and santa workflows ({suffix})")

    # ---------------------------------------------------------------- put action

    def put(self, flag_id: str, flag: str, vuln: str = "", *_args, **_kwargs):
        flag_bytes = self._validate_flag(flag)
        if not flag_id:
            flag_id = secrets.token_hex(16)

        username, password = self._flag_account(flag_id)

        with self._open() as client:
            response = self._text(
                self._command(client, f"REGISTER {username} {password} user")
            )
            if ("Registered successfully." not in response and
                    "Username already exists." not in response):
                self.cquit(Status.MUMBLE, "Could not create flag owner",
                           response)

            self._expect(client, f"LOGIN {username} {password}",
                        f"Logged in as {username} (user).")
            self._expect(client, f"WISH {FLAG_IMPORTANCE} {flag}",
                        "Wish added to draft list.")
            self._expect(client, "COMMIT", "Committed 1 wishes.")

            wishes = self._parse_wishes(self._command(client, "LIST"))
            found = any(wish.payload == flag_bytes and
                        wish.importance == FLAG_IMPORTANCE for wish in wishes)
            if not found:
                self.cquit(Status.MUMBLE, "Flag wish was not stored",
                           repr(wishes))

            self._quit(client)

        self.cquit(Status.OK, flag_id, f"flag stored for {username}")

    # ---------------------------------------------------------------- get action

    def get(self, flag_id: str, flag: str, vuln: str = "", *_args, **_kwargs):
        flag_bytes = self._validate_flag(flag)
        username, password = self._flag_account(flag_id)

        with self._open() as client:
            response = self._text(
                self._command(client, f"LOGIN {username} {password}")
            )
            if "Invalid username or password." in response:
                self.cquit(Status.CORRUPT, "Flag account is missing", response)

            expected_login = f"Logged in as {username} (user)."
            if expected_login not in response:
                self.cquit(Status.MUMBLE, "Unexpected LOGIN response", response)

            wishes = self._parse_wishes(self._command(client, "LIST"))
            found = any(wish.payload == flag_bytes for wish in wishes)
            if not found:
                self.cquit(Status.CORRUPT, "Flag wish is missing or altered",
                           repr(wishes))

            self._quit(client)

        self.cquit(Status.OK, "flag retrieved", f"flag for {username} retrieved")


def main():
    if len(sys.argv) < 3:
        print("Usage: checker.py <action> <host> [args...]", file=sys.stderr)
        return Status.ERROR.value

    checker = Checker(sys.argv[2])
    try:
        checker.action(sys.argv[1], *sys.argv[3:])
    except checker.get_check_finished_exception():
        pass
    except Exception:
        try:
            checker.cquit(Status.ERROR, "Checker error", traceback.format_exc())
        except checker.get_check_finished_exception():
            pass

    cquit(Status(checker.status), checker.public, checker.private)


if __name__ == "__main__":
    sys.exit(main())
