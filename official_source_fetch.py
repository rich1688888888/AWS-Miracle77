"""IAM-only secondary-region retrieval of three exact registered government CSVs."""
import base64
import ssl
import socket
from urllib.request import Request, urlopen

SOURCES={
 'chiayi_county_speed':'https://ws-tm.cyhg.gov.tw/001/Upload/1330/relfile/13620/248277/fbeb26a9-8a31-4162-96f5-22ab1b99c32a.csv',
 'chiayi_county_tech':'https://ws-tm.cyhg.gov.tw/001/Upload/1330/relfile/13620/256051/b66743e4-ca79-4ae3-a14f-6a2a42b1b103.csv',
 'pingtung_tech':'https://www-ws.pthg.gov.tw/Upload/2015pthg/0/relfile/0/0/6a3e921a-ff5f-4de3-90ab-1d2094ad1170.csv'
}


def lambda_handler(event,context):
    key=event.get('key')
    if key not in SOURCES:raise ValueError('Unregistered official source')
    url=SOURCES[key]
    original=socket.getaddrinfo
    socket.getaddrinfo=lambda host,port,family=0,type=0,proto=0,flags=0: original(host,port,socket.AF_INET,type,proto,flags)
    tls=ssl.create_default_context()
    if key.startswith('chiayi_'):tls.set_ciphers('ECDHE+AESGCM:ECDHE+CHACHA20')
    try:
        with urlopen(Request(url,headers={'User-Agent':'Miracle77-monthly-update/1.0'}),timeout=25,context=tls) as response:
            if response.url!=url:raise ValueError('Source endpoint redirected; review required')
            body=response.read(1_000_001)
    finally:
        socket.getaddrinfo=original
    if len(body)>1_000_000 or b'<html' in body[:500].lower():raise ValueError('Invalid source body')
    return dict(key=key,url=url,body=base64.b64encode(body).decode())
