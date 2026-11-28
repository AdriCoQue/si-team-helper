import { pc, fmt } from '../format.js';

function Kpi({ label, value, note, cls = '' }) {
  return (
    <div className="kpi">
      <small>{label}</small>
      <b className={cls}>{value}</b>
      <span className="sub">{note}</span>
    </div>
  );
}

export default function Kpis({ A }) {
  if (!A) return null;
  const dev = A.deviation_pp;
  const devCls = dev < -5 ? 'bad' : dev < 0 ? 'warn' : 'ok';
  return (
    <section className="kpis" aria-label="Indicadores">
      <div className="kpi">
        <small>Estado</small>
        <b><span className={`pill ${A.status.level}`}>{A.status.label}</span></b>
        <span className="sub">
          {A.delay_days > 0 ? `Retraso proyectado: ${A.delay_days} d hábiles` : 'Sin retraso proyectado'}
        </span>
      </div>
      <Kpi label="Avance planeado" value={pc(A.planned)} note="según el plan original" />
      <Kpi label="Avance real" value={pc(A.actual)} note="mismo criterio que el plan" />
      <Kpi label="Desviación" value={`${dev > 0 ? '+' : ''}${dev.toFixed(0)} pp`} note="real − planeado" cls={devCls} />
      <Kpi label="Fin planeado" value={A.plan_end ? fmt(A.plan_end) : '—'} note="fecha original" />
      <Kpi label="Fin pronosticado" value={fmt(A.end)} note="al ritmo actual" cls={A.status.level} />
      <Kpi label="Eficiencia del equipo" value={pc(A.efficiency)} note="avance logrado / días usados"
           cls={A.efficiency < 0.85 ? 'warn' : 'ok'} />
      <Kpi label="Alcance agregado" value={'+' + pc(A.scope_growth)}
           note={`${A.scope_extra_days.toFixed(1)} d sobre el plan · total ${pc(A.total_progress)}`}
           cls={A.scope_growth > 0.05 ? 'warn' : ''} />
    </section>
  );
}
