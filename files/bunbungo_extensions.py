"""Lightweight custom extensions / userscripts for BunbunGo.

BunbunGo does not ship Chromium's extension runtime (and the Chromium flags
disable it to save memory). Instead this module provides a small, fast,
native extension system tailored for the browser:

* **Userscripts** (``.user.js`` / ``.js``) with a ``// ==UserScript==`` metadata
  block (``@name``, ``@match``, ``@include``, ``@exclude``, ``@run-at`` …),
* **Stylesheet packs** (``.css``) applied to matching sites,
* **JSON extensions** with ``matches``, ``exclude``, ``css`` and ``js`` fields.

Extensions live as small JSON files in ``<config>/extensions/`` and inject one
combined ``QWebEngineScript`` into pages. Matching happens inside the injected
script (with regexes compiled from Chrome-style match patterns), so disabled
or non-matching extensions cost almost nothing.
"""
import hashlib
import json
import os
import re
import time

from PyQt6.QtCore import QObject, pyqtSignal

MATCH_ALL = "<all_urls>"
_EXT_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
_SCHEME_RE = re.compile(r"^(?P<scheme>\*|https?|file|ftp|wss?)://(?P<rest>.*)$")
_MAX_SCRIPT_BYTES = 512 * 1024
_DEFAULT_META = {
    "name": "Untitled extension",
    "version": "1.0",
    "description": "",
    "matches": [MATCH_ALL],
    "exclude": [],
    "css": "",
    "js": "",
    "run_at": "document_end",
}


# --------------------------------------------------------------- patterns
def normalize_match(pattern):
    """Turn a friendly pattern into a Chrome-like match pattern string."""
    p = (pattern or "").strip()
    if not p:
        return ""
    if p == "*" or p == MATCH_ALL:
        return MATCH_ALL
    if p.startswith("/") and p.endswith("/") and len(p) > 2:
        return p  # raw regular expression
    if "://" in p:
        m = _SCHEME_RE.match(p)
        if not m:
            return ""
        scheme = m.group("scheme")
        rest = m.group("rest")
        if "/" not in rest:
            rest += "/"
        return f"{scheme}://{rest}"
    # Shorthand: "example.com" or "*.example.com" → all schemes, subdomains.
    host = p.strip("/")
    if "/" in host:
        host, path = host.split("/", 1)
        path = "/" + path.lstrip("/")
        if "*" not in path:
            path += "*" if not path.endswith("*") else ""
    else:
        path = "/*"
    if host.startswith("*."):
        host = host[2:]
    return f"*://*.{host}{path}" if host else ""


def pattern_to_js_regex(pattern):
    """Convert a match pattern to a JavaScript-compatible regex source.

    Returns ``None`` when the pattern is empty or invalid.
    """
    p = (pattern or "").strip()
    if not p:
        return None
    if p == MATCH_ALL or p == "*":
        return r"^(https?|file|ftp)://.*$"
    if p.startswith("/") and p.endswith("/") and len(p) > 2:
        return p[1:-1]
    m = _SCHEME_RE.match(p)
    if not m:
        return None
    scheme = m.group("scheme")
    rest = m.group("rest")
    if "/" in rest:
        host, path = rest.split("/", 1)
        path = "/" + path
    else:
        host, path = rest, "/*"
    if not host:
        host_re = ""
    elif host == "*":
        host_re = r"[^/]+"
    elif host.startswith("*."):
        host_re = r"(?:[^/]+\.)?" + re.escape(host[2:])
    else:
        host_re = re.escape(host)
    path_re = re.escape(path).replace(r"\*", ".*")
    if scheme == "*":
        scheme_re = r"https?|wss?" if host else r"https?|file|ftp"
    elif scheme == "http":
        scheme_re = "http"
    elif scheme == "https":
        scheme_re = "https"
    else:
        scheme_re = re.escape(scheme)
    if scheme in ("*", "https", "http", "ws", "wss") and host:
        return f"^(?:{scheme_re})://{host_re}(?::\\d+)?{path_re}$"
    return f"^(?:{scheme_re})://{host_re}{path_re}$"


def pattern_matches(pattern, url):
    """Python-side matching used for validation and tests."""
    src = pattern_to_js_regex(pattern)
    if not src:
        return False
    try:
        return re.search(src, url or "") is not None
    except re.error:
        return False


def matches_url(ext, url):
    """True when ``ext`` should run on ``url``."""
    matches = ext.get("matches") or [MATCH_ALL]
    excludes = ext.get("exclude") or []
    if not any(pattern_matches(p, url) for p in matches):
        return False
    if any(pattern_matches(p, url) for p in excludes):
        return False
    return True


