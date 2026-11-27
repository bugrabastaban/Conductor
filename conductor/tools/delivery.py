"""Canonical identity and exact on-disk representation of an approved simulated delivery."""

import json
from hashlib import sha256

from conductor.tools.schemas import SendEmailInput, SendEmailOutput


def simulated_artifact(approval_id: str, arguments: SendEmailInput) -> tuple[SendEmailOutput, str]:
    identifier = sha256(approval_id.encode()).hexdigest()
    return SendEmailOutput(id=identifier, path=f"outbox/{identifier}.json"), json.dumps(
        arguments.model_dump(mode="json"), ensure_ascii=False
    )
