"""Read-only Linux crypto, hardware RNG and TEE capability probe."""

import fcntl
import hashlib
import os
import platform
import select
import socket
import ssl
import struct
from pathlib import Path


def af_alg():
    data = b"EFW RK3588 capability check"
    try:
        with socket.socket(socket.AF_ALG, socket.SOCK_SEQPACKET, 0) as service:
            service.bind(("hash", "sha256"))
            connection, _ = service.accept()
            with connection:
                connection.sendall(data)
                result = connection.recv(32)
    except (AttributeError, OSError) as error:
        print(f"AF_ALG sha256: UNKNOWN ({error})")
        return
    if result != hashlib.sha256(data).digest():
        raise RuntimeError("AF_ALG returned an unexpected digest")
    print(f"AF_ALG sha256: PASS for {len(data)} input bytes")


def rng():
    source = Path("/sys/class/misc/hw_random/rng_current")
    try:
        print(f"Hardware RNG provider: {source.read_text().strip()}")
        fd = os.open("/dev/hwrng", os.O_RDONLY | os.O_NONBLOCK)
        try:
            if select.select([fd], [], [], 1)[0]:
                count = len(os.read(fd, 32))
                print(f"/dev/hwrng sample: {count} bytes returned")
            else:
                print("/dev/hwrng sample: UNKNOWN (no data within one second)")
        finally:
            os.close(fd)
    except OSError as error:
        print(f"Hardware RNG: UNKNOWN ({error})")


def tee():
    # Linux UAPI _IOR(0xa4, 0, struct tee_ioctl_version_data), ARM64 and x86-64.
    request = 0x800CA400
    try:
        fd = os.open("/dev/tee0", os.O_RDONLY | os.O_CLOEXEC)
        try:
            impl, impl_caps, generic_caps = struct.unpack("=III", fcntl.ioctl(fd, request, bytes(12)))
        finally:
            os.close(fd)
        print(f"TEE_IOC_VERSION: impl_id={impl} impl_caps=0x{impl_caps:x} gen_caps=0x{generic_caps:x}")
    except OSError as error:
        print(f"TEE version: UNKNOWN ({error})")


def main():
    print(f"Machine: {platform.machine()}, kernel: {platform.release()}")
    print(f"Python TLS backend: {ssl.OPENSSL_VERSION}")
    print(f"TLS 1.3 exposed: {ssl.HAS_TLSv1_3}")
    try:
        entries = Path("/proc/crypto").read_text().split("\n\n")
        matches = [entry for entry in entries if any(
            line.startswith(("driver", "module")) and any(word in line.lower() for word in ("rk-crypto", "rockchip", "rk3588"))
            for line in entry.splitlines()
        )]
        print(f"Rockchip-named entries under /proc/crypto: {len(matches)}")
        for entry in matches:
            print("; ".join(line for line in entry.splitlines() if line.startswith(("name", "driver", "module"))))
    except OSError:
        print("Rockchip driver registration: UNKNOWN")
    af_alg()
    rng()
    tee()


if __name__ == "__main__":
    main()
