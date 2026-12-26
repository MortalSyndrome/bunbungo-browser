"""Ad and tracker blocker for BunbunGo.

The blocker understands a practical subset of Adblock Plus filter syntax:

* host rules such as ``||ads.example.com^`` (matched with subdomains),
* optional path patterns (``||example.com^/ads/*``),
* generic URL patterns with ``*`` wildcards and ``^`` separators,
* exceptions (``@@||example.com^``) and basic options
  (``$script,third-party,domain=a.com|~b.com``),
* element hiding rules (``##.ad-box`` and ``example.com##.promo``).

Compiled rules are kept in memory in fast lookup tables so checking a request
is cheap: hostname rules use a hash lookup by suffix, and generic patterns are
pre-filtered with a literal needle before their regular expression runs.

The module also contains :class:`AdBlockerInterceptor`, a
``QWebEngineUrlRequestInterceptor`` that cancels matching requests inside
Qt WebEngine. Built-in rules live in ``assets/blocklist.txt``; extra lists can
be dropped into ``<config>/filters/*.txt``.
"""
import json
import os
import re
from urllib.parse import urlsplit

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtWebEngineCore import QWebEngineUrlRequestInterceptor

# Resource types printed by Chromium/Qt WebEngine mapped to filter-list names.
_RT_MAP = {
    "ResourceTypeMainFrame": "main_frame",
    "ResourceTypeSubFrame": "sub_frame",
    "ResourceTypeStylesheet": "stylesheet",
    "ResourceTypeScript": "script",
    "ResourceTypeImage": "image",
    "ResourceTypeFontResource": "font",
    "ResourceTypeSubResource": "other",
    "ResourceTypeObject": "object",
    "ResourceTypeMedia": "media",
    "ResourceTypeWorker": "worker",
    "ResourceTypeSharedWorker": "worker",
    "ResourceTypePrefetch": "other",
    "ResourceTypeFavicon": "favicon",
    "ResourceTypeXhr": "xhr",
    "ResourceTypePing": "ping",
    "ResourceTypeServiceWorker": "worker",
    "ResourceTypeCspReport": "other",
    "ResourceTypePluginResource": "object",
    "ResourceTypeNavigationPreloadMainFrame": "main_frame",
    "ResourceTypeNavigationPreloadSubFrame": "sub_frame",
    "ResourceTypeUnknown": "other",
    "ResourceTypeWebSocket": "websocket",
    "ResourceTypeJson": "xhr",
}

# ABP option names mapped to our canonical resource type names.
_TYPE_OPTIONS = {
    "script": "script",
    "image": "image",
    "stylesheet": "stylesheet",
    "css": "stylesheet",
    "subdocument": "sub_frame",
    "frame": "sub_frame",
    "xmlhttprequest": "xhr",
    "xhr": "xhr",
    "media": "media",
    "font": "font",
    "object": "object",
    "object-subrequest": "object",
    "ping": "ping",
    "beacon": "ping",
    "websocket": "websocket",
    "other": "other",
    "document": "document",
}

# Options we understand. Anything else makes the rule unsupported, which is
# safer than blocking too much.
_KNOWN_FLAGS = {
    "third-party",
    "3p",
    "~third-party",
    "~3p",
    "first-party",
    "1p",
    "~first-party",
    "~1p",
    "important",
    "match-case",
    "~match-case",
    "popup",
}

_NEEDLE_RE = re.compile(r"[a-z0-9%_-]{3,}")
_OPTION_TOKEN_RE = re.compile(r"^~?[A-Za-z][A-Za-z0-9_-]*(?:=.*)?$")
_UNSUPPORTED_COSMETIC = (":has-text", ":xpath", ":upward", ":remove", ":style", "+js(", ":matches-css")
_MAX_GENERIC_RULES = 6000
_MAX_COSMETIC_RULES = 1500


