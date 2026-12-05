# Stores the OpenRouter key in the user variable OPENROUTER_API_KEY. No file, no echo, no log, no transcript.
# Started by pc\Set_OpenRouter_Key.bat. Approved as drafted by the owner on 3 Dec; she tests it when she rotates her key.
$name = "OPENROUTER_API_KEY"
if ([Environment]::GetEnvironmentVariable($name, "User")) {
    $a = Read-Host "A key is already stored. Replace it? (y/n)"
    if ($a -ne "y") { Write-Host "Nothing was changed."; exit 0 }
}
$secure = Read-Host "Paste your key and press Enter (nothing appears while you paste)" -AsSecureString
$ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
try { $key = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr) } finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr) }
$key = "$key".Trim()
if (-not $key) { Write-Host "Nothing was entered. Nothing was changed."; exit 1 }
$prefix = "sk-" + "or-"
if (-not $key.StartsWith($prefix) -or $key.Length -lt 30 -or $key -match "\s") {
    Write-Host "That does not look like an OpenRouter key (they start with $prefix and have no spaces). Nothing was changed."
    exit 1
}
[Environment]::SetEnvironmentVariable($name, $key, "User")
$ok = ([Environment]::GetEnvironmentVariable($name, "User") -eq $key)
$key = $null
if ($ok) {
    Write-Host "Stored. Close the VaMRT windows and start Start_VaMRT.bat again: open windows do not see the new key."
    Write-Host "Remember Voxta: paste the same key into its OpenRouter module."
} else { Write-Host "Windows did not keep the value. Set it by hand as the install guide describes."; exit 1 }
