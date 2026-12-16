"""Public VBK team schedule. Never fetch player details or private data."""
import argparse, datetime as dt, html, json, re
from pathlib import Path
from collect_tournaments import Client, TODAY, six_months, BASE
CLUB=1564
def plain(s):return re.sub(r"\s+"," ",html.unescape(re.sub(r"<[^>]+>"," ",s))).strip()
def league(client,season,sub,group="",age="",region=""):
    b=dict(ageGroupID=str(age),clubID=str(CLUB),leagueGroupID=str(group),leagueGroupTeamID="",leagueMatchID="",playerID="",regionID=str(region),seasonID=str(season),subPage=str(sub),callbackcontextkey=client.key)
    d=json.loads(client.request("/SportsResults/Components/WebService1.asmx/GetLeagueStanding",b,"POST"))["d"]
    print("League response",sub,"group",group,"count",d.get("Count"),"truncated",d.get("ListTruncated"),"htmlLength",len(d.get("Html") or ""),flush=True)
    if not d.get("Html"):raise ValueError("Empty public league response")
    if d.get("ListTruncated") is True and sub!=6:raise ValueError("Truncated public league detail response")
    return d["Html"]
def rows(h):return re.findall(r"<tr\b[^>]*>.*?</tr>",h,re.I|re.S)
def values(row,cl):
    out=[]
    for m in re.finditer(r"<td\b([^>]*)>(.*?)</td>",row,re.I|re.S):
        c=re.search(r"""\bclass\s*=\s*['"]([^'"]*)['"]""",m[1],re.I)
        if c and cl in c[1].split():out.append(plain(m[2]))
    return out
def value(row,cl):return next(iter(values(row,cl)),"")
def vbk(s):return bool(re.fullmatch(r"Vejgaard(?:\s+\d+)?",s,re.I))
def audience(name):
    if re.search(r"\bU\s*\d|ungdom|miniton",name,re.I):return ["Ungdom"]
    if re.search(r"senior|serie|division|danmarksserie|liga|kreds",name,re.I):return ["Senior"]
    return ["Alle i klubben"]
def collect(client,season,start,end):
    overview=league(client,season,6)
    groups={g:(a,r) for g,a,r in re.findall(r"ShowStanding\('2',\s*'"+str(season)+r"',\s*'(\d+)',\s*'(\d+)',\s*'(\d*)'",overview)}
    if not groups:raise ValueError("No VBK league groups")
    out={};unknown=set();counts={}
    for g,(age,region) in sorted(groups.items()):
        standing=league(client,season,2,g,age,region)
        m=re.search(r"<h3\b[^>]*>(.*?)</h3>",standing,re.I|re.S)
        if not m:raise ValueError("Missing group heading "+g)
        name=plain(m[1])
        if not any(vbk(v) for row in rows(standing) for v in values(row,"team1")):raise ValueError("VBK not verified in group "+g)
        aud=audience(name)
        if aud==["Alle i klubben"]:unknown.add(name)
        program=league(client,season,4,g,age,region)
        n=0;encountered=0
        for row in rows(program):
            ts=values(row,"team")
            if len(ts)<2 or not any(vbk(t) for t in ts[:2]):continue
            encountered+=1; dateval=value(row,"time")
            m=re.search(r"\b\d{2}-\d{2}-\d{4}\b",dateval)
            if not m:raise ValueError("Missing scheduled match date in group "+g)
            date=dt.datetime.strptime(m[0],"%d-%m-%Y").date()
            if not start<=date<=end:continue
            mid=value(row,"matchno")
            if not mid.isdigit():raise ValueError("Missing match number")
            tm=re.search(r"\b\d{2}:\d{2}\b",dateval)
            e=dict(id="hold-"+str(season)+"-"+mid,title=ts[0]+" – "+ts[1],category="Holdkamp",audiences=aud,start=str(date),end=str(date),time=tm[0] if tm else "",place=value(row,"venue") or "Ikke oplyst",organizer="VBK",deadline="",url=BASE+"/DBF/Holdturnering/Stilling/",source="BadmintonPlayer",notes=name,area="VBK")
            if e["id"] in out and out[e["id"]]!=e:raise ValueError("Conflicting match record "+mid)
            out[e["id"]]=e;n+=1
        if not encountered:raise ValueError("No VBK matches parsed for group "+g)
        counts[name]=n
    return sorted(out.values(),key=lambda e:(e["start"],e["time"],e["id"])),{"groupCount":len(groups),"groups":counts,"unknownAudience":sorted(unknown)}
def main():
    p=argparse.ArgumentParser();p.add_argument("--out",type=Path,default=Path("data-test/holds.json"));args=p.parse_args()
    client=Client();start=TODAY;end=min(six_months(start),dt.date(start.year+(start.month>=7),6,30))
    es,quality=collect(client,start.year-(start.month<7),start,end)
    print("Future match count:",len(es),"quality:",quality)
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps({"generatedAt":dt.datetime.now(dt.timezone.utc).isoformat(),"from":str(start),"to":str(end),"quality":quality,"events":es},ensure_ascii=False,indent=2),encoding="utf-8")
if __name__=="__main__":main()