# --------------------------------------------------------------- userscripts
def parse_userscript(text, filename=""):
    """Parse a userscript (or plain JS/CSS file) into an extension dict."""
    text = text or ""
    name = os.path.splitext(os.path.basename(filename or ""))[0] or "User script"
    if name.lower().endswith(".user"):
        name = name[:-5]
    meta = {}
    body = text
    m = re.search(r"//\s*==UserScript==(.*?)//\s*==/UserScript==", text, re.S)
    if m:
        body = (text[: m.start()] + text[m.end() :]).strip()
        for line in m.group(1).splitlines():
            line = line.strip()
            if not line.startswith("//"):
                continue
            line = line[2:].strip()
            if not line.startswith("@"):
                continue
            parts = line[1:].split(None, 1)
            if not parts:
                continue
            key = parts[0].lower()
            value = parts[1].strip() if len(parts) > 1 else ""
            meta.setdefault(key, []).append(value)
    data = dict(_DEFAULT_META)
    if "name" in meta:
        data["name"] = " ".join(meta["name"]).strip() or name
    else:
        data["name"] = name
    if "version" in meta:
        data["version"] = meta["version"][0]
    if "description" in meta:
        data["description"] = " ".join(meta["description"]).strip()
    patterns = []
    for key in ("match", "include"):
        patterns.extend(meta.get(key, []))
    if patterns:
        data["matches"] = patterns
    if "exclude" in meta or "exclude-match" in meta:
        data["exclude"] = meta.get("exclude", []) + meta.get("exclude-match", [])
    if "run-at" in meta:
        data["run_at"] = meta["run-at"][0]
    data["js"] = body
    return data


def _coerce_list(value):
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, (list, tuple)):
        return [str(v) for v in value if isinstance(v, (str, int, float))]
    return []


def normalize_extension(data, filename=""):
    """Validate and clean an extension dict, raising ValueError if unusable."""
    if not isinstance(data, dict):
        raise ValueError("Extension data must be a JSON object")
    raw_matches = _coerce_list(data.get("matches", data.get("match")))
    matches = []
    for pattern in raw_matches:
        norm = normalize_match(pattern)
        if norm and norm not in matches:
            matches.append(norm)
    raw_exclude = _coerce_list(
        data.get("exclude", data.get("excludes", data.get("exclude_matches", data.get("exclude-matches"))))
    )
    exclude = []
    for pattern in raw_exclude:
        norm = normalize_match(pattern)
        if norm and norm not in exclude:
            exclude.append(norm)
    if not matches:
        matches = [MATCH_ALL]
    name = str(data.get("name") or "").strip() or "Untitled extension"
    name = name[:80]
    version = str(data.get("version") or "1.0").strip()[:20] or "1.0"
    description = str(data.get("description") or "").strip()[:300]
    css = str(data.get("css") or "").strip()
    js = data.get("js", data.get("code", data.get("script", "")))
    js = str(js or "").strip()
    if len(css.encode("utf-8", "ignore")) + len(js.encode("utf-8", "ignore")) > _MAX_SCRIPT_BYTES:
        raise ValueError("Extension is too large (limit 512 KB)")
    if not css and not js:
        raise ValueError("Extension has no CSS or JavaScript code")
    run_at = str(data.get("run_at") or data.get("run-at") or "document_end").lower()
    if run_at not in ("document_start", "document_end", "document_idle"):
        run_at = "document_end"
    ext_id = str(data.get("id") or "").strip().lower()
    if not _EXT_ID_RE.match(ext_id):
        base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "ext"
        digest = hashlib.sha1((name + "\n" + js + "\n" + css).encode("utf-8", "ignore")).hexdigest()[:6]
        ext_id = f"{base[:40]}-{digest}"
    return {
        "id": ext_id,
        "name": name,
        "version": version,
        "description": description,
        "enabled": bool(data.get("enabled", True)),
        "matches": matches[:50],
        "exclude": exclude[:50],
        "css": css,
        "js": js,
        "run_at": run_at,
        "created": int(data.get("created") or time.time()),
    }


