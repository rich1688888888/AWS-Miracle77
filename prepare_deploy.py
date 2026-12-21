"""Package only reviewed website assets and the Lambda handler; never upload."""
import hashlib
import json
import shutil
import zipfile
from pathlib import Path

ROOT=Path(__file__).resolve().parent
WEB_FILES=['index.html','map.html','analytics.html','architecture.html','poc.html','budget.html','log.html','style.css','dark-hud.css','script.js','trip.css','trip.js','trip-config.js','history.js','analytics.js','ticket-stats.js','source-status.js','billing.js','operations.js','auth.js','auth.css','admin.html','feedback.html','admin.js','feedback.js','insights.js','insights.css']


def main():
    import sync_site_info
    sync_site_info.main()
    import verify_site_info
    verify_site_info.main()
    site=ROOT/'deploy/site'
    site.mkdir(parents=True,exist_ok=True)
    allowed=set(WEB_FILES)
    allowed.add('traffic-data.js')
    allowed.add('trip-local.js')
    allowed.add('final-api.js')
    for folder in ('images','assets'):
        source=ROOT/folder
        if source.exists():
            for path in source.rglob('*'):
                if path.is_file():
                    if path.is_symlink() or not path.resolve().is_relative_to(source.resolve()):
                        raise ValueError(f'Unexpected external asset: {path}')
                    allowed.add(path.relative_to(ROOT).as_posix())
    backup_names=sorted(allowed-{'assets/health-status.json','assets/backup-status.json','assets/backup-files.json'})
    (ROOT/'assets/backup-files.json').write_text(json.dumps(backup_names,indent=2),encoding='utf-8')
    allowed.add('assets/backup-files.json')
    unexpected=[p for p in site.rglob('*') if p.is_file() and p.relative_to(site).as_posix() not in allowed]
    if unexpected:
        raise ValueError(f'Unexpected files in website package: {unexpected}')
    for name in sorted(allowed):
        target=site/name
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(ROOT/name,target)
    archive=ROOT/'deploy/lambda.zip'
    with zipfile.ZipFile(archive,'w',compression=zipfile.ZIP_DEFLATED) as target:
        target.write(ROOT/'lambda_clean.py','lambda_function.py')
    manifest={name:hashlib.sha256((site/name).read_bytes()).hexdigest() for name in sorted(allowed)}
    (ROOT/'deploy/manifest.json').write_text(json.dumps(dict(site_files=manifest,lambda_zip_sha256=hashlib.sha256(archive.read_bytes()).hexdigest()),indent=2),encoding='utf-8')
    print(f'Prepared {len(allowed)} public website files and deploy/lambda.zip. No AWS calls.')


if __name__=='__main__':main()
