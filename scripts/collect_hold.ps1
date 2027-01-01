param([Parameter(Mandatory=$true)][string]$OutputPath)
# Uses the same session and public league calls as VBK-Holdtest.ps1, but only
# administrative event metadata, without match results or player data.
$ErrorActionPreference = 'Stop'
$base='https://badmintonplayer.dk'
$clubId=1564
$zone=[TimeZoneInfo]::FindSystemTimeZoneById('Europe/Copenhagen')
$today=[TimeZoneInfo]::ConvertTimeFromUtc([datetime]::UtcNow,$zone).Date
$Season=$today.Year; if($today.Month -lt 7){$Season--}
$from=[datetime]::new($Season,7,1)
$to=$from.AddYears(1)
$page=Invoke-WebRequest -Uri "$base/" -SessionVariable bpSession
$parts=$page.Content.Split("'")
$contextKey=''
for ($i=0;$i -lt ($parts.Length-1);$i++){if($parts[$i].Contains('CallbackContext')){$contextKey=$parts[$i+1];break}}
if(!$contextKey){throw 'CallbackContext not found'}
$service="$base/SportsResults/Components/WebService1.asmx"
function Get-League($sub,$group='',$age='',$region=''){
 Start-Sleep -Seconds 2
 $body=@{ageGroupID="$age";clubID="$clubId";leagueGroupID="$group";leagueGroupTeamID='';leagueMatchID='';playerID='';regionID="$region";seasonID="$Season";subPage="$sub";callbackcontextkey=$contextKey}
 $r=Invoke-RestMethod -Uri "$service/GetLeagueStanding" -Method Post -WebSession $bpSession -ContentType 'application/json; charset=UTF-8' -Body ($body | ConvertTo-Json -Depth 10)
 if(!$r.d.Html){throw "Empty response: league subpage $sub"}
 return $r.d.Html
}
function Plain([string]$s){return (([Net.WebUtility]::HtmlDecode(($s -replace '<[^>]+>',' '))) -replace '\s+',' ').Trim()}
function Get-Cells($html){
 foreach($m in [regex]::Matches([string]$html,'(?is)<td\b(?<attrs>[^>]*)>(?<body>.*?)</td>')){
   $cls=[regex]::Match($m.Groups['attrs'].Value,'(?i)\bclass\s*=\s*[''"](?<class>[^''"]*)[''"]')
   [pscustomobject]@{class=$cls.Groups['class'].Value;text=(Plain $m.Groups['body'].Value)}
 }
}
function Cell($cells,$name){$v=@($cells|Where-Object {$_.class -match ('(?:^|\s)'+[regex]::Escape($name)+'(?:\s|$)')});if($v.Count){return $v[0].text};return ''}
function VBK($name){return ([string]$name -match '(?i)^Vejgaard(?:\s+\d+)?$')}
$groups=@{};$eventById=@{};$undated=0
$overview=Get-League '6'
$pattern="ShowStanding\('2',\s*'$Season',\s*'(?<g>\d+)',\s*'(?<a>\d+)',\s*'(?<r>\d*)'"
foreach($m in [regex]::Matches($overview,$pattern)){
 $groups[$m.Groups['g'].Value]=@{age=$m.Groups['a'].Value;region=$m.Groups['r'].Value}
}
if(!$groups.Count){throw 'Ingen holdpuljer fundet'}
foreach($g in ($groups.Keys|Sort-Object)){
 $group=$groups[$g]
 $program=Get-League '4' $g $group.age $group.region
 $heading=[regex]::Match($program,'(?is)<h3\b[^>]*>(?<name>.*?)</h3>')
 $groupName=Plain $heading.Groups['name'].Value
 if($groupName -match '^(Kampprogram|Program|Holdkampe)$'){$groupName=''}
 $found=0
 foreach($row in [regex]::Matches($program,'(?is)<tr\b[^>]*>.*?</tr>')){
   $cells=@(Get-Cells $row.Value)
   $teams=@($cells | Where-Object {$_.class -match '\bteam\b'})
   if($teams.Count -lt 2){continue}
   $homeTeam=$teams[0].text;$awayTeam=$teams[1].text
   if(!(VBK $homeTeam) -and !(VBK $awayTeam)){continue}
   $id=Cell $cells 'matchno'
   if($id -notmatch '^\d+$'){continue}
   $found++
   $timeText=(Cell $cells 'time') -replace '[\u2010-\u2015\u2212]','-'
   $md=[regex]::Match($timeText,'\b\d{2}[-/]\d{2}[-/]\d{4}\b')
   if(!$md.Success){
     # Only an explicitly missing date may be skipped. Unexpected formats must abort.
     if($timeText -and $timeText -notmatch '^(?:[-–—]|ikke fastlagt|ikke planlagt|TBD|\d{2}:\d{2})$'){throw "Ukendt datoformat for kamp $id i pulje $g"}
     $undated++;Write-Host "Kamp $id uden fastlagt dato i pulje $g";continue
   }
   $day=[datetime]::ParseExact(($md.Value -replace '/','-'),'dd-MM-yyyy',[cultureinfo]::InvariantCulture)
   if($day -lt $from -or $day -ge $to){continue}
   $title="$homeTeam – $awayTeam"
   if($groupName -and !$title.Contains($groupName)){$title="$groupName · $title"}
   if($title.Length -gt 180){$title=$title.Substring(0,180)}
   $dayText=$day.ToString('yyyy-MM-dd')
   if($eventById.ContainsKey($id) -and $eventById[$id].date -ne $dayText){throw "Modstridende dato for kamp $id"}
   $venue=Cell $cells 'venue'
   if($venue.Length -gt 180){$venue=$venue.Substring(0,180)}
   $clock=[regex]::Match($timeText,'\b(?:[01]\d|2[0-3]):[0-5]\d\b')
   $eventById[$id]=@{id="bp-match-$id";title=$title;category='Holdkamp';date=$dayText;endDate=$dayText;location=$venue;time=$clock.Value}
 }
 if(!$found){throw "Ingen genkendelige VBK-kampe i pulje $g"}
}
$data=@($eventById.Values|Sort-Object date,id)
if(!$data.Count){throw 'Ingen daterede VBK-holdkampe fundet'}
foreach($event in $data){if($event -isnot [System.Collections.IDictionary] -or $event.id -notmatch '^bp-match-\d+$' -or !$event.date){throw 'Ugyldigt arrangementsobjekt i holdfeed'}}
ConvertTo-Json -InputObject $data -Depth 6 | Set-Content -Path $OutputPath -Encoding utf8
Write-Host "Holdpuljer: $($groups.Count), holdkampe: $($data.Count), uden fastlagt dato: $undated"
