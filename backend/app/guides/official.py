"""Which hosts are a maker's own (ADR 0015 §2): a table kept in code, else the brand's own .com domain.

A guide's steps come only from a page on one of these hosts. A search result anywhere else (forums, blogs,
videos, resellers) is never read.
"""

import re
from urllib.parse import urlsplit

from app.contracts_gen.guide_schema import GuideRequest

OFFICIAL: dict[str, tuple[str, ...]] = {
    "amazon": ("amazon.com",),
    "apple": ("apple.com",),
    "asana": ("asana.com",),
    "canva": ("canva.com",),
    "dell": ("dell.com",),
    "discord": ("discord.com",),
    "dropbox": ("dropbox.com",),
    "figma": ("figma.com",),
    "github": ("github.com",),
    "gmail": ("google.com",),
    "google": ("google.com",),
    "hisense": ("hisense-usa.com", "hisense.com"),
    "hp": ("hp.com",),
    "huawei": ("huawei.com",),
    "jira": ("atlassian.com",),
    "lenovo": ("lenovo.com",),
    "lg": ("lg.com",),
    "microsoft": ("microsoft.com",),
    "motorola": ("motorola.com",),
    "netflix": ("netflix.com",),
    "notion": ("notion.com", "notion.so"),
    "oneplus": ("oneplus.com",),
    "oppo": ("oppo.com",),
    "panasonic": ("panasonic.com",),
    "philips": ("philips.com",),
    "pixel": ("google.com",),
    "roku": ("roku.com",),
    "samsung": ("samsung.com",),
    "slack": ("slack.com",),
    "sony": ("sony.com",),
    "spotify": ("spotify.com",),
    "tcl": ("tcl.com",),
    "trello": ("atlassian.com", "trello.com"),
    "vizio": ("vizio.com",),
    "whatsapp": ("whatsapp.com",),
    "windows": ("microsoft.com",),
    "xiaomi": ("mi.com", "xiaomi.com"),
    "youtube": ("google.com", "youtube.com"),
    "zoom": ("zoom.com", "zoom.us"),
}


def brand_key(brand: str) -> str:
    """`Google Pixel` -> `google`: the first word, lower case, letters and digits only."""
    words = re.findall(r"[a-z0-9]+", brand.lower())
    return words[0] if words else ""


def official_domains(request: GuideRequest) -> tuple[str, ...]:
    """The maker's own domains for this request: from the table, else `<brand>.com`."""
    key = brand_key(request.brand)
    if not key:
        return ()
    return OFFICIAL.get(key, (f"{key}.com",))


def is_official(url: str, domains: tuple[str, ...]) -> bool:
    """An https URL on one of `domains` or a subdomain of one."""
    parts = urlsplit(url)
    if parts.scheme != "https":
        return False
    host = (parts.hostname or "").lower().rstrip(".")
    return any(host == d or host.endswith("." + d) for d in domains)
