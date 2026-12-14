"""Measure AES-256-GCM backends without claiming an unobserved hardware engine."""

import argparse
import ctypes
import ctypes.util
import errno
import json
import platform
import socket
import ssl
import struct
import time
from datetime import datetime, timezone
from pathlib import Path


SOL_ALG = 279
ALG_SET_KEY = 1
ALG_SET_IV = 2
ALG_SET_OP = 3
ALG_SET_AEAD_ASSOCLEN = 4
ALG_SET_AEAD_AUTHSIZE = 5
ALG_OP_DECRYPT = 0
ALG_OP_ENCRYPT = 1


def kernel_crypt(key, nonce, aad, data, driver, decrypt=False):
    if not hasattr(socket, "AF_ALG"):
        raise OSError("AF_ALG unavailable")
    with socket.socket(socket.AF_ALG, socket.SOCK_SEQPACKET, 0) as parent:
        parent.bind(("aead", driver))
        parent.setsockopt(SOL_ALG, ALG_SET_AEAD_AUTHSIZE, None, 16)
        parent.setsockopt(SOL_ALG, ALG_SET_KEY, key)
        operation, _ = parent.accept()
        with operation:
            operation.settimeout(3)
            control = [
                (SOL_ALG, ALG_SET_OP, struct.pack("I", ALG_OP_DECRYPT if decrypt else ALG_OP_ENCRYPT)),
                (SOL_ALG, ALG_SET_AEAD_ASSOCLEN, struct.pack("I", len(aad))),
                (SOL_ALG, ALG_SET_IV, struct.pack("I", len(nonce)) + nonce),
            ]
            sent = operation.sendmsg([aad + data], control)
            if sent != len(aad) + len(data):
                raise OSError("short AF_ALG write")
            expected = len(aad) + len(data) + (-16 if decrypt else 16)
            result = operation.recv(expected)
    if len(result) != expected or not result.startswith(aad):
        raise ValueError("invalid AF_ALG response")
    return result[len(aad):]


class EVP:
    def __init__(self):
        name = ctypes.util.find_library("crypto")
        if not name:
            raise OSError("libcrypto unavailable")
        self.lib = ctypes.CDLL(name)
        self.lib.EVP_CIPHER_CTX_new.restype = ctypes.c_void_p
        self.lib.EVP_CIPHER_CTX_free.argtypes = [ctypes.c_void_p]
        self.lib.EVP_aes_256_gcm.restype = ctypes.c_void_p
        pointer = ctypes.c_void_p
        self.lib.EVP_EncryptInit_ex.argtypes = [pointer, pointer, pointer, pointer, pointer]
        self.lib.EVP_EncryptUpdate.argtypes = [pointer, pointer, ctypes.POINTER(ctypes.c_int), pointer, ctypes.c_int]
        self.lib.EVP_EncryptFinal_ex.argtypes = [pointer, pointer, ctypes.POINTER(ctypes.c_int)]
        self.lib.EVP_DecryptInit_ex.argtypes = self.lib.EVP_EncryptInit_ex.argtypes
        self.lib.EVP_DecryptUpdate.argtypes = self.lib.EVP_EncryptUpdate.argtypes
        self.lib.EVP_DecryptFinal_ex.argtypes = self.lib.EVP_EncryptFinal_ex.argtypes
        self.lib.EVP_CIPHER_CTX_ctrl.argtypes = [pointer, ctypes.c_int, ctypes.c_int, pointer]

    def crypt(self, key, nonce, aad, data, decrypt=False):
        lib = self.lib
        ctx = lib.EVP_CIPHER_CTX_new()
        if not ctx:
            raise OSError("EVP context allocation failed")
        try:
            cipher = lib.EVP_aes_256_gcm()
            init = lib.EVP_DecryptInit_ex if decrypt else lib.EVP_EncryptInit_ex
            update = lib.EVP_DecryptUpdate if decrypt else lib.EVP_EncryptUpdate
            final = lib.EVP_DecryptFinal_ex if decrypt else lib.EVP_EncryptFinal_ex
            if init(ctx, cipher, None, None, None) != 1:
                raise OSError("EVP cipher initialization failed")
            if lib.EVP_CIPHER_CTX_ctrl(ctx, 0x9, len(nonce), None) != 1:
                raise OSError("EVP nonce length rejected")
            key_buffer = ctypes.create_string_buffer(key)
            nonce_buffer = ctypes.create_string_buffer(nonce)
            if init(ctx, None, None, key_buffer, nonce_buffer) != 1:
                raise OSError("EVP key initialization failed")
            size = ctypes.c_int()
            if aad:
                aad_buffer = ctypes.create_string_buffer(aad)
                if update(ctx, None, ctypes.byref(size), aad_buffer, len(aad)) != 1:
                    raise OSError("EVP AAD update failed")
            payload = data[:-16] if decrypt else data
            input_buffer = ctypes.create_string_buffer(payload)
            output = ctypes.create_string_buffer(len(payload) + 16)
            if update(ctx, output, ctypes.byref(size), input_buffer, len(payload)) != 1:
                raise OSError("EVP data update failed")
            used = size.value
            tag = ctypes.create_string_buffer(16)
            if decrypt:
                tag_buffer = ctypes.create_string_buffer(data[-16:])
                if lib.EVP_CIPHER_CTX_ctrl(ctx, 0x11, 16, tag_buffer) != 1:
                    raise OSError("EVP tag rejected")
            if final(ctx, output, ctypes.byref(size)) != 1:
                raise OSError("EVP authentication failed")
            used += size.value
            if not decrypt and lib.EVP_CIPHER_CTX_ctrl(ctx, 0x10, 16, tag) != 1:
                raise OSError("EVP tag read failed")
            return output.raw[:used] + (b"" if decrypt else tag.raw)
        finally:
            lib.EVP_CIPHER_CTX_free(ctx)


