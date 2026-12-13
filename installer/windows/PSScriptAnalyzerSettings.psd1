# SPDX-License-Identifier: AGPL-3.0-or-later
# Regeln fuer PSScriptAnalyzer (CI, Job "Installer (Windows)"), fuer installer/windows und die
# PowerShell-Skripte im Wurzelordner. Ausgenommen sind Regeln, die fuer Cmdlets in Modulen
# gedacht sind, nicht fuer Funktionen eines Installers:
#   PSAvoidUsingWriteHost                      Der Installer schreibt bewusst ans Terminal; seine
#                                              Funktionen geben Werte zurueck, keine Meldungen.
#   PSUseShouldProcessForStateChangingFunctions  -WhatIf und -Confirm fuer interne Funktionen.
#   PSAvoidUsingPositionalParameters           Interne Hilfen wie Stop-Fm mit mehreren Zeilen.
#   PSUseSingularNouns                         Erkennt deutsche Nomen nicht.
# Dazu die Pruefung, dass die Syntax unter Windows PowerShell 5.1 und PowerShell 7 gilt.
@{
    Severity     = @("Error", "Warning")
    ExcludeRules = @(
        "PSAvoidUsingWriteHost",
        "PSUseShouldProcessForStateChangingFunctions",
        "PSAvoidUsingPositionalParameters",
        "PSUseSingularNouns"
    )
    Rules        = @{
        PSUseCompatibleSyntax = @{
            Enable         = $true
            TargetVersions = @("5.1", "7.4")
        }
    }
}
