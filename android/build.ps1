# Requires PowerShell 7, JDK 17, Android SDK 36 with Build Tools 35.0.0
param(
    [string]$Sdk = $env:ANDROID_HOME,
    [string]$Jdk = $env:JAVA_HOME,
    [string]$Signing = $env:SUNRAIN_ANDROID_SIGNING,
    [string]$DefaultServer = '',
    [switch]$NewSigningKey
)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
if (!$Sdk -or !$Jdk -or !$Signing) { throw 'Supply -Sdk, -Jdk and -Signing or define ANDROID_HOME, JAVA_HOME and SUNRAIN_ANDROID_SIGNING.' }
if ($DefaultServer) {
    $uri = [uri]$DefaultServer
    if (!$uri.IsAbsoluteUri -or !$uri.Host -or $uri.Port -eq 0 -or $uri.UserInfo -or $uri.Query -or $uri.Fragment -or
        $DefaultServer -cnotmatch '\Ahttps?://[a-zA-Z0-9_.:\[\]~%/-]+\z') {
        throw 'DefaultServer must be an HTTP(S) base URL without credentials, query or fragment.'
    }
}
$bt = (Resolve-Path "$Sdk\build-tools\35.0.0").Path
$jar = (Resolve-Path "$Sdk\platforms\android-36\android.jar").Path
$bin = (Resolve-Path "$Jdk\bin").Path
$Signing = [IO.Path]::GetFullPath($Signing)
if (($Signing.TrimEnd('\')+'\').StartsWith($PSScriptRoot+'\',[StringComparison]::OrdinalIgnoreCase)) {
    throw 'Keep the signing folder outside the Android source tree.'
}
$store = "$Signing\release.p12"
$pass = "$Signing\password.local.txt"
if ($NewSigningKey) {
    if ((Test-Path $store) -or (Test-Path $pass)) { throw 'Signing key or password already exists' }
    if ((Test-Path $Signing) -and (Get-ChildItem -LiteralPath $Signing -Force)) { throw 'Please choose a new empty private signing folder.' }
    [IO.Directory]::CreateDirectory($Signing) | Out-Null
    [IO.File]::WriteAllText("$Signing\.gitignore", "*")
    $random = [Security.Cryptography.RandomNumberGenerator]::GetBytes(32)
    [IO.File]::WriteAllText($pass, [Convert]::ToHexString($random))
    & "$bin\keytool.exe" -genkeypair -alias sunrain -keystore $store -storetype PKCS12 -keyalg RSA -keysize 3072 -validity 11000 -storepass:file $pass -dname "CN=Sunrain Music, O=Sunrain, C=CN"
}
if (!(Test-Path $store) -or !(Test-Path $pass)) { throw 'Missing release key. For a separate new app build, pass -NewSigningKey once.' }

Push-Location $PSScriptRoot
try {
    [xml]$manifest = Get-Content -LiteralPath "AndroidManifest.xml" -Raw -Encoding utf8
    $version = $manifest.manifest.GetAttribute("versionName", "http://schemas.android.com/apk/res/android")
    if ($version -notmatch '^[0-9]+\.[0-9]+\.[0-9]+$') { throw 'Invalid Android version name' }
    $variant = if ($DefaultServer) { '-local' } else { '' }
    $out = "build\Xibao-Music-$version$variant.apk"
    $tmp = 'build\work-' + [guid]::NewGuid().ToString('N').Substring(0,8)
    [IO.Directory]::CreateDirectory("$PSScriptRoot\$tmp\classes") | Out-Null
    [IO.Directory]::CreateDirectory("$PSScriptRoot\$tmp\gen") | Out-Null
    & "$bt\aapt2.exe" compile --dir res -o "$tmp\res.zip"
    & "$bt\aapt2.exe" link -o "$tmp\base.apk" -I $jar --manifest AndroidManifest.xml --java "$tmp\gen" "$tmp\res.zip"
    $options = 'package cn.sunrain.music; final class BuildOptions { static final String DEFAULT_SERVER="' + $DefaultServer + '"; }'
    [IO.File]::WriteAllText("$PSScriptRoot\$tmp\gen\BuildOptions.java",$options)
    $sources = (Get-ChildItem -Path 'src',"$tmp\gen" -Recurse -Filter '*.java').FullName
    # Open SDK archives in the local work tree. Some Windows JDKs cannot
    # canonicalize an external SDK path when closing javac's ZIP filesystem.
    Copy-Item -LiteralPath "$bt\core-lambda-stubs.jar" -Destination "$tmp\stubs.jar"
    Copy-Item -LiteralPath $jar -Destination "$tmp\android.jar"
    & "$bin\javac.exe" -encoding UTF-8 -source 8 -target 8 -bootclasspath "$tmp\android.jar;$tmp\stubs.jar" -d "$tmp\classes" $sources
    & "$bin\jar.exe" cf "$tmp\app.jar" -C "$tmp\classes" .
    & "$bin\java.exe" -cp "$bt\lib\d8.jar" com.android.tools.r8.D8 --release --min-api 26 --lib $jar --output $tmp "$tmp\app.jar"
    $classes = & "$bt\dexdump.exe" -f "$tmp\classes.dex" | Select-String 'Class descriptor'
    foreach ($className in "MainActivity","PlaybackService","CarBrowserService","Lyrics","LyricPane","Vault","Library","Skin","BuildOptions","Words","RangeStore","RangeReader","MediaCache","VideoPlayer","ParkingGuard") {
        if (!($classes -match "Lcn/sunrain/music/$className;")) { throw "Missing DEX class $className" }
    }
    # The allowlisted APK has a single DEX file. Fail closed on accidental embedded
    # HTTP endpoints in a public release, without logging endpoint strings.
    $dex = [Text.Encoding]::UTF8.GetString([IO.File]::ReadAllBytes("$PSScriptRoot\$tmp\classes.dex"))
    if ($DefaultServer) {
        if (!$dex.Contains($DefaultServer)) { throw 'Local APK default endpoint missing' }
    } elseif ($dex -match 'https?://[a-zA-Z0-9\[]') { throw 'Unexpected endpoint in public APK' }
    & "$bin\jar.exe" uf "$tmp\base.apk" -C $tmp classes.dex
    & "$bt\zipalign.exe" -f 4 "$tmp\base.apk" "$tmp\aligned.apk"
    & "$bin\java.exe" -jar "$bt\lib\apksigner.jar" sign --ks $store --ks-key-alias sunrain --ks-pass "file:$pass" --v4-signing-enabled false --out $out "$tmp\aligned.apk"
    & "$bin\java.exe" -jar "$bt\lib\apksigner.jar" verify --verbose --print-certs $out
    & "$bt\zipalign.exe" -c 4 $out
    & "$bt\aapt.exe" dump badging $out
    $entries = & "$bin\jar.exe" tf $out
    foreach ($entry in $entries) {
        if ($entry -notmatch '^(AndroidManifest\.xml|classes\.dex|resources\.arsc|res/xml/automotive_app_desc\.xml|res/drawable(?:-v\d+)?/\w+\.xml|META-INF/(SUNRAIN\.(SF|RSA)|MANIFEST\.MF))$') {
            throw "Unexpected APK file $entry"
        }
    }
    Write-Output "Verified DEX classes and $($entries.Length) APK entries"
    Get-FileHash $out -Algorithm SHA256 | Format-List
} finally {
    Pop-Location
}
