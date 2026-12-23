"""Canonical HTTPS Chat Completions destination, with no URL credentials or redirects."""
import http.client
import ipaddress
import re
import socket
import ssl
from urllib.parse import urlsplit

OFFICIAL='https://api.deepseek.com'
SUFFIX='/chat/completions'


def base(url):
    if not isinstance(url,str) or len(url)>320 or not url.isascii() or not re.fullmatch(
            r'https://[A-Za-z0-9.\-]+(?::[0-9]{1,5})?(?:/[a-zA-Z0-9._~/-]*)?',url):
        raise ValueError('请填写 HTTPS API 基址，不能含账号、密钥、查询参数或片段。')
    parts=urlsplit(url)
    host=parts.hostname
    labels=host.split('.')
    if (len(labels)<2 or len(host)>253 or not re.fullmatch('[a-z]{2,63}',labels[-1])
            or labels[-1] in ('local','internal','localhost','lan','home')
            or any(not re.fullmatch('[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?',x) for x in labels)):
        raise ValueError('中转站需使用完整的公网域名。')
    try:
        port=parts.port
        if port==0:raise ValueError
    except ValueError:
        raise ValueError('请检查 API 端口。') from None
    path=parts.path.rstrip('/').removesuffix(SUFFIX)
    if '//' in path or any(x in ('.','..') for x in path.split('/')) or re.search('sk-[a-z0-9_-]{8,}',path,re.I):
        raise ValueError('请检查路径，不能把密钥写进 URL。')
    return 'https://'+host+(':'+str(port) if port and port!=443 else '')+path


def model(value):
    if not isinstance(value,str) or not re.fullmatch('[A-Za-z0-9][A-Za-z0-9.:_/-]{0,119}',value):
        raise ValueError('请填写中转站提供的模型 ID。')
    return value


def public_connect(address,timeout,source_address):
    # Connect directly to a checked numeric address. TLS still verifies the requested hostname.
    host,port=address
    for family,kind,proto,_,addr in socket.getaddrinfo(host,port,type=socket.SOCK_STREAM):
        ip=ipaddress.ip_address(addr[0])
        if not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local:
            continue
        sock=socket.socket(family,kind,proto)
        try:
            sock.settimeout(timeout)
            if source_address:sock.bind(source_address)
            sock.connect(addr)
            return sock
        except OSError:
            sock.close()
    raise OSError('没有可连接的公网地址')


def connection(url):
    url=base(url)
    parts=urlsplit(url)
    conn=http.client.HTTPSConnection(parts.hostname,parts.port or 443,timeout=15,context=ssl.create_default_context())
    if url!=OFFICIAL:
        conn._create_connection=public_connect
    return conn,parts.path+SUFFIX