def resource_type_name(rt):
    """Map a QWebEngineUrlRequestInfo.ResourceType to a filter-list name."""
    return _RT_MAP.get(getattr(rt, "name", ""), "other")


def canonical_resource_type(value):
    """Normalise a resource type name passed from Python/tests."""
    if not value:
        return "other"
    value = str(value).lower()
    if value.startswith("resourcetype"):
        value = value[len("resourcetype") :]
    value = value.replace("_", "").replace("-", "")
    for enum_name, canonical in _RT_MAP.items():
        if enum_name[len("ResourceType") :].lower() == value:
            return canonical
    return _TYPE_OPTIONS.get(value, value if value in _TYPE_OPTIONS.values() else "other")


def host_variants(host):
    """Return ``host`` plus every parent suffix (``a.b.com`` → a.b.com, b.com, com)."""
    host = (host or "").lower().strip(".")
    if not host:
        return ()
    if _is_ip(host):
        return (host,)
    parts = host.split(".")
    return tuple(".".join(parts[i:]) for i in range(len(parts)))


def _is_ip(host):
    if ":" in host:
        return True
    parts = host.split(".")
    return len(parts) == 4 and all(p.isdigit() for p in parts)


def host_matches_domain(host, domain):
    host = (host or "").lower().strip(".")
    domain = (domain or "").lower().strip(".")
    if not host or not domain:
        return False
    return host == domain or host.endswith("." + domain)


def _site_of(host):
    host = (host or "").lower().strip(".")
    if not host or _is_ip(host):
        return host
    parts = host.split(".")
    if len(parts) <= 2:
        return host
    # Good enough for the vast majority of sites (co.uk style domains are
    # treated as different sites, which only makes third-party rules apply).
    return ".".join(parts[-2:])


def _abp_escape(pattern):
    out = []
    for ch in pattern:
        if ch == "*":
            out.append(".*")
        elif ch == "^":
            # ABP separator: anything that is not a letter, digit or _ - . %
            out.append(r"(?:[^\w\-.%]|$)")
        else:
            out.append(re.escape(ch))
    return "".join(out)


def _looks_like_options(raw):
    """True when an ABP ``$...`` tail is a list of option tokens."""
    raw = (raw or "").strip()
    if not raw:
        return False
    tokens = raw.split(",")
    return all(_OPTION_TOKEN_RE.match(tok.strip()) for tok in tokens)


def _longest_needle(pattern):
    """Longest literal token in a pattern, used as a cheap pre-filter."""
    best = ""
    for m in _NEEDLE_RE.finditer(pattern.lower()):
        if len(m.group(0)) > len(best):
            best = m.group(0)
    return best


def _url_host(url):
    if not url:
        return ""
    text = url.toString() if hasattr(url, "toString") else str(url)
    try:
        return (urlsplit(text).hostname or "").lower().strip(".")
    except ValueError:
        return ""


class _Rule:
    __slots__ = ("regex", "types", "not_types", "third_party", "domains", "not_domains", "match_case", "needle")

    def __init__(self, regex, types, not_types, third_party, domains, not_domains, match_case, needle):
        self.regex = regex
        self.types = types
        self.not_types = not_types
        self.third_party = third_party
        self.domains = domains
        self.not_domains = not_domains
        self.match_case = match_case
        self.needle = needle

    def options_match(self, ctx):
        rtype = ctx["type"]
        if self.types and rtype not in self.types:
            return False
        if rtype in self.not_types:
            return False
        if self.third_party is not None and ctx["third_party"] != self.third_party:
            return False
        if self.domains:
            fp = ctx["first_party_host"]
            if not any(host_matches_domain(fp, d) for d in self.domains):
                return False
        if self.not_domains:
            fp = ctx["first_party_host"]
            if any(host_matches_domain(fp, d) for d in self.not_domains):
                return False
        return True


