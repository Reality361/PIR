"""Windows generic credential for this user and data directory. Never return it to the UI."""
import ctypes as C
import hashlib
import os
import re
from ctypes import wintypes as W


class Credential(C.Structure):
    _fields_=[('Flags',W.DWORD),('Type',W.DWORD),('TargetName',W.LPWSTR),('Comment',W.LPWSTR),
              ('LastWritten',W.FILETIME),('CredentialBlobSize',W.DWORD),('CredentialBlob',C.c_void_p),
              ('Persist',W.DWORD),('AttributeCount',W.DWORD),('Attributes',C.c_void_p),
              ('TargetAlias',W.LPWSTR),('UserName',W.LPWSTR)]


def validated(s):
    if not isinstance(s,str) or not re.fullmatch(r'[A-Za-z0-9._-]{12,256}',s):
        raise ValueError('Invalid key format, Check selection DeepSeek API Key.')
    return s


def target(path):
    tag=hashlib.sha256(os.path.normcase(str(path.resolve())).encode()).hexdigest()[:24]
    return 'PIR/DeepSeek/'+tag


def manage(path,action,value=None):
    if os.name!='nt':
        raise ValueError('Platform does not support Windows Credential Manager, Select session storage.')
    lib=C.WinDLL('advapi32.dll',use_last_error=True)
    ptr=C.POINTER(Credential)
    name=target(path)
    if action=='write':
        fn=lib.CredWriteW
        fn.argtypes=[ptr,W.DWORD]
        raw=validated(value).encode('ascii')
        buf=C.create_string_buffer(raw)
        item=Credential(Type=1,TargetName=name,CredentialBlobSize=len(raw),
                        CredentialBlob=C.addressof(buf),Persist=2,UserName='PIR')
        try:
            if not fn(C.byref(item),0):raise ValueError('Cannot save Windows credential. Use session storage instead.')
        finally:
            C.memset(C.addressof(buf),0,len(raw))
    elif action=='delete':
        fn=lib.CredDeleteW
        fn.argtypes=[W.LPCWSTR,W.DWORD,W.DWORD]
        if not fn(name,1,0) and C.get_last_error()!=1168:raise ValueError('Cannot delete Windows credential.')
    elif action=='read':
        fn=lib.CredReadW
        fn.argtypes=[W.LPCWSTR,W.DWORD,W.DWORD,C.POINTER(ptr)]
        lib.CredFree.argtypes=[C.c_void_p]
        lib.CredFree.restype=None
        entry=ptr()
        if not fn(name,1,0,C.byref(entry)):
            if C.get_last_error()==1168:return ''
            raise ValueError('Cannot read Windows credential.')
        try:
            blob=entry.contents
            raw=C.string_at(blob.CredentialBlob,blob.CredentialBlobSize)
            return validated(raw.decode('ascii',errors='replace'))
        finally:
            lib.CredFree(entry)
    else:raise ValueError('Unknown credential action.')
