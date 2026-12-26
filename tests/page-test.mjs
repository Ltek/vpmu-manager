// The page's script with a stand-in DOM, against a running server: every tab renders and the chips filter.
//   node tests/page-test.mjs http://127.0.0.1:<port>/
const base = process.argv[2];
const page = await (await fetch(base)).text();
const script = page.match(/<script>([\s\S]*?)<\/script>/)[1];
const els = {}, handlers = {}, store = {};
const el = () => ({innerHTML: '', value: '', disabled: false, classList: {toggle() {}}, matches: () => false, focus() {}, setSelectionRange() {}, blur() {}});
globalThis.document = {activeElement: null, body: el(), querySelector: s => (els[s] ??= el()), querySelectorAll: () => [],
  addEventListener: (k, f) => (handlers[k] = f)};
globalThis.localStorage = {getItem: k => store[k] ?? null, setItem: (k, v) => (store[k] = v)};
globalThis.alert = m => console.log('alert:', m);
globalThis.setInterval = () => 0;
const real = fetch;
globalThis.fetch = (p, o) => real(new URL(p, base), o);
globalThis.document.addEventListener = (k, f) => (handlers[k] = f);
const run = new Function(script + '\nreturn {state: () => S, set: t => {tab = t; render(true)}, open: id => {open = id; render(true)}, chip: (c, v) => {on[c] = v; render(true)}};');
const ui = run();
for (let i = 0; i < 100 && !(ui.state() && !ui.state().job.running && ui.state().rows.length); i++) {
  await new Promise(r => setTimeout(r, 500));
  if (ui.state()?.job.running || !ui.state()?.rows.length) await handlers.click({target: {closest: () => null}});
  globalThis.refreshNow && await globalThis.refreshNow();
}
const view = () => els['#view'].innerHTML;
const count = () => (view().match(/data-open=/g) || []).length;
for (const t of ['setup', 'tables']) { ui.set(t); console.log(t, view().length, view().includes('undefined') ? 'HAS undefined' : 'ok', (view().match(/data-fold=/g) || []).length, 'sections,', (view().match(/data-fold="\w+" open/g) || []).length, 'open'); }
console.log('rows shown by default:', count());
for (const c of ['nosupport', 'dnt', 'hidden']) ui.chip(c, true);
console.log('with every chip on:', count());
ui.chip('not_installed', false); console.log('without "Not installed":', count());
const first = ui.state().rows.find(r => r.flags.includes('needs_rom'));
ui.open(first.mark_id); console.log('detail:', first.name, first.flags.join(','), view().includes('Add this table'), first.issues);
console.log('job:', ui.state().job.error || ui.state().job.done);
