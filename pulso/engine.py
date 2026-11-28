"""Motor SI: compara la planeación con el avance real de un proyecto.

Reglas de cálculo transparentes (no es un modelo estadístico):
  * Todo se mide en días hábiles (lunes a viernes).
  * Eficiencia de una tarea = avance logrado / días usados.
  * Una tarea sin avance hereda la eficiencia global del equipo.
  * Una tarea con dependencias no empieza antes de que termine su predecesora
    pronosticada, de modo que un retraso se propaga por la ruta crítica.

Causas de desviación que se reportan (en días acumulados):
  slow    tareas que tardan más de lo estimado
  ext     espera por información externa no proporcionada
  change  cambios de último momento (alcance extra o tareas agregadas tarde)
"""
from __future__ import annotations

import math
import re
from datetime import date, timedelta

CAUSES = {
    "slow": "Tareas que tardan más de lo estimado",
    "ext": "Información externa pendiente",
    "change": "Cambios de último momento",
}

MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


# ---------- utilidades de calendario (días hábiles) ----------
def is_bd(d: date) -> bool:
    return d.weekday() < 5


def add_bd(d: date, n: int) -> date:
    step = 1 if n >= 0 else -1
    k = abs(n)
    while k > 0:
        d += timedelta(days=step)
        if is_bd(d):
            k -= 1
    return d


def next_bd(d: date) -> date:
    while not is_bd(d):
        d += timedelta(days=1)
    return d


def count_bd(a: date, b: date) -> int:
    """Días hábiles en el intervalo [a, b)."""
    c, d = 0, a
    while d < b:
        if is_bd(d):
            c += 1
        d += timedelta(days=1)
    return c


def bd_diff(a: date, b: date) -> int:
    return count_bd(a, b) if a <= b else -count_bd(b, a)


def end_from(begin: date, days: float) -> date:
    return add_bd(next_bd(begin), max(math.ceil(days - 1e-9) - 1, 0))


def fmt_es(d: date) -> str:
    return f"{d.day:02d} {MESES[d.month - 1]}"


def clamp(v: float, lo: float, hi: float) -> float:
    return min(hi, max(lo, v))


def parse_deps(raw: str, own: int, known: set[int]) -> list[int]:
    ids = [int(x) for x in re.split(r"[^0-9]+", str(raw or "")) if x]
    return [i for i in ids if i in known and i != own]


