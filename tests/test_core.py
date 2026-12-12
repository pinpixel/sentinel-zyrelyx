import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from agent.core import GuardianAgent, PlannerAgent, Probe, ResearcherAgent, Sentinel, Store, Target

class TestSentinel(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.s = Sentinel(Store(Path(self.tmp.name)/"s.json"))
    def test_researcher_flags_errors(self):
        probes=[{"ok":False,"latency_ms":900}]*4+[{"ok":True,"latency_ms":100}]
        r=ResearcherAgent().analyze(probes,1500)
        self.assertEqual(r["error_rate"],0.8); self.assertGreater(r["anomaly"],0.5)
    def test_planner_opens_and_escalates(self):
        t=Target("t1","x","http://127.0.0.1:9/")
        acts=PlannerAgent().decide(t,Probe("t1",0,False,None,10,"URLError"),
                                   {"error_rate":0.9,"samples":10,"trend":"stable"},False)
        self.assertEqual([a["type"] for a in acts],["open_incident","escalate"])
    def test_guardian_blocks_unlisted_and_unconfigured_webhook(self):
        g=GuardianAgent()
        self.assertFalse(g.check({"type":"delete_everything"})[0])
        self.assertFalse(g.check({"type":"notify"})[0])
        self.assertTrue(g.check({"type":"observe"})[0])
    def test_full_cycle_traces_all_agents_and_opens_incident(self):
        self.s.add_target("dead","http://127.0.0.1:9/health")
        out=self.s.run_cycle()
        agents={t["agent"] for t in self.s.store.data["traces"]}
        self.assertTrue({"researcher","monitor","planner","guardian","executor"}<=agents)
        self.assertTrue(any(i["closed"] is None for i in self.s.store.data["incidents"]))
        self.assertTrue(out["actions"])
    def test_rejects_non_http_target(self):
        with self.assertRaises(ValueError): self.s.add_target("x","file:///etc/passwd")
if __name__=="__main__": unittest.main()
