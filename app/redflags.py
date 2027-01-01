"""
redflags.py - reads EVERY page of the report for governance / audit / credit warning signs.

Runs during the same pass that finds the statements, so it costs almost nothing extra.
Each hit keeps the page number and the sentence, so a human can verify it in seconds.
In AI mode, the LLM triages the high-severity hits: real issue or boilerplate?
"""
import re

from ca_tools import CA_REFS, is_financial_company

# (id, area, severity, pattern, negations-that-cancel-it, what it means)
RULES = [
    ("qualified", "Audit opinion", "HIGH", r"\bqualified\s+opinion|basis\s+for\s+qualified|except\s+for\s+the\s+(effects?|possible\s+effects?)\s+of\s+the\s+matter",
     r"unqualified|unmodified", "Auditor could not fully sign off on the accounts"),
    ("adverse", "Audit opinion", "HIGH", r"\badverse\s+opinion|disclaimer\s+of\s+opinion|do\s+not\s+express\s+an\s+opinion\s+on\s+(the\s+)?(accompanying|standalone|consolidated|financial)",
     r"", "Auditor rejected the accounts or refused an opinion"),
    ("going_concern", "Audit opinion", "HIGH", r"material\s+uncertainty\s+(related|relating)\s+to\s+going\s+concern|substantial\s+doubt\s+about\s+(the\s+company'?s|its)\s+ability\s+to\s+continue",
     r"\bno\s+material\s+uncertainty|not\s+aware\s+of\s+any\s+material\s+uncertaint", "Auditor doubts the company can survive 12 months"),
    ("emphasis", "Audit opinion", "MEDIUM", r"emphasis\s+of\s+matter", r"", "Auditor highlights a specific risky matter"),
    ("kam", "Audit opinion", "INFO", r"key\s+audit\s+matters?|critical\s+audit\s+matters?", r"", "Areas the auditor found hardest - read these"),
    ("material_weakness", "Internal controls", "HIGH", r"material\s+weakness(es)?", r"\bno\s+material\s+weakness|did\s+not\s+identify\s+any\s+material\s+weakness|not\s+.{0,20}material\s+weakness",
     "Internal financial controls failed"),
    ("ifc", "Internal controls", "HIGH", r"internal\s+financial\s+controls?.{0,80}(were\s+not|not\s+operating\s+effectively|inadequate)", r"", "Indian IFC reporting: controls not effective"),
    ("auditor_change", "Auditor", "HIGH", r"(statutory\s+)?auditors?.{0,40}(resigned|resignation)|casual\s+vacancy.{0,40}auditor", r"", "Auditor resigned / was replaced mid-term"),
    ("fraud", "Fraud", "HIGH", r"\bfraud(s)?\s+(by|on|committed|was\s+noticed|has\s+been\s+(noticed|reported))", r"\bno\s+(instances?\s+of\s+)?fraud|not\s+.{0,30}fraud|\bnil\b|reporting\s+of\s+fraud|not\s+reported|no\s+(such\s+)?(fraud|instance|report)", "Fraud reported by auditor / management"),
    ("fraud", "Fraud", "MEDIUM", r"whistle.?blower\s+complaints?\s+received", r"review(ed|s)?\b|nature\s+of|no\s+(such\s+)?whistle|not\s+received|\bnil\b", "Whistle-blower complaints were received in the year"),
    ("restatement", "Accounting", "HIGH", r"(has|have|been|were|was)\s+(been\s+)?restated|restate(d|ment)\s+(of\s+)?(the\s+)?(prior|previous|comparative|corresponding)|prior\s+period\s+(error|item)s?|correction\s+of\s+(an\s+)?error",
     r"emission|\bghg\b|\besg\b|energy\s+consum|tco2|exchange\s+rate|foreign\s+currenc|closing\s+rate|no\s+(material\s+)?prior\s+period|due\s+to\s+prior\s+period|changes?\s+in\s+accounting\s+polic\w+.{0,12}prior\s+period|inflation|sebi\s*\(?icdr", "Past numbers were wrong and changed"),
    ("policy_change", "Accounting", "MEDIUM", r"change(s)?\s+in\s+accounting\s+polic(y|ies)|change\s+in\s+(accounting\s+)?estimate|useful\s+lives?.{0,40}(revised|changed)", r"no\s+change", "Profit can move because the rules changed, not the business"),
    ("rpt_loans", "Related parties", "HIGH", r"(loans?\s+(and\s+advances\s+)?(given\s+)?to\s+(related\s+parties|promoters?|subsidiar|director)|inter.?corporate\s+deposits?|guarantees?\s+given\s+on\s+behalf)(?=.{0,200}(overdue|recoverability|irrecoverable|not\s+recoverable|doubtful\s+of|interest.free))", r"", "Money lent to group / promoter entities, recovery in doubt"),
    ("rpt_loans", "Related parties", "MEDIUM", r"loans?\s+(and\s+advances\s+)?(given\s+)?to\s+(related\s+parties|promoters?|subsidiar|director)|inter.?corporate\s+deposits?|guarantees?\s+given\s+on\s+behalf", r"", "Money lent to group / promoter entities"),
    ("rpt", "Related parties", "INFO", r"related\s+party\s+transactions?", r"", "Check size of related-party dealings in the notes"),
    ("pledge", "Promoter", "HIGH", r"pledge(d)?\s+(of\s+)?shares|shares?.{0,40}(pledged|encumbered)|encumbrance", r"\bnil\b|no\s+shares?\s+(were\s+)?pledged|not\s+pledged", "Promoter shares pledged - forced selling risk"),
    ("default", "Debt stress", "HIGH", r"default(ed)?\s+in\s+(the\s+)?repayment|delay(s|ed)?\s+in\s+(repayment|payment\s+of\s+(interest|principal))|non.?performing|one.?time\s+restructuring|covenant.{0,40}(breach|waiver|not\s+(met|complied))",
     r"npa\)?\s+levels?|counterparty|has\s+not\s+defaulted|no\s+default|not\s+defaulted|nil|without\s+any\s+delay", "Loan repayment problems"),
    ("contingent", "Contingent liabilities", "MEDIUM", r"contingent\s+liabilit(y|ies)|claims\s+against\s+the\s+company\s+not\s+acknowledged\s+as\s+debts?", r"", "Possible future payments not on the balance sheet"),
    ("regulator", "Legal / regulatory", "MEDIUM", r"show\s+cause\s+notice|enforcement\s+directorate|\bsubpoena|investigation\s+by|penalty\s+(of|imposed)|search\s+and\s+seizure|\bwells\s+notice",
     r"", "Regulator / investigator action"),
    ("tax_demand", "Legal / regulatory", "MEDIUM", r"(tax|gst|income.?tax|customs|excise)\s+(demand|dispute)s?", r"", "Disputed tax demands"),
    ("concentration", "Business risk", "MEDIUM", r"(single|one|largest|top\s+(five|ten|\d+))\s+customers?.{0,60}(accounted|represent|\d{1,2}(\.\d)?\s*%)|customer\s+concentration|customer\s+[A-Z0-9]\w*\s+(accounted|represented)\s+for\s+\d{1,2}(\.\d)?\s*%",
     r"", "Revenue depends on few customers"),
    ("impairment", "Accounting", "MEDIUM", r"impairment\s+(loss|charge)|written\s+off|write.?down", r"no\s+impairment|not\s+impaired", "Assets lost value"),
]

