#!/usr/bin/env python3
"""Key brute force: guess registration time and decrypt a DBG_READ wish."""

import os
import re
import struct
import sys
import time

from pwn import context, remote

context.log_level = "error"

SALT = bytes.fromhex("9e3779b97f4a7c153dc2618fe04ba51c")
MASK = (1 << 64) - 1

host = sys.argv[1] if len(sys.argv) > 1 else "127.0.0.1"
port = int(sys.argv[2]) if len(sys.argv) > 2 else 1337

io = remote(host, port)
io.recvuntil(b"\n> ")


def cmd(data):
    io.sendline(data.encode() if isinstance(data, str) else data)
    return io.recvuntil(b"\n> ")[:-3]


def derive_key(username, timestamp):
    data = struct.pack("<Q", timestamp & MASK) + SALT + username.encode()

    def h(seed):
        value = 0x1234567891234567 ^ seed
        for byte in data:
            value = ((value ^ byte) * 1099513628211) & MASK
        return value

    second = h(0x17C29989865AE19E)
    first = h(0x38C267AABE5BD7F2)
    return second.to_bytes(8, "little") + first.to_bytes(8, "little")


def rc4(key, data):
    box = list(range(256))
    j = 0
    for i in range(256):
        j = (j + box[i] + key[i % 16]) & 0xff
        box[i], box[j] = box[j], box[i]

    out = bytearray()
    i = j = 0
    for byte in data:
        i = (i + 1) & 0xff
        j = (j + box[i]) & 0xff
        box[i], box[j] = box[j], box[i]
        out.append(byte ^ box[(box[i] + box[j]) & 0xff])
    return bytes(out)


user = "v" + os.urandom(4).hex()
message = "secret-" + os.urandom(4).hex()

t0 = int(time.time())
cmd(f"REGISTER {user} p user")
t1 = int(time.time())
cmd(f"LOGIN {user} p")
cmd(f"WISH 5 {message}")
cmd("COMMIT")
wish_id = re.search(rb"^(\d+)\. ", cmd("LIST"), re.M).group(1)
cipher = bytes.fromhex(cmd(b"DBG_READ " + wish_id).decode().strip())
io.close()

for timestamp in range(t0 - 5, t1 + 6):
    padded = rc4(derive_key(user, timestamp), cipher)
    pad = padded[-1]
    if 1 <= pad <= 16 and padded[-pad:] == bytes([pad]) * pad:
        plain = padded[:-pad]
        if plain == message.encode():
            print(f"time={timestamp} key={derive_key(user, timestamp).hex()} plaintext={plain.decode()}")
            break
