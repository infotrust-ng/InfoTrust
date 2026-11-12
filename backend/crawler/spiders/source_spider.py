"""Scrapy spider for extracting links from already validated source responses.

Network access stays in app.services.fetcher, which pins a validated IP for
each request. This spider only parses bytes supplied by that fetcher.
"""

from urllib.parse import urljoin, urlsplit

import scrapy
from scrapy.http import HtmlResponse, XmlResponse

from app.services.fetcher import canonicalize_url, path_is_allowed


class SourceSpider(scrapy.Spider):
    name = "approved_source"
    custom_settings = {"ROBOTSTXT_OBEY": True, "REDIRECT_ENABLED": False, "RETRY_ENABLED": False, "DOWNLOAD_TIMEOUT": 8}

    def __init__(self, allowed_domains: list[str] | None = None, allowed_paths: list[str] | None = None, **kwargs):
        super().__init__(**kwargs)
        self.allowed_domains = allowed_domains or []
        self.allowed_paths = allowed_paths

    def parse_links(self, url: str, body: bytes, content_type: str | None) -> list[str]:
        mime = (content_type or "").split(";", 1)[0].lower()
        response_cls = XmlResponse if "xml" in mime else HtmlResponse
        response = response_cls(url=url, body=body, encoding="utf-8")
        if response_cls is XmlResponse:
            hrefs = response.xpath("//*[local-name()='loc']/text() | //*[local-name()='link']/@href | //*[local-name()='link']/text()").getall()
        else:
            hrefs = response.css("a::attr(href)").getall()
        links = []
        for href in hrefs:
            try:
                candidate = canonicalize_url(urljoin(url, href))
            except Exception:
                continue
            parts = urlsplit(candidate)
            if parts.hostname in self.allowed_domains and path_is_allowed(parts.path, self.allowed_paths):
                links.append(candidate)
        return list(dict.fromkeys(links))
