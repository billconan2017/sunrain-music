param([string]$Sdk=$env:ANDROID_HOME,[string]$Jdk=$env:JAVA_HOME,[string]$Gson=$env:GSON_JAR)
$ErrorActionPreference='Stop'
$PSNativeCommandUseErrorActionPreference=$true
if (!$Sdk -or !$Jdk -or !$Gson) { throw 'Supply -Sdk, -Jdk and -Gson or define ANDROID_HOME, JAVA_HOME and GSON_JAR.' }
$target="$PSScriptRoot\build\checks"
[IO.Directory]::CreateDirectory($target) | Out-Null
$cp="$target;$Gson;$Sdk\platforms\android-36\android.jar"
$testFiles=(Get-ChildItem -Path "$PSScriptRoot\checks" -Filter '*.java').FullName
$core=@("Library","Lyrics","RangeStore","RangeReader") | ForEach-Object { "$PSScriptRoot\src\cn\sunrain\music\$_.java" }
& "$Jdk\bin\javac.exe" -encoding UTF-8 -cp $cp -d $target $testFiles $core
& "$Jdk\bin\java.exe" "-Dsunrain.testRoot=$PSScriptRoot\build" -cp $cp cn.sunrain.music.LibraryTest
& "$PSScriptRoot\checks\Translations.ps1"
