"""Regression tests for inherited false positive coordinate matches."""
import unittest
import geocode_nlsc as geo
from geocode_nlsc import match_result, road_tokens, has_house_number


class VerificationTests(unittest.TestCase):
    def test_source_road_without_section_matches_candidate_section(self):
        self.assertTrue(geo.road_token_matches('中山東路', '中山東路1段'))
        self.assertFalse(geo.road_token_matches('中山東路1段', '中山東路2段'))

    def test_three_road_source_accepts_exact_candidate_pair(self):
        self.assertTrue(geo.intersection_roads_match(
            ['舊城南路', '神農路', '中山路'], ['神農路2段', '舊城南路']))

    def test_structured_key_avoids_bridge_suffix_inside_street_name(self):
        result = {'KEY': 'D,CROSSROAD,永康區,大橋三街,中華路'}
        self.assertEqual(['大橋三街', '中華路'], geo.key_road_tokens(result, '台南市', '永康區'))

    def test_nearby_corner_coordinates_are_one_intersection(self):
        self.assertFalse(geo.locations_conflict({(22.998976, 120.186659), (22.998959, 120.186815)}))
        self.assertTrue(geo.locations_conflict({(22.998976, 120.186659), (23.018822, 120.225797)}))

    def test_exact_candidate_after_wrong_city_is_used(self):
        from geocode_nlsc import geocode_row, query_candidates
        row=dict(city='嘉義市',district='',location='中山路與中正路口')
        first=dict(CONTENT='嘉義縣太保市中山路一段和中正路交叉路口',KEY='CROSSROAD',LOCATION='120.381468,23.498038')
        exact=dict(CONTENT='嘉義市西區中山路和中正路交叉路口',KEY='I,CROSSROAD,西區,中山路,中正路',LOCATION='120.441568,23.478489')
        cache={query_candidates(row)[0]:dict(first,alternatives=[first,exact])}
        result=geocode_row(row,cache)
        self.assertEqual('verified',result['status'])
        self.assertEqual(exact,result['result'])

    def test_multiple_exact_names_with_different_locations_need_review(self):
        from geocode_nlsc import checked_results
        row=dict(city='嘉義市',district='',location='中山路與中正路口')
        first=dict(CONTENT='嘉義市西區中山路和中正路交叉路口',KEY='I,CROSSROAD,西區,中山路,中正路',LOCATION='120.441568,23.478489')
        second=dict(first,LOCATION='120.442568,23.479489')
        statuses=[s for s,_,_ in checked_results(row,dict(first,alternatives=[first,second]))]
        self.assertEqual(['review','review'],statuses)

    def check(self, source, target, key='ADDRESS', district='八里區'):
        return match_result(dict(city='新北市', district=district, location=source), dict(CONTENT=f'新北市{district}{target}', KEY=key, LOCATION='121.4,25.1'))[0]

    def test_house_number_must_not_be_substring(self):
        self.assertEqual('review', self.check('龍米路1段2之1號旁', '龍源里２鄰龍米路一段７２之１號'))
        self.assertEqual('review', self.check('龍米路1段10號', '龍米路一段１００號'))

    def test_subnumber_and_lane_must_match(self):
        self.assertEqual('review', self.check('龍米路1段571號', '龍米路一段５７１之６號'))
        self.assertEqual('review', self.check('龍米路1段12巷5號', '龍米路一段１３巷５號'))

    def test_exact_address_with_village_and_full_width_digits(self):
        self.assertEqual('verified', self.check('龍米路1段72之1號旁', '龍源里２鄰龍米路一段７２之１號'))

    def test_road_sections_and_lanes_are_distinct(self):
        self.assertEqual('review', self.check('龍米路1段與文化路342巷口', '龍米路一段和文化路３６巷交叉路口', 'CROSSROAD'))
        self.assertEqual('review', self.check('龍米路1段與文化路口', '龍米路二段和文化路交叉路口', 'CROSSROAD'))

    def test_heping_road_not_split(self):
        self.assertEqual(['和平路', '文化路'], road_tokens('和平路和文化路交叉路口', '', ''))
        self.assertEqual('verified', self.check('和平路與文化路口', '和平路和文化路交叉路口', 'CROSSROAD'))

    def test_range_is_not_a_pin(self):
        self.assertEqual('review', self.check('龍米路1段10號至100號路段', '龍米路一段１００號'))
        self.assertEqual('review', self.check('延平路段(國道2號橋下至和強', '延平路12巷5之2號'))

    def test_national_highway_number_is_not_a_house(self):
        self.assertFalse(has_house_number('國道2號橋下'))

    def test_wrong_district_is_rejected(self):
        row = dict(city='新北市', district='八里區', location='龍米路1段2號')
        result = dict(CONTENT='新北市淡水區龍米路一段２號', KEY='ADDRESS', LOCATION='121.4,25.1')
        self.assertEqual('pending', match_result(row, result)[0])


if __name__ == '__main__':
    unittest.main()
