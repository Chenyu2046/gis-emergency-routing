"""Explicit optional HTTP gzip for large JSON, preserving the response body semantics."""
import gzip
from fastapi.responses import JSONResponse,Response

MIN_GZIP_BYTES=32768
GZIP_LEVEL=3

def accepts_gzip(value):
    choices={}
    for item in (value or '').split(','):
        name,*params=(x.strip() for x in item.split(';'))
        if not name:continue
        q=1.
        for param in params:
            k,sep,v=param.partition('=')
            if sep and k.strip().lower()=='q':
                try:q=float(v)
                except ValueError:q=0.
                if not 0<=q<=1:q=0.
        key=name.lower();choices[key]=max(choices.get(key,0.),q)
    return choices.get('gzip',choices.get('*',0.))>0.

def compress_json_bytes(raw):
    # mtime=0: identical immutable body produces reproducible cached bytes.
    return gzip.compress(raw,compresslevel=GZIP_LEVEL,mtime=0)

def byte_response(raw,request,compressed=None,*,status_code=200):
    headers={}
    if len(raw)>=MIN_GZIP_BYTES:
        headers['Vary']='Accept-Encoding'
        if accepts_gzip(request.headers.get('accept-encoding')):
            encoded=compress_json_bytes(raw) if compressed is None else compressed
            if len(encoded)<len(raw):
                headers['Content-Encoding']='gzip'
                return Response(encoded,status_code=status_code,media_type='application/json',headers=headers)
    return Response(raw,status_code=status_code,media_type='application/json',headers=headers)

def adaptive_json(content,request,*,status_code=200):
    response=JSONResponse(content,status_code=status_code)
    if len(response.body)<MIN_GZIP_BYTES:return response
    return byte_response(response.body,request,status_code=status_code)
