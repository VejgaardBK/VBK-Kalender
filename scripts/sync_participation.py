"""Verify participation in the calendar's closed BadmintonPlayer tournaments.
Only tournament IDs, status, deadline and timestamp are published. Never copy player records.
Unknown, incomplete, or failed responses do not convert into a negative result.
"""
import json, re, time
from pathlib import Path
from datetime import datetime, date, timezone
from zoneinfo import ZoneInfo
from urllib.request import Request, urlopen
from urllib.parse import urlencode

CLUB = 1564
BASE = "https://badmintonplayer.dk"
OUT = Path("data/participation.json")
TODAY = datetime.now(ZoneInfo("Europe/Copenhagen")).date().isoformat()

def request(method, path, **kwargs):
    time.sleep(.2)
    url = BASE + path
    if "params" in kwargs: url += "?" + urlencode(kwargs["params"])
    body = json.dumps(kwargs["json"]).encode() if "json" in kwargs else None
    req = Request(url, data=body, method=method, headers={"Content-Type":"application/json; charset=UTF-8"} if body else {})
    with urlopen(req, timeout=60) as res:
        return json.loads(res.read().decode("utf-8-sig"))

def calendar_events():
    html = Path("index.html").read_text(encoding="utf-8")
    match = re.search(r'<script id="data" type="application/json">(.*?)</script>', html, re.S)
    if not match:
        raise ValueError("Kalenderdata mangler")
    return [e for e in json.loads(match[1]) if e.get("category") == "Stævne"
            and re.fullmatch(r"bp-\d+", e.get("id","")) and e.get("deadline")
            and e["deadline"] < TODAY and e.get("end", e["start"]) >= TODAY]

def inventory(start, end):
    admins, classes = {}, {}
    season = int(start[:4]) - (int(start[5:7]) < 7)
    offset = 0
    while True:
        params = dict(seasonId=season, ageGroupList=[], classIdList=[], clubIds=[],
                      geoRegionIdList=None, regionIdList=None, firstRow=offset, maxCount=100,
                      tournamentDatesSearch=0, dateFrom=start+"T00:00:00.000",
                      dateTo=end+"T23:59:59.999", playerId=None)
        data = request("PATCH", "/api/Tournament", json=params)
        batch, rows, count = data["tournamentAdmins"], data["tournaments"], data["count"]
        if not isinstance(batch, list) or not isinstance(rows, list) or type(count) is not int:
            raise ValueError("Ugyldigt stævnekatalog")
        for a in batch:
            tid = int(a["tournamentID"])
            if tid in admins: raise ValueError("Gentaget stævneside")
            admins[tid] = a
        for c in rows:
            cid = int(c["tournamentClassID"])
            if cid in classes and int(classes[cid]["tournamentID"]) != int(c["tournamentID"]):
                raise ValueError("Dublet af række-ID")
            classes[cid] = c
        offset += len(batch)
        if offset >= count: break
        if not batch or offset > 2500: raise ValueError("Ufuldstændigt stævnekatalog")
    if len(admins) != count or any(int(c["tournamentID"]) not in admins for c in classes.values()):
        raise ValueError("Ufuldstændigt stævnekatalog")
    return admins, classes

def participation(rows, get):
    if not rows: raise ValueError("Ingen verificerede rækker")
    present = False
    for cid in rows:
        registrations = get(cid)
        if not isinstance(registrations,list): raise ValueError("Ugyldig deltagerliste")
        for reg in registrations:
            if not isinstance(reg,dict) or not all(k in reg for k in ("clubId","completed","deleted","tournamentClassId")):
                raise ValueError("Deltagerlisten mangler felter")
            if int(reg["tournamentClassId"]) != cid or type(reg["completed"]) is not bool or type(reg["deleted"]) is not bool:
                raise ValueError("Ugyldig række eller status")
            if str(reg["clubId"]) == str(CLUB) and reg["completed"] and not reg["deleted"]:
                present = True
    return "present" if present else "none"

def fetch_reg(cid):
    return request("GET","/api/Tournament/tournamentregistrationsbyclass",params={"tournamentClassId":cid})

def main():
    feed = json.loads(OUT.read_text(encoding="utf-8"))
    if feed.get("kind") != "vbk-calendar-participation-v1" or feed.get("clubId") != CLUB:
        raise ValueError("Ugyldigt kalenderfeed")
    events = calendar_events()
    if not events:
        print("Ingen kommende stævner med udløbet frist.")
        return
    # Group by season so year/season transitions cannot alter the catalog lookup.
    seasons = {}
    for e in events:
        d = date.fromisoformat(e["start"])
        seasons.setdefault(d.year-(d.month<7), []).append(e)
    errors = 0
    for group in seasons.values():
        admins, classes = inventory(min(e["start"] for e in group), max(e.get("end",e["start"]) for e in group))
        for e in group:
            tid = int(e["id"][3:])
            a = admins.get(tid)
            try:
                # Match stable ID and current registration deadline. A changed date is not a negative result.
                if not a or str(a.get("lastRegistration",""))[:10] != e["deadline"]:
                    raise ValueError("Stævne eller deadline matcher ikke")
                if str(a.get("dateFrom",""))[:10] != e["start"] or str(a.get("dateTo") or a.get("dateFrom",""))[:10] != e.get("end",e["start"]):
                    raise ValueError("Stævnedato matcher ikke")
                rows = [cid for cid,c in classes.items() if int(c["tournamentID"]) == tid]
                state = participation(rows, fetch_reg)
                feed["events"][e["id"]] = dict(state=state, deadline=e["deadline"],
                    checkedAt=datetime.now(timezone.utc).isoformat(timespec="seconds"))
                print(e["id"],state,flush=True)
            except Exception:
                errors += 1
                print(e["id"],"ikke verificeret; tidligere status bevares",flush=True)
    tmp = OUT.with_suffix(".tmp")
    tmp.write_text(json.dumps(feed,ensure_ascii=False,indent=2)+"\n", encoding="utf-8")
    tmp.replace(OUT)
    if errors: print("Ikke verificerede stævner:",errors)

if __name__ == "__main__":
    main()
