import { useCallback, useEffect, useState } from 'react';
import { api } from './api.js';
import Kpis from './components/Kpis.jsx';
import Insights from './components/Insights.jsx';
import Causes from './components/Causes.jsx';
import Timeline from './components/Timeline.jsx';
import TaskTable from './components/TaskTable.jsx';

export default function App({ user, onLogout }) {
  const [projects, setProjects] = useState([]);
  const [pid, setPid] = useState(null);
  const [project, setProject] = useState(null);
  const [analysis, setAnalysis] = useState(null);
  const [error, setError] = useState('');

  const loadProject = useCallback(async (id) => {
    const [p, a] = await Promise.all([api('GET', `/api/projects/${id}`), api('GET', `/api/projects/${id}/analysis`)]);
    setProject(p);
    setAnalysis(a.analysis);
  }, []);

  const loadProjects = useCallback(async (select) => {
    let list = await api('GET', '/api/projects');
    if (!list.length) {
      const p = await api('POST', '/api/projects', { name: 'Proyecto de ejemplo', demo: true });
      list = await api('GET', '/api/projects');
      select = p.id;
    }
    setProjects(list);
    const id = list.some((p) => p.id === select) ? select : list[0].id;
    setPid(id);
    await loadProject(id);
  }, [loadProject]);

  // Ejecuta una acción mostrando cualquier error de la API en pantalla.
  const run = useCallback(async (fn) => {
    try { setError(''); await fn(); } catch (e) { setError(e.message); }
  }, []);

  useEffect(() => { run(() => loadProjects()); }, [run, loadProjects]);

  const reload = () => loadProject(pid);

  const onSelect = (e) => run(async () => { const id = Number(e.target.value); setPid(id); await loadProject(id); });
  const onCut = (e) => e.target.value && run(async () => {
    await api('PUT', `/api/projects/${pid}`, { cut: e.target.value });
    await reload();
  });
  const onNew = () => run(async () => {
    const name = window.prompt('Nombre del proyecto:');
    if (!name || !name.trim()) return;
    const p = await api('POST', '/api/projects', { name: name.trim() });
    await loadProjects(p.id);
  });
  const onDemo = () => run(async () => {
    if (project.tasks.length && !window.confirm('Esto reemplaza las tareas actuales por el ejemplo. ¿Continuar?')) return;
    await api('POST', `/api/projects/${pid}/demo`);
    await reload();
  });
  const onDeleteProject = () => run(async () => {
    if (!window.confirm('¿Eliminar este proyecto y todas sus tareas?')) return;
    await api('DELETE', `/api/projects/${pid}`);
    await loadProjects();
  });
  const onExport = () => run(async () => {
    const data = await api('GET', `/api/projects/${pid}/export`);
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }));
    a.download = `pulso-si-proyecto-${pid}.json`;
    a.click();
    URL.revokeObjectURL(a.href);
  });
  const onAdd = () => run(async () => { await api('POST', `/api/projects/${pid}/tasks`, { name: 'Nueva tarea' }); await reload(); });
  const onSave = (taskId, patch) => run(async () => {
    try { await api('PUT', `/api/tasks/${taskId}`, patch); }
    finally { await reload(); } // si falló, recarga para descartar el valor inválido
  });
  const onDelete = (taskId) => run(async () => { await api('DELETE', `/api/tasks/${taskId}`); await reload(); });

  return (
    <>
      <header>
        <div>
          <h1>Project Helper</h1>
          <p>Planeación vs. avance real, con diagnóstico de causas de retraso</p>
        </div>
        <div className="tools">
          <label>Proyecto{' '}
            <select value={pid ?? ''} onChange={onSelect}>
              {projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          </label>
          <button onClick={onNew}>Nuevo</button>
          <label>Fecha de corte{' '}
            <input type="date" value={project?.cut ?? ''} onChange={onCut} />
          </label>
          <button onClick={onDemo} disabled={!project}>Cargar ejemplo</button>
          <button onClick={onExport} disabled={!project}>Exportar JSON</button>
          <button onClick={onDeleteProject} disabled={!project}>Eliminar proyecto</button>
          <span className="who" title={user?.email}>{user?.name}</span>
          <button onClick={onLogout}>Cerrar sesión</button>
        </div>
      </header>

      {error && <div className="error" role="alert">{error}</div>}

      {!project ? (
        !error && <p className="loading">Cargando…</p>
      ) : (
        <main>
          <Kpis A={analysis} />
          <Insights A={analysis} />
          <Causes A={analysis} />
          <Timeline A={analysis} />
          <TaskTable tasks={project.tasks} A={analysis} onSave={onSave} onDelete={onDelete} onAdd={onAdd} />
        </main>
      )}

      <footer>
        Código escrito íntegramente por Super Intelligence (SI). El Motor SI vive en el servidor y usa reglas de cálculo
        transparentes (días hábiles, eficiencia = avance logrado / días usados), no un modelo estadístico: las fechas y
        causas son estimaciones.
      </footer>
    </>
  );
}
