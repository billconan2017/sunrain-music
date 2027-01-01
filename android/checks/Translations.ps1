# Validate both Android resource sets without a device, emulator, or network.
$ErrorActionPreference='Stop'
$root=Split-Path -Path $PSScriptRoot -Parent
$source=Get-ChildItem -Path "$root/src" -Filter '*.java' -Recurse | Get-Content -Raw | Out-String
if ($source -cmatch '[\p{IsCJKUnifiedIdeographs}]') { throw 'Move hardcoded UI text into Android resources.' }

function Read-SunrainStrings([string]$path) {
    [xml]$doc=Get-Content -LiteralPath $path -Raw -Encoding utf8
    $items=@{}
    foreach ($node in $doc.SelectNodes('/resources/string|/resources/plurals/item')) {
        if ($node.LocalName -eq 'string') { $key='string.'+$node.GetAttribute('name') }
        else { $key='plurals.'+$node.ParentNode.GetAttribute('name')+'.'+$node.GetAttribute('quantity') }
        if ($items.ContainsKey($key)) { throw "Duplicate resource $key" }
        if ([string]::IsNullOrWhiteSpace($node.InnerText)) { throw "Empty resource $key" }
        $items[$key]=$node.InnerText
    }
    return $items
}
$zh=Read-SunrainStrings "$root/res/values/strings.xml"
$en=Read-SunrainStrings "$root/res/values-en/strings.xml"
if (Compare-Object -ReferenceObject @($zh.Keys) -DifferenceObject @($en.Keys)) { throw 'Locale keys do not match' }
foreach ($key in $zh.Keys) {
    $fields='%[0-9]+\$[sd]'
    $f1=[regex]::Matches($zh[$key],$fields).Value | Sort-Object
    $f2=[regex]::Matches($en[$key],$fields).Value | Sort-Object
    if (($f1 -join ',') -cne ($f2 -join ',')) { throw "Format mismatch in $key" }
    if ($key -notin 'string.language_picker','string.language_compact' -and $en[$key] -cmatch '[\p{IsCJKUnifiedIdeographs}]') {
        throw "Untranslated English entry $key"
    }
    $name=$key -replace '\.(one|other)$',''
    if ($source -cnotmatch ('R\.'+[regex]::Escape($name)+'\b')) { throw "Unused resource $key" }
}
foreach ($group in 'track_count','item_count') {
    if (!$en.ContainsKey("plurals.$group.one") -or !$en.ContainsKey("plurals.$group.other") -or
        $en["plurals.$group.one"] -eq $en["plurals.$group.other"]) { throw "Missing English plurals for $group" }
}
if ($zh['string.language_picker'] -cne 'English' -or $en['string.language_picker'] -cne '简体中文') {
    throw 'The language switch should name the destination language.'
}
Write-Output "Chinese and English strings and plural forms verified: $($zh.Count) per locale."
