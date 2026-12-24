param([Parameter(Mandatory=$true)][ValidatePattern('^7656119[0-9]{10}$')][string]$SteamID)
$ErrorActionPreference = 'Stop'
function Test-StatsPage([string]$Url, [string]$Account) {
    $uri = $null
    if (-not [Uri]::TryCreate($Url, [UriKind]::Absolute, [ref]$uri)) { return $false }
    return ($uri.Scheme -eq 'https' -and $uri.Host -eq 'steamcommunity.com' -and $uri.IsDefaultPort -and
            $uri.AbsolutePath.TrimEnd('/') -eq "/profiles/$Account/gcpd/730" -and
            $uri.Query -match '[?&]tab=matchmaking(&|$)')
}

function Read-CooldownCell([string[]]$Headers, [string[]]$Cells) {
    $column = [Array]::IndexOf($Headers, 'Competitive Cooldown Expiration')
    if ($column -lt 0 -or $Headers -notcontains 'Competitive Cooldown Level' -or
        $Cells.Count -ne $Headers.Count) { return }
    $value = $Cells[$column].Trim()
    if ($value -match '^(none|no cooldown|never|n/a|[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2} GMT)$') { return $value }
}

Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$element = [System.Windows.Automation.AutomationElement]
$scope = [System.Windows.Automation.TreeScope]
$type = [System.Windows.Automation.ControlType]
$walker = [System.Windows.Automation.TreeWalker]::ControlViewWalker
$tableCondition = [System.Windows.Automation.OrCondition]::new(
    [System.Windows.Automation.PropertyCondition]::new($element::ControlTypeProperty, $type::Table),
    [System.Windows.Automation.PropertyCondition]::new($element::ControlTypeProperty, $type::DataGrid))
$clock = [Diagnostics.Stopwatch]::StartNew()
while ($clock.Elapsed.TotalSeconds -lt 60) {
    Start-Sleep -Milliseconds 450
    try {
        # Only the focused browser document, never address bar, edits or background tabs.
        $doc = $element::FocusedElement
        while ($null -ne $doc -and $doc.Current.ControlType -ne $type::Document) {
            $doc = $walker.GetParent($doc)
        }
        if ($null -eq $doc -or $doc.Current.IsOffscreen) { continue }
        $url = $doc.GetCurrentPropertyValue([System.Windows.Automation.ValuePattern]::ValueProperty)
        if (-not (Test-StatsPage $url $SteamID)) { continue }
        foreach ($table in $doc.FindAll($scope::Descendants, $tableCondition)) {
            if ($table.Current.IsOffscreen) { continue }
            $grid = $null
            if (-not $table.TryGetCurrentPattern([System.Windows.Automation.GridPattern]::Pattern, [ref]$grid)) { continue }
            $count = $grid.Current.ColumnCount
            if ($count -lt 2 -or $count -gt 100 -or $grid.Current.RowCount -lt 2) { continue }
            $headers = @(for ($n = 0; $n -lt $count; $n++) { $grid.GetItem(0, $n).Current.Name.Trim() })
            $index = [Array]::IndexOf($headers, 'Competitive Cooldown Expiration')
            if ($index -lt 0 -or $headers -notcontains 'Competitive Cooldown Level') { continue }
            $cells = [string[]]::new($count)
            $cells[$index] = $grid.GetItem(1, $index).Current.Name
            $result = Read-CooldownCell $headers $cells
            if ($result) {
                [Console]::WriteLine($result)
                exit 0
            }
        }
    } catch { continue }
}
exit 1
