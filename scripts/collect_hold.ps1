param(
    [datetime]$From = [datetime]::MinValue,
    [int]$Season = 0
)

$ErrorActionPreference = 'Stop'
$base = 'https://badmintonplayer.dk'
$clubId = 1564
$folder = 'data-test'

New-Item -ItemType Directory -Path $folder -Force | Out-Null

# ==========================================
# DATO OG SAESON
# ==========================================

$zone = [TimeZoneInfo]::FindSystemTimeZoneById('Europe/Copenhagen')
$today = [TimeZoneInfo]::ConvertTimeFromUtc(
    [datetime]::UtcNow, $zone
).Date

if ($From -eq [datetime]::MinValue) { $From = $today }
$From = $From.Date
$To = $From.AddMonths(6).AddDays(1)
$seasonEnd = if ($From.Month -ge 7) { [datetime]::new($From.Year + 1,7,1) } else { [datetime]::new($From.Year,7,1) }
if ($To -gt $seasonEnd) { $To = $seasonEnd }

if (!$Season) {
    $Season = $From.Year

    if ($From.Month -lt 7) {
        $Season--
    }
}

Write-Host "Periode: $From - $($To.AddDays(-1))"
Write-Host "Saeson: $Season"
Write-Host "Klub-ID: $clubId"

# ==========================================
# FORBINDELSE
# ==========================================

$page = Invoke-WebRequest `
    -Uri "$base/" `
    -SessionVariable bpSession

$parts = $page.Content.Split("'")
$contextKey = ''

for ($i = 0; $i -lt ($parts.Length - 1); $i++) {

    if ($parts[$i].Contains('CallbackContext')) {
        $contextKey = $parts[$i + 1]
        break
    }
}

if (!$contextKey) {
    throw 'CallbackContext not found'
}

$service = "$base/SportsResults/Components/WebService1.asmx"