# ------------------------------------------------------------------ manager
class ExtensionManager(QObject):
    """Loads, saves and compiles lightweight BunbunGo extensions."""

    changed = pyqtSignal()

    def __init__(self, store, parent=None):
        super().__init__(parent)
        self.store = store
        self.dir = os.path.join(store.dir, "extensions")
        os.makedirs(self.dir, exist_ok=True)
        self._exts = []
        self.load()

    # ---- persistence
    def load(self):
        self._exts = []
        try:
            names = sorted(os.listdir(self.dir))
        except OSError:
            names = []
        for name in names:
            if not name.endswith(".json"):
                continue
            path = os.path.join(self.dir, name)
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                ext = normalize_extension(data, filename=name)
            except (OSError, ValueError, TypeError):
                continue
            ext["_file"] = path
            self._exts.append(ext)
        self._exts.sort(key=lambda e: e.get("created", 0), reverse=True)
        return self._exts

    def _public(self, ext):
        return {k: v for k, v in ext.items() if not k.startswith("_")}

    def all(self):
        return [self._public(e) for e in self._exts]

    def count(self):
        return len(self._exts)

    def enabled_count(self):
        return sum(1 for e in self._exts if e.get("enabled", True))

    def get(self, ext_id):
        for ext in self._exts:
            if ext["id"] == ext_id:
                return self._public(ext)
        return None

    def _write(self, ext):
        path = os.path.join(self.dir, ext["id"] + ".json")
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self._public(ext), f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
        ext["_file"] = path
        return path

    def add(self, data, filename=""):
        """Add or replace an extension; returns the normalized extension."""
        ext = normalize_extension(data, filename=filename)
        for i, existing in enumerate(self._exts):
            if existing["id"] == ext["id"]:
                ext["created"] = existing.get("created", ext["created"])
                # Preserve disabled state when re-adding identical content
                # unless the caller explicitly passes ``enabled``.
                if isinstance(data, dict) and "enabled" in data:
                    ext["enabled"] = bool(data["enabled"])
                else:
                    ext["enabled"] = bool(existing.get("enabled", True))
                old_file = existing.get("_file")
                self._exts[i] = ext
                self._write(ext)
                if old_file and old_file != ext.get("_file") and os.path.exists(old_file):
                    try:
                        os.remove(old_file)
                    except OSError:
                        pass
                self._sort()
                self.changed.emit()
                return self._public(ext)
        self._exts.insert(0, ext)
        self._write(ext)
        self._sort()
        self.changed.emit()
        return self._public(ext)

    def _sort(self):
        self._exts.sort(key=lambda e: e.get("created", 0), reverse=True)

    def install_text(self, text, filename=""):
        """Install from JSON, userscript or stylesheet text."""
        text = text or ""
        lower = (filename or "").lower()
        stripped = text.lstrip()
        try:
            if lower.endswith(".json") or stripped.startswith("{"):
                data = json.loads(text)
                return self.add(data, filename=filename)
            if lower.endswith(".css"):
                stem = os.path.splitext(os.path.basename(filename))[0] or "Stylesheet"
                data = dict(_DEFAULT_META, name=stem, css=text, js="", description="Custom stylesheet")
                return self.add(data, filename=filename)
            data = parse_userscript(text, filename=filename)
            ext = normalize_extension(data, filename=filename)
            return self.add(ext, filename=filename)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON: {exc.msg}") from exc

    def install_file(self, path):
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
        return self.install_text(text, filename=path)

    def remove(self, ext_id):
        for i, ext in enumerate(self._exts):
            if ext["id"] == ext_id:
                path = ext.get("_file") or os.path.join(self.dir, ext_id + ".json")
                self._exts.pop(i)
                try:
                    if os.path.exists(path):
                        os.remove(path)
                except OSError:
                    pass
                self.changed.emit()
                return True
        return False

    def set_enabled(self, ext_id, enabled):
        for ext in self._exts:
            if ext["id"] == ext_id:
                if bool(ext.get("enabled", True)) == bool(enabled):
                    return
                ext["enabled"] = bool(enabled)
                try:
                    self._write(ext)
                except OSError:
                    pass
                self.changed.emit()
                return

    # ---- compilation
    def script_js(self):
        """Combined JavaScript for all enabled extensions ('' when none)."""
        chunks = []
        for ext in self._exts:
            if not ext.get("enabled", True):
                continue
            css = ext.get("css") or ""
            js = ext.get("js") or ""
            if not css and not js:
                continue
            inc = []
            for p in ext.get("matches") or [MATCH_ALL]:
                src = pattern_to_js_regex(p)
                if src:
                    inc.append(src)
            if not inc:
                continue
            exc = []
            for p in ext.get("exclude") or []:
                src = pattern_to_js_regex(p)
                if src:
                    exc.append(src)
            inc_json = json.dumps(inc, ensure_ascii=False)
            exc_json = json.dumps(exc, ensure_ascii=False)
            css_json = json.dumps(css, ensure_ascii=False)
            id_json = json.dumps(ext["id"])
            name_json = json.dumps(ext["name"], ensure_ascii=False)
            body = f"(function(){{try{{"
            body += f"var inc={inc_json}.map(function(s){{return new RegExp(s);}});"
            body += f"var exc={exc_json}.map(function(s){{return new RegExp(s);}});"
            body += "var href=location.href,i;"
            body += "function any(a){for(var i=0;i<a.length;i++){try{if(a[i].test(href))return true;}catch(e){}}return false;}"
            body += "if(!any(inc)||any(exc))return;"
            if css:
                body += f"var css={css_json};"
                body += "if(css){var st=document.createElement('style');st.type='text/css';"
                body += f"st.setAttribute('data-bunbungo-ext',{id_json});st.textContent=css;"
                body += "(document.head||document.documentElement).appendChild(st);}"
            if js:
                body += f"\n/* extension: {ext['name'].replace('*/', '* /')} */\n{js}\n"
            body += "}catch(e){try{console.error('BunbunGo extension'," + name_json + ",e);}catch(_e){}}})();"
            chunks.append(body)
        return "\n".join(chunks)

    def build_scripts(self):
        js = self.script_js()
        return [("bunbungo-extensions", js)] if js else []
