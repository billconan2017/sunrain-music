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
& "$Jdk\bin\java.exe" -cp $cp cn.sunrain.music.SessionTest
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

# Android UI contracts complement the JVM tests for the Surface state machine.
# A linked MV temporarily owns audio focus. It must never replace the queue,
# restart a paused song or reset its position when the user closes the video.
$service=Get-Content -LiteralPath "$java/PlaybackService.java" -Raw -Encoding utf8
$pause=[regex]::Match($service,'(?s)\n    void pause\(\) \{.*?\r?\n    \}').Value
$rotate=[regex]::Match($activity,'(?s)public void onConfigurationChanged\([^{]+\{.*?\r?\n    \}').Value
$layout=[regex]::Match($activity,'(?s)private void rebuildLibrary\([^{]+\{.*?\r?\n    \}').Value
$forbidden='music\.(end|go|skip|play|resume|toggle|seek|continueFrom)\('
if ($activity -notmatch 'matchVideo\(music\.current\)' -or $activity -notmatch 'matchVideo\(selected\)' -or
    $activity -notmatch 'server\.videosFor\(song\)' -or $play -notmatch 'video\.setOnDismissListener' -or
    $pause -notmatch 'savePosition\(\)' -or $pause -notmatch 'player\.pause\(\)' -or
    $pause -match 'queue\s*=|releasePlayer\(|current\s*=|player\.seekTo\(' -or
    $play -match $forbidden -or $play -match 'select\(|expand\(') {
    throw 'Opening and leaving a linked MV must preserve the paused song, position and queue.'
}
if ($manifest -notmatch 'configChanges="[^"]*orientation\|screenSize' -or
    $rotate -notmatch 'video\.onConfigurationChanged\(\)' -or $rotate -notmatch 'rebuildLibrary\(false\)' -or
    $layout -notmatch 'library\(api,true\)' -or $layout -notmatch 'progress\(\)' -or
    ($layout+$rotate) -match $forbidden -or ($layout+$rotate) -match 'video\.dismiss\(|videoSession\.pause\(|tv\s*=' -or
    $player -notmatch 'player\.setDisplay\(null\)' -or $player -notmatch 'player\.setDisplay\(holder\)') {
    throw 'A rotation must only rebuild controls and rebind the current video output.'
}
if ($service -notmatch '(?s)player\.start\(\).*?if \(!reportedStart && current.kind==Library.Section.TRACKS.*?owner.played\(id\)' -or
    $activity -notmatch 'server\.mineSongs\(view,playlist,start\)' -or $activity -notmatch 'server\.genres\(\)' -or
    $activity -notmatch 'request!=pending' -or $activity -notmatch 'ui\.postDelayed\(timeout,9000\)') {
    throw 'Personal library paging, playback history or cancellable selection contract missing.'
}
Write-Output 'Linked MV, orientation, queue, library and picker source checks passed.'
if ($player -notmatch 'stage\.addView\(overlay,' -or $player -notmatch 'setContentView\(stage\)' -or
    $player -notmatch 'bars\.hide\(WindowInsets\.Type.systemBars\(' -or
    $player -notmatch 'main\.postDelayed\(hideControls,3200\)' -or
    $player -match 'WITH_CROPPING|mv_fill' -or $player -notmatch 'VideoSession\.frame\(' -or
    $player -notmatch 'SCREEN_ORIENTATION_SENSOR_LANDSCAPE' -or
    $player -notmatch 'SCREEN_ORIENTATION_SENSOR_PORTRAIT' -or
    $player -notmatch 'finally \{ restoreOrientation\(\); \}' -or
    $player -notmatch 'if \(tv\) toggle\.requestFocus\(\)') {
    throw 'Check video overlay, immersive playback, orientation, uncropped frame and TV focus.'
}
Write-Output 'Full-window mobile MV and TV focus source checks passed.'
$vault=Get-Content -LiteralPath "$java/Vault.java" -Raw -Encoding utf8
if ($activity -notmatch 'hint\.setOnClickListener\(v -> retryPage\(false\)\)' -or
    $activity -notmatch 'case LOGIN: returnToLogin\(true\)' -or
    $activity -notmatch 'showLogin\(previous\.base,expired\?previous\.user:""' -or
    $activity -notmatch 'Vault\.rememberServer\(this,loggedIn\.base\)' -or
    $activity -notmatch 'Vault\.lastServer\(getApplicationContext\(\)\)' -or
    $activity -notmatch 'music\.loginRequired\(\)' -or $service -notmatch 'source\.rejected\(\)' -or
    $vault -notmatch 'rememberServer\(c,lib\.base\)' -or
    $vault -notmatch 'getSharedPreferences\(SERVER,0\)' -or
    $vault -notmatch 'getSharedPreferences\(NAME,0\)\.edit\(\)\.clear\(\)\.apply\(\)') {
    throw 'Missing one-tap recovery or independent server setting.'
}
Write-Output 'Session recovery, legacy server migration and playback retry wiring checks passed.'
