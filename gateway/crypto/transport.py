"""TLS 1.3-only transport and continuously checked peer identity."""

import asyncio
import hashlib
import sqlite3
import ssl
import time
from pathlib import Path

from gateway.audit.events import event
from gateway.identity.registry import Registry, subject_dns
from protocols.efw import ProtocolError, handshake, supervise


class Transport:
    def __init__(self, directory, *, server=False, client=False):
        path = Path(directory)
        self.registry = Registry(path / "identities.db")
        if not self.registry.path.is_file() or self.registry.path.stat().st_mode & 0o077:
            raise ValueError("a private provisioned identity database is required")
        key = path / "key.pem"
        if key.stat().st_mode & 0o077:
            raise ValueError("endpoint key must have mode 0600")
        self.server = self.context(path, ssl.Purpose.CLIENT_AUTH) if server else None
        self.client = self.context(path, ssl.Purpose.SERVER_AUTH) if client else None

    @staticmethod
    def context(path, purpose):
        context = ssl.create_default_context(purpose, cafile=str(path / "ca.pem"))
        context.minimum_version = ssl.TLSVersion.TLSv1_3
        context.maximum_version = ssl.TLSVersion.TLSv1_3
        context.verify_mode = ssl.CERT_REQUIRED
        context.options |= ssl.OP_NO_TICKET
        if purpose == ssl.Purpose.SERVER_AUTH:
            context.hostname_checks_common_name = False
        elif hasattr(context, "num_tickets"):
            context.num_tickets = 0
        context.load_cert_chain(path / "cert.pem", path / "key.pem")
        return context

    def outgoing(self, role, device_id):
        return {"ssl": self.client, "server_hostname": subject_dns(role, device_id), "ssl_handshake_timeout": 4}

    def incoming(self):
        return {"ssl": self.server, "ssl_handshake_timeout": 4}

    def peer(self, link, role, device_id):
        session = link.writer.get_extra_info("ssl_object")
        if session is None or session.version() != "TLSv1.3":
            raise ProtocolError("TLS 1.3 is required")
        certificate = session.getpeercert()
        if ("DNS", subject_dns(role, device_id)) not in certificate.get("subjectAltName", ()):
            raise ProtocolError("unexpected certificate identity")
        return (
            hashlib.sha256(session.getpeercert(binary_form=True)).hexdigest(),
            ssl.cert_time_to_seconds(certificate["notAfter"]),
        )

    def check(self, role, device_id, binding):
        fingerprint, expires = binding
        try:
            permitted = time.time() < expires and self.registry.permits(role, device_id, fingerprint)
        except sqlite3.Error:
            permitted = False
        if not permitted:
            raise ProtocolError("peer certificate disabled, expired or not registered")

    async def watch(self, role, device_id, binding):
        while True:
            await asyncio.sleep(.25)
            try:
                self.check(role, device_id, binding)
            except ProtocolError:
                event("session_revoked", role=role, device_id=device_id)
                raise


async def identify(transport, link, local_role, local_id, peer_role, peer_id, *, initiator):
    if transport is None:
        await handshake(link, local_role, local_id, peer_role, peer_id, initiator=initiator)
        return None
    try:
        binding = transport.peer(link, peer_role, peer_id)
        transport.check(peer_role, peer_id, binding)
        await handshake(link, local_role, local_id, peer_role, peer_id, initiator=initiator)
    except (ProtocolError, OSError, asyncio.TimeoutError):
        event("authentication_rejected", role=peer_role, device_id=peer_id)
        raise
    event("authenticated", role=peer_role, device_id=peer_id, tls="TLSv1.3")
    return binding


async def watch_session(transport, peer_role, peer_id, binding, *tasks):
    if transport is not None:
        tasks += (transport.watch(peer_role, peer_id, binding),)
    await supervise(*tasks)
