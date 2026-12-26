import base64
import json
import os
import socket
import struct
import time
import urllib.parse

import requests

from checklib import BaseChecker, Status, rnd_useragent

PORT = 8081
TIMEOUT = 10


def _compact_b64url(value) -> str:
    raw = json.dumps(value, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


class SkudikLib:
    def __init__(self, checker: BaseChecker, host: str = None, port: int = PORT):
        self.c = checker
        self.host = host or checker.host
        self.port = port
        self.base = f"http://{self.host}:{self.port}"
        self.sess = self.c.get_initialized_session()
        self.sess.headers["User-Agent"] = rnd_useragent()

    def _request(self, method, path, *, token=None, json_body=None, files=None, params=None):
        headers = {"Accept": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        try:
            return self.sess.request(
                method,
                f"{self.base}{path}",
                headers=headers,
                json=json_body,
                files=files,
                params=params,
                timeout=TIMEOUT,
            )
        except requests.RequestException as error:
            self.c.cquit(Status.DOWN, f"Request failed: {method} {path}", str(error))

    def _json(self, response, message, status=Status.MUMBLE):
        try:
            return response.json()
        except ValueError:
            self.c.cquit(
                status,
                message,
                f"Response is not JSON (HTTP {response.status_code}): {response.text[:200]}",
            )

    def ping(self) -> bool:
        try:
            response = requests.get(f"{self.base}/", timeout=TIMEOUT)
        except requests.RequestException:
            return False
        return response.status_code == 200 and "SKUDik" in response.text

    def register(self, login: str, password: str, display_name: str, status=Status.MUMBLE) -> dict:
        response = self._request(
            "POST",
            "/api/system/register",
            json_body={"login": login, "password": password, "displayName": display_name},
        )
        self.c.assert_eq(response.status_code, 201, "Registration failed", status=status)
        data = self._json(response, "Registration returned invalid JSON", status)
        user = data.get("user") if isinstance(data, dict) else None
        self.c.assert_(
            isinstance(user, dict) and user.get("login") == login,
            "Registration returned an unexpected user",
            status=status,
        )
        return user

    def login_password(self, login: str, password: str, status=Status.MUMBLE) -> str:
        response = self._request(
            "POST",
            "/api/system/auth",
            json_body={"authType": "password", "login": login, "password": password},
        )
        self.c.assert_eq(response.status_code, 200, "Password login failed", status=status)
        data = self._json(response, "Login returned invalid JSON", status)
        token = data.get("token") if isinstance(data, dict) else None
        self.c.assert_(
            isinstance(token, str) and bool(token),
            "Login returned no token",
            status=status,
        )
        return token

    def password_login_status(self, login: str, password: str) -> int:
        response = self._request(
            "POST",
            "/api/system/auth",
            json_body={"authType": "password", "login": login, "password": password},
        )
        return response.status_code

    def login_keycloak(self, subject: str, status=Status.MUMBLE) -> dict:
        assertion = ".".join(
            (
                _compact_b64url({}),
                _compact_b64url({"exp": 4102444800, "sub": subject}),
                "",
            )
        )
        response = self._request(
            "POST",
            "/api/system/auth",
            json_body={"authType": "keycloak", "keyCloakAccessToken": assertion},
        )
        self.c.assert_eq(response.status_code, 200, "Keycloak login failed", status=status)
        return self._json(response, "Keycloak login returned invalid JSON", status)

    def me(self, token: str, status=Status.MUMBLE) -> dict:
        response = self._request("GET", "/api/session/me", token=token)
        self.c.assert_eq(response.status_code, 200, "Session lookup failed", status=status)
        return self._json(response, "Session lookup returned invalid JSON", status)

    def logout(self, token: str, status=Status.MUMBLE) -> dict:
        response = self._request("POST", "/api/session/logout", token=token)
        self.c.assert_eq(response.status_code, 200, "Logout failed", status=status)
        data = self._json(response, "Logout returned invalid JSON", status)
        self.c.assert_(
            isinstance(data, dict) and data.get("closed") is True,
            "Logout was not acknowledged",
            status=status,
        )
        return data

    def update_profile(self, token: str, display_name: str, status=Status.MUMBLE) -> dict:
        response = self._request(
            "PUT",
            "/api/session/profile",
            token=token,
            json_body={"displayName": display_name},
        )
        self.c.assert_eq(response.status_code, 200, "Profile update failed", status=status)
        return self._json(response, "Profile update returned invalid JSON", status)

    def upload_avatar(self, token: str, image: bytes, status=Status.MUMBLE) -> dict:
        response = self._request(
            "POST",
            "/api/session/avatar",
            token=token,
            files={"image": ("avatar.png", image, "image/png")},
        )
        self.c.assert_eq(response.status_code, 200, "Avatar upload failed", status=status)
        return self._json(response, "Avatar upload returned invalid JSON", status)

    def get_avatar(self, token: str, status=Status.MUMBLE) -> bytes:
        response = self._request("GET", "/api/session/avatar", token=token)
        self.c.assert_eq(response.status_code, 200, "Avatar lookup failed", status=status)
        return response.content

    def create_unit(
        self,
        token: str,
        label: str,
        unit_type: str,
        address: str,
        zone: str,
        status=Status.MUMBLE,
    ) -> dict:
        response = self._request(
            "POST",
            "/api/units",
            token=token,
            json_body={"label": label, "type": unit_type, "address": address, "zone": zone},
        )
        self.c.assert_eq(response.status_code, 201, "Unit creation failed", status=status)
        data = self._json(response, "Unit creation returned invalid JSON", status)
        self.c.assert_(
            isinstance(data, dict) and data.get("id"),
            "Unit creation returned no identifier",
            status=status,
        )
        return data

    def activate_unit(self, token: str, unit_id: int, status=Status.MUMBLE) -> dict:
        response = self._request(
            "POST", f"/api/units/{unit_id}/activate", token=token
        )
        self.c.assert_eq(response.status_code, 200, "Unit activation failed", status=status)
        return self._json(response, "Unit activation returned invalid JSON", status)

    def pulse_unit(self, token: str, unit_id: int, status=Status.MUMBLE) -> dict:
        response = self._request("POST", f"/api/units/{unit_id}/pulse", token=token)
        self.c.assert_eq(response.status_code, 200, "Unit pulse failed", status=status)
        return self._json(response, "Unit pulse returned invalid JSON", status)

    def delete_unit(self, token: str, unit_id: int, status=Status.MUMBLE) -> dict:
        response = self._request("DELETE", f"/api/units/{unit_id}", token=token)
        self.c.assert_eq(response.status_code, 200, "Unit deletion failed", status=status)
        return self._json(response, "Unit deletion returned invalid JSON", status)

    def upload_preview(
        self,
        token: str,
        unit_id: int,
        media: bytes,
        *,
        filename: str = "preview.png",
        content_type: str = "image/png",
        status=Status.MUMBLE,
    ) -> dict:
        response = self._request(
            "POST",
            f"/api/units/{unit_id}/preview",
            token=token,
            files={"preview": (filename, media, content_type)},
        )
        self.c.assert_eq(response.status_code, 200, "Preview upload failed", status=status)
        return self._json(response, "Preview upload returned invalid JSON", status)

    def get_preview_details(self, token: str, unit_id: int, status=Status.MUMBLE):
        response = self._request("GET", f"/api/units/{unit_id}/preview", token=token)
        self.c.assert_eq(response.status_code, 200, "Preview lookup failed", status=status)
        return response.content, response.headers.get("Content-Type", "")

    def get_preview(self, token: str, unit_id: int, status=Status.MUMBLE) -> bytes:
        content, _ = self.get_preview_details(token, unit_id, status=status)
        return content

    def get_list(self, token: str, path: str, status=Status.MUMBLE) -> list:
        response = self._request("GET", path, token=token)
        self.c.assert_eq(response.status_code, 200, f"{path} failed", status=status)
        data = self._json(response, f"{path} returned invalid JSON", status)
        self.c.assert_(isinstance(data, list), f"{path} did not return a list", status=status)
        return data

    def update_student(
        self,
        token: str,
        student_id: int,
        *,
        full_name: str,
        cohort: str,
        email: str,
        phone: str,
        status=Status.MUMBLE,
    ) -> dict:
        response = self._request(
            "PUT",
            f"/api/students/{student_id}",
            token=token,
            json_body={
                "fullName": full_name,
                "cohort": cohort,
                "email": email,
                "phone": phone,
            },
        )
        self.c.assert_eq(response.status_code, 200, "Student update failed", status=status)
        return self._json(response, "Student update returned invalid JSON", status)

    def upload_student_avatar(
        self, token: str, student_id: int, image: bytes, status=Status.MUMBLE
    ) -> dict:
        response = self._request(
            "POST",
            f"/api/students/{student_id}/avatar",
            token=token,
            files={"image": ("avatar.png", image, "image/png")},
        )
        self.c.assert_eq(
            response.status_code, 200, "Student avatar upload failed", status=status
        )
        return self._json(response, "Student avatar upload returned invalid JSON", status)

    def get_student_avatar(self, token: str, student_id: int, status=Status.MUMBLE) -> bytes:
        response = self._request("GET", f"/api/students/{student_id}/avatar", token=token)
        self.c.assert_eq(
            response.status_code, 200, "Student avatar lookup failed", status=status
        )
        return response.content

    def register_compatible_camera(
        self, token: str, name: str, host: str, port: int, status=Status.MUMBLE
    ) -> dict:
        response = self._request(
            "PUT",
            "/api/devices/camera",
            token=token,
            json_body={
                "name": name,
                "host": host,
                "port": port,
                "login": "operator",
                "password": "camera-pass",
                "camera_template_id": 1,
                "segment_id": 1,
            },
        )
        self.c.assert_eq(
            response.status_code, 200, "Compatible camera registration failed", status=status
        )
        data = self._json(response, "Compatible camera registration returned invalid JSON", status)
        self.c.assert_(
            isinstance(data, dict) and data.get("id"),
            "Compatible camera registration returned no identifier",
            status=status,
        )
        return data

    def activate_compatible_device(self, token: str, device_id: int, status=Status.MUMBLE) -> dict:
        response = self._request("POST", f"/api/devices/{device_id}/activate", token=token)
        self.c.assert_eq(
            response.status_code, 200, "Compatible device activation failed", status=status
        )
        return self._json(response, "Compatible device activation returned invalid JSON", status)

    def delete_compatible_device(self, token: str, device_id: int, status=Status.MUMBLE) -> dict:
        response = self._request("DELETE", f"/api/devices/{device_id}", token=token)
        self.c.assert_eq(
            response.status_code, 200, "Compatible device deletion failed", status=status
        )
        return self._json(response, "Compatible device deletion returned invalid JSON", status)

    def get_archive_settings(self, token: str, status=Status.MUMBLE) -> dict:
        response = self._request("GET", "/api/system/settings/video", token=token)
        self.c.assert_eq(
            response.status_code, 200, "Archive settings lookup failed", status=status
        )
        return self._json(response, "Archive settings returned invalid JSON", status)

    def update_archive_settings(self, token: str, config: dict, status=Status.MUMBLE) -> dict:
        response = self._request(
            "POST", "/api/system/settings/video", token=token, json_body=config
        )
        self.c.assert_eq(
            response.status_code, 200, "Archive settings update failed", status=status
        )
        return self._json(response, "Archive settings update returned invalid JSON", status)

    def ws_snapshot(self, token: str, camera_id: int = 1, status=Status.MUMBLE) -> dict:
        try:
            sock = socket.create_connection((self.host, self.port), timeout=TIMEOUT)
        except OSError as error:
            self.c.cquit(Status.DOWN, "WebSocket connection failed", str(error))
        sock.settimeout(TIMEOUT)
        receive_buffer = bytearray()

        def read_exact(size: int) -> bytes:
            while len(receive_buffer) < size:
                chunk = sock.recv(max(4096, size - len(receive_buffer)))
                if not chunk:
                    raise RuntimeError("websocket connection closed unexpectedly")
                receive_buffer.extend(chunk)
            data = bytes(receive_buffer[:size])
            del receive_buffer[:size]
            return data

        def send_frame(opcode: int, payload: bytes) -> None:
            mask = os.urandom(4)
            if len(payload) < 126:
                frame = struct.pack("!BB", 0x80 | opcode, 0x80 | len(payload))
            elif len(payload) <= 65535:
                frame = struct.pack("!BBH", 0x80 | opcode, 0x80 | 126, len(payload))
            else:
                frame = struct.pack("!BBQ", 0x80 | opcode, 0x80 | 127, len(payload))
            masked = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
            sock.sendall(frame + mask + masked)

        def send_json(payload) -> None:
            send_frame(0x1, json.dumps(payload, separators=(",", ":")).encode())

        def receive_json():
            while True:
                first, second = read_exact(2)
                opcode = first & 0x0F
                length = second & 0x7F
                if length == 126:
                    length = struct.unpack("!H", read_exact(2))[0]
                elif length == 127:
                    length = struct.unpack("!Q", read_exact(8))[0]
                if second & 0x80:
                    mask = read_exact(4)
                    payload = read_exact(length)
                    payload = bytes(
                        byte ^ mask[index % 4] for index, byte in enumerate(payload)
                    )
                else:
                    payload = read_exact(length)
                if opcode == 0x8:
                    raise RuntimeError("websocket server closed the connection")
                if opcode == 0x9:
                    send_frame(0xA, payload)
                    continue
                if opcode != 0x1:
                    continue
                try:
                    return json.loads(payload)
                except ValueError as error:
                    raise RuntimeError("websocket returned invalid JSON") from error

        def wait_for(predicate, description: str):
            deadline = time.monotonic() + TIMEOUT
            while time.monotonic() < deadline:
                message = receive_json()
                if isinstance(message, dict):
                    body = message.get("message")
                    if (
                        isinstance(body, dict)
                        and body.get("status") == "camera_message"
                        and body.get("message")
                    ):
                        raise RuntimeError(f"camera error: {body['message']}")
                if predicate(message):
                    return message
            raise RuntimeError(f"timed out waiting for {description}")

        def wait_status(expected: str):
            return wait_for(
                lambda item: isinstance(item, dict)
                and isinstance(item.get("message"), dict)
                and item["message"].get("status") == expected,
                expected,
            )

        try:
            key = base64.b64encode(os.urandom(16)).decode()
            query = urllib.parse.quote(token, safe="")
            handshake = (
                f"GET /api/ws?token={query} HTTP/1.1\r\n"
                f"Host: {self.host}:{self.port}\r\n"
                "Upgrade: websocket\r\n"
                "Connection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {key}\r\n"
                "Sec-WebSocket-Version: 13\r\n\r\n"
            ).encode()
            sock.sendall(handshake)
            header_buffer = bytearray()
            while b"\r\n\r\n" not in header_buffer:
                chunk = sock.recv(4096)
                if not chunk:
                    raise RuntimeError("websocket handshake closed")
                header_buffer.extend(chunk)
                if len(header_buffer) > 65536:
                    raise RuntimeError("websocket handshake response is too large")
            header, remainder = bytes(header_buffer).split(b"\r\n\r\n", 1)
            status_line = header.split(b"\r\n", 1)[0]
            if b" 101 " not in status_line:
                raise RuntimeError(
                    "websocket upgrade failed: " + status_line.decode(errors="replace")
                )
            receive_buffer.extend(remainder)

            greeting = receive_json()
            if not isinstance(greeting, dict) or not greeting.get("uid"):
                raise RuntimeError("websocket greeting is malformed")
            send_json({"subscribe": "ws_sysserver"})
            wait_for(
                lambda item: isinstance(item, dict)
                and item.get("from") == "ws_sysserver"
                and item.get("subscribe") == "success",
                "media bus subscription",
            )
            send_json(
                {
                    "to": "ws_sysserver",
                    "message": {
                        "Cmd": "camera_live_init",
                        "DeviceID": camera_id,
                        "TemplateID": 1,
                        "PointID": "checker",
                        "isStream": False,
                    },
                }
            )
            wait_status("camera_image")
            send_json(
                {
                    "to": "ws_sysserver",
                    "message": {"Cmd": "camera_ack", "DeviceID": camera_id},
                }
            )
            wait_status("camera_ready")
            record_id = "checker-" + os.urandom(6).hex()
            send_json(
                {
                    "to": "ws_sysserver",
                    "message": {
                        "Cmd": "camera_photo",
                        "DeviceID": camera_id,
                        "RecordID": record_id,
                    },
                }
            )
            saved = wait_status("camera_photo_saved")
            send_json(
                {
                    "to": "ws_sysserver",
                    "message": {"Cmd": "camera_live_close", "DeviceID": camera_id},
                }
            )
            wait_status("camera_closed")
            return saved.get("message") or {}
        except (OSError, RuntimeError, ValueError, KeyError) as error:
            self.c.cquit(status, "Camera snapshot flow failed", str(error))
        finally:
            try:
                sock.close()
            except OSError:
                pass
