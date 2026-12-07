#!/usr/bin/env python3
"""site.py: the checks and generated files that follow from site.yaml.

    python3 scripts/site.py validate        check site.yaml against the repo
    python3 scripts/site.py access          rewrite the generated blocks
    python3 scripts/site.py access --check  fail if the generated blocks are stale
    python3 scripts/site.py leaks DIR       fail if DIR (a built site) shows
                                            a page to readers wider than the
                                            page's own
    python3 scripts/site.py snippet         print what the server owner adds
                                            to the server repo
    python3 scripts/site.py brand-modules   print the Go modules that make
                                            brands copies into _vendor/

site.yaml says who may read each part of the site. The server enforces it in
Caddy, from the snippet this script prints; the build keeps protected pages
out of everything a public visitor can fetch (search index, sitemap, feeds,
navigation) through the cascade this script writes into hugo.toml. The leak
check proves the second part on every build.

A section has one of four kinds of access, and each admits more readers
than the one after it:

    public     anyone
    emergency  the site's User role (people and networks) and break-glass
               cards made for the site's card role, CARD_ROLE below
    protected  the site's User role only; a card made for the card role
               never reaches it
    signed_in  a person who has signed in and holds the site's User role;
               the organisation's network does not open it, even when the
               network holds the role, and neither does a card

A page may show only what every one of its own readers may read, so the
leak check looks for each page in every file that wider readers can fetch.

Needs Python 3.9 or later and PyYAML (python3 -m pip install pyyaml).
"""

from __future__ import annotations

import html
import html.parser
import json
import os
import posixpath
import re
import sys
import urllib.parse
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover
    sys.exit("site.py: PyYAML is not installed. Install it with: python3 -m pip install pyyaml")

ROOT = Path(__file__).resolve().parent.parent
SITE_YAML = ROOT / "site.yaml"
HUGO_TOML = ROOT / "hugo.toml"
CMS_CONFIG = ROOT / "static" / "admin" / "config.yml"
CONTENT = ROOT / "content"
SITE_DATA = ROOT / "data" / "site.json"

BEGIN = "# >>> generated from site.yaml by `make access`; do not edit by hand"
END = "# <<< end of generated block"

NAME_RE = re.compile(r"^[a-z][a-z0-9-]{0,40}$")
DOMAIN_RE = re.compile(r"^(?=.{1,200}$)([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}$")
REPO_RE = re.compile(r"^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$")
BRANCH_RE = re.compile(r"^[A-Za-z0-9._/-]+$")
# Folder names that Hugo, the theme or the CMS already use at the site root.
RESERVED = {"admin", "tags", "categories", "search", "images", "css", "js", "fonts", "files", "lib", "brands", "sw.js", "offline"}
# The kit's module of brand packs, fonts and status colours. Every site
# imports it; a pack from another module is imported beside it.
KIT_MODULE = "github.com/uppertoe/vps-site-brands"
DEFAULT_BRAND = {"name": "neutral", "module": KIT_MODULE}
VENDOR = ROOT / "_vendor"
GO_MOD = ROOT / "go.mod"
# The files every pack holds (the brand pack contract in vps-site-brands).
PACK_FILES = ("brand.yaml", "brand.css", "logo.svg", "logo-on-band.svg", "icon.svg")
PACK_NAME_RE = re.compile(r"^[a-z][a-z0-9-]{0,31}$")
# A Go module path: a host with a dot, then one or more path elements.
MODULE_RE = re.compile(r"^[a-z0-9-]+(\.[a-z0-9-]+)+(/[A-Za-z0-9._~-]+)+$")
# hugo.toml's import of the pack's module, inside [module].
PACK_BEGIN = "  # >>> the brand pack's module, written from site.yaml by `make access`"
PACK_END = "  # <<< end of the brand pack's module"
# Hugo fetches every module straight from its Git host (its module.private
# setting defaults to all), so a private pack needs only Git's sign-in.
PRIVATE_HINT = (
    "If the pack's repository is private, first run gh auth setup-git, so that Git can read "
    "{owner} with your GitHub sign-in."
)

# A section's access, ranked by how few people may read it.
RANK = {"public": 0, "emergency": 1, "protected": 2, "signed_in": 3}
# The role that only break-glass cards hold, guarding the emergency sections.
CARD_ROLE = "emergency"
CARD_ROLE_LABEL = "Emergency access"
# The theme's files at the site root that every page loads, exactly as
# Hextra emits them: its style sheet, scripts, logo and icons, and the search
# scripts (not the search index, en.search-data, which lists every page). A
# trailing * stands for Hugo's fingerprint. On a protected site with
# emergency sections they take the card role's guard, so that a card's page
# shows in full; everywhere else they follow the site's access. No section
# may take a name that one of them matches (check_site).
SHARED_FILES = (
    "/css/compiled/main.min.*",
    "/js/main.min.*",
    "/js/main-head.min.*",
    "/js/flexsearch.bundle.min.*",
    "/images/logo.*",
    "/images/logo-dark.*",
    "/favicon.ico",
    "/favicon.svg",
    "/favicon-dark.svg",
    "/favicon-16x16.png",
    "/favicon-32x32.png",
    "/apple-touch-icon.png",
    "/android-chrome-192x192.png",
    "/android-chrome-512x512.png",
    "/site.webmanifest",
    "/en.search.min.*",
    "/en.search-dialog.min.*",
    "/css/handbook.min.*",
    "/js/handbook.min.*",
    "/brands/*",
    "/sw.js",
)
# Suffixes that Hugo reads as pages. Only .md is allowed, because the checks
# read only .md files.
PAGE_SUFFIXES = {
    ".md", ".markdown", ".mdown", ".mkd", ".mkdn", ".html", ".htm", ".org",
    ".adoc", ".asciidoc", ".ad", ".pandoc", ".pdc", ".rst", ".ipynb",
}
CARD_PATH_RE = re.compile(r"^/(?:[A-Za-z0-9_-][A-Za-z0-9._-]*/)*$")


class Problems(Exception):
    def __init__(self, problems: list[str]):
        super().__init__("\n".join(problems))
        self.problems = problems


# --------------------------------------------------------------------------
# site.yaml


def load_site(path: Path = SITE_YAML) -> dict:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise Problems([f"{path.name} is missing"])
    except yaml.YAMLError as e:
        raise Problems([f"{path.name} is not valid YAML: {e}"])
    if not isinstance(data, dict):
        raise Problems([f"{path.name} must be a mapping of settings"])
    return data


def check_site(site: dict) -> list[str]:
    """Problems with site.yaml on its own, before it is compared with the repo."""
    p: list[str] = []
    allowed = {
        "slug", "host", "domain", "title", "repo", "branch", "access", "sections", "card_pages", "cms",
        "patient_information", "brand", "offline", "offline_days", "recently_viewed", "readers",
    }
    for key in sorted(set(site) - allowed):
        p.append(f"site.yaml: unknown setting '{key}'")

    def text(key: str) -> str:
        v = site.get(key)
        if not isinstance(v, str) or not v.strip():
            p.append(f"site.yaml: '{key}' is required")
            return ""
        return v

    slug, host, domain, title, repo = (text(k) for k in ("slug", "host", "domain", "title", "repo"))
    if slug and not NAME_RE.match(slug):
        p.append("site.yaml: 'slug' must be lower-case letters, digits and hyphens, starting with a letter")
    if host and not NAME_RE.match(host):
        p.append("site.yaml: 'host' must be one lower-case label, such as 'regional'")
    if domain and not DOMAIN_RE.match(domain):
        p.append("site.yaml: 'domain' must be the server's domain, such as 'example.org'")
    if title and (len(title) > 80 or any(c in title for c in '"\n\\{}')):
        p.append("site.yaml: 'title' must be one line of at most 80 characters, without quotes, braces or backslashes")
    if repo and not REPO_RE.match(repo):
        p.append("site.yaml: 'repo' must be the GitHub repository as owner/name")
    branch = site.get("branch", "main")
    if not isinstance(branch, str) or not BRANCH_RE.match(branch):
        p.append("site.yaml: 'branch' must be a branch name")

    access = site.get("access")
    if access == "emergency":
        p.append("site.yaml: the whole site cannot be emergency. Set access: protected and mark sections as emergency.")
    elif access not in ("public", "protected"):
        p.append("site.yaml: 'access' must be 'public' or 'protected'")

    if not isinstance(site.get("cms"), bool):
        p.append("site.yaml: 'cms' must be true or false")

    p.extend(check_brand(site))
    for key in ("offline", "recently_viewed"):
        if not isinstance(site.get(key, True), bool):
            p.append(f"site.yaml: '{key}' must be true or false")
    if site.get("readers", "staff") not in ("staff", "members"):
        p.append("site.yaml: 'readers' must be 'staff' or 'members'")
    days = site.get("offline_days", 30)
    if not isinstance(days, int) or isinstance(days, bool) or not 1 <= days <= 90:
        p.append("site.yaml: 'offline_days' must be a whole number of days from 1 to 90")

    pi = site.get("patient_information")
    if not isinstance(pi, bool):
        p.append("site.yaml: 'patient_information' must be true or false")
    elif pi:
        p.append(
            "site.yaml: 'patient_information' is true. A site that could identify a patient needs the "
            "safeguards in the server's compliance pack (Australian hosting, two-factor sign-in, encryption "
            "at rest) before it is built. Do not publish it: contact the server owner, who decides whether "
            "and how the site can go ahead."
        )

    sections = site.get("sections")
    if not isinstance(sections, list):
        p.append("site.yaml: 'sections' must be a list, with one entry for each folder under content/")
        sections = []
    seen: set[str] = set()
    for i, s in enumerate(sections, 1):
        where = f"site.yaml: section {i}"
        if not isinstance(s, dict):
            p.append(f"{where} must be a mapping with path, access and reason")
            continue
        for key in sorted(set(s) - {"path", "access", "reason", "offline"}):
            p.append(f"{where}: unknown setting '{key}'")
        path = s.get("path")
        if not isinstance(path, str) or not NAME_RE.match(path):
            p.append(f"{where}: 'path' must be one folder name under content/, in lower case, such as 'guidelines'")
            continue
        where = f"site.yaml: section '{path}'"
        if path in seen:
            p.append(f"{where} is listed twice")
        seen.add(path)
        if path in RESERVED:
            p.append(f"{where}: '{path}' is used by the theme or the content editor; choose another folder name")
        elif is_shared(f"/{path}") or is_shared(f"/{path}/"):
            p.append(f"{where} has the name of one of the theme's files. Choose another folder name.")
        if s.get("access") not in RANK:
            p.append(f"{where}: 'access' must be public, emergency, protected or signed_in")
        if not isinstance(s.get("offline", True), bool):
            p.append(f"{where}: 'offline' must be true or false")
        reason = s.get("reason")
        if not isinstance(reason, str) or len(reason.strip()) < 10 or "\n" in reason.strip():
            p.append(f"{where}: 'reason' must be one sentence saying who reads the section and why it has this access")
        elif any(c in reason for c in "{}\\\"#"):
            p.append(f"{where}: 'reason' must not contain braces, quotes, backslashes or '#'")
        if access == "protected" and s.get("access") == "public":
            p.append(
                f"{where} is public, but the whole site is protected. Make the site public "
                "(access: public) and mark each section that needs sign-in as protected."
            )
    p.extend(check_card_pages(site))
    return p


