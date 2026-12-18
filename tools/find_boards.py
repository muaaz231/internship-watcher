# Lists Workday/Greenhouse/Lever/Ashby boards of companies posting in config target_areas, from a
# SimplifyJobs listings.json, skipping boards already in config.json.
# Usage: python3 -I tools/find_boards.py listings.json config.json
import json, re, sys, collections
d=json.load(open(sys.argv[1])); cfg=json.load(open(sys.argv[2]))
areas={k:re.compile(v,re.I) for k,v in cfg['target_areas'].items()}
have=cfg['ats_boards']
gh=set(have['greenhouse']); lv=set(have['lever']); ab=set(have['ashby']); wd={w['tenant'] for w in have['workday']}
found=collections.defaultdict(lambda: collections.Counter())
names={}
for r in d:
    locs=" | ".join(r.get('locations') or [])
    hit=[k for k,rx in areas.items() if rx.search(locs)]
    if not hit: continue
    u=r.get('url') or ''
    m=None
    if (m:=re.search(r'https://([a-z0-9-]+)\.(wd\d+)\.myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?([^/?#]+)',u)):
        key=('workday',f"{m.group(1)}.{m.group(2)}.myworkdayjobs.com|{m.group(1)}|{m.group(3)}")
        if m.group(1) in wd: continue
    elif (m:=re.search(r'(?:boards|job-boards)\.greenhouse\.io/(?:embed/job_app\?for=)?([a-z0-9_-]+)',u)) or (m:=re.search(r'[?&]gh_jid=',u) and None):
        key=('greenhouse',m.group(1)); 
        if m.group(1) in gh: continue
    elif (m:=re.search(r'jobs\.lever\.co/([a-z0-9_.-]+)',u)):
        key=('lever',m.group(1))
        if m.group(1) in lv: continue
    elif (m:=re.search(r'jobs\.ashbyhq\.com/([A-Za-z0-9_.%-]+)',u)):
        key=('ashby',m.group(1))
        if m.group(1) in ab: continue
    else: continue
    for h in hit: found[key][h]+=1
    names.setdefault(key,collections.Counter())[r['company_name']]+=1
rows=sorted(found.items(), key=lambda kv:-sum(kv[1].values()))
for (t,k),c in rows:
    print(t, k, names[(t,k)].most_common(1)[0][0], dict(c))