function Invoke-BP($method, $body) {

    Start-Sleep -Seconds 2
    $body.callbackcontextkey = $contextKey

    $r = Invoke-RestMethod `
        -Uri "$service/$method" `
        -Method Post `
        -WebSession $bpSession `
        -ContentType 'application/json; charset=UTF-8' `
        -Body ($body | ConvertTo-Json -Depth 10)

    if (!$r.d.Html) {
        throw "Empty response: $method"
    }

    return $r.d
}

function Get-League(
    $sub,
    $group = '',
    $age = '',
    $region = '',
    $match = ''
) {

    return Invoke-BP 'GetLeagueStanding' @{
        ageGroupID = "$age"
        clubID = "$clubId"
        leagueGroupID = "$group"
        leagueGroupTeamID = ''
        leagueMatchID = "$match"
        playerID = ''
        regionID = "$region"
        seasonID = "$Season"
        subPage = "$sub"
    }
}

# ==========================================
# HJAELPEFUNKTIONER
# ==========================================

function Get-PlainText($html) {

    $value = [System.Net.WebUtility]::HtmlDecode(
        ([string]$html -replace '<[^>]+>', ' ')
    )

    $value = $value -replace '[\u2010-\u2015\u2212]', '-'
    $value = $value -replace '\s+', ' '

    return $value.Trim()
}

function Get-Cells($html) {

    foreach ($cell in [regex]::Matches(
        [string]$html,
        '(?is)<td\b(?<attrs>[^>]*)>(?<body>.*?)</td>'
    )) {

        $classMatch = [regex]::Match(
            $cell.Groups['attrs'].Value,
            '(?i)\bclass\s*=\s*[''"](?<class>[^''"]*)[''"]'
        )

        [pscustomobject]@{
            class = $classMatch.Groups['class'].Value
            text = Get-PlainText $cell.Groups['body'].Value
            html = $cell.Groups['body'].Value
        }
    }
}

function Get-CellText($cells, $className) {

    $pattern = '(?:^|\s)' +
        [regex]::Escape($className) +
        '(?:\s|$)'

    $found = @(
        $cells | Where-Object {
            $_.class -match $pattern
        }
    )

    if ($found.Count) {
        return $found[0].text
    }

    return ''
}

function Test-VBKTeam($name) {

    return (
        [string]$name -match '(?i)^Vejgaard(?:\s+\d+)?$'
    )
}

function Save-Response($name, $response) { } # No raw responses stored.

function Get-Score($value) {

    $m = [regex]::Match(
        [string]$value,
        '^\s*(?<home>\d+)\s*-\s*(?<away>\d+)\s*$'
    )

    if (!$m.Success) {
        return $null
    }

    return @{
        home = [int]$m.Groups['home'].Value
        away = [int]$m.Groups['away'].Value
    }
}

# ==========================================
# NYT: KORREKTE PULJENAVNE
# ==========================================

function Get-GroupName($html) {

    $heading = [regex]::Match(
        [string]$html,
        '(?is)<h3\b[^>]*>(?<name>.*?)</h3>'
    )

    if ($heading.Success) {
        return Get-PlainText $heading.Groups['name'].Value
    }

    return ''
}

# ==========================================
# DATA
# ==========================================

$groups = @{}
$groupResults = @()
$teamMatches = @{}
$standings = @()
$errors = @()
$warnings = @()

function Save-Summary {
    $out = @(
        foreach ($m in $teamMatches.Values | Sort-Object date,time,matchId) {
            $aud = if ($m.groupName -match '(?i)\bU\s*\d|ungdom|miniton') { "Ungdom" } elseif ($m.groupName -match '(?i)senior|serie|division|danmarksserie|liga|kreds') { "Senior" } else { "Alle i klubben" }
            @{
                id = "hold-$Season-$($m.matchId)"
                title = "$($m.homeTeam) – $($m.awayTeam)"
                category = "Holdkamp"
                audiences = @($aud)
                start = $m.date
                end = $m.date
                time = $m.time
                place = if ($m.venue) { $m.venue } else { "Ikke oplyst" }
                organizer = "VBK"
                deadline = ""
                url = "$base/DBF/Holdturnering/Stilling/"
                source = "BadmintonPlayer"
                notes = $m.groupName
                area = "VBK"
            }
        }
    )
    @{
        generatedAt = [datetime]::UtcNow.ToString('o')
        from = $From.ToString('yyyy-MM-dd')
        to = $To.AddDays(-1).ToString('yyyy-MM-dd')
        events = $out
        groupsFound = $groups.Count
        groupsChecked = $groupResults.Count
        errors = @($errors).Count
        warnings = @($warnings).Count
    } | ConvertTo-Json -Depth 10 | Set-Content "$folder/holds.tmp" -Encoding UTF8
    Move-Item "$folder/holds.tmp" "$folder/holds.json" -Force
}

Save-Summary

try {

    # ======================================
    # HOLDOVERSIGT
    # ======================================

    Write-Host 'HENTER HOLDOVERSIGT'

    $overview = Get-League '6'

    Save-Response 'holdoversigt' $overview

    $pattern = "ShowStanding\('2',\s*'$Season',\s*'(?<g>\d+)',\s*'(?<a>\d+)',\s*'(?<r>\d*)'"

    foreach ($m in [regex]::Matches(
        $overview.Html,
        $pattern
    )) {

        $groupId = $m.Groups['g'].Value

        $groups[$groupId] = @{
            groupId = $groupId
            age = $m.Groups['a'].Value
            region = $m.Groups['r'].Value
        }
    }

    Write-Host "Fundne holdpuljer: $($groups.Count)"

    if (!$groups.Count) {
        throw 'Ingen holdpuljer fundet'
    }

    Save-Summary

    # ======================================
    # GENNEMGAA HOLDPULJER
    # ======================================

    foreach ($g in ($groups.Keys | Sort-Object)) {

        Write-Host "Undersoeger holdpulje $g"

        $group = $groups[$g]

        $groupData = @{
            groupId = $g
            age = $group.age
            region = $group.region
            groupName = ''
            standingsFetched = $false
            standingsValidated = $false
            matchesFetched = $false
            matchesInPeriod = 0
            vbkTeams = @()
            errors = @()
        }

        # ==================================
        # PULJESTILLING
        # ==================================

        try {

            $standing = Get-League `
                '2' `
                $g `
                $group.age `
                $group.region

            Save-Response "pulje-$g-stilling" $standing

            $groupData.standingsFetched = $true

            $groupData.groupName = Get-GroupName $standing.Html

            if (!$groupData.groupName) {
                throw "Puljenavn mangler: $g"
            }

            Write-Host "Pulje: $($groupData.groupName)"

            $tableRows = @()

            foreach ($row in [regex]::Matches(
                $standing.Html,
                '(?is)<tr\b[^>]*>.*?</tr>'
            )) {

                $cells = @(Get-Cells $row.Value)

                if ($cells.Count -lt 7) {
                    continue
                }

                # NYT: BadmintonPlayer bruger team1

                if ($cells[1].class -notmatch '(?:^|\s)team1(?:\s|$)') {
                    continue
                }

                if ($cells[0].text -notmatch '^\d+$') {
                    throw "Ugyldig placering i pulje $g"
                }

                if (
                    $cells[2].text -notmatch '^\d+$' -or
                    $cells[3].text -notmatch '^\d+$' -or
                    $cells[6].text -notmatch '^-?\d+$'
                ) {
                    throw "Ugyldige stillingstal i pulje $g"
                }

                $teamName = $cells[1].text
                $isVBK = Test-VBKTeam $teamName

                $rawPosition = [int]$cells[0].text
                $played = [int]$cells[2].text

                $position = $null

                if ($played -gt 0 -and $rawPosition -gt 0) {
                    $position = $rawPosition
                }

                $entry = @{
                    position = $position
                    rawPosition = $rawPosition
                    team = $teamName
                    played = $played
                    won = [int]$cells[3].text
                    score = $cells[4].text
                    sets = $cells[5].text
                    points = [int]$cells[6].text
                    extraPoints = $null
                    hasPlayed = ($played -gt 0)
                    isVBK = $isVBK
                }

                if ($cells.Count -gt 7) {
                    $entry.extraPoints = $cells[7].text
                }

                $tableRows += $entry

                if ($isVBK) {

                    $groupData.vbkTeams += $teamName

                    Write-Host (
                        "$teamName | placering: $position | " +
                        "kampe: $played | point: $($entry.points)"
                    )
                }
            }

            # NYT: Manglende stillinger er en fejl

            if (!$tableRows.Count) {
                throw "Ingen placeringer afkodet i pulje $g"
            }

            if (!$groupData.vbkTeams.Count) {
                throw "Intet VBK-hold identificeret i pulje $g"
            }

            $groupData.standingsValidated = $true

            $standings += @{
                groupId = $g
                groupName = $groupData.groupName
                age = $group.age
                region = $group.region
                fetchedAt = [datetime]::UtcNow.ToString('o')
                historicalSnapshot = $false
                teamCount = $tableRows.Count
                rows = $tableRows
            }

        } catch {

            $message = "Puljestilling $g : $($_.Exception.Message)"

            $errors += $message
            $groupData.errors += $message

            Write-Warning $message
        }

        # ==================================
        # KAMPPROGRAM
        # ==================================

        try {

            $program = Get-League `
                '4' `
                $g `
                $group.age `
                $group.region

            Save-Response "pulje-$g-kampprogram" $program

            $groupData.matchesFetched = $true

            foreach ($row in [regex]::Matches(
                $program.Html,
                '(?is)<tr\b[^>]*>.*?</tr>'
            )) {

                $cells = @(Get-Cells $row.Value)

                $teamCells = @(
                    $cells | Where-Object {
                        $_.class -match '\bteam\b'
                    }
                )

                if ($teamCells.Count -lt 2) {
                    continue
                }

                $homeTeam = $teamCells[0].text
                $awayTeam = $teamCells[1].text

                $homeVBK = Test-VBKTeam $homeTeam
                $awayVBK = Test-VBKTeam $awayTeam

                if (!$homeVBK -and !$awayVBK) {
                    continue
                }

                $timeText = Get-CellText $cells 'time'

                $dateMatch = [regex]::Match(
                    $timeText,
                    '\b\d{2}-\d{2}-\d{4}\b'
                )

                if (!$dateMatch.Success) {

                    $warnings += "Dato kunne ikke afkodes: $g / $timeText"
                    continue
                }

                $date = [datetime]::ParseExact(
                    $dateMatch.Value,
                    'dd-MM-yyyy',
                    [cultureinfo]::InvariantCulture
                )

                if ($date -lt $From -or $date -ge $To) {
                    continue
                }

                $time = [regex]::Match(
                    $timeText,
                    '\b\d{2}:\d{2}\b'
                ).Value

                $matchId = Get-CellText $cells 'matchno'

                if ($matchId -notmatch '^\d+$') {

                    $errors += "Ugyldigt kamp-ID: $g / $matchId"
                    continue
                }

                if ($teamMatches.ContainsKey($matchId)) {
                    continue
                }

                # ==================================
                # RESULTAT OG POINT
                # ==================================

                $rawScore = Get-CellText $cells 'score'
                $rawPoints = Get-CellText $cells 'points'
                $venue = Get-CellText $cells 'venue'
                $walkover = Get-CellText $cells 'wo'

                $score = Get-Score $rawScore
                $points = Get-Score $rawPoints

                $vbkScore = $null
                $opponentScore = $null
                $vbkPoints = $null
                $opponentPoints = $null

                $status = 'pending'
                $outcome = 'pending'
                $internalMatch = ($homeVBK -and $awayVBK)

                if ($homeVBK) {

                    $vbkTeam = $homeTeam
                    $opponent = $awayTeam
                    $side = 'home'

                } else {

                    $vbkTeam = $awayTeam
                    $opponent = $homeTeam
                    $side = 'away'
                }

                if ($null -ne $score) {

                    $status = 'reported'

                    if ($homeVBK) {
                        $vbkScore = $score.home
                        $opponentScore = $score.away
                    } else {
                        $vbkScore = $score.away
                        $opponentScore = $score.home
                    }

                    if ($internalMatch) {
                        $outcome = 'internal'
                    } elseif ($vbkScore -gt $opponentScore) {
                        $outcome = 'win'
                    } elseif ($vbkScore -lt $opponentScore) {
                        $outcome = 'loss'
                    } else {
                        $outcome = 'draw'
                    }

                } elseif (
                    $rawScore -and
                    $rawScore -ne '-'
                ) {

                    $warnings += "Ukendt resultatformat: $matchId / $rawScore"
                }

                if ($null -ne $points) {

                    if ($homeVBK) {
                        $vbkPoints = $points.home
                        $opponentPoints = $points.away
                    } else {
                        $vbkPoints = $points.away
                        $opponentPoints = $points.home
                    }
                }

                # ==================================
                # GEM HOLDKAMP
                # ==================================

                $entry = @{
                    matchId = $matchId
                    groupId = $g
                    groupName = $groupData.groupName
                    age = $group.age
                    region = $group.region
                    date = $date.ToString('yyyy-MM-dd')
                    time = $time
                    homeTeam = $homeTeam
                    awayTeam = $awayTeam
                    vbkTeam = $vbkTeam
                    opponent = $opponent
                    vbkSide = $side
                    homeScore = $null
                    awayScore = $null
                    vbkScore = $vbkScore
                    opponentScore = $opponentScore
                    vbkPoints = $vbkPoints
                    opponentPoints = $opponentPoints
                    rawScore = $rawScore
                    rawPoints = $rawPoints
                    venue = $venue
                    walkover = $walkover
                    internalMatch = $internalMatch
                    status = $status
                    outcome = $outcome
                    detailFetched = $false
                }

                if ($null -ne $score) {

                    $entry.homeScore = $score.home
                    $entry.awayScore = $score.away
                }

                $teamMatches[$matchId] = $entry

                $groupData.matchesInPeriod++

                Write-Host (
                    "$($entry.date) | $vbkTeam - $opponent | " +
                    "$vbkScore-$opponentScore | $outcome"
                )

                Save-Summary

                # ==================================
                # KAMPDETALJER
                # ==================================

                if ($false) { # Never fetch player-level match details.

                    try {

                        $detail = Get-League `
                            '5' `
                            $g `
                            $group.age `
                            $group.region `
                            $matchId

                        Save-Response "holdkamp-$matchId" $detail

                        $entry.detailFetched = $true

                    } catch {

                        $warnings += (
                            "Kampdetaljer $matchId : " +
                            $_.Exception.Message
                        )
                    }
                }
            }

        } catch {

            $message = "Kampprogram $g : $($_.Exception.Message)"

            $errors += $message
            $groupData.errors += $message

            Write-Warning $message
        }

        $groupResults += $groupData

        Save-Summary
    }

    # ======================================
    # KVALITETSKONTROL
    # ======================================

    if ($groupResults.Count -ne $groups.Count) {
        $errors += 'Ikke alle holdpuljer er undersoegt'
    }

    if ($standings.Count -ne $groups.Count) {
        $errors += 'Ikke alle puljestillinger er afkodet'
    }

    Save-Summary

    Write-Host "Groups found: $($groups.Count); checked: $($groupResults.Count); future matches: $($teamMatches.Count); errors: $($errors.Count); warnings: $($warnings.Count)"
    if ($warnings.Count -gt 0) { throw 'Unresolved warnings in public schedule' }
    if ($errors.Count -gt 0) {
        throw 'Holdtesten indeholder fejl'
    }

} catch {

    $errors += $_.Exception.Message

    Save-Summary

    throw
}
