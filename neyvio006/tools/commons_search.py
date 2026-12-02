import json,sys,time,urllib.request,urllib.parse
UA="NeyvioMediaBot/1.0 (generic research client)"
def q(term,n=15):
    p={"action":"query","generator":"search","gsrnamespace":"6","gsrlimit":str(n),"gsrsearch":term+" filetype:bitmap","prop":"imageinfo","iiprop":"url|size|extmetadata","iiextmetadatafilter":"LicenseShortName|Artist","format":"json"}
    u="https://commons.wikimedia.org/w/api.php?"+urllib.parse.urlencode(p)
    for i in range(5):
        try:
            r=urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":UA}),timeout=30); return json.load(r)
        except Exception as e:
            time.sleep(3*(i+1))
    return {}
for t in sys.argv[1:]:
    print("==",t)
    d=q(t)
    for pg in d.get("query",{}).get("pages",{}).values():
        ii=pg["imageinfo"][0]; m=ii.get("extmetadata",{})
        print(f'{ii["width"]}x{ii["height"]} | {m.get("LicenseShortName",{}).get("value","?")} | {pg["title"]}')
    time.sleep(2)
