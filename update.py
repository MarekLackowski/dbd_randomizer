import json, re, os, time, datetime, difflib, unicodedata, urllib.error, urllib.request, urllib.parse
from concurrent.futures import ThreadPoolExecutor

out = os.path.dirname(os.path.abspath(__file__))
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130 Safari/537.36"}
INPUT = {"ActivatableButton1": "Active Ability 1 button", "ActivatableButton2": "Active Ability 2 button", "UseItem": "Use Item button"}
TRICKY = "https://dbd.tricky.lol/api/"
API = "https://deadbydaylight.wiki.gg/api.php?format=json&action=query&"
ICONS = os.path.join(out, "icons")
norm = lambda s: re.sub(r"[^a-z0-9]", "", s.lower().replace("&", "and"))

def get(url):
    for wait in (5, 15, 30, 60, 0):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=300).read()
        except (urllib.error.URLError, TimeoutError) as e:
            if getattr(e, "code", 429) != 429 or not wait: raise
            time.sleep(wait)

def tricky(path):
    for _ in range(5):
        try:
            return json.loads(get(TRICKY + path))
        except json.JSONDecodeError:
            time.sleep(5)
    raise SystemExit("tricky.lol keeps returning broken JSON for " + path)

def fmt(v):
    return str(int(v)) if float(v).is_integer() else str(v)

def render(p):
    tun = {k.lower(): v for k, v in p["tunables"].items()}
    def sub(m):
        kind, _, key = m.group(1).partition(".")
        if kind == "Tunable":
            vals = tun.get(key.split(".", 1)[1].lower())
            if not vals:
                print("MISSING TUNABLE", p["name"], key); return "?"
            return "<span class=t>" + fmt(vals[-1]) + "</span>"
        if kind == "Keyword":
            return "<span class=k>" + re.sub(r"(?<=[a-z])(?=[A-Z])", " ", key) + "</span>"
        return "the <b>" + INPUT.get(key, key) + "</b>"
    return re.sub(r"\{(\w+\.[^}]+)\}", sub, p["description"])

def wiki_files(prefix):
    files, cont = {}, ""
    while True:
        r = json.loads(get(API + "list=allimages&ailimit=500&aiprefix=" + prefix + cont))
        for im in r["query"]["allimages"]:
            files[im["name"]] = im["url"]
        if "continue" not in r: return files
        cont = "&aicontinue=" + urllib.parse.quote(r["continue"]["aicontinue"])

def page_images(titles):
    res = {}
    for t0 in titles:
        cont, t, files = "", t0, []
        while True:
            r = json.loads(get(API + "prop=images&imlimit=max&redirects=1&titles=" + urllib.parse.quote(t0) + cont))
            for pg in r["query"]["pages"].values():
                t = pg["title"]
                files += [im["title"] for im in pg.get("images", [])]
            if "continue" not in r: break
            cont = "&imcontinue=" + urllib.parse.quote(r["continue"]["imcontinue"])
        res[t0] = (t, files)
    return res

