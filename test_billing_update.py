import unittest
from datetime import datetime,timezone
from decimal import Decimal
from unittest.mock import Mock,patch
import io,json
import billing_update as billing


class BillingTests(unittest.TestCase):
    def test_next_taiwan_day_updates_even_after_late_previous_run(self):
        now=datetime(2026,10,30,3,tzinfo=timezone.utc)
        session=Mock();client=session.client.return_value
        client.get_caller_identity.return_value={'Account':billing.ACCOUNT}
        client.get_object.return_value={'Body':io.BytesIO(json.dumps({'last_attempt_at':'2026-10-29T10:00:00+00:00','status':'available'}).encode())}
        with patch.object(billing.boto3,'Session',return_value=session),patch.object(billing,'datetime') as clock,patch.object(billing,'collect',return_value={'status':'available','rows':[]}) as collect:
            clock.now.return_value=now;clock.fromisoformat.side_effect=datetime.fromisoformat
            billing.lambda_handler({},None)
            collect.assert_called_once_with(session,now)

    def test_exact_small_costs_and_credits_do_not_round_to_zero(self):
        totals=billing.summarize([{'unit':'USD','amount':'0.0033432672'},{'unit':'USD','amount':'-0.000146528'}])
        self.assertEqual(Decimal('0.0031967392'),Decimal(totals['net_cost_usd']))
        self.assertEqual('-0.000146528',totals['adjustments_usd'])

    def test_failure_preserves_real_previous_amounts(self):
        old=dict(rows=[{'amount':'0.01'}],net_cost_usd='0.01',last_success_at='old')
        result=billing.retain_on_failure(old,datetime.now(timezone.utc),'AccessDeniedException')
        self.assertEqual('stale',result['status']);self.assertEqual('0.01',result['net_cost_usd'])
        self.assertEqual('old',result['last_success_at'])
        self.assertIsNone(billing.retain_on_failure({},datetime.now(timezone.utc),'Denied')['net_cost_usd'])

    def test_query_is_scoped_to_the_lab_account(self):
        session=Mock();session.client.return_value.get_cost_and_usage.return_value={'ResultsByTime':[]}
        result=billing.collect(session,datetime(2026,10,29,tzinfo=timezone.utc))
        params=session.client.return_value.get_cost_and_usage.call_args.kwargs
        self.assertEqual([billing.ACCOUNT],params['Filter']['Dimensions']['Values'])
        self.assertEqual('no_data',result['status']);self.assertIsNone(result['net_cost_usd'])

    def test_public_snapshot_omits_raw_errors_and_account_identity(self):
        report=dict(status='no_data',period_start='2026-09-21',period_end_exclusive='2026-10-30',checked_at='now',rows=[],account=billing.ACCOUNT,errors=['private'])
        public=billing.public_snapshot(report)
        self.assertNotIn('account',public);self.assertNotIn('errors',public)
