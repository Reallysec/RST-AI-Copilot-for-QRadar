# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""Find account names that sit outside a user-name column.

`field_masking` masks by column name. An account name also reaches the model in
the log body (`Failed password for alice from ...`), under an alias
(`SELECT username AS who`) and in free text next to a column that already masks
it. One `NameScope` covers everything that goes into one conversation with the
model, so a name learned from any row is masked the same way in all of them.

The names in a log are whatever someone typed, so an attacker can have a word of
their choice masked in the other rows; PROTECTED_WORDS keeps the ones that matter
readable, and the false-positive guard reads the unmasked rows (investigate.post_check).

Known gaps: a name in prose that no user column, offense subject or pattern below
identifies; names of one or two characters outside those places. Built-in accounts
(root, SYSTEM, ...) stay readable in text: they identify nobody, and the analysis
depends on them.
"""
from __future__ import annotations

import re
from typing import Callable

from .aql import _STRING, _mask_strings, strip_comments

_USER_COLUMN = re.compile(
    r"(?:user|account|log[io]n)[ ._-]?name$"
    r"|(?:^|[ ._-])(?:user|(?<!last[ ._-])(?<!first[ ._-])login|account|owner|assigned[ ._-]to|user[ ._-]?id)$",
    re.I,
)
# AQL functions whose result is QRadar's own wording, a host or a time: never an account.
_LABEL_FUNCTION = re.compile(
    r"(?:QIDNAME|QIDDESCRIPTION|CATEGORYNAME|LOGSOURCE\w*NAME|RULENAME|PROTOCOLNAME|DATEFORMAT)\s*\(", re.I)

# Not a person: built-in accounts, then words that follow "user" / "login=" in log text.
_NOT_A_NAME = frozenset(
    """root system administrator admin guest nobody daemon localsystem localservice
    networkservice anonymous everyone public default users
    - n/a na null none nil unknown undefined empty true false yes no ok
    failed failure fail success successful succeeded denied invalid illegal error
    authentication authenticated auth login logon logout logoff user username account
    name password group session access mode is was has not the a an and or for from by
    to with on in at of credentials credential input id ids data info agent names
    locked unlocked disabled enabled deleted created added removed changed expired
    sessions connections attempts logged assigned granted accounts permissions request requests profile principal type count does doesn't""".split()
) | {"local service", "network service", "anonymous logon", "local system", "default user", "all users"}

# A user name is the attacker's choice on a failed login. Words the analysis (and the
# false-positive guard) depends on are therefore never masked in other text just because
# someone tried to log in as one of them.
PROTECTED_WORDS = frozenset(
    """accepted password publickey special privileges added cleared audit log logs
    powershell pwsh cmd bash sudo su ssh sshd useradd userdel usermod groupadd passwd crontab cron
    procdump lsass comsvcs minidump psexesvc psexec rundll32 regsvr32 mshta certutil
    wmic wmiprvse schtasks bitsadmin mimikatz sekurlsa whoami net netsh curl wget nmap python perl
    malware virus trojan ransomware exploit attack attacker scan brute force firewall deny
    allow permit drop block blocked detected alert critical high medium low warning
    event events security service services process created creation network windows linux
    kernel server host domain remote local source destination address port connection
    traffic file registry object policy rule offense command execution privilege escalation
    lateral movement exfiltration persistence installed install started stopped opened closed
    enc encodedcommand var tmp etc usr bin opt dev home lib system32 windir appdata temp exe dll
    http https dns tcp udp smb rdp kerberos ntlm""".split()
)

