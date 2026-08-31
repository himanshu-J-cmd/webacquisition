from platform_api.models.requests import AuthRequest, CrawlRequest, EnrichRequest, ScrapeRequest
from shared.types import AuthRequest as SharedAuth
from shared.types import CrawlRequest as SharedCrawl


def test_request_models_are_shared_aliases():
    assert ScrapeRequest is not None
    assert CrawlRequest is SharedCrawl
    assert AuthRequest is SharedAuth
    assert EnrichRequest is not None
