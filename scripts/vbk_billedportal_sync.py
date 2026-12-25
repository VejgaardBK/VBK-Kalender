"""Read-only BadmintonPlayer collector for the public, sanitized VBK event-metadata feed.

Only event metadata leaves this process. No player names, identifiers, payment
details, registration rows or account/contact data are written to files or logs.
Any incomplete upstream response aborts publication rather than guessing.
"""
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from pathlib import Path
from collections import defaultdict
import json
import re
import time

import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

BASE = "https://badmintonplayer.dk"
CLUB = 1564
OUT = Path("data/billedportal-events.json")
TODAY = datetime.now(ZoneInfo("Europe/Copenhagen")).date()
SEASON = TODAY.year - (TODAY.month < 7)
START = date(SEASON, 7, 1)
END = date(SEASON + 1, 6, 30)
TOUR_START = max(START, TODAY - timedelta(days=14))
TOUR_END = END
# Modest request rate, no concurrent bursts.
session = requests.Session()
session.mount("https://", HTTPAdapter(max_retries=Retry(
    total=2, connect=2, read=2, status=2, status_forcelist=(500, 502, 503, 504),
    allowed_methods=frozenset(("GET", "POST", "PATCH")), backoff_factor=1,
    respect_retry_after_header=True,
)))

def request(method, path, **kwargs):
    time.sleep(.2)
    res = session.request(method, BASE + path, timeout=(15, 30), **kwargs)
    res.raise_for_status()
    return res

def clean(value, max_length=180):
    return " ".join(str(value or "").split())[:max_length]

def iso(value):
    return date.fromisoformat(str(value)[:10]).isoformat()

def row_date(value):
    found = re.search(r"\b\d{2}-\d{2}-\d{4}\b", value)
    if not found:
        raise ValueError("VBK holdkamp mangler genkendelig dato")
    return datetime.strptime(found.group(), "%d-%m-%Y").date()

def vbk_team(name):
    # Club-filtered overview; exact club team label used in the existing report.
    return bool(re.fullmatch(r"Vejgaard(?:\s+\d+)?", name.strip(), re.I))

def get_holds():
    import subprocess
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "hold.json"
        subprocess.run(["pwsh", "-NoProfile", "-File", "scripts/vbk_billedportal_hold.ps1",
                        "-OutputPath", str(target)], check=True, timeout=600)
        rows=json.loads(target.read_text(encoding="utf-8-sig"))
    if not isinstance(rows,list) or not rows:
        raise ValueError("Ingen verificerede VBK-holdkampe")
    return rows

def get_tournament_inventory():
    admins,classes={},{}
    first=0
    size=100
    while True:
        params=dict(seasonId=SEASON,ageGroupList=[],classIdList=[],clubIds=[],geoRegionIdList=None,
                    regionIdList=None,firstRow=first,maxCount=size,tournamentDatesSearch=0,
                    dateFrom=TOUR_START.isoformat()+"T00:00:00.000",
                    dateTo=TOUR_END.isoformat()+"T23:59:59.999",playerId=None)
        data=request("PATCH","/api/Tournament",json=params).json()
        batch=data.get("tournamentAdmins")
        rs=data.get("tournaments")
        if not isinstance(batch,list) or not isinstance(rs,list):
            raise ValueError("Turneringsoversigten har ændret format")
        new=0
        for entry in batch:
            key=int(entry["tournamentID"])
            if key not in admins: new+=1
            admins[key]=entry
        for entry in rs:
            key=int(entry["tournamentClassID"])
            if key in classes and int(classes[key]["tournamentID"])!=int(entry["tournamentID"]):
                raise ValueError("Dublet af række-ID")
            classes[key]=entry
        if batch and not new:
            raise ValueError("Turneringsoversigten gentager en tidligere side")
        first += len(batch)
        if len(batch)<size: break
        if first>2500: raise ValueError("Uventet stor turneringsoversigt")
    if not admins or not classes:
        raise ValueError("Ingen stævneoversigt fundet; afbryder som sikkerhed")
    return admins,classes

def get_tournaments():
    admins,classes=get_tournament_inventory()
    selected_by_tournament=defaultdict(list)
    checked=0; relevant=0
    for cid,row in sorted(classes.items()):
        tid=int(row["tournamentID"])
        admin=admins.get(tid)
        if not admin: raise ValueError("Række uden kendt turnering")
        start=iso(row.get("classDateFrom") or admin.get("dateFrom"))
        end=iso(row.get("classDateTo") or admin.get("dateTo") or start)
        if date.fromisoformat(end)<TOUR_START or date.fromisoformat(start)>TOUR_END: continue
        relevant+=1
        data=request("GET","/api/Tournament/tournamentregistrationsbyclass",params={"tournamentClassId":cid}).json()
        if not isinstance(data,list):
            raise ValueError("Deltagerlisten mangler eller har ændret format (række "+str(cid)+")")
        checked+=1
        confirmed=False
        for reg in data:
            # Do not log or persist the individual registration objects.
            if not isinstance(reg,dict) or not all(k in reg for k in ("clubId","completed","deleted","tournamentClassId")):
                raise ValueError("Deltagerlisten mangler nødvendige felter")
            if int(reg["tournamentClassId"])!=cid:
                raise ValueError("Deltagerlisten svarer på en forkert række")
            if str(reg["clubId"])==str(CLUB) and reg["deleted"] is False and reg["completed"] is True:
                confirmed=True
        if confirmed:
            selected_by_tournament[tid].append((start,end))
        if checked%100==0: print(f"Kontrolleret {checked} deltagerlister",flush=True)
    if checked!=relevant or checked==0:
        raise ValueError("Stævnedata er ikke fuldt kontrolleret")
    output=[]
    for tid,spans in sorted(selected_by_tournament.items()):
        admin=admins[tid]
        club=clean(admin.get("clubName"))
        title=clean(admin.get("title")) or ("Stævne i "+club if club else "Stævne "+str(tid))
        output.append(dict(id="bp-tournament-"+str(tid),title=clean(title),category="Stævne",
                           date=min(s[0] for s in spans),endDate=max(s[1] for s in spans),
                           location=""))
    print(f"Stævner i perioden: {len(admins)}, kontrollerede rækker: {checked}, VBK-stævner: {len(output)}",flush=True)
    return output

def main():
    hold=get_holds()
    tournament=get_tournaments()
    events=sorted(hold+tournament,key=lambda v:(v["date"],v["category"],v["id"]))
    if len(events)>800 or len(events)!=len({v["id"] for v in events}):
        raise ValueError("Ugyldigt antal eller dublet i feed")
    events=[{k:v[k] for k in ("id","title","date","endDate","location","category")} for v in events]
    feed=dict(kind="vbk-billedportal-v1",clubId=CLUB,complete=True,
              generatedAt=datetime.now(timezone.utc).isoformat(timespec="seconds"),
              tournamentFrom=TOUR_START.isoformat(),tournamentTo=TOUR_END.isoformat(),events=events)
    OUT.parent.mkdir(exist_ok=True,parents=True)
    temporary=OUT.with_suffix(".tmp")
    temporary.write_text(json.dumps(feed,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    temporary.replace(OUT)
    print("Færdigt VBK-feed:",len(events),"arrangementer",flush=True)

if __name__=="__main__":
    main()