# ---------- análisis ----------
def analyze(project: dict) -> dict | None:
    """project = {"cut": "YYYY-MM-DD", "tasks": [ {num, name, start, planned_days,
    progress, spent, blocked_days, scope_added, deps, added, note}, ... ]}"""
    tasks = project["tasks"]
    if not tasks:
        return None
    cut = date.fromisoformat(project["cut"])
    by_num = {t["num"]: t for t in tasks}
    known = set(by_num)

    info = {}
    for t in tasks:
        plan = max(float(t["planned_days"]), 0.5)
        added = bool(t["added"])
        baseline = 0.0 if added else plan
        change = plan if added else max(float(t["scope_added"]), 0.0)
        scope = baseline + change
        prog = clamp(float(t["progress"]), 0, 100) / 100
        info[t["num"]] = dict(plan=plan, added=added, baseline=baseline, change=change,
                              scope=scope, prog=prog, earned=prog * scope,
                              spent=max(float(t["spent"]), 0.0),
                              blocked=max(float(t["blocked_days"]), 0.0))

    # eficiencia global: solo tareas con evidencia real (>=1 día usado y algo de avance)
    es = sum(i["earned"] for i in info.values() if i["spent"] >= 1 and i["prog"] > 0)
    ss = sum(i["spent"] for i in info.values() if i["spent"] >= 1 and i["prog"] > 0)
    g_eff = clamp(es / ss if ss else 1.0, 0.4, 1.6)

    memo: dict[int, dict] = {}
    cycles: set[int] = set()

    def forecast(num: int, stack: tuple[int, ...] = ()) -> dict:
        if num in memo:
            return memo[num]
        t, i = by_num[num], info[num]
        start = date.fromisoformat(t["start"])
        begin, parent = start, None
        if i["prog"] == 0:
            dep_end, pid = None, None
            for d in parse_deps(t["deps"], num, known):
                if d in stack or d == num:
                    cycles.add(num)  # dependencia circular: se ignora esa arista
                    continue
                r = forecast(d, stack + (num,))
                if dep_end is None or r["end"] > dep_end:
                    dep_end, pid = r["end"], d
            if dep_end is not None:
                nb = add_bd(dep_end, 1)
                if nb > begin:
                    begin, parent = nb, pid
        remaining = i["scope"] - i["earned"]
        eff, work = g_eff, 0.0
        if i["prog"] >= 1:
            end = end_from(begin, max(i["spent"], 1) + i["blocked"])
            slow = max(i["spent"] - i["scope"], 0.0)
        else:
            if i["spent"] >= 1 and i["prog"] > 0:
                eff = clamp(i["earned"] / i["spent"], 0.4, 1.6)
            work = remaining / eff
            slow = max(i["spent"] + work - i["scope"], 0.0)
            end = end_from(max(begin, cut), work + i["blocked"])
        plan_end = None if i["added"] else end_from(start, i["plan"])
        row = dict(num=num, begin=begin, end=end, eff=eff, work=work, plan_end=plan_end,
                   parent=parent, delay=bd_diff(plan_end, end) if plan_end else None,
                   comp=dict(slow=slow, ext=i["blocked"], change=i["change"]))
        memo[num] = row
        return row

    for t in tasks:
        forecast(t["num"])
    rows = [memo[t["num"]] for t in tasks]
    base = [r for r in rows if not info[r["num"]]["added"]]

    plan_end = max(r["plan_end"] for r in base) if base else None
    end = max(r["end"] for r in rows)
    delay = bd_diff(plan_end, end) if plan_end else 0
    bt = sum(info[r["num"]]["baseline"] for r in base)
    st = sum(info[r["num"]]["scope"] for r in rows)

    def planned_share(r):
        i, t = info[r["num"]], by_num[r["num"]]
        return i["baseline"] * clamp(count_bd(date.fromisoformat(t["start"]), cut) / i["plan"], 0, 1)

    planned = sum(planned_share(r) for r in base) / bt if bt else 0.0
    actual = sum(info[r["num"]]["baseline"] * info[r["num"]]["prog"] for r in base) / bt if bt else 0.0
    total = sum(info[r["num"]]["earned"] for r in rows) / st if st else 0.0

    # ruta crítica: cadena de predecesoras de la tarea que termina al final
    last = max(rows, key=lambda r: r["end"])
    chain, seen = [], set()
    cur = last
    while cur and cur["num"] not in seen:
        chain.insert(0, cur["num"])
        seen.add(cur["num"])
        cur = memo.get(cur["parent"]) if cur["parent"] else None

    totals = {k: sum(r["comp"][k] for r in rows) for k in CAUSES}
    tot_dev = sum(totals.values())
    dev_pp = (actual - planned) * 100

    if delay > 2 or dev_pp < -15:
        status = ("Retrasado", "bad")
    elif delay > 0 or dev_pp < -5:
        status = ("En riesgo", "warn")
    else:
        status = ("En tiempo", "ok")

    out_rows = []
    for t in tasks:
        r, i = memo[t["num"]], info[t["num"]]
        out_rows.append(dict(
            num=t["num"], name=t["name"], note=t["note"], added=i["added"],
            start=t["start"], begin=r["begin"].isoformat(), end=r["end"].isoformat(),
            plan_end=r["plan_end"].isoformat() if r["plan_end"] else None,
            delay=r["delay"], progress=i["prog"], spent=i["spent"], blocked=i["blocked"],
            change=i["change"], scope=i["scope"], efficiency=r["eff"],
            projected_days=i["spent"] + r["work"], critical=t["num"] in seen,
            causes={k: round(v, 2) for k, v in r["comp"].items()},
            cycle=t["num"] in cycles))

    insights = _insights(rows, info, by_num, chain, delay, totals, tot_dev,
                         (st - bt) / bt if bt else 0.0, st - bt, seen)
    return dict(
        status=dict(label=status[0], level=status[1]),
        cut=project["cut"],
        planned=planned, actual=actual, deviation_pp=dev_pp, total_progress=total,
        plan_end=plan_end.isoformat() if plan_end else None, end=end.isoformat(),
        delay_days=delay, efficiency=g_eff,
        scope_growth=(st - bt) / bt if bt else 0.0, scope_extra_days=st - bt,
        causes=[dict(key=k, name=CAUSES[k], days=round(totals[k], 2),
                     share=(totals[k] / tot_dev if tot_dev else 0.0)) for k in CAUSES],
        dominant_cause=max(CAUSES, key=lambda k: totals[k]) if tot_dev >= 0.25 else None,
        critical_path=[by_num[n]["name"] for n in chain],
        insights=insights, rows=out_rows)


