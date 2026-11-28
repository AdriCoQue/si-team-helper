import { DAY, toDate, fmtDate } from '../format.js';

export default function Timeline({ A }) {
  return (
    <section className="card">
      <h2>Línea de tiempo</h2>
      <div id="tl">{A ? <Chart A={A} /> : <div className="empty">Sin tareas.</div>}</div>
    </section>
  );
}

function Chart({ A }) {
  const cut = toDate(A.cut);
  const dates = [cut];
  A.rows.forEach((r) => {
    dates.push(toDate(r.start), toDate(r.end));
    if (r.plan_end) dates.push(toDate(r.plan_end));
  });
  const min = new Date(Math.min(...dates));
  const max = new Date(Math.max(...dates));
  const span = (max - min) / DAY + 1;
  const left = (d) => ((d - min) / DAY / span) * 100;
  const width = (a, b) => Math.max((((b - a) / DAY + 1) / span) * 100, 1);

  return (
    <>
      {A.rows.map((r) => {
        const s = toDate(r.start);
        const fs = r.progress > 0 ? s : toDate(r.begin);
        const e = toDate(r.end);
        const cls = r.added ? 'chg' : r.delay > 2 ? 'bad' : r.delay > 0 ? 'warn' : 'ok';
        return (
          <div className="trow" key={r.num}>
            <div className="tlab" title={r.name}>#{r.num} {r.name}</div>
            <div className="track">
              {r.plan_end && (
                <div className="bar plan" style={{ left: `${left(s)}%`, width: `${width(s, toDate(r.plan_end))}%` }} />
              )}
              <div className={`bar fc ${cls}`} style={{ left: `${left(fs)}%`, width: `${width(fs, e)}%` }}>
                <i style={{ width: `${r.progress * 100}%` }} />
              </div>
              <span className="cutl" style={{ left: `${left(cut)}%` }} />
            </div>
          </div>
        );
      })}
      <div className="tlleg">
        <span>▭ Plan original</span>
        <span style={{ color: 'var(--ok)' }}>■ Pronóstico a tiempo</span>
        <span style={{ color: 'var(--warn)' }}>■ Retraso leve</span>
        <span style={{ color: 'var(--bad)' }}>■ Retraso mayor</span>
        <span style={{ color: 'var(--chg)' }}>■ Tarea agregada tarde</span>
        <span style={{ color: 'var(--acc)' }}>┆ Fecha de corte</span>
        <span>{fmtDate(min)} → {fmtDate(max)}</span>
      </div>
    </>
  );
}
