$ErrorActionPreference = 'Stop'
try {
    Add-Type -AssemblyName UIAutomationClient
    Add-Type -AssemblyName UIAutomationTypes
    $scope = [System.Windows.Automation.TreeScope]
    $element = [System.Windows.Automation.AutomationElement]
    $condition = [System.Windows.Automation.PropertyCondition]
    $password = [System.Windows.Automation.PropertyCondition]::new($element::IsPasswordProperty, $true)
    $visible = [System.Windows.Automation.PropertyCondition]::new($element::IsOffscreenProperty, $false)
    $passwordVisible = [System.Windows.Automation.AndCondition]::new($password, $visible)
    $buttons = [System.Windows.Automation.PropertyCondition]::new($element::ControlTypeProperty, [System.Windows.Automation.ControlType]::Button)
    $clock = [Diagnostics.Stopwatch]::StartNew()
    $hits = 0
    while ($clock.Elapsed.TotalSeconds -lt 12) {
        $found = $false
        $ids = @(Get-Process -Name steam,steamwebhelper -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
        $roots = $element::RootElement.FindAll($scope::Children, [System.Windows.Automation.Condition]::TrueCondition)
        foreach ($window in $roots) {
            try {
                if ($ids -notcontains $window.Current.ProcessId -or $window.Current.IsOffscreen) { continue }
                $edit = $window.FindFirst($scope::Descendants, $passwordVisible)
                if ($null -eq $edit -or -not $edit.Current.IsEnabled) { continue }
                $choices = $window.FindAll($scope::Descendants, $buttons)
                foreach ($button in $choices) {
                    if (-not $button.Current.IsOffscreen -and $button.Current.IsEnabled -and $button.Current.Name.Trim() -match '^(?i:войти|вход|sign in|log in|login)$') {
                        $found = $true
                        break
                    }
                }
                if ($found) { break }
            } catch { }
        }
        if ($found) { $hits++ } else { $hits = 0 }
        if ($hits -ge 3) { exit 42 }
        Start-Sleep -Milliseconds 250
    }
} catch { exit 0 }
exit 0
