param(
    [string]$RepoOwner = "fablabloritz-coder",
    [string]$RepoName = "Fablab-Suite",
    [string]$Branch = "main",
    [switch]$Update,
    [switch]$RefreshOnly,
    [switch]$Offline,
    [string]$RawBase = ""
)

$ErrorActionPreference = "Stop"
# La barre de progression de Invoke-WebRequest ralentit fortement le
# telechargement dans une vraie console Windows : on la masque.
$ProgressPreference = "SilentlyContinue"

function Show-ErreurLanceur {
    param([string]$Message)
    Write-Host "[ERREUR] $Message" -ForegroundColor Red
    # Dans la fenetre du raccourci Bureau, garder le message lisible : sans
    # pause, la fenetre se ferme des que le script s'arrete. Les tests et les
    # appels automatises (sortie redirigee) ne sont jamais bloques.
    if (-not [Console]::IsOutputRedirected) {
        try {
            Read-Host "Appuie sur Entree pour fermer" | Out-Null
        }
        catch {
        }
    }
}

function Write-Info {
    param([string]$Message)
    Write-Host "[INFO] $Message" -ForegroundColor Cyan
}

# Meme nom que le verrou cree par fabsuite_ssh_gui.py (GUI_INSTANCE_MUTEX_NAME).
$guiMutexName = "Local\FabLabSuiteGui"

function Test-GuiDejaOuvert {
    try {
        $mutex = $null
        if ([System.Threading.Mutex]::TryOpenExisting($guiMutexName, [ref]$mutex)) {
            if ($null -ne $mutex) { $mutex.Dispose() }
            return $true
        }
    }
    catch {
    }
    return $false
}

function Write-WarnMsg {
    param([string]$Message)
    Write-Host "[WARN] $Message" -ForegroundColor Yellow
}

function Invoke-Download {
    param(
        [Parameter(Mandatory = $true)][string]$Url,
        [Parameter(Mandatory = $true)][string]$OutFile
    )

    $dir = Split-Path -Parent $OutFile
    if (-not (Test-Path $dir)) {
        New-Item -ItemType Directory -Force -Path $dir | Out-Null
    }

    $invokeParams = @{
        Uri        = $Url
        OutFile    = $OutFile
        TimeoutSec = 25
    }

    if ($PSVersionTable.PSVersion.Major -lt 6) {
        $invokeParams["UseBasicParsing"] = $true
    }

    Invoke-WebRequest @invokeParams
}

function Resolve-PythonCommand {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        return "py"
    }
    if (Get-Command python -ErrorAction SilentlyContinue) {
        return "python"
    }
    throw "Python introuvable. Installe Python 3 puis relance."
}

# Version de l'interface lue dans un `web/index.html` : "interface v2.50".
# Deux nombres separes, jamais une comparaison de texte : 2.100 > 2.99.
function Convert-InterfaceVersion {
    param([string]$Text)

    if ([string]::IsNullOrWhiteSpace($Text)) {
        return $null
    }
    $trouve = [regex]::Match($Text, 'interface\s+v(\d+)\.(\d+)')
    if (-not $trouve.Success) {
        return $null
    }
    $majeur = [int]$trouve.Groups[1].Value
    $mineur = [int]$trouve.Groups[2].Value
    return [pscustomobject]@{
        Major = $majeur
        Minor = $mineur
        Text  = "${majeur}.${mineur}"
    }
}

function Get-InterfaceVersion {
    param([string]$Path)

    if ([string]::IsNullOrWhiteSpace($Path) -or -not (Test-Path -Path $Path -PathType Leaf)) {
        return $null
    }
    try {
        $texte = Get-Content -Raw -Path $Path
        return Convert-InterfaceVersion $texte
    }
    catch {
        return $null
    }
}

function Get-FileSha256 {
    param([string]$Path)

    if ([string]::IsNullOrWhiteSpace($Path) -or -not (Test-Path -Path $Path -PathType Leaf)) {
        return ""
    }
    try {
        return (Get-FileHash -Algorithm SHA256 -Path $Path).Hash.ToLowerInvariant()
    }
    catch {
        return ""
    }
}

