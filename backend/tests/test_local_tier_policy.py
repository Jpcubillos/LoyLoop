"""LL-17 unit acceptance: thresholds, progression, per-tenant policy, invalid input."""
import unittest
from types import SimpleNamespace
from loyalty.tier_policy import current_policy, level_progress, member_progress, validate_thresholds

class LocalTierPolicyTests(unittest.TestCase):
    def test_default_edges(self):
        for points, tier, remaining in [(0,'Miembro',100),(99,'Miembro',1),(100,'Frecuente',150),(249,'Frecuente',1),(250,'Distinguido',250),(499,'Distinguido',1),(500,'VIP',None),(501,'VIP',None)]:
            with self.subTest(points=points):
                result=level_progress(points)
                self.assertEqual(result['tier'],tier)
                self.assertEqual(result['pointsToNextTier'],remaining)

    def test_custom_policy_is_per_business_and_does_not_change_default(self):
        biz=SimpleNamespace(local_tier_rules=[{'version':2,'thresholds':[50,150,300],'effectiveFrom':'2026-12-06T00:00:00Z'}])
        self.assertEqual(member_progress(150,biz),{'tier':'Distinguido','nextTier':'VIP','pointsToNextTier':150,'tierRuleVersion':2})
        self.assertEqual(member_progress(150)['tier'],'Frecuente')
        self.assertEqual(current_policy(biz)['version'],2)
        self.assertEqual(current_policy()['version'],1)

    def test_invalid_rules(self):
        for values in ([0,2,3],[1,1,3],[3,2,1],[True,2,3],[1,2,3.5],[1,2,2147483648],[1,2],None):
            with self.subTest(values=values), self.assertRaises(ValueError): validate_thresholds(values)
