"""Check the installed workspace provider registry against the product icon map."""

import re
from pathlib import Path

import deeptutor


def test_product_covers_registered_provider_brands():
    services = Path(deeptutor.__file__).parent / "services"
    llm = (services / "provider_registry.py").read_text(encoding="utf-8")
    runtime = (services / "config/provider_runtime.py").read_text(encoding="utf-8")
    providers = set(re.findall(r'name="([a-z_]+)"', llm))
    providers.update(re.findall(r'^    "([a-z_]+)": \w+ProviderSpec\(', runtime, re.M))
    assert len(providers) > 50
    generic = {
        "none", "custom", "custom_anthropic", "custom_openai_sdk", "custom_chat",
        "y_api", "google_browser_scraper", "xai", "local",
    }
    web = Path(__file__).parents[2] / "apps/web"
    icons = (web / "lib/provider-branding.ts").read_text(encoding="utf-8")
    branded = set(re.findall(r"^  (\w+): \{ file:", icons, re.M))
    assert providers - generic <= branded
