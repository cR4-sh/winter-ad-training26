#!/usr/bin/env -S python3
import base64
import io
import json
import random
import sys
from pathlib import Path

import segno

from checklib import *
from checklib import status

import skudik_lib

MP4_FIXTURE = Path(__file__).with_name("fixture.mp4").read_bytes()
PLAIN_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


def qr_png(payload: str) -> bytes:
    buffer = io.BytesIO()
    segno.make_qr(payload, error="m").save(buffer, kind="png", scale=6, border=4)
    return buffer.getvalue()


class Checker(BaseChecker):
    vulns: int = 4
    timeout: int = 30
    uses_attack_data: bool = True

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.lib = skudik_lib.SkudikLib(self)

    @staticmethod
    def _random_login() -> str:
        return "u" + rnd_string(15)

    def _new_account(self):
        login = self._random_login()
        password = rnd_password(20)
        user = self.lib.register(login, password, "Operator " + rnd_string(6))
        token = self.lib.login_password(login, password)
        return login, password, user, token

    def check(self):
        if not self.lib.ping():
            self.cquit(Status.DOWN, "Service did not respond to the health check")

        login, password, _, token = self._new_account()
        self.assert_eq(
            self.lib.password_login_status(login, "wrong-" + rnd_string(12)),
            401,
            "Wrong password was accepted",
        )

        session = self.lib.me(token)
        user = session.get("user") or {}
        self.assert_eq(user.get("login"), login, "Session belongs to an unexpected user")

        updated_name = "Inspector " + rnd_string(8)
        self.lib.update_profile(token, updated_name)
        session = self.lib.me(token)
        self.assert_eq(
            (session.get("user") or {}).get("displayName"),
            updated_name,
            "Display name was not updated",
        )
        self.assert_(
            not (session.get("avatar") or {}).get("hasAvatar"),
            "Fresh account unexpectedly has an avatar",
        )

        avatar_payload = qr_png("check-avatar-" + rnd_string(12))
        avatar_meta = self.lib.upload_avatar(token, avatar_payload)
        self.assert_(avatar_meta.get("hasAvatar") is True, "Avatar upload was not reported")
        self.assert_eq(
            self.lib.get_avatar(token), avatar_payload, "Avatar content does not match"
        )
        session = self.lib.me(token)
        self.assert_(
            (session.get("avatar") or {}).get("hasAvatar") is True,
            "Avatar metadata is missing from the session",
        )

        camera_label = "Audit cam " + rnd_string(6)
        camera = self.lib.create_unit(
            token,
            camera_label,
            "camera",
            "http://127.0.0.1:8081/simulator/frame/1",
            "Audit zone",
        )
        camera_id = camera["id"]
        self.lib.activate_unit(token, camera_id)

        preview_payload = qr_png("check-preview-" + rnd_string(12))
        self.lib.upload_preview(token, camera_id, preview_payload)
        preview_bytes, preview_type = self.lib.get_preview_details(token, camera_id)
        self.assert_eq(preview_bytes, preview_payload, "Camera preview content does not match")
        self.assert_(
            preview_type.startswith("image/png"),
            "PNG preview returned an unexpected content type",
        )

        self.lib.upload_preview(
            token,
            camera_id,
            MP4_FIXTURE,
            filename="preview.mp4",
            content_type="video/mp4",
        )
        video_bytes, video_type = self.lib.get_preview_details(token, camera_id)
        self.assert_eq(video_bytes, MP4_FIXTURE, "MP4 camera preview content does not match")
        self.assert_(
            video_type.startswith("video/mp4"),
            "MP4 preview returned an unexpected content type",
        )

        units = self.lib.get_list(token, "/api/units")
        self.assert_in_list_dicts(
            units, "id", camera_id, "Created camera is absent from the unit registry"
        )
        camera_entry = next((unit for unit in units if unit.get("id") == camera_id), None)
        self.assert_(
            camera_entry is not None
            and camera_entry.get("hasPreview") is True
            and camera_entry.get("previewOwned") is True,
            "Camera preview metadata is missing from the unit registry",
        )
        self.assert_eq(
            camera_entry.get("previewMime"),
            "video/mp4",
            "Camera preview mime does not match",
        )

        door = self.lib.create_unit(
            token,
            "Audit door " + rnd_string(5),
            "door",
            "bus://door/" + rnd_string(6),
            "Audit zone",
        )
        door_id = door["id"]
        self.lib.activate_unit(token, door_id)
        pulsed = self.lib.pulse_unit(token, door_id)
        self.assert_in(
            pulsed.get("state"),
            ("open", "locked"),
            "Door pulse did not change the unit state",
        )

        devices = self.lib.get_list(token, "/api/devices")
        self.assert_gt(len(devices), 0, "Device registry is empty")
        compatible = self.lib.register_compatible_camera(
            token,
            "Compat cam " + rnd_string(5),
            "127.0.0.1",
            random.randint(20000, 60000),
        )
        compatible_id = compatible["id"]
        self.lib.activate_compatible_device(token, compatible_id)

        snapshot = self.lib.ws_snapshot(token, 1)
        self.assert_(
            bool(snapshot.get("file")),
            "Camera snapshot did not return a saved file",
        )

        archive = self.lib.get_archive_settings(token)
        self.assert_(
            isinstance(archive, dict) and archive.get("videoStorageDir"),
            "Archive settings are incomplete",
        )
        updated_archive = self.lib.update_archive_settings(token, archive)
        self.assert_eq(
            updated_archive.get("videoStorageDir"),
            archive.get("videoStorageDir"),
            "Archive settings update was not acknowledged",
        )

        students = self.lib.get_list(token, "/api/students")
        self.assert_gt(len(students), 0, "Student directory is empty")
        student = next((item for item in students if item.get("id") == 1), students[0])
        original_phone = student.get("phone") or ""
        updated_phone = "check-" + rnd_string(8)
        self.lib.update_student(
            token,
            student["id"],
            full_name=student["fullName"],
            cohort=student["cohort"],
            email=student["email"],
            phone=updated_phone,
        )
        refreshed = {item["id"]: item for item in self.lib.get_list(token, "/api/students")}
        self.assert_eq(
            (refreshed.get(student["id"]) or {}).get("phone"),
            updated_phone,
            "Student update was not persisted",
        )
        self.lib.update_student(
            token,
            student["id"],
            full_name=student["fullName"],
            cohort=student["cohort"],
            email=student["email"],
            phone=original_phone,
        )
        student_avatar = PLAIN_PNG
        self.lib.upload_student_avatar(token, student["id"], student_avatar)
        self.assert_eq(
            self.lib.get_student_avatar(token, student["id"]),
            student_avatar,
            "Student avatar content does not match",
        )

        self.lib.delete_unit(token, door_id)
        self.lib.delete_compatible_device(token, compatible_id)
        self.lib.delete_unit(token, camera_id)
        self.lib.logout(token)
        self.cquit(Status.OK)

    def put(self, flag_id: str, flag: str, vuln: str):
        try:
            vulnerability = int(vuln)
        except ValueError:
            self.cquit(Status.MUMBLE, "Unknown vulnerability identifier", vuln)
        if vulnerability not in (1, 2, 3, 4):
            self.cquit(Status.MUMBLE, "Unknown vulnerability identifier", vuln)

        login, password, user, token = self._new_account()
        camera_id = 0

        if vulnerability == 1:
            self.lib.update_profile(token, flag)
            public = json.dumps({"user_id": user["id"]}, separators=(",", ":"))
        elif vulnerability == 2:
            self.lib.upload_avatar(token, qr_png(flag))
            public = json.dumps({"login": login}, separators=(",", ":"))
        elif vulnerability == 4:
            self.lib.upload_avatar(token, qr_png(flag))
            camera = self.lib.create_unit(
                token,
                "Feed " + rnd_string(6),
                "camera",
                f"http://127.0.0.1:8082/users/{login}/avatar",
                "Preview zone",
            )
            camera_id = camera["id"]
            self.lib.activate_unit(token, camera_id)
            public = json.dumps({"camera_id": camera_id}, separators=(",", ":"))
        else:
            camera = self.lib.create_unit(
                token,
                "Feed " + rnd_string(6),
                "camera",
                "http://127.0.0.1:8081/simulator/frame/1",
                "Preview zone",
            )
            camera_id = camera["id"]
            self.lib.activate_unit(token, camera_id)
            self.lib.upload_preview(token, camera_id, qr_png(flag))
            public = json.dumps({"camera_id": camera_id}, separators=(",", ":"))

        private = f"{login}:{password}:{user['id']}:{camera_id}"
        self.cquit(Status.OK, public, private)

    def get(self, flag_id: str, flag: str, vuln: str):
        try:
            vulnerability = int(vuln)
            login, password, user_id, camera_id = flag_id.split(":", 3)
        except ValueError:
            self.cquit(Status.CORRUPT, "Malformed flag identifier")

        token = self.lib.login_password(login, password, status=Status.CORRUPT)

        if vulnerability == 1:
            session = self.lib.me(token, status=Status.CORRUPT)
            if (session.get("user") or {}).get("displayName") != flag:
                self.cquit(Status.CORRUPT, "Display name does not match the flag")
        elif vulnerability in (2, 4):
            avatar = self.lib.get_avatar(token, status=Status.CORRUPT)
            if avatar != qr_png(flag):
                self.cquit(Status.CORRUPT, "Avatar does not match the flag")
        elif vulnerability == 3:
            try:
                preview_id = int(camera_id)
            except ValueError:
                self.cquit(Status.CORRUPT, "Malformed camera identifier")
            preview = self.lib.get_preview(token, preview_id, status=Status.CORRUPT)
            if preview != qr_png(flag):
                self.cquit(Status.CORRUPT, "Camera preview does not match the flag")
        else:
            self.cquit(Status.CORRUPT, "Unknown vulnerability identifier")

        self.cquit(Status.OK)


if __name__ == "__main__":
    c = Checker(sys.argv[2])
    try:
        c.action(sys.argv[1], *sys.argv[3:])
    except c.get_check_finished_exception() as e:
        cquit(status.Status(c.status), c.public, c.private)
