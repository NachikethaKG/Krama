"""Which hosts are a maker's own (ADR 0015 §2): tables kept in code, else the brand's own .com domain.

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


PROGRAMS: dict[str, tuple[str, ...]] = {
    "adobeacrobat": ("adobe.com",),
    "blender": ("blender.org",),
    "firefox": ("mozilla.org",),
    "gimp": ("gimp.org",),
    "googlechrome": ("google.com",),
    "libreoffice": ("libreoffice.org",),
    "mozilla": ("mozilla.org",),
    "mozillafirefox": ("mozilla.org",),
    "mozillathunderbird": ("mozilla.org",),
    "obsstudio": ("obsproject.com",),
    "thunderbird": ("mozilla.org",),
    "visualstudiocode": ("visualstudio.com", "microsoft.com"),
    "vlc": ("videolan.org",),
    "vlcmediaplayer": ("videolan.org",),
    "vscode": ("visualstudio.com", "microsoft.com"),
}
"""Programs whose name's first word isn't their maker's domain (#534: `Visual Studio Code` gave visual.com,
`Mozilla Firefox` mozilla.com), keyed by the whole name, lower case, letters and digits only."""


def brand_key(brand: str) -> str:
    """`Google Pixel` -> `google`: the first word, lower case, letters and digits only."""
    words = re.findall(r"[a-z0-9]+", brand.lower())
    return words[0] if words else ""


def _whole_key(brand: str) -> str:
    """`Visual Studio Code` -> `visualstudiocode`."""
    return "".join(re.findall(r"[a-z0-9]+", brand.lower()))


# Second-level labels under a country code (bbc.co.uk): the site's own name is the label before them.
_SECOND_LEVEL = frozenset({"co", "com", "org", "net", "gov", "ac", "edu"})


def site_domain(host: str) -> str:
    """The registered domain of a host: trello.com for www.trello.com, bbc.co.uk for www.bbc.co.uk."""
    host = host.split(":")[0]  # no port
    labels = [p for p in host.lower().rstrip(".").split(".") if p]
    if len(labels) < 2 or all(p.isdigit() for p in labels):
        return host.lower()  # localhost, an IP address: the host itself
    if len(labels) >= 3 and labels[-2] in _SECOND_LEVEL and len(labels[-1]) == 2:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def brand_of_site(host: str) -> str:
    """The brand a website's guide is for (#533): its domain's name, e.g. Trello for www.trello.com."""
    name = site_domain(host).split(".")[0]
    return name[:1].upper() + name[1:]


def official_domains(request: GuideRequest, site: str | None = None) -> tuple[str, ...]:
    """The maker's own domains. With `site` (a hybrid guide's host, #533), that site's own domain comes first:
    a web app's help lives on its own domain, whatever its TLD."""
    key = brand_key(request.brand)
    domains = PROGRAMS.get(_whole_key(request.brand)) or (OFFICIAL.get(key, (f"{key}.com",)) if key else ())
    if site:
        own = site_domain(site)
        domains = (own, *(d for d in domains if d != own))
    return domains


def is_official(url: str, domains: tuple[str, ...]) -> bool:
    """An https URL on one of `domains` or a subdomain of one."""
    parts = urlsplit(url)
    if parts.scheme != "https":
        return False
    host = (parts.hostname or "").lower().rstrip(".")
    return any(host == d or host.endswith("." + d) for d in domains)
