"""Collect verified VBK hold fixtures, publishing event metadata only."""
import json,re,subprocess,tempfile
from pathlib import Path
from datetime import datetime,timezone

out=Path("data/hold-events.json")
with tempfile.TemporaryDirectory() as tmp:
    path=Path(tmp)/"fixtures.json"
    subprocess.run(["pwsh","-NoProfile","-File","scripts/collect_hold.ps1","-OutputPath",str(path)],check=True,timeout=600)
    events=json.loads(path.read_text(encoding="utf-8-sig"))
if not isinstance(events,list) or not events or len(events)>1000:
    raise ValueError("Ugyldigt holdprogram")
if len({e["id"] for e in events})!=len(events):raise ValueError("Dublet af kamp-ID")
for e in events:
    if (set(e)-{"id","title","category","date","endDate","location","time"} or not re.fullmatch(r"bp-match-\d+",e["id"])
        or e["category"]!="Holdkamp" or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",e["date"])
        or e["endDate"]!=e["date"] or not isinstance(e["title"],str)
        or not isinstance(e["location"],str) or (e.get("time") and not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d",e["time"]))):
        raise ValueError("Ugyldig kamp")
feed=dict(kind="vbk-calendar-holds-v1",clubId=1564,complete=True,generatedAt=datetime.now(timezone.utc).isoformat(timespec="seconds"),events=events)
tmp=out.with_suffix(".tmp")
tmp.write_text(json.dumps(feed,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
tmp.replace(out)
print("Godkendte VBK-holdkampe:",len(events))