def brand_ref(site: dict) -> dict:
    """The pack site.yaml names, as {name, module}; the neutral pack when
    site.yaml names none. Call check_brand first."""
    b = site.get("brand")
    return dict(DEFAULT_BRAND) if b is None else {"name": b["name"], "module": b["module"]}


def check_brand(site: dict) -> list[str]:
    """Problems with the brand setting on its own."""
    b = site.get("brand")
    if b is None:
        return []
    example = (
        "such as:\n      brand:\n        name: neutral\n        module: " + KIT_MODULE
    )
    if not isinstance(b, dict):
        return [
            "site.yaml: 'brand' must name the pack and the Go module that holds it, " + example
            + "\n    An organisation's own pack comes from its own module, such as github.com/your-org/site-brand."
        ]
    p = []
    for key in sorted(set(b) - {"name", "module"}):
        p.append(f"site.yaml: brand has an unknown setting '{key}'. It takes only name and module.")
    name, module = b.get("name"), b.get("module")
    if not isinstance(name, str) or not PACK_NAME_RE.match(name) or name in ("fonts", "status"):
        p.append("site.yaml: brand.name must be the pack's name: lower-case letters, digits and hyphens, starting with a letter")
    if not isinstance(module, str) or not MODULE_RE.match(module) or "@" in module:
        p.append(
            "site.yaml: brand.module must be the Go module that holds the pack, without a version, "
            f"such as {KIT_MODULE} or github.com/your-org/site-brand"
        )
    return p


def vendored_modules() -> dict[str, str]:
    """The modules in _vendor/modules.txt, with their versions."""
    f = VENDOR / "modules.txt"
    out = {}
    if f.is_file():
        for line in f.read_text(encoding="utf-8").splitlines():
            m = re.match(r"^# (\S+) (\S+)", line)
            if m:
                out[m.group(1)] = m.group(2)
    return out


def vendored_packs(module: str) -> list[str]:
    d = VENDOR / module / "brands"
    if not d.is_dir():
        return []
    return sorted(
        x.name for x in d.iterdir() if (x / "brand.yaml").is_file() and x.name not in ("fonts", "status")
    )


def check_brand_repo(site: dict) -> list[str]:
    """Problems with the brand pack's copy in _vendor/."""
    ref = brand_ref(site)
    name, module = ref["name"], ref["module"]
    owner = "/".join(module.split("/")[:2])
    fetch = f"Run make brands, which needs Go and the network. {PRIVATE_HINT.format(owner=owner)}"
    p = []
    gomod = GO_MOD.read_text(encoding="utf-8") if GO_MOD.is_file() else ""
    have = vendored_modules()
    for mod in dict.fromkeys([KIT_MODULE, module]):
        m = re.search(rf"(?m)^\s*(?:require\s+)?{re.escape(mod)}\s+(v\S+)", gomod)
        if not m:
            p.append(f"go.mod does not require {mod}. {fetch}")
        elif mod not in have:
            p.append(f"_vendor/ holds no copy of {mod}. {fetch}")
        elif have[mod] != m.group(1):
            p.append(f"go.mod requires {mod} {m.group(1)}, but _vendor/ holds {have[mod]}. {fetch}")
    if p:
        return p
    packs = vendored_packs(module)
    if name not in packs:
        if module == KIT_MODULE:
            p.append(
                f"site.yaml: brand.name is '{name}', but {KIT_MODULE} holds only {', '.join(packs)}. "
                "An organisation's own pack comes from its own module: set brand.module to that module, "
                "such as github.com/your-org/site-brand, then run make brands."
            )
        else:
            p.append(
                f"site.yaml: brand.name is '{name}', but {module} {have[module]} holds "
                f"{', '.join(packs) or 'no pack'}. Check the name, or run make brands to copy a newer release."
            )
        return p
    for f in PACK_FILES:
        if not (VENDOR / module / "brands" / name / f).is_file():
            p.append(f"_vendor/{module}/brands/{name}/{f} is missing. The pack does not meet the brand pack contract; {fetch}")
    p.extend(check_pack_fonts(module, name))
    if module != KIT_MODULE:
        if name in vendored_packs(KIT_MODULE):
            p.append(
                f"{module} holds a pack named '{name}', which is also a pack in {KIT_MODULE}, so one would "
                "replace the other. Rename the pack in its own repository."
            )
        for d in ("brands/fonts", "status"):
            if (VENDOR / module / d).exists():
                p.append(
                    f"{module} holds {d}/, which would replace the kit's copy. The pack does not meet the "
                    "brand pack contract; remove the folder in the pack's repository."
                )
    hugo = HUGO_TOML.read_text(encoding="utf-8") if HUGO_TOML.exists() else ""
    if module == KIT_MODULE and not re.search(rf'(?m)^\s*path\s*=\s*"{re.escape(KIT_MODULE)}"', hugo):
        p.append(f"hugo.toml no longer imports {KIT_MODULE}. Restore its [[module.imports]] entry under [module].")
    return p


def check_pack_fonts(module: str, name: str) -> list[str]:
    """A pack may ship its own fonts, which the site publishes from its own
    address. Its brand.css may name only WOFF2 files in the pack's own
    fonts/ folder, and only from @font-face rules, so that no font loads
    from another site. The pack's own contract test checks the rest."""
    pack = VENDOR / module / "brands" / name
    css_file = pack / "brand.css"
    if not css_file.is_file():
        return []
    fix = "The pack does not meet the brand pack contract; fix it in the pack's own repository and release it."
    css = re.sub(r"/\*.*?\*/", "", css_file.read_text(encoding="utf-8"), flags=re.S)
    css = css.replace('@import url("../fonts/fonts.css");', "")
    face_re = re.compile(r"@font-face\s*\{([^}]*)\}")
    p = []
    if "url(" in face_re.sub("", css):
        p.append(f"{module}: brands/{name}/brand.css holds url(…) outside an @font-face rule. {fix}")
    for face in face_re.findall(css):
        for url in re.findall(r"url\(\s*[\"']?([^\"')]*)[\"']?\s*\)", face):
            if not re.fullmatch(r"fonts/[A-Za-z0-9][A-Za-z0-9._-]*\.woff2", url) or not (pack / url).is_file():
                p.append(
                    f"{module}: brands/{name}/brand.css names the font {url}, which is not a .woff2 file "
                    f"in the pack's own fonts/ folder. {fix}"
                )
    return p


def pack_module_block(site: dict) -> str:
    module = brand_ref(site)["module"]
    lines = [PACK_BEGIN]
    if module == KIT_MODULE:
        lines.append(f"  # The pack comes from {KIT_MODULE}, imported above.")
    else:
        lines += ["  [[module.imports]]", f'    path = "{module}"']
    lines.append(PACK_END)
    return "\n".join(lines) + "\n"


def check_card_pages(site: dict) -> list[str]:
    """The pages a break-glass card may open: each in an emergency section,
    or behind the site's User role, for a card made for that role."""
    p: list[str] = []
    cards = site.get("card_pages", [])
    if not isinstance(cards, list):
        return ["site.yaml: 'card_pages' must be a list of pages, each with a path and a label"]
    access = {s.get("path"): s.get("access") for s in site.get("sections") or [] if isinstance(s, dict)}
    seen: set[str] = set()
    in_emergency = False
    for i, c in enumerate(cards, 1):
        where = f"site.yaml: card page {i}"
        if not isinstance(c, dict):
            p.append(f"{where} must have a path and a label")
            continue
        for key in sorted(set(c) - {"path", "label"}):
            p.append(f"{where}: unknown setting '{key}'")
        path, label = c.get("path"), c.get("label")
        if not isinstance(path, str) or not CARD_PATH_RE.match(path) or "/./" in path or "/../" in path:
            p.append(f"{where} needs a path that starts and ends with /, such as /handbook/")
            continue
        where = f"site.yaml: card page {path}"
        if path in seen:
            p.append(f"{where} is listed twice. Remove one.")
        seen.add(path)
        if not isinstance(label, str) or not label.strip() or len(label) > 60 or any(c in label for c in '"{}\\#\t\n'):
            p.append(f"{where} needs a one-line label of up to 60 characters, without quotes, braces, backslashes or '#'")
        top = path.strip("/").split("/", 1)[0]
        if top in RESERVED:
            p.append(f"{where} is not a page of the site. Choose a page in an emergency section.")
        elif top in access:
            here = access[top]
            if here == "emergency":
                in_emergency = True
            elif here == "public":
                p.append(f"{where} is a public page. Choose a page in an emergency or protected section.")
            elif here == "signed_in":
                p.append(f"{where} is in a signed_in section, which a card never opens. Choose a page in an emergency or protected section.")
        elif site.get("access") != "protected":
            p.append(f"{where} is a public page. Choose a page in an emergency or protected section.")
    emergency = [s for s, a in access.items() if a == "emergency"]
    if emergency and not in_emergency:
        p.append(f"site.yaml: no card page is in an emergency section. Add /{emergency[0]}/ under card_pages.")
    return p


