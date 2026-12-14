import pytest

from harness.acceptance import multimodal_crypto_benchmark as bench


def test_roundtrip_and_rate(monkeypatch):
    evp = bench.EVP()
    monkeypatch.setattr(bench.time, "perf_counter", iter([0, 1]).__next__)
    result = bench.measure("test", lambda nonce, data, decrypt: evp.crypt(
        bytes(32), nonce, b"aad", data, decrypt), 2, bytes(1001))
    assert result["tamper_rejected"]
    assert result["throughput_mbps"] == 0.032


def test_unauthenticated_backend():
    with pytest.raises(ValueError, match="tampered"):
        bench.measure("fake", lambda n, data, decrypt: data[:-16] if decrypt
                      else data + bytes(16), 1, bytes(16))


def test_timeout_is_not_authentication_failure():
    def operation(nonce, data, decrypt):
        if decrypt:
            raise TimeoutError()
        return data + bytes(16)

    with pytest.raises(TimeoutError):
        bench.measure("fake", operation, 1, bytes(16))
