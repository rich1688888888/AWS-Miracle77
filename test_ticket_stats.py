import unittest
from ticket_stats import combine, parse


class TicketStatsTests(unittest.TestCase):
    def body(self, rows):
        return ('日期,轄區單位,設置位置,當月累計件數\n'+rows).encode()

    def test_cumulative_values_are_not_added(self):
        result=parse(self.body('1150101,甲局,A,10\n1150131,甲局,A,70\n1150201,甲局,A,3\n1150131,甲局,A,70\n'), 'official')
        self.assertEqual([70,3],[r['count'] for r in result['rows']])

    def test_conflicts_and_missing_counts_require_review(self):
        for rows in ('1150131,甲局,A,1\n1150131,甲局,A,2\n','1150131,甲局,A,\n'):
            with self.assertRaises(ValueError):parse(self.body(rows),'official')

    def test_annual_files_are_joined_without_duplicates(self):
        old=parse(self.body('1141231,甲局,A,5\n'),'114')
        new=parse(self.body('1150131,乙局,B,7\n'),'115')
        result=combine([old,new])
        self.assertEqual(['2025-12','2026-01'],[r['period'] for r in result['rows']])
        self.assertEqual(['114','115'],[s['url'] for s in result['sources']])
        with self.assertRaises(ValueError):combine([new,new])
