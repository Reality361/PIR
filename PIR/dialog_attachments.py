"""Local input paths and the Windows clipboard for Dialog-Codex."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

IMAGES={'.png','.jpg','.jpeg','.gif','.webp'}
QUOTED_PATHS=re.compile(r'(?:[^\s"]+|"[^"]+")(?=\s|$)')

CLIPBOARD=r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
if ([Windows.Forms.Clipboard]::ContainsFileDropList()) {
    ConvertTo-Json -Compress -InputObject @([Windows.Forms.Clipboard]::GetFileDropList() | ForEach-Object { $_ })
} elseif ([Windows.Forms.Clipboard]::ContainsImage()) {
    $image = [Windows.Forms.Clipboard]::GetImage()
    try { $image.Save($env:PIR_CLIPBOARD_IMAGE, [Drawing.Imaging.ImageFormat]::Png) } finally { $image.Dispose() }
    '[]'
} elseif ([Windows.Forms.Clipboard]::ContainsText()) {
    ConvertTo-Json -Compress -InputObject ([Windows.Forms.Clipboard]::GetText())
} else { 'null' }
"""


class Attachments:
    def __init__(self,directory):
        self.directory=directory
        self.paths=[]
        self.captures=[]

    def add(self,text,work):
        text=text.strip()
        if not text:raise ValueError('Enter at least one file path.')
        if (work/text.strip('"')).is_file():
            names=[text.strip('"')]
        else:
            matches=QUOTED_PATHS.findall(text)
            if re.sub(r'\s+','',text)!=re.sub(r'\s+','',''.join(matches)):
                raise ValueError('Put paths with spaces inside double quotes.')
            names=[name.strip('"') for name in matches]
        self.add_paths([work/name for name in names])

    def add_paths(self,paths):
        updated=list(self.paths)
        for path in paths:
            if not path.is_file():raise ValueError('File unavailable: '+str(path))
            path=path.resolve()
            if path not in updated:updated.append(path)
        if len(updated)>10:raise ValueError('Attach up to 10 files per turn.')
        self.paths=updated

    def try_drop(self,line,work):
        candidate=line.strip().lstrip('"')
        if not candidate or not (Path(candidate).is_absolute() or candidate.startswith(('.\\','./'))):
            return False
        try:self.add(line,work)
        except (ValueError,OSError):return False
        return True

    def paste(self,work):
        if os.name!='nt':raise ValueError('Clipboard capture requires Windows. Use /attach PATHS.')
        with tempfile.NamedTemporaryFile(prefix='clipboard-',suffix='.png',dir=self.directory,delete=False) as tmp:
            path=Path(tmp.name)
        try:
            command='[Console]::OutputEncoding = [Text.UTF8Encoding]::new(); '+CLIPBOARD
            result=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-STA','-Command',command],
                                  env=dict(os.environ,PIR_CLIPBOARD_IMAGE=str(path.resolve())),
                                  capture_output=True,encoding='utf8',timeout=15)
            if result.returncode:raise ValueError('Could not read the Windows clipboard.')
            copied=json.loads(result.stdout)
            if path.stat().st_size:
                self.add_paths([path])
                self.captures.append(path)
            elif isinstance(copied,str):self.add(copied,work)
            elif copied:self.add_paths([Path(name) for name in copied])
            else:raise ValueError('Copy files, file paths or an image first.')
        except subprocess.TimeoutExpired:
            raise ValueError('Clipboard read timed out. Try again.') from None
        finally:
            if path not in self.captures:path.unlink(missing_ok=True)

    def prepare(self):
        files,images=[],[]
        for path in self.paths:
            if not path.is_file():raise ValueError('Attachment unavailable: '+str(path))
            (images if path.suffix.lower() in IMAGES else files).append(str(path))
        return files,images

    def clear(self):
        for path in self.captures:path.unlink(missing_ok=True)
        self.paths.clear()
        self.captures.clear()
