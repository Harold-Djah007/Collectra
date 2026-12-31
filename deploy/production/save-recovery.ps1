$ErrorActionPreference = 'Stop'
$key = "$env:USERPROFILE\.ssh\collectra-prod-azure-private"
$server = 'azureuser@safisana-collectra.eastus.cloudapp.azure.com'
$folder = Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'Collectra-Backups'
New-Item -ItemType Directory -Force -Path $folder | Out-Null
$name = 'Safisana-20261231-156.tar.gpg'
$job = @'
set -euo pipefail
umask 077
cd /home/azureuser
file=Safisana-20261231-156.tar.gpg
base=december-check-20261231
backup=safisana-20261231T153315Z
dir=/srv/collectra-data/backups
exec 9> .safisana-export.lock
flock -n 9
if test -f "$file" && test -f "$file.sha256"; then
    sha256sum -c "$file.sha256"
    exit 0
fi
test ! -e "$file" && test ! -e "$file.sha256" || exit 1
command -v gpg >/dev/null
python3 - <<'PY'
import hashlib,json,pathlib
p=pathlib.Path('december-check-20261231/snapshot')
doc=json.loads((p/'capture.json').read_text())
rows=doc['records']
if len(rows)!=156 or doc['held'] or hashlib.sha256(json.dumps(rows,sort_keys=True).encode()).hexdigest()!='fde6f2fe8a238b595198d607ca80885a29d637c1e4c201328e777a9cd1b83bdc':
    raise SystemExit('Snapshot mismatch')
for k,r in rows.items():
    if r['sha256']!={'form.xml':hashlib.sha256((p/'comparison-only'/k/'form.xml').read_bytes()).hexdigest()}:
        raise SystemExit('XML mismatch')
print('Verified 156 XMLs')
PY
sudo -n bash -ec 'cd "$1"; sha256sum --strict -c SHA256SUMS' bash "$dir/$backup"
archive(){
    sudo -n nice -n 15 tar -cf - -C "/home/azureuser/$base" snapshot -C "$dir" "$backup"
}
tmp=$(mktemp -d)
trap 'rm -f "$tmp/encrypted"; rmdir "$tmp"' EXIT
IFS= read -rs -p 'New backup passphrase (20+ characters): ' secret </dev/tty
echo
if (( ${#secret} < 20 )); then echo 'Passphrase too short'; exit 1; fi
g=(gpg --no-options --batch --no-symkey-cache --pinentry-mode loopback --passphrase-fd 3)
archive | "${g[@]}" --cipher-algo AES256 --s2k-mode 3 --s2k-count 65011712 --compress-algo none -o "$tmp/encrypted" -c 3<<<"$secret"
unset secret
IFS= read -rs -p 'Repeat backup passphrase to verify decryption: ' confirm </dev/tty
echo
actual=$("${g[@]}" -d "$tmp/encrypted" 3<<<"$confirm" | sha256sum)
unset confirm
expected=$(archive | sha256sum)
test "$actual" = "$expected" || exit 1
mv "$tmp/encrypted" "$file"
sha256sum "$file" > "$file.sha256"
echo 'Encrypted archive verified on Azure'
'@
$encoded = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($job.Replace("`r","")))
ssh -tt -o ServerAliveInterval=30 -o IdentitiesOnly=yes -i $key $server "bash <(echo $encoded | base64 -d)"
if ($LASTEXITCODE -ne 0) { throw 'Remote archive verification failed or SSH disconnected.' }
$dest = Join-Path $folder $name
$stage = Join-Path $folder ([guid]::NewGuid().ToString())
New-Item -ItemType Directory -Path $stage | Out-Null
scp -o ServerAliveInterval=30 -o IdentitiesOnly=yes -i $key "${server}:/home/azureuser/$name*" "$stage"
if ($LASTEXITCODE -ne 0) { throw 'Transfer incomplete. Run again to download.' }
$copy = Join-Path $stage $name
$hash = ((Get-Content "$copy.sha256" -Raw) -split '\s+')[0]
if ($hash -notmatch '^[a-f0-9]{64}$' -or (Get-FileHash $copy -Algorithm SHA256).Hash -ne $hash) { throw 'Checksum mismatch' }
if (!(Test-Path $dest)) {
    Move-Item $copy $dest
    Move-Item "$copy.sha256" "$dest.sha256"
} else { $dest = $copy }
Write-Host "VERIFIED ENCRYPTED COPY: $dest"
