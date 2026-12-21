import json
import unittest
from unittest.mock import patch
import trip_api as api


class TripApiTests(unittest.TestCase):
    def test_approach_rejects_rear_parallel_opposite_and_uncertain(self):
        origin=[121,24]
        row={'direction':'由南往北'}
        self.assertTrue(api.approach(row,origin,[121,24.001],0,10,8)['alert_eligible'])
        for target,changed,heading,accuracy,speed in (
            ([121,23.999],row,0,10,8),
            ([121.0005,24.001],row,0,10,8),
            ([121,24.001],{'direction':'由北往南'},0,10,8),
            ([121,24.001],{},0,10,8),
            ([121,24.001],row,None,10,8),
            ([121,24.001],row,0,80,8),
            ([121,24.001],row,0,10,0)):
            self.assertFalse(api.approach(changed,origin,target,heading,accuracy,speed)['alert_eligible'])

    def test_coordinate_validation(self):
        self.assertEqual([121.0,24.0],api.position([121,24]))
        for point in ([24,121],[float('nan'),24],[True,24],None,[121]):
            with self.assertRaises((ValueError,TypeError)):
                api.position(point)

    def test_corridor_uses_segment_and_clamps_to_endpoint(self):
        line=[[121,24],[121.01,24]]
        offset,progress=api.distance_to_route([121.005,24.001],line)
        self.assertAlmostEqual(111.195,offset,places=2)
        self.assertGreater(progress,400)
        outside,_=api.distance_to_route([121.02,24],line)
        self.assertGreater(outside,900)
        self.assertAlmostEqual(0,api.distance([121,24],[121,24]))

    def test_alerts_exclude_planned_unverified_and_groups(self):
        row=dict(id='active',coordinate_status='verified',geometry_type='Point',
                 latitude='24',longitude='121',type='科技執法')
        data=[row,dict(row,id='planned',operational_status='planned'),
              dict(row,id='pending',coordinate_status='pending'),dict(row,id='group',record_role='group'),
              dict(row,id='speed',type='固定式測速照相')]
        self.assertEqual(['active'],[r['id'] for r,_ in api.active_points(data,False)])
        self.assertEqual(['active','speed'],[r['id'] for r,_ in api.active_points(data,True)])

    def test_invalid_payload_does_not_invoke_external_services(self):
        event={'rawPath':'/route','requestContext':{'http':{'method':'POST'}},
               'body':json.dumps(dict(start=[10,10],end=[121,24]))}
        with patch.object(api,'quota') as quota,patch.object(api,'external_json') as external:
            self.assertEqual(400,api.lambda_handler(event,None)['statusCode'])
            quota.assert_not_called()
            external.assert_not_called()

if __name__=='__main__':unittest.main()