_Q = r"\\{0,4}[\"']"  # a quote, possibly escaped inside JSON
_BS = r"\\{1,4}"
_GAP = r"(?:\s|\\{1,2}[rnt]){0,12}"  # white space, also as literal \r\n\t inside JSON
_ONE = r"[^\s\"'`,;:|<>(){}\[\]\\/=&]{1,64}"
# Not the \r \n \t of an escaped line end; CORP\r.smith is an account.
_NO_ESC = r"(?![rnt](?:\\|$|[^\w.\\]|\.(?!\w)))"
# One account: CORP\alice as a whole. `alice\r\n` is the end of a line, not a domain.
_TOK = rf"(?:[\w.-]{{1,64}}{_BS}{_NO_ESC})?{_ONE}"
_WORDS = r"(?: (?-i:[A-Z])[\w'.-]{0,63}){1,4}"  # ... Smith, in "John Smith"
_NOT_BUILTIN = r"(?!(?:network|local) service\b|anonymous logon\b|nt authority\b)"
# user=x, user="x y", suser=John Smith src=...
_VAL = (rf"(?:{_Q}(?P<q>[^\"'\\\r\n]{{1,64}}(?:{_BS}[^\"'\\\r\n]{{1,64}})?)\\{{0,4}}[\"']"
        rf"|{_NOT_BUILTIN}(?P<n>(?-i:[A-Z])[\w'.-]{{1,63}}{_WORDS}(?=\s+[\w.-]{{1,32}}=|\s*[,;]|\s*$)|{_TOK}))")
_WIN_LABELS = (
    r"Account Domain|Logon ID|Logon GUID|Security ID|User ID|Fully Qualified|Supplied Realm"
    r"|Source Workstation|Workstation Name|Account Type|Logon Type|Domain|Process|Failure|Privileges"
)

# Names found by these are masked wherever else they appear.
_STRONG = [re.compile(p, re.I) for p in (
    # Windows "Account Name:  John Smith   Account Domain:" — spaces allowed up to the next label
    rf"(?:account|user|logon) ?(?:name|account):{_GAP}(?P<n>[^\s:\\]{{1,64}}(?:{_BS}{_NO_ESC}[^\s:\\]{{1,64}})?(?: [^\s:\\]{{1,64}}){{0,5}}?)"
    rf"(?=\s{{2}}|[\t\r\n]|\\{{1,2}}[rnt]|\s?$|\s+(?:{_WIN_LABELS}))",
    rf"(?:account|user|log[io]n|acct)[ _-]?(?:name|account)(?:{_Q})?{_GAP}[:=]{_GAP}{_VAL}",
    r"(?:帐户|账户|账号|帐号|用户)(?:名称|名)?\s{0,4}[:：=]\s{0,8}(?P<n>[^\s,，;；。:：]{1,64})",
    rf"<Data Name={_Q}\w{{0,32}}UserName{_Q}>(?P<n>[^<]{{1,64}})</",
    # key=value and JSON keys: user=, suser=, src_user=, acct=, "user":"x", "user":{{"name":"x"}}
    rf"(?<![a-z0-9_.-])(?:[\w.-]{{0,32}}user|usr|acct|uname|logname|login|account)(?:{_Q})?(?:=(?=\S)| = ){_VAL}",
    rf"{_Q}(?:[\w.-]{{0,32}}user|usr|acct|login|account|user_?id){_Q}\s{{0,4}}:\s{{0,4}}(?:\{{\s{{0,8}}{_Q}name{_Q}\s{{0,4}}:\s{{0,4}})?{_Q}(?P<n>[^\"'\\\r\n]{{1,64}}(?:{_BS}[^\"'\\\r\n]{{1,64}})?)",
    rf"\buid=(?P<n>[a-z]{_ONE})(?=,)",
    # sshd, PAM, sudo, su, cron, systemd, shadow-utils, Cisco ASA
    rf"\b(?:password|publickey|hostbased|none|attempts exceeded|keyboard-interactive\S{{0,32}}|gssapi\S{{0,32}}) for (?:(?:invalid|illegal) user )?(?P<n>{_TOK})(?= from\b)",
    rf"\b(?:invalid|illegal|authenticating|for|from|of) user (?:{_Q})?(?P<n>{_TOK})(?=\(| from\b| by\b| \d|{_Q}|\.?\s{{0,4}}$)",
    rf"\buser (?P<n>{_TOK})(?=\(| from \S{{1,64}} not allowed)",
    rf"\bby (?:user )?(?P<n>{_TOK})(?=\(uid=)",
    rf"(?P<n>{_TOK})(?=\s{{1,4}}:\s{{1,4}}(?:TTY=|PWD=|USER=|\d{{1,4}} incorrect|user NOT|command not|a password))",
    rf"\(to (?P<n>{_TOK})\)",
    rf"\(to [^)]{{1,64}}\) (?P<n>{_TOK})(?= on\b)",
    rf"\((?P<n>{_TOK})\) (?:CMD|LIST|EDIT|REPLACE|RELOAD)\b",
    rf"\bnew user: name=(?P<n>{_TOK})",
    rf"\b(?:add|added|delete|deleted|remove|removed|lock|unlock|change) (?:user )?{_Q}(?P<n>{_TOK}){_Q}",
    rf"\bpassword changed for (?P<n>{_TOK})",
    r"\buser(?:name)? <(?P<n>[^<>\r\n]{1,64})>",
)]
# Less certain: masked where they stand, not searched for elsewhere.
_WEAK = [re.compile(p, re.I) for p in (
    rf"(?:/home/|/Users/|\b[A-Z]:{_BS}(?:Users|Documents and Settings){_BS})(?P<n>{_ONE})",
    rf"\b(?:invalid|illegal|authenticating|for|from|of) user (?:{_Q})?(?P<n>{_TOK})",
    rf"\buser:? {_Q}(?P<n>[^\"'\\\r\n]{{1,64}}){_Q}",
    rf"\buser:\s{{0,8}}(?P<n>{_TOK})",
    rf"(?<![\w\\/:.%-])(?!HK)[A-Z][\w-]{{1,14}}\\{{1,2}}{_NO_ESC}(?P<n>[\w$-]{{1,64}}(?:\.[\w$-]{{1,64}}){{0,4}})(?![\w\\$*])",
    r"\bCN=(?P<n>[^,=\"']{1,64})(?=,\s{0,4}(?:OU|CN|DC)=)",
)]
_HASH = re.compile(r"[0-9a-f]{32,}", re.I)
_TIME = re.compile(r"\d{1,4}[-/:.]\d{1,2}(?:\D|$)")
_FILE_NAME = re.compile(r"\.(?:exe|dll|sys|ps1|bat|cmd|vbs|js|msi|log|txt|tmp|dat|ini|docx?|xlsx?)$", re.I)