def paths_with(site: dict, access: str) -> list[str]:
    """The sections that have this access."""
    return [s["path"] for s in site.get("sections", []) if s.get("access") == access]


def full_hidden_paths(site: dict) -> list[str]:
    """Sections that the cascade keeps out of the search index, the
    sitemap, the feeds, the page lists and the navigation that wider readers
    see. On a public site, every section that needs sign-in. On a protected
    site, the signed_in sections, because the search index and the sitemap
    of a protected site are read by the organisation's network too."""
    if site.get("access") == "public":
        return [s["path"] for s in site.get("sections", []) if s.get("access") != "public"]
    return paths_with(site, "signed_in")


def nav_hidden_paths(site: dict) -> list[str]:
    """On a protected site with emergency sections, the protected sections,
    which a card cannot read. The cascade gives them only Hextra's sidebar
    setting, because the search index and sitemap already need the User
    role. The Handbook layout does not read that setting: its section menu
    lists each section's landing page and the current section's pages, and
    the leak check refuses any other link from an emergency page."""
    if site.get("access") == "protected" and paths_with(site, "emergency"):
        return paths_with(site, "protected")
    return []


def hidden_paths(site: dict) -> list[str]:
    """Sections whose pages the cascade keeps out of what wider readers see."""
    return full_hidden_paths(site) + nav_hidden_paths(site)


def is_mixed(site: dict) -> bool:
    """Whether the site has sections that some of its readers cannot read."""
    return bool(hidden_paths(site))


def access_of(site: dict, path: str) -> str:
    """The access of a top-level folder: its section's, or else the site's."""
    for s in site.get("sections", []):
        if s.get("path") == path:
            return s.get("access")
    return site.get("access")


def describe(site: dict) -> str:
    kinds = [a for a in ("protected", "signed_in", "emergency") if paths_with(site, a)]
    if site["access"] == "public" and kinds:
        return "public with " + ", ".join(kinds) + " sections"
    kinds = [a for a in kinds if a != "protected"]
    if site["access"] == "protected" and kinds:
        return "protected with " + " and ".join(kinds) + " sections"
    return site["access"]


def site_url(site: dict) -> str:
    return f"https://{site['host']}.{site['domain']}/"


# --------------------------------------------------------------------------
# Generated blocks


def hugo_block(site: dict) -> str:
    lines = [
        BEGIN,
        "# The site's address and name come from site.yaml. On a public site with",
        "# protected sections, the cascade keeps each protected section out of the",
        "# search index, the sitemap, the feeds and the site-wide page lists, and",
        "# asks search engines not to index it. The server's Caddy rules decide who",
        "# may read it.",
    ]
    if paths_with(site, "emergency"):
        if site["access"] == "public":
            lines.append("# Emergency sections are kept out in the same way.")
        else:
            lines += [
                "# On an emergency page, the Handbook's section menu lists each protected",
                "# section's landing page and none of its pages, and the leak check fails",
                "# the build if an emergency page links further into a protected section.",
            ]
    lines += [
        f"baseURL = {json.dumps(site_url(site))}",
        f"title = {json.dumps(site['title'])}",
    ]
    full, nav = full_hidden_paths(site), nav_hidden_paths(site)
    if paths_with(site, "signed_in"):
        lines.append("# Signed_in sections are kept out of everything that the organisation's network")
        lines.append("# or a card can fetch, on a protected site as on a public one.")
    if full or nav:
        lines.append("cascade = [")
        # The search index, the sitemap and the feeds of a protected site
        # need the User role, which a card never holds, so the protected
        # sections get only Hextra's sidebar setting. The Handbook layout
        # does not read it: layouts/_partials/hb/sections.html lists each
        # section's landing page and the current section's pages, so an
        # emergency page never lists a protected section's pages.
        for path in nav:
            lines.append(
                "  { target = { path = " + json.dumps("/" + path) + " }, params = { sidebar = { exclude = true } } },"
            )
        for path in full:
            lines.append(
                "  { target = { path = "
                + json.dumps("{/" + path + ",/" + path + "/**}")
                + ' }, build = { list = "local" }, sitemap = { disable = true },'
                + " params = { excludeSearch = true, noindex = true } },"
            )
            lines.append(
                "  { target = { path = " + json.dumps("/" + path) + " }, params = { sidebar = { exclude = true } } },"
            )
        lines.append("]")
    if full:
        lines.append("# Tag and category pages list every page that carries the term, local")
        lines.append("# pages included, so a site with protected sections has none.")
        lines.append('disableKinds = ["taxonomy", "term"]')
    lines.append(END)
    return "\n".join(lines) + "\n"


def cms_block(site: dict) -> str:
    broker = f"https://cms-auth.{site['domain']}"
    return "\n".join(
        [
            BEGIN,
            "# Editors sign in through the server's sign-in gateway. The cms-auth broker",
            "# commits each change to GitHub in the editor's name, so editors need no",
            "# GitHub account, and admits only people who hold this site's role in the",
            "# CMS app on the gateway.",
            "backend:",
            "  name: github",
            f"  repo: {site['repo']}",
            f"  branch: {site.get('branch', 'main')}",
            f"  base_url: {broker}",
            f"  api_root: {broker}/api",
            "  auth_methods: [oauth]",
            f"site_url: {site_url(site).rstrip('/')}",
            f"display_url: {site_url(site).rstrip('/')}",
            END,
        ]
    ) + "\n"


def replace_block(text: str, block: str, name: str, begin: str = BEGIN, end_marker: str = END) -> str:
    if text.count(begin) != 1 or text.count(end_marker) != 1:
        raise Problems([f"{name} must contain the generated block that starts '{begin.strip()}' exactly once (run: make access)"])
    start = text.index(begin)
    end = text.index(end_marker) + len(end_marker)
    if end < len(text) and text[end] == "\n":
        end += 1
    return text[:start] + block + text[end:]


def site_data(site: dict) -> str:
    """data/site.json: what the layouts and the service worker need to know
    about the site's access, its brand and its offline settings."""
    offline = site.get("offline", True)
    data = {
        "_generated": "from site.yaml by `make access`; do not edit by hand",
        "access": site["access"],
        "brand": brand_ref(site)["name"],
        "cms": site["cms"],
        "offline": offline,
        "offline_days": site.get("offline_days", 30),
        "recently_viewed": site.get("recently_viewed", True),
        # Written only when a site chooses member wording, so that a site
        # that leaves readers out keeps the same data/site.json as before.
        **({"readers": "members"} if site.get("readers") == "members" else {}),
        "sections": [
            {
                "path": s["path"],
                "access": s["access"],
                "offline": bool(offline and s.get("offline", True)),
                "colour": i,
            }
            for i, s in enumerate(site.get("sections", []))
        ],
    }
    return json.dumps(data, indent=2) + "\n"


def generated_files(site: dict) -> dict[Path, str]:
    hugo = replace_block(HUGO_TOML.read_text(encoding="utf-8"), hugo_block(site), "hugo.toml")
    hugo = replace_block(hugo, pack_module_block(site), "hugo.toml", PACK_BEGIN, PACK_END)
    out = {HUGO_TOML: hugo}
    out[SITE_DATA] = site_data(site)
    if site.get("cms") and CMS_CONFIG.exists():
        out[CMS_CONFIG] = replace_block(CMS_CONFIG.read_text(encoding="utf-8"), cms_block(site), "static/admin/config.yml")
    return out


# --------------------------------------------------------------------------
# validate