# Version et empreinte de l'interface sur le canal distant (lecture seule).
function Get-RemoteInterface {
    param([string]$Base)

    $tmp = [System.IO.Path]::GetTempFileName()
    try {
        $url = "$Base/web/index.html"
        $invokeParams = @{
            Uri        = $url
            OutFile    = $tmp
            TimeoutSec = 20
        }
        if ($PSVersionTable.PSVersion.Major -lt 6) {
            $invokeParams["UseBasicParsing"] = $true
        }
        Invoke-WebRequest @invokeParams
        $hash = Get-FileSha256 $tmp
        $version = $null
        try {
            $version = Convert-InterfaceVersion (Get-Content -Raw -Path $tmp)
        }
        catch {
            $version = $null
        }
        return @{
            Ok      = $true
            Version = if ($null -ne $version) { $version.Text } else { "" }
            Sha256  = $hash
            Error   = ""
        }
    }
    catch {
        return @{
            Ok      = $false
            Version = ""
            Sha256  = ""
            Error   = $_.Exception.Message
        }
    }
    finally {
        Remove-Item -Force -Path $tmp -ErrorAction SilentlyContinue
    }
}

function Test-FabSuiteWorkspace {
    param([string]$Path)

    if ([string]::IsNullOrWhiteSpace($Path)) {
        return $false
    }
    if (-not (Test-Path -Path $Path -PathType Container)) {
        return $false
    }
    if (-not (Test-Path -Path (Join-Path $Path "docker-compose.yml") -PathType Leaf)) {
        return $false
    }
    foreach ($d in @("FabHome", "Fabtrack", "PretGo", "FabBoard", "FabInventory")) {
        if (-not (Test-Path -Path (Join-Path $Path $d) -PathType Container)) {
            return $false
        }
    }
    return $true
}

# Etat du secours hors ligne : manifeste, canal, version et empreinte.
# Le secours n'est jamais lu quand GitHub repond : il sert seulement quand
# le reseau est absent, et le message affiche le dit clairement.
function Get-SecoursState {
    param(
        [string]$Root,
        [string]$Manifest,
        [string]$CanalAttendu,
        [string[]]$Files
    )

    $etat = @{
        Ready   = $false
        Version = ""
        Channel = ""
        Reason  = ""
    }
    if (-not (Test-Path -Path $Root -PathType Container)) {
        $etat.Reason = "absent"
        return $etat
    }
    if (-not (Test-Path -Path $Manifest -PathType Leaf)) {
        $etat.Reason = "manifeste absent"
        return $etat
    }
    try {
        $manifeste = Get-Content -Raw -Path $Manifest | ConvertFrom-Json
    }
    catch {
        $etat.Reason = "manifeste illisible"
        return $etat
    }
    if ($null -eq $manifeste) {
        $etat.Reason = "manifeste illisible"
        return $etat
    }
    $noms = $manifeste.PSObject.Properties.Name
    $canal = ""
    if ($noms -contains "channel") { $canal = [string]$manifeste.channel }
    $etat.Channel = $canal
    $schema = 0
    if ($noms -contains "schema_version") {
        try { $schema = [int]$manifeste.schema_version } catch { $schema = 0 }
    }
    $shaAttendu = ""
    if ($noms -contains "interface_sha256") {
        $shaAttendu = ([string]$manifeste.interface_sha256).Trim().ToLowerInvariant()
    }

    if ((-not $canal) -or ($canal -ne $CanalAttendu)) {
        $etat.Reason = "canal"
        return $etat
    }
    if ($schema -lt $cacheSchemaVersion) {
        $etat.Reason = "schema"
        return $etat
    }
    foreach ($rel in $Files) {
        if (-not (Test-Path -Path (Join-Path $Root $rel) -PathType Leaf)) {
            $etat.Reason = "incomplet"
            return $etat
        }
    }
    $index = Join-Path $Root "web\index.html"
    $version = Get-InterfaceVersion $index
    if ($null -eq $version) {
        $etat.Reason = "version"
        return $etat
    }
    $shaReel = Get-FileSha256 $index
    if ($shaAttendu -and ($shaReel -ne $shaAttendu)) {
        $etat.Reason = "empreinte"
        return $etat
    }
    $etat.Ready = $true
    $etat.Version = $version.Text
    return $etat
}

