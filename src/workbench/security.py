import fnmatch
import re
import secrets


def new_token() -> str:
    return secrets.token_urlsafe(24)


_SECRET_PATTERNS = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"(?<![A-Za-z0-9])sk-[A-Za-z0-9_\-]{8,}"),  # a token, not the tail of a word like "ask-a-question"
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=\-]+"),
    re.compile(r"(?i)(://[^/\s:@]*:)[^@\s/]+(@)"),
    # key=value / key: value where the key name looks secret
    # bounded possessive suffix keeps this linear on long dotted input
    re.compile(r"""(?i)((?:password|passwd|pwd|secret|token|api[_\-]?key|apikey)[\w.\-]{0,64}+["']?\s*[=:]\s*["']?)(?:[^\s"',;&]+)"""),
]
_SECRET_NAME = re.compile(r"(^|[\\/])(\.env(\..*)?|[^\\/]*\.(pem|key|pfx)|id_rsa[^\\/]*)$", re.I)


def redact(text: str) -> str:
    for p in _SECRET_PATTERNS:
        text = p.sub(_mask, text)
    return text


def _mask(m: re.Match) -> str:
    g = m.groups()
    return (g[0] if g else "") + "[redacted]" + (g[1] if len(g) > 1 else "")


_GLOB = re.compile(r"[*?\[]")
# One name of each form _SECRET_NAME knows; a glob that could match one of them is a secret glob.
_SECRET_SAMPLES = (".env", ".env.local", "server.pem", "server.key", "cert.pfx", "id_rsa", "id_rsa.pub")


def _expand_braces(s: str, cap: int = 64) -> list[str]:
    """`a.{env,txt}` -> `a.env`, `a.txt`; at most `cap` results, the rest are checked as written."""
    out, todo = [], [s]
    while todo and len(out) < cap:
        x = todo.pop()
        m = re.search(r"\{([^{}]*,[^{}]*)\}", x)
        if m:
            todo += [x[:m.start()] + alt + x[m.end():] for alt in m.group(1).split(",")]
        else:
            out.append(x)
    return out + todo


def is_secret_path(path: str) -> bool:
    for p in _expand_braces(path):
        if _SECRET_NAME.search(p):
            return True
        name = re.split(r"[\\/]", p)[-1].lower()
        # a glob with at least one letter that could match a secret name; bare *, **, *.* stay allowed
        if _GLOB.search(name) and re.search(r"[a-z]", name) and any(
                fnmatch.fnmatchcase(s, name) for s in _SECRET_SAMPLES):
            return True
    return False
