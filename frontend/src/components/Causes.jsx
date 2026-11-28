import { pc } from '../format.js';

const COLOR = { slow: 'var(--warn)', ext: 'var(--bad)', change: 'var(--chg)' };

export default function Causes({ A }) {
  let body;
  if (!A) {
    body = <div className="empty">Agrega tareas para ver el análisis.</div>;
  } else {
    const tot = A.causes.reduce((s, c) => s + c.days, 0);
    body = tot < 0.25 ? (
      <div className="empty">No se detectan desviaciones por tareas lentas, información pendiente o cambios de alcance.</div>
    ) : (
      <>
        <div className="stack">
          {A.causes.map((c) => (
            <div key={c.key} title={c.name} style={{ width: `${c.share * 100}%`, background: COLOR[c.key] }} />
          ))}
        </div>
        <div className="leg">
          {A.causes.map((c) => (
            <div key={c.key}>
              <span className="dot" style={{ background: COLOR[c.key] }} />
              <span>
                <b>{pc(c.share)}</b> · {c.name}{' '}
                <span style={{ color: 'var(--mut)' }}>({c.days.toFixed(1)} días de desviación acumulados)</span>
              </span>
            </div>
          ))}
        </div>
        <p style={{ color: 'var(--mut)', fontSize: 12, margin: '10px 0 0' }}>
          Se suman los días extra de todas las tareas: sobreesfuerzo proyectado, espera por información externa y trabajo
          agregado por cambios. No son días de calendario del proyecto, sino cuánto pesa cada causa.
        </p>
      </>
    );
  }
  return (
    <section className="card">
      <h2>Causas de desviación</h2>
      <div id="causes">{body}</div>
    </section>
  );
}