# standard wording that appears in almost every audit report, and plain denials before the phrase
BOILER = re.compile(r"risk\s+that\s+(a\s+)?|risk\s+of\s+not\s+detecting|may\s+(become|cause|involve|occur)|our\s+responsibilit|whether\s+due\s+to|"
                    r"\b(no|nil|none|neither|without)\b[^.;]{0,60}$|\bnot\s+(been\s+)?(any|reported|noticed|received|contain|made|given|granted)\b[^.;]{0,60}$", re.I)
SEV_ORDER = {"HIGH": 0, "MEDIUM": 1, "INFO": 2}


CO = re.compile(r"\b((?:[A-Z][A-Za-z&.'-]*|of|and|&)(?:\s+(?:[A-Z][A-Za-z&.'-]*|of|and|&)){0,5}?)\s+(?:Limited|LIMITED|Ltd\b\.?)")
NOT_CO = re.compile(r"stock exchange|exchange of india|\bBSE\b|depositor|registrar|share transfer|intime|fintech|bigshare|\bbank\b|insurance|rating|CRISIL|ICRA", re.I)


class Scanner:
    def __init__(self, max_pages_per_rule=12):
        self.hits = {}            # id -> list of (page, snippet)
        self.max = max_pages_per_rule
        self.pages_seen = 0
        self.india = False
        self.fin_pages = 0
        self.pages = []                                  # (page number, text), to compare the wording of two years
        self.names, self.addressed = {}, {}              # company name -> pages that print it
        self._compiled = [(rid, area, sev, re.compile(p, re.I | re.S), re.compile(n, re.I) if n else None, mean)
                          for rid, area, sev, p, n, mean in RULES]

    def find_names(self, flat):
        seen = set()
        for m in CO.finditer(flat):
            n = re.sub(r"^(?:(?:of|and|the|to|members|for|in|by|board|directors)\s+)+", "", m.group(1), flags=re.I).strip(" .&-'")
            n = n.title() if n.isupper() and len(n) > 5 else n
            if len(n) < 3 or NOT_CO.search(n):
                continue
            if not re.search(r"(?:private|\b(?:pvt|pte|pty)\.?)$", n, re.I):
                seen.add(n)                                  # most private companies named in a listed company's report are its subsidiaries
            if re.search(r"\bto\s+the\s+members\s+of\s+(?:M/s\.?\s*)?$", flat[:m.end() - len(m.group(0)) + len(m.group(1)) - len(n)][-40:], re.I):
                self.addressed[n] = self.addressed.get(n, 0) + 1         # the auditor writes to the members of this company
        for n in seen:
            self.names[n] = self.names.get(n, 0) + 1

    def company(self):
        """The company's name as printed in its own report, or '' when it is not clear."""
        for c in (self.addressed, self.names):
            total = {}
            for n, k in c.items():
                total.setdefault(n.lower(), []).append((k, n))
            if total:
                best = max(total.values(), key=lambda v: sum(k for k, _ in v))
                if c is self.addressed or sum(k for k, _ in best) >= 5:
                    return max(best)[1] + " Limited"
        return ""

    def __call__(self, page_no, text):
        self.pages_seen += 1
        self.pages.append((page_no, text))
        flat = re.sub(r"\s+", " ", text)
        esg = re.search(r"\bBRSR\b|business\s+responsibility|sustainability\s+report|assurance\s+scope", flat, re.I)
        if not self.india and re.search(r"companies\s+act,?\s+2013|\bCIN\b|ind\s+as\b", flat, re.I):
            self.india = True
        self.fin_pages += is_financial_company(flat)
        self.find_names(flat)
        for rid, area, sev, rx, neg, mean in self._compiled:
            if esg and rid in ("restatement", "adverse", "qualified"):
                continue                        # restated emission or staff numbers are not accounting restatements
            lst = self.hits.setdefault((rid, sev), [])
            if len(lst) >= self.max:
                continue
            # first mention on the page that is not cancelled by a negation ("no fraud", "not defaulted")
            m = next((x for x in rx.finditer(flat)
                      if not BOILER.search(flat[max(0, x.start() - 75):x.start()])
                      and not re.search(r"risk\s+that|may\s+become\s+inadequate", flat[max(0, x.start() - 40):x.end()], re.I)
                      and not (neg and neg.search(flat[max(0, x.start() - 80):x.end() + 80]))), None)
            if not m:
                continue
            a, b = max(0, m.start() - 160), min(len(flat), m.end() + 160)
            snip = flat[a:b].strip()
            lst.append((page_no, ("..." if a else "") + snip + ("..." if b < len(flat) else "")))

    @property
    def financial_co(self):
        return self.fin_pages >= 3

    def results(self):
        out = []
        for rid, area, sev, _rx, _n, mean in self._compiled:
            h = self.hits.get((rid, sev), [])
            if h:
                out.append({"id": rid, "area": area, "severity": sev, "meaning": mean,
                            "pages": [p for p, _ in h], "snippet": h[0][1][:420], "count": len(h), "ai": "",
                            "ca_ref": CA_REFS.get(rid, ("", ""))[0], "ca_step": CA_REFS.get(rid, ("", ""))[1]})
        out.sort(key=lambda r: (SEV_ORDER[r["severity"]], -r["count"]))
        return out


