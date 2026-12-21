#!/usr/bin/env python3
"""
Internship watcher: runs every ~10 minutes on GitHub Actions, finds NEW Summer 2027 tech
internships that match config.json, and pushes them to a phone with Pushover.

No LLM involved. Standard library only.

Sources
  - GitHub lists: SimplifyJobs + vanshb03 listings.json, speedyapply / zapply / sndsh404 READMEs
  - Direct company boards (faster than the lists): Greenhouse, Lever, Ashby, Workday

Files
  config.json          filters and company boards (edit this to tune)
  state/seen.json      short hashes of every posting already seen (so only new ones alert)
  state/health.json    per-source status (ok / failing since, last count, last error)
  logs/alerts.jsonl    one line per alert sent (who, what, where, how late)

Env
  PUSHOVER_TOKEN, PUSHOVER_USER   (GitHub Actions secrets; without them it only prints)
  DRY_RUN=1                       (print, never push, never write state)
"""
import json, os, re, sys, time, html, hashlib, threading, urllib.request, urllib.error, urllib.parse, datetime as dt
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
CFG = json.load(open(os.path.join(HERE, "config.json")))
SEEN_PATH = os.path.join(HERE, "state", "seen.json")
HEALTH_PATH = os.path.join(HERE, "state", "health.json")
ALERTS_LOG = os.path.join(HERE, "logs", "alerts.jsonl")
DRY = os.environ.get("DRY_RUN") == "1"
NOW = time.time()
UA = "Mozilla/5.0 (internship-watcher; personal use)"
RAW = "https://raw.githubusercontent.com/"

LISTS_JSON = [("Simplify", "SimplifyJobs/Summer2027-Internships/dev/.github/scripts/listings.json"),
              ("vanshb03", "vanshb03/Summer2027-Internships/dev/.github/scripts/listings.json")]
LISTS_MD = [("speedyapply", "speedyapply/2027-SWE-College-Jobs/main/README.md"),
            ("zapply", "zapplyjobs/Internships-2027/main/README.md"),
            ("sndsh404", "sndsh404/summer-2027-internships/main/README.md")]

rx = lambda p: re.compile(p, re.I)
AREAS = {k: rx(v) for k, v in CFG["target_areas"].items()}
NOT_AREA = rx(CFG["not_target_area"])
NON_US = rx(CFG["non_us"])
WANT = rx(CFG["want_title"])
EXCL = rx(CFG["exclude_title"])
SENIOR = rx(CFG["senior_only_title"])
EARLY = rx(CFG["early_friendly_title"])
BIG = rx(CFG["big_company"])
REMOTE = rx(r"\bremote\b")
US_STATE = re.compile(r"\b(A[KLRZ]|C[AOT]|D[CE]|FL|GA|HI|I[ADLN]|K[SY]|LA|M[ADEINOST]|N[CDEHJMVY]|O[HKR]|PA|RI|S[CD]|T[NX]|UT|V[AT]|W[AIVY])\b|USA|United States|\bUS\b|Remote")


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def fetch(url, data=None, headers=None, timeout=40):
    h = {"User-Agent": UA, "Accept": "application/json, text/plain, */*"}
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def text(s):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", s or "")).replace("*", "").split())


def h8(s):
    return hashlib.sha1(s.encode()).hexdigest()[:10]


def ckey(company, title):
    a = re.sub(r"[^a-z0-9]", "", (company or "").lower())[:14]
    b = re.sub(r"\b(summer|2027|2026|intern(ship)?s?|usa?|us)\b", "", (title or "").lower())
    return a + "|" + re.sub(r"[^a-z0-9]", "", b)[:40]


def rec(source, company, title, locations, url, posted=None, uid=None):
    company = " ".join(re.sub(r"[^\w&.,'()/ -]", "", company or "").split())
    return dict(source=source, company=company, title=" ".join((title or "").split()),
                locations=[l for l in (locations or []) if l], url=(url or "").strip(),
                posted=posted, uid=uid or url)


# ---------------- sources ----------------
def src_list_json(name, path):
    out = []
    for x in json.loads(fetch(RAW + path, timeout=90)):
        if not x.get("active", True) or not x.get("is_visible", True):
            continue
        title = x.get("title") or ""
        if x.get("terms"):  # Simplify style: ["Summer 2027", ...]
            terms = " ".join(x["terms"])
            if "2027" not in terms and "2027" not in title:
                continue
            if not re.search(r"summer", terms + " " + title, re.I):
                continue
        elif x.get("season"):  # vanshb03 style: "Summer" (the repo itself is Summer 2027)
            if x["season"] != "Summer":
                continue
        degrees = x.get("degrees") or []
        if degrees and "Bachelor's" not in degrees:
            continue
        r = rec(name, x.get("company_name"), x.get("title"), x.get("locations"), x.get("url"),
                x.get("date_posted"), "id:" + str(x.get("id") or x.get("url")))
        out.append(r)
    return out


