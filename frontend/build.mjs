// Compila React (JSX) a pulso/static/{app.js,app.css,index.html}.
import { build, context } from 'esbuild';
import { copyFileSync, mkdirSync, rmSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const here = path.dirname(fileURLToPath(import.meta.url));
const out = path.resolve(here, '../pulso/static');
const watch = process.argv.includes('--watch');

rmSync(out, { recursive: true, force: true });
mkdirSync(out, { recursive: true });
copyFileSync(path.join(here, 'index.html'), path.join(out, 'index.html'));

const options = {
  entryPoints: { app: path.join(here, 'src/main.jsx') },
  outdir: out,
  bundle: true,
  minify: !watch,
  sourcemap: watch,
  jsx: 'automatic',
  target: ['es2020'],
  loader: { '.jsx': 'jsx' },
  define: { 'process.env.NODE_ENV': JSON.stringify(watch ? 'development' : 'production') },
  logLevel: 'info',
};

if (watch) {
  const ctx = await context(options);
  await ctx.watch();
  console.log('Observando cambios en frontend/src ...');
} else {
  await build(options);
}