def _insights(rows, info, by_num, chain, delay, totals, tot_dev, growth, extra, critical):
    pc = lambda v: f"{round(v * 100)}%"
    crit = lambda n: " Está en la ruta crítica." if n in critical else ""
    out = []
    for r in rows:
        i, t = info[r["num"]], by_num[r["num"]]
        if i["blocked"] > 0 and i["prog"] < 1:
            out.append(dict(kind="ext", num=r["num"], text=(
                f"Información externa: destrabar #{r['num']} {t['name']} ({i['blocked']:g} d de espera): "
                f"{t['note'] or 'definir qué falta y quién lo entrega'}.{crit(r['num'])}")))
    for r in rows:
        i, t = info[r["num"]], by_num[r["num"]]
        if 0 < i["prog"] < 1 and i["spent"] >= 1 and r["eff"] < 0.85:
            out.append(dict(kind="slow", num=r["num"], text=(
                f"Tarea más larga de lo estimado: #{r['num']} {t['name']} lleva {i['spent']:g} d para "
                f"{pc(i['prog'])} de avance (rinde {pc(r['eff'])} de lo estimado); proyección total "
                f"{i['spent'] + r['work']:.1f} d vs {i['scope']:g} d. Conviene reestimar.{crit(r['num'])}")))
    if extra > 0.25:
        det = "; ".join(
            f"#{r['num']} {by_num[r['num']]['name']} (+{info[r['num']]['change']:g} d"
            + (f": {by_num[r['num']]['note']}" if by_num[r["num"]]["note"] else "") + ")"
            for r in rows if info[r["num"]]["change"] > 0)
        out.append(dict(kind="change", num=None, text=(
            f"Cambios de último momento: el alcance creció {pc(growth)} (+{extra:.1f} d): {det}. "
            "Decidir: mover la fecha, recortar alcance o sumar capacidad.")))
    if len(chain) > 1 and delay > 0:
        out.append(dict(kind="critical", num=None, text=(
            "Ruta crítica: " + " → ".join(by_num[n]["name"] for n in chain) +
            ". Cualquier día perdido ahí mueve la entrega final.")))
    return out


# ---------- datos de ejemplo ----------
def demo_tasks(today: date) -> list[dict]:
    o = lambda n: add_bd(today, n).isoformat()

    def T(num, name, start, plan, prog, spent, **kw):
        base = dict(num=num, name=name, start=start, planned_days=plan, progress=prog, spent=spent,
                    blocked_days=0, scope_added=0, deps="", added=False, note="")
        base.update(kw)
        return base

    return [
        T(1, "Diseño de arquitectura", o(-14), 5, 100, 6),
        T(2, "API de autenticación", o(-9), 6, 80, 7, deps="1"),
        T(3, "Integración con pasarela de pago", o(-6), 5, 40, 3, deps="1", blocked_days=5,
          note="Faltan credenciales y documentación del proveedor"),
        T(4, "Panel de reportes", o(-3), 7, 30, 3.5, scope_added=3, note="El cliente pidió exportar a PDF"),
        T(5, "Pantalla de onboarding", o(0), 4, 0, 0, added=True, note="Solicitada por dirección esta semana"),
        T(6, "Pruebas end-to-end", o(4), 5, 0, 0, deps="2,3,4"),
        T(7, "Despliegue a producción", o(9), 2, 0, 0, deps="6"),
    ]
