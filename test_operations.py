import io,json,unittest,zipfile
from datetime import datetime,timedelta,timezone
from operations import check_dataset,digest,validate_archive,fresh
from verify_cloud import verify_runtime
from unittest.mock import Mock,patch
from operations import daily_catchup

class OperationsTests(unittest.TestCase):
    def make_archive(self,corrupt=False):
        data=json.dumps([{'dataset_version':'a'*64}]).encode()
        current=dict(dataset_version='a'*64,snapshot_key='data-snapshots/'+'a'*64+'.json',snapshot_sha256=digest(data),row_count=1)
        manifest=dict(dataset=current,files={current['snapshot_key']:dict(sha256=digest(data),bytes=len(data))})
        output=io.BytesIO()
        with zipfile.ZipFile(output,'w') as z:
            z.writestr(current['snapshot_key'],b'corrupted' if corrupt else data)
            z.writestr('manifest.json',json.dumps(manifest))
        return output.getvalue()
    def test_backup_round_trip_and_corruption_rejection(self):
        self.assertEqual('a'*64,validate_archive(self.make_archive())['dataset']['dataset_version'])
        with self.assertRaises(ValueError):validate_archive(self.make_archive(True))
    def test_row_count_mismatch_is_unhealthy(self):
        data=b'[]'
        with self.assertRaises(ValueError):check_dataset(data,dict(snapshot_sha256=digest(data),row_count=1))
    def test_stale_and_future_reports_do_not_pass(self):
        now=datetime.now(timezone.utc)
        self.assertTrue(fresh((now-timedelta(hours=12)).isoformat(),now,36))
        self.assertFalse(fresh((now-timedelta(hours=37)).isoformat(),now,36))
        self.assertFalse(fresh((now+timedelta(days=2)).isoformat(),now,36))
    def test_deployment_preserves_newer_runtime_checks(self):
        old={'checked_at':'2026-10-29T01:00:00+00:00','status':'healthy','checks':[{'ok':True}]}
        new={**old,'checked_at':'2026-10-29T01:15:00+00:00','status':'degraded','checks':[{'ok':False}]}
        verify_runtime('assets/health-status.json',json.dumps(new),json.dumps(old))
        with self.assertRaises(ValueError):verify_runtime('assets/health-status.json',json.dumps(old),json.dumps(new))
    def test_catchup_runs_only_missing_taiwan_day_jobs(self):
        now=datetime(2026,10,30,8,0,tzinfo=timezone.utc);session=Mock()
        session.client.return_value.invoke.return_value={'Payload':io.BytesIO(b'{}')}
        with patch('operations.read_json',return_value={'last_attempt_at':'2026-10-29T04:00:00+00:00'}),patch('operations.backup') as backup:
            daily_catchup(session,now);backup.assert_called_once_with(session,now)
            session.client.return_value.invoke.assert_called_once()
        session.reset_mock()
        with patch('operations.read_json',return_value={'last_attempt_at':now.isoformat()}),patch('operations.backup') as backup:
            daily_catchup(session,now);backup.assert_not_called();session.client.return_value.invoke.assert_not_called()

if __name__=='__main__':unittest.main()