_AQL_TOKEN = re.compile(r"[(),]|\bSELECT\b|\bAS\s+(?:\"([^\"]+)\"|'([^']+)'|(\w+))", re.I)
_IDENT = re.compile(r"\"([^\"]+)\"|([A-Za-z_]\w*)")
_MAX_AQL = 20_000  # the statement can come from a client


def is_user_column(path: str) -> bool:
    return bool(_USER_COLUMN.search(path))


def _names_a_user(expr: str, aliases: set[str]) -> bool:
    if re.match(r"\s*(?:UNIQUE)?COUNT\s*\(", expr, re.I):
        return False
    return any(is_user_column(ident) or ident.lower() in aliases
               for ident in (a or b for a, b in _IDENT.findall(expr)))


def _select_items(aql: str) -> list[tuple[str, str]]:
    """(expression, lower-cased alias) for every `expression AS alias`, at any depth."""
    text = strip_comments(aql or "")[:_MAX_AQL]
    blank = _mask_strings(text)
    items, starts = [], [0]  # starts: where the current item began, per bracket depth
    for m in _AQL_TOKEN.finditer(text):
        if blank[m.start()] != m.group(0)[0]:
            continue  # inside a string literal
        token = m.group(0)
        if token == "(":
            starts.append(m.end())
        elif token == ")":
            if len(starts) > 1:
                starts.pop()
        else:
            if token[0] in "aA":
                items.append((blank[starts[-1]:m.start()], next(g for g in m.groups() if g).lower()))
            starts[-1] = m.end()
    return items


def user_aliases(aql: str) -> set[str]:
    """Lower-cased result columns that hold a user name under another name."""
    items = _select_items(aql)
    out: set[str] = set()
    for _ in range(3):  # an alias of an alias (subquery)
        found = {alias for expr, alias in items if _names_a_user(expr, out)}
        if found == out:
            break
        out = found
    return out


