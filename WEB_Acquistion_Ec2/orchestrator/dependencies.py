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
from fastapi import Request
from orchestrator.firecrawl_client import FirecrawlClient
from orchestrator.cache.l1_cache import L1Cache
from orchestrator.cache.l2_cache import L2Cache
from orchestrator.services.domain_lock import DomainLockService
from orchestrator.services.job_store import JobStore


def get_firecrawl(request: Request) -> FirecrawlClient:
    return request.app.state.firecrawl


def get_l1(request: Request) -> L1Cache:
    return request.app.state.l1_cache


def get_l2(request: Request) -> L2Cache:
    return request.app.state.l2_cache
