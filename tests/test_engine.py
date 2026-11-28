import unittest
from datetime import date

from pulso import engine

MON = date(2026, 11, 23)  # lunes


def task(num, **kw):
    base = dict(num=num, name=f"T{num}", start="2026-11-23", planned_days=5, progress=0, spent=0,
                blocked_days=0, scope_added=0, deps="", added=False, note="")
    base.update(kw)
    return base


def project(tasks, cut="2026-11-23"):
    return dict(cut=cut, tasks=tasks)


class BusinessDays(unittest.TestCase):
    def test_skips_weekends(self):
        self.assertEqual(engine.add_bd(date(2026, 11, 27), 1), date(2026, 11, 30))  # vie -> lun
        self.assertEqual(engine.end_from(MON, 5), date(2026, 11, 27))
        self.assertEqual(engine.end_from(date(2026, 11, 28), 1), date(2026, 11, 30))  # sábado -> lunes

    def test_diff_sign(self):
        self.assertEqual(engine.bd_diff(MON, date(2026, 11, 27)), 4)
        self.assertEqual(engine.bd_diff(date(2026, 11, 27), MON), -4)


class Analysis(unittest.TestCase):
    def test_empty_project(self):
        self.assertIsNone(engine.analyze(project([])))

    def test_on_track(self):
        # a mitad de una tarea de 4 días, 50% de avance con 2 días usados
        a = engine.analyze(project([task(1, planned_days=4, progress=50, spent=2)], cut="2026-11-25"))
        self.assertEqual(a["status"]["level"], "ok")
        self.assertEqual(a["delay_days"], 0)
        self.assertAlmostEqual(a["planned"], 0.5)
        self.assertAlmostEqual(a["actual"], 0.5)
        self.assertEqual(a["insights"], [])

    def test_slow_task_delays_end(self):
        # 3 días usados para 25% de avance: rinde 33%, termina mucho después
        a = engine.analyze(project([task(1, planned_days=4, progress=25, spent=3)], cut="2026-11-26"))
        self.assertGreater(a["delay_days"], 0)
        self.assertGreater(a["causes"][0]["days"], 0)  # slow
        self.assertEqual(a["dominant_cause"], "slow")
        self.assertIn("slow", [i["kind"] for i in a["insights"]])

    def test_external_info_is_reported(self):
        a = engine.analyze(project([task(1, planned_days=3, progress=50, spent=2, blocked_days=4,
                                         note="Faltan credenciales")], cut="2026-11-25"))
        ext = next(c for c in a["causes"] if c["key"] == "ext")
        self.assertEqual(ext["days"], 4)
        self.assertEqual(a["dominant_cause"], "ext")
        self.assertTrue(any("Faltan credenciales" in i["text"] for i in a["insights"]))

    def test_late_changes_grow_scope(self):
        a = engine.analyze(project([
            task(1, planned_days=5, progress=100, spent=5),
            task(2, planned_days=5, added=True, note="Pedido de dirección")]))
        self.assertAlmostEqual(a["scope_growth"], 1.0)  # 5 d extra sobre 5 d base
        ch = next(c for c in a["causes"] if c["key"] == "change")
        self.assertEqual(ch["days"], 5)
        self.assertIsNone(next(r for r in a["rows"] if r["num"] == 2)["plan_end"])

    def test_delay_propagates_through_dependencies(self):
        a = engine.analyze(project([
            task(1, planned_days=2, progress=50, spent=3),          # lenta
            task(2, start="2026-11-25", planned_days=2, deps="1"),  # depende de 1
        ], cut="2026-11-25"))
        rows = {r["num"]: r for r in a["rows"]}
        self.assertGreater(rows[2]["delay"], 0)
        self.assertEqual(a["critical_path"], ["T1", "T2"])
        self.assertTrue(rows[1]["critical"] and rows[2]["critical"])

    def test_circular_dependency_does_not_crash(self):
        a = engine.analyze(project([task(1, deps="2"), task(2, deps="1")]))
        self.assertIsNotNone(a)
        self.assertTrue(any(r["cycle"] for r in a["rows"]))

    def test_unknown_and_self_dependencies_ignored(self):
        a = engine.analyze(project([task(1, deps="1, 99")]))
        self.assertEqual(a["delay_days"], 0)

    def test_demo_project_tells_the_three_causes(self):
        a = engine.analyze(project(engine.demo_tasks(MON), cut=MON.isoformat()))
        self.assertIn(a["status"]["level"], ("warn", "bad"))
        self.assertGreater(a["delay_days"], 0)
        self.assertTrue(all(c["days"] > 0 for c in a["causes"]))
        self.assertAlmostEqual(sum(c["share"] for c in a["causes"]), 1.0)
        self.assertGreaterEqual({i["kind"] for i in a["insights"]} & {"ext", "slow", "change", "critical"}, {"ext", "change"})
        self.assertIn("Integración con pasarela de pago", a["critical_path"])


if __name__ == "__main__":
    unittest.main()