# Remplace le secours hors ligne par la copie qui vient d'etre verifiee en
# ligne. Aucun ancien fichier du secours n'est conserve.
function Update-SecoursLocal {
    param(
        [string]$SourceRoot,
        [string]$Root,
        [string]$Manifest,
        [string]$Canal,
        [string]$Version,
        [string]$InterfaceSha
    )

    $parent = Split-Path -Parent $Root
    if (-not (Test-Path -Path $parent)) {
        New-Item -ItemType Directory -Force -Path $parent | Out-Null
    }
    $suffixe = [guid]::NewGuid().ToString("N")
    $staging = Join-Path $parent ("secours-staging-" + $suffixe)
    $ancien = Join-Path $parent ("secours-ancien-" + $suffixe)
    New-Item -ItemType Directory -Force -Path $staging | Out-Null
    $manifeste = @{
        schema_version   = $cacheSchemaVersion
        channel          = $Canal
        version          = $Version
        interface_sha256 = $InterfaceSha
        updated_at       = (Get-Date).ToString("o")
    }
    try {
        Copy-Item -Path (Join-Path $SourceRoot "*") -Destination $staging -Recurse -Force
        $stagingManifest = Join-Path $staging (Split-Path -Leaf $Manifest)
        $manifeste | ConvertTo-Json | Set-Content -Path $stagingManifest -Encoding UTF8
        if (Test-Path -Path $Root) {
            Move-Item -Path $Root -Destination $ancien
        }
        try {
            Move-Item -Path $staging -Destination $Root
        }
        catch {
            if ((Test-Path -Path $ancien) -and -not (Test-Path -Path $Root)) {
                Move-Item -Path $ancien -Destination $Root
            }
            throw
        }
    }
    catch {
        if (Test-Path -Path $staging) {
            Remove-Item -Recurse -Force -Path $staging -ErrorAction SilentlyContinue
        }
        throw
    }
    if (Test-Path -Path $ancien) {
        Remove-Item -Recurse -Force -Path $ancien -ErrorAction SilentlyContinue
    }
}

trap {
    Show-ErreurLanceur $_.Exception.Message
    exit 1
}

# Un deuxieme lancement ne doit ni ouvrir une autre fenetre ni laisser une
# console en trop : le GUI deja ouvert continue, cette console se ferme.
if (-not $RefreshOnly -and (Test-GuiDejaOuvert)) {
    Write-Info "Le centre de controle FabLab Suite est deja ouvert. Cette fenetre se ferme."
    exit 0
}

# Compat TLS pour certains environnements Windows PowerShell 5.1.
try {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
} catch {
}

$appRoot = Join-Path $env:LOCALAPPDATA "FabSuite"
$fallbackRoot = Join-Path $appRoot "secours-hors-ligne"
$fallbackManifest = Join-Path $fallbackRoot "secours.json"
$legacyCacheRoot = Join-Path $appRoot "ssh-gui"
$legacyWorkspaceRoot = Join-Path $appRoot "workspace"
if ([string]::IsNullOrWhiteSpace($RawBase)) {
    $rawBase = "https://raw.githubusercontent.com/$RepoOwner/$RepoName/$Branch"
}
else {
    $rawBase = $RawBase.TrimEnd("/")
}
$launchChannel = if ($Branch -eq "beta") { "beta" } else { "stable" }
# Libelle "beta" accentue construit par code : le script reste ASCII pur,
# lisible par Windows PowerShell 5.1 sans BOM.
$channelLabel = if ($launchChannel -eq "beta") { "b" + [char]0xEA + "ta" } else { "stable" }
# Doit rester egal a fabsuite_modes.CACHE_SCHEMA_LANCEUR (teste). Ce schema
# couvre le manifeste du secours hors ligne.
$cacheSchemaVersion = 71

$requiredFiles = @(
    "fabsuite_ssh_gui.py",
    "fabsuite_sortie.py",
    "fabsuite_health.py",
    "fabsuite_repairs.py",
    "fabsuite_adresses.py",
    "fabsuite_modes.py",
    "fabsuite_fiche.py",
    "fabsuite_outils.py",
    "fabsuite_offsite.py",
    "fabsuite_beta.py",
    "fabsuite_beta.sh",
    "fabsuite_bascule.py",
    "fabsuite-ubuntu.sh",
    "suite_backup.py",
    "suite_entretien.py",
    "fabsuite_demarrage.py",
    "suite_admin.py",
    "fabsuite_keycloak.py",
    "keycloak/docker-compose.keycloak.yml",
    "fabsuite_tls.py",
    "suite_cleanup.py",
    "fabsuite-ubuntu.env.example",
    "INSTALL_UBUNTU.md",
    "run_fabsuite_ssh.ps1",
    "web/index.html",
    "web/css/app.css",
    "web/js/app.js",
    "web/vendor/bootstrap.min.css",
    "web/vendor/bootstrap.bundle.min.js"
)