class NameScope:
    """Account names seen so far in one exchange with the model."""

    def __init__(self, mask: Callable[[str], str]) -> None:
        self._mask = mask
        self._known: set[str] = set()
        self._known_re: re.Pattern | None = None
        self.columns: set[str] = set()  # result columns that hold a user name
        self.labels: set[str] = set()  # result columns QRadar words itself
        self.masked: dict[str, set[str]] = {}  # mask → real names behind it

    # ── learning ──
    def add_aql(self, aql: str) -> None:
        """Take the column meanings of this query's result (replacing the previous
        query's), and learn the names it filters on."""
        self.columns = user_aliases(aql)
        self.labels = {alias for expr, alias in _select_items(aql) if _LABEL_FUNCTION.match(expr.strip())}
        text = strip_comments(aql or "")[:_MAX_AQL]
        blank = _mask_strings(text)
        for m in _STRING.finditer(text):
            clause = re.split(r"\b(?:AND|OR|WHERE|SELECT|HAVING)\b", blank[max(0, m.start() - 300):m.start()], flags=re.I)[-1]
            if _names_a_user(clause, self.columns):
                self.add(m.group(0)[1:-1].strip("%").replace("''", "'"))

    def is_user(self, path: str) -> bool:
        return is_user_column(path) or path.lower() in self.columns

    def add(self, name: str) -> None:
        name = name.strip()
        # CORP\alice and alice@corp.local also appear as plain alice
        for part in {name, name.rsplit("\\", 1)[-1], name.split("@", 1)[0]}:
            if len(part) < 3 or "*" in part or part.lower() in _NOT_A_NAME | PROTECTED_WORDS:
                continue
            if _FILE_NAME.search(part) or _TIME.match(part) or _HASH.fullmatch(part):
                continue
            if any(w in _NOT_A_NAME or w in PROTECTED_WORDS for w in part.lower().split()):
                continue  # "Accepted password" is a phrase to protect, too
            if part.isdigit() and len(part) < 5:  # would hit ports and event IDs
                continue
            if part.lower() not in self._known:
                self._known.add(part.lower())
                self._known_re = None

    def add_text(self, text: str) -> None:
        for pattern in _STRONG:
            for m in pattern.finditer(text):
                name = _matched(m)
                if name:
                    self.add(name)

    # ── masking ──
    def hide(self, name: str) -> str:
        """Mask one whole name."""
        out = self._mask(name)
        if out != name and "*" not in name:
            self.masked.setdefault(out, set()).add(re.sub(r"\\\\+", r"\\", name))  # CORP\\\\x in JSON
        return out

    def hide_in_text(self, text: str) -> str:
        for pattern in (*_STRONG, *_WEAK):
            text = pattern.sub(self._hide_match, text)
        if self._known:
            if self._known_re is None:
                names = sorted(self._known, key=lambda n: (-len(n), n))
                # ASCII boundaries: Chinese text has no spaces around a name. A hyphen
                # counts as part of the word, so host `alice-pc` keeps its name.
                self._known_re = re.compile(
                    r"(?<![A-Za-z0-9_])(?<![A-Za-z0-9_]-)(?:" + "|".join(map(re.escape, names))
                    + r")(?!-?[A-Za-z0-9_])", re.I)
            text = self._known_re.sub(lambda m: self.hide(m.group(0)), text)
        return text

    def _hide_match(self, m: re.Match) -> str:
        name = _matched(m)
        if not name:
            return m.group(0)
        group = "q" if "q" in m.re.groupindex and m.group("q") else "n"
        a = m.start(group) - m.start() + m.group(group).index(name)
        whole = m.group(0)
        return whole[:a] + self.hide(name) + whole[a + len(name):]


def _matched(m: re.Match) -> str | None:
    """The account name a pattern found, or None when it is a word, not a name."""
    raw = (m.group("q") if "q" in m.re.groupindex else None) or m.group("n") or ""
    # "jchen was locked out": the name ends where the sentence goes on
    words = raw.strip().split(" ")
    if raw.strip().lower() not in _NOT_A_NAME:
        end = next((i for i, w in enumerate(words) if i and (
            w.lower() in _NOT_A_NAME or w.lower() in PROTECTED_WORDS)), len(words))
        words = words[:end]
    name = " ".join(words).strip().rstrip(".,;")
    bare = name.rsplit("\\", 1)[-1]
    if not bare or bare.lower() in _NOT_A_NAME or _FILE_NAME.search(bare) or _TIME.match(bare):
        return None
    if "*" in name or bare.startswith(("[", "%")) or (bare.isdigit() and len(bare) < 5):
        return None
    return name