def ai_triage(flags, aicfg, log):
    """Ask the LLM: real problem or boilerplate? Only for HIGH/MEDIUM, max 12 calls batched into one."""
    from ai import chat_json
    todo = [f for f in flags if f["severity"] in ("HIGH", "MEDIUM")][:12]
    # a 1-3 billion parameter model calls almost everything "real", so only the cloud AI comments on warnings
    if not todo or not aicfg.get("enabled") or aicfg.get("version") == "local":
        return flags
    lines = "\n".join(f"{i}. [{f['area']}] p.{f['pages'][0]}: {f['snippet'][:350]}" for i, f in enumerate(todo))
    prompt = ("You review excerpts from a company annual report. For each excerpt decide if it shows a REAL "
              "issue for investors/lenders or is only standard boilerplate / a negative statement (e.g. 'no fraud').\n"
              'Return {"0": {"verdict": "real|boilerplate|unclear", "why": "max 15 words"}, ...}\n\n' + lines)
    data = chat_json(aicfg, prompt, log, max_tokens=900, step="Red-flag review") or {}
    n = 0
    for k, v in data.items():
        if str(k).isdigit() and int(k) < len(todo) and isinstance(v, dict):
            todo[int(k)]["ai"] = f"{v.get('verdict', '')}: {v.get('why', '')}"[:160]
            n += 1
    log(f"  AI triaged {n} red-flag excerpts")
    return flags
