import { pc, fmt } from '../format.js';

export default function Insights({ A }) {
  return (
    <section className="card">
      <h2>Diagnóstico del Motor SI</h2>
      <div id="ins">
        {!A ? <div className="empty">Sin tareas todavía.</div> : <Body A={A} />}
      </div>
    </section>
  );
}

function Body({ A }) {
  const dev = A.deviation_pp;
  const dom = A.causes.find((c) => c.key === A.dominant_cause);
  return (
    <>
      <p>
        <span className={`pill ${A.status.level}`}>{A.status.label}</span>{' '}
        Hoy el plan pedía {pc(A.planned)} de avance y el real es {pc(A.actual)} ({dev > 0 ? '+' : ''}{dev.toFixed(0)} pp).{' '}
        {A.delay_days > 0
          ? `Al ritmo actual el proyecto termina el ${fmt(A.end)}, ${A.delay_days} día(s) hábil(es) después de lo planeado (${fmt(A.plan_end)}).`
          : `La fecha pronosticada (${fmt(A.end)}) cumple el plan (${A.plan_end ? fmt(A.plan_end) : '—'}).`}
      </p>
      {dom && (
        <p>Causa dominante: <b>{dom.name}</b> ({pc(dom.share)} de la desviación acumulada).</p>
      )}
      {A.insights.length ? (
        <>
          <p style={{ margin: '10px 0 0' }}><b>Qué atender:</b></p>
          <ul>
            {A.insights.map((i, k) => {
              const [lead, ...rest] = i.text.split(': ');
              return <li key={k}><b>{lead}:</b> {rest.join(': ')}</li>;
            })}
          </ul>
        </>
      ) : (
        <p>No hay riesgos detectados con los datos actuales. Mantén el registro de días usados al día para que el pronóstico siga siendo confiable.</p>
      )}
    </>
  );
}
