param([string]$Sdk=$env:ANDROID_HOME,[string]$Jdk=$env:JAVA_HOME,[string]$Gson=$env:GSON_JAR)
$ErrorActionPreference='Stop'
$PSNativeCommandUseErrorActionPreference=$true
if (!$Sdk -or !$Jdk -or !$Gson) { throw 'Supply -Sdk, -Jdk and -Gson or define ANDROID_HOME, JAVA_HOME and GSON_JAR.' }
$target="$PSScriptRoot\build\checks"
[IO.Directory]::CreateDirectory($target) | Out-Null
$cp="$target;$Gson;$Sdk\platforms\android-36\android.jar"
$testFiles=(Get-ChildItem -Path "$PSScriptRoot\checks" -Filter '*.java').FullName
$core=@("Library","Lyrics","RangeStore","RangeReader","TvPolicy","VideoSession") | ForEach-Object { "$PSScriptRoot\src\cn\sunrain\music\$_.java" }
& "$Jdk\bin\javac.exe" -encoding UTF-8 -cp $cp -d $target $testFiles $core
& "$Jdk\bin\java.exe" "-Dsunrain.testRoot=$PSScriptRoot\build" -cp $cp cn.sunrain.music.LibraryTest
& "$PSScriptRoot\checks\Translations.ps1"

# Static checks for Android-only entry points that the JVM mock cannot launch.
$java="$PSScriptRoot/src/cn/sunrain/music"
$activity=Get-Content -LiteralPath "$java/MainActivity.java" -Raw -Encoding utf8
$player=Get-Content -LiteralPath "$java/VideoPlayer.java" -Raw -Encoding utf8
$auto=Get-Content -LiteralPath "$java/CarBrowserService.java" -Raw -Encoding utf8
$play=[regex]::Match($activity,'(?s)private void playVideo\([^{]+\{.*?\r?\n    \}').Value
if ($play -match 'AlertDialog' -or $play -notmatch '(?s)music\.pause\(\).*new VideoPlayer\(.*video\.show\(\)' -or
    $activity -notmatch 'playVideo\(item\)' -or $activity -notmatch 'playVideo\(found\.get\(0\)\)' -or
    $activity -notmatch 'playVideo\(found\.get\(n\)\)') { throw 'MV list and match results must open the player directly.' }
if ($activity -notmatch '(?s)void onPause\(\).*?videoSession\.pause\(\).*?video\.dismiss\(\).*?super\.onPause\(\)' -or
    $play -notmatch 'videoSession\.request\(\)' -or $activity -notmatch 'video!=null && music\.requested\(\)' -or
    $player -notmatch 'MediaCache\.retire\(detached,prepared\)') { throw 'Missing MV lifecycle cleanup.' }
$manifest=Get-Content -LiteralPath "$PSScriptRoot/AndroidManifest.xml" -Raw -Encoding utf8
if ($manifest -match 'distractionOptimized|android\.car"' -or $auto -match 'Section\.VIDEOS' -or
    $auto -notmatch 'song\.kind!=Section\.TRACKS') { throw 'Check parked activity and audio-only Android Auto.' }
Write-Output 'MV entry, lifecycle and automotive source checks passed.'
