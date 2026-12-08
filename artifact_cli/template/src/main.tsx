import { useState } from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';

type Sale = { region: string; revenue: number };
type Snapshot = { refreshed_at: string; datasets: { sales: Sale[] } };
function Dashboard({ snapshot }: { snapshot: Snapshot }) {
  const [region, select] = useState('All');
  const rows = snapshot.datasets.sales;
  const visible = rows.filter(row => region === 'All' || row.region === region);
  const money = (n: number) => n.toLocaleString('en-US', {style:'currency',currency:'USD',maximumFractionDigits:0});
  return <main><header>SALES REPORT</header><h1>Regional revenue</h1>
    <label>Region <select value={region} onChange={e => select(e.target.value)}><option>All</option>{rows.map(r => <option key={r.region}>{r.region}</option>)}</select></label>
    <section><small>Total revenue</small><h2>{money(visible.reduce((n, r) => n + r.revenue, 0))}</h2>
    {visible.map(r => <div className="row" key={r.region}><span>{r.region}</span><meter aria-label={`${r.region} revenue`} min="0" max={Math.max(1,...rows.map(s=>s.revenue))} value={r.revenue}/><b>{money(r.revenue)}</b></div>)}</section>
    <footer>Snapshot: {new Date(snapshot.refreshed_at).toLocaleString()}</footer></main>;
}
async function start() {
  const snapshot: Snapshot = import.meta.env.DEV ? await (await fetch('/sample.json')).json() : JSON.parse(document.querySelector('#artifact-data')!.textContent!);
  createRoot(document.querySelector('#root')!).render(<Dashboard snapshot={snapshot}/>);
}
void start();
