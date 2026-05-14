# Copyright (c) 2026 MOTOR Information Systems. All rights reserved.
#
# PROPRIETARY AND CONFIDENTIAL
# This software is the exclusive property of MOTOR Information Systems and its
# affiliates. It is protected by copyright law and international treaties.
# Unauthorized reproduction, distribution, disclosure, reverse engineering, or
# use of this software, in whole or in part, without the prior written consent
# of MOTOR Information Systems is strictly prohibited.
#
# PRIVACY NOTICE
# This software may process data about vehicles, dealers, and end users in
# connection with its operation. All data handling must comply with the MOTOR
# Information Systems Privacy Policy and applicable privacy laws including GDPR,
# CCPA, and any other regulations in force in the jurisdiction of use. This
# software must not be deployed to collect, store, or transmit personal data
# without appropriate authorisation, data-processing agreements, and security
# controls. Data subjects retain rights of access, correction, deletion, and
# portability as required by applicable law.
#
# For licensing or privacy inquiries: legal@motorinformationsystems.com
import hashlib
import json
from typing import Any


def l1_key(url: str, params: dict[str, Any], action_hash: str = "") -> str:
    payload = json.dumps({"url": url, "params": params, "action_hash": action_hash}, sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()


def l2_key(provider: str, model: str, version: str, prompt: str, content: str) -> str:
    payload = json.dumps({"prompt": prompt, "content": content}, sort_keys=True)
    content_hash = hashlib.sha256(payload.encode()).hexdigest()
    return f"{provider}/{model}/{version}/{content_hash}.json"


def action_hash(actions: list[dict[str, Any]]) -> str:
    payload = json.dumps(actions, sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()[:16]
