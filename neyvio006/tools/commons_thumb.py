import json,sys,time,urllib.request,urllib.parse,os,urllib.error
UA="NeyvioMediaBot/1.0 (generic research client)"
def get(u,binary=False):
    for k in range(8):
        try:
            r=urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":UA}),timeout=60)
            return r.read()
        except urllib.error.HTTPError as e:
            ra=int(e.headers.get("retry-after") or 10); print("  wait",e.code,ra,flush=True); time.sleep(min(ra+2,90))
        except Exception as e:
            time.sleep(5)
    raise SystemExit("fail "+u)
out=sys.argv[1]; w=sys.argv[2]; titles=sys.argv[3:]; os.makedirs(out,exist_ok=True)
p={"action":"query","titles":"|".join(titles),"prop":"imageinfo","iiprop":"url|size|extmetadata","iiurlwidth":w,"iiextmetadatafilter":"LicenseShortName|Artist|LicenseUrl|DateTimeOriginal","format":"json"}
d=json.loads(get("https://commons.wikimedia.org/w/api.php?"+urllib.parse.urlencode(p)))
norm={n["to"]:n["from"] for n in d["query"].get("normalized",[])}
meta={}
pages={norm.get(pg["title"],pg["title"]):pg for pg in d["query"]["pages"].values()}
for i,t in enumerate(titles):
    pg=pages.get(t) or pages.get(t.replace("_"," "))
    if not pg or "imageinfo" not in pg: print("missing",t); continue
    ii=pg["imageinfo"][0]; fn=os.path.join(out,f"{i:02d}.jpg")
    if not os.path.exists(fn): open(fn,"wb").write(get(ii["thumburl"])); time.sleep(1)
    m=ii.get("extmetadata",{})
    meta[fn]={"title":t,"page":ii.get("descriptionurl"),"orig":ii["url"],"thumb":ii["thumburl"],"size":f'{ii["width"]}x{ii["height"]}',"license":m.get("LicenseShortName",{}).get("value"),"artist":m.get("Artist",{}).get("value"),"date":m.get("DateTimeOriginal",{}).get("value")}
    print(fn,t,meta[fn]["license"],flush=True)
json.dump(meta,open(os.path.join(out,"meta.json"),"w"),ensure_ascii=False,indent=1)