def file_urls(titles, size=50):
    urls, titles = {}, list(set(titles))
    for i in range(0, len(titles), size):
        batch = titles[i:i + size]
        try:
            r = json.loads(get(API + "prop=imageinfo&iiprop=url&titles=" + urllib.parse.quote("|".join(batch))))["query"]
        except urllib.error.HTTPError as e:
            if e.code != 403: raise
            if size == 1:
                print("wiki refused:", batch[0]); continue
            urls.update(file_urls(batch, max(1, size // 5)))
            continue
        norm_t = {x["to"]: x["from"] for x in r.get("normalized", [])}
        for pg in r["pages"].values():
            if "imageinfo" in pg:
                urls[norm_t.get(pg["title"], pg["title"])] = pg["imageinfo"][0]["url"]
    return urls

def match(items, files, strip):
    idx = {norm(re.sub(strip, "", k[:-4], flags=re.I)): u for k, u in files.items()}
    for x in items:
        keys = [norm(x["n"]), norm(x["n"].split(":")[-1]), norm(re.sub(strip, "", x["asset"], flags=re.I))]
        x["url"] = next((idx[k] for k in keys if k in idx), x.get("url"))
    return [x for x in items if not x["url"]]

def patch_tunables(perks, key, **values):
    if key in perks:
        tun = perks[key]["tunables"]
        for k, v in values.items():
            if k.lower() not in {t.lower() for t in tun}: tun[k] = v

def perks(d):
    return sorted(({"n": p["name"], "d": render(p), "asset": p["image"].rsplit("/", 1)[1], "c": p.get("character")} for p in d.values()),
                  key=lambda p: p["n"].lower())

patch = tricky("versions")["perks"]["version"]
surv_raw, kill_raw = tricky("perks?role=survivor"), tricky("perks?role=killer")
patch_tunables(surv_raw, "BoilOver", RequiredFallHeight=[1.25])
patch_tunables(surv_raw, "WindowsOfOpportunity", VaultSpeed=[10])
patch_tunables(kill_raw, "Sloppy_Butcher", Duration=[90], **{"HemmorhageBoost%": [25]})
surv, kill = perks(surv_raw), perks(kill_raw)
todo = match(surv + kill, wiki_files("IconPerks"), r"^.*?icons?Perks_")
pages = page_images([p["n"] for p in todo])
for p in todo:
    title, files = pages[p["n"]]
    p["file"] = next((f for f in files if "perks" in f.lower() and norm(title.split(":")[-1]) in norm(f)), None)
urls = file_urls([p["file"] for p in todo if p["file"]])
for p in todo:
    p["url"] = urls.get(p["file"])

addons_raw = tricky("addons?role=killer")
killers = []
kchars, schars = tricky("characters?role=killer"), tricky("characters?role=survivor")
for c in kchars.values():
    adds = [{"n": a["name"].strip(), "r": a["rarity"], "asset": a["image"].rsplit("/", 1)[1],
             "d": re.sub(r"\.(?=<b>|[A-Z])", ". ", a["description"].split("<br><br>", 1)[-1])}
            for a in addons_raw.values() if a["bloodweb"] and c["item"] in (a["parents"] or [])]
    killers.append({"n": c["name"], "asset": c["image"].rsplit("/", 1)[1], "a": adds})
strip_port = lambda f: norm(re.sub(r"^(T_UI_)?K\d+_|_Portrait(\.png)?$", "", f))
ports = {strip_port(k): u for pre in ("K", "T_UI_K") for k, u in wiki_files(pre).items() if k.endswith("_Portrait.png")}
for k in killers:
    k["url"] = ports.get(norm(k["n"])) or ports.get(strip_port(k["asset"]))
pages = page_images([k["n"] for k in killers])
want = []
for k in killers:
    files = {norm(re.sub(r"^File:.*?addons?[ _]", "", f, flags=re.I)[:-4]): f for f in pages[k["n"]][1]
             if re.match(r"File:.*?iconAddon", f, re.I)}
    for a in k["a"]:
        key = difflib.get_close_matches(norm(a["n"]), list(files), 1, 0.75) or difflib.get_close_matches(norm(re.sub(r"^.*?addons?_", "", a["asset"], flags=re.I)), list(files), 1, 0.75)
        key = key or [f for f in files if f.startswith(norm(a["n"]))]
        a["file"] = files[key[0]] if key else None
        want.append(a["file"])
urls = file_urls([f for f in want if f])
all_adds = [a for k in killers for a in k["a"]]
for a in all_adds:
    a["url"] = urls.get(a["file"])

strip_sport = lambda f: norm(re.sub(r"^(T_UI_)?S\d+_|_Portrait(\.png)?$", "", f))
sports = {strip_sport(k): u for pre in ("S", "T_UI_S") for k, u in wiki_files(pre).items()
          if k.endswith("_Portrait.png") and "ptb" not in k.lower()}
ascii_ = lambda s: unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
survivors = [{"n": c["name"], "url": sports.get(norm(ascii_(c["name"])))} for c in schars]
for s in survivors:
    if not s["url"]:
        last = norm(ascii_(s["n"]).split()[-1])
        hits = [u for k, u in sports.items() if k.endswith(last)]
        s["url"] = hits[0] if len(hits) == 1 else None
todo = [s for s in survivors if not s["url"]]
if todo:
    pages = page_images([s["n"] for s in todo])
    files = {s["n"]: next((f for f in pages[s["n"]][1] if re.match(r"File:(T UI )?S\d+ .*Portrait\.png$", f) and "ptb" not in f.lower()), None) for s in todo}
    urls = file_urls([f for f in files.values() if f])
    for s in todo:
        s["url"] = urls.get(files[s["n"]])

os.makedirs(ICONS, exist_ok=True)
everything = surv + kill + killers + all_adds + survivors
missing = [x["n"] for x in everything if not x["url"]]
def dl(x):
    name = urllib.parse.unquote(x["url"].split("?")[0].rsplit("/", 1)[1]) if x["url"] else ""
    x["i"] = "icons/" + unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode() if name else ""
    path = os.path.join(out, x["i"])
    if x["url"] and not os.path.exists(path):
        open(path, "wb").write(get(x["url"]))
with ThreadPoolExecutor(8) as ex:
    list(ex.map(dl, everything))

def read_js(path):
    if not os.path.exists(path): return {}
    return {m[1]: json.loads(m[2]) for m in re.finditer(r"^const (\w+) = (.*?);$", open(path, encoding="utf8").read(), re.M | re.S)}

old = read_js(os.path.join(out, "data.js"))

def owner(role, c):
    if role == "surv" and isinstance(c, int) and 0 <= c < len(schars): return schars[c]["name"]
    if role == "killer" and str(c) in kchars: return kchars[str(c)]["name"]

loose = lambda d: re.sub(r"[.,;:!?]+(?=\s|<|$)", "", re.sub(r"\s+", " ", d)).strip()
snap = lambda x, *keys: {k: x[k] for k in ("n", "d", "i") + keys}

def patch_changes():
    ch = {"from": old.get("PATCH"), "to": patch, "date": datetime.date.today().isoformat(),
          "chars": [], "new": {}, "changed": {}, "removed": {}, "addons": {"new": [], "changed": [], "removed": []}}
    for role, key, lst in (("surv", "SURV", surv), ("killer", "KILL", kill)):
        before = {p["n"]: p["d"] for p in old.get(key, [])}
        by_owner = {}
        for p in lst:
            if p["n"] not in before: by_owner.setdefault(owner(role, p["c"]), []).append(snap(p))
        ch["chars"] += [{"n": o, "role": role, "perks": ps, "addons": []} for o, ps in by_owner.items() if o]
        ch["new"][role] = by_owner.get(None, [])
        ch["changed"][role] = [dict(snap(p), old=before[p["n"]]) for p in lst if p["n"] in before and loose(before[p["n"]]) != loose(p["d"])]
        ch["removed"][role] = sorted(before.keys() - {p["n"] for p in lst})
    old_k = {k["n"]: {a["n"]: a["d"] for a in k["a"]} for k in old.get("KILLERS", [])}
    for k in killers:
        if k["n"] not in old_k:
            c = next((c for c in ch["chars"] if c["n"] == k["n"]), None)
            if not c:
                c = {"n": k["n"], "role": "killer", "perks": []}
                ch["chars"].append(c)
            c["addons"] = [snap(a, "r") for a in k["a"]]
            continue
        o = old_k[k["n"]]
        for a in k["a"]:
            if a["n"] not in o: ch["addons"]["new"].append(dict(snap(a, "r"), k=k["n"]))
            elif loose(o[a["n"]]) != loose(a["d"]): ch["addons"]["changed"].append(dict(snap(a, "r"), k=k["n"], old=o[a["n"]]))
        ch["addons"]["removed"] += [{"k": k["n"], "n": n} for n in sorted(o.keys() - {a["n"] for a in k["a"]})]
    for c in ch["chars"]:
        if c["role"] == "killer": c["i"] = next((k["i"] for k in killers if k["n"] == c["n"]), "")
    survs = [c for c in ch["chars"] if c["role"] == "surv"]
    if survs:
        pages = page_images([c["n"] for c in survs])
        files = {c["n"]: next((f for f in pages[c["n"]][1] if f.startswith("File:S") and f.endswith("Portrait.png")
                               and "ptb" not in f.lower() and norm(c["n"]) in norm(f)), None) for c in survs}
        urls = file_urls([f for f in files.values() if f])
        for c in survs:
            x = {"url": urls.get(files[c["n"]])}
            dl(x)
            c["i"] = x["i"]
    return ch

history = old.get("HISTORY", [])
if old and old.get("PATCH") != patch:
    history = [patch_changes()] + history
changes = history[0] if history and history[0]["to"] == patch else None

pick = lambda x, *k: {key: x[key] for key in k}
data = {
    "PATCH": patch,
    "SURV": [dict(pick(p, "n", "d", "i"), o=owner("surv", p["c"])) for p in surv],
    "KILL": [dict(pick(p, "n", "d", "i"), o=owner("killer", p["c"])) for p in kill],
    "SURVIVORS": [pick(s, "n", "i") for s in survivors],
    "KILLERS": [{"n": k["n"], "i": k["i"], "a": [pick(a, "n", "d", "r", "i") for a in k["a"]]} for k in killers],
    "HISTORY": history,
}
js ="".join(f"const {k} = {json.dumps(v, ensure_ascii=False, indent=0)};\n" for k, v in data.items())
open(os.path.join(out, "data.js"), "w", encoding="utf8").write(js)
print("patch", old.get("PATCH", "?"), "->", patch, "|", len(surv), "surv perks,", len(kill), "killer perks,", len(killers), "killers,", len(all_adds), "add-ons; missing icons:", missing)

rules = read_js(os.path.join(out, "rules.js"))["RULES"]
for role, key in (("surv", "SURV"), ("killer", "KILL")):
    r = rules[role]
    in_rules = {n for g in r["oneOf"] for n in g} | {n for a, lst in r["conflicts"] + r["requires"] for n in [a, *lst]}
    before = {p["n"]: p["d"] for p in old.get(key, [])}
    now = {p["n"]: p["d"] for p in data[key]}
    if not before: continue
    for label, names in (("NEW", now.keys() - before.keys()), ("REMOVED", before.keys() - now.keys()),
                         ("CHANGED", {n for n in now.keys() & before.keys() if now[n] != before[n]})):
        for n in sorted(names):
            print(f"{role:6} {label:7} {n}" + ("   <- in rules.js" if n in in_rules else ""))
    for n in sorted(in_rules - now.keys()):
        print(f"{role:6} rules.js names a perk that does not exist: {n}")

old_adds = {(k["n"], a["n"]): a["d"] for k in old.get("KILLERS", []) for a in k["a"]}
new_adds = {(k["n"], a["n"]): a["d"] for k in data["KILLERS"] for a in k["a"]}
add_rules = {(k, n) for k, lst in rules["addons"].items() for a, names in lst for n in [a, *names]}
if old_adds:
    for label, keys in (("NEW", new_adds.keys() - old_adds.keys()), ("REMOVED", old_adds.keys() - new_adds.keys()),
                        ("CHANGED", {x for x in new_adds.keys() & old_adds.keys() if new_adds[x] != old_adds[x]})):
        for k, n in sorted(keys):
            print(f"addon  {label:7} {k}: {n}" + ("   <- in rules.js" if (k, n) in add_rules else ""))
for k, n in sorted(add_rules - new_adds.keys()):
    print(f"addon  rules.js names an add-on that does not exist: {k}: {n}")

verdicts = read_js(os.path.join(out, "verdicts.js")).get("VERDICTS", {})
if changes:
    v = verdicts.get(changes["to"], {})
    todo_v = [f"{r}: {c['n']}" for r in ("surv", "killer") for c in changes["changed"][r] if c["n"] not in v.get(r, {})]
    todo_v += [f"addons: {a['k']}: {a['n']}" for a in changes["addons"]["changed"] if f"{a['k']}: {a['n']}" not in v.get("addons", {})]
    for x in todo_v:
        print("verdicts.js: no buff/nerf/adjusted verdict for", x)
