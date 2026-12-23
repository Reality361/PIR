"""Chat Completions via public HTTPS or explicitly approved private IPv4 HTTP."""
import http.client
import ipaddress
import re
import socket
import ssl
from urllib.parse import urlsplit

OFFICIAL='https://api.deepseek.com'
SUFFIX='/chat/completions'


LAN_RANGES=tuple(map(ipaddress.IPv4Network,('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16','127.0.0.1/32')))


def is_lan_ip(host):
    try:
        ip=ipaddress.IPv4Address(host)
    except ValueError:
        return False
    return str(ip)==host and any(ip in subnet for subnet in LAN_RANGES)


def base(url):
    if not isinstance(url,str) or len(url)>320 or not url.isascii() or not re.fullmatch(
            r'https?://[A-Za-z0-9.\-]+(?::[0-9]{1,5})?(?:/[a-zA-Z0-9._~/-]*)?',url):
        raise ValueError('Enter HTTPS or LAN HTTP Base URL, No credentials, key, query strings or fragments allowed.')
    parts=urlsplit(url)
    host=parts.hostname
    labels=host.split('.')
    if parts.scheme=='http':
        if not is_lan_ip(host):
            raise ValueError('HTTP Only 10.x, 172.16–31.x, 192.168.x or 127.0.0.1 full IPv4 address. For public networks use HTTPS.')
    elif (len(labels)<2 or len(host)>253 or not re.fullmatch('[a-z]{2,63}',labels[-1])
            or labels[-1] in ('local','internal','localhost','lan','home')
            or any(not re.fullmatch('[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?',x) for x in labels)):
        raise ValueError('HTTPS Use a full public domain for the relay.')
    try:
        port=parts.port
        if port==0:raise ValueError
    except ValueError:
        raise ValueError('Check API Port.') from None
    path=parts.path.rstrip('/').removesuffix(SUFFIX)
    if path.endswith(('/',SUFFIX)) or '//' in path or any(x in ('.','..') for x in path.split('/')) or re.search('sk-[a-z0-9_-]{8,}',path,re.I):
        raise ValueError('Check path, Do not include keys in URL.')
    default=443 if parts.scheme=='https' else 80
    return parts.scheme+'://'+host+(':'+str(port) if port and port!=default else '')+path


def model(value):
    if not isinstance(value,str) or not re.fullmatch('[A-Za-z0-9][A-Za-z0-9.:_/-]{0,119}',value):
        raise ValueError('Enter the relay model ID.')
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
    raise OSError('No reachable public address')


def connection(url,*,allow_http=False):
    url=base(url)
    parts=urlsplit(url)
    if parts.scheme=='http':
        if allow_http is not True:
            raise ValueError('LAN access unconfirmed HTTP Unencrypted.')
        # Only canonical numeric IPv4 literals pass base(). No proxy or redirect handling.
        return http.client.HTTPConnection(parts.hostname,parts.port or 80,timeout=15),parts.path+SUFFIX
    conn=http.client.HTTPSConnection(parts.hostname,parts.port or 443,timeout=15,context=ssl.create_default_context())
    if url!=OFFICIAL:
        conn._create_connection=public_connect
    return conn,parts.path+SUFFIX