def crypto_entries():
    entries = []
    current = {}
    for line in Path("/proc/crypto").read_text().splitlines():
        if not line.strip():
            if current.get("name") and current.get("driver"):
                entries.append((current["name"], current["driver"]))
            current = {}
        elif line.startswith(("name", "driver")):
            key, value = line.split(":", 1)
            current[key.strip()] = value.strip()
    if current.get("name") and current.get("driver"):
        entries.append((current["name"], current["driver"]))
    return entries


def measure(backend, operation, iterations, chunk):
    nonce = bytes([255]) * 12
    sealed = operation(nonce, chunk, False)
    if len(sealed) != len(chunk) + 16:
        raise ValueError("invalid GCM tag length")
    try:
        operation(nonce, sealed[:-1] + bytes([sealed[-1] ^ 1]), True)
    except OSError as error:
        if error.errno != errno.EBADMSG and str(error) != "EVP authentication failed":
            raise
    else:
        raise ValueError("tampered tag accepted")
    started = time.perf_counter()
    for sequence in range(iterations):
        nonce = sequence.to_bytes(12, "big")
        sealed = operation(nonce, chunk, False)
        opened = operation(nonce, sealed, True)
        if opened != chunk:
            raise ValueError("backend roundtrip mismatch")
    elapsed = time.perf_counter() - started
    total = iterations * len(chunk) * 2
    return dict(backend=backend, iterations=iterations, chunk_bytes=len(chunk),
                elapsed_ms=round(elapsed * 1000, 3), throughput_mbps=round(8 * total / elapsed / 1e6, 3),
                tamper_rejected=True, roundtrip_verified=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iterations", type=int, default=100)
    parser.add_argument("--chunk-size", type=int, default=16384)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not 1 <= args.iterations <= 10000 or not 16 <= args.chunk_size <= 4 * 1024 * 1024:
        parser.error("invalid benchmark size")
    key = bytes(32)
    chunk = (bytes(range(256)) * ((args.chunk_size + 255) // 256))[:args.chunk_size]
    entries = crypto_entries()
    measurements = []
    errors = []

    def evp_operation(nonce, data, decrypt):
        return evp.crypt(key, nonce, b"EFWM benchmark", data, decrypt)

    try:
        evp = EVP()
        measurements.append(measure("openssl-evp-default", evp_operation, args.iterations, chunk))
    except (OSError, ValueError) as error:
        errors.append(dict(backend="openssl-evp-default", error=str(error)[:160]))

    drivers = []
    for name, driver in entries:
        if name == "gcm(aes)" and driver not in drivers:
            drivers.append(driver)
    for driver in ["gcm(aes)", *drivers]:
        def operation(nonce, data, decrypt, selected=driver):
            return kernel_crypt(key, nonce, b"EFWM benchmark", data, selected, decrypt)
        try:
            measurements.append(measure("af_alg:" + driver, operation, args.iterations, chunk))
        except (OSError, ValueError) as error:
            errors.append(dict(backend="af_alg:" + driver, error=str(error)[:160]))
    if not measurements:
        raise SystemExit("no AES-GCM backend completed verification: " + json.dumps(errors))
    independent = [(name, driver) for name, driver in entries
                   if "aes" in name.lower() and any(word in driver.lower() for word in ("rockchip", "rk-crypto", "rk_crypto"))]
    features = []
    for line in Path("/proc/cpuinfo").read_text().splitlines():
        if line.startswith("Features"):
            features = [value for value in line.split(":", 1)[1].split() if value in ("aes", "pmull", "sha1", "sha2", "asimd")]
            break
    report = dict(
        schema=1,
        timestamp=datetime.now(timezone.utc).isoformat(),
        platform=dict(machine=platform.machine(), system=platform.system(), release=platform.release()),
        openssl_version=ssl.OPENSSL_VERSION,
        cpu_features=features,
        crypto_entries=[dict(name=name, driver=driver) for name, driver in entries
                         if "aes" in name.lower() or "gcm" in driver.lower()],
        measurements=measurements,
        backend_errors=errors,
        independent_engine=dict(observed=bool(independent), measured=any(
            m["backend"] == "af_alg:" + driver for _, driver in independent for m in measurements),
                                entries=[dict(name=name, driver=driver) for name, driver in independent],
                                note="No independent Rockchip AES engine benchmark is claimed unless a registered entry is observed."),
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