def src_list_md(name, path):
    out, last = [], ""
    for line in fetch(RAW + path).splitlines():
        if not line.startswith("|") or "---" in line:
            continue
        c = [p.strip() for p in line.strip().strip("|").split("|")]
        if len(c) < 4 or c[0].lower() in ("company", "name") or "🔒" in line:
            continue
        comp = text(c[0])
        comp = last if comp in ("", "↳") else comp
        last = comp
        links = [a or b for a, b in re.findall(r"\((https?://[^)\s]+)\)|href=\"([^\"]+)\"", line)]
        links = [l for l in links if not re.search(r"imgur|images/|\.png|simplify\.jobs/c/|^https?://(www\.)?[a-z0-9-]+\.(com|ai|io|co|run|work|tech)/?$", l)]
        if not links:
            continue
        out.append(rec(name, comp, text(c[1]), [text(c[2])], links[-1]))
    return out


def src_greenhouse(slug):
    d = json.loads(fetch(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs"))
    out = []
    for j in d.get("jobs", []):
        locs = [(j.get("location") or {}).get("name", "")] + [o.get("location", "") for o in j.get("offices", []) if isinstance(o, dict)]
        posted = parse_ts(j.get("first_published") or j.get("updated_at"))
        out.append(rec("Greenhouse", company_from(slug, j.get("company_name")), j.get("title"), locs,
                       j.get("absolute_url"), posted, f"gh:{slug}:{j.get('id')}"))
    return out


def src_lever(slug):
    d = json.loads(fetch(f"https://api.lever.co/v0/postings/{slug}?mode=json"))
    out = []
    for j in d:
        cat = j.get("categories") or {}
        locs = [cat.get("location", "")] + (cat.get("allLocations") or [])
        posted = (j.get("createdAt") or 0) / 1000 or None
        out.append(rec("Lever", company_from(slug), j.get("text"), locs, j.get("hostedUrl"), posted, f"lv:{slug}:{j.get('id')}"))
    return out


def src_ashby(slug):
    d = json.loads(fetch(f"https://api.ashbyhq.com/posting-api/job-board/{slug}"))
    out = []
    for j in d.get("jobs", []):
        if j.get("isListed") is False:
            continue
        locs = [j.get("location", "")] + [s.get("location", "") for s in j.get("secondaryLocations") or []]
        if j.get("isRemote"):
            locs.append("Remote")
        out.append(rec("Ashby", company_from(slug), j.get("title"), locs, j.get("jobUrl"),
                       parse_ts(j.get("publishedAt")), f"ab:{slug}:{j.get('id')}"))
    return out


WD_LOCK = threading.Lock()


def src_workday(w):
    url = f"https://{w['host']}/wday/cxs/{w['tenant']}/{w['site']}/jobs"
    out = []
    for q in ("intern",):
        body = json.dumps({"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": q}).encode()
        # Workday rate-limits bursts from one IP, so Workday calls go one at a time with a gap
        with WD_LOCK:
            for attempt in range(2):
                try:
                    d = json.loads(fetch(url, data=body, headers={"Content-Type": "application/json", "Accept-Language": "en-US"}))
                    break
                except urllib.error.HTTPError as e:
                    if e.code != 429 or attempt:
                        raise
                    time.sleep(8)
            time.sleep(2)
        for j in d.get("jobPostings", []):
            path = j.get("externalPath") or ""
            posted = workday_posted(j.get("postedOn"))
            out.append(rec("Workday", w["name"], j.get("title"), [j.get("locationsText", "")],
                           f"https://{w['host']}/{w['site']}{path}", posted, f"wd:{w['tenant']}:{path}"))
    return out


def company_from(slug, name=None):
    return name or slug.replace("-", " ").replace("usa", "").title()


def parse_ts(s):
    if not s:
        return None
    try:
        return dt.datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except Exception:
        return None


def workday_posted(s):
    s = (s or "").lower()
    if "today" in s:
        return NOW
    if "yesterday" in s:
        return NOW - 86400
    m = re.search(r"(\d+)\+? days", s)
    return NOW - int(m.group(1)) * 86400 if m else None


# ---------------- filters ----------------
def area_of(locs):
    loc = NOT_AREA.sub("", " ; ".join(locs))
    for name, pat in AREAS.items():
        if pat.search(loc):
            return name
    return None


def is_us(locs):
    loc = " ; ".join(locs)
    if not loc.strip() or re.fullmatch(r"\s*\d+ Locations?\s*", loc, re.I):
        return True  # unknown; the company list decides
    if NON_US.search(loc) and not US_STATE.search(re.sub(r"\b(ON|BC|QC|UK)\b", "", loc)):
        return False
    return True


def tech_intern(r, need_intern_word):
    t = r["title"]
    if need_intern_word and not re.search(r"\bintern(ship)?s?\b", t, re.I):
        return False
    if re.search(r"\b(Fall|Winter|Spring)\b", t, re.I) and not re.search(r"summer", t, re.I):
        return False
    if re.search(r"2026", t) and "2027" not in t:
        return False
    if EXCL.search(t) or SENIOR.search(t) or not WANT.search(t):
        return False
    return True


def decide(r):
    """Return None (no alert) or a dict describing why it alerts."""
    direct = r["source"] in ("Greenhouse", "Lever", "Ashby", "Workday")
    if not r["url"] or not r["title"] or not tech_intern(r, need_intern_word=direct):
        return None
    if not is_us(r["locations"]):
        return None
    area = area_of(r["locations"])
    big = bool(BIG.search(r["company"])) or (direct and r["source"] == "Workday")
    remote = bool(REMOTE.search(" ".join(r["locations"])))
    rules = CFG["alert_rules"]
    why = None
    if area and rules.get("target_area_any_company", True):
        why = area
    elif remote and (rules.get("remote") == "all" or (rules.get("remote") == "big_only" and big)):
        why = "Remote"
    elif big and rules.get("outside_area_big_company_only", True):
        why = "Big company"
    if not why:
        return None
    hot = area in CFG.get("hot_areas", [])
    return dict(why=why, area=area, big=big, hot=hot, early=bool(EARLY.search(r["title"])))


# ---------------- push ----------------
def push(title, message, url=None, url_title=None, priority=0):
    tok, usr = os.environ.get("PUSHOVER_TOKEN"), os.environ.get("PUSHOVER_USER")
    log(f"PUSH [{priority}] {title} | {message} | {url}")
    if DRY or not (tok and usr):
        return True
    data = {"token": tok, "user": usr, "title": title[:250], "message": message[:1000], "priority": priority, "html": 1}
    if url:
        data.update(url=url[:512], url_title=(url_title or "Open posting")[:100])
    try:
        fetch("https://api.pushover.net/1/messages.json", data=urllib.parse.urlencode(data).encode(), timeout=20)
        return True
    except Exception as e:
        log("push failed:", e)
        return False


def ago(ts):
    if not ts:
        return ""
    m = max(0, int((NOW - ts) / 60))
    return f"posted {m} min ago" if m < 120 else f"posted {m // 60} h ago" if m < 2880 else f"posted {m // 1440} d ago"


def fmt(r, d):
    tags = [d["why"] if d["why"] != d.get("area") else d["area"]]
    if d["big"] and d["why"] != "Big company":
        tags.append("big co")
    if d["early"]:
        tags.append("early-career friendly")
    loc = "; ".join(r["locations"])[:80] or "location not listed"
    msg = f"{loc}\n{' · '.join(tags)}\n{ago(r['posted'])} · via {r['source']}".strip()
    return f"{r['company']}: {r['title']}"[:250], msg


# ---------------- main ----------------
def load(path, default):
    try:
        return json.load(open(path))
    except Exception:
        return default


def main():
    seen = load(SEEN_PATH, None)
    first_run = seen is None
    seen = seen or {}
    health = load(HEALTH_PATH, {})

    jobs = [(f"list:{n}", src_list_json, (n, p)) for n, p in LISTS_JSON]
    jobs += [(f"list:{n}", src_list_md, (n, p)) for n, p in LISTS_MD]
    b = CFG.get("ats_boards", {})
    jobs += [(f"greenhouse:{s}", src_greenhouse, (s,)) for s in b.get("greenhouse", [])]
    jobs += [(f"lever:{s}", src_lever, (s,)) for s in b.get("lever", [])]
    jobs += [(f"ashby:{s}", src_ashby, (s,)) for s in b.get("ashby", [])]
    jobs += [(f"workday:{w['tenant']}", src_workday, (w,)) for w in b.get("workday", [])]

    def run(job):
        name, fn, args = job
        try:
            return name, fn(*args), None
        except Exception as e:
            return name, [], f"{type(e).__name__}: {str(e)[:160]}"

    today = dt.date.today().isoformat()
    names = {j[0] for j in jobs}
    for n in list(health):          # drop health entries for sources removed from config
        if n not in names:
            del health[n]
    # a source that has never worked before gets its current postings recorded quietly,
    # so turning on a new board doesn't send its whole backlog as alerts
    quiet = {n for n in names if "last_ok" not in health.get(n, {})}
    records = []
    with ThreadPoolExecutor(12) as ex:
        for name, recs, err in ex.map(run, jobs):
            h = health.setdefault(name, {})
            if err:
                h.setdefault("failing_since", today)
                h["last_error"] = err
                h["fail_runs"] = h.get("fail_runs", 0) + 1
            else:
                for k in ("failing_since", "last_error", "fail_runs"):
                    h.pop(k, None)
                h["last_ok"] = today
            if name in quiet and not err:
                for r in recs:
                    seen.setdefault(h8(r["uid"]), today)
                    seen.setdefault("k" + h8(ckey(r["company"], r["title"])), today)
                recs = []
            records += recs
            log(f"{name}: {len(recs)}" + (f"  ERROR {err}" if err else ""))

    # TEST_ALERT=1: send one sample alert built from a real current match, then stop without saving anything
    if os.environ.get("TEST_ALERT") == "1":
        cands = [(r, d) for r in records for d in [decide(r)] if d]
        cands.sort(key=lambda x: (not x[1]["area"], -(x[0]["posted"] or 0)))
        if cands:
            r, d = cands[0]
            title, msg = fmt(r, d)
            push("TEST: " + title, msg, r["url"], "Open posting", 0)
            log(f"TEST alert sent for {r['company']}: {r['title']}")
        else:
            push("TEST: internship watcher", "No posting matches your filters right now, but alerts are working.")
        return

    # new = never seen by id AND never seen by company|title (the same job often shows up in several lists)
    new, matched = [], []
    for r in records:
        ids = [h8(r["uid"]), "k" + h8(ckey(r["company"], r["title"]))]
        is_new = not any(i in seen for i in ids)
        for i in ids:
            seen.setdefault(i, today)
        if is_new:
            new.append(r)
    for r in new:
        d = decide(r)
        if d:
            matched.append((r, d))
    # one alert per company+title even if several new records arrived in this run
    uniq = {}
    for r, d in matched:
        uniq.setdefault(ckey(r["company"], r["title"]), (r, d))
    matched = sorted(uniq.values(), key=lambda x: (not x[1]["hot"], not x[1]["area"], not x[1]["early"], -(x[0]["posted"] or 0)))
    log(f"records={len(records)} new={len(new)} matched={len(matched)} first_run={first_run}")

    if first_run:
        push("Internship watcher is live",
             f"Tracking {len(records)} postings across {len(jobs)} sources. You'll get a push when a new match appears.")
    else:
        cap = CFG["alert_rules"].get("max_individual_pushes_per_run", 4)
        lines = []
        for i, (r, d) in enumerate(matched):
            title, msg = fmt(r, d)
            if i < cap:
                push(title, msg, r["url"], "Open posting", 1 if d["hot"] else 0)
            else:
                lines.append(f"• {title} ({d['why']})")
            entry = dict(at=dt.datetime.utcnow().isoformat(timespec="seconds") + "Z", company=r["company"], title=r["title"],
                         locations=r["locations"], url=r["url"], source=r["source"], why=d["why"], hot=d["hot"],
                         early=d["early"], posted=r["posted"],
                         minutes_after_posting=round((NOW - r["posted"]) / 60) if r["posted"] else None,
                         pushed=i < cap)
            if not DRY:
                with open(ALERTS_LOG, "a") as f:
                    f.write(json.dumps(entry) + "\n")
        if lines:
            push(f"{len(lines)} more new internship matches", "\n".join(lines[:15]))
        # warn once a day if a GitHub list (the backbone) keeps failing
        for name, h in health.items():
            if name.startswith("list:") and h.get("fail_runs", 0) >= 12 and h.get("warned") != today:
                push("Internship watcher: a source is down", f"{name} has failed {h['fail_runs']} runs in a row: {h.get('last_error')}")
                h["warned"] = today

    # forget hashes older than 200 days so the file stays small
    cutoff = (dt.date.today() - dt.timedelta(days=200)).isoformat()
    seen = {k: v for k, v in seen.items() if v >= cutoff}
    if not DRY:
        os.makedirs(os.path.dirname(SEEN_PATH), exist_ok=True)
        json.dump(dict(sorted(seen.items())), open(SEEN_PATH, "w"), separators=(",", ":"))
        json.dump(health, open(HEALTH_PATH, "w"), indent=1, sort_keys=True)


if __name__ == "__main__":
    main()