def check_repo(site: dict) -> list[str]:
    """Problems found by comparing site.yaml with the repository."""
    p: list[str] = []
    listed = {s.get("path") for s in site.get("sections", []) if isinstance(s, dict)}
    folders = sorted(d.name for d in CONTENT.iterdir() if d.is_dir()) if CONTENT.is_dir() else []
    for f in folders:
        if f not in listed:
            p.append(
                f"content/{f}/ is not listed in site.yaml. Add it under 'sections' with its access and a reason."
            )
    for path in sorted(x for x in listed if isinstance(x, str)):
        if not (CONTENT / path).is_dir():
            p.append(f"site.yaml lists section '{path}', but content/{path}/ does not exist")
        elif not (CONTENT / path / "_index.md").is_file():
            p.append(f"content/{path}/_index.md is missing; every section needs a landing page")

    # site.yaml alone decides the address, the name and the cascade.
    hugo = HUGO_TOML.read_text(encoding="utf-8") if HUGO_TOML.exists() else ""
    head, _, tail = hugo.partition(END)
    for key in ("baseURL", "title", "cascade", "disableKinds"):
        if re.search(rf"(?m)^\s*{key}\s*=", tail):
            p.append(f"hugo.toml sets '{key}' outside the generated block; site.yaml decides it")
    if re.search(r"(?m)^\s*\[\[?cascade", hugo):
        p.append("hugo.toml has a [cascade] table; the generated block holds the only cascade")
    # Every page could show a menu, so a menu may link to a section that
    # needs sign-in only at its landing page.
    for m in re.finditer(r'(?m)^\s*(?:pageRef|url)\s*=\s*"([^"]*)"', tail):
        parts = [x for x in m.group(1).split("#")[0].split("/") if x]
        if len(parts) > 1 and access_of(site, parts[0]) != "public" and any(
            sec.get("path") == parts[0] for sec in site.get("sections", [])
        ):
            p.append(
                f"hugo.toml's menu links to {m.group(1)}, inside a section that needs sign-in. "
                f"Link only to the section's landing page, /{parts[0]}/."
            )

    # Pages are Markdown and shortcodes. A page in a section that the
    # cascade hides may not undo the cascade from its own front matter, and
    # on a public site it carries no terms (term pages are disabled there).
    # The checks below read .md files only, so content/ holds .md pages and
    # the files of page bundles, and nothing that makes pages another way: no
    # other page format, and no content adapter, which can publish a page
    # under any section.
    for f in sorted(CONTENT.rglob("*")) if CONTENT.is_dir() else []:
        if not f.is_file():
            continue
        rel = f.relative_to(ROOT)
        if f.name.endswith(".gotmpl"):
            p.append(f"{rel} is a content adapter, which the checks cannot read. Write each page as a .md file.")
        elif f.suffix.lower() in PAGE_SUFFIXES and f.suffix != ".md":
            p.append(f"{rel} is a page format that the checks cannot read. Write it as a .md file.")
        elif f.suffix != ".md" and not in_bundle(f):
            p.append(f"{rel} is not in a page's folder. Move it beside the page that shows it.")

    mixed = is_mixed(site)
    guarded = set(hidden_paths(site))
    no_terms = set(full_hidden_paths(site))
    for f in sorted(CONTENT.rglob("*.md")) if CONTENT.is_dir() else []:
        rel = f.relative_to(ROOT)
        meta, body = _front(f.read_text(encoding="utf-8", errors="replace"))
        m = re.search(r"\{\{[<%]\s*(include|jupyter)\b", body)
        if m:
            p.append(f"{rel} uses the {m.group(1)} shortcode, which shows another file's content. Copy in only what the page's readers may see.")
        for pattern, what in (
            (r"(?i)<script\b", "a <script> element"),
            (r"(?i)<style\b", "a <style> element"),
            (r"(?i)<iframe\b", "an embedded page (<iframe>)"),
            (r"(?i)<[a-z][^>]*\sstyle\s*=", "a style= attribute"),
            (r"(?i)<[a-z][^>]*[\s/\"']on[a-z]+\s*=", "an on...= event attribute"),
        ):
            if re.search(pattern, body):
                p.append(f"{rel} contains {what}; pages are plain Markdown and the theme's shortcodes")
        # A browser decodes entities and drops spaces and control characters in
        # an address's scheme, so the address check reads the page that way.
        if re.search(r"(?i)(?:java|vb)script:", re.sub(r"[\x00-\x20]", "", html.unescape(body))):
            p.append(f"{rel} contains a javascript: or vbscript: address; pages are plain Markdown and the theme's shortcodes")
        parts = f.relative_to(CONTENT).parts
        if mixed and len(parts) > 1 and parts[0] in guarded:
            for key in ("tags", "categories"):
                if meta.get(key) and parts[0] in no_terms:
                    p.append(f"{rel} needs sign-in and carries {key}. Remove them.")
            for key in ("build", "sitemap", "excludeSearch", "noindex", "sidebar", "url", "aliases", "cascade"):
                if key in meta:
                    p.append(f"{rel} sets '{key}', which hugo.toml decides for a page that needs sign-in. Remove it.")

    p.extend(check_card_files(site))
    p.extend(check_shortcodes())
    p.extend(check_xml_files(ROOT, ["content", "static", "assets"]))
    p.extend(check_file_types(ROOT))

    cms = site.get("cms")
    admin = ROOT / "static" / "admin"
    if cms is True:
        if not CMS_CONFIG.is_file():
            p.append("cms is true, but static/admin/config.yml is missing")
        else:
            p.extend(check_cms(site))
    elif cms is False and admin.exists():
        p.append("cms is false, but static/admin/ exists. Remove it, or set cms: true.")

    for f in sorted(ROOT.rglob("*")):
        rel = f.relative_to(ROOT)
        if not rel.parts or not (rel.parts[0] in {"layouts", "content", "static", "assets"} or str(rel) == "hugo.toml"):
            continue
        if f.is_file() and f.suffix in {".html", ".md", ".js", ".css", ".toml", ".yml", ".yaml"}:
            if rel.parts[:2] == ("static", "admin") and f.name.startswith("decap-cms"):
                continue
            body = f.read_text(encoding="utf-8", errors="replace")
            for m in re.finditer(r"""(?:src|href)\s*=\s*["']?(https?:)?//(?!localhost)([^/"' >]+)[^"' >]*\.(?:js|mjs|css)\b""", body):
                p.append(f"{rel}: loads a script or style sheet from {m.group(2)}; vendor it instead")
            if re.search(r"\b(?:resources\.GetRemote|getJSON|getCSV)\b", body) and rel.parts[0] == "layouts":
                p.append(f"{rel}: fetches from the network at build time; vendor the file instead")
    return p


def in_bundle(f: Path) -> bool:
    """Whether a file is a page bundle's resource: beside a branch's
    _index.md, or anywhere below a leaf's index.md."""
    if (f.parent / "_index.md").is_file():
        return True
    d = f.parent
    while d != CONTENT and CONTENT in d.parents:
        if (d / "index.md").is_file():
            return True
        d = d.parent
    return False


def check_shortcodes() -> list[str]:
    """The site's own shortcodes may not show another page or file."""
    p: list[str] = []
    for d in ("_shortcodes", "shortcodes"):
        for f in sorted((ROOT / "layouts" / d).rglob("*")) if (ROOT / "layouts" / d).is_dir() else []:
            if f.is_file() and re.search(r"GetPage|RenderShortcodes|readFile|ReadFile", f.read_text(encoding="utf-8", errors="replace")):
                p.append(f"{f.relative_to(ROOT)} shows another page or file. Remove the shortcode.")
    return p


def card_page_file(path: str) -> Path | None:
    """The content file that a card page's address is built from."""
    parts = [x for x in path.strip("/").split("/") if x]
    base = CONTENT.joinpath(*parts) if parts else CONTENT
    candidates = [base / "_index.md", base / "index.md"]
    if parts:
        candidates.append(base.parent / (parts[-1] + ".md"))
    for f in candidates:
        if f.is_file():
            return f
    return None


def check_card_files(site: dict) -> list[str]:
    p: list[str] = []
    for c in site.get("card_pages") or []:
        if card_page_file(c["path"]) is None:
            p.append(f"site.yaml: card page {c['path']} is not a page in content/. Choose an existing page.")
    return p


def link_warnings(site: dict) -> list[str]:
    """Links from an emergency page to a protected section's landing page.
    The leak check refuses anything below the landing page; the landing
    page itself is allowed, because the navigation bar links to it from
    every page, but a card that follows a link in the text is asked to sign
    in, so the author hears about it."""
    out: list[str] = []
    protected = paths_with(site, "protected") + paths_with(site, "signed_in")
    if not protected:
        return out
    link = re.compile(
        r"""(?:\]\(\s*<?|\b(?:rel)?ref\s+"|href\s*=\s*["'])/?(""" + "|".join(map(re.escape, protected)) + r""")(?:/|\)|"|'|\s|#|$)"""
    )
    for path in paths_with(site, "emergency"):
        for f in sorted((CONTENT / path).rglob("*.md")):
            _, body = _front(f.read_text(encoding="utf-8", errors="replace"))
            for m in link.finditer(body):
                out.append(
                    f"{f.relative_to(ROOT)} links to /{m.group(1)}/, where a person with a card is asked to sign in. "
                    "Link only to pages that a card can open."
                )
                break
    return out