$optionalFiles = @(
    "deploy_core/__init__.py",
    "deploy_core/models.py",
    "deploy_core/service.py",
    "deploy_core/workflows.py",
    "deploy_core/adapters/__init__.py",
    "deploy_core/adapters/base.py",
    "deploy_core/adapters/local.py",
    "deploy_core/adapters/ssh.py"
)

$allFiles = $requiredFiles + $optionalFiles
$launchMode = "online"
$runRoot = ""
$tempToClean = ""
$remoteError = ""
$onlineVersion = ""
$onlineSha = ""
$offlineReason = ""
$fetchStage = "reseau"

if ($Offline) {
    $launchMode = "offline"
    $offlineReason = "demande"
}
else {
    # En ligne, l'interface est TOUJOURS telechargee dans un dossier neuf :
    # aucune copie locale ni aucun cache ne peut imposer une ancienne version.
    try {
        $remote = Get-RemoteInterface -Base $rawBase
        if (-not $remote.Ok) {
            throw $remote.Error
        }
        if (-not $remote.Version) {
            throw "version d'interface introuvable sur le canal $channelLabel"
        }
        $fetchStage = "fichiers"
        $runRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("FabSuite-lancement-" + [guid]::NewGuid().ToString("N"))
        New-Item -ItemType Directory -Force -Path $runRoot | Out-Null

        Write-Info "Telechargement de l'interface depuis le canal $channelLabel (v$($remote.Version))..."
        foreach ($rel in $requiredFiles) {
            $url = "$rawBase/$rel"
            $out = Join-Path $runRoot $rel
            Write-Info "Telechargement: $rel"
            try {
                Invoke-Download -Url $url -OutFile $out
            }
            catch {
                throw "Le lanceur necessite $rel : telechargement impossible depuis $url. Verifie la connexion puis relance."
            }
        }
        foreach ($rel in $optionalFiles) {
            $url = "$rawBase/$rel"
            $out = Join-Path $runRoot $rel
            try {
                Write-Info "Telechargement: $rel"
                Invoke-Download -Url $url -OutFile $out
            }
            catch {
                Write-WarnMsg "Fichier optionnel indisponible: $rel"
            }
        }

        $indexPath = Join-Path $runRoot "web\index.html"
        $downloadedSha = Get-FileSha256 $indexPath
        if ($remote.Sha256 -and ($downloadedSha -ne $remote.Sha256)) {
            Write-WarnMsg "L'interface distante a change pendant le telechargement : rechargement de web/index.html."
            Invoke-Download -Url "$rawBase/web/index.html" -OutFile $indexPath
            $downloadedSha = Get-FileSha256 $indexPath
        }
        $versionRun = Get-InterfaceVersion $indexPath
        if ($null -eq $versionRun) {
            throw "version d'interface illisible dans web/index.html"
        }
        $onlineVersion = $versionRun.Text
        $onlineSha = $downloadedSha

        try {
            Update-SecoursLocal -SourceRoot $runRoot -Root $fallbackRoot -Manifest $fallbackManifest -Canal $launchChannel -Version $onlineVersion -InterfaceSha $onlineSha
        }
        catch {
            Write-WarnMsg "Secours hors ligne non mis a jour: $($_.Exception.Message)"
        }
        foreach ($legacy in @($legacyCacheRoot, $legacyWorkspaceRoot)) {
            if (Test-Path -Path $legacy) {
                try {
                    Remove-Item -Recurse -Force -Path $legacy -ErrorAction SilentlyContinue
                }
                catch {
                }
            }
        }
        $tempToClean = $runRoot
        Write-Info "Interface v$onlineVersion telechargee et verifiee (canal $channelLabel)."
    }
    catch {
        $remoteError = $_.Exception.Message
        if ($runRoot -and (Test-Path -Path $runRoot)) {
            Remove-Item -Recurse -Force -Path $runRoot -ErrorAction SilentlyContinue
        }
        $runRoot = ""
        $launchMode = "offline"
        if ($fetchStage -eq "fichiers") {
            $offlineReason = "distante"
        }
        else {
            $offlineReason = "reseau"
        }
    }
}

