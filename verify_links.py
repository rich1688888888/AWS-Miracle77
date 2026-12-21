import urllib.request
import urllib.parse
import ssl
import json
import base64

ctx = ssl._create_unverified_context()

links = {
    "台南市": "https://data.tainan.gov.tw/Resource/1c7e82f0-d6b2-4b20-aeff-5c768100f82c",
    "高雄市": "https://kcpd.kcg.gov.tw/cp.aspx?n=693052840FE00C08&s=B0B96DBA196D0171",
    "新竹縣": "https://www.google.com/goto?url=CAESkQEB6zswFfSy8nYJi79SlFpmqfjWu-fmUYVwfXPSNuMfUsitB4PM8JoSwUcKWu1su9TV-1hMsPWNMDxbpsEjhqdrWC__U9_8dyAr8XV0m4VNxuGrp-j3Ro2ow_AWxvMzbZSv9eqouZqJkCJnL3DoC9Fxw_qLD3_b0lEvcA0EN1K3wM-KbUDl_kNYVUy6zW9Zivde",
    "苗栗縣": "https://www.google.com/goto?url=CAESkQEB6zswFQJAbJSzJ_lRJvkuvX7YzbC7W-b644x9SpL2IljzkAholGt8jHioOveuISn7uhHfZL3uPSCuslxOIm17_agvR8yJ65BdoZyeGB7WMojD_PNIsQrBzQUcfUcsQLSE6JQHlMXJvRTWpOAIv9fDAVdSraDK009aKLY_9ClVIsj-K7mCq2PL1gXC4T-L-ma5",
    "彰化縣": "https://www.chpb.gov.tw/FileList/C004200?SubCategoryID=b41fcf60-8d2b-4a7d-8a58-3e5e7e691e2b&ID=8b9b1d56-5995-4d2b-801d-47575a2cd9f1&PageIndex=1&PageType=1",
    "南投縣": "https://www.ncpd.gov.tw/sub/table/index.aspx?Parser=5,30,1147,737",
    "雲林縣": "https://ylhpb.yunlin.gov.tw/Traffic/News_Content.aspx?n=31207&sms=22409&s=589315#",
    "嘉義縣": "https://www-ws.e-land.gov.tw/Download.ashx?u=LzAwMS9VcGxvYWQvb2xkRmlsZS9pbGNwYi%2FoqK3nva7lnLDpu57kuIDopr3ooahfMTgxNjMzMTI0Ni5wZGY%3D&n=6Kit572u5Zyw6bue5LiA6Ka96KGoXzE4MTYzMzEyNDYucGRm",
    "屏東縣": "https://www.pthg.gov.tw/policetraffic/cp.aspx?n=AF7270DA750D43DC&s=6B28FED0B0336030",
    "宜蘭縣": "https://www.ilcpb.gov.tw/News_Content.aspx?n=16373&s=402063",
    "花蓮縣": "https://data.gov.tw/dataset/177297",
    "澎湖縣": "https://data.gov.tw/dataset/172940",
    "金門縣": "https://www-ws.e-land.gov.tw/Download.ashx?u=LzAwMS9VcGxvYWQvNTM5L3JlbGZpbGUvMTcwMTIvNDA0NTY3LzQ3ZDFmZjRhLWZkMTgtNDc1Yi04Zjc0LWJhNzhjY2ZmYWI4ZC5wZGY%3D&n=6YeR6ZaA57ij6K2m5a%2Bf5bGA5Zu65a6a5byP56eR5a245YSA5Zmo5Z%2B35rOV6Kit5YKZ6Kit572u5Zyw6bue5LiA6Ka96KGoLnBkZg%3D%3D",
    "連江縣": "https://www.traffic.police.ntpc.gov.tw/dl-33934-d2578c24-0d05-4b7d-b7f2-9bb9fd832e3e.html",
    "基隆市": "https://www.traffic.police.ntpc.gov.tw/dl-32870-32d76b84-c86f-4a8f-b756-52dcb6b2de67.html",
    "新竹市": "https://data.gov.tw/dataset/178144",
    "嘉義市": "https://www.google.com/goto?url=CAESkQEB6zswFfeD6qJNGc_jAC9ryj9sIGKN61fi8sw1dvvtNXE6m5cKX54b1YL-YJ-4M1fJbJXMF8oZhQBsOtl55mfmvCaDLKe5yYpxMxaTFo3zHbWrw82k4SGXQ11S6pZE9zQD4f70C5Ygl-A3SyHT0mXKBFhpNnwOVc9V7sA94x22dfnXmUD7Q6kexaZ9EhVvbc1q"
}

results = {}
for city, url in links.items():
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'})
        with urllib.request.urlopen(req, context=ctx, timeout=8) as resp:
            final_url = resp.geturl()
            ctype = resp.headers.get('Content-Type', '')
            length = resp.headers.get('Content-Length', 'unknown')
            results[city] = {
                'status': resp.status,
                'final_url': final_url,
                'content_type': ctype,
                'length': length
            }
    except Exception as e:
        results[city] = {'error': str(e)}

with open('links_verification.json', 'w', encoding='utf-8') as f:
    json.dump(results, f, ensure_ascii=False, indent=2)

print("Verification complete. Results saved to links_verification.json")