class _RuleSet:
    def __init__(self):
        self.hosts = set()
        self.host_rules = {}
        self.generics = []

    def add_host(self, domain):
        self.hosts.add(domain)

    def add_host_rule(self, domain, rule):
        self.host_rules.setdefault(domain, []).append(rule)

    def add_generic(self, rule):
        if len(self.generics) < _MAX_GENERIC_RULES:
            self.generics.append(rule)

    def match(self, ctx):
        host = ctx["host"]
        variants = host_variants(host)
        path_variants = ctx["path_query"], ctx["path_query_lower"]
        for v in variants:
            if v in self.hosts and ctx["type"] not in ("main_frame", "document"):
                return True
            rules = self.host_rules.get(v)
            if rules:
                for rule in rules:
                    if not rule.options_match(ctx):
                        continue
                    target = path_variants[1] if not rule.match_case else path_variants[0]
                    if rule.regex.search(target):
                        return True
        url_low = ctx["url_lower"]
        url_raw = ctx["url"]
        for rule in self.generics:
            if rule.needle and rule.needle not in url_low:
                continue
            if not rule.options_match(ctx):
                continue
            target = url_raw if rule.match_case else url_low
            if rule.regex.search(target):
                return True
        return False


class Blocker(QObject):
    """Holds compiled filter lists and answers whether a request is blocked."""

    changed = pyqtSignal()

    def __init__(self, store, blocklist_path=None, parent=None):
        super().__init__(parent)
        self.store = store
        if blocklist_path is None:
            blocklist_path = os.path.join(
                os.path.dirname(os.path.abspath(__file__)), "assets", "blocklist.txt"
            )
        self.builtin_path = blocklist_path
        self.custom_dir = os.path.join(store.dir, "filters")
        self.enabled = bool(store.get("ad_blocker", True))
        self.blocked_count = 0
        self.page_blocked = {}
        self.rule_count = 0
        self.sources = []
        self.cosmetic_rules = []
        self._allow = _RuleSet()
        self._block = _RuleSet()
        self.load()

    # ------------------------------------------------------------ loading
    def filter_files(self):
        files = []
        if self.builtin_path and os.path.isfile(self.builtin_path):
            files.append(self.builtin_path)
        try:
            for name in sorted(os.listdir(self.custom_dir)):
                if name.lower().endswith((".txt", ".list")):
                    path = os.path.join(self.custom_dir, name)
                    if os.path.isfile(path):
                        files.append(path)
        except OSError:
            pass
        return files

    def load(self):
        self._allow = _RuleSet()
        self._block = _RuleSet()
        self.cosmetic_rules = []
        self.rule_count = 0
        self.sources = []
        for path in self.filter_files():
            try:
                with open(path, "r", encoding="utf-8", errors="ignore") as f:
                    text = f.read()
            except OSError:
                continue
            added = self.parse(text)
            if added:
                self.sources.append(os.path.basename(path))
        return self.rule_count

    def reload(self):
        self.load()
        self.changed.emit()
        return self.rule_count

    def set_enabled(self, enabled):
        self.enabled = bool(enabled)

    @staticmethod
    def _parse_options(raw):
        """Parse an ABP option list into a dict, or None if unsupported."""
        opts = {
            "types": set(),
            "not_types": set(),
            "third_party": None,
            "domains": [],
            "not_domains": [],
            "match_case": False,
        }
        for token in raw.split(","):
            token = token.strip()
            if not token:
                continue
            low = token.lower()
            if low in ("third-party", "3p"):
                opts["third_party"] = True
            elif low in ("~third-party", "~3p"):
                opts["third_party"] = False
            elif low in ("first-party", "1p"):
                opts["third_party"] = False
            elif low in ("~first-party", "~1p"):
                opts["third_party"] = True
            elif low == "important":
                continue
            elif low == "match-case":
                opts["match_case"] = True
            elif low == "~match-case":
                opts["match_case"] = False
            elif low == "popup":
                opts["types"].add("document")
            elif low.startswith("domain="):
                value = token.split("=", 1)[1]
                for dom in re.split(r"[|,]", value):
                    dom = dom.strip().lower().strip(".")
                    if not dom:
                        continue
                    if dom.startswith("~"):
                        opts["not_domains"].append(dom[1:].strip("."))
                    else:
                        opts["domains"].append(dom)
            elif low.startswith("~") and low[1:] in _TYPE_OPTIONS:
                opts["not_types"].add(_TYPE_OPTIONS[low[1:]])
            elif low in _TYPE_OPTIONS:
                opts["types"].add(_TYPE_OPTIONS[low])
            elif low in _KNOWN_FLAGS:
                continue
            else:
                # Unsupported option (csp=, redirect=, badfilter, denyallow,
                # rewrite=, removeparam=, ...): skip the rule to stay safe.
                return None
        return opts

    def parse(self, text):
        """Parse filter list text and add its rules. Returns rules added."""
        added = 0
        for raw in text.splitlines():
            line = raw.strip()
            if not line or line.startswith("!") or line.startswith("["):
                continue
            if "#?#" in line or "#$#" in line or "#%#" in line:
                continue  # procedural / scriptlet cosmetic rules unsupported
            if "##" in line or "#@#" in line:
                if self._parse_cosmetic(line):
                    added += 1
                continue
            if line.startswith("#"):
                continue  # comment
            allow = False
            body = line
            if body.startswith("@@"):
                allow = True
                body = body[2:]
            if not body:
                continue
            options = None
            if body.startswith("/") and body.endswith("/") and len(body) > 2:
                # Pure regular expression rule.
                try:
                    compiled = re.compile(body[1:-1], re.IGNORECASE)
                except re.error:
                    continue
                rule = _Rule(compiled, set(), set(), None, [], [], False, "")
                (self._allow if allow else self._block).add_generic(rule)
                self.rule_count += 1
                added += 1
                continue
            if "$" in body:
                pattern, raw_opts = body.rsplit("$", 1)
                # Only treat it as options when every comma-separated token
                # looks like an option name (so literal "$5" prices in paths
                # stay part of the pattern).
                if _looks_like_options(raw_opts):
                    options = self._parse_options(raw_opts)
                    if options is None:
                        continue
                    body = pattern
            opts = options or {
                "types": set(),
                "not_types": set(),
                "third_party": None,
                "domains": [],
                "not_domains": [],
                "match_case": False,
            }
            body = body.strip()
            if not body:
                continue
            target_set = self._allow if allow else self._block
            types = frozenset(opts["types"])
            not_types = frozenset(opts["not_types"])
            if types and types <= not_types:
                continue
            if body.startswith("||"):
                rest = body[2:]
                m = re.match(r"^([a-zA-Z0-9._%\-\[\]:]+)(.*)$", rest)
                if not m:
                    continue
                domain = m.group(1).lower().strip(".")
                tail = m.group(2)
                if not domain:
                    continue
                if tail == "^" or tail == "":
                    if (
                        not types
                        and not not_types
                        and opts["third_party"] is None
                        and not opts["domains"]
                        and not opts["not_domains"]
                    ):
                        target_set.add_host(domain)
                        self.rule_count += 1
                        added += 1
                        continue
                    rule = _Rule(
                        re.compile(r"^"),
                        types,
                        not_types,
                        opts["third_party"],
                        opts["domains"],
                        opts["not_domains"],
                        opts["match_case"],
                        "",
                    )
                    target_set.add_host_rule(domain, rule)
                    self.rule_count += 1
                    added += 1
                    continue
                # Domain-anchored rule with a path/query pattern.
                path_pat = tail
                if path_pat.startswith("^"):
                    path_pat = path_pat[1:]
                anchored_start = False
                if path_pat.startswith("|"):
                    anchored_start = True
                    path_pat = path_pat[1:]
                anchored_end = path_pat.endswith("|")
                if anchored_end:
                    path_pat = path_pat[:-1]
                regex_src = _abp_escape(path_pat)
                if not path_pat.startswith("/") and not path_pat.startswith("*") and not path_pat.startswith("^"):
                    # pattern continues after the domain separator: allow any path prefix
                    regex_src = r".*" + regex_src if path_pat else r"^"
                full = ("^" if anchored_start else "") + regex_src + ("$" if anchored_end else "")
                if path_pat == "":
                    full = "^"
                try:
                    compiled = re.compile(full, 0 if opts["match_case"] else re.IGNORECASE)
                except re.error:
                    continue
                rule = _Rule(
                    compiled,
                    types,
                    not_types,
                    opts["third_party"],
                    opts["domains"],
                    opts["not_domains"],
                    opts["match_case"],
                    _longest_needle(path_pat),
                )
                target_set.add_host_rule(domain, rule)
                self.rule_count += 1
                added += 1
                continue
            # Generic pattern over the full URL.
            pat = body
            anchored_start = pat.startswith("|")
            if anchored_start:
                pat = pat[1:]
            anchored_end = pat.endswith("|")
            if anchored_end:
                pat = pat[:-1]
            if not pat:
                continue
            regex_src = ("^" if anchored_start else "") + _abp_escape(pat) + ("$" if anchored_end else "")
            try:
                compiled = re.compile(regex_src, 0 if opts["match_case"] else re.IGNORECASE)
            except re.error:
                continue
            rule = _Rule(
                compiled,
                types,
                not_types,
                opts["third_party"],
                opts["domains"],
                opts["not_domains"],
                opts["match_case"],
                _longest_needle(pat),
            )
            before = len(target_set.generics)
            target_set.add_generic(rule)
            if len(target_set.generics) > before:
                self.rule_count += 1
                added += 1
        return added

    def _parse_cosmetic(self, line):
        if len(self.cosmetic_rules) >= _MAX_COSMETIC_RULES:
            return False
        exception = False
        if "#@#" in line:
            marker = "#@#"
            exception = True
        else:
            marker = "##"
        if marker not in line:
            return False
        left, selector = line.split(marker, 1)
        selector = selector.strip()
        if not selector or "{" in selector or "}" in selector:
            return False
        if any(tok in selector for tok in _UNSUPPORTED_COSMETIC):
            return False
        if len(selector) > 500:
            return False
        try:
            if not re.match(r"^[a-zA-Z0-9\s\-_#.,:\[\]=\"'()*>+~^$|]+$", selector):
                return False
        except re.error:
            return False
        domains = []
        except_domains = []
        for raw_dom in left.split(","):
            dom = raw_dom.strip().lower()
            if not dom:
                continue
            if dom.startswith("~"):
                except_domains.append(dom[1:].strip("."))
            else:
                domains.append(dom.strip("."))
        self.cosmetic_rules.append(
            {
                "domains": domains,
                "except": except_domains,
                "selector": selector,
                "exception": exception,
            }
        )
        return True

    # ------------------------------------------------------------ matching
    def should_block(self, url, first_party_url="", resource_type="other"):
        """Return True when ``url`` matches a block rule and no exception."""
        if not self.enabled or not url:
            return False
        try:
            parts = urlsplit(url)
        except ValueError:
            return False
        if parts.scheme.lower() not in ("http", "https", "ws", "wss"):
            return False
        host = (parts.hostname or "").lower().strip(".")
        if not host:
            return False
        rtype = canonical_resource_type(resource_type)
        if rtype in ("main_frame", "document"):
            # Never break top-level navigation; ad frames use sub_frame.
            return False
        try:
            fp_host = (urlsplit(first_party_url).hostname or "").lower().strip(".") if first_party_url else ""
        except ValueError:
            fp_host = ""
        path = parts.path or "/"
        path_query = path + ("?" + parts.query if parts.query else "")
        ctx = {
            "url": url,
            "url_lower": url.lower(),
            "host": host,
            "path_query": path_query,
            "path_query_lower": path_query.lower(),
            "type": rtype,
            "first_party_host": fp_host,
            "third_party": bool(fp_host and _site_of(host) != _site_of(fp_host)),
        }
        if self._allow.match(ctx):
            return False
        return self._block.match(ctx)

    def note_blocked(self, count=1, first_party=""):
        self.blocked_count += count
        host = _url_host(first_party)
        if host:
            self.page_blocked[host] = self.page_blocked.get(host, 0) + count
            if len(self.page_blocked) > 512:
                # Keep memory bounded on very long sessions.
                for key in list(self.page_blocked)[:256]:
                    self.page_blocked.pop(key, None)

    def blocked_for_url(self, url):
        """Number of requests blocked for the page with this URL/host."""
        return self.page_blocked.get(_url_host(url), 0)

    def reset_counts(self):
        self.blocked_count = 0
        self.page_blocked = {}

    @property
    def cosmetic_rule_count(self):
        return sum(1 for r in self.cosmetic_rules if not r["exception"])

    def cosmetic_js(self):
        """JavaScript that injects element-hiding CSS for the current site."""
        if not self.enabled:
            return ""
        if not self.cosmetic_rules:
            return ""
        allow = []   # exception rules: [domains, except, selector]
        block = []   # hiding rules: [domains, except, selector]
        for rule in self.cosmetic_rules:
            entry = [rule["domains"], rule["except"], rule["selector"]]
            (allow if rule["exception"] else block).append(entry)
        payload = json.dumps(block, ensure_ascii=False, separators=(",", ":"))
        exceptions = json.dumps(allow, ensure_ascii=False, separators=(",", ":"))
        return (
            "(function(){try{"
            f"var rules={payload},exc={exceptions};"
            "var host=(location.hostname||'').toLowerCase();"
            "function hit(d){return host===d||host.slice(-(d.length+1))==='.'+d;}"
            "function applies(r){var ds=r[0],ex=r[1],ok=true,i;"
            "if(ds.length){ok=false;for(i=0;i<ds.length;i++){if(hit(ds[i])){ok=true;break;}}}"
            "if(ok){for(i=0;i<ex.length;i++){if(hit(ex[i])){ok=false;break;}}}return ok;}"
            "var sel=[];for(var i=0;i<rules.length;i++){var r=rules[i];"
            "if(applies(r)){for(var j=0;j<exc.length;j++){var e=exc[j];"
            "if(e[2]===r[2]&&applies(e)){r=null;break;}}if(r)sel.push(r[2]);}}"
            "if(!sel.length)return;"
            "var css=sel.join(',')+'{display:none !important;}';"
            "function inject(){try{if(document.querySelector('style[data-bunbungo-cosmetic]'))return;"
            "var s=document.createElement('style');s.type='text/css';"
            "s.setAttribute('data-bunbungo-cosmetic','1');s.textContent=css;"
            "(document.head||document.documentElement).appendChild(s);}catch(e){}}"
            "if(document.head||document.documentElement)inject();else document.addEventListener('DOMContentLoaded',inject);"
            "}catch(e){}})();"
        )


class AdBlockerInterceptor(QWebEngineUrlRequestInterceptor):
    """Qt WebEngine request interceptor backed by :class:`Blocker`."""

    def __init__(self, blocker, parent=None):
        super().__init__(parent)
        self.blocker = blocker

    def interceptRequest(self, info):
        try:
            if not self.blocker.enabled:
                return
            rtype = resource_type_name(info.resourceType())
            if rtype in ("main_frame", "document"):
                return
            url = info.requestUrl().toString()
            first_party = info.firstPartyUrl().toString()
            if self.blocker.should_block(url, first_party, rtype):
                info.block(True)
                self.blocker.note_blocked(1, first_party)
        except Exception:
            # An interceptor must never take a page down.
            pass