if ($launchMode -eq "online") {
    $guiToRun = Join-Path $runRoot "fabsuite_ssh_gui.py"
    $guiVersion = $onlineVersion
    $launchSource = "telecharge"
}
else {
    $secours = Get-SecoursState -Root $fallbackRoot -Manifest $fallbackManifest -CanalAttendu $launchChannel -Files $allFiles
    if (-not $secours.Ready) {
        $raison = $secours.Reason
        if ($raison -eq "canal" -and $secours.Channel) {
            $raison = "secours local du canal $($secours.Channel) au lieu du canal $launchChannel"
        }
        if ($offlineReason -eq "reseau") {
            throw "Pas de reseau ($remoteError) et aucun secours local utilisable pour le canal $channelLabel ($raison). Connecte le PC a Internet puis relance le lanceur."
        }
        if ($offlineReason -eq "distante") {
            throw "Interface distante indisponible ($remoteError) et aucun secours local utilisable pour le canal $channelLabel ($raison). Connecte le PC a Internet puis relance le lanceur."
        }
        throw "Pas de reseau et aucun secours local utilisable pour le canal $channelLabel ($raison). Connecte le PC a Internet puis relance le lanceur."
    }
    $guiToRun = Join-Path $fallbackRoot "fabsuite_ssh_gui.py"
    $guiVersion = $secours.Version
    $launchSource = "offline"
    if ($offlineReason -eq "distante") {
        Write-WarnMsg "Interface distante indisponible ($remoteError) : repli sur l'interface locale v$guiVersion utilisee (canal $channelLabel, non verifiee)."
    }
    else {
        Write-WarnMsg "Pas de reseau : interface locale v$guiVersion utilisee (canal $channelLabel, non verifiee)."
    }
}

$pythonCmd = ""
if (-not $RefreshOnly) {
    try {
        $pythonCmd = Resolve-PythonCommand
    }
    catch {
        if ($tempToClean -and (Test-Path -Path $tempToClean)) {
            Remove-Item -Recurse -Force -Path $tempToClean -ErrorAction SilentlyContinue
        }
        Show-ErreurLanceur $_.Exception.Message
        exit 1
    }
}

# Mode local eventuel : seulement si le dossier courant est deja le monorepo.
# Aucun clone local n'est cree automatiquement.
if (Test-FabSuiteWorkspace -Path (Get-Location).Path) {
    $env:FABSUITE_LOCAL_WORKSPACE = (Get-Location).Path
    Write-Info "FABSUITE_LOCAL_WORKSPACE=$($env:FABSUITE_LOCAL_WORKSPACE)"
}

$env:FABSUITE_LAUNCH_CHANNEL = $launchChannel
$env:FABSUITE_LAUNCH_CHANNEL_LABEL = $channelLabel
$env:FABSUITE_LAUNCH_SOURCE = $launchSource
$env:FABSUITE_LAUNCH_VERSION = $guiVersion

$pythonArgs = @()
if ($pythonCmd -eq "py") {
    $pythonArgs = @("-3")
}

$guiCode = 0
try {
    if ($RefreshOnly) {
        if ($launchMode -eq "online") {
            Write-Info "Interface du lanceur telechargee (canal $channelLabel, v$guiVersion)."
        }
        else {
            Write-Info "Interface locale du lanceur utilisee (canal $channelLabel, v$guiVersion, hors ligne)."
        }
    }
    else {
        Write-Info "Lancement de fabsuite_ssh_gui.py"
        & $pythonCmd @pythonArgs $guiToRun
        $guiCode = $LASTEXITCODE
    }
}
finally {
    if ($tempToClean -and (Test-Path -Path $tempToClean)) {
        Remove-Item -Recurse -Force -Path $tempToClean -ErrorAction SilentlyContinue
    }
}

# Fermeture automatique du terminal quand le GUI se ferme, plante ou est tue.
# Aucune pause ici : la console ne doit jamais rester ouverte apres le GUI.
if (-not $RefreshOnly -and ($guiCode -ne 0)) {
    Write-Host "[ERREUR] Le GUI s'est arrete avec le code $guiCode. Lis le message ci-dessus puis relance le raccourci." -ForegroundColor Red
}
exit $guiCode
