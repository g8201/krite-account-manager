$ErrorActionPreference = 'Stop'

function Test-SteamSignInLabels([string[]] $Labels) {
    $hasQr = $Labels -match '^(?:или\s+qr[- ]?код(?:ом)?|or\s+(?:use\s+)?(?:a\s+)?qr\s*code)$'
    $hasName = $Labels -match '^(?:войдите,?\s+используя имя аккаунта|sign in with account name|имя аккаунта|account name)$'
    $hasPassword = $Labels -match '^(?:пароль|password)$'
    return ($hasName.Count -gt 0 -and ($hasQr.Count -gt 0 -or $hasPassword.Count -gt 0))
}

try {
    Add-Type -AssemblyName UIAutomationClient
    Add-Type -AssemblyName UIAutomationTypes
    $scope = [System.Windows.Automation.TreeScope]
    $element = [System.Windows.Automation.AutomationElement]
    $text = [System.Windows.Automation.PropertyCondition]::new($element::ControlTypeProperty, [System.Windows.Automation.ControlType]::Text)
    $button = [System.Windows.Automation.PropertyCondition]::new($element::ControlTypeProperty, [System.Windows.Automation.ControlType]::Button)
    $visible = [System.Windows.Automation.PropertyCondition]::new($element::IsOffscreenProperty, $false)
    $controls = [System.Windows.Automation.OrCondition]::new($text, $button)
    $public = [System.Windows.Automation.AndCondition]::new($controls, $visible)
    $clock = [Diagnostics.Stopwatch]::StartNew()
    while ($clock.Elapsed.TotalSeconds -lt 12) {
        $ids = @(Get-Process -Name steam,steamwebhelper -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
        $roots = $element::RootElement.FindAll($scope::Children, [System.Windows.Automation.Condition]::TrueCondition)
        foreach ($window in $roots) {
            try {
                if ($ids -notcontains $window.Current.ProcessId -or $window.Current.IsOffscreen) { continue }
                if ($window.Current.Name.Trim() -match '^(?:sign in to steam|steam login|вход в steam|войти в steam)$') { exit 42 }
                $size = $window.Current.BoundingRectangle
                if ($size.Width -lt 280 -or $size.Height -lt 180) { continue }
                # Only visible captions, no input fields or account values.
                $captions = @(foreach ($item in $window.FindAll($scope::Descendants, $public)) {
                    ($item.Current.Name.Trim() -replace '\s+', ' ')
                })
                if (Test-SteamSignInLabels $captions) {
                    if ($captions -match 'incorrect account name or password|неверное имя аккаунта или пароль|неверный пароль') { exit 43 }
                    exit 42
                }
                if (($captions -match '^(?:войти|sign in|log in)$') -and
                    ($captions -match '^(?:пароль|password)$') -and
                    ($captions -match '^(?:запомнить меня|remember me)$')) { exit 42 }
            } catch { }
        }
        Start-Sleep -Milliseconds 110
    }
} catch { exit 0 }
exit 0
