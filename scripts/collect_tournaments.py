"""Public tournament schedule only; no personal registrations."""
import argparse, calendar, datetime as dt, html, http.cookiejar, json, re, time
from collections import defaultdict, Counter
from urllib.request import build_opener, HTTPCookieProcessor, Request
from urllib.parse import urljoin, urlsplit
from pathlib import Path
from zoneinfo import ZoneInfo
BASE = "https://badmintonplayer.dk"
TODAY = dt.datetime.now(ZoneInfo("Europe/Copenhagen")).date()
class Client:
    def __init__(self):
        self.opener = build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.key = re.search(r"SR_CallbackContext\s*=\s*'([^']+)'", self.request("/")).group(1)
    def request(self, path, body=None, method="GET"):
        if body is not None:
            time.sleep(2)
        req = Request(BASE+path, data=json.dumps(body).encode() if body is not None else None, method=method,
                      headers={"Content-Type":"application/json; charset=UTF-8"} if body is not None else {})
        with self.opener.open(req, timeout=60) as response:
            return response.read().decode("utf-8-sig")
    def inventory(self, start, end):
        admins, classes = {}, {}
        season = start.year - (start.month < 7)
        offset = 0
        while True:
            b = dict(seasonId=season, ageGroupList=[], classIdList=[], clubIds=[], geoRegionIdList=None,
                regionIdList=None, firstRow=offset, maxCount=100, tournamentDatesSearch=0,
                dateFrom=str(start)+"T00:00:00.000", dateTo=str(end)+"T23:59:59.999", playerId=None)
            data = json.loads(self.request("/api/Tournament", b, "PATCH"))
            batch = data["tournamentAdmins"]
            count = data["count"]
            if not isinstance(batch, list) or type(count) is not int:
                raise ValueError("Ugyldig sæsonplan")
            for a in batch:
                if a["tournamentID"] in admins: raise ValueError("Gentaget side")
                admins[a["tournamentID"]] = a
            for c in data["tournaments"]:
                classes[c["tournamentClassID"]] = c
            offset += len(batch)
            if offset >= count: break
            if not batch: raise ValueError("Ufuldstændig sæsonplan")
        if len(admins) != count or any(c["tournamentID"] not in admins for c in classes.values()):
            raise ValueError("Ufuldstændigt stævnekatalog")
        return admins, classes

def day(s):
    return dt.date.fromisoformat(s[:10])
def six_months(d):
    y,m=divmod(d.year*12+d.month-1+6,12)
    return dt.date(y,m+1,min(d.day,calendar.monthrange(y,m+1)[1]))
def public_text(s):
    return html.unescape(re.sub(r"<[^>]+>","",str(s or ""))).strip()
KNOWN={"gug","svenstrup","støvring","brønderslev","gistrup lkb","lkb gistrup","aalborg triton","aars","lindholm","skalborg sk","skalborg"}
CANDIDATES=("aalborg","vejgaard","st. restrup","store restrup","hjallerup","dronninglund","nørresundby","vodskov","nibe","aabybro","åbybro","biersted","pandrup","jetsmark","sulsted","vestbjerg","hjørring","løgstør","hals","gistrup","klarup","gandrup","skørping","rebbild","rebild","arden","sæby","dall","farsø")
def area(name,title):
    k=name.casefold()
    return "Nærområde" if k in KNOWN else "Muligt nærområde" if any(x in (k+" "+title.casefold()) for x in CANDIDATES) else "Øvrige stævner"
def safe_link(a):
    for l in a.get("tournamentLink",[]) or []:
        if l.get("tournamentLinkType")==1 and l.get("link"):
            link=urljoin(BASE,l["link"]); p=urlsplit(link)
            if p.scheme=="https" and p.netloc=="badmintonplayer.dk" and p.path.startswith("/DBF/Turnering/"): return link
    return BASE+"/DBF/Turnering/TilmeldTurnering/"
def events(admins,classes,start,end):
    grouped=defaultdict(list); states=Counter()
    for c in classes.values():
        age=str(c.get("ageGroupCode","")).upper()
        if not (re.match(r"^U\d",age) or age=="SEN"):continue
        states[str(c.get("tournamentState"))]+=1
        if c.get("tournamentState")!=2 or not c.get("classCode"):continue
        a,b=day(c["classDateFrom"]),day(c["classDateTo"])
        if b<a:raise ValueError("Invalid class range")
        if b>=start and a<=end:grouped[c["tournamentID"]].append(c)
    out=[]
    for tid,cs in grouped.items():
        a=admins[tid]; organizer=public_text(a["clubName"]);title=public_text(a.get("title")) or "Stævne i "+organizer
        if not organizer:raise ValueError("Missing organizer")
        bydate=defaultdict(lambda:defaultdict(set)); audience=set()
        for c in cs:
            age=c["ageGroupCode"].upper();audience.add("Senior" if age=="SEN" else "Ungdom")
            bydate[day(c["classDateFrom"]),day(c["classDateTo"])][age].add(str(c["classCode"]))
        spans=[dict(start=str(d1),end=str(d2),ranks=", ".join(k+" "+",".join(sorted(v)) for k,v in sorted(ages.items()))) for (d1,d2),ages in sorted(bydate.items())]
        first,last=day(a["dateFrom"]),day(a["dateTo"])
        if last<first:raise ValueError("Invalid tournament range")
        if last<start or first>end:continue
        out.append(dict(id="bp-"+str(tid),title=title,category="Stævne",audiences=sorted(audience),start=str(first),end=str(last),place=organizer,organizer=organizer,deadline=str(day(a["lastRegistration"])) if a.get("lastRegistration") else "",url=safe_link(a),source="BadmintonPlayer",notes="Se invitationen for nøjagtigt spillested og spilledage.",classes=spans,area=area(organizer,title)))
    return sorted(out,key=lambda e:(e["start"],e["title"],e["id"])),dict(states)
def validate(es):
    ids=set(); allowed={"id","title","category","audiences","start","end","place","organizer","deadline","url","source","notes","classes","area"}
    for e in es:
        if set(e)!=allowed or e["id"] in ids or not e["title"] or day(e["end"])<day(e["start"]) or not e["audiences"]:raise ValueError("Invalid public event")
        if urlsplit(e["url"]).netloc!="badmintonplayer.dk":raise ValueError("Unexpected URL")
        ids.add(e["id"])
        for c in e["classes"]:
            if set(c)!={"start","end","ranks"} or day(c["end"])<day(c["start"]):raise ValueError("Invalid class")
def main():
    p=argparse.ArgumentParser();p.add_argument("--out",type=Path,default=Path("data-test/tournaments.json"));args=p.parse_args()
    start=TODAY;end=six_months(start);client=Client();a={};c={};d=start
    while d<=end:
        stop=min(end,dt.date(d.year+(d.month>=7),6,30));aa,cc=client.inventory(d,stop);a.update(aa);c.update(cc);d=stop+dt.timedelta(days=1)
    es,states=events(a,c,start,end);validate(es)
    if not es:raise ValueError("No published tournament records")
    print("Inventory:",len(a),"tournaments,",len(c),"classes; state counts:",states)
    print("Public events:",len(es),"area:",dict(Counter(e["area"] for e in es)),"audiences:",dict(Counter("/".join(e["audiences"]) for e in es)))
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps({"generatedAt":dt.datetime.now(dt.timezone.utc).isoformat(),"from":str(start),"to":str(end),"events":es},ensure_ascii=False,indent=2),encoding="utf-8")
if __name__=="__main__":main()
