import re
import hashlib
from enum import Enum
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass

from shared import logging as slog

logger = slog.get_logger(__name__)


class EntityType(str, Enum):
    EMAIL = "email"
    PHONE = "phone"
    NATIONAL_ID = "national_id"
    CREDIT_CARD = "credit_card"
    IBAN = "iban"
    IPV4 = "ipv4"
    IPV6 = "ipv6"
    NAME = "name"
    ADDRESS = "address"


class HandlingMode(str, Enum):
    REDACT = "redact"
    HASH = "hash"
    DROP = "drop"


@dataclass
class PIIMatch:
    entity_type: str
    value: str
    start: int
    end: int
    confidence: float


class PIIScrubber:
    """Pattern-based PII detection and handling with pluggable NER."""

    # SVG/HTML technical regions must not be altered by pattern-based detection.
    _TECHNICAL_MASK_PATTERNS = (
        re.compile(r'transform="matrix\([^"]*\)"', re.IGNORECASE),
        re.compile(r'viewBox="[^"]*"', re.IGNORECASE),
        re.compile(r'data:[^;"\s]+;base64,[A-Za-z0-9+/=]+', re.IGNORECASE),
    )
    _MASK_PLACEHOLDER = "\x00PII_MASK_{idx}\x00"

    # Pattern definitions
    PATTERNS = {
        EntityType.EMAIL: re.compile(
            r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b'
        ),
        EntityType.PHONE: re.compile(
            r'(?:\+?1[-.\s]?)?\(?[0-9]{3}\)?[-.\s]?[0-9]{3}[-.\s]?[0-9]{4}\b'
        ),
        EntityType.CREDIT_CARD: re.compile(
            r'\b(?:\d{4}[-\s]?){3}\d{4}\b'
        ),
        EntityType.IBAN: re.compile(
            r'\b[A-Z]{2}[0-9]{2}(?:[A-Z0-9]){1,30}\b'
        ),
        EntityType.IPV4: re.compile(
            r'\b(?:(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.){3}(?:25[0-5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\b'
        ),
        EntityType.IPV6: re.compile(
            r'(?:[0-9a-fA-F]{0,4}:){2,7}[0-9a-fA-F]{0,4}'
        ),
    }

    def __init__(
        self,
        handling_config: Optional[Dict[EntityType, HandlingMode]] = None,
        pii_threshold: int = 5,
        allowlist: Optional[List[str]] = None,
    ):
        self._handling_config = handling_config or self._default_handling()
        self._pii_threshold = pii_threshold  # Raise GDPR flag if PII count exceeds this
        self._allowlist = allowlist or []  # Legitimate PII (company names, public figures)

    @staticmethod
    def _default_handling() -> Dict[EntityType, HandlingMode]:
        """Default handling mode for each entity type."""
        return {
            EntityType.EMAIL: HandlingMode.REDACT,
            EntityType.PHONE: HandlingMode.REDACT,
            EntityType.NATIONAL_ID: HandlingMode.HASH,
            EntityType.CREDIT_CARD: HandlingMode.DROP,
            EntityType.IBAN: HandlingMode.DROP,
            EntityType.IPV4: HandlingMode.HASH,
            EntityType.IPV6: HandlingMode.HASH,
            EntityType.NAME: HandlingMode.REDACT,
            EntityType.ADDRESS: HandlingMode.REDACT,
        }

    def _validate_credit_card(self, cc_number: str) -> bool:
        """Validate credit card using Luhn algorithm."""
        digits = re.sub(r'\D', '', cc_number)
        if len(digits) < 13 or len(digits) > 19:
            return False

        total = 0
        for i, digit in enumerate(reversed(digits)):
            d = int(digit)
            if i % 2 == 1:
                d *= 2
                if d > 9:
                    d -= 9
            total += d

        return total % 10 == 0

    def _is_valid_iban(self, iban: str) -> bool:
        """Basic IBAN validation."""
        if not re.match(r'^[A-Z]{2}[0-9]{2}[A-Z0-9]+$', iban):
            return False
        return len(iban) >= 15 and len(iban) <= 34

    def _is_plausible_phone(self, value: str, text: str, start: int, end: int) -> bool:
        """Reject coordinate/decimal fragments that resemble phone patterns."""
        if any(c in value for c in "()+-"):
            return True
        if re.search(r'\d{3}[-\s]\d{3}[-\s]\d{4}', value):
            return True
        if '.' in value and re.search(r'\d\.\d', value):
            return False
        if start > 0 and text[start - 1].isdigit():
            return False
        if end < len(text) and text[end].isdigit():
            return False
        return True

    def _mask_technical_regions(self, text: str) -> Tuple[str, Dict[str, str]]:
        masks: Dict[str, str] = {}
        out = text
        idx = 0
        for pattern in self._TECHNICAL_MASK_PATTERNS:
            def repl(match: re.Match[str]) -> str:
                nonlocal idx
                key = self._MASK_PLACEHOLDER.format(idx=idx)
                masks[key] = match.group(0)
                idx += 1
                return key

            out = pattern.sub(repl, out)
        return out, masks

    def _unmask_technical_regions(self, text: str, masks: Dict[str, str]) -> str:
        out = text
        for key, original in masks.items():
            out = out.replace(key, original)
        return out

    def detect_pii(self, text: str) -> Tuple[List[PIIMatch], int]:
        """Detect PII entities in text."""
        matches = []
        entity_counts: Dict[str, int] = {}

        # Pattern-based detection
        for entity_type, pattern in self.PATTERNS.items():
            for match in pattern.finditer(text):
                value = match.group(0)

                # Skip allowlisted items
                if value in self._allowlist:
                    continue

                # Additional validation for specific types
                if entity_type == EntityType.CREDIT_CARD:
                    if not self._validate_credit_card(value):
                        continue

                if entity_type == EntityType.IBAN:
                    if not self._is_valid_iban(value):
                        continue

                if entity_type == EntityType.PHONE:
                    if not self._is_plausible_phone(value, text, match.start(), match.end()):
                        continue

                matches.append(
                    PIIMatch(
                        entity_type=entity_type.value,
                        value=value,
                        start=match.start(),
                        end=match.end(),
                        confidence=0.95,
                    )
                )
                entity_counts[entity_type.value] = entity_counts.get(entity_type.value, 0) + 1

        total_pii = sum(entity_counts.values())
        logger.info(f"Detected {total_pii} PII entities: {entity_counts}")

        return matches, total_pii

    def _apply_handling(self, value: str, handling_mode: HandlingMode) -> Optional[str]:
        """Apply handling mode to a PII value."""
        if handling_mode == HandlingMode.REDACT:
            return "[REDACTED]"
        elif handling_mode == HandlingMode.HASH:
            return f"[HASH:{hashlib.sha256(value.encode()).hexdigest()[:16]}]"
        elif handling_mode == HandlingMode.DROP:
            return None
        return value

    def scrub_text(self, text: str) -> Tuple[str, Dict[str, int], bool]:
        """Scrub PII from text and return processed text + stats."""
        masked, masks = self._mask_technical_regions(text)
        matches, total_pii = self.detect_pii(masked)

        if not matches:
            return text, {}, False

        # Sort matches in reverse order to maintain position integrity when replacing
        matches_sorted = sorted(matches, key=lambda m: m.start, reverse=True)

        scrubbed = masked
        entity_counts: Dict[str, int] = {}

        for match in matches_sorted:
            entity_type = match.entity_type
            handling_mode = self._handling_config.get(
                EntityType(entity_type), HandlingMode.REDACT
            )

            replacement = self._apply_handling(match.value, handling_mode)

            if replacement is None:
                # DROP mode: remove entirely
                scrubbed = scrubbed[: match.start] + scrubbed[match.end :]
            else:
                # REDACT or HASH mode
                scrubbed = scrubbed[: match.start] + replacement + scrubbed[match.end :]

            entity_counts[entity_type] = entity_counts.get(entity_type, 0) + 1

        scrubbed = self._unmask_technical_regions(scrubbed, masks)

        # Determine if GDPR flag should be raised
        gdpr_flag = total_pii > self._pii_threshold

        logger.info(
            f"Scrubbed {total_pii} PII entities (GDPR flag: {gdpr_flag}): {entity_counts}"
        )

        return scrubbed, entity_counts, gdpr_flag

    def scrub_dict(self, data: Dict) -> Tuple[Dict, Dict[str, int], bool]:
        """Recursively scrub PII from a dictionary."""
        total_entity_counts: Dict[str, int] = {}
        any_gdpr_flag = False

        def scrub_value(value):
            nonlocal total_entity_counts, any_gdpr_flag

            if isinstance(value, str):
                scrubbed, counts, gdpr = self.scrub_text(value)
                for k, v in counts.items():
                    total_entity_counts[k] = total_entity_counts.get(k, 0) + v
                any_gdpr_flag = any_gdpr_flag or gdpr
                return scrubbed

            elif isinstance(value, dict):
                return {k: scrub_value(v) for k, v in value.items()}

            elif isinstance(value, list):
                return [scrub_value(v) for v in value]

            return value

        scrubbed_data = scrub_value(data)
        return scrubbed_data, total_entity_counts, any_gdpr_flag

    def add_to_allowlist(self, item: str) -> None:
        """Add legitimate PII (company names, public figures) to allowlist."""
        if item not in self._allowlist:
            self._allowlist.append(item)
            logger.info(f"Added '{item}' to PII allowlist")

    def remove_from_allowlist(self, item: str) -> None:
        """Remove item from allowlist."""
        if item in self._allowlist:
            self._allowlist.remove(item)
            logger.info(f"Removed '{item}' from PII allowlist")