def check_cms(site: dict) -> list[str]:
    p: list[str] = []
    try:
        cfg = yaml.safe_load(CMS_CONFIG.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        return [f"static/admin/config.yml is not valid YAML: {e}"]
    if not isinstance(cfg, dict):
        return ["static/admin/config.yml must be a mapping"]
    backend = cfg.get("backend") or {}
    if backend.get("repo") != site.get("repo"):
        p.append("static/admin/config.yml names a different repository from site.yaml (run: make access)")
    folders = []
    for c in cfg.get("collections") or []:
        if isinstance(c, dict) and isinstance(c.get("folder"), str):
            folders.append(c["folder"].strip("/"))
    for s in site.get("sections", []):
        if isinstance(s, dict) and isinstance(s.get("path"), str):
            if f"content/{s['path']}" not in folders:
                p.append(
                    f"static/admin/config.yml has no collection for content/{s['path']}; "
                    "copy an existing collection and change its name, label and folder"
                )
    if is_mixed(site):
        for c in cfg.get("collections") or []:
            if not isinstance(c, dict):
                continue
            folder = str(c.get("folder", "")).strip("/")
            if any(folder == f"content/{x}" for x in full_hidden_paths(site)):
                names = {f.get("name") for f in c.get("fields") or [] if isinstance(f, dict)}
                if names & {"tags", "categories"}:
                    p.append(f"static/admin/config.yml offers tags for {folder}, which needs sign-in. Remove the field.")
    return p


def cmd_validate() -> int:
    site = load_site()
    problems = check_site(site)
    if not problems:
        problems = check_repo(site)
        try:
            for path, want in generated_files(site).items():
                if not path.exists() or path.read_text(encoding="utf-8") != want:
                    problems.append(f"{path.relative_to(ROOT)} is out of date with site.yaml (run: make access)")
        except Problems as e:
            problems.extend(e.problems)
        if not problems:
            problems = check_brand_repo(site)
    if problems:
        print("site.yaml and the repository do not agree:", file=sys.stderr)
        for x in problems:
            print(f"  - {x}", file=sys.stderr)
        return 1
    warnings = link_warnings(site)
    if warnings:
        print("Warning:", file=sys.stderr)
        for x in warnings:
            print(f"  - {x}", file=sys.stderr)
    print(f"site.yaml is valid: {site['title']} at {site_url(site)} ({describe(site)}).")
    return 0


def cmd_access(check: bool) -> int:
    site = load_site()
    problems = check_site(site)
    if problems:
        for x in problems:
            print(f"  - {x}", file=sys.stderr)
        return 1
    stale = []
    for path, want in generated_files(site).items():
        have = path.read_text(encoding="utf-8") if path.exists() else None
        if have != want:
            stale.append(path)
            if not check:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(want, encoding="utf-8")
    for path in stale:
        verb = "is out of date" if check else "was rewritten"
        print(f"{path.relative_to(ROOT)} {verb}.", file=sys.stderr if check else sys.stdout)
    return 1 if (check and stale) else 0


# --------------------------------------------------------------------------
# Leak check


TEXT_SUFFIXES = {".html", ".xml", ".json", ".txt", ".js", ".webmanifest", ".css"}
FRONT_RE = re.compile(r"\A(?:---\s*\n(.*?)\n---|\+\+\+\s*\n(.*?)\n\+\+\+)\s*\n?", re.S)
WORD_RE = re.compile(r"^[A-Za-z][A-Za-z'’-]*[A-Za-z]$|^[A-Za-z]$|^\d+$")


def _front(text: str) -> tuple[dict, str]:
    m = FRONT_RE.match(text)
    if not m:
        return {}, text
    body = text[m.end():]
    if m.group(1) is not None:
        try:
            meta = yaml.safe_load(m.group(1)) or {}
        except yaml.YAMLError:
            meta = {}
    else:
        meta = {}
        for line in m.group(2).splitlines():
            mm = re.match(r'^\s*title\s*=\s*"(.*)"\s*$', line)
            if mm:
                meta["title"] = mm.group(1)
    return (meta if isinstance(meta, dict) else {}), body


def _phrases(body: str, want: int = 3, run: int = 7) -> list[str]:
    """Runs of plain words from the page's prose. Markdown emphasis, links and
    shortcodes break a run, so each phrase is text that the rendered page
    shows exactly as written."""
    body = re.sub(r"\{\{[<%].*?[>%]\}\}", "\n", body, flags=re.S)
    body = re.sub(r"```.*?```", "\n", body, flags=re.S)
    out: list[str] = []
    for line in body.splitlines():
        line = re.sub(r"^\s*(?:#+|>+|[-*+]|\d+\.)\s+", "", line)
        current: list[str] = []

        def flush() -> None:
            if len(current) >= run:
                out.append(" ".join(current))
            current.clear()

        for tok in line.split():
            core = tok.rstrip(",.;:!?")
            if WORD_RE.match(core):
                current.append(core)
                if core != tok:
                    flush()
            else:
                flush()
        flush()
        if len(out) >= want:
            break
    return out[:want]


def _normalise(s: str) -> str:
    s = s.replace("\\u003c", "<").replace("\\u003e", ">").replace("\\u0026", "&").replace("\\/", "/")
    s = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    s = s.replace("’", "'").replace("\\n", " ")
    return re.sub(r"\s+", " ", s).lower()


def is_shared(url: str) -> bool:
    """Whether an address is one of SHARED_FILES."""
    return any(url.startswith(x[:-1]) if x.endswith("*") else url == x for x in SHARED_FILES)


def file_rank(site: dict, rel: str) -> int | None:
    """How few people may read a built file, as in RANK; None for the
    content editor, which holds no page's content."""
    top = rel.split("/", 1)[0]
    if top == "admin":
        return None
    if any(s.get("path") == top for s in site.get("sections", [])):
        return RANK[access_of(site, top)]
    if paths_with(site, "emergency"):
        if site["access"] == "protected" and is_shared("/" + rel):
            return RANK["emergency"]
        # A custom 404 layout could show any page, so it is checked as if a
        # card could read it.
        if rel == "404.html":
            return min(RANK[site["access"]], RANK["emergency"])
    return RANK[site["access"]]


def gated_pages(site: dict) -> list[dict]:
    """Every content file that some of the site's readers may not read, with
    its rank and what the leak check looks for."""
    pages = []
    for f in sorted(CONTENT.rglob("*.md")) if CONTENT.is_dir() else []:
        rel = f.relative_to(CONTENT)
        rank = RANK[access_of(site, rel.parts[0]) if len(rel.parts) > 1 else site["access"]]
        if rank == 0:
            continue
        meta, body = _front(f.read_text(encoding="utf-8", errors="replace"))
        parts = list(rel.parts)
        if parts[-1] in ("index.md", "_index.md"):
            parts = parts[:-1]
        else:
            parts[-1] = parts[-1][:-3]
        slug_url = "/" + "/".join(parts) + "/" if parts else "/"
        url = meta.get("url") if isinstance(meta.get("url"), str) else slug_url
        pages.append(
            {
                "file": str(rel),
                "rank": rank,
                # A section's landing page, and the home page, are the door
                # to what lies behind them: their address and title may
                # appear to wider readers. Nothing below them may.
                "root": f.name == "_index.md" and len(rel.parts) <= 2,
                "url": url if url.endswith("/") else url + "/",
                "title": str(meta.get("title") or "").strip(),
                "phrases": _phrases(body),
            }
        )
    return pages


LOAD_RE = re.compile(r"<(?:img|script|source|audio|video|track|link)\b[^>]*>", re.I)
LOAD_RELS = {"stylesheet", "icon", "shortcut", "apple-touch-icon", "manifest", "preload", "modulepreload"}
HREF_RE = re.compile(r"""<a\b[^>]*?\shref\s*=\s*["']([^"']*)["']""", re.I)


def loaded(tag: str) -> str | None:
    """The address that an element makes the browser load: a src, or the
    href of a link that loads a style sheet, an icon, the manifest or a
    preloaded file. Links to other pages are not loads."""
    attrs = dict((k.lower(), v) for k, v in re.findall(r"""\s([a-zA-Z-]+)\s*=\s*["']([^"']*)["']""", tag))
    if tag[1:5].lower() == "link":
        if not set(attrs.get("rel", "").lower().split()) & LOAD_RELS:
            return None
        return attrs.get("href")
    return attrs.get("src")


def resolve(site: dict, rel: str, url: str | None) -> str | None:
    """The path on this site that a link or load in the built file rel
    reaches, with relative links resolved from the file's own address; None
    for another site, a fragment or a scheme such as mailto."""
    if not url:
        return None
    # Browsers read a backslash as a slash, and decode %xx in a path.
    parts = urllib.parse.urlsplit(html.unescape(url).strip().replace("\\", "/"))
    if parts.scheme or parts.netloc:
        if parts.scheme not in ("http", "https", "") or parts.netloc.lower() != f"{site['host']}.{site['domain']}":
            return None
    elif not parts.path:
        return None
    base = "/" + (rel[: -len("index.html")] if rel.endswith("index.html") else rel)
    return urllib.parse.unquote(urllib.parse.urljoin(base, parts.path or "/"))


def path_rank(site: dict, path: str) -> int | None:
    rel = path.lstrip("/")
    return file_rank(site, rel + "index.html" if rel == "" or rel.endswith("/") else rel)


# What each check prints: the problem, then the fix.
LEAK_TEXT = {
    0: (
        "These files show pages that need sign-in to anyone:",
        "Remove the link or text, or link only to the section's landing page, such as /{door}/.",
    ),
    1: (
        "These files show User-only pages to break-glass cards:",
        "Remove the link or text, or link only to the section's landing page, such as /{door}/.",
    ),
    2: (
        "These files show signed_in pages to readers who have not signed in, such as the organisation's network:",
        "Remove the link or text, or link only to the section's landing page, such as /{door}/.",
    ),
    "loads": (
        "These pages load files that some of their readers cannot open:",
        "Move each image or file beside the page that shows it.",
    ),
    "images": (
        "These User-only pages show images from static/images/ instead of their own folder:",
        "Move each image beside the page that shows it.",
    ),
}


# The scripts a built page may load: the theme's and the template's own,
# exactly as Hugo emits them, with Hugo's fingerprint where it adds one.
# The content editor's pages under /admin/ load its files as well.
SCRIPT_FILES = (
    re.compile(r"/js/main-head\.min\.[0-9a-f]{32,64}\.js"),
    re.compile(r"/js/main\.min\.[0-9a-f]{32,64}\.js"),
    re.compile(r"/js/flexsearch\.bundle\.min\.[0-9a-f]{32,64}\.js"),
    re.compile(r"/js/handbook\.min\.[0-9a-f]{32,64}\.js"),
    re.compile(r"/en\.search\.min\.[0-9a-f]{32,64}\.js"),
    re.compile(r"/en\.search-dialog\.min\.[0-9a-f]{32,64}\.js"),
    # This site's own script, assets/js/club.js.
    re.compile(r"/js/club\.min\.[0-9a-f]{32,64}\.js"),
)
ADMIN_SCRIPT_FILES = ("/admin/decap-cms.js", "/admin/hextra-shortcodes.js", "/admin/preview-template.js", "/admin/preview.js")
# Attributes that hold an address, and the addresses that run script.
URL_ATTRS = {
    "href", "src", "action", "formaction", "xlink:href", "data", "poster", "background",
    "ping", "cite", "lowsrc", "dynsrc", "manifest", "codebase", "longdesc", "usemap", "icon",
    "to", "from", "values", "by",
}
SCRIPT_URL_RE = re.compile(r"^(?:javascript:|vbscript:|data:text/html|data:image/svg\+xml|data:application/xhtml)", re.I)
# The built files the checks read: every text file a browser may open.
SCANNED_SUFFIXES = {".html", ".htm", ".xhtml", ".xml", ".svg", ".json"}


class _ScriptFinder(html.parser.HTMLParser):
    """Collects every script, event attribute and script address in a file.

    Nothing is treated as inert: a <template>, <noscript> or comment does
    not hide what follows from the check."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.found: list[str] = []
        self.in_script = False
        self.script_text = ""

    def handle_starttag(self, tag: str, attrs: list) -> None:
        names = {n.lower(): (v or "") for n, v in attrs}
        for name, value in attrs:
            name = name.lower()
            value = value or ""
            if name.startswith("on"):
                self.found.append(f"an {name}= attribute on <{tag}>")
            elif name == "srcdoc":
                self.found.append(f"an embedded page (srcdoc=) on <{tag}>")
            elif name in URL_ATTRS and value:
                # Browsers ignore control characters and spaces in a scheme.
                v = re.sub(r"[\x00-\x20]", "", value)
                if SCRIPT_URL_RE.match(v) or (name in ("values",) and re.search(r"(?i)javascript:|vbscript:", v)):
                    self.found.append(f"a script address in {name}= on <{tag}>: {value[:60]!r}")
        if tag in ("set", "animate", "animatemotion", "animatetransform") and names.get("attributename", "").lower() in ("href", "xlink:href"):
            self.found.append(f"an animated link address on <{tag}>")
        if tag == "script":
            src = names.get("src")
            if src:
                self.found.append(f"script:{src}")
            else:
                self.in_script, self.script_text = True, ""

    def handle_startendtag(self, tag: str, attrs: list) -> None:
        self.handle_starttag(tag, attrs)
        if tag == "script" and self.in_script:
            self.handle_endtag(tag)

    def handle_data(self, data: str) -> None:
        if self.in_script:
            self.script_text += data

    def handle_endtag(self, tag: str) -> None:
        if tag == "script" and self.in_script:
            self.in_script = False
            if not re.fullmatch(r"\s*", self.script_text):
                self.found.append(f"an inline <script>: {self.script_text.strip()[:60]!r}")
            else:
                self.found.append("an inline <script>")


def _script_allowed(src: str, admin: bool) -> bool:
    """Whether src is exactly one of the theme's script files, on this site."""
    if re.search(r"[\x00-\x20\\]", src):
        return False
    parts = urllib.parse.urlsplit(src)
    if parts.scheme or parts.netloc or parts.query or parts.fragment:
        return False
    path = urllib.parse.unquote(parts.path)
    if ".." in path.split("/") or posixpath.normpath(path) != path:
        return False
    if any(r.fullmatch(path) for r in SCRIPT_FILES):
        return True
    return admin and path in ADMIN_SCRIPT_FILES


def _scan_markup(text: str, rel: str, admin: bool) -> list[str]:
    finder = _ScriptFinder()
    finder.feed(text)
    finder.close()
    p = []
    for x in finder.found:
        if x.startswith("script:"):
            if not _script_allowed(x[len("script:"):], admin):
                p.append(f"{rel} loads a script that is not one of the theme's: {x[len('script:'):]}")
        else:
            p.append(f"{rel} contains {x}")
    return p


SCRIPT_TAG_RE = re.compile(r"(?is)<script\b((?:[^>\"']|\"[^\"]*\"|'[^']*')*)>")
ATTR_RE = re.compile(r"""(?is)([^\s"'>/=]+)(?:\s*=\s*("[^"]*"|'[^']*'|[^\s"'>]+))?""")


def _text_pass(text: str, rel: str, admin: bool) -> list[str]:
    """The same checks on the file as plain text, so that no difference
    between this parser and a browser's (CDATA, foreign content, a repeated
    attribute) can hide a script."""
    p = []
    for m in SCRIPT_TAG_RE.finditer(text):
        attrs = [(n.lower(), (v or "").strip("\"'")) for n, v in ATTR_RE.findall(m.group(1))]
        names = [n for n, _ in attrs]
        srcs = [v for n, v in attrs if n == "src"]
        if len(names) != len(set(names)):
            p.append(f"{rel} contains a <script> with a repeated attribute")
        elif len(srcs) != 1:
            p.append(f"{rel} contains an inline <script>")
        elif not _script_allowed(html.unescape(srcs[0]), admin):
            p.append(f"{rel} loads a script that is not one of the theme's: {srcs[0]}")
    # Every tag, as plain text from < to the next > (read both with and
    # without regard to quotes); a browser reads an event attribute or an
    # address only inside one.
    tags = [m.group(0) for m in re.finditer(r"(?is)<[a-z!/][^<>]*>?", text)]
    tags += [m.group(0) for m in re.finditer(r"""(?is)<[a-z!/](?:[^<>"']|"[^"]*"|'[^']*')*>?""", text)]
    for tag in dict.fromkeys(tags):
        flat = re.sub(r"[\x00-\x20]", "", html.unescape(tag))
        for pattern, what in (
            (r"(?i)[\s/\"']on[a-z]+\s*=", "an on...= event attribute"),
            (r"(?i)^<base\b", "a <base> element"),
            (r"(?i)^<!\[CDATA\[", "a CDATA section"),
            (r"(?i)[\s/\"']srcdoc\s*=", "an embedded page (srcdoc=)"),
        ):
            if re.search(pattern, tag):
                p.append(f"{rel} contains {what}")
        if re.search(r"(?i)(?:java|vb)script:", flat):
            p.append(f"{rel} contains a javascript: or vbscript: address")
    for m in re.finditer(r"(?is)<(svg|math)\b.*?(?:</\1\s*>|$)", text):
        if re.search(r"(?i)<style\b", m.group(0)):
            p.append(f"{rel} contains a <style> inside <{m.group(1).lower()}>")
            break
    return list(dict.fromkeys(p))


def _json_strings(value) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [s for v in value for s in _json_strings(v)]
    if isinstance(value, dict):
        return [s for k, v in value.items() for s in _json_strings(k) + _json_strings(v)]
    return []


def check_scripts(build: Path) -> list[str]:
    """Every script in the built site is one of the theme's own files.

    Raw HTML is off, so page content cannot add a script, an event attribute
    or a javascript: address. This proves it on the built site, whatever the
    shortcodes and Hugo do with what an editor writes (CRM-013). It reads
    every HTML, XML, SVG and JSON file: an XML file's escaped HTML (a feed's
    descriptions) and a JSON file's strings (the search index) are read as
    HTML too."""
    p: list[str] = []
    for f in sorted(build.rglob("*")):
        if not f.is_file() or f.suffix.lower() not in SCANNED_SUFFIXES:
            continue
        rel = f.relative_to(build).as_posix()
        admin = rel.startswith("admin/")
        raw = f.read_text(encoding="utf-8", errors="replace")
        texts = [raw]
        if f.suffix.lower() == ".xml":
            texts.append(html.unescape(raw))
        elif f.suffix.lower() == ".json":
            try:
                texts = _json_strings(json.loads(raw)) or [raw]
            except ValueError:
                texts = [raw]
        found: list[str] = []
        for t in texts:
            for x in _scan_markup(t, rel, admin) + _text_pass(t, rel, admin):
                if x not in found:
                    found.append(x)
        p.extend(found)
    return p


# --------------------------------------------------------------------------
# SVG and other XML files
#
# A browser opens an SVG, XML or XHTML file as a document in the site's own
# origin, and runs script in it, whatever raw HTML is set to in Hugo. Editors
# can put such a file in static/ or beside a page, and Hugo publishes it as
# it stands. Each one is therefore read with a namespace-aware XML parser,
# both in the repository (validate) and in the built site (leaks), and
# refused if it could run script or load another document.

XML_SUFFIXES = {".svg", ".xml", ".xhtml", ".xht", ".svgz"}
# Elements that run script or show another document, by local name, in any
# namespace or prefix.
XML_BANNED_ELEMENTS = {
    "script", "foreignobject", "iframe", "embed", "object", "frame", "frameset",
    "handler", "listener", "applet", "base", "meta",
}
XML_ANIMATIONS = {"animate", "set", "animatemotion", "animatetransform", "animatecolor"}
XML_SCRIPT_URL_RE = re.compile(r"^(?:javascript|vbscript|data):", re.I)


def _xml_local(name: str) -> str:
    """The local part of a name that expat gives as 'namespace local'."""
    return name.rsplit(" ", 1)[-1].rsplit(":", 1)[-1].lower()


def check_xml_text(data: bytes, rel: str) -> list[str]:
    """Why an SVG or XML file could run script or load another document."""
    import xml.parsers.expat

    p: list[str] = []
    if rel.lower().endswith(".svgz"):
        return [f"{rel} is a compressed SVG, which the checks cannot read. Save it as a plain .svg."]

    def refuse(what: str) -> None:
        if what not in p:
            p.append(what)

    parser = xml.parsers.expat.ParserCreate(namespace_separator=" ")
    # Never fetch or expand anything from outside the file.
    parser.SetParamEntityParsing(xml.parsers.expat.XML_PARAM_ENTITY_PARSING_NEVER)

    def doctype(*_a) -> None:
        refuse(f"{rel} declares a DOCTYPE, which can define entities. Remove it.")

    def entity(*_a) -> None:
        refuse(f"{rel} declares an ENTITY. Remove it.")

    def pi(target: str, _data: str) -> None:
        if target.lower() != "xml":
            refuse(f"{rel} carries a processing instruction (<?{target} ?>), which can load a style sheet that runs script. Remove it.")

    def start(name: str, attrs: dict) -> None:
        local = _xml_local(name)
        if local in XML_BANNED_ELEMENTS:
            refuse(f"{rel} contains a <{local}> element, which can run script or show another document. Remove it.")
        values = {_xml_local(k): v for k, v in attrs.items()}
        for k, v in attrs.items():
            lk = _xml_local(k)
            if lk.startswith("on"):
                refuse(f"{rel} carries an event attribute ({lk}=). Remove it.")
            flat = re.sub(r"[\x00-\x20]", "", v)
            if local == "image" and lk == "href" and re.match(r"(?i)^data:image/(?:png|jpe?g|gif|webp)[;,]", flat):
                continue
            if XML_SCRIPT_URL_RE.match(flat) and (lk in ("href", "src", "action", "formaction", "to", "from", "values", "by") or local in XML_ANIMATIONS):
                refuse(f"{rel} carries a {flat.split(':', 1)[0].lower()}: address in {lk}=. Remove it.")
            elif re.search(r"(?i)(?:java|vb)script:", flat):
                refuse(f"{rel} carries a javascript: address in {lk}=. Remove it.")
        if local in XML_ANIMATIONS and values.get("attributename", "").rsplit(":", 1)[-1].lower() == "href":
            refuse(f"{rel} animates a link's address (<{local} attributeName=href>). Remove it.")
        if local in XML_ANIMATIONS and values.get("attributename", "").rsplit(":", 1)[-1].lower().startswith("on"):
            refuse(f"{rel} animates an event attribute (<{local} attributeName=on...>). Remove it.")
        if local == "use":
            href = values.get("href", "").strip()
            if href and not href.startswith("#"):
                refuse(f"{rel} has a <use> that loads another file ({href[:40]}). Point it at an element in the same file (#id).")

    parser.StartDoctypeDeclHandler = doctype
    parser.EntityDeclHandler = entity
    parser.UnparsedEntityDeclHandler = entity
    parser.ProcessingInstructionHandler = pi
    parser.StartElementHandler = start
    try:
        parser.Parse(data, True)
    except xml.parsers.expat.ExpatError as e:
        refuse(f"{rel} is not well-formed XML ({e}), so the checks cannot read it. Save it again from the drawing program.")
    return p


# What an author may add under content/ and static/: Markdown, the site's
# data and config formats, images, PDFs and fonts. Anything else could be
# served as a type that a browser runs (Caddy serves .xsd and .rng as XML
# and .xhtm as XHTML, for example), so the checks refuse it. The content
# editor's own files under static/admin/ are the template's.
ALLOWED_SUFFIXES = {
    ".md", ".yaml", ".yml", ".toml", ".json", ".csv", ".txt", ".webmanifest",
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".ico", ".svg",
    ".pdf", ".woff", ".woff2",
}
# Files the browser reads as HTML, which the script check reads instead.
HTML_SUFFIXES = {".html", ".htm"}


def _looks_like_markup(data: bytes) -> bool:
    """Whether a file's first non-space bytes, after an optional byte-order
    mark, are <, so that a browser or a server's type sniffing could read
    it as XML or HTML whatever its extension."""
    for bom in (b"\xef\xbb\xbf", b"\xff\xfe", b"\xfe\xff"):
        if data.startswith(bom):
            data = data[len(bom):]
            break
    if data[:2] in (b"<\x00", b"\x00<"):
        return True
    return data.lstrip(b" \t\r\n\f\x00").startswith(b"<")


def check_xml_files(root: Path, dirs: list[str] | None = None) -> list[str]:
    """Every SVG and XML file under root (or under root's dirs), and every
    other file that starts with <, except HTML, which the script check
    reads, and Markdown, which Hugo renders rather than serves."""
    p: list[str] = []
    bases = [root / d for d in dirs] if dirs else [root]
    for base in bases:
        for f in sorted(base.rglob("*")) if base.is_dir() else []:
            if not f.is_file():
                continue
            suffix = f.suffix.lower()
            if suffix in HTML_SUFFIXES or suffix == ".md":
                continue
            data = f.read_bytes()
            if suffix in XML_SUFFIXES or _looks_like_markup(data):
                p.extend(check_xml_text(data, f.relative_to(root).as_posix()))
    return p


def check_file_types(root: Path) -> list[str]:
    """Files in content/ and static/ must be of a type on ALLOWED_SUFFIXES."""
    p: list[str] = []
    for d in ("content", "static"):
        base = root / d
        for f in sorted(base.rglob("*")) if base.is_dir() else []:
            rel = f.relative_to(root)
            if not f.is_file() or rel.parts[:2] == ("static", "admin"):
                continue
            if f.suffix.lower() not in ALLOWED_SUFFIXES:
                kind = f"a {f.suffix} file" if f.suffix else "a file with no extension"
                p.append(
                    f"{rel.as_posix()} is {kind}, which the site does not publish. Pages are Markdown; "
                    "images (PNG, JPEG, GIF, WebP, AVIF, ICO, SVG), PDFs, fonts and data files are allowed."
                )
    return p


def cmd_leaks(build: Path) -> int:
    site = load_site()
    if check_site(site):
        print("site.leaks: site.yaml is not valid; run make check first", file=sys.stderr)
        return 1
    if not build.is_dir() or not (build / "index.html").is_file():
        print(f"site.leaks: {build} does not look like a built site (no index.html)", file=sys.stderr)
        return 1
    xml_problems = check_xml_files(build)
    if xml_problems:
        print("The built site has SVG, XML or other markup files that could run script:", file=sys.stderr)
        for x in xml_problems:
            print(f"  - {x}", file=sys.stderr)
        return 1
    scripts = check_scripts(build)
    if scripts:
        print("The built site carries script that is not the theme's own:", file=sys.stderr)
        for x in scripts:
            print(f"  - {x}", file=sys.stderr)
        print("Pages are plain Markdown and the theme's shortcodes, and raw HTML is off. Remove the script from the page or layout that shows it.", file=sys.stderr)
        return 1
    # On a protected site with emergency sections, User-only pages are read
    # too, for images taken from static/images/.
    shared_images = site["access"] == "protected" and bool(paths_with(site, "emergency"))
    # Pages in signed_in sections must also be absent from what the User
    # role alone (the organisation's network) can fetch.
    person_only = bool(paths_with(site, "signed_in"))
    files: dict[int, list] = {0: [], 1: [], 2: [], 3: []}
    for f in sorted(build.rglob("*")):
        if not f.is_file() or f.suffix not in TEXT_SUFFIXES:
            continue
        rel = f.relative_to(build).as_posix()
        rank = file_rank(site, rel)
        if rank in (0, 1) or (rank == 2 and (person_only or (shared_images and rel.endswith(".html")))):
            raw = f.read_text(encoding="utf-8", errors="replace")
            files[rank].append((rel, raw, _normalise(raw)))
    if not files[0] and not files[1] and not person_only:
        print("Leak check: every page needs the site's User role, so no page can leak.")
        return 0
    pages = gated_pages(site)
    if not any(files[r] for p in pages for r in range(p["rank"])):
        print("Leak check: every page is public, so no page can leak.")
        return 0
    doors = {"/"} | {
        x for s in site.get("sections", []) if s.get("access") != "public" for x in (f"/{s['path']}/", f"/{s['path']}")
    }

    out: dict = {0: [], 1: [], 2: [], "loads": [], "images": []}
    for page in pages:
        needles = []
        if not page["root"]:
            needles.append(("address", page["url"], False))
            t = page["title"]
            if len(t) >= 12 or len(t.split()) >= 3:
                needles.append(("title", t, True))
        for ph in page["phrases"]:
            needles.append(("text", ph, True))
        for rank in range(page["rank"]):
            for kind, needle, textual in needles:
                n = _normalise(needle) if textual else needle
                if n in doors:
                    continue
                for rel, raw, norm in files[rank]:
                    if textual:
                        hit = n in norm
                    else:
                        # An address must appear as a link target or a JSON
                        # key, not as part of a longer word.
                        hit = re.search(r"""(?:["'/(=]|https?://[^/"'\s]+)""" + re.escape(n), raw) is not None
                    if hit:
                        out[rank].append(f"{rel} shows the {kind} of {page['file']}: {needle!r}")
                        break
    for rank in (0, 1, 2):
        for rel, raw, _ in files[rank]:
            if not rel.endswith(".html"):
                continue
            # A link, relative ones resolved, may reach a page that needs
            # more than the file's readers have only at a section's door.
            if rank < 3:
                for href in HREF_RE.findall(raw):
                    path = resolve(site, rel, href)
                    if path and path not in doors and (path_rank(site, path) or 0) > rank:
                        out[rank].append(f"{rel} links to {path}")
                        break
            # A page may load only files that all of its readers can open.
            for tag in LOAD_RE.findall(raw):
                path = resolve(site, rel, loaded(tag))
                if not path or path.endswith("/"):
                    continue
                if (path_rank(site, path) or 0) > rank:
                    out["loads"].append(f"{rel} loads {path}")
                    break
                if rank == 2 and shared_images and path.startswith("/images/") and not is_shared(path):
                    out["images"].append(f"{rel} loads {path}")
                    break
    if any(out.values()):
        for key in (0, 1, 2, "loads", "images"):
            if out[key]:
                head, fix = LEAK_TEXT[key]
                print(head, file=sys.stderr)
                for x in out[key]:
                    print(f"  - {x}", file=sys.stderr)
                wider = [s["path"] for s in site["sections"] if key in (0, 1, 2) and RANK.get(s.get("access"), 0) > key]
                print(fix.format(door=(wider or ["staff"])[0]), file=sys.stderr)
        return 1
    checked = [p for p in pages if any(files[r] for r in range(p["rank"]))]
    print(
        f"Leak check: {len(checked)} pages that need sign-in are absent from the "
        f"{sum(len(v) for v in files.values())} files that wider readers can fetch."
    )
    return 0


# --------------------------------------------------------------------------
# Server snippet


def user_paths(site: dict) -> list[str]:
    """On a public site, the folders that need the User role: the protected
    sections, then /admin. The content editor's settings name every
    section, so /admin takes the User guard whenever any section needs
    sign-in. The gateway also needs every app to guard some path with the
    User role, so a public site whose only gated sections are emergency ones
    keeps that guard on /admin even without the content editor."""
    paths = paths_with(site, "protected")
    if hidden_paths(site) and (site["cms"] or not paths):
        paths = paths + ["admin"]
    return paths


def caddy_block(site: dict) -> str:
    slug, title = site["slug"], site["title"]
    root = f"/srv/www/{slug}"
    protected = paths_with(site, "protected")
    emergency = paths_with(site, "emergency")
    signed_in = paths_with(site, "signed_in")
    cards = site.get("card_pages") or []
    gated = site["access"] == "protected" or bool(hidden_paths(site))
    lines = [
        f"# {title} ({site['repo']}, publish_dir \"{slug}\"), built by the orchestrator.",
        "# Written by scripts/site.py snippet in that repo from its site.yaml; change",
        "# the site's access there and paste the new block, rather than editing here.",
    ]
    if site["access"] == "protected":
        if emergency:
            lines.append("# The whole site needs the site's User role, apart from these sections,")
            lines.append("# which Emergency access cards can also read:")
            for s in site["sections"]:
                if s["access"] == "emergency":
                    lines.append(f"#   /{s['path']}/: {s['reason']}")
            lines.append("# The theme's files that every page loads take the same guard.")
        else:
            lines.append("# The whole site needs the site's User role.")
    elif hidden_paths(site):
        if site["cms"]:
            admin = [
                "#   /admin/: the content editor, whose settings name "
                + ("every section" if emergency else "the protected sections")
            ]
        else:
            admin = ["#   /admin/: no editor; the gateway needs one User path"] if "admin" in user_paths(site) else []
        if protected or admin:
            lines.append("# Public, apart from these sections, which need the site's User role:")
            for s in site["sections"]:
                if s["access"] == "protected":
                    lines.append(f"#   /{s['path']}/: {s['reason']}")
            lines += admin
        if emergency:
            lines.append("# These sections need the User role or an Emergency access card:" if protected or admin
                         else "# Public, apart from these sections, which need the User role or an Emergency access card:")
            for s in site["sections"]:
                if s["access"] == "emergency":
                    lines.append(f"#   /{s['path']}/: {s['reason']}")
    else:
        lines.append("# The whole site is public.")
    if signed_in:
        lines.append("# These sections need a person who has signed in with the site's User role;")
        lines.append("# the organisation's network does not open them, even when the network holds the role:")
        for s in site["sections"]:
            if s["access"] == "signed_in":
                lines.append(f"#   /{s['path']}/: {s['reason']}")
        lines.append("# role_gate_person needs the gateway catalogue from vps-scaffold-auth 8292e55 or later.")
    if site["cms"]:
        lines.append("# Saving through the content editor at /admin needs the site's role in the")
        lines.append("# CMS app, which the cms-auth broker checks.")
    lines.append("# (Keep comments free of curly braces -- the render step counts braces.)")
    if gated:
        lines.append(f"# scaffold-app: {slug}")
        lines.append(f'# scaffold-app-label: "{title}"')
        if emergency:
            lines.append(f'# scaffold-roles: {CARD_ROLE} "{CARD_ROLE_LABEL}"')
            lines.append(f"# scaffold-card-roles: {CARD_ROLE}")
        if cards:
            lines.append("# scaffold-card-pages: " + " ".join(f'{c["path"]} "{c["label"]}"' for c in cards))
    else:
        why = "with the content editor's saves checked by the cms-auth broker" if site["cms"] else "with no content editor"
        lines.append(f"# scaffold-lint: public -- {title} is public in full, {why}")
    lines.append(f"{site['host']}.{{$DOMAIN}} {{")
    lines.append(f"\timport error_pages {root}")
    lines.append(f"\troot * {root}")
    if not gated:
        lines += ["\tfile_server", "}"]
        return "\n".join(lines) + "\n"

    def guarded(name: str, paths: list[str], role: str, gate: str = "role_gate") -> list[str]:
        return [
            "",
            f"\t@{name} path " + " ".join(paths),
            f"\thandle @{name} {{",
            f'\t\timport {gate} "{slug}" "{role}"',
            "\t\tfile_server",
            "\t}",
        ]

    def folders(paths: list[str]) -> list[str]:
        return [x for p in paths for x in (f"/{p}", f"/{p}/*")]

    if signed_in:
        lines += guarded("signedin", folders(signed_in), "user", "role_gate_person")
    if site["access"] == "public":
        users = user_paths(site)
        if users:
            lines += guarded("protected", folders(users), "user")
    if emergency:
        lines += guarded("emergency", folders(emergency), CARD_ROLE)
    if site["access"] == "protected":
        if emergency:
            lines += guarded("shared", list(SHARED_FILES), CARD_ROLE)
        lines += ["", "\thandle {", f'\t\timport role_gate "{slug}" "user"', "\t\tfile_server", "\t}"]
    else:
        reason = "public apart from the sections that need sign-in"
        if not emergency:
            reason = "public apart from its protected sections, which the build keeps out of public pages"
        lines += ["", "\thandle {", f"\t\t# scaffold-lint: open-path -- /*: {reason}", "\t\tfile_server", "\t}"]
    lines.append("}")
    return "\n".join(lines) + "\n"


def secret_env(site: dict) -> str:
    return re.sub(r"[^A-Z0-9]", "_", site["slug"].upper()) + "_WEBHOOK_SECRET"


def sites_yaml_entry(site: dict) -> str:
    return "\n".join(
        [
            f"  # {site['title']} at {site_url(site)} (access in the site's site.yaml).",
            f"  - slug: {site['slug']}",
            f"    repo: https://github.com/{site['repo']}.git",
            f"    branch: {site.get('branch', 'main')}",
            f"    publish_dir: {site['slug']}",
            "    hugo_env: production",
            "    auth:",
            "      token_env: SITES_GIT_TOKEN",
            "    webhook:",
            "      provider: github",
            f"      secret_env: {secret_env(site)}",
        ]
    ) + "\n"


def cmd_snippet() -> int:
    site = load_site()
    problems = check_site(site)
    if problems:
        for x in problems:
            print(f"  - {x}", file=sys.stderr)
        return 1
    slug, d = site["slug"], site["domain"]
    out = []
    out.append(f"What the server owner adds for {site['title']} ({site_url(site)})")
    out.append("=" * 72)
    out.append("")
    out.append("Run every command below from the root of the server repository.")
    out.append("")
    out.append("If the server has no apps/orchestrator/orchestrator.caddy yet, the site builder is")
    out.append("still switched off. Switch it on with this site, as apps/orchestrator/README.md")
    out.append("describes. The site block below imports error_pages, which that file defines,")
    out.append("and Caddy will not start without it.")
    out.append("")
    out.append("1. apps/orchestrator/sites.yaml, under 'sites:'")
    out.append("")
    out.append(sites_yaml_entry(site))
    out.append("   The auth block lets the site builder read a private repository with the")
    out.append("   server's SITES_GIT_TOKEN (apps/orchestrator/README.md says how to create and")
    out.append("   store it). If the repository is public, leave the auth block out.")
    out.append("")
    out.append(f"2. The webhook on github.com/{site['repo']}. This generates the secret, stores it")
    out.append("   encrypted for the site builder and registers the webhook (push events only),")
    out.append("   without showing the secret. It needs the GitHub CLI, signed in with admin")
    out.append("   access to the site's repository.")
    out.append("")
    out.append('   secret="$(openssl rand -hex 32)"')
    out.append(f"   printf '%s' \"$secret\" | bash scripts/set-app-secret.sh orchestrator {secret_env(site)}")
    out.append("   printf '%s' \"$secret\" | python3 -c 'import json, sys; print(json.dumps({\"name\": \"web\", "
               "\"active\": True, \"events\": [\"push\"], \"config\": {\"url\": "
               f"\"https://hooks.{d}/webhook/{slug}\", \"content_type\": \"json\", "
               "\"secret\": sys.stdin.read()}}))' \\")
    out.append(f"     | gh api repos/{site['repo']}/hooks --input - >/dev/null")
    out.append("   unset secret")
    out.append("")
    out.append("3. apps/orchestrator/orchestrator.caddy, a new site block at the end")
    out.append("")
    out.append(caddy_block(site))
    if site["cms"]:
        out.append("4. The content editor, in the cms-auth broker's settings and route:")
        out.append(f"   ALLOWED_REPOS    add {site['repo']}")
        out.append(f"   ALLOWED_ORIGINS  add {site_url(site).rstrip('/')}")
        out.append(f"   REPO_ROLES       add {site['repo']}={slug}")
        out.append("   apps/cms-auth/cms-auth.caddy, the scaffold-roles marker gains:")
        out.append(f'                    {slug} "{site["title"]} editor"')
        out.append(f"   and the cms-auth GitHub App is installed on {site['repo']}.")
        out.append("")
        n = 5
    else:
        n = 4
    paths = "apps/orchestrator secrets/apps/orchestrator .generated"
    if site["cms"]:
        paths += " apps/cms-auth"
    out.append(f"{n}. Re-render the routes, check that Caddy accepts them (Docker needed), and commit:")
    out.append("   bash scaffold/docker/render-caddy-routes.sh")
    out.append("   bash scaffold/scripts/server/check-caddy-adapt.sh")
    out.append(f"   git add {paths}")
    out.append("   Add docker-compose.yml too when this switches the site builder on, and any other")
    out.append("   settings file the steps above changed; git status lists them.")
    out.append(f"   Point DNS for {site['host']}.{d} at the server before the deploy.")
    out.append("")
    if paths_with(site, "signed_in"):
        out.append("   The site has signed_in sections, guarded by role_gate_person. The server's")
        out.append("   apps/auth/auth.caddy needs the gateway catalogue from vps-scaffold-auth 8292e55")
        out.append("   or later; with an older one, check-caddy-adapt.sh fails and Caddy would not start.")
        out.append("")
    gated = site["access"] == "protected" or is_mixed(site)
    emergency = paths_with(site, "emergency")
    if emergency:
        out.append("   Server CI flags the new card role, Emergency access. Approve it if its paths")
        out.append("   match the site block.")
        out.append("")
    out.append(f"{n + 1}. On the gateway's admin pages, once deployed:")
    if gated:
        if emergency:
            out.append(f"   - give the {site['title']} app's User role to the people who read the pages")
            out.append("     that need sign-in, emergency sections included;")
        else:
            out.append(f"   - give the {site['title']} app's User role to the people who read the protected pages;")
    if emergency:
        first = next(c for c in site["card_pages"] if access_of(site, c["path"].strip("/").split("/")[0]) == "emergency")
        out.append(f"   - on the app's page, create an Emergency access card for each place that keeps")
        out.append(f"     one, with the page {first['label']} ({first['path']});")
    elif site.get("card_pages"):
        first = site["card_pages"][0]
        out.append(f"   - on the app's page, create a User card for each place that keeps one, with the")
        out.append(f"     page {first['label']} ({first['path']});")
    if site["cms"]:
        out.append(f"   - give each editor the role '{site['title']} editor' in the CMS app.")
        if gated:
            out.append(f"     Editors also need the {site['title']} app's User role to open /admin.")
    print("\n".join(out))
    return 0


# --------------------------------------------------------------------------


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__, file=sys.stderr)
        return 2
    cmd, rest = argv[0], argv[1:]
    try:
        if cmd == "validate" and not rest:
            return cmd_validate()
        if cmd == "access" and rest in ([], ["--check"]):
            return cmd_access(rest == ["--check"])
        if cmd == "leaks" and len(rest) == 1:
            return cmd_leaks(Path(rest[0]))
        if cmd == "snippet" and not rest:
            return cmd_snippet()
        if cmd == "brand-modules" and not rest:
            site = load_site()
            problems = check_brand(site)
            if problems:
                raise Problems(problems)
            print(" ".join(dict.fromkeys([KIT_MODULE, brand_ref(site)["module"]])))
            return 0
    except Problems as e:
        for x in e.problems:
            print(f"  - {x}", file=sys.stderr)
        return 1
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
