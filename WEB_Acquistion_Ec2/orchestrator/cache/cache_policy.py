from shared.types import CacheMode


class CachePolicy:
    def __init__(self, mode: CacheMode):
        self.mode = mode

    @property
    def use_l1(self) -> bool:
        # write_only: archive after scrape, never short-circuit on HIT
        return self.mode not in (CacheMode.skip_l1, CacheMode.skip_all, CacheMode.write_only)

    @property
    def use_l2(self) -> bool:
        # L2 cache is intentionally disabled globally; keep the property so
        # existing callers can continue using CachePolicy safely.
        return False

    @property
    def cache_only(self) -> bool:
        return self.mode == CacheMode.cache_only

    @property
    def write_l1(self) -> bool:
        return self.mode not in (CacheMode.cache_only, CacheMode.skip_l1, CacheMode.skip_all)

    @property
    def write_l2(self) -> bool:
        # L2 cache is intentionally disabled globally; writes are always off.
        return False
