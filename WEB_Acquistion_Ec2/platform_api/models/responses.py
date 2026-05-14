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
from pydantic import BaseModel
from shared.types import ExtractedDocument, EnrichResponse, CrawlJob


class ScrapeResponse(BaseModel):
    status: str = "ok"
    document: ExtractedDocument


class CrawlStartResponse(BaseModel):
    status: str = "accepted"
    job_id: str


class CrawlStatusResponse(BaseModel):
    job: CrawlJob


class AuthResponse(BaseModel):
    status: str = "ok"
    site: str
    message: str = "Authentication successful"


class ErrorResponse(BaseModel):
    status: str = "error"
    code: int
    detail: str
    holder_job_id: str | None = None
    limit: int | None = None
    used: int | None = None


class HealthResponse(BaseModel):
    status: str = "ok"
    service: str = "platform-api"


class AdminKeyResponse(BaseModel):
    api_key: str
    quota: int


class AdminUsageResponse(BaseModel):
    api_key: str
    used: int
    limit: int
    remaining: int
