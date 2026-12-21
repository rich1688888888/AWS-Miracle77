"""Build the portable free-core snapshot from a validated dataset generation."""
import json
from datetime import datetime, timezone
from pathlib import Path

from auth_common import is_speed

KEY = 'assets/traffic-core.json'
FIELDS = ('id', 'city', 'district', 'location', 'type', 'rules', 'latitude',
          'longitude', 'coordinate_status', 'coordinate_source', 'coordinate_note',
          'data_source', 'source_url', 'operational_status', 'equipment_mode',
          'geometry_type', 'geometry', 'record_role', 'direction', 'dataset_version')


def build(records, version, published_at=None):
    if not records or not version:
        raise ValueError('A nonempty validated generation is required')
    rows = []
    for record in records:
        if record.get('dataset_version') != version:
            raise ValueError('Mixed dataset generations')
        if is_speed(record):
            continue
        row = {key: record[key] for key in FIELDS if key in record}
        row['id'] = record.get('logical_id', record['id'])
        rows.append(row)
    if not rows or len({row['id'] for row in rows}) != len(rows):
        raise ValueError('Empty core snapshot or duplicate IDs')
    return dict(schema_version=1, scope='free-core', dataset_version=version,
                published_at=published_at, generated_at=datetime.now(timezone.utc).isoformat(),
                row_count=len(rows), rows=rows)


def publish(s3, records, version, published_at=None):
    snapshot = build(records, version, published_at)
    body = json.dumps(snapshot, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    s3.put_object(Bucket='miracle77-web', Key=KEY, Body=body,
                  ContentType='application/json; charset=utf-8', CacheControl='no-cache')
    if s3.get_object(Bucket='miracle77-web', Key=KEY)['Body'].read() != body:
        raise RuntimeError('Public core snapshot readback mismatch')
    return snapshot


if __name__ == '__main__':
    from dataset_upload import prepare_records
    records, version, _ = prepare_records()
    snapshot = build(records, version)
    Path(KEY).write_text(json.dumps(snapshot, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    print(f'Prepared {snapshot["row_count"]} free-core records, version {version}')
