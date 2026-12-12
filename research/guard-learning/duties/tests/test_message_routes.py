from unittest import TestCase

from patrol import message_routes as routes


class MessageRouteTests(TestCase):
    def test_equal_weight_per_seed_and_unseen_fallback(self):
        key = ("A",10,20,False,True,(12,20))
        model = routes.fit([(1,key,({12},)*3)]*5+[(2,key,(set(),)*3)])
        self.assertEqual(routes.predict(model,key,6)[0],{12:.5})
        self.assertEqual(routes.predict(model,("A",10,30,True,False,()),6)[1],{12:.5})
        with self.assertRaisesRegex(ValueError,"Map missing"):
            routes.predict(model,("B",10),2)

    def test_source_excluded_and_all_other_rooms_scored(self):
        self.assertAlmostEqual(routes.loss({10:.4,12:.5,14:.1},{12,13},10),1.26)
        self.assertEqual(routes.loss({},set(),10),0)

    def test_unseen_suffix_uses_readiness_group(self):
        key = ("A",10,20,False,True,(12,20))
        model = routes.fit([(1,key,({12},)*3),(2,key[:4]+(False,()),(set(),)*3)])
        unseen = key[:5]+((13,20),)
        self.assertEqual(routes.predict(model,unseen,6)[0],{12:.75})
        self.assertEqual(routes.predict(model,unseen,4)[0],{12:.5})

    def test_archived_messages_do_not_imply_a_known_route(self):
        result = routes.verified()
        self.assertEqual(result["training"]["messages"],476)
        for name,total,valid,known in (("original",203,142,123),("base",198,132,120)):
            r = result[name]
            s = r["summary"]
            self.assertEqual((s["messages"],s["valid"],s["known"],s["wrong"]),(total,valid,known,0))
            self.assertTrue(r["passed"])
            self.assertEqual(r["errors"]["ready"],r["errors"]["path"])
            self.assertGreater(r["errors"]["ready"]["byHorizon"][1],r["errors"]["repeat"]["byHorizon"][1])
        self.assertLess(result["original"]["sensitivity"]["worstDropOne"],0)
        self.assertGreater(result["base"]["sensitivity"]["worstDropOne"],0)
