"""Simuliertes Passkey-Gerät für Tests: erzeugt Antworten wie ein Browser mit
Fingerabdruck-Freigabe (WebAuthn, Attestierung „none“, Schlüssel ES256)."""

import hashlib
import json
import os
import re

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from fido2.cose import ES256
from fido2.utils import websafe_decode, websafe_encode
from fido2.webauthn import (AttestationObject, AttestedCredentialData, AuthenticatorData,
                            CollectedClientData)

FLAGS = AuthenticatorData.FLAG


def js_daten(html: str) -> dict:
    """Die Daten, die allauth der Seite für das Skript mitgibt (<script id="js_data">)."""
    treffer = re.search(r'<script id="js_data" type="application/json">(.*?)</script>', html, re.S)
    assert treffer, "js_data fehlt"
    return json.loads(treffer.group(1))


class Geraet:
    def __init__(self, host="testserver", benutzerpruefung=True):
        self.host = host
        self.origin = f"https://{host}"
        self.schluessel = ec.generate_private_key(ec.SECP256R1())
        self.kennung = os.urandom(16)
        self.zaehler = 0
        self.flags = FLAGS.UP | (FLAGS.UV if benutzerpruefung else 0)

    def _rp_hash(self):
        return hashlib.sha256(self.host.encode()).digest()

    def anlegen(self, optionen: dict) -> str:
        """Antwort auf navigator.credentials.create() als JSON (Formularfeld „credential“)."""
        challenge = websafe_decode(optionen["publicKey"]["challenge"])
        daten = AttestedCredentialData.create(
            b"\0" * 16, self.kennung, ES256.from_cryptography_key(self.schluessel.public_key()))
        auth = AuthenticatorData.create(self._rp_hash(), self.flags | FLAGS.AT, self.zaehler, daten)
        client = CollectedClientData.create("webauthn.create", challenge, self.origin)
        return json.dumps({
            "id": websafe_encode(self.kennung), "rawId": websafe_encode(self.kennung),
            "type": "public-key",
            "response": {"clientDataJSON": websafe_encode(client),
                         "attestationObject": websafe_encode(AttestationObject.create("none", auth, {}))},
            "clientExtensionResults": {},
        })

    def bestaetigen(self, optionen: dict) -> str:
        """Antwort auf navigator.credentials.get() als JSON."""
        challenge = websafe_decode(optionen["publicKey"]["challenge"])
        self.zaehler += 1
        auth = AuthenticatorData.create(self._rp_hash(), self.flags, self.zaehler)
        client = CollectedClientData.create("webauthn.get", challenge, self.origin)
        signatur = self.schluessel.sign(bytes(auth) + client.hash, ec.ECDSA(hashes.SHA256()))
        return json.dumps({
            "id": websafe_encode(self.kennung), "rawId": websafe_encode(self.kennung),
            "type": "public-key",
            "response": {"clientDataJSON": websafe_encode(client),
                         "authenticatorData": websafe_encode(auth),
                         "signature": websafe_encode(signatur), "userHandle": None},
            "clientExtensionResults": {},
        })
