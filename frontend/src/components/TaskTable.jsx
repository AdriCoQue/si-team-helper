import { useEffect, useState } from 'react';
import { fmt } from '../format.js';

const COLS = [
  ['name', 'Tarea', 'text'], ['start', 'Inicio', 'date'], ['planned_days', 'Días plan', 'number'],
  ['progress', 'Avance %', 'number'], ['spent', 'Días usados', 'number'],
  ['blocked_days', 'Espera externa (d)', 'number'], ['scope_added', 'Alcance extra (d)', 'number'],
  ['deps', 'Depende de #', 'text'], ['added', 'Agregada tarde', 'check'], ['note', 'Nota / causa', 'text'],
];
const SHORT = { slow: 'Tareas que tardan', ext: 'Información externa', change: 'Cambios de último' };

function Calc({ row }) {
  if (!row) return <><td className="calc" /><td className="calc" /></>;
  const causes = Object.entries(row.causes)
    .filter(([, v]) => v > 0.25)
    .sort((a, b) => b[1] - a[1])
    .map(([k, v]) => `${SHORT[k]} (${v.toFixed(1)} d)`);
  return (
    <>
      <td className="calc">
        {(row.plan_end ? `Plan ${fmt(row.plan_end)} → ` : 'Nueva → ') + `Pron. ${fmt(row.end)}`}
      </td>
      <td className="calc">
        {row.delay != null && (
          <><b className={row.delay > 0 ? 'bad' : 'ok'}>{row.delay > 0 ? '+' : ''}{row.delay} d</b>{' '}</>
        )}
        {causes.length ? causes.join(', ') : '—'}
        {row.cycle && ' ⚠ dependencia circular'}
      </td>
    </>
  );
}

function TaskRow({ task, calc, onSave, onDelete }) {
  const [draft, setDraft] = useState(task);
  useEffect(() => setDraft(task), [task]);

  const commit = (field, value) => {
    const prev = task[field];
    if (String(value) === String(prev)) return;
    onSave(task.id, { [field]: value });
  };

  return (
    <tr>
      <td>{task.num}</td>
      {COLS.map(([f, label, type]) => (
        <td key={f}>
          {type === 'check' ? (
            <input type="checkbox" aria-label={`${label} (tarea ${task.num})`} checked={!!draft[f]}
                   onChange={(e) => { setDraft({ ...draft, [f]: e.target.checked }); commit(f, e.target.checked); }} />
          ) : (
            <input type={type} data-f={f} aria-label={`${label} (tarea ${task.num})`} value={draft[f]}
                   {...(type === 'number' ? { step: 'any', min: 0 } : {})}
                   onChange={(e) => setDraft({ ...draft, [f]: e.target.value })}
                   onBlur={(e) => commit(f, type === 'number' ? (e.target.value === '' ? 0 : Number(e.target.value)) : e.target.value)}
                   onKeyDown={(e) => e.key === 'Enter' && e.target.blur()} />
          )}
        </td>
      ))}
      <Calc row={calc} />
      <td><button title="Eliminar" aria-label={`Eliminar tarea ${task.num}`} onClick={() => onDelete(task.id)}>✕</button></td>
    </tr>
  );
}

export default function TaskTable({ tasks, A, onSave, onDelete, onAdd }) {
  const byNum = Object.fromEntries((A?.rows ?? []).map((r) => [r.num, r]));
  return (
    <section className="card">
      <h2>Tareas y avance real</h2>
      <div className="scroll">
        <table id="tbl">
          <thead>
            <tr>
              <th>#</th>{COLS.map((c) => <th key={c[0]}>{c[1]}</th>)}
              <th>Fechas</th><th>Retraso y causa</th><th />
            </tr>
          </thead>
          <tbody>
            {tasks.map((t) => (
              <TaskRow key={t.id} task={t} calc={byNum[t.num]} onSave={onSave} onDelete={onDelete} />
            ))}
          </tbody>
        </table>
      </div>
      <p style={{ margin: '12px 0 0' }}><button className="pri" onClick={onAdd}>+ Agregar tarea</button></p>
    </section>
  );
}
