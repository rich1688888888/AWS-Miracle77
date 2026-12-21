"""Create an isolated local preview; production API URL stays unchanged."""
from pathlib import Path
import shutil

root = Path(__file__).resolve().parent
out = root/'audit/coverage-20261019/preview'
out.mkdir(exist_ok=True)
for name in ('map.html', 'analytics.html', 'style.css'):
    shutil.copy2(root/name, out/name)
shutil.copy2(root/'audit/local_preview_data.json', out/'data.json')
script = (root/'script.js').read_text(encoding='utf-8')
script = script.replace('https://l2thp552lo6l5l5smr3gqfhdqe0mohmf.lambda-url.us-east-1.on.aws/', 'data.json')
(out/'script.js').write_text(script, encoding='utf-8')
analytics = (root/'analytics.html').read_text(encoding='utf-8')
analytics = analytics.replace('https://l2thp552lo6l5l5smr3gqfhdqe0mohmf.lambda-url.us-east-1.on.aws/', 'data.json')
(out/'analytics.html').write_text(analytics, encoding='utf-8')
